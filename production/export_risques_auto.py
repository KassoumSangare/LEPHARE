"""
Export Excel des véhicules Automobile au fichier d'import de la plateforme NSIA (demande du 2026-12-15 : « permettre
l'exportation de fichier excel que ce soit flotte ou mono l'objectif de cette exportation est de remplir ce fichier qui
sera importé dans un autre système » ; « si il y'a des donnée indisponible laisse la cellule vide »).

- Modèle : production/templates/modele_risques_auto_nsia.xlsx, fichier « RISQUES_<police>_AVENANT_<n> » de NSIA : une
  feuille « VÉHICULES » (en-tête seul, données dès la ligne 2) et 25 feuilles très masquées qui portent les listes de
  choix. Il est rempli dans son XML : openpyxl perdrait la liste des modèles par marque.
- Une ligne par véhicule, mono comme flotte. Devis : ses véhicules. Contrat de base : véhicules à jour de la période
  (incorporés compris, retirés écartés), comme les Conditions Particulières. Avenant : les véhicules de l'avenant.
- Une colonne à liste ne reçoit qu'une valeur de sa liste ; une donnée absente chez nous, ou sans équivalent dans la
  liste, laisse la cellule vide. Couleur, puissance moteur, PTAC, nombre de cartes et pièce d'identité ne sont pas
  saisis dans LEPHARE ; châssis, cylindrée et modèle viennent à défaut de la carte grise jointe (documents_auto).

GET /api/auto/risques/devis/<iddevis>/ (devis.view), /api/auto/risques/contrat/<idcontrat>/ (contrats.view)
"""
import io
import re
import unicodedata
import zipfile
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path
from xml.etree import ElementTree
from xml.sax.saxutils import escape

from django.db import connection
from django.http import HttpResponse
from rest_framework import permissions, status
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.response import Response

from .documents_auto import AUTHENTIFICATION, ID_PRODUIT_AUTO, cle_vehicule
from .models import DocumentAuto
from .periode_contrat import objets_periode, periode_contrat

MODELE = Path(__file__).resolve().parent / "templates" / "modele_risques_auto_nsia.xlsx"
FEUILLE = "xl/worksheets/sheet26.xml"
TYPE_EXCEL = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}

# Colonnes de la feuille « VÉHICULES », dans l'ordre (A à BK), et liste de choix de chacune (nom défini du classeur)
COLONNES = (
    ("ordre", None), ("categorie", "categories"), ("offre", "offres"), ("immatriculation", None), ("genre", "genre"),
    ("carrosserie", "carrosserie"), ("couleur", "couleur"), ("energie", "energie"), ("puissance", None),
    ("puissance_moteur", None), ("places", None), ("valeur_neuve", None), ("valeur_declaree", None), ("chassis", None),
    ("mise_en_circulation", None), ("marque", "marque"), ("modele", "modele"), ("remorque", "remorque"),
    ("charge_utile", None), ("ptac", None), ("type_engin", "typeEngin"),
    ("option_securite_routiere", "optionPersonnesTransportee"), ("nom_carte_grise", None), ("adresse", None),
    ("type_transport", "Typetp"), ("personnes_transportees", None), ("option_assistance", "Assistance"),
    ("choix_recours_anticipe", "RecoursAnticipe"), ("nombre_cartes", None), ("double_commande", "DoubleCommande"),
    ("usage", "Usageveh"), ("avec_remorque", "AvecRemorque"), ("cylindree", None),
    ("choix_recours_express", "Recoursexpress"), ("choix_protection_conducteur", "ProtectConduct"), ("alarme", "Alarme"),
    ("gps", "Gps"), ("valeur_accessoires", None), ("choix_nsia_auto_plus", "nsiaautoplus"),
    ("option_individuelle_chauffeur", "indivchauffeur"), ("piece_vehicule", "typePieceVehicule"),
    ("piece_identite", "typePieceIdentite"), ("g_rc_corporel", "OUI_NON"), ("g_rc_materiel", "OUI_NON"),
    ("g_defense_recours", "OUI_NON"), ("g_carte_brune", "OUI_NON"), ("g_incendie", "OUI_NON"),
    ("g_bris_glaces", "OUI_NON"), ("g_assistance", "OUI_NON"), ("g_vol_main_armee", "OUI_NON"),
    ("g_vol", "OUI_NON"), ("g_vol_accessoires", "OUI_NON"), ("g_vandalisme", "OUI_NON"),
    ("g_securite_routiere", "OUI_NON"), ("g_recours_anticipe", "OUI_NON"), ("g_recours_tiers_incendie", "OUI_NON"),
    ("g_nsia_auto_plus", "OUI_NON"), ("g_dommages", "OUI_NON"), ("g_collision", "OUI_NON"),
    ("g_protection_conducteur", "OUI_NON"), ("g_recours_express", "OUI_NON"),
    ("g_individuelle_chauffeur", "OUI_NON"), ("g_assistance_psychologique", "OUI_NON"),
)

# Sous-garanties (stdsousgarantie) de chaque garantie du fichier ; « personnes transportées » : ancien nom de la sécurité
# routière (la liste de ses options s'appelle encore ainsi dans le fichier NSIA)
GARANTIES = {
    "g_rc_corporel": (1,), "g_rc_materiel": (1,), "g_defense_recours": (4,), "g_carte_brune": (3,),
    "g_incendie": (10, 30), "g_bris_glaces": (9, 172), "g_assistance": (22, 147, 148, 176, 177, 178, 179, 199),
    "g_vol_main_armee": (13,), "g_vol": (12, 84), "g_vol_accessoires": (15,), "g_vandalisme": (14, 223),
    "g_securite_routiere": (163, 169), "g_recours_anticipe": (5,), "g_recours_tiers_incendie": (164,),
    "g_nsia_auto_plus": (175,), "g_dommages": (7,), "g_collision": (8,), "g_protection_conducteur": (170,),
    "g_recours_express": (6, 173), "g_individuelle_chauffeur": (16,), "g_assistance_psychologique": (174,),
}

# Catégorie tarifaire -> liste « categories » ; 204 (transport public de voyageurs), 206 et 211 n'y figurent pas
CATEGORIES = {
    "201": "PROMENADE & AFFAIRES PERSONNES PHYSIQUES", "202": "TRANSPORT POUR PROPRE COMPTE",
    "203": "TRANSPORT PUBLIC DE MARCHANDISES", "205": "VEHICULE MOTORISE DEUX OU TROIS ROUES",
    "207": "VÉHICULES D'AUTO-ECOLE", "208": "VEHICULES DE LOCATION SANS CHAUFFEUR", "209": "ENGINS MOBILES DE CHANTIER",
    "210": "VEHICULES SPECIAUX", "212": "PROMENADE & AFFAIRES PERSONNES MORALES",
}
USAGES = {"201": "PRIVE", "202": "PRIVE", "212": "PRIVE", "203": "PUBLIC", "204": "PUBLIC"}
# Offre -> liste « offres », au premier motif trouvé dans son libellé, avec la garantie que l'offre comprend toujours : une
# offre « tous risques » enregistrée sans la garantie Dommages n'est pas annoncée « TOUS DOMMAGES »
OFFRES = (
    (r"EBENE PR(EMIUM|ISME)", "EBENE PREMIUM", None), (r"\bEBENE\b", "EBENE", None), (r"\bBAOBAB\b", "BAOBAB", None),
    (r"\bACC?ACIA\b", "ACCACIA", None), (r"\bTECK\b", "TECK", None), (r"NSIA AUTO ?(PLUS|\+)", "NSIA AUTO PLUS", None),
    (r"COLLISION", "DOMMAGES COLLISION", "g_collision"), (r"TOUS RISQUES", "TOUS DOMMAGES", "g_dommages"),
    (r"TIERS COMPLET", "TIERS COMPLET", None), (r"TIERS SIMPLE", "TIERS SIMPLE", None),
)
# Libellés de nos référentiels écrits autrement dans les listes NSIA
GENRES = {"VOITURE (4 ROUES)": "VOITURE"}
CARROSSERIES = {
    "BREACK": "BREAK", "CONDUITE INTERIEUR 2 PORTES": "CONDUITE INTERIEURE 2 PORTES",
    "CONDUITE INTERIEUR 4 PORTES": "CONDUITE INTERIEURE 4 PORTES", "CORBILLARDS": "CORBILLARD",
    "CYCLOMOTEURS": "CYCLOMOTEUR", "ENGINS MOBILE DE CHANTIERS": "ENGINS MOBILES DE CHANTIERS",
    "SEMIE-REMORQUE": "SEMI-REMORQUE",
}
ASSISTANCES = {5: "ESSENTIEL", 6: "CONFORT", 7: "PREMIUM", 8: "PREMIUM +"}
ASSISTANCES_GARANTIES = {176: "ESSENTIEL", 177: "CONFORT", 178: "PREMIUM", 179: "PREMIUM +"}
# Système de sécurité saisi au devis : 0 aucun, 1 alarme, 2 coupe-circuit, 3 GPS, 4 alarme et GPS
ALARMES, GPS = (1, 4), (3, 4)
# Saisies qui ne disent rien (« RAS », « NAN » d'un fichier importé...)
TEXTES_VIDES = {"", "NAN", "NONE", "NULL", "RAS", "NEANT", "NA", "N A", "X", "XX", "XXX", "0"}


# ------------------------------------------------------------------ modèle et listes
def _normal(texte):
    """Texte sans accents ni ponctuation, en majuscules (« Diésel » -> « DIESEL »)."""
    sans_accent = unicodedata.normalize("NFKD", str(texte or "")).encode("ascii", "ignore").decode()
    return " ".join(re.sub(r"[^A-Z0-9+]+", " ", sans_accent.upper()).split())


def _compact(texte):
    return _normal(texte).replace(" ", "")


class Liste:
    """Liste de choix : entrée égale à une valeur, sinon égale sans accents, casse ni ponctuation, sinon sans espaces."""

    def __init__(self, valeurs):
        self.valeurs = list(valeurs)
        self._index = []
        for reduire in (lambda t: str(t).strip(), _normal, _compact):
            index = {}
            for valeur in self.valeurs:
                index.setdefault(reduire(valeur), valeur)
            self._index.append((reduire, index))

    def choix(self, valeur):
        if valeur is None or not _normal(valeur):
            return None
        for reduire, index in self._index:
            trouve = index.get(reduire(valeur))
            if trouve is not None:
                return trouve
        return None


@lru_cache(maxsize=1)
def _modele():
    """Fichiers du modèle, textes partagés, listes de choix par nom et modèles par marque."""
    with zipfile.ZipFile(MODELE) as archive:
        fichiers = [(info.filename, archive.read(info)) for info in archive.infolist()]
    contenu = dict(fichiers)
    textes = ["".join(t.text or "" for t in si.iterfind(".//m:t", NS))
              for si in ElementTree.fromstring(contenu["xl/sharedStrings.xml"]).iterfind("m:si", NS)]

    def colonne(chemin, lettre):
        valeurs = {}
        for c in ElementTree.fromstring(contenu[chemin]).iterfind(".//m:c", NS):
            ref, v = c.get("r"), c.find("m:v", NS)
            if v is not None and re.fullmatch(rf"{lettre}\d+", ref):
                valeurs[int(ref[len(lettre):])] = textes[int(v.text)] if c.get("t") == "s" else str(v.text)
        return valeurs

    classeur = ElementTree.fromstring(contenu["xl/workbook.xml"])
    # Feuilles du modèle : sheet1.xml, sheet2.xml... dans l'ordre du classeur
    feuilles = {s.get("name"): f"xl/worksheets/sheet{i}.xml" for i, s in enumerate(classeur.iterfind(".//m:sheet", NS), start=1)}
    listes = {nom.get("name"): Liste(colonne(feuilles[nom.text.split("!")[0]], "A").values())
              for nom in classeur.iterfind(".//m:definedName", NS)}
    listes["OUI_NON"] = Liste(["OUI", "NON"])
    marques, modeles = colonne(feuilles["modele"], "C"), colonne(feuilles["modele"], "D")
    paires = {}
    for rang, marque in marques.items():
        if rang in modeles:
            paires.setdefault(marque, []).append(modeles[rang])
    return {"fichiers": fichiers, "textes": textes, "listes": listes,
            "modeles": {marque: Liste(valeurs) for marque, valeurs in paires.items()}}


# ------------------------------------------------------------------ véhicules
TABLES = {
    False: {"entete": "stddevis", "cle": "iddevis", "detail": "stddevisdetail", "pk": "iddevisdetail",
            "garantie": "stddevisdetgarantie", "garantie_fk": "iddevisdet", "complement": "stdcomplementdevisdetailauto",
            "energie": "se.idenergie = dd.essence", "assure": "e.idassure"},
    True: {"entete": "stdcontrat", "cle": "idcontrat", "detail": "stdcontratdetail", "pk": "idcontratdetail",
           "garantie": "stdcontratdetgarantie", "garantie_fk": "idcontratdetail", "complement": "stdcomplementcontratdetailauto",
           "energie": "se.codeenergie = dd.codecarburant", "assure": "COALESCE(NULLIF(dd.idassure, 0), e.idassure)"},
}


def _lignes(cursor, requete, parametres):
    cursor.execute(requete, parametres)
    colonnes = [c[0] for c in cursor.description]
    return [dict(zip(colonnes, ligne)) for ligne in cursor.fetchall()]


def _vehicules(cursor, contrat, ids=None, cle=None):
    """Véhicules (lignes de détail `ids`, sinon ceux de la pièce `cle`) avec leurs garanties acquises, dans l'ordre de saisie."""
    t = TABLES[contrat]
    filtre, valeur = (f"dd.{t['pk']} = ANY(%s)", list(ids)) if ids is not None else (f"dd.{t['cle']} = %s", cle)
    vehicules = _lignes(cursor, f"""
        SELECT dd.{t['pk']} AS id, e.iddevis, COALESCE(e.flotte, false) AS flotte, dd.matricule,
               TRIM(COALESCE(cat.codecategorie, tr.codecategorie, '')) AS categorie, o.libelleoffre AS offre,
               g.libellegenre AS genre, ca.libellecarrosserie AS carrosserie, se.libelle AS energie, dd.puissancefiscale,
               dd.nombreplace, dd.valeurneuve, dd.valeurvenale, dd.valeuraccessoire, dd.numchassis,
               dd.datemec::date AS datemec, m.libellemarque AS marque, dd.modelevehicule AS modele, dd.remorque,
               dd.chargeutile, dd.codealarme, u.libelleusage AS usage, k.idcomplement, k.carburantautrematiere,
               k.transporteleves, k.transportemployes, k.transportpassagersupplementaire, k.idoptionassistance,
               f.capitaldeces, f.nombreplace AS placesformule, a.nom, a.prenoms, a.adresse1
        FROM {t['detail']} dd
        JOIN {t['entete']} e ON e.{t['cle']} = dd.{t['cle']}
        LEFT JOIN stdtarif tr ON tr.idtarif = dd.idtarif
        LEFT JOIN stdcategorie cat ON cat.idcategorie = tr.idcategorie
        LEFT JOIN stdoffre o ON o.idoffre = dd.idoffre
        LEFT JOIN stdgenrevehicule g ON g.idgenre = dd.idgenrevehicule
        LEFT JOIN stdcarrosserie ca ON ca.idcarrosserie = dd.idcarrosserie
        LEFT JOIN stdenergie se ON {t['energie']}
        LEFT JOIN stdmarque m ON m.idmarque = dd.idmarque
        LEFT JOIN stdusage u ON u.idusage = dd.idusage
        LEFT JOIN stdclient a ON a.idclient = COALESCE(NULLIF({t['assure']}, 0), e.idclient)
        LEFT JOIN LATERAL (SELECT * FROM {t['complement']} x WHERE x.{t['pk']} = dd.{t['pk']}
                           ORDER BY x.idcomplement DESC LIMIT 1) k ON true
        LEFT JOIN stdformulesecuriteroutiere f ON f.idformule = k.idformulesecuriteroutiere
        WHERE {filtre}
        ORDER BY dd.{t['pk']}""", [valeur])
    garanties = {v["id"]: {} for v in vehicules}
    if vehicules:
        cursor.execute(f"""SELECT {t['garantie_fk']}, idgarantie, COALESCE(deces, 0) FROM {t['garantie']}
                           WHERE {t['garantie_fk']} = ANY(%s) AND acquise AND idgarantie <> 0""", [list(garanties)])
        for id_detail, id_garantie, deces in cursor.fetchall():
            garanties[id_detail][id_garantie] = deces
    for v in vehicules:
        v["garanties"] = garanties[v["id"]]
    return vehicules


def _objets_a_jour(cursor, periode):
    """Véhicules en vigueur de la période ; un véhicule qui a changé d'immatriculation n'y est que sous la nouvelle."""
    ids = objets_periode(cursor, periode)
    cursor.execute("""
        SELECT dd.idcontratdetail FROM stdcontratdetail dd
        WHERE dd.idcontratdetail = ANY(%s) AND TRIM(COALESCE(dd.matricule, '')) <> '' AND EXISTS (
            SELECT 1 FROM stdcontratdetail n
            JOIN stdcontrat c ON c.idcontrat = n.idcontrat
            JOIN stdavenant a ON a.idavenant = c.idavenant
            WHERE c.idcontrat = ANY(%s) AND a.codeavenant = 'CHI' AND n.idcontratdetail > dd.idcontratdetail
              AND TRIM(COALESCE(n.oldmatricule, '')) = TRIM(dd.matricule))""", [ids, periode["Contrats"]])
    remplaces = {ligne[0] for ligne in cursor.fetchall()}
    return [i for i in ids if i not in remplaces]


def _cartes_grises(vehicules):
    """Champs lus sur la carte grise jointe au devis de chaque véhicule ({} si elle n'a pas été lue, None sans carte grise) ;
    la plus récente prime."""
    cartes = {}
    for doc in DocumentAuto.objects.filter(iddevis__in={v["iddevis"] for v in vehicules if v["iddevis"]},
                                           type_document=DocumentAuto.CARTE_GRISE).order_by("id"):
        lus = cartes.setdefault((doc.iddevis, doc.matricule or ""), {})
        lus.update({champ: valeur for champ, valeur in (doc.donnees or {}).items() if valeur})
    return {v["id"]: cartes.get((v["iddevis"], cle_vehicule(v["matricule"]) if v["flotte"] else "")) for v in vehicules}


# ------------------------------------------------------------------ valeurs d'une ligne
def _texte(valeur):
    texte = " ".join(str(valeur or "").split())
    return None if _normal(texte) in TEXTES_VIDES else texte


def _positif(valeur):
    """Nombre saisi, entier si possible ; None pour 0, qui est la valeur d'un champ non rempli."""
    try:
        nombre = float(valeur or 0)
    except (TypeError, ValueError):
        return None
    if not 0 < nombre < float("inf"):
        return None
    return int(nombre) if nombre == int(nombre) else nombre


def _oui_non(condition):
    return "OUI" if condition else "NON"


def _offre(libelle, garanties):
    normal = _normal(libelle)
    for motif, offre, garantie in OFFRES:
        if re.search(motif, normal):
            return offre if garantie is None or any(g in garanties for g in GARANTIES[garantie]) else None
    return None


def _modele_vehicule(marque, *candidats):
    """Modèle de la liste de la marque : le nôtre, sinon le plus long qui ouvre notre libellé (« PRADO TXL » -> « PRADO »)."""
    modeles = _modele()["modeles"].get(marque) if marque else None
    if not modeles:
        return None
    for candidat in candidats:
        exact = modeles.choix(candidat)
        if exact:
            return exact
        proches = [m for m in modeles.valeurs if _normal(m) and _normal(candidat).startswith(f"{_normal(m)} ")]
        if proches:
            return max(proches, key=lambda m: len(_normal(m)))
    return None


def _securite_routiere(v, acquise):
    """(option, nombre de personnes). La formule enregistrée ne vaut que si elle couvre les places du véhicule : les contrats
    repris d'URANUS portent la formule 1 (3 places) d'office."""
    if not acquise:
        return ("NEANT" if v["garanties"] else None), None
    places = _positif(v["nombreplace"])
    formule_sure = bool(places and (v["placesformule"] or 0) >= places)
    capital = next((v["garanties"][g] for g in GARANTIES["g_securite_routiere"] if v["garanties"].get(g)), None)
    capital = float(capital or (v["capitaldeces"] if formule_sure else 0) or 0)
    # Option 1 : décès 1 000 000, puis 500 000 de plus par option
    rang = capital / 500000 - 1
    option = next((o for o in _modele()["listes"]["optionPersonnesTransportee"].valeurs
                   if rang >= 1 and rang == int(rang) and o.startswith(f"OPTION {int(rang)}-")), None)
    return option, (places if formule_sure else None)


def _option_assistance(v, acquise):
    if v["idoptionassistance"] in ASSISTANCES:
        return ASSISTANCES[v["idoptionassistance"]]
    option = next((libelle for g, libelle in ASSISTANCES_GARANTIES.items() if g in v["garanties"]), None)
    return option or ("NEANT" if v["garanties"] and not acquise else None)


def _type_transport(v):
    if v["idcomplement"] is None:
        return None
    for champ, libelle in (("carburantautrematiere", "TRANSPORT DE MATIERES INFLAMMABLES"), ("transporteleves", "TRANSPORT D'ELEVES"),
                           ("transportemployes", "TRANSPORT D'EMPLOYES"),
                           ("transportpassagersupplementaire", "TRANSPORT DE PASSAGERS HORS CABINE")):
        if v[champ]:
            return libelle
    return "NEANT"


def _double_commande(usage, carrosserie):
    """D'après la carrosserie ou l'usage (« ... DOUBLE COMMANDE », « ... SANS DOUBLE COMMANDE ») ; un usage connu qui n'en
    parle pas n'en a pas."""
    for texte in (carrosserie, usage):
        if "DOUBLE COMMANDE" in texte:
            return _oui_non("SANS DOUBLE COMMANDE" not in texte)
    return "NON" if usage else None


def valeurs_vehicule(v, ordre, carte_grise=None):
    """Ligne du fichier pour un véhicule : {colonne: valeur}, None pour une donnée que LEPHARE n'a pas."""
    lus, garanties = carte_grise or {}, v["garanties"]
    listes = _modele()["listes"]
    acquises = {cle: any(g in garanties for g in ids) for cle, ids in GARANTIES.items()}
    # Une option d'assistance choisie sans ligne de garantie (option Essentielle, gratuite) vaut assistance
    acquises["g_assistance"] = acquises["g_assistance"] or bool(v["idoptionassistance"])
    genre, usage, carrosserie = _normal(v["genre"]), _normal(v["usage"]), _normal(v["carrosserie"])
    marque = listes["marque"].choix(v["marque"]) or listes["marque"].choix(lus.get("marque"))
    remorquee = None if v["remorque"] is None else bool(
        v["remorque"] or re.search(r"AVEC REMORQUE|REMORQUE ATTELEE", usage))
    option_securite, personnes = _securite_routiere(v, acquises["g_securite_routiere"])
    mise_en_circulation = v["datemec"]
    if not (isinstance(mise_en_circulation, date) and date(1950, 1, 1) <= mise_en_circulation <= date.today()):
        mise_en_circulation = None
    ligne = {
        "ordre": ordre,
        "categorie": CATEGORIES.get(v["categorie"]),
        "offre": _offre(v["offre"], garanties),
        "immatriculation": _texte(v["matricule"]),
        "genre": GENRES.get(str(v["genre"] or "").strip().upper(), v["genre"]),
        "carrosserie": CARROSSERIES.get(str(v["carrosserie"] or "").strip().upper(), v["carrosserie"]),
        "energie": v["energie"],
        "puissance": _positif(v["puissancefiscale"]),
        "places": _positif(v["nombreplace"]),
        "valeur_neuve": _positif(v["valeurneuve"]),
        "valeur_declaree": _positif(v["valeurvenale"]),
        "chassis": _texte(v["numchassis"]) or _texte(lus.get("chassis")),
        "mise_en_circulation": mise_en_circulation,
        "marque": marque,
        "modele": _modele_vehicule(marque, v["modele"], lus.get("modele")),
        "remorque": "OUI" if "REMORQUE" in genre else None if remorquee is None else _oui_non(remorquee),
        "charge_utile": _positif(v["chargeutile"]),
        "type_engin": (None if v["categorie"] in ("", "000")
                       else "ENGIN DE CHANTIER" if v["categorie"] == "209" or "ENGIN" in genre else "NEANT"),
        "option_securite_routiere": option_securite,
        "nom_carte_grise": _texte(" ".join(p for p in (_texte(v["nom"]), _texte(v["prenoms"])) if p)),
        "adresse": _texte(v["adresse1"]),
        "type_transport": _type_transport(v),
        "personnes_transportees": personnes,
        "option_assistance": _option_assistance(v, acquises["g_assistance"]),
        "double_commande": _double_commande(usage, carrosserie),
        "usage": USAGES.get(v["categorie"]),
        "avec_remorque": None if remorquee is None else _oui_non(remorquee),
        "cylindree": _positif(lus.get("cylindree")),
        "alarme": None if v["codealarme"] is None else _oui_non(v["codealarme"] in ALARMES),
        "gps": None if v["codealarme"] is None else _oui_non(v["codealarme"] in GPS),
        "valeur_accessoires": _positif(v["valeuraccessoire"]),
        "piece_vehicule": None if carte_grise is None else "CARTE GRISE",
    }
    # Garanties : sans aucune garantie enregistrée (devis repris en en-tête seul), rien n'est su
    if garanties:
        ligne.update({cle: _oui_non(acquise) for cle, acquise in acquises.items()})
        ligne.update({
            "choix_recours_anticipe": ligne["g_recours_anticipe"], "choix_recours_express": ligne["g_recours_express"],
            "choix_protection_conducteur": ligne["g_protection_conducteur"], "choix_nsia_auto_plus": ligne["g_nsia_auto_plus"],
            # Une seule option d'individuelle chauffeur au fichier
            "option_individuelle_chauffeur": next((o for o in listes["indivchauffeur"].valeurs if o.startswith("OPTION")), None)
            if acquises["g_individuelle_chauffeur"] else "NEANT",
        })
    # Colonnes à liste : une valeur de la liste ou rien (le modèle est déjà choisi parmi ceux de sa marque)
    for cle, liste in COLONNES:
        if liste and liste != "modele" and ligne.get(cle) is not None:
            ligne[cle] = listes[liste].choix(ligne[cle])
    return ligne


# ------------------------------------------------------------------ classeur
def _lettres(rang):
    lettres = ""
    while rang:
        rang, reste = divmod(rang - 1, 26)
        lettres = chr(65 + reste) + lettres
    return lettres


def classeur_risques(lignes):
    """Modèle rempli, une ligne par véhicule dès la ligne 2 ; listes masquées et contrôles de saisie inchangés."""
    modele = _modele()
    contenu = dict(modele["fichiers"])
    rangs = {}
    for rang, texte in enumerate(modele["textes"]):
        rangs.setdefault(texte, rang)
    base, nouveaux, references, rangees = len(modele["textes"]), [], 0, []
    for numero, ligne in enumerate(lignes, start=2):
        cellules = []
        for colonne, (cle, _) in enumerate(COLONNES, start=1):
            valeur, ref = ligne.get(cle), f"{_lettres(colonne)}{numero}"
            if valeur is None or valeur == "":
                continue
            if isinstance(valeur, date):
                # Date Excel au format jj/mm/aaaa (seul style ajouté au modèle)
                cellules.append(f'<c r="{ref}" s="1"><v>{(valeur - date(1899, 12, 30)).days}</v></c>')
            elif isinstance(valeur, (int, float)):
                cellules.append(f'<c r="{ref}"><v>{valeur}</v></c>')
            else:
                texte = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f￾￿]", "", str(valeur))
                if texte not in rangs:
                    rangs[texte] = base + len(nouveaux)
                    nouveaux.append(texte)
                references += 1
                cellules.append(f'<c r="{ref}" t="s"><v>{rangs[texte]}</v></c>')
        rangees.append(f'<row r="{numero}" spans="1:{len(COLONNES)}">{"".join(cellules)}</row>')

    feuille = contenu[FEUILLE].decode("utf-8")
    feuille = feuille.replace("</sheetData>", "".join(rangees) + "</sheetData>", 1)
    # Colonnes lisibles pour compléter les cellules vides (à la largeur du modèle, la date s'affiche « ######## »)
    feuille = feuille.replace("<sheetData>", f'<cols><col min="1" max="{len(COLONNES)}" width="22" customWidth="1"/></cols><sheetData>', 1)
    feuille = feuille.replace('<dimension ref="A1:BK1"/>', f'<dimension ref="A1:BK{len(lignes) + 1}"/>', 1)
    textes = contenu["xl/sharedStrings.xml"].decode("utf-8")
    textes = textes.replace("</sst>", "".join(f'<si><t xml:space="preserve">{escape(t)}</t></si>' for t in nouveaux) + "</sst>", 1)
    textes = re.sub(r'(<sst[^>]*?) count="(\d+)" uniqueCount="(\d+)"', lambda m: (
        f'{m.group(1)} count="{int(m.group(2)) + references}" uniqueCount="{int(m.group(3)) + len(nouveaux)}"'), textes, count=1)
    styles = contenu["xl/styles.xml"].decode("utf-8")
    styles = styles.replace("<fonts ", '<numFmts count="1"><numFmt numFmtId="164" formatCode="dd/mm/yyyy"/></numFmts><fonts ', 1)
    styles = styles.replace('<cellXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/></cellXfs>',
                            '<cellXfs count="2"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
                            '<xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/></cellXfs>', 1)
    contenu.update({FEUILLE: feuille.encode("utf-8"), "xl/sharedStrings.xml": textes.encode("utf-8"),
                    "xl/styles.xml": styles.encode("utf-8")})
    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, "w", zipfile.ZIP_DEFLATED) as archive:
        for nom, _ in modele["fichiers"]:
            archive.writestr(nom, contenu[nom])
    return tampon.getvalue()


# ------------------------------------------------------------------ API
def _entete(cursor, contrat, pk):
    """Produit et numéro de la pièce pour le nom du fichier : police de la compagnie si elle est saisie, sinon la nôtre."""
    t = TABLES[contrat]
    numeros = "e.numeropolicecompagnie, e.numeropolice" if contrat else "NULL, e.numerodevis"
    cursor.execute(f"SELECT e.idproduit, {numeros} FROM {t['entete']} e WHERE e.{t['cle']} = %s", [pk])
    ligne = cursor.fetchone()
    if not ligne:
        return None
    produit, compagnie, numero = ligne
    if len(re.findall(r"\d", compagnie or "")) < 6:  # « RAS » et autres saisies qui ne sont pas un numéro
        compagnie = None
    return {"idproduit": produit, "reference": re.sub(r"[^A-Za-z0-9-]", "", compagnie or numero or "") or str(pk)}


def risques(cursor, contrat, pk):
    """(numéro de l'avenant, véhicules à exporter) d'un contrat ou d'un devis."""
    if not contrat:
        return 0, _vehicules(cursor, False, cle=pk)
    periode = periode_contrat(cursor, pk)
    if periode and periode["EstBase"] and len(periode["Contrats"]) > 1:
        return 0, _vehicules(cursor, True, _objets_a_jour(cursor, periode))
    avenant = periode["Contrats"].index(pk) if periode and pk in periode["Contrats"] else 0
    return avenant, _vehicules(cursor, True, cle=pk)


def _exporter(contrat, pk):
    with connection.cursor() as cursor:
        entete = _entete(cursor, contrat, pk)
        if not entete:
            return Response({"detail": f"{'Contrat' if contrat else 'Devis'} introuvable."}, status=status.HTTP_404_NOT_FOUND)
        if entete["idproduit"] != ID_PRODUIT_AUTO:
            return Response({"detail": "L'export des véhicules ne concerne que l'Automobile."}, status=status.HTTP_400_BAD_REQUEST)
        avenant, vehicules = risques(cursor, contrat, pk)
    if not vehicules:
        return Response({"detail": f"Aucun véhicule n'est enregistré sur ce {'contrat' if contrat else 'devis'}."},
                        status=status.HTTP_400_BAD_REQUEST)
    cartes = _cartes_grises(vehicules)
    fichier = classeur_risques([valeurs_vehicule(v, ordre, cartes[v["id"]]) for ordre, v in enumerate(vehicules, start=1)])
    piece = f"{entete['reference']}_AVENANT_{avenant}" if contrat else f"DEVIS_{entete['reference']}"
    reponse = HttpResponse(fichier, content_type=TYPE_EXCEL)
    reponse["Content-Disposition"] = f'attachment; filename="RISQUES_{piece}_{datetime.now():%Y%m%d_%H%M}.xlsx"'
    return reponse


@api_view(["GET"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
def risques_devis(request, iddevis):
    """GET /api/auto/risques/devis/<iddevis>/ : véhicules du devis au fichier d'import NSIA."""
    return _exporter(False, iddevis)


@api_view(["GET"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
def risques_contrat(request, idcontrat):
    """GET /api/auto/risques/contrat/<idcontrat>/ : véhicules du contrat au fichier d'import NSIA."""
    return _exporter(True, idcontrat)
