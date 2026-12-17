# Carte d'identité du client (demande du 2026-12-17 : « pour la partie client permettre le chargement de sa carte d'identité pour
# remplir les champs concernés [...] la carte téléversée doit être visible après enregistrement ») : lephare_document_client, une
# ligne par fichier (recto, verso), liée à la pièce jointe (pieces_jointes) et à la fiche client (stdclient.idclient, sans clé
# étrangère : la fusion de deux fiches la déplace comme les autres rattachements, customer/fusion.py).
# Table seule, aucune donnée modifiée. Retour : python manage.py migrate production 0259

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("production", "0259_tarif_auto_nsia_revise"),
    ]

    operations = [
        migrations.CreateModel(
            name="DocumentClient",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("idclient", models.IntegerField(db_column="idclient", db_index=True)),
                ("type_document", models.CharField(choices=[("CARTE_IDENTITE", "Carte d'identité")], db_column="type_document",
                                                   default="CARTE_IDENTITE", max_length=20)),
                ("donnees", models.JSONField(blank=True, db_column="donnees", default=dict)),
                ("idoperateur", models.IntegerField(blank=True, db_column="idoperateur", null=True)),
                ("operateur", models.CharField(blank=True, db_column="operateur", default="", max_length=150)),
                ("date_creation", models.DateTimeField(auto_now_add=True, db_column="date_creation")),
                ("piece", models.ForeignKey(db_column="idpiece", on_delete=django.db.models.deletion.CASCADE,
                                            related_name="documents_client", to="production.piecejointe")),
            ],
            options={
                "verbose_name": "Carte d'identité d'un client",
                "verbose_name_plural": "Cartes d'identité des clients",
                "db_table": "lephare_document_client",
                "ordering": ["id"],
            },
        ),
    ]
