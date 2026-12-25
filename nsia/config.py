"""
Réglages de la passerelle NSIA.

Accès saisis à l'écran (Administration > Passerelle NSIA > État > Accès à NSIA, table lephare_nsia_reglage) : dès qu'ils ont
été enregistrés une fois, ils s'appliquent en entier (environnement, adresse, identifiant, mot de passe chiffré, code
intermédiaire, passerelle ouverte, écritures permises). Avant cela, les variables de .env (uranus/settings.py) s'appliquent :
- NSIA_ACTIF : 1 pour ouvrir la passerelle (défaut 0 : aucun appel n'est fait) ;
- NSIA_ENVIRONNEMENT : « recette » ou « production » (défaut recette) ;
- NSIA_URL : adresse de base de l'environnement choisi, sans « / » final ;
- NSIA_IDENTIFIANT, NSIA_MOT_DE_PASSE : accès transmis par NSIA pour cet environnement ;
- NSIA_ECRITURES : 1 pour permettre les opérations qui créent ou modifient des données chez NSIA (cotation, émission,
  encaissement, sinistre). Défaut 0 : seules les lectures passent, quel que soit l'environnement ;
- NSIA_INTERMEDIAIRE : code intermédiaire du cabinet chez NSIA, envoyé avec les cotations.
Toujours dans .env (réglages techniques) :
- NSIA_FILIALE (défaut CI), NSIA_LANGUE (défaut fr) : en-têtes envoyés à chaque appel ;
- NSIA_DELAI : attente maximale d'une réponse, en secondes (défaut 30) ;
- NSIA_EMISSIONS : 1 pour permettre l'émission de polices chez NSIA (contrat Auto, souscription Voyage), en plus des
  écritures. Défaut 0 : cotations et devis peuvent être permis sans qu'aucune police ne soit émise. Réglage du serveur
  seulement, jamais de l'écran : ouvrir l'émission est une décision du cabinet, pas d'un utilisateur ;
- NSIA_DOMAINES : domaines où la passerelle peut être jointe, séparés par des virgules (défaut nsiaholdingassurances.com) ;
  une adresse saisie à l'écran hors de ces domaines est refusée, et aucun appel n'y part ;
- NSIA_CERTIFICATS : fichier PEM d'autorités à ajouter (seulement si NSIA change d'autorité de certification) ; la racine
  actuelle de NSIA est déjà livrée (nsia/certificats/autorites.pem).

Le mot de passe n'est jamais renvoyé à l'écran, ni écrit au journal des échanges ou d'audit, ni recopié dans le code.
"""

import logging
import re
from dataclasses import dataclass, replace
from urllib.parse import urlparse

from urllib3.exceptions import LocationParseError
from urllib3.util import parse_url

from django.conf import settings

logger = logging.getLogger(__name__)

ENVIRONNEMENTS = ("recette", "production")
ECRAN = "ecran"
FICHIER = "env"


def _oui(valeur):
    return str(valeur or "").strip().lower() in {"1", "true", "oui", "yes", "on"}


@dataclass(frozen=True)
class ConfigurationNsia:
    actif: bool
    environnement: str
    url: str
    identifiant: str
    mot_de_passe: str
    filiale: str
    langue: str
    delai: int
    ecritures: bool
    intermediaire: str
    certificats: str = ""
    emissions: bool = False
    source: str = FICHIER
    mot_de_passe_illisible: bool = False
    intermediaire_invalide: bool = False  # le mot de passe avait été saisi à la place du code : jamais envoyé

    @property
    def configuree(self):
        """Adresse et accès renseignés : un appel est possible."""
        return bool(self.url and self.identifiant and self.mot_de_passe)

    @property
    def utilisable(self):
        return self.actif and self.configuree

    def manques(self):
        """Réglages absents, nommés sans leur valeur."""
        manque = []
        if not self.url:
            manque.append("l'adresse de la passerelle")
        if not self.identifiant:
            manque.append("l'identifiant")
        if not self.mot_de_passe:
            manque.append("le mot de passe (illisible : à ressaisir)" if self.mot_de_passe_illisible else "le mot de passe")
        return manque

    def publique(self):
        """Ce qui peut être affiché à qui consulte la passerelle : ni adresse, ni identifiant, ni mot de passe."""
        return {
            "actif": self.actif,
            "configuree": self.configuree,
            "environnement": self.environnement,
            "filiale": self.filiale,
            "langue": self.langue,
            "delai": self.delai,
            "ecritures": self.ecritures,
            "emissions": self.ecritures and self.emissions,
            "intermediaire_renseigne": bool(self.intermediaire),
            "certificats_supplementaires": bool(self.certificats),
            "source": self.source,
            "manques": self.manques(),
        }


_NOM_DE_DOMAINE = re.compile(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+")


def domaines_autorises():
    valeur = str(getattr(settings, "NSIA_DOMAINES", "") or "nsiaholdingassurances.com")
    return [d.strip().strip(".").lower() for d in valeur.split(",") if d.strip().strip(".")]


def hote_autorise(url):
    """Adresse https d'un domaine NSIA autorisé, sans identifiant ni mot de passe dans l'adresse. L'hôte est relu par
    l'analyseur qui envoie la requête (urllib3, sous requests) : une adresse que les deux lisent différemment (barre
    oblique inverse, espace, caractère de contrôle) ou un hôte qui n'est pas un nom de domaine strict est refusé."""
    url = str(url or "")
    if "\\" in url or any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in url):
        return False
    try:
        morceaux = urlparse(url)
        hote = (morceaux.hostname or "").rstrip(".").lower()
        morceaux.port  # port invalide : ValueError
        hote_envoi = (parse_url(url).host or "").rstrip(".").lower()
    except (ValueError, LocationParseError):
        return False
    if morceaux.scheme != "https" or morceaux.username or morceaux.password:
        return False
    if hote != hote_envoi or not _NOM_DE_DOMAINE.fullmatch(hote):
        return False
    return any(hote == d or hote.endswith("." + d) for d in domaines_autorises())


# Préfixe de l'adresse de chaque environnement dans la documentation NSIA (guide de démarrage : recette
# apitest.nsiaholdingassurances.com, production apiprod.nsiaholdingassurances.com)
PREFIXES_ENVIRONNEMENT = {"recette": "apitest.", "production": "apiprod."}


def discordance(environnement, url):
    """Message si l'adresse est celle de l'autre environnement de NSIA (recette réglée sur l'adresse de production, ou
    l'inverse) : l'écran dirait « Recette » pendant que les données partent en production. Adresse inconnue : rien."""
    hote = (urlparse(str(url or "")).hostname or "").lower()
    autre = next((nom for nom, prefixe in PREFIXES_ENVIRONNEMENT.items() if nom != environnement and hote.startswith(prefixe)), "")
    if not autre:
        return ""
    return (f"L'adresse réglée est celle de la {autre} de NSIA alors que l'environnement choisi est la {environnement} : "
            "corrigez l'un ou l'autre (Administration > Passerelle NSIA > Accès à NSIA).")


def reglage_enregistre():
    """Ligne saisie à l'écran, ou None (pas encore enregistrée, table absente, base indisponible)."""
    try:
        from .models import ReglageNsia

        return ReglageNsia.objects.order_by("id").first()
    except Exception:  # table pas encore créée (migration nsia 0002) : .env s'applique
        logger.debug("Accès NSIA de l'écran non lus", exc_info=True)
        return None


def _environnement(valeur):
    valeur = str(valeur or "recette").strip().lower()
    return valeur if valeur in ENVIRONNEMENTS else "recette"


def _sans_mot_de_passe_en_code(cfg):
    """Mot de passe saisi dans le champ du code intermédiaire : code ignoré, jamais envoyé, affiché ni journalisé."""
    if cfg.intermediaire and cfg.mot_de_passe and cfg.intermediaire == cfg.mot_de_passe.strip():
        return replace(cfg, intermediaire="", intermediaire_invalide=True)
    return cfg


def configuration():
    try:
        delai = max(5, min(int(getattr(settings, "NSIA_DELAI", 30) or 30), 180))
    except (TypeError, ValueError):
        delai = 30
    technique = {
        "filiale": str(getattr(settings, "NSIA_FILIALE", "CI") or "CI").strip().upper(),
        "langue": str(getattr(settings, "NSIA_LANGUE", "fr") or "fr").strip().lower(),
        "delai": delai,
        "certificats": str(getattr(settings, "NSIA_CERTIFICATS", "") or "").strip(),
        "emissions": _oui(getattr(settings, "NSIA_EMISSIONS", 0)),
    }
    ligne = reglage_enregistre()
    if ligne is not None:
        from .secret import dechiffrer

        mot_de_passe = dechiffrer(ligne.mot_de_passe_chiffre)
        return _sans_mot_de_passe_en_code(ConfigurationNsia(
            actif=bool(ligne.actif), environnement=_environnement(ligne.environnement),
            url=(ligne.url or "").strip().rstrip("/"), identifiant=(ligne.identifiant or "").strip(),
            mot_de_passe=mot_de_passe or "", ecritures=bool(ligne.ecritures), intermediaire=(ligne.intermediaire or "").strip(),
            source=ECRAN, mot_de_passe_illisible=mot_de_passe is None, **technique,
        ))
    return _sans_mot_de_passe_en_code(ConfigurationNsia(
        actif=_oui(getattr(settings, "NSIA_ACTIF", 0)),
        environnement=_environnement(getattr(settings, "NSIA_ENVIRONNEMENT", "recette")),
        url=str(getattr(settings, "NSIA_URL", "") or "").strip().rstrip("/"),
        identifiant=str(getattr(settings, "NSIA_IDENTIFIANT", "") or "").strip(),
        mot_de_passe=str(getattr(settings, "NSIA_MOT_DE_PASSE", "") or ""),
        ecritures=_oui(getattr(settings, "NSIA_ECRITURES", 0)),
        intermediaire=str(getattr(settings, "NSIA_INTERMEDIAIRE", "") or "").strip(),
        source=FICHIER, **technique,
    ))
