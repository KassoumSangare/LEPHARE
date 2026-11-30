# Signature et cachet du cabinet (demande du 2026-11-30) : imprimés sous « Pour OREOLE ASSURANCES » des documents que le
# cabinet signe (factures, quittance et CP Oreole Santé, RAFAS, avenants, bordereaux de reversement, relevé de compte,
# états). Vide : signature livrée avec l'application (frontend/public/assets/print/signature-oreole.png, reprise de
# l'avenant RAFAS EXAT AGRICULTURE). Remplaçable dans Administration > Le cabinet > Documents, comme les logos.
# Retour : python manage.py migrate configuration_api 0111

from django.db import migrations

CLE = "documents.signature_cabinet"


def creer(apps, schema_editor):
    apps.get_model("configuration_api", "ParametreGeneral").objects.get_or_create(Cle=CLE, defaults={
        "Groupe": "documents", "Libelle": "Signature et cachet du cabinet",
        "Aide": "Imprimés sous « Pour OREOLE ASSURANCES » des documents que le cabinet signe (factures, quittances, "
                "conditions particulières Oreole Santé, RAFAS, avenants, bordereaux de reversement, relevés de compte). "
                "Vide : signature livrée avec l'application.",
        "Type": "image", "Valeur": "", "ValeurOrigine": "", "Unite": "", "Ordre": 4,
    })


def retirer(apps, schema_editor):
    apps.get_model("configuration_api", "ParametreGeneral").objects.filter(Cle=CLE).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("configuration_api", "0111_amsa_sans_partage_accessoires"),
    ]

    operations = [
        migrations.RunPython(creer, retirer),
    ]
