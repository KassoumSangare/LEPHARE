# Image des chèques (demande du 2026-12-23 : « pour partout les chèques sont utilisés implémenter la possibilité de téléverser le
# chèque ») : lephare_image_cheque, une ligne par fichier (recto, verso), liée à la pièce jointe (pieces_jointes) et à
# l'enregistrement qui porte le chèque (origine + idobjet, sans clé étrangère : chèque de prime, de commission, paiement du cabinet,
# ristourne, apporteur, versement RAFAS ; production/images_cheques.py).
# Table seule, aucune donnée modifiée. Retour : python manage.py migrate production 0268

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("production", "0268_finalisation_incorporation_auto"),
    ]

    operations = [
        migrations.CreateModel(
            name="ImageCheque",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("origine", models.CharField(db_column="origine", max_length=24)),
                ("famille", models.CharField(db_column="famille", max_length=24)),
                ("idobjet", models.IntegerField(db_column="idobjet")),
                ("cle", models.CharField(blank=True, db_column="cle", default="", max_length=120)),
                ("idoperateur", models.IntegerField(blank=True, db_column="idoperateur", null=True)),
                ("operateur", models.CharField(blank=True, db_column="operateur", default="", max_length=150)),
                ("date_creation", models.DateTimeField(auto_now_add=True, db_column="date_creation")),
                ("piece", models.ForeignKey(db_column="idpiece", on_delete=django.db.models.deletion.CASCADE,
                                            related_name="images_cheque", to="production.piecejointe")),
            ],
            options={
                "verbose_name": "Image d'un chèque",
                "verbose_name_plural": "Images des chèques",
                "db_table": "lephare_image_cheque",
                "ordering": ["id"],
                "indexes": [
                    models.Index(fields=["origine", "idobjet"], name="image_cheque_objet"),
                    models.Index(fields=["famille", "cle"], name="image_cheque_cle"),
                ],
            },
        ),
    ]
