# Santé hors MINENE : prime de chaque collège (demande du 2026-12-07 : « en santé classique lorsqu'on a plusieurs collèges permettre
# la saisie de la prime de chaque collège et faire l'addition de la prime, faire facture unifiée »).
# - lephare_sante_prime_couverture : prime saisie pour une couverture d'un devis (collège, formule, zone), par famille, par
#   affilié ou globale ; supprimée avec le devis.
# - fn_lephare_primes_couverture_sante : primes du devis, sinon celles du devis dont il est issu (renouvellement, avenant).
# - sp_creation_devis_sante v17 : primes des couvertures additionnées sur la garantie principale, un seul devis et une seule
#   facture ; surprime, accessoire, taxes et réduction ou majoration restent ceux du devis.
# Retour : python manage.py migrate production 0243 (v16 rétablie, fonction et table retirées).

from django.db import migrations, models

from uranus.utils.migrations import load_sql_upgrade, load_sql_version

MONTANT = dict(decimal_places=4, default=0, max_digits=18)


class Migration(migrations.Migration):

    dependencies = [
        ("production", "0243_oreole_offre_particulier_ia_17000"),
    ]

    operations = [
        migrations.CreateModel(
            name="PrimeCouvertureSante",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("iddevis", models.IntegerField(db_column="iddevis", db_index=True)),
                ("idcollege", models.IntegerField(blank=True, db_column="idcollege", null=True)),
                ("idoffresante", models.IntegerField(blank=True, db_column="idoffresante", null=True)),
                ("idzonecouverture", models.IntegerField(blank=True, db_column="idzonecouverture", null=True)),
                ("primefamille", models.DecimalField(db_column="primefamille", **MONTANT)),
                ("primeaffilie", models.DecimalField(db_column="primeaffilie", **MONTANT)),
                ("primeglobale", models.DecimalField(db_column="primeglobale", **MONTANT)),
                ("idoperateur", models.IntegerField(blank=True, db_column="idoperateur", null=True)),
                ("datemodification", models.DateTimeField(auto_now=True, db_column="datemodification")),
            ],
            options={
                "verbose_name": "Prime d'une couverture Santé",
                "verbose_name_plural": "Primes des couvertures Santé",
                "db_table": "lephare_sante_prime_couverture",
            },
        ),
        migrations.RunSQL(
            "ALTER TABLE public.lephare_sante_prime_couverture ADD CONSTRAINT lephare_sante_prime_couverture_devis_fk "
            "FOREIGN KEY (iddevis) REFERENCES public.stddevis (iddevis) ON DELETE CASCADE;",
            "ALTER TABLE public.lephare_sante_prime_couverture DROP CONSTRAINT IF EXISTS lephare_sante_prime_couverture_devis_fk;",
        ),
        migrations.RunSQL(
            load_sql_version(__file__, "functions/fn_lephare_primes_couverture_sante", 1),
            "DROP FUNCTION IF EXISTS public.fn_lephare_primes_couverture_sante(integer);",
        ),
        migrations.RunSQL(*load_sql_upgrade(__file__, "procedures/sp_creation_devis_sante", from_version=16, to_version=17)),
    ]
