# Barèmes d'accessoires datés par compagnie (demande du 2026-12-16, révision tarifaire NSIA) : calcul.
# - fn_lephare_accessoire_bareme, fn_lephare_accessoire_regle : barème de la compagnie à la date d'effet de l'affaire
#   (lephare_accessoire_bareme, lephare_accessoire_regle, configuration_api 0118), puis ligne du cas, de la durée et de la tranche.
# - fn_get_accessoire_police : calcul unique (date d'échéance et nombre de véhicules compris) ; sans barème daté, reprise de
#   fn_get_accessoire v4 sans changement. fn_get_accessoire (v5) s'y rattache.
# - fn_garantie_offre_cat1/2/3_nsia v6, sp_finalisation_devis v10 : durée et nombre de véhicules transmis ; incorporation de
#   véhicules à montant fixe.
# - Santé : rien ne change (décision d'OREOLE du 2026-12-16), ni calcul, ni partage, ni commission.
# - lephare_quittance_bareme : barème appliqué, figé à l'émission de la quittance.
# - Avenants Changement de nom (CHN) et Annulation d'attestation (ANA).
# Barème NSIA : affaires et avenants qui prennent effet à partir du 16/12/2026 ; avant, et pour les autres compagnies, aucun
# montant ne change.
# Retour : python manage.py migrate production 0257

from django.db import migrations

from uranus.utils.migrations import load_sql_upgrade, load_sql_version

AVENANTS = [
    ("CHN", "CHANGEMENT DE NOM", "AVENANT DE CHANGEMENT DE NOM", True),
    ("ANA", "ANNULATION D'ATTESTATION", "AVENANT D'ANNULATION D'ATTESTATION", False),
]


def creer_avenants(apps, schema_editor):
    with schema_editor.connection.cursor() as curseur:
        for code, libelle, mouvement, attestation in AVENANTS:
            curseur.execute(
                "INSERT INTO stdavenant (idavenant, codeavenant, libelleavenant, textemouvement, etattraitement, active, editionattestation) "
                "SELECT (SELECT MAX(idavenant) + 1 FROM stdavenant), %s, %s, %s, 'N', TRUE, %s "
                "WHERE NOT EXISTS (SELECT 1 FROM stdavenant WHERE codeavenant = %s)", [code, libelle, mouvement, attestation, code])


class Migration(migrations.Migration):

    dependencies = [
        ("production", "0257_cheque_annule_definitivement"),
        ("configuration_api", "0118_baremes_accessoires"),
    ]

    operations = [
        migrations.RunSQL(load_sql_version(__file__, "functions/fn_lephare_duree_mois", 1),
                          "DROP FUNCTION IF EXISTS public.fn_lephare_duree_mois(date, date);"),
        migrations.RunSQL(load_sql_version(__file__, "functions/fn_lephare_accessoire_cas", 1),
                          "DROP FUNCTION IF EXISTS public.fn_lephare_accessoire_cas(integer, integer);"),
        migrations.RunSQL(load_sql_version(__file__, "functions/fn_lephare_accessoire_bareme", 1),
                          "DROP FUNCTION IF EXISTS public.fn_lephare_accessoire_bareme(integer, date, integer);"),
        migrations.RunSQL(load_sql_version(__file__, "functions/fn_lephare_accessoire_regle", 1),
                          "DROP FUNCTION IF EXISTS public.fn_lephare_accessoire_regle(integer, character varying, numeric, date, integer, integer, integer);"),
        migrations.RunSQL(load_sql_version(__file__, "functions/fn_get_accessoire_police", 1),
                          "DROP FUNCTION IF EXISTS public.fn_get_accessoire_police(numeric, integer, integer, integer, date, date, integer);"),
        migrations.RunSQL(*load_sql_upgrade(__file__, "functions/fn_get_accessoire", from_version=4, to_version=5)),
        migrations.RunSQL(*load_sql_upgrade(__file__, "functions/fn_garantie_offre_cat1_nsia", from_version=5, to_version=6)),
        migrations.RunSQL(*load_sql_upgrade(__file__, "functions/fn_garantie_offre_cat2_nsia", from_version=5, to_version=6)),
        migrations.RunSQL(*load_sql_upgrade(__file__, "functions/fn_garantie_offre_cat3_nsia", from_version=5, to_version=6)),
        migrations.RunSQL(*load_sql_upgrade(__file__, "procedures/sp_finalisation_devis", from_version=9, to_version=10)),
        migrations.RunSQL(
            load_sql_version(__file__, "functions/trg_fn_lephare_bareme_accessoire", 1),
            "DROP TRIGGER IF EXISTS trg_lephare_bareme_accessoire ON public.stdcontrat; "
            "DROP FUNCTION IF EXISTS public.trg_fn_lephare_bareme_accessoire(); "
            "DROP TABLE IF EXISTS public.lephare_quittance_bareme;",
        ),
        migrations.RunPython(creer_avenants, migrations.RunPython.noop),
    ]
