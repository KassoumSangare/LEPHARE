# Pièces réglementaires d'un véhicule Automobile mono (demande du 2026-12-09 : « la carte grise du véhicule ; une visite
# technique en cours de validité lorsqu'elle est exigée ; la preuve du paiement de la prime d'assurance [...] ces documents
# peuvent être en format photo ou pdf [...] le téléchargement de ces fichiers ne doit pas être un facteur bloquant ») :
# lephare_document_auto, une ligne par fichier, liée à la pièce jointe (pieces_jointes) et au devis.
# Retour : python manage.py migrate production 0250

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("production", "0250_rafas_seuil_appel_montants"),
    ]

    operations = [
        migrations.CreateModel(
            name="DocumentAuto",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("iddevis", models.IntegerField(db_column="iddevis", db_index=True)),
                ("type_document", models.CharField(choices=[("CARTE_GRISE", "Carte grise"), ("VISITE_TECHNIQUE", "Visite technique"),
                                                            ("PREUVE_PAIEMENT", "Preuve de paiement")],
                                                   db_column="type_document", max_length=20)),
                ("donnees", models.JSONField(blank=True, db_column="donnees", default=dict)),
                ("idoperateur", models.IntegerField(blank=True, db_column="idoperateur", null=True)),
                ("operateur", models.CharField(blank=True, db_column="operateur", default="", max_length=150)),
                ("date_creation", models.DateTimeField(auto_now_add=True, db_column="date_creation")),
                ("piece", models.ForeignKey(db_column="idpiece", on_delete=django.db.models.deletion.CASCADE,
                                            related_name="documents_auto", to="production.piecejointe")),
            ],
            options={
                "verbose_name": "Pièce d'un véhicule Automobile",
                "verbose_name_plural": "Pièces des véhicules Automobile",
                "db_table": "lephare_document_auto",
                "ordering": ["type_document", "id"],
            },
        ),
    ]
