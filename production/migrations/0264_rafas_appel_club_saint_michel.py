# RAFAS : montant d'un appel de fonds de CLUB SAINT MICHEL repris des courriers d'OREOLE (consigne de l'utilisateur du 2026-12-18 : « pour
# les appels au réapprovisionnement regarde dans les courriers pour avoir le bon montant pour chaque entreprise »). Les factures d'appel à
# provision du CLUB (01-RAF-KOT/APPRORAFAS-024, 01-RAF-CSM/APPRORAFAS-025) et sa situation de compte 2024 donnent 1 200 000 F par appel ;
# EXAT AGRICULTURE garde 40 000 000 F (appels 01 à 03-REM-MUC/APPRORAFAS-026), le montant de l'exercice. Le seuil d'alerte du CLUB reste
# 1 500 000 F (réponse du 2026-12-14).
# Seul le réglage rafas.montants_entites resté à sa valeur de départ (migration 0262) change : une valeur modifiée dans l'administration est
# gardée. Les exercices qui fixent leurs propres montants (montants_entites, 0255) ne changent pas. Aucune table modifiée.
# Retour : python manage.py migrate production 0263

from django.db import migrations

CLE = "rafas.montants_entites"
ANCIENNE = "CLUB SAINT MICHEL | 1500000 | 0"
NOUVELLE = "CLUB SAINT MICHEL | 1500000 | 1200000"
NOUVELLES = {CLE: NOUVELLE}


def _meme(a, b):
    return " ".join(str(a or "").split()) == " ".join(str(b or "").split())


def _remplacer(apps, avant, apres):
    Parametre = apps.get_model("configuration_api", "ParametreGeneral")
    p = Parametre.objects.filter(Cle=CLE).first()
    if not p:
        return
    champs = []
    if _meme(p.Valeur, avant):
        p.Valeur = apres
        champs.append("Valeur")
    if _meme(p.ValeurOrigine, avant):
        p.ValeurOrigine = apres
        champs.append("ValeurOrigine")
    if champs:
        p.save(update_fields=champs)


def appliquer(apps, schema_editor):
    _remplacer(apps, ANCIENNE, NOUVELLE)


def revenir(apps, schema_editor):
    _remplacer(apps, NOUVELLE, ANCIENNE)


class Migration(migrations.Migration):

    dependencies = [
        ("production", "0263_rafas_liste_effectif"),
    ]

    operations = [
        migrations.RunPython(appliquer, revenir),
    ]
