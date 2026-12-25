"""
API de la passerelle NSIA (Administration > Passerelle NSIA), sous /api/nsia/.

Lecture avec le droit nsia.view, réglage (test de connexion, relecture des référentiels, correspondances) avec nsia.manage
(autorisations/garde.py). Ces routes ne font que des lectures (GET) auprès de NSIA, sauf la cotation Auto (nsia/auto/) et
le devis Voyage (nsia/voyage/), droits des devis, qui créent ou modifient un devis chez NSIA quand les écritures sont
permises, et l'émission (nsia/emission/), qui émet la police quand l'émission est ouverte sur le serveur.
"""

import functools
from urllib.parse import urlparse

from django.db import DatabaseError
from django.db.models import Q
from rest_framework import permissions, status
from rest_framework.authentication import BasicAuthentication
from rest_framework.decorators import api_view, authentication_classes, parser_classes, permission_classes
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response

from autorisations.journal import completer_audit
from autorisations.permissions import DroitDeLaRoute
from institutionnel.authentication import KnoxOrDemoTokenAuthentication

from . import auto, correspondances, emission, referentiels, voyage
from .config import ECRAN, ENVIRONNEMENTS, configuration, discordance, domaines_autorises, hote_autorise, reglage_enregistre
from .models import EchangeNsia, ReglageNsia
from .passerelle import ErreurNsia, NsiaBloque, etat, tester
from .secret import chiffrer

AUTHENTIFICATION = [KnoxOrDemoTokenAuthentication, BasicAuthentication]
LECTURE = [permissions.IsAuthenticated]
REGLAGE = [permissions.IsAuthenticated, DroitDeLaRoute]
TAILLE_PAGE = 50


def installee(vue):
    """Tables de la passerelle absentes (migration nsia non appliquée) : message clair au lieu d'une erreur 500."""

    @functools.wraps(vue)
    def enveloppe(request, *args, **kwargs):
        try:
            return vue(request, *args, **kwargs)
        except DatabaseError as erreur:
            if "lephare_nsia" not in str(erreur):
                raise
            return Response({"error": "La passerelle NSIA n'est pas encore installée sur cette base (python manage.py migrate nsia).",
                             "code": "non_installee"}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

    return enveloppe


def _erreur_nsia(erreur):
    return Response({"error": erreur.message, "resultat": erreur.resultat, "echange": erreur.echange},
                    status=status.HTTP_502_BAD_GATEWAY if erreur.indisponible else status.HTTP_400_BAD_REQUEST)


# ------------------------------------------------------------------ état
@api_view(["GET"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes(LECTURE)
@installee
def etat_passerelle(request):
    donnees = etat()
    lus = referentiels.synthese()
    donnees["referentiels"] = {
        "lus": len([r for r in lus if r["nature"] != "liste"]),
        "derniere_lecture": max((r["date_lecture"] for r in lus), default=None),
    }
    return Response(donnees)


@api_view(["POST"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes(REGLAGE)
@installee
def tester_connexion(request):
    completer_audit(request, description="Test de connexion à la passerelle NSIA (lecture des produits)")
    try:
        return Response(tester(utilisateur=request.user))
    except ErreurNsia as erreur:
        return _erreur_nsia(erreur)


# ------------------------------------------------------------------ référentiels
@api_view(["GET"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes(LECTURE)
@installee
def liste_referentiels(request):
    lignes = referentiels.synthese()
    categories = {}
    for r in referentiels.ReferentielNsia.objects.filter(environnement=configuration().environnement, nature="categories"):
        for c in r.donnees or []:
            if isinstance(c, dict):
                categories[(r.produit, str(c.get("code")))] = c.get("libelle") or ""
    return Response({
        "environnement": configuration().environnement,
        "lignes": lignes,
        "categories": [{"produit": p, "categorie": c, "libelle": l} for (p, c), l in sorted(categories.items())],
    })


@api_view(["POST"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes(REGLAGE)
@installee
def actualiser_referentiels(request):
    """Relecture par étapes, pour suivre l'avancement à l'écran : catalogue, puis chaque catégorie, puis les listes."""
    etape = str(request.data.get("etape") or "catalogue")
    try:
        if etape == "catalogue":
            rapport, a_lire = referentiels.lire_catalogue(utilisateur=request.user)
            completer_audit(request, description="Relecture des référentiels NSIA : produits et catégories")
            return Response({"rapport": rapport, "categories": a_lire})
        if etape == "categorie":
            produit = str(request.data.get("produit") or "")
            categorie = str(request.data.get("categorie") or "")
            if produit not in referentiels.PRODUITS_AUTO or not categorie.isdigit():
                return Response({"error": "Produit ou catégorie invalide."}, status=status.HTTP_400_BAD_REQUEST)
            completer_audit(request, description=f"Relecture des référentiels NSIA : {produit} catégorie {categorie}")
            return Response({"rapport": referentiels.lire_categorie(produit, categorie, utilisateur=request.user)})
        if etape == "listes":
            completer_audit(request, description="Relecture des référentiels NSIA : listes réunies")
            return Response({"listes_changees": referentiels.construire_listes()})
        if etape == "voyage":
            completer_audit(request, description="Relecture des référentiels NSIA : destinations et plans Voyage")
            return Response({"rapport": voyage.lire_referentiels(utilisateur=request.user)})
    except ErreurNsia as erreur:
        return _erreur_nsia(erreur)
    return Response({"error": "Étape inconnue."}, status=status.HTTP_400_BAD_REQUEST)


@api_view(["GET"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes(LECTURE)
@installee
def offres_categorie(request):
    produit = str(request.query_params.get("produit") or "CIAUTO")
    categorie = str(request.query_params.get("categorie") or "")
    donnees, date = referentiels.offres(produit, categorie)
    if donnees is None:
        return Response({"error": "Offres non lues pour cette catégorie."}, status=status.HTTP_404_NOT_FOUND)
    return Response({"produit": produit, "categorie": categorie, "date_lecture": date, "offres": donnees})


# ------------------------------------------------------------------ correspondances
@api_view(["GET"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes(LECTURE)
@installee
def synthese_correspondances(request):
    return Response({"listes": correspondances.synthese()})


@api_view(["GET", "PUT"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes(REGLAGE)
@installee
def correspondances_liste(request, liste):
    try:
        if request.method == "GET":
            return Response(correspondances.tableau(
                liste, etat=str(request.query_params.get("etat") or ""), recherche=str(request.query_params.get("q") or "")))
        valeur = request.data.get("valeur_oreole")
        avant, apres = correspondances.definir(liste, valeur, request.data.get("code_nsia"), utilisateur=request.user)
        completer_audit(request, description=f"Correspondance NSIA ({liste}) de la valeur OREOLE {valeur}",
                        objet_type="nsia_correspondance", objet_id=f"{liste}:{valeur}", avant=avant, apres=apres)
        return Response({"avant": avant, "apres": apres})
    except correspondances.ErreurCorrespondance as erreur:
        return Response({"error": str(erreur)}, status=status.HTTP_400_BAD_REQUEST)


@api_view(["GET"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes(LECTURE)
@installee
def options_correspondance(request, liste):
    try:
        return Response({"options": correspondances.options_liste(liste, str(request.query_params.get("q") or ""))})
    except correspondances.ErreurCorrespondance as erreur:
        return Response({"error": str(erreur)}, status=status.HTTP_400_BAD_REQUEST)


@api_view(["POST"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes(REGLAGE)
@installee
def proposer_correspondances(request, liste):
    try:
        compte = correspondances.proposer(liste, utilisateur=request.user)
    except correspondances.ErreurCorrespondance as erreur:
        return Response({"error": str(erreur)}, status=status.HTTP_400_BAD_REQUEST)
    completer_audit(request, description=f"Rapprochement automatique des correspondances NSIA ({liste})",
                    objet_type="nsia_correspondance", objet_id=liste, apres=compte)
    return Response(compte)


# ------------------------------------------------------------------ journal des échanges
def _vue_echange(e, complet=False):
    vue = {
        "id": e.id, "date": e.date, "environnement": e.environnement, "operation": e.operation, "methode": e.methode,
        "route": e.route, "ecriture": e.ecriture, "resultat": e.resultat, "statut_http": e.statut_http,
        "code_nsia": e.code_nsia, "message": e.message, "reference": e.reference, "requete_nsia": e.requete_nsia,
        "trace": e.trace, "duree_ms": e.duree_ms, "objet": e.objet, "idobjet": e.idobjet, "operateur": e.operateur,
    }
    if complet:
        vue["envoi"] = e.envoi
        vue["reponse"] = e.reponse
    return vue


@api_view(["GET"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes(LECTURE)
@installee
def journal_echanges(request):
    echanges = EchangeNsia.objects.all()
    resultat = str(request.query_params.get("resultat") or "")
    if resultat:
        echanges = echanges.filter(resultat=resultat)
    if str(request.query_params.get("ecriture") or "") == "1":
        echanges = echanges.filter(ecriture=True)
    recherche = str(request.query_params.get("q") or "").strip()
    if recherche:
        echanges = echanges.filter(Q(operation__icontains=recherche) | Q(route__icontains=recherche)
                                   | Q(message__icontains=recherche) | Q(trace__icontains=recherche)
                                   | Q(reference__icontains=recherche) | Q(operateur__icontains=recherche))
    try:
        page = max(1, int(request.query_params.get("page") or 1))
    except ValueError:
        page = 1
    total = echanges.count()
    lignes = echanges.order_by("-id")[(page - 1) * TAILLE_PAGE: page * TAILLE_PAGE]
    return Response({"total": total, "page": page, "taille_page": TAILLE_PAGE, "lignes": [_vue_echange(e) for e in lignes]})


@api_view(["GET"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes(LECTURE)
@installee
def detail_echange(request, pk):
    echange = EchangeNsia.objects.filter(pk=pk).first()
    if echange is None:
        return Response({"error": "Échange introuvable."}, status=status.HTTP_404_NOT_FOUND)
    return Response(_vue_echange(echange, complet=True))


# ------------------------------------------------------------------ accès à NSIA (saisis à l'écran)
def _vue_reglage():
    cfg = configuration()
    ligne = reglage_enregistre()
    return {
        "source": cfg.source, "environnement": cfg.environnement, "url": cfg.url, "identifiant": cfg.identifiant,
        "intermediaire": cfg.intermediaire, "actif": cfg.actif, "ecritures": cfg.ecritures,
        "mot_de_passe_enregistre": bool(cfg.mot_de_passe), "mot_de_passe_illisible": cfg.mot_de_passe_illisible,
        "intermediaire_invalide": cfg.intermediaire_invalide,
        "date_maj": ligne.date_maj if ligne else None, "operateur": ligne.operateur if ligne else "",
    }


def _sans_secret(vue):
    return {cle: vue[cle] for cle in ("environnement", "url", "identifiant", "intermediaire", "actif", "ecritures",
                                      "mot_de_passe_enregistre")}


def _adresse(valeur):
    url = str(valeur or "").strip().rstrip("/")
    if not url:
        return ""
    morceaux = urlparse(url)
    if morceaux.scheme != "https" or not morceaux.netloc or " " in url or morceaux.query or morceaux.fragment or len(url) > 250:
        raise ValueError("Adresse de la passerelle invalide : une adresse https://… sans paramètres est attendue.")
    if not hote_autorise(url):
        raise ValueError("Adresse refusée : la passerelle doit être sur un domaine de NSIA (" + ", ".join(domaines_autorises()) + ").")
    return url


def ressaisie_exigee(avant, url, identifiant, nouveau, effacer):
    """Le mot de passe enregistré ne suit jamais une autre destination : adresse ou identifiant changés, il est à ressaisir."""
    destination_changee = (url, identifiant) != (avant["url"], avant["identifiant"])
    return bool(destination_changee and not nouveau and not effacer and avant["mot_de_passe_enregistre"])


@api_view(["GET", "PUT"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes(REGLAGE)
@installee
def reglage(request):
    """Accès à NSIA : lus (sans le mot de passe) et enregistrés par qui règle la passerelle (nsia.manage)."""
    if request.method == "GET":
        return Response(_vue_reglage())
    avant = _vue_reglage()
    donnees = request.data
    environnement = str(donnees.get("environnement") or "recette").strip().lower()
    if environnement not in ENVIRONNEMENTS:
        return Response({"error": "Environnement inconnu."}, status=status.HTTP_400_BAD_REQUEST)
    try:
        url = _adresse(donnees.get("url"))
    except ValueError as erreur:
        return Response({"error": str(erreur)}, status=status.HTTP_400_BAD_REQUEST)
    if discordance(environnement, url):
        return Response({"error": discordance(environnement, url)}, status=status.HTTP_400_BAD_REQUEST)
    identifiant = str(donnees.get("identifiant") or "").strip()
    intermediaire = str(donnees.get("intermediaire") or "").strip()
    if len(identifiant) > 150 or len(intermediaire) > 60:
        return Response({"error": "Identifiant ou code intermédiaire trop long."}, status=status.HTTP_400_BAD_REQUEST)

    ligne = reglage_enregistre()
    nouveau = str(donnees.get("mot_de_passe") or "")
    if intermediaire and intermediaire in (nouveau.strip(), configuration().mot_de_passe.strip()):
        return Response({"error": "Le code intermédiaire ne peut pas être le mot de passe."}, status=status.HTTP_400_BAD_REQUEST)
    destination_changee = (url, identifiant) != (avant["url"], avant["identifiant"])
    if ressaisie_exigee(avant, url, identifiant, nouveau, donnees.get("effacer_mot_de_passe")):
        return Response({"error": "L'adresse ou l'identifiant a changé : ressaisissez le mot de passe."},
                        status=status.HTTP_400_BAD_REQUEST)
    if nouveau:
        chiffre = chiffrer(nouveau)
    elif donnees.get("effacer_mot_de_passe"):
        chiffre = ""
    elif ligne is not None:
        chiffre = ligne.mot_de_passe_chiffre
    else:  # premier enregistrement à l'écran : le mot de passe de .env, s'il y en a un, est repris chiffré
        cfg = configuration()
        chiffre = chiffrer(cfg.mot_de_passe) if cfg.source != ECRAN and cfg.mot_de_passe and not destination_changee else ""
    utilisateur = request.user
    nom = (getattr(utilisateur, "name", "") or (utilisateur.get_full_name() if hasattr(utilisateur, "get_full_name") else "")
           or getattr(utilisateur, "email", "") or "")
    valeurs = {
        "environnement": environnement, "url": url, "identifiant": identifiant, "mot_de_passe_chiffre": chiffre,
        "intermediaire": intermediaire, "actif": bool(donnees.get("actif")), "ecritures": bool(donnees.get("ecritures")),
        "idoperateur": utilisateur.pk, "operateur": str(nom)[:150],
    }
    if ligne is None:
        ReglageNsia.objects.create(**valeurs)
    else:
        for cle, valeur in valeurs.items():
            setattr(ligne, cle, valeur)
        ligne.save()
    apres = _vue_reglage()
    completer_audit(request, description="Accès à la passerelle NSIA enregistrés", objet_type="nsia_reglage", objet_id="1",
                    avant=_sans_secret(avant), apres=dict(_sans_secret(apres), mot_de_passe_modifie=bool(nouveau)))
    return Response(apres)


# ------------------------------------------------------------------ cotation Auto (écran du devis Auto, droits des devis)
def _erreur_cotation(erreur):
    """Réponse d'un échec de cotation : code lu par l'écran pour basculer au barème OREOLE et le signaler."""
    if isinstance(erreur, emission.EmissionAVerifier):
        return Response({"error": erreur.message, "code": "a_verifier"}, status=status.HTTP_409_CONFLICT)
    if isinstance(erreur, auto.ErreurCotation):
        return Response({"error": erreur.message, "code": "donnees", "champs": erreur.champs}, status=status.HTTP_400_BAD_REQUEST)
    if isinstance(erreur, NsiaBloque):
        return Response({"error": erreur.message, "code": "bloque", "echange": erreur.echange}, status=status.HTTP_409_CONFLICT)
    if erreur.indisponible:
        return Response({"error": erreur.message, "code": "indisponible", "echange": erreur.echange},
                        status=status.HTTP_503_SERVICE_UNAVAILABLE)
    return Response({"error": erreur.message, "code": "refus", "details": erreur.details, "echange": erreur.echange},
                    status=status.HTTP_400_BAD_REQUEST)


@api_view(["GET"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes(REGLAGE)
@installee
def auto_preparation(request):
    """Offres NSIA et champs à choisir pour la catégorie du devis ; passerelle utilisable ou non."""
    p = request.query_params
    return Response(auto.preparation(p.get("categorie"), idclient=p.get("idclient") or None,
                                     idmarque=p.get("idmarque") or None, utilisateur=request.user))


def vue_cotation(cotation):
    """Cotation d'un devis pour ses fiches : vue Voyage pour un devis Voyage, vue Auto sinon."""
    if cotation is not None and cotation.produit == voyage.PRODUIT:
        return voyage.vue(cotation)
    return auto.vue(cotation)


@api_view(["GET", "POST"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes(REGLAGE)
@installee
def auto_cotation(request):
    """GET ?iddevis= : dernière cotation NSIA du devis (Auto ou Voyage, fiches du devis et du contrat). POST : prix demandé
    à NSIA (crée ou modifie le devis NSIA)."""
    if request.method == "GET":
        try:
            iddevis = int(request.query_params.get("iddevis") or 0)
        except ValueError:
            iddevis = 0
        return Response({"cotation": vue_cotation(auto.derniere(iddevis))})
    try:
        cotation = auto.coter(request.data, utilisateur=request.user)
    except (auto.ErreurCotation, ErreurNsia) as erreur:
        return _erreur_cotation(erreur)
    completer_audit(request, description=f"Cotation Auto NSIA {cotation.police}", objet_type="devis_nsia",
                    objet_id=str(cotation.iddevis or cotation.police), apres={"police": cotation.police,
                                                                            "prime_ttc": str(cotation.prime_ttc)})
    return Response({"cotation": auto.vue(cotation)})


@api_view(["POST"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes(REGLAGE)
@installee
def auto_rattacher(request, pk):
    """Cotation NSIA rattachée au devis OREOLE qui vient d'être enregistré, avec la prime TTC du barème OREOLE de la même
    saisie (bareme_oreole, pour l'écart affiché sur les fiches)."""
    try:
        iddevis = int(request.data.get("iddevis") or 0)
    except (TypeError, ValueError):
        iddevis = 0
    if not iddevis:
        return Response({"error": "Devis à préciser."}, status=status.HTTP_400_BAD_REQUEST)
    try:
        cotation = auto.rattacher(pk, iddevis, utilisateur=request.user, bareme_oreole=request.data.get("bareme_oreole"))
    except auto.ErreurCotation as erreur:
        return _erreur_cotation(erreur)
    return Response({"cotation": auto.vue(cotation)})


def _entier(valeur):
    try:
        return int(valeur or 0)
    except (TypeError, ValueError):
        return 0


# ------------------------------------------------------------------ devis Voyage (écran du devis Voyage, droits des devis)
@api_view(["GET"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes(REGLAGE)
@installee
def voyage_preparation(request):
    """Catégories, destinations et limites des plans Voyage NSIA ; passerelle utilisable ou non."""
    return Response(voyage.preparation(utilisateur=request.user))


@api_view(["GET", "POST"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes(REGLAGE)
@installee
def voyage_cotation(request):
    """GET ?iddevis= : dernier devis NSIA du devis Voyage. POST : devis demandé à NSIA pour le voyage saisi."""
    if request.method == "GET":
        return Response({"cotation": voyage.vue(voyage.derniere(_entier(request.query_params.get("iddevis"))))})
    try:
        cotation = voyage.coter(request.data, utilisateur=request.user)
    except (auto.ErreurCotation, ErreurNsia) as erreur:
        return _erreur_cotation(erreur)
    completer_audit(request, description=f"Devis Voyage NSIA {cotation.police}", objet_type="devis_nsia",
                    objet_id=str(cotation.iddevis or cotation.police), apres={"police": cotation.police,
                                                                            "prime_ttc": str(cotation.prime_ttc)})
    return Response({"cotation": voyage.vue(cotation)})


@api_view(["POST"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes(REGLAGE)
@installee
def voyage_produit(request, pk):
    """Autre produit du devis Voyage NSIA retenu (sans appel à NSIA)."""
    try:
        cotation = voyage.choisir_produit(pk, str(request.data.get("code") or ""), utilisateur=request.user,
                                          iddevis=_entier(request.data.get("iddevis")) or None)
    except auto.ErreurCotation as erreur:
        return _erreur_cotation(erreur)
    return Response({"cotation": voyage.vue(cotation)})


@api_view(["POST"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes(REGLAGE)
@installee
def voyage_rattacher(request, pk):
    """Devis Voyage OREOLE enregistré : devis NSIA rattaché et son prix imposé au devis (par le serveur)."""
    iddevis = _entier(request.data.get("iddevis"))
    if not iddevis:
        return Response({"error": "Devis à préciser."}, status=status.HTTP_400_BAD_REQUEST)
    try:
        cotation = voyage.rattacher(pk, iddevis, utilisateur=request.user, bareme_oreole=request.data.get("bareme_oreole"))
    except auto.ErreurCotation as erreur:
        return _erreur_cotation(erreur)
    completer_audit(request, description=f"Prix Voyage NSIA {cotation.police} appliqué au devis", objet_type="devis",
                    objet_id=str(iddevis), apres={"prime_ttc": str(cotation.prime_ttc)})
    return Response({"cotation": voyage.vue(cotation)})


# ------------------------------------------------------------------ émission (confirmation du devis, fiche du contrat)
def _devis_confirme(iddevis):
    from django.db import connection

    with connection.cursor() as cursor:
        cursor.execute("SELECT COALESCE(confirme, FALSE) FROM stddevis WHERE iddevis = %s", [iddevis])
        ligne = cursor.fetchone()
    return None if ligne is None else bool(ligne[0])


@api_view(["GET"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes(REGLAGE)
@installee
def emission_etat(request, iddevis):
    """Police NSIA du devis : émise ou non, champs à compléter pour l'émettre."""
    return Response(emission.etat(iddevis))


@api_view(["POST"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes(REGLAGE)
@parser_classes([MultiPartParser, FormParser, JSONParser])
@installee
def emission_saisie(request, iddevis):
    """Champs de l'émission saisis à la confirmation (données en JSON dans « donnees », pièces en fichiers « cle|champ »)."""
    import json

    brut = request.data.get("donnees")
    try:
        donnees = json.loads(brut) if isinstance(brut, str) else (brut or {})
    except ValueError:
        return Response({"error": "Saisie illisible."}, status=status.HTTP_400_BAD_REQUEST)
    try:
        emission.enregistrer_saisie(iddevis, donnees, {cle: request.FILES[cle] for cle in request.FILES})
    except auto.ErreurCotation as erreur:
        return _erreur_cotation(erreur)
    completer_audit(request, description="Champs de l'émission NSIA saisis", objet_type="devis", objet_id=str(iddevis))
    return Response(emission.etat(iddevis))


@api_view(["POST"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes(REGLAGE)
@installee
def emission_emettre(request, iddevis):
    """Police NSIA d'un contrat confirmé sans elle (passerelle en panne ou émission fermée à la confirmation). Demande
    précédente restée sans réponse sûre (Auto) : renvoyée seulement avec « verifiee » (l'utilisateur a vérifié auprès de
    NSIA que la police n'existe pas), inscrit au journal d'audit."""
    if _devis_confirme(iddevis) is not True:
        return Response({"error": "La police NSIA s'émet à la confirmation du devis."}, status=status.HTTP_400_BAD_REQUEST)
    if not emission.ouverte():
        return Response({"error": "L'émission de polices chez NSIA n'est pas ouverte sur ce serveur.", "code": "bloque"},
                        status=status.HTTP_409_CONFLICT)
    verifiee = str(request.data.get("verifiee") or "").lower() in ("1", "true", "oui")
    try:
        cotation = emission.emettre(iddevis, utilisateur=request.user, apres_confirmation=True, verifiee=verifiee)
    except (auto.ErreurCotation, ErreurNsia) as erreur:
        if verifiee:
            completer_audit(request, description="Police NSIA renvoyée après vérification auprès de NSIA (échec)",
                            objet_type="devis", objet_id=str(iddevis))
        return _erreur_cotation(erreur)
    if cotation is None:
        return Response({"error": "Ce devis n'a pas été coté par NSIA."}, status=status.HTTP_400_BAD_REQUEST)
    completer_audit(request, description=("Police NSIA émise depuis la fiche du contrat, après vérification auprès de NSIA"
                                          if verifiee else "Police NSIA émise depuis la fiche du contrat"),
                    objet_type="devis", objet_id=str(iddevis))
    return Response(emission.etat(iddevis))
