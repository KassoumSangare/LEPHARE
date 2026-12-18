# Règles encore écrites dans le code, rendues réglables dans l'administration (demande du 2026-12-17 : « augmente la possibilité
# d'action en tant qu'admin, ce qui réduira considérablement les interventions dans le code ; fais les manipulations côté admin
# avec les droits »). Valeurs de départ = celles que le code applique, aussi sans cette migration : aucun calcul ne change.
#   - alertes.* : délais du cockpit, du suivi commercial, du tableau de bord, des commissions et du courrier de renouvellement
#     (Le cabinet & règles de gestion, droit parametrage.update) ;
#   - rafas.* : valeurs proposées à une nouvelle convention RAFAS et à un nouvel exercice, alertes du barème, seuil de l'analyse
#     (Réglages RAFAS et consommations santé, droit rafas.manage) ;
#   - consommations.* : seuils des contrôles des consommations santé (même page, droit consommations.fraude).
# Migration placée dans production pour ne pas créer de seconde feuille configuration_api face aux fusions propres au serveur.
# Retour : python manage.py migrate production 0261 (réglages retirés, valeurs du code).

from decimal import Decimal

from django.db import migrations

JOURS = "jours"
PARAMETRES = [
    # (groupe, clé, libellé, aide, type, valeur, unité, min, max, ordre)
    ("alertes", "alertes.cockpit_echeance_jours", "Polices à renouveler : échéance dans les",
     "Une police est « à renouveler » dans le portefeuille des contrats et dans les échéances du cockpit ce nombre de jours avant "
     "son échéance.", "entier", "30", JOURS, 1, 365, 1),
    ("alertes", "alertes.cockpit_echus_jours", "Cockpit : polices échues suivies pendant",
     "Une police échue sans renouvellement reste dans les échéances du cockpit ce nombre de jours.", "entier", "30", JOURS, 1, 365, 2),
    ("alertes", "alertes.crm_echeance_jours", "Suivi commercial : renouvellements à échoir dans les",
     "Polices proposées au renouvellement dans le suivi commercial ce nombre de jours avant leur échéance.", "entier", "60", JOURS, 1, 365, 3),
    ("alertes", "alertes.crm_echues_jours", "Suivi commercial : polices échues suivies pendant",
     "Une police échue sans renouvellement reste dans le suivi commercial ce nombre de jours.", "entier", "30", JOURS, 1, 365, 4),
    ("alertes", "alertes.delai_reversement_jours", "Délai de reversement d'une compagnie sans convention",
     "Primes encaissées signalées en retard au-delà de ce délai quand la convention de la compagnie n'en fixe pas.", "entier", "30", JOURS, 1, 365, 5),
    ("alertes", "alertes.impaye_apres_jours", "Prime impayée signalée après",
     "Police en vigueur dont la prime n'est pas soldée ce nombre de jours après l'effet (Tableau de bord).", "entier", "30", JOURS, 1, 365, 6),
    ("alertes", "alertes.commission_relance_jours", "Commission à relancer après",
     "Commission en attente marquée à relancer au-delà de ce nombre de jours (Commissions du cabinet).", "entier", "30", JOURS, 1, 365, 7),
    ("alertes", "alertes.reclamation_ancienne_jours", "Commission en retard après",
     "Commission réclamée sans règlement depuis plus de ce nombre de jours : en retard (Commissions du cabinet, Tableau de bord).",
     "entier", "60", JOURS, 1, 730, 8),
    ("alertes", "alertes.courrier_horizon_jours", "Courrier de renouvellement : contrats échéant dans les",
     "Contrats d'un client, hors Santé, repris dans son courrier de renouvellement s'ils arrivent à échéance dans ce nombre de jours.",
     "entier", "200", JOURS, 1, 730, 9),

    ("rafas_fonds", "rafas.seuil_alerte", "Seuil d'alerte du fonds",
     "Proposé à chaque nouvel exercice : provision disponible sous laquelle un appel de fonds est conseillé.", "montant", "15000000", "F", 0, None, 1),
    ("rafas_fonds", "rafas.montant_appel", "Montant d'un appel de fonds",
     "Proposé à chaque nouvel exercice ; 0 : montant saisi à chaque appel.", "montant", "40000000", "F", 0, None, 2),
    ("rafas_fonds", "rafas.montants_entites", "Seuil et appel propres à une entreprise",
     "Une ligne par entreprise d'un groupe : entreprise | seuil d'alerte | montant d'un appel (0 : saisi à chaque appel). "
     "Un exercice peut fixer d'autres valeurs.", "texte_long", "CLUB SAINT MICHEL | 1500000 | 0", "", None, None, 3),
    ("rafas_fonds", "rafas.taux_honoraires", "Honoraires du gestionnaire", "Proposés à chaque nouvel exercice.",
     "pourcentage", "8.5", "%", 0, 100, 4),
    ("rafas_fonds", "rafas.taux_commission", "Commission du cabinet", "Proposée à chaque nouvel exercice.", "pourcentage", "6.5", "%", 0, 100, 5),

    ("rafas_colleges", "rafas.plafond_famille_amo", "Plafond par famille, collège AM/O", "Proposé à chaque nouveau collège AM/O.",
     "montant", "2500000", "F", 0, None, 1),
    ("rafas_colleges", "rafas.plafond_famille_cadres", "Plafond par famille, collège CADRES", "Proposé à chaque nouveau collège CADRES.",
     "montant", "5000000", "F", 0, None, 2),
    ("rafas_colleges", "rafas.cotisations_convention", "Cotisation annuelle par famille fixée par convention",
     "Une ligne par entreprise et collège : entreprise | AM/O ou CADRES | cotisation annuelle par famille. "
     "Proposée d'office aux collèges d'une nouvelle convention.", "texte_long",
     "EXAT AGRICULTURE | CADRES | 701316\nEXAT AGRICULTURE | AM/O | 224400\nCLUB SAINT MICHEL | CADRES | 701316\nCLUB SAINT MICHEL | AM/O | 303600",
     "", None, None, 3),

    ("rafas_alertes", "rafas.alerte_bons", "Alerte au bon de prise en charge n°",
     "Bénéficiaire signalé à partir de ce bon de prise en charge sur l'exercice.", "entier", "15", "", 1, 1000, 1),
    ("rafas_alertes", "rafas.alerte_pharmacie", "Alerte de frais pharmaceutiques à partir de",
     "Bénéficiaire signalé à partir de ce montant de frais pharmaceutiques sur l'exercice.", "montant", "200000", "F", 0, None, 2),
    ("rafas_alertes", "rafas.seuil_famille", "Familles suivies au-delà de",
     "Seuil proposé d'office dans l'analyse des dépenses d'une convention.", "montant", "400000", "F", 0, None, 3),

    ("rafas_convention", "rafas.gestionnaire", "Gestionnaire proposé", "", "texte", "VITALIS SANTE", "", None, None, 1),
    ("rafas_convention", "rafas.taux_soins", "Prise en charge des soins", "", "pourcentage", "80", "%", 0, 100, 2),
    ("rafas_convention", "rafas.taux_hospitalisation", "Prise en charge de l'hospitalisation", "", "pourcentage", "80", "%", 0, 100, 3),
    ("rafas_convention", "rafas.enfants_max", "Enfants couverts au plus", "", "entier", "4", "", 0, 20, 4),
    ("rafas_convention", "rafas.age_adulte", "Âge limite d'un adulte", "", "entier", "60", "ans", 0, 120, 5),
    ("rafas_convention", "rafas.age_enfant", "Âge limite d'un enfant", "", "entier", "21", "ans", 0, 120, 6),
    ("rafas_convention", "rafas.age_etudiant", "Âge limite d'un enfant étudiant", "", "entier", "25", "ans", 0, 120, 7),
    ("rafas_convention", "rafas.preavis_mois", "Préavis de résiliation", "", "entier", "2", "mois", 0, 24, 8),
    ("rafas_convention", "rafas.delai_remboursement_mois", "Délai de remboursement", "", "entier", "3", "mois", 0, 24, 9),
    ("rafas_convention", "rafas.delai_contestation_jours", "Délai de contestation", "", "entier", "30", JOURS, 0, 365, 10),

    ("consommations", "consommations.alerte_bons", "Alerte au bon de prise en charge n°",
     "Assuré signalé à partir de ce bon de prise en charge sur l'exercice.", "entier", "15", "", 1, 1000, 1),
    ("consommations", "consommations.alerte_pharmacie", "Alerte de frais pharmaceutiques à partir de",
     "Assuré signalé à partir de ce montant de frais pharmaceutiques sur l'exercice.", "montant", "200000", "F", 0, None, 2),
    ("consommations", "consommations.seuil_plafond", "Plafond signalé consommé à",
     "Part du plafond annuel d'un assuré à partir de laquelle sa situation passe en alerte.", "pourcentage", "80", "%", 1, 100, 3),
    ("consommations", "consommations.seuil_provision", "Provision signalée consommée à",
     "Dépenses projetées sur l'exercice, rapportées à la provision, à partir desquelles la police est « À surveiller ».",
     "pourcentage", "80", "%", 1, 100, 4),
    ("consommations", "consommations.delai_tardif_jours", "Prestation tardive après",
     "Prestation réglée plus de ce nombre de jours après les soins : signalée tardive.", "entier", "90", JOURS, 1, 730, 5),
    ("consommations", "consommations.actes_par_beneficiaire", "Trop d'actes au-delà de",
     "Police signalée quand ses bénéficiaires dépassent ce nombre d'actes chacun en moyenne.", "decimal", "10", "actes", 1, 1000, 6),
    ("consommations", "consommations.cout_acte_coefficient", "Coût par acte élevé au-delà de",
     "Police signalée quand son coût par acte dépasse celui du portefeuille multiplié par ce coefficient.", "decimal", "1.3", "fois", 1, 10, 7),
]


def creer(apps, schema_editor):
    Parametre = apps.get_model("configuration_api", "ParametreGeneral")
    for groupe, cle, libelle, aide, type_, valeur, unite, minimum, maximum, ordre in PARAMETRES:
        Parametre.objects.get_or_create(Cle=cle, defaults={
            "Groupe": groupe, "Libelle": libelle, "Aide": aide, "Type": type_, "Valeur": valeur, "ValeurOrigine": valeur, "Unite": unite,
            "Minimum": None if minimum is None else Decimal(minimum), "Maximum": None if maximum is None else Decimal(maximum), "Ordre": ordre,
        })


def retirer(apps, schema_editor):
    Parametre = apps.get_model("configuration_api", "ParametreGeneral")
    Parametre.objects.filter(Cle__in=[p[1] for p in PARAMETRES]).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("production", "0261_tarif_auto_nsia_categories"),
        ("configuration_api", "0116_oreole_convention"),
    ]

    operations = [
        migrations.RunPython(creer, retirer),
    ]
