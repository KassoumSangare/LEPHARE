# Demande du 2026-12-15 : « fait le guide pour chaque profil utilisateur où j'activerai avec les droits ». Droits du guide
# d'utilisation (autorisations/catalogue.GUIDES_PROFIL) : guide.utilisateur ouvre l'onglet, puis un droit par partie.
# Au départ, seuls les rôles techniques à accès complet les reçoivent, comme le guide de l'administration (0018) ;
# l'administrateur active ensuite le guide profil par profil (Administration > Rôles, groupe « Guides », ou l'onglet
# « Guide d'utilisation » lui-même).

from django.db import migrations

from autorisations.catalogue import GUIDES_PROFIL, synchroniser_droits


def accorder(apps, schema_editor):
    Droit = apps.get_model("autorisations", "Droit")
    Role = apps.get_model("autorisations", "Role")
    synchroniser_droits(Droit)
    guides = list(Droit.objects.filter(code__in=GUIDES_PROFIL))
    for role in Role.objects.filter(code__in=["ADMIN_TECH", "DEVELOPPEUR"]):
        role.droits.add(*guides)


def retirer(apps, schema_editor):
    Droit = apps.get_model("autorisations", "Droit")
    Droit.objects.filter(code__in=GUIDES_PROFIL).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("autorisations", "0020_acces_corrections"),
    ]

    operations = [migrations.RunPython(accorder, retirer)]
