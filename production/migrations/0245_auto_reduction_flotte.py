# Réduction flotte Automobile (demande du 2026-12-07 : « s'assurer que le taux de réduction des flottes paramétré s'applique,
# sinon il doit être applicable pour les futures flottes »). Le réglage stdreductionflotte n'était appliqué par aucun
# enregistrement ; production/reduction_flotte.py l'applique aux devis flotte enregistrés après cette migration.
# - lephare_auto_flotte_vehicule : véhicule tarifé au barème, dans le champ de la réduction ; supprimé avec sa ligne.
# - lephare_auto_flotte_garantie : prime nette de base et prime réduite de chaque garantie ; supprimée avec la garantie.
# Aucun devis ni contrat existant n'est modifié.
# Retour : python manage.py migrate production 0244 (tables retirées ; les primes déjà réduites restent enregistrées).

from django.db import migrations, models

MONTANT = dict(decimal_places=4, default=0, max_digits=19)
TAUX = dict(decimal_places=2, default=0, max_digits=5)


class Migration(migrations.Migration):

    dependencies = [
        ("production", "0244_sante_prime_par_college"),
    ]

    operations = [
        migrations.CreateModel(
            name="ReductionFlotteVehicule",
            fields=[
                ("iddevisdetail", models.IntegerField(db_column="iddevisdetail", primary_key=True, serialize=False)),
                ("iddevis", models.IntegerField(db_column="iddevis", db_index=True)),
                ("effectif", models.IntegerField(db_column="effectif", default=0)),
                ("tauxreduction", models.DecimalField(db_column="tauxreduction", **TAUX)),
                ("tauxcommercial", models.DecimalField(db_column="tauxcommercial", **TAUX)),
                ("datemodification", models.DateTimeField(auto_now=True, db_column="datemodification")),
            ],
            options={
                "verbose_name": "Véhicule soumis à la réduction flotte",
                "verbose_name_plural": "Véhicules soumis à la réduction flotte",
                "db_table": "lephare_auto_flotte_vehicule",
            },
        ),
        migrations.CreateModel(
            name="ReductionFlotteGarantie",
            fields=[
                ("iddevisdetgarantie", models.IntegerField(db_column="iddevisdetgarantie", primary_key=True, serialize=False)),
                ("iddevisdetail", models.IntegerField(db_column="iddevisdetail", db_index=True)),
                ("primenettebase", models.DecimalField(db_column="primenettebase", **MONTANT)),
                ("primenette", models.DecimalField(db_column="primenette", **MONTANT)),
                ("fixe", models.BooleanField(db_column="fixe", default=False)),
            ],
            
            options={
                "verbose_name": "Garantie soumise à la réduction flotte",
                "verbose_name_plural": "Garanties soumises à la réduction flotte",
                "db_table": "lephare_auto_flotte_garantie",
            },
        ),
        migrations.RunSQL(
            "ALTER TABLE public.lephare_auto_flotte_vehicule ADD CONSTRAINT lephare_auto_flotte_vehicule_detail_fk "
            "FOREIGN KEY (iddevisdetail) REFERENCES public.stddevisdetail (iddevisdetail) ON DELETE CASCADE;",
            "ALTER TABLE public.lephare_auto_flotte_vehicule DROP CONSTRAINT IF EXISTS lephare_auto_flotte_vehicule_detail_fk;",
        ),
        migrations.RunSQL(
            "ALTER TABLE public.lephare_auto_flotte_garantie ADD CONSTRAINT lephare_auto_flotte_garantie_ligne_fk "
            "FOREIGN KEY (iddevisdetgarantie) REFERENCES public.stddevisdetgarantie (iddevisdetgarantie) ON DELETE CASCADE;",
            "ALTER TABLE public.lephare_auto_flotte_garantie DROP CONSTRAINT IF EXISTS lephare_auto_flotte_garantie_ligne_fk;",
        ),
    ]

 