# Clause d'ajustement de MINENE Santé (CP, feuille « rapport S/P »). Demande du 2026-12-11 : « dans le tableau des rapports retire la
# ligne des 50 %, et de 51 % à 65 % : Réduction de 10 % c'est plutôt de 0 % à 65 % : Réduction de 10 % ».
#   - réglage sante.minene.clause_ajustement (valeur et valeur d'origine, pour que « Rétablir » ne ramène pas l'ancienne clause) :
#     ligne « à 50 % | Perte du bénéfice du tiers payant » retirée, « de 51% à 65% » devient « de 0% à 65% » ; les autres lignes, même
#     modifiées dans l'administration, restent telles quelles ;
#   - la perte du tiers payant n'est plus signalée à aucun seuil de S/P (même jour : « cette règle n'a pas lieu d'exister ») ; une ligne
#     « à 50 % » laissée dans un réglage est ignorée (sante/consommations_statistiques_minene.py, lire_clause).
# Retour : python manage.py migrate production 0252 (les deux lignes d'origine reviennent).

import re

from django.db import migrations
from django.utils import timezone

CLE = "sante.minene.clause_ajustement"
AUTEUR = "Migration 0253 : clause d'ajustement MINENE"
SEUIL_50 = "à 50 % | Perte du bénéfice du tiers payant"


def _gauche(ligne):
    """Rapport S/P d'une ligne « rapport | ajustement », sans espaces ni « % », en minuscules : « à50 », « de51à65 »."""
    return re.sub(r"[\s%]", "", ligne.split("|", 1)[0]).lower()


def nouvelle_clause(texte):
    lignes = []
    for ligne in str(texte or "").splitlines():
        if "|" in ligne and _gauche(ligne) == "à50":
            continue
        if "|" in ligne and _gauche(ligne) == "de51à65":
            ligne = "de 0% à 65% |" + ligne.split("|", 1)[1]
        lignes.append(ligne)
    return "\n".join(lignes)


def ancienne_clause(texte):
    lignes = str(texte or "").splitlines()
    if not any("|" in ligne and _gauche(ligne) == "de0à65" for ligne in lignes):
        return str(texte or "")
    resultat = [SEUIL_50] if not any("|" in ligne and _gauche(ligne) == "à50" for ligne in lignes) else []
    for ligne in lignes:
        resultat.append("de 51% à 65% |" + ligne.split("|", 1)[1] if "|" in ligne and _gauche(ligne) == "de0à65" else ligne)
    return "\n".join(resultat)


def _appliquer(apps, transformer):
    Parametre = apps.get_model("configuration_api", "ParametreGeneral")
    for p in Parametre.objects.filter(Cle=CLE):
        valeur, origine = transformer(p.Valeur), transformer(p.ValeurOrigine)
        if (valeur, origine) != (p.Valeur, p.ValeurOrigine):
            Parametre.objects.filter(Cle=CLE).update(Valeur=valeur, ValeurOrigine=origine, ModifiePar=AUTEUR, DateModification=timezone.now())


def appliquer(apps, schema_editor):
    _appliquer(apps, nouvelle_clause)


def retablir(apps, schema_editor):
    _appliquer(apps, ancienne_clause)


class Migration(migrations.Migration):

    dependencies = [
        ("production", "0252_document_auto_matricule"),
        ("configuration_api", "0083_sante_minene_parametrage"),
    ]

    operations = [
        migrations.RunPython(appliquer, retablir),
    ]
