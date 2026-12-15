"""
FICHIER: production/anti_doublons/appariement.py
RÔLE: Reconnaître les personnes d'un fichier d'assurés IA parmi celles déjà enregistrées

Demande du 2026-12-15 : « permettre l'importation d'un fichier lors du renouvellement de la police, et ce renouvellement ne doit pas
enregistrer les personnes en doublon ».

La clé unique de la fiche (cle_unique.py) ne suffit pas au renouvellement : elle dépend des colonnes du fichier et du découpage nom /
prénoms, et beaucoup d'assurés des polices en cours n'en ont pas (reprise d'URANUS) ou portent un numéro généré (« NA-ASS-... »). Le
fichier de l'année suivante ne les retrouvait pas : fiche recréée et personne inscrite une seconde fois.

Ici une personne est comparée à celles du contrat (ou du devis), une pour une, du plus sûr au moins sûr :
1. même pièce d'identité ;
2. même nom complet (ordre des mots, accents, apostrophes et découpage nom / prénoms indifférents) et même date de naissance ;
3. même nom complet, date de naissance inconnue d'un côté ;
4. même nom complet, dates de naissance différentes : reconnue, signalée ;
5. même date de naissance, nom écrit un peu autrement : reconnue, signalée.
Les niveaux 4 et 5 ne valent que parmi les assurés de la même police. Sans base de données : testé seul.
"""

import re
import unicodedata
from datetime import date, datetime
from difflib import SequenceMatcher

from .utils import normaliser_cni

MEME_PIECE, MEME_PERSONNE, DATE_INCONNUE, DATE_DIFFERENTE, NOM_PROCHE = 1, 2, 3, 4, 5
NIVEAUX_POLICE = (MEME_PIECE, MEME_PERSONNE, DATE_INCONNUE, DATE_DIFFERENTE, NOM_PROCHE)
# Hors de la police (autres contrats du souscripteur, base entière) : rien d'approchant
NIVEAUX_SOUSCRIPTEUR = (MEME_PIECE, MEME_PERSONNE, DATE_INCONNUE)
SEUIL_ORTHOGRAPHE = 0.87
CIVILITES = {"m", "mr", "mme", "mlle", "monsieur", "madame", "mademoiselle"}


def mots_du_nom(*parties):
    """Mots du nom complet, sans accent, apostrophe ni civilité : « N'GUESSAN Aya » -> ['nguessan', 'aya']."""
    texte = unicodedata.normalize("NFD", " ".join(str(p) for p in parties if p)).lower()
    texte = "".join(c for c in texte if unicodedata.category(c) != "Mn")
    texte = re.sub(r"['’‘`´]", "", texte)
    texte = re.sub(r"(?<!\S)([nd])\s+(?=[a-z]{2,})", r"\1", texte)  # « N GUESSAN », « D ALMEIDA », pas l'initiale de « JEAN-N. KONE »
    mots = re.sub(r"[^a-z0-9]+", " ", texte).split()
    while len(mots) > 2 and mots[0] in CIVILITES:
        mots.pop(0)
    return mots


def _jour(valeur):
    if isinstance(valeur, datetime):
        return valeur.date()
    return valeur if isinstance(valeur, date) else None


def personne(nom, prenoms="", dates=(), cni="", **autres):
    """Personne prête à comparer. dates : celles de la fiche et de la ligne ; autres : ce que l'appelant veut retrouver (n° de fiche...)."""
    mots = mots_du_nom(nom, prenoms)
    piece = normaliser_cni(cni)
    return {
        "Nom": " ".join(" ".join(str(p) for p in (nom, prenoms) if p).split()),
        "Mots": mots, "Trie": tuple(sorted(mots)), "Colle": "".join(mots),
        "Dates": {j for j in map(_jour, dates) if j},
        # « NEANT », « AUCUNE », « 00000 » ne sont pas des numéros de pièce
        "Cni": piece if len(re.sub(r"[^1-9]", "", piece)) >= 3 else "",
        **autres,
    }


def personne_du_fichier(assure):
    return personne(assure.get("Nom"), assure.get("Prenoms"), [assure.get("DateNaissance")], assure.get("NumeroCNI"))


def meme_nom(a, b):
    return bool(a["Mots"] and b["Mots"]) and (a["Trie"] == b["Trie"] or a["Colle"] == b["Colle"])


def nom_proche(a, b):
    """Un prénom de plus ou de moins, ou une faute de frappe."""
    if not a["Mots"] or not b["Mots"]:
        return False
    court, long_ = sorted((a["Mots"], b["Mots"]), key=len)
    if len(court) >= 2 and set(court) <= set(long_):
        return True
    return max(SequenceMatcher(None, " ".join(a["Trie"]), " ".join(b["Trie"])).ratio(),
               SequenceMatcher(None, a["Colle"], b["Colle"]).ratio()) >= SEUIL_ORTHOGRAPHE


def _correspond(a, b, niveau):
    meme_date = bool(a["Dates"] & b["Dates"])
    if niveau == MEME_PIECE:
        # Pièce recopiée d'une ligne à l'autre dans un fichier : le nom ou la date doit suivre
        return bool(a["Cni"]) and a["Cni"] == b["Cni"] and (meme_date or nom_proche(a, b))
    if niveau == MEME_PERSONNE:
        return meme_date and meme_nom(a, b)
    if a["Cni"] and b["Cni"] and a["Cni"] != b["Cni"]:
        return False
    if niveau == DATE_INCONNUE:
        return (not a["Dates"] or not b["Dates"]) and meme_nom(a, b)
    if niveau == DATE_DIFFERENTE:
        return bool(a["Dates"] and b["Dates"]) and not meme_date and meme_nom(a, b)
    return meme_date and nom_proche(a, b)


def doublons_du_fichier(personnes):
    """{rang: rang de la première ligne} des personnes écrites plusieurs fois dans le fichier."""
    doublons, vues = {}, {}
    for i, p in enumerate(personnes):
        cles = [(nom, jour) for nom in (p["Trie"], p["Colle"]) if nom for jour in p["Dates"]]
        premiere = next((vues[c] for c in cles if c in vues), None)
        if premiere is None and p["Cni"] in vues and _correspond(p, personnes[vues[p["Cni"]]], MEME_PIECE):
            premiere = vues[p["Cni"]]
        if premiere is not None:
            doublons[i] = premiere
            continue
        for cle in cles + ([p["Cni"]] if p["Cni"] else []):
            vues.setdefault(cle, i)
    return doublons


def apparier(personnes, connues, niveaux=NIVEAUX_POLICE, ecartees=()):
    """{rang dans le fichier: (rang parmi les connues, niveau)} : chaque personne connue n'est prise qu'une fois, les correspondances
    les plus sûres d'abord (père et fils homonymes tous deux au contrat : chacun retrouve sa ligne par sa date)."""
    trouvees, prises = {}, set()
    for niveau in niveaux:
        for i, p in enumerate(personnes):
            if i in trouvees or i in ecartees:
                continue
            rang = next((k for k, c in enumerate(connues) if k not in prises and _correspond(p, c, niveau)), None)
            if rang is not None:
                trouvees[i] = (rang, niveau)
                prises.add(rang)
    return trouvees


def motif_a_verifier(personne_fichier, connue, niveau):
    """Écart signalé à l'utilisateur ('' : personne reconnue sans réserve)."""
    if niveau == DATE_DIFFERENTE:
        def dates(p):
            return " ou ".join(f"{d:%d/%m/%Y}" for d in sorted(p["Dates"]))

        return f"date de naissance différente : {dates(connue)} au contrat, {dates(personne_fichier)} dans le fichier"
    if niveau == NOM_PROCHE:
        return f"nom écrit autrement : {connue['Nom']} au contrat"
    return ""


# ---------------------------------------------------------------------------------------------------------------- lectures en base
# Assuré d'une ligne IA : n° de fiche client sur 20 chiffres
CLIENT_DU_MATRICULE = "CASE WHEN TRIM({0}) ~ '^0*[1-9][0-9]{{0,8}}$' THEN TRIM({0})::bigint END"


def cle_matricule(matricule):
    """Matricule tel qu'écrit par sp_enregistrement_assure_ia : des lignes reprises d'URANUS n'ont pas les zéros de tête."""
    matricule = str(matricule or "").strip()
    return matricule.zfill(20) if matricule.isdigit() else matricule


def _personnes(cursor, sql, parametres):
    cursor.execute(sql, parametres)
    return [
        personne(nom, prenoms, [naissance, None if naissance else date_ligne], cni, IdClient=id_client, Matricule=str(matricule or "").strip(),
                 IdOffre=int(offre or 0), CapitalDeces=deces or 0, CapitalInfirmite=infirmite or 0, CapitalTraitement=frais or 0,
                 IdTarif=tarif or 0, TauxReduction=reduction or 0)
        for id_client, nom, prenoms, naissance, cni, matricule, date_ligne, offre, deces, infirmite, frais, tarif, reduction in cursor.fetchall()
    ]


def personnes_du_devis(cursor, id_devis):
    return _personnes(cursor, f"""
        SELECT cl.idclient, cl.nom, cl.prenoms, cl.datenaissance::date, cl.cnipat, dd.matricule, dd.datemec::date, dd.idoffre,
               dd.valeurvenale, dd.valeurneuve, dd.valeuraccessoire, dd.idtarif, dd.tauxreduction
        FROM stddevisdetail dd JOIN stdclient cl ON cl.idclient = {CLIENT_DU_MATRICULE.format('dd.matricule')}
        WHERE dd.iddevis = %s ORDER BY dd.iddevisdetail""", [id_devis])


def personnes_du_contrat(cursor, lignes):
    """Assurés de ces lignes de contrat (idcontratdetail)."""
    return _personnes(cursor, f"""
        SELECT cl.idclient, cl.nom, cl.prenoms, cl.datenaissance::date, cl.cnipat, cd.matricule, cd.datemec::date, cd.idoffre,
               cd.valeurvenale, cd.valeurneuve, cd.valeuraccessoire, cd.idtarif, cd.tauxreduction
        FROM stdcontratdetail cd JOIN stdclient cl ON cl.idclient = {CLIENT_DU_MATRICULE.format('cd.matricule')}
        WHERE cd.idcontratdetail = ANY(%s) ORDER BY cd.idcontratdetail""", [list(lignes)])


def personnes_de_la_police(cursor, police):
    """Assurés de la période en cours de la police, incorporations et retraits compris : ceux que le renouvellement recopie."""
    cursor.execute("SELECT idcontratdetail FROM fn_liste_objets_assures(%s)", [police])
    return personnes_du_contrat(cursor, [l[0] for l in cursor.fetchall()])


def personnes_du_souscripteur(cursor, id_souscripteur):
    """Personnes déjà assurées en IA par ce souscripteur, sur n'importe quel devis ou contrat."""
    return _personnes(cursor, f"""
        SELECT cl.idclient, cl.nom, cl.prenoms, cl.datenaissance::date, cl.cnipat, NULL, NULL, 0, 0, 0, 0, 0, 0
        FROM stdclient cl WHERE cl.idclient IN (
            SELECT {CLIENT_DU_MATRICULE.format('dd.matricule')} FROM stddevis d JOIN stddevisdetail dd ON dd.iddevis = d.iddevis
            WHERE d.idproduit = 2 AND d.idclient = %s
            UNION
            SELECT {CLIENT_DU_MATRICULE.format('cd.matricule')} FROM stdcontrat c JOIN stdcontratdetail cd ON cd.idcontrat = c.idcontrat
            WHERE c.idproduit = 2 AND c.idclient = %s)
        ORDER BY (cl.statut = 'A'), cl.idclient""", [id_souscripteur, id_souscripteur])


def personnes_nees_le(cursor, dates):
    """Fiches de la base nées à l'une de ces dates (fiches archivées en dernier)."""
    dates = sorted({d for d in dates if d})
    if not dates:
        return []
    return _personnes(cursor, """
        SELECT cl.idclient, cl.nom, cl.prenoms, cl.datenaissance::date, cl.cnipat, NULL, NULL, 0, 0, 0, 0, 0, 0
        FROM stdclient cl WHERE cl.datenaissance = ANY(%s) ORDER BY (cl.statut = 'A'), cl.idclient""", [dates])
