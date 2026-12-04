# MINENE : imposition d'une famille sur chaque montant du tableau des primes (demande du 2026-12-04 : « l'imposition doit pouvoir
# se faire sur toutes ces lignes : prime de base, surprime d'âge, surprime affection, réduction, prime santé, accessoire, prime TTC »).
# - lephare_minene_famille : prime de base, surprime d'âge, surprime d'affection, réduction ou majoration (montant signé :
#   négatif = réduction), accessoire (0 : sans accessoire) et prime TTC imposés, chacun vide = calculé ; primeimposee devient
#   la prime Santé imposée. idoffreimposee (formule de la couverture) marque toujours une famille aux montants imposés.
# - Prime imposée de la 0240 (prime Santé à la place de la prime de base, des surprimes et de l'ajustement) reprise à
#   l'identique : prime de base imposée, surprimes 0, ajustement 0.
# - sp_creation_devis_sante v16 : montants imposés de chaque famille, composantes ramenées à la prime visée au prorata.
# Retour : python manage.py migrate production 0240 (v15 rétablie, colonnes retirées ; la prime de base imposée redevient la
# prime imposée).

from django.db import migrations, models

from uranus.utils.migrations import load_sql_upgrade

MONTANT = dict(blank=True, decimal_places=4, max_digits=18, null=True)

REPRISE = """
UPDATE public.lephare_minene_famille
SET baseimposee = primeimposee, surprimeageimposee = 0, surprimeaffectionimposee = 0, ajustementimpose = 0, primeimposee = NULL
WHERE idoffreimposee IS NOT NULL AND COALESCE(primeimposee, 0) > 0;
"""

RETOUR = """
UPDATE public.lephare_minene_famille
SET primeimposee = baseimposee
WHERE idoffreimposee IS NOT NULL AND primeimposee IS NULL AND COALESCE(baseimposee, 0) > 0;
UPDATE public.lephare_minene_famille SET idoffreimposee = NULL WHERE COALESCE(primeimposee, 0) = 0;
DELETE FROM public.lephare_minene_famille WHERE idoffrechoisie IS NULL AND idoffreimposee IS NULL;
"""


class Migration(migrations.Migration):

    dependencies = [
        ("production", "0240_minene_formule_prime_imposee"),
    ]

    operations = [
        migrations.AddField("minenefamille", "baseimposee", models.DecimalField(db_column="baseimposee", **MONTANT)),
        migrations.AddField("minenefamille", "surprimeageimposee", models.DecimalField(db_column="surprimeageimposee", **MONTANT)),
        migrations.AddField("minenefamille", "surprimeaffectionimposee",
                            models.DecimalField(db_column="surprimeaffectionimposee", **MONTANT)),
        migrations.AddField("minenefamille", "ajustementimpose", models.DecimalField(db_column="ajustementimpose", **MONTANT)),
        migrations.AddField("minenefamille", "accessoireimpose", models.DecimalField(db_column="accessoireimpose", **MONTANT)),
        migrations.AddField("minenefamille", "primettcimposee", models.DecimalField(db_column="primettcimposee", **MONTANT)),
        migrations.RunSQL(REPRISE, RETOUR),
        migrations.RunSQL(*load_sql_upgrade(__file__, "procedures/sp_creation_devis_sante", from_version=15, to_version=16)),
    ]
