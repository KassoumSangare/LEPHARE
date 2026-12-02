from django.core.management import BaseCommand
from django.db import connection
from production.contrats_renouvelables import sql_se_renouvelle
from production.database import get_contrat_echeance
from messaging.sms import NerhySMSAPIClient
from django.conf import settings


def contrats_qui_se_renouvellent(contrats):
    """Avis d'échéance (« prendre les dispositions utiles pour la renouveler ») : seulement les contrats qui se renouvellent
    (ni Voyage non annuel ni Transport, production/contrats_renouvelables.py)."""
    contrats = list(contrats)
    if not contrats:
        return contrats
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT c.idcontrat FROM stdcontrat c WHERE c.idcontrat = ANY(%s) AND {sql_se_renouvelle('c')}",
                       [[c.id_contrat for c in contrats]])
        retenus = {ligne[0] for ligne in cursor.fetchall()}
    return [c for c in contrats if c.id_contrat in retenus]


class Command(BaseCommand):
    help = "Envoyer les avis d'échéance aux clients"

    def handle(self, *args, **options):
        nbre_envoi = 0

        if not settings.URANUS_IN_PRODUCTION or settings.DEBUG:
            self.stdout.write("Uranus n'est pas en production!!!")
            return None

        (msg, contrats) = get_contrat_echeance()
        if not msg:
            contrats = contrats_qui_se_renouvellent(contrats)
        if msg:
            self.stderr.write(msg)
        elif contrats:
            nbre_total = len(contrats)
            sms_client = NerhySMSAPIClient()
            for contrat in contrats:
                content = (
                    "Votre police n° "
                    + contrat.numero_police
                    + " arrive à échéance le "
                    + contrat.date_expiration
                    + ".\n"
                )
                content += "Prière prendre les dispositions utiles pour la renouveler.\nNous vous remercions de votre fidelité."
                to = [
                    contrat.numero_mobile,
                ]
                ok = sms_client.send_message(to, content)
                nbre_envoi += 1 if ok else 0

            if nbre_envoi <= 1:
                self.stdout.write(
                    f"{nbre_envoi} sur {nbre_total} messages a été envoyé."
                )
            else:
                self.stdout.write(
                    f"{nbre_envoi} sur {nbre_total} messages ont été envoyés."
                )
        else:
            self.stdout.write("Aucun avis d'échéance à envoyer aujourd'hui.")
