# Accès à la passerelle NSIA saisis à l'écran (demande du 2026-12-24 : « je vois pas la partie pour me connecter à NSIA ») :
# une ligne au plus (adresse, identifiant, mot de passe chiffré, code intermédiaire, passerelle ouverte, écritures permises) ;
# tant qu'elle n'existe pas, les réglages NSIA_* de .env s'appliquent. Table nouvelle, rien d'autre de modifié.
# Retour : python manage.py migrate nsia 0001

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("nsia", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="ReglageNsia",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("environnement", models.CharField(db_column="environnement", default="recette", max_length=12)),
                ("url", models.CharField(blank=True, db_column="url", default="", max_length=250)),
                ("identifiant", models.CharField(blank=True, db_column="identifiant", default="", max_length=150)),
                ("mot_de_passe_chiffre", models.TextField(blank=True, db_column="mot_de_passe_chiffre", default="")),
                ("intermediaire", models.CharField(blank=True, db_column="intermediaire", default="", max_length=60)),
                ("actif", models.BooleanField(db_column="actif", default=False)),
                ("ecritures", models.BooleanField(db_column="ecritures", default=False)),
                ("idoperateur", models.IntegerField(blank=True, db_column="idoperateur", null=True)),
                ("operateur", models.CharField(blank=True, db_column="operateur", default="", max_length=150)),
                ("date_maj", models.DateTimeField(auto_now=True, db_column="date_maj")),
            ],
            options={
                "verbose_name": "Accès à la passerelle NSIA",
                "verbose_name_plural": "Accès à la passerelle NSIA",
                "db_table": "lephare_nsia_reglage",
            },
        ),
    ]
