# Oreole Santé : clauses de la convention d'assurances réglables dans Administration > Réglages Oreole Santé, onglet « Convention
# d'assurances » (modèle OREOLE « TYM MEDICAL 2026 » déposé le 2026-12-03). Valeurs d'origine : sante/oreole.CLAUSES_CONVENTION, qui
# restent imprimées tant que la migration n'est pas appliquée ; un texte vidé reprend aussi sa valeur d'origine.
# Retour : python manage.py migrate configuration_api 0115

from django.db import migrations

AIDE = ("Une ligne par paragraphe ; « - » en tête de ligne : puce. Champs remplacés à l'impression : {cabinet}, {gestionnaire}, "
        "{compagnie_ia}, {compagnie_afa}. Vide : texte d'origine.")


def _clauses():
    from sante.oreole import CLAUSES_CONVENTION

    return CLAUSES_CONVENTION


def creer(apps, schema_editor):
    modele = apps.get_model("configuration_api", "ParametreGeneral")
    for ordre, (cle, titre, texte) in enumerate(_clauses(), 40):
        modele.objects.get_or_create(Cle=f"oreole.convention_{cle}", defaults={
            "Groupe": "oreole_sante", "Libelle": f"Convention : {titre}", "Aide": AIDE, "Type": "texte_long",
            "Valeur": texte, "ValeurOrigine": texte, "Unite": "", "Ordre": ordre,
        })


def retirer(apps, schema_editor):
    apps.get_model("configuration_api", "ParametreGeneral").objects.filter(Cle__startswith="oreole.convention_").delete()


class Migration(migrations.Migration):

    dependencies = [
        ("configuration_api", "0115_courriers_renouvellement"),
    ]

    operations = [
        migrations.RunPython(creer, retirer),
    ]
