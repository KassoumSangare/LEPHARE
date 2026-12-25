"""
Référentiels NSIA EVO lus et gardés en base (lephare_nsia_referentiel), par environnement.

Lecture seule chez NSIA (GET) :
- produits (getProduits), puis pour chaque produit Auto : catégories (getCategories) ;
- pour chaque catégorie : offres et garanties (getOffres), formulaire des champs du client et du véhicule (getFormulaire),
  pour un particulier et pour une entreprise, en mode cotation et en mode émission du contrat ;
- à la fin, les options de chaque champ à liste (marques, modèles, villes, activités, couleurs…) réunies sur toutes les
  catégories d'un produit (nature « liste »), avec les catégories où chaque option est proposée.

Une lecture qui ne change rien garde la date du dernier changement (empreinte du contenu). Les libellés de NSIA sont repris
tels quels (certains arrivent avec des accents remplacés par « � »).
"""

import hashlib
import json

from django.utils import timezone

from .config import configuration
from .models import ReferentielNsia
from .passerelle import lire

PRODUITS_AUTO = ("CIAUTO", "CICYLCO")
TYPES_CLIENT = ("particulier", "entreprise")
MODES = (("cotation", "true"), ("contrat", "false"))


def _empreinte(donnees):
    return hashlib.sha256(json.dumps(donnees, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")).hexdigest()


def _nombre(donnees):
    if isinstance(donnees, list):
        return len(donnees)
    if isinstance(donnees, dict):
        return sum(len(v) for v in donnees.values() if isinstance(v, list)) or len(donnees)
    return 0


def enregistrer(nature, donnees, *, produit="", categorie="", type_client="", mode="", nom="", idechange=None, environnement=None):
    """Garde la dernière lecture ; rend True si le contenu a changé (ou est nouveau)."""
    environnement = environnement or configuration().environnement
    maintenant = timezone.now()
    empreinte = _empreinte(donnees)
    cles = {"environnement": environnement, "nature": nature, "produit": produit, "categorie": categorie,
            "type_client": type_client, "mode": mode, "nom": nom}
    existant = ReferentielNsia.objects.filter(**cles).first()
    if existant is None:
        ReferentielNsia.objects.create(donnees=donnees, nombre=_nombre(donnees), empreinte=empreinte, date_lecture=maintenant,
                                       date_changement=maintenant, idechange=idechange, **cles)
        return True
    change = existant.empreinte != empreinte
    existant.date_lecture = maintenant
    existant.idechange = idechange
    if change:
        existant.donnees = donnees
        existant.nombre = _nombre(donnees)
        existant.empreinte = empreinte
        existant.date_changement = maintenant
    existant.save()
    return change


def _lire_et_garder(nature, operation, chemin, params, rapport, utilisateur, session, **cles):
    reponse = lire(operation, chemin, params, utilisateur=utilisateur, session=session)
    donnees = reponse.data if reponse.data is not None else []
    rapport["lus"] += 1
    if enregistrer(nature, donnees, idechange=reponse.echange, **cles):
        rapport["changes"] += 1
    return donnees


def nouveau_rapport():
    return {"lus": 0, "changes": 0, "erreurs": []}


def lire_catalogue(utilisateur=None, session=None, produits=PRODUITS_AUTO):
    """Produits et catégories ; rend le rapport et les couples (produit, catégorie) à lire ensuite."""
    rapport = nouveau_rapport()
    tous = _lire_et_garder("produits", "produit.produits", "/api/produit/getProduits", None, rapport, utilisateur, session)
    connus = {p.get("code") for p in tous if isinstance(p, dict)}
    a_lire = []
    for produit in produits:
        if produit not in connus:
            rapport["erreurs"].append(f"Produit {produit} absent de la liste de NSIA.")
            continue
        categories = _lire_et_garder("categories", "produit.categories", "/api/produit/getCategories", {"produit": produit},
                                     rapport, utilisateur, session, produit=produit)
        for categorie in categories:
            if isinstance(categorie, dict) and categorie.get("code"):
                a_lire.append({"produit": produit, "categorie": str(categorie["code"]), "libelle": categorie.get("libelle") or ""})
    return rapport, a_lire


def lire_categorie(produit, categorie, utilisateur=None, session=None):
    """Offres et formulaires d'une catégorie (1 + 4 lectures)."""
    rapport = nouveau_rapport()
    _lire_et_garder("offres", "produit.offres", "/api/produit/getOffres", {"produit": produit, "categorie": categorie},
                    rapport, utilisateur, session, produit=produit, categorie=categorie)
    for type_client in TYPES_CLIENT:
        for mode, cotation in MODES:
            _lire_et_garder("formulaire", "produit.formulaire", "/api/produit/getFormulaire",
                            {"produit": produit, "categorie": categorie, "type": type_client, "cotation": cotation},
                            rapport, utilisateur, session, produit=produit, categorie=categorie, type_client=type_client,
                            mode=mode)
    return rapport


def _champs(formulaire):
    """(nom de la liste, options) des champs à liste d'un formulaire : client.<champ>, risque.<variable>, client.document."""
    if not isinstance(formulaire, dict):
        return
    for type_client in formulaire.get("typesClient") or []:
        if isinstance(type_client, dict):
            yield "client.document", [dict(o, parent=type_client.get("code") or "") for o in type_client.get("documents") or []
                                      if isinstance(o, dict)]
    for champ in formulaire.get("client") or []:
        if isinstance(champ, dict) and champ.get("options"):
            yield f"client.{champ.get('champ')}", champ["options"]
    for champ in formulaire.get("risque") or []:
        if isinstance(champ, dict) and champ.get("options"):
            yield f"risque.{champ.get('variable')}", champ["options"]


def construire_listes(environnement=None, produits=PRODUITS_AUTO):
    """Réunit les options de chaque champ à liste, par produit, sur toutes ses catégories ; rend le nombre de listes changées."""
    environnement = environnement or configuration().environnement
    changes = 0
    for produit in produits:
        listes = {}
        formulaires = ReferentielNsia.objects.filter(environnement=environnement, nature="formulaire", produit=produit)
        for formulaire in formulaires.iterator():
            for nom, options in _champs(formulaire.donnees):
                liste = listes.setdefault(nom, {})
                for option in options:
                    if not isinstance(option, dict) or option.get("code") in (None, ""):
                        continue
                    code = str(option["code"])
                    cle = (code, str(option.get("parent") or ""))
                    entree = liste.setdefault(cle, {"code": code, "libelle": str(option.get("libelle") or code),
                                                    "parent": cle[1], "categories": []})
                    if formulaire.categorie and formulaire.categorie not in entree["categories"]:
                        entree["categories"].append(formulaire.categorie)
        for nom, entrees in listes.items():
            donnees = sorted(entrees.values(), key=lambda e: (e["libelle"], e["parent"], e["code"]))
            for entree in donnees:
                entree["categories"].sort()
            if enregistrer("liste", donnees, produit=produit, nom=nom, environnement=environnement):
                changes += 1
    return changes


def actualiser_tout(utilisateur=None, session=None, produits=PRODUITS_AUTO):
    """Lecture complète (commande nsia_referentiels) ; s'arrête à la première erreur de NSIA."""
    rapport, a_lire = lire_catalogue(utilisateur, session, produits)
    for element in a_lire:
        partiel = lire_categorie(element["produit"], element["categorie"], utilisateur, session)
        rapport["lus"] += partiel["lus"]
        rapport["changes"] += partiel["changes"]
    rapport["listes_changees"] = construire_listes(produits=produits)
    return rapport


# ------------------------------------------------------------------ consultation
def options(nom, environnement=None, produits=PRODUITS_AUTO):
    """Options d'une liste (client.ville, risque.marque…) réunies sur les produits Auto ; une ligne par code."""
    environnement = environnement or configuration().environnement
    vues = {}
    for ligne in ReferentielNsia.objects.filter(environnement=environnement, nature="liste", nom=nom, produit__in=produits):
        for option in ligne.donnees or []:
            entree = vues.setdefault(option["code"], {"code": option["code"], "libelle": option["libelle"], "parents": [],
                                                      "categories": [], "produits": []})
            if option.get("parent") and option["parent"] not in entree["parents"]:
                entree["parents"].append(option["parent"])
            for categorie in option.get("categories") or []:
                if categorie not in entree["categories"]:
                    entree["categories"].append(categorie)
            if ligne.produit not in entree["produits"]:
                entree["produits"].append(ligne.produit)
    return sorted(vues.values(), key=lambda e: (e["libelle"], e["code"]))


def offres(produit, categorie, environnement=None):
    environnement = environnement or configuration().environnement
    ligne = ReferentielNsia.objects.filter(environnement=environnement, nature="offres", produit=produit,
                                           categorie=categorie).first()
    return (ligne.donnees if ligne else None), (ligne.date_lecture if ligne else None)


def formulaire(produit, categorie, type_client="particulier", mode="contrat", environnement=None):
    environnement = environnement or configuration().environnement
    ligne = ReferentielNsia.objects.filter(environnement=environnement, nature="formulaire", produit=produit,
                                           categorie=categorie, type_client=type_client, mode=mode).first()
    return ligne.donnees if ligne else None


def synthese(environnement=None):
    """Ce qui a été lu, sans le contenu : une ligne par référentiel."""
    environnement = environnement or configuration().environnement
    lignes = ReferentielNsia.objects.filter(environnement=environnement).values(
        "nature", "produit", "categorie", "type_client", "mode", "nom", "nombre", "date_lecture", "date_changement")
    return list(lignes)
