# Correction d'un contrat par un fichier réimporté (demande du 2026-11-30 : « pour les branches de production où il y a
# importation de fichier, lors de la correction permets la correction avec importation de fichier ») :
# - lephare_correction_contrat : corrections ouvertes, appliquées ou abandonnées (production/correction_fichier.py) ;
# - sp_lephare_correction_contrat v1 : contrat refait depuis son devis corrigé, même police, même quittance.
# Retour : python manage.py migrate production 0232

from django.db import migrations, models

from uranus.utils.migrations import load_sql_version


class Migration(migrations.Migration):

    dependencies = [
        ("production", "0232_avenant_sante_ajustement_incorpore"),
    ]

    operations = [
        migrations.CreateModel(
            name="CorrectionContrat",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("idcontrat", models.IntegerField(db_column="idcontrat")),
                ("iddevis", models.IntegerField(db_column="iddevis")),
                ("statut", models.CharField(db_column="statut", default="OUVERTE", max_length=12)),
                ("motif", models.TextField(blank=True, db_column="motif", default="")),
                ("numeropolice", models.CharField(blank=True, db_column="numeropolice", default="", max_length=50)),
                ("numeroquittance", models.CharField(blank=True, db_column="numeroquittance", default="", max_length=30)),
                ("empreinte", models.CharField(blank=True, db_column="empreinte", default="", max_length=32)),
                ("ttcavant", models.DecimalField(db_column="ttcavant", decimal_places=4, default=0, max_digits=18)),
                ("ttcapres", models.DecimalField(blank=True, db_column="ttcapres", decimal_places=4, max_digits=18, null=True)),
                ("idouvertpar", models.IntegerField(blank=True, db_column="idouvertpar", null=True)),
                ("dateouverture", models.DateTimeField(auto_now_add=True, db_column="dateouverture")),
                ("idfermepar", models.IntegerField(blank=True, db_column="idfermepar", null=True)),
                ("datefermeture", models.DateTimeField(blank=True, db_column="datefermeture", null=True)),
            ],
            options={
                "verbose_name": "Correction de contrat par fichier",
                "verbose_name_plural": "Corrections de contrats par fichier",
                "db_table": "lephare_correction_contrat",
                "indexes": [models.Index(fields=["iddevis", "statut"], name="lephare_corr_devis_statut")],
            },
        ),
        migrations.RunSQL(
            load_sql_version(__file__, "procedures/sp_lephare_correction_contrat", 1),
            "DROP PROCEDURE IF EXISTS public.sp_lephare_correction_contrat(integer, integer, character varying);",
        ),
    ]
