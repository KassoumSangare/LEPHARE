# Incorporation MINENE sur une police à réduction ou majoration (demande du 2026-11-30 : « tant que ces options ne sont pas
# marquées pour l'incorporé, sa prime est calculée sans réduction ou majoration ») :
# - lephare_avenant_sante_reference.montantsansajustement : composition d'avant la modification tarifée aussi sans ajustement ;
# - lephare_avenant_sante_option : option « appliquer la réduction / majoration de la police à l'incorporation » par avenant ;
# - sp_creation_devis_sante v13 : sans l'option, composition et référence tarifées sans le taux de l'année ni celui de
#   l'an dernier, l'écart (prime de l'incorporé) n'en porte pas. Avenants créés avant : calcul inchangé.
# Retour : python manage.py migrate production 0231

from django.db import migrations, models

from uranus.utils.migrations import load_sql_upgrade


class Migration(migrations.Migration):

    dependencies = [
        ("production", "0231_annulation_encaissement_reversement_annule"),
    ]

    operations = [
        migrations.AddField(
            model_name="avenantsantereference",
            name="montantsansajustement",
            field=models.DecimalField(blank=True, db_column="montantsansajustement", decimal_places=4, max_digits=18, null=True),
        ),
        migrations.CreateModel(
            name="AvenantSanteOption",
            fields=[
                ("iddevis", models.IntegerField(db_column="iddevis", primary_key=True, serialize=False)),
                ("ajustementincorpore", models.BooleanField(db_column="ajustementincorpore", default=False)),
                ("idoperateur", models.IntegerField(blank=True, db_column="idoperateur", null=True)),
                ("datemodification", models.DateTimeField(auto_now=True, db_column="datemodification")),
            ],
            options={
                "verbose_name": "Option d'avenant Santé",
                "verbose_name_plural": "Options d'avenants Santé",
                "db_table": "lephare_avenant_sante_option",
            },
        ),
        migrations.RunSQL(*load_sql_upgrade(__file__, "procedures/sp_creation_devis_sante", from_version=12, to_version=13)),
    ]
