# Arrondi des primes TTC à 5 F annulé pour de bon. Demande du 2026-11-17 (« au stade où nous sommes annule les arrondis »),
# constatée encore appliquée le 2026-12-07 (« les arrondis s'appliquent toujours quand on fait un devis ») : le réglage
# avait été mis à 0 dans une base remplacée depuis par une copie de la production, où il valait encore 5.
#   - montants.arrondi_pas = 0, valeur et valeur d'origine (« Rétablir » dans l'administration ne ramène pas 5) ;
#   - fn_lephare_arrondi_montant v2 : sans réglage, TTC exacte (5 F avant) ;
#   - fn_lephare_commission_courtier v2 : fn_lephare_prime_ht reconnaît toujours les TTC arrondies à 5 F pendant l'arrondi
#     (sinon la CEDEAO d'un contrat à prime imposée dont la TTC avait été ramenée à l'inférieur sortait de la prime HT,
#     base de la commission et des bordereaux : contrat 22307 de la base locale, + 11 000 F de prime HT).
# Le déclencheur reste en place : remettre un pas de 5 dans Paramètres du cabinet > Règles de gestion réactive l'arrondi.
# TTC déjà enregistrées inchangées. Retour : python manage.py migrate production 0246 (réglage à 5, fonction v1).

from django.db import migrations
from django.utils import timezone

from uranus.utils.migrations import load_sql_version

CLE = "montants.arrondi_pas"
AUTEUR = "Migration 0247 : arrondi des primes TTC annulé"


def annuler(apps, schema_editor):
    Parametre = apps.get_model("configuration_api", "ParametreGeneral")
    Parametre.objects.filter(Cle=CLE).update(Valeur="0", ValeurOrigine="0", ModifiePar=AUTEUR, DateModification=timezone.now())


def retablir(apps, schema_editor):
    Parametre = apps.get_model("configuration_api", "ParametreGeneral")
    Parametre.objects.filter(Cle=CLE).update(Valeur="5", ValeurOrigine="5", ModifiePar="", DateModification=timezone.now())


class Migration(migrations.Migration):

    dependencies = [
        ("production", "0246_auto_bns_bareme"),
        ("configuration_api", "0088_arrondi_montants"),
    ]

    operations = [
        migrations.RunSQL(
            load_sql_version(__file__, "functions/fn_lephare_arrondi_montant", 2),
            load_sql_version(__file__, "functions/fn_lephare_arrondi_montant", 1),
        ),
        migrations.RunSQL(
            load_sql_version(__file__, "functions/fn_lephare_commission_courtier", 2),
            load_sql_version(__file__, "functions/fn_lephare_commission_courtier", 1),
        ),
        migrations.RunPython(annuler, retablir),
    ]
