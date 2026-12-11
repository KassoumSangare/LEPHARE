# Incorporation sur un contrat déjà renouvelé (demande du 2026-12-11 : « pour les contrats qui sont en cours, tant que la date
# d'échéance du contrat n'est pas encore arrivée, on doit pouvoir faire des incorporations sans impacter le contrat déjà émis
# pour l'année N+1 »).
# - fn_liste_objets_assures_periode v1 : objets assurés d'une période donnée de la police (contrat de base, incorporations,
#   modifications, retraits de la période), et non de la dernière période comme fn_liste_objets_assures.
# - sp_avenant_creation_devis_initial v8 : contrat de base = celui de la période qui contient la date d'effet de l'avenant ;
#   modification Santé : objets et composition de cette période seulement. Renouvellement inchangé.
# Le contrôle de l'échéance (avenant refusé sur une période échue dont le renouvellement est émis) est fait côté Python
# (production.renouvellement.contrat_base_periode).
# Retour : python manage.py migrate production 0253

from django.db import migrations

from uranus.utils.migrations import load_sql_upgrade, load_sql_version


class Migration(migrations.Migration):

    dependencies = [
        ("production", "0253_clause_ajustement_minene"),
    ]

    operations = [
        migrations.RunSQL(
            load_sql_version(__file__, "functions/fn_liste_objets_assures_periode", 1),
            "DROP FUNCTION IF EXISTS public.fn_liste_objets_assures_periode(character varying, date, date);",
        ),
        migrations.RunSQL(*load_sql_upgrade(__file__, "procedures/sp_avenant_creation_devis_initial", from_version=7, to_version=8)),
    ]
