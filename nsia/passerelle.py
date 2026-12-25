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
from urllib3.exceptions import NewConnectionError, ProxyError

from .config import configuration, discordance, domaines_autorises, hote_autorise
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
    # Polices Voyage créées par le compte du cabinet sur une période (POST, lecture seule) : retrouve une souscription
    # restée sans réponse avant de la renvoyer (recette du 2026-12-25 : seules les polices du compte sont rendues)
    "/voyage/polices/recherche": False,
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
    """Échec d'un appel : `message` est affichable, `resultat` dit pourquoi (EchangeNsia.RESULTATS). `incertaine` : une
    écriture partie chez NSIA dont l'issue n'est pas connue (délai dépassé après l'envoi, connexion coupée, erreur
    serveur) ; NSIA a pu la faire, elle ne se renvoie pas sans vérification (recette du 2026-12-25 : NSIA ne
    dédoublonne ni une cotation au même requestId, ni une souscription Voyage au même devis)."""

    resultat = EchangeNsia.REFUS

    def __init__(self, message, *, code="", statut_http=None, details=None, echange=None, incertaine=False):
        super().__init__(message)
        self.message = message
        self.code = code
        self.statut_http = statut_http
        self.details = details
        self.echange = echange
        self.incertaine = incertaine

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


def _erreurs_partenaire(contenu):
    """Corps `errors` d'un refus hors enveloppe NSIA : Cover-Edge (Voyage) répond en 422 {"message": "Validation Voyage
    [CI] échouée", "errors": {"error_reason", "error_description", "request_id", …}} (constaté en recette le 2026-12-25)."""
    erreurs = contenu.get("errors") if isinstance(contenu, dict) and "hasError" not in contenu else None
    return erreurs if isinstance(erreurs, (dict, list, str)) and erreurs else None


# Champs des demandes Voyage (guide : devis et souscription) nommés en français dans les refus par champ
LIBELLES_CHAMPS = {"quote_code": "devis NSIA", "title": "civilité", "first_name": "prénoms", "last_name": "nom",
                   "birth_date": "date de naissance", "email": "e-mail", "passport_number": "numéro de passeport",
                   "phone_number": "téléphone", "residence_country": "pays de résidence", "policy_holder": "souscripteur",
                   "beneficiaries": "voyageur", "start_date": "date de départ", "end_date": "date de retour",
                   "destination": "destination", "category": "catégorie", "oldest_traveler_age": "âge du voyageur",
                   "country": "filiale", "language_code": "langue"}


def _libelle_champ(champ):
    """« policy_holder.passport_number » : « numéro de passeport du souscripteur »."""
    morceaux = [m for m in re.split(r"[.\[\]]+", str(champ)) if m and not m.isdigit()]
    if not morceaux:
        return str(champ)
    libelle = LIBELLES_CHAMPS.get(morceaux[-1], morceaux[-1])
    proprietaire = next((LIBELLES_CHAMPS[m] for m in reversed(morceaux[:-1]) if m in LIBELLES_CHAMPS), "")
    return f"{libelle} du {proprietaire}" if proprietaire else libelle


def _motif_partenaire(erreurs):
    """Motif lisible d'un corps `errors` : description du partenaire (Cover-Edge) ou messages par champ. Un champ secret
    (mot de passe, jeton) n'est jamais repris ; un champ connu (passeport…) l'est sous son nom français."""
    if isinstance(erreurs, str):
        return erreurs.strip()[:300]
    if isinstance(erreurs, list):
        return " ; ".join(m for m in (_motif_partenaire(e) for e in erreurs[:5]) if m)
    if not isinstance(erreurs, dict):
        return ""
    description = erreurs.get("error_description") or erreurs.get("description")
    if isinstance(description, str) and description.strip():
        return description.strip()[:500]
    lignes = []
    for champ, messages in erreurs.items():
        dernier = re.split(r"[.\[\]]+", str(champ).strip(".[]"))[-1]
        if champ in ("request_id", "context", "error", "error_reason", "fe_code_error") or (
                _cle_secrete(champ) and dernier not in LIBELLES_CHAMPS):
            continue
        valeurs = messages if isinstance(messages, list) else [messages]
        texte = ", ".join(str(m).strip()[:200] for m in valeurs if isinstance(m, (str, int, float)) and str(m).strip())
        if texte:
            lignes.append(f"{_libelle_champ(champ)} : {texte}")
    return " ; ".join(lignes[:8])


# Codes rendus par la passerelle à la place d'une phrase (statutMessage), dits en français
CODES_STATUT = {"cotation.invalide": "NSIA refuse les données envoyées", "contrat.invalide": "NSIA refuse les données envoyées"}


def _statut_lisible(texte):
    texte = texte.strip()
    return CODES_STATUT.get(texte, texte)


def _erreurs_par_champ(details):
    """Erreurs [{champ, message}] de la passerelle en clair : « numeroChassis : 17 caractères ; pieceIdentite : Pièce
    d'identité requise » (champ réduit à son nom, sans « risques[0].champs. »)."""
    lignes = []
    for erreur in (details if isinstance(details, list) else [details])[:8]:
        if isinstance(erreur, str) and erreur.strip():
            lignes.append(erreur.strip()[:200])
        if not isinstance(erreur, dict):
            continue
        message = str(erreur.get("message") or "").strip()[:200]
        champ = re.split(r"[.\[\]]+", str(erreur.get("champ") or "").strip(".[] "))[-1]
        if message and champ and champ.lower() not in message.lower():
            lignes.append(f"{champ} : {message}")
        elif message or champ:
            lignes.append(message or champ)
    return " ; ".join(lignes)


def _erreur_sans_motif(contenu):
    """Erreur par défaut du serveur de NSIA derrière la passerelle (EVO : {timestamp, status, error, path}), sans motif."""
    return (isinstance(contenu, dict) and {"status", "error", "path"} <= set(contenu) and "hasError" not in contenu
            and not str(contenu.get("message") or "").strip())


def _message_refus(contenu, statut_http):
    if _erreur_sans_motif(contenu):
        return (f"Le système de NSIA a refusé la demande sans en donner le motif (code HTTP {statut_http}) : "
                "refus à signaler à NSIA.")
    if isinstance(contenu, dict):
        motif = _motif_partenaire(_erreurs_partenaire(contenu))
        for cle in ("statutMessage", "message", "error", "detail"):
            texte = contenu.get(cle)
            if isinstance(texte, str) and texte.strip():
                details = contenu.get("data") if cle == "statutMessage" else None
                if isinstance(details, (list, dict)) and details:
                    lisibles = (_erreurs_par_champ(masquer(details))
                                or (_motif_partenaire(details) if isinstance(details, dict) else ""))
                    if lisibles:
                        return f"{_statut_lisible(texte)} : {lisibles}"[:800]
                    return f"{texte.strip()} : {json.dumps(masquer(details), ensure_ascii=False, default=str)[:500]}"
                if cle == "statutMessage":
                    return _statut_lisible(texte)
                if motif:
                    return f"{texte.strip().rstrip('.')}. Motif donné par NSIA : {motif}"[:800]
                return texte.strip()
            if isinstance(texte, list) and texte:
                return " ; ".join(str(t) for t in texte)[:500]
        if motif:
            return f"NSIA a refusé la demande (code HTTP {statut_http}). Motif donné par NSIA : {motif}"[:800]
    return f"NSIA a refusé la demande (code HTTP {statut_http})."


def _jamais_partie(erreur):
    """Erreur réseau survenue avant que la demande parte : connexion impossible (nom inconnu, connexion refusée, proxy),
    adresse invalide. Toute autre coupure (connexion fermée par NSIA, réponse interrompue) a pu suivre l'envoi."""
    if isinstance(erreur, (requests.exceptions.InvalidURL, requests.exceptions.MissingSchema,
                           requests.exceptions.InvalidSchema, requests.exceptions.InvalidHeader)):
        return True
    if isinstance(erreur, requests.ConnectionError):
        raison = getattr(erreur.args[0], "reason", None) if erreur.args else None
        return isinstance(raison, (NewConnectionError, ProxyError))
    return False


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
    if discordance(cfg.environnement, cfg.url):
        message = discordance(cfg.environnement, cfg.url)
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
    except requests.Timeout as erreur:
        partie = not isinstance(erreur, requests.ConnectTimeout)
        message = (f"NSIA n'a pas répondu dans le délai de {cfg.delai} secondes." if partie
                   else "NSIA est injoignable : connexion impossible dans le délai de 10 secondes.")
        echange = _journaliser(resultat=EchangeNsia.INDISPONIBLE, message=message,
                               duree_ms=int((monotonic() - debut) * 1000), **commun)
        raise NsiaIndisponible(message, echange=echange, incertaine=ecriture and partie)
    except requests.exceptions.SSLError as erreur:
        message = "Le certificat de la passerelle NSIA n'a pas pu être vérifié : connexion refusée par sécurité."
        echange = _journaliser(resultat=EchangeNsia.INDISPONIBLE, message=f"{message} {str(erreur)[:300]}",
                               duree_ms=int((monotonic() - debut) * 1000), **commun)
        raise NsiaIndisponible(message, echange=echange)
    except requests.RequestException as erreur:
        partie = not _jamais_partie(erreur)
        message = ("La connexion avec NSIA a été coupée avant sa réponse." if partie
                   else "NSIA est injoignable (réseau ou adresse de la passerelle).")
        echange = _journaliser(resultat=EchangeNsia.INDISPONIBLE, message=f"{message} {type(erreur).__name__}",
                               duree_ms=int((monotonic() - debut) * 1000), **commun)
        raise NsiaIndisponible(message, echange=echange, incertaine=ecriture and partie)

    duree = int((monotonic() - debut) * 1000)
    statut = reponse.status_code
    trace = (reponse.headers.get("X-Trace-Id") or "")[:80]
    try:
        contenu = reponse.json()
    except ValueError:
        contenu = None
    enveloppe = contenu if isinstance(contenu, dict) and "hasError" in contenu else None
    erreurs = _erreurs_partenaire(contenu)
    premiere = (erreurs[0] if isinstance(erreurs, list) else erreurs) if erreurs else None
    premiere = premiere if isinstance(premiere, dict) else {}
    code = str((enveloppe or {}).get("statutCode") or premiere.get("error_reason") or "")[:60]
    requete_nsia = str((enveloppe or {}).get("requestId") or premiere.get("request_id") or "")[:80]
    http_interne = (enveloppe or {}).get("httpCode")
    partenaire_en_panne = bool(enveloppe and enveloppe.get("hasError") and isinstance(http_interne, int) and http_interne >= 500)
    incertaine = False

    if 300 <= statut < 400:  # redirection jamais suivie : les accès ne partent que vers l'adresse réglée
        resultat, classe = EchangeNsia.INDISPONIBLE, NsiaIndisponible
        message = f"NSIA a répondu par une redirection (code HTTP {statut}), non suivie."
    elif statut in (401, 403):
        resultat, classe = EchangeNsia.ACCES, NsiaAcces
        message = "NSIA refuse les accès (identifiant, mot de passe ou adresse du serveur non autorisée)."
    elif statut >= 500 or statut == 429 or contenu is None or partenaire_en_panne:
        resultat, classe = EchangeNsia.INDISPONIBLE, NsiaIndisponible
        message = (_message_refus(contenu, statut) if enveloppe and enveloppe.get("statutMessage")
                   else f"NSIA ne répond pas correctement (code HTTP {statut}).")
        # Erreur du serveur (de la passerelle ou de son partenaire) ou réponse illisible à une demande acceptée : la demande
        # a pu être faite ; trop de demandes (429) ou refus illisible (4xx) : elle ne l'a pas été
        incertaine = ecriture and (statut >= 500 or partenaire_en_panne or (contenu is None and statut < 400))
    elif statut >= 400 and _erreur_sans_motif(contenu):
        # Erreur par défaut du serveur de NSIA derrière la passerelle (EVO), sans motif (recette du 2026-12-25) : rien à
        # corriger par l'utilisateur, traitée comme une panne (bascule sur OREOLE signalée, police NSIA à émettre ensuite)
        resultat, classe = EchangeNsia.INDISPONIBLE, NsiaIndisponible
        message = _message_refus(contenu, statut)
    elif statut >= 400 or (enveloppe and enveloppe.get("hasError")):
        resultat, classe = EchangeNsia.REFUS, NsiaRefus
        message = _message_refus(contenu, statut)
    else:
        resultat, classe = EchangeNsia.SUCCES, None
        message = str((enveloppe or {}).get("statutMessage") or "")

    echange = _journaliser(resultat=resultat, statut_http=statut, code_nsia=code, message=message[:4000],
                           requete_nsia=requete_nsia, trace=trace, duree_ms=duree, reponse=_pour_journal(contenu), **commun)
    if classe:
        details = (enveloppe or {}).get("data") if enveloppe is not None else erreurs
        raise classe(message, code=code, statut_http=statut, details=masquer(details), echange=echange, incertaine=incertaine)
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
