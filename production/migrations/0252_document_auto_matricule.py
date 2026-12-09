# Pièces des véhicules d'une flotte Automobile (demande du 2026-12-09 : « ajoute le module d'importation des documents à la
# partie flotte en auto ») : chaque pièce d'un devis flotte est rattachée à son véhicule par l'immatriculation (sans espaces
# ni tirets, en majuscules) ; vide pour une pièce d'un devis mono. Ajout d'une colonne seulement, aucune donnée modifiée.
# Retour : python manage.py migrate production 0251

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("production", "0251_document_auto"),
    ]

    operations = [
        migrations.AddField(
            model_name="documentauto",
            name="matricule",
            field=models.CharField(blank=True, db_column="matricule", db_index=True, default="", max_length=30),
        ),
    ]
