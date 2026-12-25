"""
Appels à la passerelle NSIA : un seul point de passage pour toute l'application.

Chaque appel :
- part avec les en-têtes exigés par NSIA (filiale, langue) et une référence propre au cabinet (en-tête requestId,
  « LEPHARE-… »), qui permet de retrouver l'échange des deux côtés ;
- s'authentifie en Basic avec les accès réglés (nsia/config.py), jamais écrits ailleurs ;
- est refusé sans être envoyé si la route n'est pas dans ROUTES_PERMISES, si la passerelle est fermée, si l'opération
  crée des données chez NSIA et que les écritures ne sont pas permises (nsia/config.py : réglage de l'écran, sinon .env),
  ou si elle émet une police (EMISSIONS) et que l'émission n'est pas ouverte (NSIA_EMISSIONS, réglage du serveur) ;
- est inscrit au journal des échanges (lephare_nsia_echange), corps et réponse masqués : mots de passe, jetons et
  fichiers joints n'y figurent jamais, une réponse trop longue n'y est gardée qu'en aperçu.

Réponse de NSIA (enveloppe vue en recette) : hasError, httpCode, statutCode, statutMessage, requestId, timestamp, data.
Classement du résultat :
- succès : réponse 2xx sans hasError ; la fonction rend `data` ;
- accès refusé : 401 ou 403 ;
- NSIA indisponible : pas de réponse, délai dépassé, 429, 5xx, réponse qui n'est pas du JSON, ou enveloppe en erreur
  avec un httpCode 5xx (partenaire de NSIA en panne) ;
- refus : toute autre erreur (données invalides, règle métier), message de NSIA rendu tel quel.

Les appels se font hors transaction (transaction.atomic) : sinon l'annulation de la transaction effacerait la ligne du
journal avec elle.
"""

import json
import logging
import re
import uuid
import ssl
import threading
from dataclasses import dataclass, field
from pathlib import Path
from time import monotonic

import certifi
import requests
from django.db import connection
from requests.adapters import HTTPAdapter

from .config import configuration, domaines_autorises, hote_autorise
from .models import EchangeNsia

logger = logging.getLogger(__name__)

TAILLE_REPONSE_MAX = 60_000  # caractères gardés au journal pour une réponse ; au-delà, aperçu seulement
TAILLE_TEXTE_MAX = 2_000
# « username », « baseurl » : la liste des filiales Voyage (/voyage/filiales) donne le compte technique de NSIA chez son
# partenaire ; « content_url » : lien de téléchargement d'un certificat Voyage, gardé hors du journal
CLES_SECRETES = ("pass", "motdepasse", "mot_de_passe", "password", "token", "jeton", "secret", "authorization", "apikey",
                 "api_key", "signature", "username", "baseurl", "content_url")
# Racine publique de la chaîne des certificats NSIA, absente de certifi 2022.12.7 (constaté le 2026-12-24 : « self-signed
# certificate in certificate chain ») ; ajoutée aux autorités habituelles, la vérification du certificat reste entière
AUTORITES_NSIA = Path(__file__).resolve().parent / "certificats" / "autorites.pem"

# Seules routes que l'application appelle, avec leur nature : True = crée des données chez NSIA (écriture). La méthode
# HTTP ne suffit pas à le dire : la documentation NSIA annule une commande de QR codes par un GET
# (/commandes/cancel/{reference}). Toute autre route est refusée sans être envoyée ; une route ajoutée ici doit l'être
# avec sa nature lue dans la documentation.
ROUTES_PERMISES = {
    "/api/produit/getProduits": False,
    "/api/produit/getCategories": False,
    "/api/produit/getOffres": False,
    "/api/produit/getFormulaire": False,
    "/api/produit/cotation": True,  # chaque cotation crée ou modifie un devis chez NSIA
    "/api/produit/contrat": True,  # émission de la police ferme (guide NSIA, étape 4 : même corps que la cotation)
    "/voyage/filiales": False,
    "/voyage/plans": False,
    "/voyage/devis": True,  # chaque devis Voyage est enregistré par le partenaire de NSIA (quote_code valable 2 jours)
    "/voyage/souscription": True,  # police Voyage émise
    "/voyage/polices/{id}": False,
    "/voyage/polices/{id}/certificat": False,
}
# Routes qui émettent une police : refusées tant que l'émission n'est pas ouverte sur le serveur (NSIA_EMISSIONS), même
# quand les écritures (cotations, devis) sont permises
EMISSIONS = {"/api/produit/contrat", "/voyage/souscription"}
# Paramètre d'une route (« {id} ») : identifiant sans « / » ni caractère spécial
_PARAMETRE = r"[A-Za-z0-9_.:-]{1,80}"
_MODELES = [(re.compile("^" + re.escape(modele).replace(re.escape("{id}"), _PARAMETRE) + "$"), modele)
            for modele in ROUTES_PERMISES if "{" in modele]
# En-têtes qu'un appelant ne peut pas remplacer
ENTETES_RESERVES = {"authorization", "filiale", "langue", "requestid", "host", "cookie"}


def route_permise(chemin):
    """Modèle de ROUTES_PERMISES auquel répond le chemin, ou None (route refusée)."""
    if chemin in ROUTES_PERMISES:
        return chemin
    return next((modele for motif, modele in _MODELES if motif.match(chemin or "")), None)


# ------------------------------------------------------------------ connexion HTTPS
class _AdaptateurNsia(HTTPAdapter):
    """Autorités de certifi + racine de NSIA (+ fichier NSIA_CERTIFICATS s'il est réglé), nom du serveur vérifié."""

    def __init__(self, fichier_supplementaire="", **options):
        self._fichier = fichier_supplementaire
        super().__init__(**options)

    def _contexte(self):
        contexte = ssl.create_default_context(cafile=certifi.where())
        contexte.load_verify_locations(cafile=str(AUTORITES_NSIA))
        if self._fichier:
            contexte.load_verify_locations(cafile=self._fichier)
        return contexte

    def init_poolmanager(self, *args, **options):
        options["ssl_context"] = self._contexte()
        return super().init_poolmanager(*args, **options)


_sessions = {}
_verrou = threading.Lock()


def _session(cfg):
    """Une session par réglage d'autorités, réutilisée (connexions gardées ouvertes entre deux appels)."""
    cle = cfg.certificats
    with _verrou:
        if cle not in _sessions:
            session = requests.Session()
            session.mount("https://", _AdaptateurNsia(cfg.certificats))
            _sessions[cle] = session
        return _sessions[cle]


class ErreurNsia(Exception):
    """Échec d'un appel : `message` est affichable, `resultat` dit pourquoi (EchangeNsia.RESULTATS)."""

    resultat = EchangeNsia.REFUS

    def __init__(self, message, *, code="", statut_http=None, details=None, echange=None):
        super().__init__(message)
        self.message = message
        self.code = code
        self.statut_http = statut_http
        self.details = details
        self.echange = echange

    @property
    def indisponible(self):
        """NSIA ne répond pas : l'écran peut passer au calcul OREOLE en le signalant."""
        return self.resultat in (EchangeNsia.INDISPONIBLE, EchangeNsia.ACCES, EchangeNsia.BLOQUE)


class NsiaRefus(ErreurNsia):
    resultat = EchangeNsia.REFUS


class NsiaIndisponible(ErreurNsia):
    resultat = EchangeNsia.INDISPONIBLE


class NsiaAcces(ErreurNsia):
    resultat = EchangeNsia.ACCES


class NsiaBloque(ErreurNsia):
    resultat = EchangeNsia.BLOQUE


@dataclass
class ReponseNsia:
    data: object
    code: str = ""
    message: str = ""
    requete_nsia: str = ""
    trace: str = ""
    echange: int = None
    entete: dict = field(default_factory=dict)


# ------------------------------------------------------------------ masquage du journal
def _cle_secrete(cle):
    cle = str(cle).lower()
    return any(mot in cle for mot in CLES_SECRETES)


def masquer(valeur):
    """Copie journalisable : secrets remplacés, fichiers joints (data:…;base64) résumés, textes longs coupés."""
    if isinstance(valeur, dict):
        return {cle: ("***" if _cle_secrete(cle) else masquer(v)) for cle, v in valeur.items()}
    if isinstance(valeur, (list, tuple)):
        return [masquer(v) for v in valeur]
    if isinstance(valeur, str):
        if valeur.startswith("data:") and ";base64," in valeur[:80]:
            return f"[fichier joint, {len(valeur)} caractères]"
        if len(valeur) > TAILLE_TEXTE_MAX:
            return valeur[:TAILLE_TEXTE_MAX] + f"… [{len(valeur)} caractères]"
    return valeur


def _pour_journal(valeur):
    if valeur is None:
        return None
    masque = masquer(valeur)
    try:
        texte = json.dumps(masque, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        return {"apercu": str(masque)[:TAILLE_TEXTE_MAX]}
    if len(texte) <= TAILLE_REPONSE_MAX:
        return masque
    nombre = len(masque) if isinstance(masque, list) else None
    return {"tronque": True, "taille": len(texte), "elements": nombre, "apercu": texte[:TAILLE_TEXTE_MAX]}


def _nom(utilisateur):
    if not utilisateur or not getattr(utilisateur, "is_authenticated", False):
        return None, ""
    nom = (getattr(utilisateur, "name", "") or (utilisateur.get_full_name() if hasattr(utilisateur, "get_full_name") else "")
           or getattr(utilisateur, "email", "") or "")
    return utilisateur.pk, str(nom)[:150]


def _route(chemin, params):
    if not params:
        return chemin[:300]
    texte = "&".join(f"{cle}={'***' if _cle_secrete(cle) else valeur}" for cle, valeur in params.items())
    return f"{chemin}?{texte}"[:300]


def _journaliser(**valeurs):
    try:
        return EchangeNsia.objects.create(**valeurs).pk
    except Exception:  # le journal ne doit jamais masquer la réponse de NSIA : l'incident reste dans les journaux du serveur
        logger.exception("Échange NSIA non journalisé (%s %s)", valeurs.get("methode"), valeurs.get("route"))
        return None


def _message_refus(contenu, statut_http):
    if isinstance(contenu, dict):
        for cle in ("statutMessage", "message", "error", "detail"):
            texte = contenu.get(cle)
            if isinstance(texte, str) and texte.strip():
                details = contenu.get("data") if cle == "statutMessage" else None
                if isinstance(details, (list, dict)) and details:
                    return f"{texte.strip()} : {json.dumps(masquer(details), ensure_ascii=False, default=str)[:500]}"
                return texte.strip()
            if isinstance(texte, list) and texte:
                return " ; ".join(str(t) for t in texte)[:500]
    return f"NSIA a refusé la demande (code HTTP {statut_http})."


# ------------------------------------------------------------------ appel
def appeler(operation, methode, chemin, *, params=None, corps=None, ecriture=None, objet="", idobjet=None, utilisateur=None,
            session=None, entetes=None):
    """Appelle NSIA et rend ReponseNsia ; lève ErreurNsia (NsiaRefus, NsiaIndisponible, NsiaAcces, NsiaBloque) sinon.
    `entetes` : en-têtes propres à un service (Voyage : x-country, x-quote-mode, accept-language), sans remplacer ceux
    de la passerelle."""
    cfg = configuration()
    methode = methode.upper()
    modele = route_permise(chemin)
    permise = modele is not None
    emission = modele in EMISSIONS
    # Écriture si la route l'est, si l'appelant le dit ou, faute de mieux, si la méthode n'est pas GET
    ecriture = bool(ROUTES_PERMISES.get(modele)) or (methode != "GET" if ecriture is None else bool(ecriture))
    reference = f"LEPHARE-{uuid.uuid4().hex[:24]}"
    idoperateur, operateur = _nom(utilisateur)
    commun = {
        "environnement": cfg.environnement, "operation": operation[:60], "methode": methode, "route": _route(chemin, params),
        "ecriture": ecriture, "reference": reference, "envoi": _pour_journal(corps), "objet": objet[:40], "idobjet": idobjet,
        "idoperateur": idoperateur, "operateur": operateur,
    }
    if connection.in_atomic_block:
        logger.warning("Appel NSIA %s fait dans une transaction : le journal suivra son sort", operation)

    if not permise:
        message = f"Opération NSIA non permise par OREOLE : {chemin[:120]}."
        echange = _journaliser(resultat=EchangeNsia.BLOQUE, message=message, **commun)
        raise NsiaBloque(message, echange=echange)
    if not cfg.utilisable:
        message = ("La passerelle NSIA est fermée (Administration > Passerelle NSIA > Accès à NSIA)." if cfg.configuree
                   else "La passerelle NSIA n'est pas réglée : " + ", ".join(cfg.manques())
                   + " à renseigner (Administration > Passerelle NSIA > Accès à NSIA).")
        echange = _journaliser(resultat=EchangeNsia.BLOQUE, message=message, **commun)
        raise NsiaBloque(message, echange=echange)
    if not hote_autorise(cfg.url):
        message = ("Adresse de la passerelle refusée : elle doit être une adresse https d'un domaine de NSIA ("
                   + ", ".join(domaines_autorises()) + ").")
        echange = _journaliser(resultat=EchangeNsia.BLOQUE, message=message, **commun)
        raise NsiaBloque(message, echange=echange)
    if ecriture and not cfg.ecritures:
        message = "Les opérations qui créent des données chez NSIA ne sont pas permises (Accès à NSIA > Écritures chez NSIA)."
        echange = _journaliser(resultat=EchangeNsia.BLOQUE, message=message, **commun)
        raise NsiaBloque(message, echange=echange)
    if emission and not cfg.emissions:
        message = "L'émission de polices chez NSIA n'est pas ouverte sur ce serveur (réglage NSIA_EMISSIONS)."
        echange = _journaliser(resultat=EchangeNsia.BLOQUE, message=message, **commun)
        raise NsiaBloque(message, echange=echange)

    supplementaires = {str(cle): str(valeur) for cle, valeur in (entetes or {}).items()
                       if str(cle).lower() not in ENTETES_RESERVES and valeur not in (None, "")}
    entetes = {**supplementaires, "filiale": cfg.filiale, "langue": cfg.langue, "requestId": reference,
               "Accept": "application/json"}
    debut = monotonic()
    try:
        reponse = (session or _session(cfg)).request(
            methode, cfg.url + chemin, params=params, json=corps, headers=entetes,
            auth=(cfg.identifiant, cfg.mot_de_passe), timeout=(10, cfg.delai), allow_redirects=False,
        )
    except requests.Timeout:
        message = f"NSIA n'a pas répondu dans le délai de {cfg.delai} secondes."
        echange = _journaliser(resultat=EchangeNsia.INDISPONIBLE, message=message,
                               duree_ms=int((monotonic() - debut) * 1000), **commun)
        raise NsiaIndisponible(message, echange=echange)
    except requests.exceptions.SSLError as erreur:
        message = "Le certificat de la passerelle NSIA n'a pas pu être vérifié : connexion refusée par sécurité."
        echange = _journaliser(resultat=EchangeNsia.INDISPONIBLE, message=f"{message} {str(erreur)[:300]}",
                               duree_ms=int((monotonic() - debut) * 1000), **commun)
        raise NsiaIndisponible(message, echange=echange)
    except requests.RequestException as erreur:
        message = "NSIA est injoignable (réseau ou adresse de la passerelle)."
        echange = _journaliser(resultat=EchangeNsia.INDISPONIBLE, message=f"{message} {type(erreur).__name__}",
                               duree_ms=int((monotonic() - debut) * 1000), **commun)
        raise NsiaIndisponible(message, echange=echange)

    duree = int((monotonic() - debut) * 1000)
    statut = reponse.status_code
    trace = (reponse.headers.get("X-Trace-Id") or "")[:80]
    try:
        contenu = reponse.json()
    except ValueError:
        contenu = None
    enveloppe = contenu if isinstance(contenu, dict) and "hasError" in contenu else None
    code = str((enveloppe or {}).get("statutCode") or "")[:60]
    requete_nsia = str((enveloppe or {}).get("requestId") or "")[:80]
    http_interne = (enveloppe or {}).get("httpCode")

    if 300 <= statut < 400:  # redirection jamais suivie : les accès ne partent que vers l'adresse réglée
        resultat, classe = EchangeNsia.INDISPONIBLE, NsiaIndisponible
        message = f"NSIA a répondu par une redirection (code HTTP {statut}), non suivie."
    elif statut in (401, 403):
        resultat, classe = EchangeNsia.ACCES, NsiaAcces
        message = "NSIA refuse les accès (identifiant, mot de passe ou adresse du serveur non autorisée)."
    elif statut >= 500 or statut == 429 or contenu is None or (
            enveloppe and enveloppe.get("hasError") and isinstance(http_interne, int) and http_interne >= 500):
        resultat, classe = EchangeNsia.INDISPONIBLE, NsiaIndisponible
        message = (_message_refus(contenu, statut) if enveloppe and enveloppe.get("statutMessage")
                   else f"NSIA ne répond pas correctement (code HTTP {statut}).")
    elif statut >= 400 or (enveloppe and enveloppe.get("hasError")):
        resultat, classe = EchangeNsia.REFUS, NsiaRefus
        message = _message_refus(contenu, statut)
    else:
        resultat, classe = EchangeNsia.SUCCES, None
        message = str((enveloppe or {}).get("statutMessage") or "")

    echange = _journaliser(resultat=resultat, statut_http=statut, code_nsia=code, message=message[:4000],
                           requete_nsia=requete_nsia, trace=trace, duree_ms=duree, reponse=_pour_journal(contenu), **commun)
    if classe:
        raise classe(message, code=code, statut_http=statut, details=masquer((enveloppe or {}).get("data")), echange=echange)
    data = enveloppe.get("data") if enveloppe is not None else contenu
    entete = {cle: enveloppe.get(cle) for cle in ("httpCode", "statutCode", "statutMessage", "requestId", "timestamp")} if enveloppe else {}
    return ReponseNsia(data=data, code=code, message=message, requete_nsia=requete_nsia, trace=trace, echange=echange,
                       entete=entete)


def lire(operation, chemin, params=None, **options):
    return appeler(operation, "GET", chemin, params=params, ecriture=False, **options)


# ------------------------------------------------------------------ état de la passerelle
def etat():
    """Dernier succès, dernier échec et disponibilité, d'après les derniers appels réellement envoyés."""
    cfg = configuration()
    envoyes = EchangeNsia.objects.filter(environnement=cfg.environnement).exclude(resultat=EchangeNsia.BLOQUE)
    dernier = envoyes.order_by("-id").first()
    succes = envoyes.filter(resultat=EchangeNsia.SUCCES).order_by("-id").first()
    echec = envoyes.filter(resultat__in=(EchangeNsia.INDISPONIBLE, EchangeNsia.ACCES)).order_by("-id").first()
    disponible = None
    panne_depuis = None
    if dernier is not None:
        disponible = dernier.resultat in (EchangeNsia.SUCCES, EchangeNsia.REFUS)
        if not disponible:
            avant = envoyes.filter(resultat__in=(EchangeNsia.SUCCES, EchangeNsia.REFUS)).order_by("-id").first()
            premier = envoyes.filter(id__gt=avant.id if avant else 0).order_by("id").first()
            panne_depuis = premier.date if premier else dernier.date
    return {
        "configuration": cfg.publique(),
        "disponible": disponible if cfg.utilisable else False,
        "panne_depuis": panne_depuis,
        "dernier_appel": dernier.date if dernier else None,
        "dernier_succes": succes.date if succes else None,
        "dernier_echec": ({"date": echec.date, "message": echec.message, "resultat": echec.resultat} if echec else None),
    }


def tester(utilisateur=None, session=None):
    """Appel de lecture le plus léger (liste des produits) : vérifie adresse, accès et réponse."""
    reponse = lire("produit.produits", "/api/produit/getProduits", utilisateur=utilisateur, session=session)
    produits = reponse.data if isinstance(reponse.data, list) else []
    return {"produits": [{"code": p.get("code"), "libelle": p.get("libelle")} for p in produits if isinstance(p, dict)],
            "trace": reponse.trace, "echange": reponse.echange}
