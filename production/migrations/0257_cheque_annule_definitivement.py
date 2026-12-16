# Chèque annulé définitivement (demande du 2026-12-16 : « donner la possibilité d'annuler complètement un chèque, pas forcément de
# réutiliser ce chèque »). Nouveau statut ANNULE de stdcheque.statut : liste de choix de Django seulement, la base n'est pas modifiée
# (aucune contrainte sur la colonne). Retour : python manage.py migrate production 0256

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("production", "0256_sante_rattachement_assures"),
    ]

    operations = [
        migrations.AlterField(
            model_name="cheque",
            name="statut",
            field=models.CharField(
                choices=[
                    ("A_DEPOSER", "À déposer"),
                    ("ENCAISSE", "Encaissé"),
                    ("IMPAYE", "Impayé"),
                    ("REENCAISSE", "Réencaissé"),
                    ("ANNULE", "Annulé définitivement"),
                ],
                db_column="statut",
                default="ENCAISSE",
                max_length=12,
            ),
        ),
    ]
