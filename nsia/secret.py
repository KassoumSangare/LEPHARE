"""
Chiffrement du mot de passe NSIA saisi à l'écran (lephare_nsia_reglage.mot_de_passe_chiffre).

Fernet (bibliothèque cryptography), clé tirée de SECRET_KEY de Django : la base ne contient jamais le mot de passe en clair.
Si SECRET_KEY change, l'ancien chiffré devient illisible : l'écran le signale et le mot de passe est à ressaisir.
"""

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings

ETIQUETTE = b"lephare-nsia-acces:"


def _fernet():
    cle = hashlib.sha256(ETIQUETTE + str(settings.SECRET_KEY).encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(cle))


def chiffrer(texte):
    return _fernet().encrypt(str(texte).encode("utf-8")).decode("ascii") if texte else ""


def dechiffrer(jeton):
    """Mot de passe en clair, ou None si le chiffré est illisible (SECRET_KEY changée)."""
    if not jeton:
        return ""
    try:
        return _fernet().decrypt(str(jeton).encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError):
        return None
