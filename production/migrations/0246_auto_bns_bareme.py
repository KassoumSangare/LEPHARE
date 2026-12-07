# BNS Automobile selon l'ancienneté du client sans sinistre (demande du 2026-12-07) : barème et années au choix réglables
# dans Administration > Réglages Automobile (lephare_parametre). Valeurs de départ = celles de la demande, que le code
# applique aussi sans cette migration (production/bns_auto.py). Migration placée dans production pour ne pas créer de
# seconde feuille configuration_api face à la fusion 0117 propre au serveur.
# Retour : python manage.py migrate production 0245 (réglages retirés, barème du code).

from decimal import Decimal

from django.db import migrations

AIDE_ANNEE = ("Bonus pour non-sinistre accordé l'année d'assurance sans sinistre indiquée, sur les garanties où la compagnie "
              "l'applique (jamais sur la RC).")
PARAMETRES = [
    # (clé, libellé, aide, type, valeur, unité, min, max, ordre)
    ("auto.bns.annee_1", "BNS 1re année", AIDE_ANNEE, "pourcentage", "0", "%", 0, 100, 11),
    ("auto.bns.annee_2", "BNS 2e année", AIDE_ANNEE, "pourcentage", "10", "%", 0, 100, 12),
    ("auto.bns.annee_3", "BNS 3e année", AIDE_ANNEE, "pourcentage", "19", "%", 0, 100, 13),
    ("auto.bns.annee_4", "BNS 4e année", AIDE_ANNEE, "pourcentage", "25", "%", 0, 100, 14),
    ("auto.bns.annee_5", "BNS 5e année", AIDE_ANNEE, "pourcentage", "30", "%", 0, 100, 15),
    ("auto.bns.annee_6", "BNS 6e année et plus", AIDE_ANNEE, "pourcentage", "35", "%", 0, 100, 16),
    ("auto.bns.annees_au_choix", "BNS choisi par l'utilisateur jusqu'à",
     "Jusqu'à cette année d'assurance sans sinistre, l'écran propose le barème en liste et l'utilisateur choisit le taux ; "
     "au-delà, le taux de l'année s'applique d'office.",
     "entier", "2", "ans", 0, 6, 17),
]


def creer(apps, schema_editor):
    Parametre = apps.get_model("configuration_api", "ParametreGeneral")
    for cle, libelle, aide, type_, valeur, unite, minimum, maximum, ordre in PARAMETRES:
        Parametre.objects.get_or_create(Cle=cle, defaults={
            "Groupe": "auto_bns", "Libelle": libelle, "Aide": aide, "Type": type_, "Valeur": valeur, "ValeurOrigine": valeur,
            "Unite": unite, "Minimum": Decimal(minimum), "Maximum": Decimal(maximum), "Ordre": ordre,
        })


def retirer(apps, schema_editor):
    Parametre = apps.get_model("configuration_api", "ParametreGeneral")
    Parametre.objects.filter(Cle__in=[p[0] for p in PARAMETRES]).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("production", "0245_auto_reduction_flotte"),
        ("configuration_api", "0116_oreole_convention"),
    ]

    operations = [
        migrations.RunPython(creer, retirer),
    ]
