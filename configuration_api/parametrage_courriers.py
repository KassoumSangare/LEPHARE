"""
Courriers de renouvellement modifiables depuis l'administration (demande du 2026-12-01 : « tous ces courriers doivent être
modifiables depuis l'admin ») : Oreole Santé, MINENE et autres branches (avec l'avis d'échéance joint).

Les textes d'origine et la liste des réglages sont dans production/courrier_renouvellement.py (TEXTES, CHAMPS, MODELES) :
un réglage absent de lephare_parametre (ajouté après la migration configuration_api 0115 : mois de dépenses, avis d'échéance ;
ou 0115 non appliquée) est affiché avec son texte d'origine et créé à son premier enregistrement, sans nouvelle migration.
« Rétablir » remet le texte d'origine du code.

GET   /api/parametrage/courriers/        : les trois courriers et leurs réglages
PATCH /api/parametrage/courriers/<cle>/  : {Valeur} ou {Retablir: true} (droit parametrage.update, journal d'audit par la garde)
"""

from django.db import transaction
from rest_framework import permissions, status
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.response import Response

from production.courrier_renouvellement import CHAMPS, MODELES, SUFFIXES, TEXTES, definition_reglage, valeurs_reglage

from .models import ParametreGeneral
from .parametrage import ErreurParametrage, _auteur, _cache, _journal, _parametre_json, _reponse_erreur, _valider_parametre
from .views_grilles_voyage import AUTHENTIFICATION, EstAdministrateur


def _reglage_json(modele, champ, existant):
    """Valeur enregistrée (sinon le texte d'origine) ; libellé, aide, bornes, ordre et texte d'origine : ceux du code, même pour
    un réglage créé par une migration plus ancienne (0114, 0115). Champ : nom du texte pour l'impression (Objet, Corps…)."""
    definition = valeurs_reglage(modele, champ)
    if existant is None:
        return {"Cle": TEXTES[modele]["Prefixe"] + SUFFIXES[champ], "Champ": champ, **definition, "DateModification": None, "ModifiePar": ""}
    reglage = {**_parametre_json(existant), "Champ": champ}
    for cle in ("Groupe", "Libelle", "Aide", "Type", "Unite", "Ordre", "ValeurOrigine"):
        reglage[cle] = definition[cle]
    for cle in ("Minimum", "Maximum"):
        reglage[cle] = None if definition[cle] is None else float(definition[cle])
    return reglage


@api_view(["GET"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
def courriers(request):
    cles = [TEXTES[m]["Prefixe"] + SUFFIXES[c] for m in TEXTES for c in CHAMPS if c in TEXTES[m]]
    existants = {p.Cle: p for p in ParametreGeneral.objects.filter(Cle__in=cles)}
    return Response({"Modeles": [
        {
            "Code": modele, "Titre": MODELES[modele][0], "Description": MODELES[modele][3],
            "Champs": [_reglage_json(modele, champ, existants.get(TEXTES[modele]["Prefixe"] + SUFFIXES[champ]))
                       for champ in CHAMPS if champ in TEXTES[modele]],
        }
        for modele in MODELES
    ]})


@api_view(["PATCH"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated, EstAdministrateur])
def courrier(request, cle):
    definition = definition_reglage(cle)
    if not definition:
        return Response({"error": f"Réglage de courrier {cle} inconnu."}, status=status.HTTP_404_NOT_FOUND)
    modele, champ = definition
    origine = valeurs_reglage(modele, champ)
    try:
        with transaction.atomic():
            # Réglage absent (0115 non appliquée) : créé ici, seulement si la valeur saisie est acceptée
            parametre = ParametreGeneral.objects.select_for_update().filter(Cle=cle).first() or ParametreGeneral(Cle=cle, **origine)
            avant = parametre.Valeur
            # Libellé, aide, bornes et texte d'origine : ceux du code (un réglage créé par 0114 garde sinon les anciens)
            for attribut in ("Libelle", "Aide", "Type", "Unite", "Minimum", "Maximum", "ValeurOrigine"):
                setattr(parametre, attribut, origine[attribut])
            parametre.Valeur = origine["ValeurOrigine"] if request.data.get("Retablir") else _valider_parametre(parametre, request.data.get("Valeur"))
            parametre.ModifiePar = _auteur(request)
            parametre.save()
    except ErreurParametrage as erreur:
        return _reponse_erreur(erreur)
    _cache.pop(cle, None)
    _journal(request, f"Courrier de renouvellement {MODELES[modele][0]} : « {parametre.Libelle} » modifié",
             {"cle": cle, "avant": avant, "apres": parametre.Valeur})
    return Response(_reglage_json(modele, champ, parametre))
