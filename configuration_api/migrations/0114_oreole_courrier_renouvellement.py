# Oreole Santé : courrier de renouvellement joint aux devis de renouvellement (demande du 2026-12-01, modèle OREOLE « COURRIER DE
# RENOUVELLEMENT 2027 »), réglable dans Administration > Réglages Oreole Santé, onglet « Courrier de renouvellement ». Valeurs
# d'origine : les textes du modèle (sante/oreole.py, COURRIER_*), qui restent imprimés tant que la migration n'est pas appliquée.
# Retour : python manage.py migrate configuration_api 0113

from django.db import migrations

INTRODUCTION = ("Nous vous transmettons par la présente le point des assurés, des dépenses sur {mois_consommations} mois et la prime "
                "de renouvellement au {renouvellement}.")
CORPS = (
    "Conformément aux dispositions de l'article 13 nouveau du Code des Assurances - Code CIMA, la prise d'effet du contrat d'assurance "
    "est subordonnée au paiement de la prime par le souscripteur. Cette disposition vient d'être rappelée avec plus de fermeté le "
    "13 novembre 2026 selon le communiqué en annexe.\n"
    "Afin de permettre que votre contrat qui arrive à échéance au {echeance}, soit renouvelé au {renouvellement}, vous trouverez en "
    "annexe de la présente la facture de prime d'Assurance OREOLE SANTE {annee}.")
FIN_ANNEE = (
    "Nous voudrions attirer votre attention sur le fait que le {echeance}, sera un {jour_echeance}. Par conséquent, nos locaux seront "
    "fermés à compter du {jour_renouvellement} {renouvellement} et ouvriront le {reouverture} à 7:45.\n"
    "Nous vous prions de prendre toutes les dispositions, pour le règlement de la prime avant le {echeance} afin de ne pas rester sans "
    "assurances santé pendant le très long week-end des fêtes de cette fin d'année {annee_echeance}.")
CONCLUSION = ("Nous vous souhaitons bonne réception de la présente et profitons de cette correspondance pour vous réaffirmer "
              "notre engagement à toujours vous servir.")
POLITESSE = "Veuillez agréer, {appellation}, nos distinguées salutations."
PIECES = "Facture de renouvellement {annee}\nEtat détaillé des consommations au {date_consommations}"
SIGNATAIRE = "LE DIRECTEUR GENERAL\nYvette"

# (clé, libellé, aide, type, valeur, minimum, maximum, ordre)
COURRIER = [
    ("oreole.courrier_introduction", "Introduction", "Premier paragraphe, après l'appellation. Une ligne par paragraphe.",
     "texte_long", INTRODUCTION, None, None, 30),
    ("oreole.courrier_corps", "Corps du courrier", "Paragraphes en gras qui suivent l'introduction. Une ligne par paragraphe.",
     "texte_long", CORPS, None, None, 31),
    ("oreole.courrier_fin_annee", "Fin d'année", "Paragraphes en gras imprimés seulement pour un renouvellement au 1er janvier.",
     "texte_long", FIN_ANNEE, None, None, 32),
    ("oreole.courrier_conclusion", "Conclusion", "Paragraphe en gras avant la formule de politesse.", "texte_long", CONCLUSION, None, None, 33),
    ("oreole.courrier_politesse", "Formule de politesse", "", "texte", POLITESSE, None, None, 34),
    ("oreole.courrier_pieces", "Pièces jointes", "Une pièce par ligne.", "texte_long", PIECES, None, None, 35),
    ("oreole.courrier_signataire", "Signataire", "Imprimé sous la signature du cabinet. Une ligne par ligne imprimée.",
     "texte_long", SIGNATAIRE, None, None, 36),
    ("oreole.courrier_delai_consommations", "Arrêté des consommations",
     "Mois entre la fin des consommations et le courrier : 2 pour un courrier de novembre arrêté au 30 septembre.",
     "entier", "2", 0, 12, 37),
]


def creer(apps, schema_editor):
    modele = apps.get_model("configuration_api", "ParametreGeneral")
    for cle, libelle, aide, type_, valeur, minimum, maximum, ordre in COURRIER:
        modele.objects.get_or_create(Cle=cle, defaults={
            "Groupe": "oreole_sante", "Libelle": libelle, "Aide": aide, "Type": type_, "Valeur": valeur, "ValeurOrigine": valeur,
            "Unite": "mois" if type_ == "entier" else "", "Minimum": minimum, "Maximum": maximum, "Ordre": ordre,
        })


def retirer(apps, schema_editor):
    apps.get_model("configuration_api", "ParametreGeneral").objects.filter(Cle__in=[c[0] for c in COURRIER]).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("configuration_api", "0113_oreole_clauses_cp"),
    ]

    operations = [
        migrations.RunPython(creer, retirer),
    ]
