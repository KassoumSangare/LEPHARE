# Automobile : cumul des réductions (consigne de l'utilisateur du 2026-12-21 : « la somme BNS + réduction commerciale <= 40 % »), réglable dans
# Administration > Réglages Automobile et Le cabinet > Réductions. Le code applique 40 % sans cette migration
# (production/plafond_reductions.py). Devis et contrats enregistrés : inchangés.
# Retour : python manage.py migrate production 0265 (réglage retiré, 40 % du code).

from decimal import Decimal

from django.db import migrations

CLE = "auto.reduction_totale_max"


def creer(apps, schema_editor):
    apps.get_model("configuration_api", "ParametreGeneral").objects.get_or_create(Cle=CLE, defaults={
        "Groupe": "reductions", "Libelle": "Automobile : BNS et réduction commerciale cumulés",
        "Aide": "Total le plus élevé des réductions d'un véhicule Automobile : BNS + réduction commerciale, réduction socioprofessionnelle comprise.",
        "Type": "pourcentage", "Valeur": "40", "ValeurOrigine": "40", "Unite": "%", "Minimum": Decimal(0), "Maximum": Decimal(100), "Ordre": 1,
    })


def retirer(apps, schema_editor):
    apps.get_model("configuration_api", "ParametreGeneral").objects.filter(Cle=CLE).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("production", "0265_auto_nsia_prime_vandalisme"),
        ("configuration_api", "0118_baremes_accessoires"),
    ]

    operations = [migrations.RunPython(creer, retirer)]
