"""
Doublons de fiches clients (Centre des corrections, demande du 2026-12-22 : « la partie Centre des corrections fait
l'identification des doublons avec un peu plus de rigueur et on doit statuer pour dire si c'est effectivement un doublon
ou pas »). Remplace la recherche par nom identique de customer/fusion.doublons_probables.

Paires candidates : même nom (majuscules, sans accents ni ponctuation, mots dans n'importe quel ordre), ou nom voisin
(faute de frappe, prénom en plus) avec la même pièce, le même téléphone ou le même e-mail. Chaque paire est comparée
critère par critère : pièce d'identité, date de naissance, téléphones (8 derniers chiffres de chacun), e-mail, adresse,
type de fiche. Les valeurs de remplissage ne comptent pas : numéros répétés (00000000), dates impossibles, et toute valeur
portée par des fiches de noms différents trop nombreuses (numéro du cabinet, date ou adresse saisies par défaut).

Points : pièce 4, date de naissance 3 (2 pour un 1er janvier, souvent une date approximative), e-mail 2, téléphone 2,
adresse 1. Niveaux :
- « certain » : 3 points ou plus, aucune contradiction (nom voisin : 4 points) ;
- « probable » : 2 points, aucune contradiction ;
- « à vérifier » : même nom, rien d'autre en commun, aucune contradiction ;
- « homonymes » : pièce ou date de naissance différentes (pièce identique exceptée) : sans doute deux clients, montrés
  à part, jamais comptés comme erreurs.
Décision « deux clients différents » (customer.models.DecisionDoublon) : la paire n'est plus proposée ; annulable.
"""

import difflib
import re
import unicodedata
from collections import defaultdict
from datetime import date

from django.db import DatabaseError, connection, transaction

from .fusion import ENTREPRISE, json_ok, type_fiche

NIVEAUX = ("certain", "probable", "verifier", "homonymes")
POINTS = {"piece": 4, "naissance": 3, "email": 2, "telephone": 2, "adresse": 1}
LIBELLES = {"piece": "Pièce d'identité", "naissance": "Date de naissance", "telephone": "Téléphone", "email": "E-mail",
            "adresse": "Adresse", "type": "Type de fiche"}
# Au-delà de ce nombre de noms différents qui la portent, une valeur est une valeur de remplissage
SEUILS_REMPLISSAGE = {"piece": 2, "telephone": 5, "email": 2, "naissance": 5, "adresse": 6}
SIMILARITE_MINIMUM = 0.82
TAILLE_GROUPE_MAX = 40
ADRESSES_VIDES = {"", "ABIDJAN", "COTE D IVOIRE", "CI", "BP", "NEANT", "RAS", "NA", "N A", "AUCUNE", "INCONNUE", "X"}


class ErreurDoublon(Exception):
    """Décision refusée : message affiché tel quel."""


def cle_nom(*parties):
    """Nom comparable : majuscules sans accents ni ponctuation, mots dans l'ordre alphabétique."""
    texte = unicodedata.normalize("NFKD", " ".join(str(p or "") for p in parties)).encode("ascii", "ignore").decode().upper()
    return " ".join(sorted(re.sub(r"[^A-Z0-9]+", " ", texte).split()))


def _telephones(*valeurs):
    numeros = set()
    for v in valeurs:
        for morceau in re.split(r"[/;,]| ou ", str(v or "")):
            chiffres = re.sub(r"\D", "", morceau)
            if len(chiffres) < 8:
                continue
            n = chiffres[-8:]
            if len(set(n)) <= 2 or n in ("12345678", "87654321"):
                continue
            numeros.add(n)
    return numeros


def _piece(v, idclient):
    """Pièce d'identité comparable. Les numéros générés par URANUS (10 chiffres = 1 000 000 000 + n° de fiche, 2 467 fiches
    en base locale le 2026-12-22) ne sont pas des pièces : ignorés."""
    p = re.sub(r"[^A-Z0-9]", "", unicodedata.normalize("NFKD", str(v or "")).encode("ascii", "ignore").decode().upper())
    if re.fullmatch(r"10\d{8}", p) and abs(int(p) - 1_000_000_000 - int(idclient)) < 100_000:
        return ""
    return p if len(p) >= 5 and len(set(p)) > 2 and p not in ("NEANT", "AUCUNE", "INCONNU") else ""


def _email(v):
    e = str(v or "").strip().lower()
    return e if re.fullmatch(r"[^@\s]+@[^@\s]+\.[a-z]{2,}", e) and "oreole" not in e else ""


def _naissance(v):
    if not hasattr(v, "year"):
        return None
    j = v.date() if hasattr(v, "hour") else v
    return j if 1900 < j.year <= date.today().year and j != date(1900, 1, 1) else None


def _adresse(v):
    a = cle_nom(v)  # mots triés : même adresse écrite autrement
    return "" if a in ADRESSES_VIDES or len(a) < 6 else a


def _fiches(cur):
    cur.execute("""
        SELECT cl.idclient, TRIM(COALESCE(cl.nom, '')), TRIM(COALESCE(cl.prenoms, '')), cl.mobile, cl.telephone, cl.fixe,
               cl.datenaissance, cl.cnipat, cl.email, cl.adresse1, cl.particulier, cl.idtypeassure, q.typepersonne,
               (SELECT COUNT(*) FROM stdcontrat ct WHERE ct.idclient = cl.idclient),
               (SELECT COUNT(*) FROM stddevis d WHERE d.idclient = cl.idclient)
        FROM stdclient cl LEFT JOIN stdqualite q ON q.idqualite = cl.idqualite
        WHERE COALESCE(cl.statut, '') <> 'A' AND LENGTH(TRIM(COALESCE(cl.nom, ''))) > 1""")
    fiches = {}
    for (idc, nom, prenoms, mobile, tel, fixe, naissance, piece, email, adresse, particulier, typeassure, typepersonne,
         contrats, devis) in cur.fetchall():
        cle = cle_nom(nom, prenoms)
        if not cle:
            continue
        fiches[idc] = {
            "id": idc, "nom": " ".join(f"{nom} {prenoms}".split()), "cle": cle,
            "telephone": _telephones(mobile, tel, fixe), "naissance": _naissance(naissance), "piece": _piece(piece, idc),
            "email": _email(email), "adresse": _adresse(adresse),
            "type": type_fiche({"particulier": particulier, "idtypeassure": typeassure, "typepersonne": typepersonne}),
            "contrats": contrats, "devis": devis,
            "affiche": {"Telephone": str(mobile or tel or "").strip(), "Naissance": json_ok(naissance) or "", "Piece": str(piece or "").strip()},
        }
    return fiches


def _remplissages(fiches):
    """Valeurs portées par trop de noms différents : ignorées (valeur saisie par défaut, numéro du cabinet…)."""
    noms = defaultdict(lambda: defaultdict(set))
    for f in fiches.values():
        for critere in ("piece", "email", "naissance", "adresse"):
            if f[critere]:
                noms[critere][f[critere]].add(f["cle"])
        for n in f["telephone"]:
            noms["telephone"][n].add(f["cle"])
    return {c: {v for v, cles in valeurs.items() if len(cles) > SEUILS_REMPLISSAGE[c]} for c, valeurs in noms.items()}


def _valeur(f, critere, ignores):
    v = f[critere]
    if critere == "telephone":
        return v - ignores.get("telephone", set())
    return None if v in ignores.get(critere, set()) or not v else v


def comparer(a, b, ignores):
    """Critères de la paire : identique, différent ou non renseigné ; points, contradictions, niveau."""
    criteres, points, contradiction = [], 0, False
    for critere in ("piece", "naissance", "telephone", "email", "adresse"):
        va, vb = _valeur(a, critere, ignores), _valeur(b, critere, ignores)
        if not va or not vb:
            etat = "absent"
        elif critere == "telephone":
            etat = "identique" if va & vb else "different"
        else:
            etat = "identique" if va == vb else "different"
        if etat == "identique":
            points += 2 if critere == "naissance" and va.day == 1 and va.month == 1 else POINTS[critere]
        if etat == "different" and critere in ("piece", "naissance"):
            contradiction = True
        criteres.append({"Code": critere, "Libelle": LIBELLES[critere], "Etat": etat})
    if a["type"] and b["type"]:
        criteres.append({"Code": "type", "Libelle": LIBELLES["type"], "Etat": "identique" if a["type"] == b["type"] else "different"})
    meme_nom = a["cle"] == b["cle"]
    piece_identique = any(c["Code"] == "piece" and c["Etat"] == "identique" for c in criteres)
    if contradiction and not piece_identique:
        niveau = "homonymes" if meme_nom else None
    elif points >= (3 if meme_nom else 4):
        niveau = "certain"
    elif points >= 2:
        niveau = "probable"
    elif meme_nom:
        niveau = "verifier"
    else:
        niveau = None
    return {"Criteres": criteres, "Points": points, "Niveau": niveau, "MemeNom": meme_nom}


def _noms_voisins(a, b):
    if a["cle"] == b["cle"]:
        return True
    mots_a, mots_b = set(a["cle"].split()), set(b["cle"].split())
    if len(mots_a & mots_b) >= 2 and (mots_a <= mots_b or mots_b <= mots_a):
        return True
    return difflib.SequenceMatcher(None, a["cle"], b["cle"]).ratio() >= SIMILARITE_MINIMUM


def _candidats(fiches, ignores):
    """Paires à comparer : même nom, ou même pièce / téléphone / e-mail avec un nom voisin."""
    blocs = defaultdict(set)
    for f in fiches.values():
        blocs[("nom", f["cle"])].add(f["id"])
        for critere in ("piece", "email"):
            v = _valeur(f, critere, ignores)
            if v:
                blocs[(critere, v)].add(f["id"])
        for n in _valeur(f, "telephone", ignores):
            blocs[("telephone", n)].add(f["id"])
    paires = set()
    for (critere, _), ids in blocs.items():
        if len(ids) < 2 or len(ids) > TAILLE_GROUPE_MAX:
            continue
        ids = sorted(ids)
        for i, x in enumerate(ids):
            for y in ids[i + 1:]:
                if critere == "nom" or _noms_voisins(fiches[x], fiches[y]):
                    paires.add((x, y))
    return paires


def decisions_distinctes():
    """Paires jugées « deux clients différents » ; vide si la table n'existe pas encore (migration customer 0018)."""
    try:
        with transaction.atomic(), connection.cursor() as cur:
            cur.execute("SELECT idclient_a, idclient_b FROM lephare_client_doublon_decision WHERE decision = 'distinctes'")
            return {tuple(x) for x in cur.fetchall()}
    except DatabaseError:
        return set()


def _resume(f):
    return {"IdClient": f["id"], "Nom": f["nom"], "Contrats": f["contrats"], "Devis": f["devis"],
            "Entreprise": f["type"] == ENTREPRISE, **f["affiche"]}


def paires_doublons():
    """Paires de fiches actives qui désignent peut-être le même client, du plus sûr au moins sûr, hors paires jugées
    distinctes. Fiche proposée à garder : celle qui porte le plus de contrats, puis de devis, puis la plus ancienne."""
    with connection.cursor() as cur:
        fiches = _fiches(cur)
    ignores = _remplissages(fiches)
    ecartees = decisions_distinctes()
    paires = []
    for x, y in _candidats(fiches, ignores):
        if (x, y) in ecartees:
            continue
        a, b = fiches[x], fiches[y]
        r = comparer(a, b, ignores)
        if not r["Niveau"]:
            continue
        garder, fusionner = sorted((a, b), key=lambda f: (-f["contrats"], -f["devis"], f["id"]))
        paires.append({"Cle": f"{x}-{y}", "Nom": garder["nom"], "Niveau": r["Niveau"], "Points": r["Points"], "MemeNom": r["MemeNom"],
                       "Criteres": r["Criteres"], "Garder": _resume(garder), "Fusionner": _resume(fusionner)})
    paires.sort(key=lambda p: (NIVEAUX.index(p["Niveau"]), -p["Points"], p["Nom"], p["Cle"]))
    compte = {n: sum(1 for p in paires if p["Niveau"] == n) for n in NIVEAUX}
    return {"Paires": paires, "Compte": compte, "Ecartees": len(ecartees), "Total": len(paires)}


def comparaison(garder, fusionner):
    """Critères d'une paire choisie à la main (écran de fusion), mêmes règles que la détection."""
    with connection.cursor() as cur:
        fiches = _fiches(cur)
    a, b = fiches.get(garder), fiches.get(fusionner)
    if not a or not b:
        return None
    r = comparer(a, b, _remplissages(fiches))
    ecartee = tuple(sorted((garder, fusionner))) in decisions_distinctes()
    return {**r, "Ecartee": ecartee}


# ------------------------------------------------------------------ décisions
def _paire(x, y):
    try:
        x, y = int(x), int(y)
    except (TypeError, ValueError):
        raise ErreurDoublon("Numéros de fiche illisibles.")
    if x == y or x <= 0 or y <= 0:
        raise ErreurDoublon("Choisissez deux fiches différentes.")
    return min(x, y), max(x, y)


def ecarter(x, y, motif, utilisateur=None):
    """« Ce n'est pas un doublon » : la paire n'est plus proposée."""
    from .models import DecisionDoublon

    a, b = _paire(x, y)
    with connection.cursor() as cur:
        cur.execute("SELECT idclient FROM stdclient WHERE idclient = ANY(%s)", [[a, b]])
        if len(cur.fetchall()) < 2:
            raise ErreurDoublon("L'une des deux fiches n'existe pas.")
    criteres = comparaison(a, b) or {}
    decision, cree = DecisionDoublon.objects.get_or_create(idclient_a=a, idclient_b=b, defaults={
        "motif": motif[:2000], "criteres": {k: v for k, v in criteres.items() if k != "Ecartee"},
        "auteur": getattr(utilisateur, "email", "") or "",
    })
    if not cree:
        raise ErreurDoublon(f"Les fiches n° {a} et n° {b} sont déjà jugées différentes depuis le {decision.date_decision:%d/%m/%Y}.")
    return {"IdDecision": decision.pk, "IdClientA": a, "IdClientB": b,
            "Message": f"Fiches n° {a} et n° {b} jugées différentes : elles ne sont plus proposées comme doublon."}


def decisions():
    """Paires jugées différentes, la plus récente d'abord, avec le nom actuel des deux fiches."""
    from .models import DecisionDoublon

    liste = list(DecisionDoublon.objects.order_by("-date_decision")[:500])
    ids = {i for d in liste for i in (d.idclient_a, d.idclient_b)}
    noms = {}
    if ids:
        with connection.cursor() as cur:
            cur.execute("SELECT idclient, TRIM(COALESCE(nom, '') || ' ' || COALESCE(prenoms, '')), COALESCE(statut, '') FROM stdclient WHERE idclient = ANY(%s)", [list(ids)])
            noms = {i: (" ".join(n.split()), s) for i, n, s in cur.fetchall()}
    return {"Decisions": [{
        "Id": d.pk, "IdClientA": d.idclient_a, "IdClientB": d.idclient_b,
        "NomA": noms.get(d.idclient_a, ("", ""))[0], "NomB": noms.get(d.idclient_b, ("", ""))[0],
        "Archivee": "A" in (noms.get(d.idclient_a, ("", ""))[1], noms.get(d.idclient_b, ("", ""))[1]),
        "Motif": d.motif, "Auteur": d.auteur, "Date": d.date_decision.isoformat(),
    } for d in liste]}


def annuler(id_decision):
    """La paire redevient proposée comme doublon possible."""
    from .models import DecisionDoublon

    decision = DecisionDoublon.objects.filter(pk=id_decision).first()
    if not decision:
        raise ErreurDoublon("Décision introuvable : elle a peut-être déjà été annulée.")
    a, b = decision.idclient_a, decision.idclient_b
    decision.delete()
    return {"IdClientA": a, "IdClientB": b, "Message": f"Décision annulée : les fiches n° {a} et n° {b} peuvent de nouveau être proposées."}

