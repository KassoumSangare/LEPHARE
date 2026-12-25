"""
Correspondances entre les listes OREOLE et les codes NSIA (lephare_nsia_correspondance).

NSIA impose ses codes ; OREOLE garde ses listes. Pour chaque liste ci-dessous, une valeur OREOLE reçoit au plus un code
NSIA. Le rapprochement automatique ne retient que les cas sans ambiguïté : un seul code NSIA dont le code ou le libellé,
sans accents, majuscules ni ponctuation, est celui de la valeur OREOLE (un « � » de NSIA vaut n'importe quelle lettre).
Le reste se choisit à l'écran (Administration > Passerelle NSIA > Correspondances) ; une correspondance saisie à la main
n'est jamais remplacée par le rapprochement automatique.

Les champs NSIA sans équivalent dans OREOLE (couleur, modèle, commune, options du véhicule) ne passent pas par ici : ils
seront choisis directement dans la liste NSIA lors de la saisie du devis.
"""

import re
import unicodedata

from django.db import connection

from .models import CorrespondanceNsia
from .referentiels import options as options_nsia

# liste -> libellé, liste NSIA (referentiels.construire_listes), table OREOLE, identifiant, libellé, code éventuel
LISTES = {
    "civilite": {"libelle": "Civilités", "nsia": "client.genre",
                 "table": "stdqualite", "id": "idqualite", "texte": "libelle", "code": "codequalite"},
    "activite": {"libelle": "Professions et activités", "nsia": "client.activite",
                 "table": "stdprofession", "id": "idprofession", "texte": "libelle", "code": "codeprofession"},
    "ville": {"libelle": "Villes", "nsia": "client.ville",
              "table": "stdville", "id": "idville", "texte": "libelle", "code": "codeville"},
    "marque": {"libelle": "Marques de véhicules", "nsia": "risque.marque",
               "table": "stdmarque", "id": "idmarque", "texte": "libellemarque", "code": None},
    "genre": {"libelle": "Genres de véhicules", "nsia": "risque.genre",
              "table": "stdgenrevehicule", "id": "idgenre", "texte": "libellegenre", "code": "codegenre"},
    "carrosserie": {"libelle": "Carrosseries", "nsia": "risque.carrosserie",
                    "table": "stdcarrosserie", "id": "idcarrosserie", "texte": "libellecarrosserie", "code": None},
    "energie": {"libelle": "Énergies", "nsia": "risque.energie",
                "table": "stdenergie", "id": "idenergie", "texte": "libelle", "code": "codeenergie"},
}

JOKER = "?"


class ErreurCorrespondance(Exception):
    """Saisie refusée : message affiché tel quel."""


def normaliser(texte):
    """Clé de comparaison : majuscules sans accents, ponctuation réduite à des espaces ; « � » devient le joker."""
    texte = str(texte or "").replace("\ufffd", JOKER)
    texte = unicodedata.normalize("NFKD", texte)
    texte = "".join(c for c in texte if not unicodedata.combining(c)).upper()
    texte = re.sub(r"[^A-Z0-9?]+", " ", texte)
    return re.sub(r"\s+", " ", texte).strip()


def _egal(cle_nsia, cle_oreole):
    if JOKER not in cle_nsia:
        return cle_nsia == cle_oreole
    if len(cle_nsia) != len(cle_oreole):
        return False
    return all(a == b or a == JOKER for a, b in zip(cle_nsia, cle_oreole))


def definition(liste):
    if liste not in LISTES:
        raise ErreurCorrespondance("Liste inconnue.")
    return LISTES[liste]


def valeurs_oreole(liste):
    """Valeurs de la liste OREOLE : (identifiant en texte, libellé, code)."""
    d = definition(liste)
    code = f", {d['code']}" if d["code"] else ", NULL"
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT {d['id']}, {d['texte']}{code} FROM {d['table']} ORDER BY {d['texte']}, {d['id']}")
        return [(str(i), (t or "").strip(), (c or "").strip()) for i, t, c in cursor.fetchall()]


def candidats(libelle, code_oreole, options):
    """Codes NSIA qui correspondent sans ambiguïté possible au libellé (ou au code) OREOLE."""
    cles = {normaliser(libelle)} | ({normaliser(code_oreole)} if code_oreole else set())
    cles.discard("")
    trouves = []
    for option in options:
        cles_nsia = {normaliser(option["code"]), normaliser(option["libelle"])}
        if any(_egal(cn, co) for cn in cles_nsia for co in cles):
            trouves.append(option)
    return trouves


def tableau(liste, etat="", recherche=""):
    """Valeurs OREOLE avec leur code NSIA ; etat : a_faire, rapprochee, code_inconnu (code absent des référentiels lus)."""
    d = definition(liste)
    options = options_nsia(d["nsia"])
    par_code = {o["code"]: o for o in options}
    enregistrees = {c.valeur_oreole: c for c in CorrespondanceNsia.objects.filter(liste=liste)}
    cle_recherche = normaliser(recherche)
    lignes = []
    compte = {"total": 0, "rapprochee": 0, "a_faire": 0, "code_inconnu": 0}
    for valeur, libelle, code in valeurs_oreole(liste):
        c = enregistrees.get(valeur)
        if c is None:
            situation = "a_faire"
        elif options and c.code_nsia not in par_code:
            situation = "code_inconnu"
        else:
            situation = "rapprochee"
        compte["total"] += 1
        compte[situation] += 1
        if etat and situation != etat:
            continue
        if cle_recherche and cle_recherche not in normaliser(f"{libelle} {code} {c.code_nsia if c else ''} "
                                                             f"{c.libelle_nsia if c else ''}"):
            continue
        lignes.append({
            "valeur_oreole": valeur, "libelle_oreole": libelle, "code_oreole": code, "etat": situation,
            "code_nsia": c.code_nsia if c else "", "libelle_nsia": c.libelle_nsia if c else "",
            "origine": c.origine if c else "", "operateur": c.operateur if c else "", "date_maj": c.date_maj if c else None,
        })
    return {"liste": liste, "libelle": d["libelle"], "compte": compte, "lignes": lignes, "options_lues": bool(options)}


def options_liste(liste, recherche="", limite=50):
    """Codes NSIA proposés pour une liste, filtrés par la recherche (choix à l'écran)."""
    d = definition(liste)
    cle = normaliser(recherche)
    resultat = []
    for option in options_nsia(d["nsia"]):
        if cle and cle not in normaliser(f"{option['code']} {option['libelle']}"):
            continue
        resultat.append(option)
        if len(resultat) >= limite:
            break
    return resultat


def _auteur(utilisateur):
    if not utilisateur or not getattr(utilisateur, "is_authenticated", False):
        return None, ""
    nom = (getattr(utilisateur, "name", "") or (utilisateur.get_full_name() if hasattr(utilisateur, "get_full_name") else "")
           or getattr(utilisateur, "email", "") or "")
    return utilisateur.pk, str(nom)[:150]


def definir(liste, valeur_oreole, code_nsia, utilisateur=None):
    """Retient (ou retire, code vide) le code NSIA d'une valeur OREOLE ; rend la correspondance avant et après."""
    d = definition(liste)
    valeurs = {v: (t, c) for v, t, c in valeurs_oreole(liste)}
    valeur_oreole = str(valeur_oreole or "").strip()
    if valeur_oreole not in valeurs:
        raise ErreurCorrespondance("Valeur OREOLE introuvable.")
    avant = CorrespondanceNsia.objects.filter(liste=liste, valeur_oreole=valeur_oreole).first()
    avant_vue = {"code_nsia": avant.code_nsia, "libelle_nsia": avant.libelle_nsia} if avant else None
    code_nsia = str(code_nsia or "").strip()
    if not code_nsia:
        if avant:
            avant.delete()
        return avant_vue, None
    option = next((o for o in options_nsia(d["nsia"]) if o["code"] == code_nsia), None)
    if option is None:
        raise ErreurCorrespondance("Ce code n'existe pas dans les référentiels NSIA lus : relisez-les ou choisissez un autre code.")
    idoperateur, operateur = _auteur(utilisateur)
    CorrespondanceNsia.objects.update_or_create(
        liste=liste, valeur_oreole=valeur_oreole,
        defaults={"libelle_oreole": valeurs[valeur_oreole][0][:200], "code_nsia": code_nsia[:120],
                  "libelle_nsia": option["libelle"][:250], "origine": CorrespondanceNsia.MANUEL,
                  "idoperateur": idoperateur, "operateur": operateur},
    )
    return avant_vue, {"code_nsia": code_nsia, "libelle_nsia": option["libelle"]}


def proposer(liste, utilisateur=None):
    """Rapprochement automatique des valeurs encore sans code ; rend le décompte."""
    d = definition(liste)
    options = options_nsia(d["nsia"])
    if not options:
        raise ErreurCorrespondance("Référentiels NSIA non lus : relisez-les d'abord (onglet Référentiels).")
    deja = set(CorrespondanceNsia.objects.filter(liste=liste).values_list("valeur_oreole", flat=True))
    idoperateur, operateur = _auteur(utilisateur)
    compte = {"rapprochees": 0, "ambigues": 0, "sans_equivalent": 0, "deja": len(deja)}
    nouvelles = []
    for valeur, libelle, code in valeurs_oreole(liste):
        if valeur in deja:
            continue
        trouves = candidats(libelle, code, options)
        codes = {o["code"] for o in trouves}
        if len(codes) == 1:
            option = trouves[0]
            nouvelles.append(CorrespondanceNsia(
                liste=liste, valeur_oreole=valeur, libelle_oreole=libelle[:200], code_nsia=option["code"][:120],
                libelle_nsia=option["libelle"][:250], origine=CorrespondanceNsia.AUTO, idoperateur=idoperateur,
                operateur=operateur))
            compte["rapprochees"] += 1
        elif codes:
            compte["ambigues"] += 1
        else:
            compte["sans_equivalent"] += 1
    CorrespondanceNsia.objects.bulk_create(nouvelles, ignore_conflicts=True)
    return compte


def synthese():
    """Une ligne par liste : nombre de valeurs OREOLE, rapprochées, à faire."""
    resultat = []
    for liste, d in LISTES.items():
        try:
            total = len(valeurs_oreole(liste))
        except Exception:  # table absente sur une base incomplète
            total = None
        faites = CorrespondanceNsia.objects.filter(liste=liste).count()
        resultat.append({"liste": liste, "libelle": d["libelle"], "total": total, "rapprochees": faites,
                         "a_faire": (total - faites) if total is not None else None})
    return resultat


def code_nsia(liste, valeur_oreole):
    """Code NSIA retenu pour une valeur OREOLE (saisie du devis), ou None."""
    if valeur_oreole in (None, ""):
        return None
    return (CorrespondanceNsia.objects.filter(liste=liste, valeur_oreole=str(valeur_oreole))
            .values_list("code_nsia", flat=True).first())
