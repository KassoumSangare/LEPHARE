"""
Consommations Oreole Santé : état détaillé des consommations de chaque souscripteur, famille par famille (demande du 2026-12-02 : « la
statistique du fichier doit être consultable et exportable selon l'entreprise ou autre. Le rendu doit être comme le fichier » reçu d'OREOLE,
TRANSMISSION_STATISTIQUES_2026 OREOLE SANTE RENOUV 2027 ; « tu dois tenir compte quand c'est un particulier ou une société »).

Les classeurs d'OREOLE (entreprises, CGA, particuliers ; une feuille par souscripteur, une ligne par famille) :
- PRIME 2026 : cotisation de la famille, parts IA et AFA comprises ; PRIME SANTE = PRIME 2026 - part IA - part AFA ;
- PRIME SANTE AU <arrêté> = PRIME SANTE / 12 x mois couverts ; DEPENSES AU <arrêté> = remboursements des relevés du gestionnaire ;
- S/P = dépenses / prime santé de la période ; taux d'ajustement provisoire du barème (BAREME) ;
- taux à titre commercial décidé par OREOLE ; montant de la majoration = PRIME 2026 x taux ; PRIME 2027 = PRIME 2026 + majoration, 0 pour une
  famille sortante ;
- société (entreprise ou CGA) : prime de base, majoration ou surprime, bloc global (prime totale santé, prime et dépenses de la période, S/P) ;
  particulier : sa famille seule, NOUVELLE PRIME 2026, sans bloc global.
Sources :
- familles et primes : packages Oreole Santé (lephare_oreole_adherent) de la période en cours à la date d'arrêté ; police émise (avec ses
  incorporations), sinon le dernier devis du client (particuliers non émis). Police reprise sans volet IA ni AFA (cotisation = part Santé) :
  parts IA et AFA de l'offre, comme les classeurs ;
- dépenses : lephare_sante_prestation (mt_rembourse) du matricule de l'assuré principal, date de clôture du relevé comprise entre l'effet du
  contrat et l'arrêté ; famille du gestionnaire absente du contrat (même police du gestionnaire, société seulement) : ligne sans prime ;
- PRIME 2027 : devis de renouvellement (package REN du contrat), famille absente du renouvellement = sortante ; taux commercial déduit
  (PRIME 2027 / PRIME 2026 - 1), modifiable à l'écran et repris dans l'export ;
- nature : CGA (garant OREOLE CGA des relevés ou « CGA » dans le nom), particulier (personne physique, police OREOLE SANTE ou FAMILLE du
  gestionnaire, ou devis d'une seule famille au nom du souscripteur), sinon entreprise ;
- bénéficiaires : effectif du gestionnaire, sinon personnes et ayants droit du devis, sinon bénéficiaires présents dans les relevés ;
- matricule (2026-12-04) : une famille du contrat dont le matricule n'est connu ni des relevés ni de l'effectif du gestionnaire prend les
  dépenses de l'assuré principal de l'effectif au nom le plus proche, s'il est seul de ce nom et rattaché à aucune autre famille
  (MatriculeGestionnaire, à corriger dans le contrat) ; une famille absente du contrat porte le nom de l'effectif.
GET  /api/consommations/statistiques/?arrete=AAAA-MM-JJ   états de tous les souscripteurs (droit consommations.view)
POST /api/consommations/statistiques/export/             classeur Excel au modèle OREOLE : Arrete, Nature, Cles, Taux (droit consommations.view)
"""

import datetime as dt
import io
import re
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from django.db import DatabaseError, connection
from django.http import HttpResponse
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from rest_framework import permissions, status
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.response import Response

from autorisations.journal import journaliser
from production.renouvellement import AUTHENTIFICATION, _lignes

from .consommations import OREOLE, SOURCE_SOUSCRIPTIONS, ErreurConsommation, _iso, _nombre, _reponse, lire_date, normaliser, sql_programme
from .excel_resultats import Resultats
from .oreole import CODE_PAR_OPTION, _sens_disponible

ZERO = Decimal(0)
CENTIME = Decimal("0.01")
DOUZE = Decimal(12)
ENTREPRISE, CGA, PARTICULIER = "ENTREPRISE", "CGA", "PARTICULIER"
NATURES = {ENTREPRISE: "Entreprises", CGA: "CGA", PARTICULIER: "Particuliers"}
ORDRE_NATURES = [ENTREPRISE, CGA, PARTICULIER]
GARANT_CGA = "OREOLE CGA"
POLICES_PARTICULIERS = re.compile(r"^(OREOLE SANTE( PLUS)?$|FAMILLE\b)")
MOTS_SANS_SENS = {"MME", "MR", "MLLE", "M", "EPSE", "EP", "VVE", "ET", "DE", "DU", "LA", "LE", "LES", "DES", "SA", "SARL", "CI"}
# Barème des classeurs : =IF(K<71%,"0%",IF(K<86%,"30%",IF(K<101%,"40%",IF(K<121%,"50%",IF(K<136%,"80%",IF(K>135%,"100%"))))))
BAREME = [(Decimal("0.71"), Decimal("0")), (Decimal("0.86"), Decimal("0.30")), (Decimal("1.01"), Decimal("0.40")),
          (Decimal("1.21"), Decimal("0.50")), (Decimal("1.36"), Decimal("0.80"))]
TAUX_AU_DELA = Decimal("1")
OPTION_PAR_CODE = {code: option for option, code in CODE_PAR_OPTION.items()}
SORTIE, HORS_CONTRAT = "Sortie au renouvellement", "Absente du contrat"


# ------------------------------------------------------------------ règles
def taux_bareme(sp):
    """Taux d'ajustement provisoire du barème d'OREOLE pour un S/P (fraction), None sans S/P."""
    if sp is None:
        return None
    sp = Decimal(str(sp))
    return next((taux for seuil, taux in BAREME if sp < seuil), TAUX_AU_DELA)


def mois_couverts(debut, fin):
    """Mois de prime acquis du début de couverture au jour de fin inclus : mois entiers, mois entamé au prorata (30 jours), de 0 à 12."""
    if not debut or not fin or fin < debut:
        return ZERO
    lendemain = fin + dt.timedelta(days=1)
    mois = Decimal((lendemain.year - debut.year) * 12 + lendemain.month - debut.month)
    if lendemain.day != debut.day:
        mois += Decimal(lendemain.day - debut.day) / Decimal(30)
    return min(max(mois.quantize(CENTIME, ROUND_HALF_UP), ZERO), DOUZE)


def matricule_gestionnaire(texte):
    chiffres = re.sub(r"\D", "", str(texte or ""))
    return int(chiffres) if chiffres and int(chiffres) > 0 else None


def _mots(texte):
    return {m for m in re.split(r"[^A-Z0-9]+", normaliser(texte)) if len(m) > 1 and m not in MOTS_SANS_SENS}


def nature_souscripteur(client, type_personne, garants, polices, familles):
    """CGA, particulier ou entreprise (voir l'en-tête). familles : noms des assurés principaux du contrat."""
    nom = normaliser(client)
    if GARANT_CGA in garants or re.search(r"\bCGA\b", nom):
        return CGA
    if type_personne == 1 or any(POLICES_PARTICULIERS.match(normaliser(p)) for p in polices if p):
        return PARTICULIER
    if type_personne == 2:
        return ENTREPRISE
    if len(familles) == 1 and _mots(nom) & _mots(familles[0]):
        return PARTICULIER
    return ENTREPRISE


def option_famille(colleges, code_offre, libelle_offre):
    """Option de la famille : collège du gestionnaire (OPTION 3), sinon option de l'offre, sinon son libellé."""
    for college, _nombre_actes in colleges.most_common():
        trouve = re.search(r"OPTION\s*(\d+)", normaliser(college))
        if trouve:
            return trouve.group(1)
    if code_offre in OPTION_PAR_CODE:
        return str(OPTION_PAR_CODE[code_offre])
    return libelle_offre or ""


def prime_famille(f, sans_volets):
    """Prime annuelle de la famille hors cartes, parts IA et AFA, part Santé, prime de base et majoration ou surprime.
    sans_volets : package sans devis IA ni AFA ; une famille enregistrée sans parts y paie quand même celles de l'offre (polices reprises)."""
    ia, afa = Decimal(f["partia"] or 0), Decimal(f["partafa"] or 0)
    sante = Decimal(f["partsante"] or 0) - Decimal(f["montantcartes"] or 0)
    if sans_volets and not ia and not afa:
        ia, afa = Decimal(f["offre_ia"] or 0), Decimal(f["offre_afa"] or 0)
    prime = sante + ia + afa
    ajustement = Decimal(f["montantreduction"] or 0)
    majoration = Decimal(f["surprimeage"] or 0) + Decimal(f["surprimeaffection"] or 0) + (ajustement if f.get("sens") == "M" else -ajustement)
    return {"prime": prime, "ia": ia, "afa": afa, "sante": sante, "base": prime - majoration, "majoration": majoration}


def _cle_famille(f):
    return matricule_gestionnaire(f["matricule"]) or normaliser(f["assure"])


SEUIL_NOM = 0.75


def _jetons(texte):
    return [m for m in re.split(r"[^A-Z0-9]+", normaliser(texte)) if len(m) > 1 and m not in MOTS_SANS_SENS]


def _jeton_proche(a, b):
    return a == b or (len(a) >= 4 and len(b) >= 4 and SequenceMatcher(None, a, b).ratio() >= 0.85)


def ressemblance(nom_a, nom_b):
    """Part des mots du nom le plus court retrouvés dans l'autre (orthographe voisine admise : DJETTI / DJETI), 0 sous deux mots communs."""
    a, b = _jetons(nom_a), _jetons(nom_b)
    if not a or not b:
        return 0
    courts, longs = (a, b) if len(a) <= len(b) else (b, a)
    communs = sum(1 for x in courts if any(_jeton_proche(x, y) for y in longs))
    return communs / len(courts) if communs >= 2 else 0


def rapprocher(etats, familles, prestations, principaux, connus):
    """(clé d'état, clé de famille) -> matricule du gestionnaire, pour les familles dont le matricule enregistré n'apparaît ni dans les
    relevés ni dans l'effectif du gestionnaire (saisie erronée, matricule d'un ayant droit, vide) : assuré principal de l'effectif au nom le
    plus proche (SEUIL_NOM), seul à ce score, que ne porte aucune autre famille de LE PHARE. principaux : matricule -> nom de l'effectif."""
    if not principaux:
        return {}
    avec_depenses = {p["matricule_assure"] for p in prestations if p["matricule_assure"]}
    utilises, a_rapprocher = set(), []
    for e in etats:
        for pkg in e["Packages"]:
            for f in familles.get(pkg["iddevis"], []):
                m = matricule_gestionnaire(f["matricule"])
                if m:
                    utilises.add(m)
                if not m or (m not in avec_depenses and m not in connus):
                    a_rapprocher.append((e["Cle"], f))
    index = defaultdict(set)
    for m, nom in principaux.items():
        if m not in utilises:
            for jeton in _jetons(nom):
                index[jeton].add(m)
    choix, noms_par_matricule = {}, defaultdict(set)
    for cle_etat, f in a_rapprocher:
        candidats = set().union(*(index.get(j, set()) for j in _jetons(f["assure"]))) if _jetons(f["assure"]) else set()
        notes = sorted(((ressemblance(f["assure"], principaux[m]), m) for m in candidats), reverse=True)
        if notes and notes[0][0] >= SEUIL_NOM and (len(notes) == 1 or notes[1][0] < notes[0][0]):
            choix[(cle_etat, _cle_famille(f))] = notes[0][1]
            noms_par_matricule[notes[0][1]].add(normaliser(f["assure"]))
    # Un même matricule du gestionnaire proposé à deux familles de noms différents : aucune des deux
    return {cle: m for cle, m in choix.items() if len(noms_par_matricule[m]) == 1}


# ------------------------------------------------------------------ lecture
SQL_PACKAGES = """
    SELECT p.iddevis_sante AS iddevis, p.acte, p.iddevis_ia, p.iddevis_afa, d.numerodevis, d.idclient, d.statut,
           d.dateeffet::date AS effet_devis, d.dateexpiration::date AS echeance_devis,
           c.idcontrat, c.numeropolice, c.dateeffet::date AS effet_contrat, c.dateexpiration::date AS echeance_contrat,
           TRIM(COALESCE(cl.nom, '') || ' ' || COALESCE(cl.prenoms, '')) AS client, q.typepersonne
    FROM lephare_oreole_package p
    JOIN stddevis d ON d.iddevis = p.iddevis_sante
    LEFT JOIN stdcontrat c ON c.iddevis = p.iddevis_sante AND COALESCE(c.idcontratannulation, 0) = 0
    LEFT JOIN stdclient cl ON cl.idclient = d.idclient
    LEFT JOIN stdqualite q ON q.idqualite = cl.idqualite
    WHERE COALESCE(c.dateeffet, d.dateeffet)::date <= %(arrete)s AND COALESCE(c.dateexpiration, d.dateexpiration)::date >= %(arrete)s
    ORDER BY p.iddevis_sante, c.idcontrat
"""

SQL_FAMILLES = """
    SELECT s.iddevis, s.idadherent, TRIM(COALESCE(a.nom, '') || ' ' || COALESCE(a.prenom, '')) AS assure,
           COALESCE(NULLIF(TRIM(a.matricule), ''),
                    (SELECT TRIM(f.matricule) FROM stdaffilie f WHERE f.idadherent = s.idadherent AND f.lien = 'A' ORDER BY f.idaffilie LIMIT 1), '') AS matricule,
           a.dateadhesion::date AS adhesion, a.datesortie::date AS sortie, o.code AS code_offre, o.libelle AS offre,
           COALESCE(o.partia, 0) AS offre_ia, COALESCE(o.partafa, 0) AS offre_afa, s.personnes, s.partsante, s.partia, s.partafa,
           s.surprimeage, s.surprimeaffection, s.montantcartes, s.montantreduction, {sens} AS sens,
           (SELECT COUNT(*) FROM stdaffilie f WHERE f.idadherent = s.idadherent) AS affilies
    FROM lephare_oreole_adherent s JOIN stdadherent a ON a.idadherent = s.idadherent LEFT JOIN lephare_oreole_offre o ON o.idoffre = s.idoffre
    WHERE s.iddevis = ANY(%s) ORDER BY s.iddevis, s.idadherent
"""


def retenir(packages):
    """États de la période : une police émise (packages de ses contrats, base AFN ou REN d'abord), sinon le dernier devis actif d'un client
    sans police émise sur la période."""
    vus, emis, devis = set(), defaultdict(list), {}
    for p in packages:
        if p["iddevis"] in vus:
            continue
        vus.add(p["iddevis"])
        if p["idcontrat"]:
            emis[p["numeropolice"]].append(p)
    clients_emis = {p["idclient"] for ps in emis.values() for p in ps}
    for p in packages:
        if p["idcontrat"] or p["idclient"] in clients_emis or p["acte"] not in ("AFN", "REN") or p["statut"] not in ("ACTIVE", "ACTIF"):
            continue
        if p["idclient"] not in devis or p["iddevis"] > devis[p["idclient"]]["iddevis"]:
            devis[p["idclient"]] = p
    etats = []
    for police, ps in emis.items():
        ps.sort(key=lambda p: (p["acte"] not in ("AFN", "REN"), p["effet_contrat"], p["iddevis"]))
        base = ps[0]
        etats.append({"Cle": f"P{police}", "Police": police, "Emis": True, "Base": base, "Packages": ps, "Debut": base["effet_contrat"],
                      "Echeance": base["echeance_contrat"], "Contrats": [p["idcontrat"] for p in ps]})
    for p in devis.values():
        etats.append({"Cle": f"D{p['iddevis']}", "Police": "", "Emis": False, "Base": p, "Packages": [p], "Debut": p["effet_devis"],
                      "Echeance": p["echeance_devis"], "Contrats": []})
    return etats


def _arrete(cursor, params):
    texte = str(params.get("arrete") or params.get("Arrete") or "").strip()
    if texte:
        arrete = lire_date(texte)
        if not arrete:
            raise ErreurConsommation("Date d'arrêté illisible.")
        return arrete
    cursor.execute(f"SELECT MAX(date_cloture) FROM lephare_sante_prestation p WHERE {sql_programme(OREOLE)}")
    return cursor.fetchone()[0] or dt.date.today()


def _charger(cursor, arrete):
    cursor.execute("SELECT to_regclass('public.lephare_oreole_package') IS NOT NULL")
    if not cursor.fetchone()[0]:
        raise ErreurConsommation("La branche Oreole Santé n'est pas installée sur cette base (migration production 0205).")
    etats = retenir(_lignes(cursor, SQL_PACKAGES, {"arrete": arrete}))
    contrats = [i for e in etats for i in e["Contrats"]]
    renouvellements = {}
    if contrats:
        for r in _lignes(cursor, """
                SELECT DISTINCT ON (p.idcontratbase) p.idcontratbase, p.iddevis_sante AS iddevis, p.iddevis_ia, p.iddevis_afa, d.numerodevis
                FROM lephare_oreole_package p JOIN stddevis d ON d.iddevis = p.iddevis_sante
                WHERE p.acte = 'REN' AND p.idcontratbase = ANY(%s) ORDER BY p.idcontratbase, p.iddevis_sante DESC""", [contrats]):
            renouvellements[r["idcontratbase"]] = r
    for e in etats:
        ren = [renouvellements[i] for i in e["Contrats"] if i in renouvellements]
        e["Renouvellement"] = max(ren, key=lambda r: r["iddevis"]) if ren else None
    polices = [e["Police"] for e in etats if e["Police"]]
    resiliations = {}
    if polices:
        cursor.execute("""SELECT c.numeropolice, MIN(c.dateeffet::date) FROM stdcontrat c JOIN stdavenant a ON a.idavenant = c.idavenant
                          WHERE a.codeavenant = 'RES' AND c.numeropolice = ANY(%s) AND COALESCE(c.idcontratannulation, 0) = 0 GROUP BY 1""", [polices])
        resiliations = dict(cursor.fetchall())
    for e in etats:
        e["Resiliation"] = resiliations.get(e["Police"])
    ids = [p["iddevis"] for e in etats for p in e["Packages"]] + [e["Renouvellement"]["iddevis"] for e in etats if e["Renouvellement"]]
    familles = defaultdict(list)
    if ids:
        sens = "s.ajustementsens" if _sens_disponible(cursor) else "'R'"
        for f in _lignes(cursor, SQL_FAMILLES.format(sens=sens), [ids]):
            familles[f["iddevis"]].append(f)
    debut = min((e["Debut"] for e in etats if e["Debut"]), default=arrete)
    prestations = _lignes(cursor, f"""
        SELECT matricule_assure, matricule_beneficiaire, garant, police, college, mt_rembourse, date_cloture FROM lephare_sante_prestation p
        WHERE {sql_programme(OREOLE)} AND date_cloture BETWEEN %s AND %s""", [debut, arrete])
    cursor.execute(f"""SELECT matricule_assure, COUNT(*) FROM lephare_sante_effectif e
                       WHERE {sql_programme(OREOLE, 'e.garant')} AND matricule_assure IS NOT NULL AND (date_sortie IS NULL OR date_sortie >= %s)
                             AND (date_effet IS NULL OR date_effet <= %s) GROUP BY 1""", [debut, arrete])
    effectif = dict(cursor.fetchall())
    # Effectif nominatif du gestionnaire (hors personnes ajoutées depuis les souscriptions de LE PHARE) : rapprochement des matricules
    principaux, connus = {}, set()
    cursor.execute(f"""SELECT e.matricule_beneficiaire, e.matricule_assure, TRIM(COALESCE(e.nom, '') || ' ' || COALESCE(e.prenoms, '')), e.statut
                       FROM lephare_sante_effectif e LEFT JOIN lephare_sante_releve r ON r.idreleve = e.idreleve
                       WHERE {sql_programme(OREOLE, 'e.garant')} AND COALESCE(r.fichier, '') <> %s""", [SOURCE_SOUSCRIPTIONS])
    for beneficiaire, assure, nom, statut in cursor.fetchall():
        connus.update(m for m in (beneficiaire, assure) if m)
        if assure and nom and (beneficiaire == assure or statut == "A"):
            principaux[assure] = nom
    return etats, familles, prestations, effectif, principaux, connus


# ------------------------------------------------------------------ calcul
def construire(etats, familles, prestations, effectif, arrete, rapprochements=None, principaux=None):
    """États détaillés (lignes par famille, taux commercial par défaut) et dépenses que rien ne rattache à un contrat.
    rapprochements : voir rapprocher ; principaux : noms de l'effectif du gestionnaire, pour les familles absentes du contrat."""
    rapprochements, principaux = rapprochements or {}, principaux or {}
    par_matricule = defaultdict(list)
    for p in prestations:
        if p["matricule_assure"]:
            par_matricule[p["matricule_assure"]].append(p)
    rattaches, familles_emises = set(), set()
    resultat = []
    for e in etats:
        debut = e["Debut"]
        fin = min(d for d in (arrete, e["Echeance"], e["Resiliation"] and e["Resiliation"] - dt.timedelta(days=1)) if d)
        suivantes = {}
        if e["Renouvellement"]:
            sans_volets = not e["Renouvellement"]["iddevis_ia"] and not e["Renouvellement"]["iddevis_afa"]
            for f in familles.get(e["Renouvellement"]["iddevis"], []):
                suivantes.setdefault(_cle_famille(f), prime_famille(f, sans_volets)["prime"])
                suivantes.setdefault(normaliser(f["assure"]), suivantes[_cle_famille(f)])
        lignes, vues, depenses_etat, matricules_etat = [], set(), [], set()
        for pkg in e["Packages"]:
            sans_volets = not pkg["iddevis_ia"] and not pkg["iddevis_afa"]
            for f in familles.get(pkg["iddevis"], []):
                cle = _cle_famille(f)
                if cle in vues:
                    continue
                vues.add(cle)
                rapproche = rapprochements.get((e["Cle"], cle))
                matricule = rapproche or matricule_gestionnaire(f["matricule"])
                ps = [p for p in par_matricule.get(matricule, []) if not debut or p["date_cloture"] >= debut] if matricule else []
                if matricule:
                    matricules_etat.add(matricule)
                depenses_etat.extend(ps)
                prime = prime_famille(f, sans_volets)
                debut_famille = max(d for d in (debut, f["adhesion"]) if d) if (debut or f["adhesion"]) else None
                mois = mois_couverts(debut_famille, min(d for d in (fin, f["sortie"]) if d))
                depenses = sum((p["mt_rembourse"] for p in ps), ZERO)
                consommants = len({p["matricule_beneficiaire"] for p in ps})
                ligne = {
                    "Cle": f"{e['Cle']}-{f['idadherent']}", "Assure": f["assure"], "Matricule": f["matricule"],
                    "Beneficiaires": effectif.get(matricule) or max(f["personnes"] or 1, f["affilies"] or 0, consommants),
                    "Option": option_famille(Counter(p["college"] for p in ps), f["code_offre"], f["offre"]),
                    "PrimeBase": prime["base"], "Majoration": prime["majoration"], "Prime": prime["prime"], "PartIA": prime["ia"], "PartAFA": prime["afa"],
                    "PrimeSante": prime["sante"], "Mois": mois, "PrimeSantePeriode": (prime["sante"] * mois / DOUZE).quantize(CENTIME, ROUND_HALF_UP),
                    "Depenses": depenses, "HorsContrat": False, "Sortie": False, "PrimeSuivante": None, "TauxCommercial": ZERO,
                    "MatriculeGestionnaire": str(rapproche) if rapproche else None,
                }
                if e["Renouvellement"]:
                    suivante = suivantes.get(cle, suivantes.get(normaliser(f["assure"])))
                    if suivante is None:
                        ligne["Sortie"] = True
                    else:
                        ligne["PrimeSuivante"] = suivante
                        if prime["prime"]:
                            ligne["TauxCommercial"] = (suivante / prime["prime"] - 1).quantize(Decimal("1E-10"), ROUND_HALF_UP)
                lignes.append(ligne)
        # Devis non émis d'un client en double dont les familles sont déjà sur une police émise : écarté
        if not e["Emis"] and vues and len(vues & familles_emises) * 2 >= len(vues):
            continue
        if e["Emis"]:
            familles_emises |= vues
        rattaches |= matricules_etat
        # Famille sans option connue (ni collège du gestionnaire, ni offre d'une option) : celle des autres familles de l'état
        options = Counter(l["Option"] for l in lignes if str(l["Option"]).isdigit())
        for l in lignes:
            if options and not str(l["Option"]).isdigit():
                l["Option"] = options.most_common(1)[0][0]
        polices = Counter(p["police"] for p in depenses_etat if p["police"])
        garants = {p["garant"] for p in depenses_etat if p["garant"]}
        base = e["Base"]
        resultat.append({
            "Cle": e["Cle"], "Nom": base["client"] or f"Devis {base['numerodevis']}", "Police": e["Police"], "NumeroDevis": base["numerodevis"],
            "IdDevis": base["iddevis"], "Emis": e["Emis"], "Debut": debut, "Echeance": e["Echeance"],
            "Nature": nature_souscripteur(base["client"], base["typepersonne"], garants, polices, [l["Assure"] for l in lignes]),
            "PoliceGestionnaire": polices.most_common(1)[0][0] if polices else "", "Garant": sorted(garants)[0] if garants else "",
            "Renouvellement": {"IdDevis": e["Renouvellement"]["iddevis"], "Numero": e["Renouvellement"]["numerodevis"]} if e["Renouvellement"] else None,
            "Lignes": lignes,
        })

    # Familles du gestionnaire absentes du contrat : sur la police du gestionnaire d'une seule société
    societes_par_police = defaultdict(list)
    for etat in resultat:
        if etat["Nature"] != PARTICULIER and etat["PoliceGestionnaire"]:
            societes_par_police[etat["PoliceGestionnaire"]].append(etat)
    absentes = defaultdict(list)
    for p in prestations:
        if p["matricule_assure"] and p["matricule_assure"] not in rattaches:
            absentes[p["matricule_assure"]].append(p)
    for matricule, ps in sorted(absentes.items()):
        police = Counter(p["police"] for p in ps).most_common(1)[0][0]
        cibles = societes_par_police.get(police, [])
        if len(cibles) != 1:
            continue
        etat = cibles[0]
        ps = [p for p in ps if not etat["Debut"] or p["date_cloture"] >= etat["Debut"]]
        if not ps:
            continue
        rattaches.add(matricule)
        etat["Lignes"].append({
            "Cle": f"{etat['Cle']}-M{matricule}", "Assure": principaux.get(matricule) or f"MATRICULE {matricule}", "Matricule": str(matricule),
            "Beneficiaires": effectif.get(matricule) or len({p["matricule_beneficiaire"] for p in ps}),
            "Option": option_famille(Counter(p["college"] for p in ps), None, ""), "PrimeBase": None, "Majoration": None, "Prime": None,
            "PartIA": None, "PartAFA": None, "PrimeSante": None, "Mois": None, "PrimeSantePeriode": None,
            "Depenses": sum((p["mt_rembourse"] for p in ps), ZERO), "HorsContrat": True, "Sortie": False, "PrimeSuivante": None, "TauxCommercial": None,
            "MatriculeGestionnaire": None,
        })

    non_rattachees = defaultdict(lambda: {"Familles": set(), "Depenses": ZERO})
    for p in prestations:
        if p["matricule_assure"] not in rattaches:
            x = non_rattachees[(p["garant"], p["police"])]
            x["Familles"].add(p["matricule_assure"])
            x["Depenses"] += p["mt_rembourse"]
    resultat.sort(key=lambda etat: (ORDRE_NATURES.index(etat["Nature"]), normaliser(etat["Nom"])))
    return resultat, [{"Garant": g, "Police": pol, "Familles": len(x["Familles"]), "Depenses": x["Depenses"]}
                      for (g, pol), x in sorted(non_rattachees.items(), key=lambda kv: -kv[1]["Depenses"])]


def _taux_saisi(valeur):
    try:
        taux = Decimal(str(valeur).replace(",", ".").strip())
    except (InvalidOperation, ValueError):
        return None
    return taux if Decimal(-1) <= taux <= Decimal(10) else None


def appliquer(etat, taux=None):
    """Taux commerciaux saisis (clé de famille -> fraction), majoration, prime suivante, S/P et totaux de l'état."""
    taux = taux or {}
    for l in etat["Lignes"]:
        if l["HorsContrat"]:
            l.update({"SP": None, "TauxBareme": None, "Montant": None, "PrimeSuivanteRetenue": None})
            continue
        derive = l["TauxCommercial"]
        saisi = _taux_saisi(taux[l["Cle"]]) if l["Cle"] in taux else None
        if saisi is not None:
            l["TauxCommercial"] = saisi
        l["SP"] = (l["Depenses"] / l["PrimeSantePeriode"]) if l["PrimeSantePeriode"] else None
        l["TauxBareme"] = taux_bareme(l["SP"])
        # Prime du renouvellement reprise au franc près tant que son taux n'est pas changé
        if l["PrimeSuivante"] is not None and abs(l["TauxCommercial"] - derive) < Decimal("1E-9"):
            l["Montant"] = l["PrimeSuivante"] - l["Prime"]
        else:
            l["Montant"] = (l["Prime"] * l["TauxCommercial"]).quantize(CENTIME, ROUND_HALF_UP)
        l["PrimeSuivanteRetenue"] = ZERO if l["Sortie"] else l["Prime"] + l["Montant"]
    somme = lambda cle: sum((l[cle] for l in etat["Lignes"] if l[cle] is not None), ZERO)  # noqa: E731
    periode, depenses = somme("PrimeSantePeriode"), somme("Depenses")
    sp = depenses / periode if periode else None
    etat["Totaux"] = {
        "Familles": len(etat["Lignes"]), "Beneficiaires": sum(l["Beneficiaires"] or 0 for l in etat["Lignes"]), "PrimeBase": somme("PrimeBase"),
        "Majoration": somme("Majoration"), "Prime": somme("Prime"), "PrimeSante": somme("PrimeSante"), "PrimeSantePeriode": periode,
        "Depenses": depenses, "SP": sp, "TauxBareme": taux_bareme(sp), "Montant": somme("Montant"), "PrimeSuivante": somme("PrimeSuivanteRetenue"),
        "Sorties": sum(1 for l in etat["Lignes"] if l["Sortie"]), "HorsContrat": sum(1 for l in etat["Lignes"] if l["HorsContrat"]),
    }
    return etat


def releves_par_mois(prestations):
    """Mois de clôture présents dans les relevés importés de la période : les dépenses ne valent que pour ces mois."""
    mois = defaultdict(lambda: [0, ZERO])
    for p in prestations:
        x = mois[f"{p['date_cloture']:%Y-%m}"]
        x[0] += 1
        x[1] += p["mt_rembourse"]
    return [{"Mois": m, "Prestations": n, "Depenses": d} for m, (n, d) in sorted(mois.items())]


def calculer(params):
    with connection.cursor() as cursor:
        arrete = _arrete(cursor, params)
        etats, familles, prestations, effectif, principaux, connus = _charger(cursor, arrete)
    rapprochements = rapprocher(etats, familles, prestations, principaux, connus)
    resultat, non_rattachees = construire(etats, familles, prestations, effectif, arrete, rapprochements, principaux)
    return arrete, resultat, non_rattachees, releves_par_mois(prestations)


# ------------------------------------------------------------------ consultation
def _json(valeur):
    if isinstance(valeur, Decimal):
        return _nombre(valeur)
    if isinstance(valeur, (dt.date, dt.datetime)):
        return _iso(valeur)
    if isinstance(valeur, dict):
        return {k: _json(v) for k, v in valeur.items()}
    if isinstance(valeur, list):
        return [_json(v) for v in valeur]
    return valeur


def statistiques(params):
    arrete, etats, non_rattachees, releves = calculer(params)
    for e in etats:
        appliquer(e)
    return _json({
        "Arrete": arrete, "Du": min((e["Debut"] for e in etats if e["Debut"]), default=arrete), "Releves": releves, "Natures": [{"Code": n, "Libelle": NATURES[n]} for n in ORDRE_NATURES],
        "Bareme": [{"Jusqua": s, "Taux": t} for s, t in BAREME] + [{"Jusqua": None, "Taux": TAUX_AU_DELA}],
        "Etats": etats, "NonRattachees": non_rattachees,
    })


# ------------------------------------------------------------------ export Excel au modèle OREOLE
POLICE = "Arial Narrow"
TRAIT = Side(style="thin", color="000000")
BORDURE = Border(left=TRAIT, right=TRAIT, top=TRAIT, bottom=TRAIT)
FONDS = {"entete": "F2F2F2", "depenses": "F8CBAD", "sp": "C5E0B4", "bareme": "FFFF00", "commercial": "DDEBF7", "assure": "E2EFDA"}
MONTANT, POURCENT, TAUX = "#,##0", "0.00%", "0%"


def formule_bareme(ref):
    """Formule du taux provisoire des classeurs d'OREOLE, construite sur BAREME."""
    formule = f'"{int(TAUX_AU_DELA * 100)}%"'
    for seuil, taux in reversed(BAREME):
        formule = f'IF({ref}<{int(seuil * 100)}%,"{int(taux * 100)}%",{formule})'
    return "=" + formule


def _nombre_formule(valeur):
    valeur = Decimal(valeur or 0)
    return str(int(valeur)) if valeur == valeur.to_integral_value() else format(valeur.normalize(), "f")


def _valeur_excel(valeur):
    if isinstance(valeur, Decimal):
        return int(valeur) if valeur == valeur.to_integral_value() else float(valeur)
    return valeur


def _ecrire(ws, ligne, colonne, valeur, format_=None, fond=None, taille=11):
    c = ws.cell(ligne, colonne, _valeur_excel(valeur))
    c.font = Font(name=POLICE, size=taille, bold=True)
    c.border = BORDURE
    c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    if format_:
        c.number_format = format_
    if fond:
        c.fill = PatternFill("solid", fgColor=FONDS[fond])
    return c


def _fusionner(ws, l1, c1, l2, c2, valeur, format_=None, fond=None, taille=11):
    for ligne in range(l1, l2 + 1):
        for colonne in range(c1, c2 + 1):
            _ecrire(ws, ligne, colonne, valeur if (ligne, colonne) == (l1, c1) else None, format_, fond, taille)
    if (l1, c1) != (l2, c2):
        ws.merge_cells(start_row=l1, start_column=c1, end_row=l2, end_column=c2)


def _decimal(valeur):
    if valeur is None:
        return ZERO
    return valeur if isinstance(valeur, Decimal) else Decimal(str(valeur))


def _ecrire_formule(resultats, ws, ligne, colonne, formule, resultat, format_=None, fond=None):
    """Formule du modèle OREOLE, enregistrée avec son résultat (excel_resultats : fichier lu sans recalcul, mode protégé)."""
    cellule = _ecrire(ws, ligne, colonne, formule, format_, fond)
    if resultats is not None:
        resultats.noter(cellule, resultat)
    return cellule


def _texte_taux(taux):
    """Résultat de formule_bareme pour un taux du barème : « 30% »."""
    return f"{int(taux * 100)}%"


def _option(valeur):
    return int(valeur) if str(valeur).isdigit() else valeur


def _taux_format(taux):
    return TAUX if taux is None or (Decimal(taux) * 100) == (Decimal(taux) * 100).to_integral_value() else POURCENT


def _mise_en_page(ws, colonnes, titre, nombre_colonnes):
    for i, (_titre, largeur, _fond) in enumerate(colonnes, 1):
        ws.column_dimensions[get_column_letter(i)].width = largeur
    _fusionner(ws, 1, 1, 1, nombre_colonnes, titre, taille=16)
    for colonne in range(1, nombre_colonnes + 1):
        ws.cell(1, colonne).border = Border()
    ws.row_dimensions[1].height = 30
    for i, (libelle, _largeur, fond) in enumerate(colonnes, 1):
        _ecrire(ws, 3, i, libelle, fond=fond or "entete")
    ws.row_dimensions[3].height = 66
    ws.sheet_view.zoomScale = 90
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True


def _feuille_societe(ws, etat, arrete, resultats=None):
    an = etat["Debut"].year if etat["Debut"] else arrete.year
    au, du = f"{arrete:%d/%m/%Y}", f"{etat['Debut']:%d-%m}" if etat["Debut"] else "01-01"
    colonnes = [("N°", 6, None), ("ASSURES", 36, None), ("NBRE BENE", 9, None), ("OPTION", 9, None), ("PRIME DE BASE", 14, None),
                ("MAJORATION OU SURPRIME", 14, None), (f"PRIME {an}", 14, None), ("PRIME SANTE", 14, None), (f"PRIME SANTE AU {au}", 15, None),
                (f"DEPENSES AU {au}", 15, "depenses"), (f"S/P AU {au}", 11, "sp"), ("TAUX D'AJUSTEMENT PROVISOIRE A APPLIQUER", 15, "bareme"),
                ("TAUX D'AJUSTEMENT PROVISOIRE APPLIQUER A TITRE COMMERCIAL", 17, "commercial"), ("MONTANT DE LA MAJORATION", 15, None),
                ("PRIME TOTALE SANTE", 15, None), (f"PRIME TOTALE DE LA PERIODE DU {du} AU {au}", 17, None),
                (f"DEPENSES TOTALES DE LA PERIODE DU {du} AU {au}", 17, None), ("S/P", 10, None), (f"PRIME {an + 1}", 14, "assure"),
                ("OBSERVATIONS", 22, None)]
    _mise_en_page(ws, colonnes, f"ETAT DETAILLE DES CONSOMMATIONS AU {au} P/C {etat['Nom']}", len(colonnes))
    premiere = 4
    lignes = etat["Lignes"] or [None]
    total = premiere + len(lignes)
    options = {l["Option"] for l in etat["Lignes"]}
    somme = defaultdict(lambda: ZERO)  # résultats des totaux (SUM) par colonne
    for n, l in enumerate(lignes, 1):
        r = premiere + n - 1
        ws.row_dimensions[r].height = 22
        if l is None:
            for colonne in range(1, 21):
                if colonne not in range(15, 19):
                    _ecrire(ws, r, colonne, None)
            continue
        _ecrire(ws, r, 1, n)
        _ecrire(ws, r, 2, l["Assure"], fond="assure")
        _ecrire(ws, r, 3, l["Beneficiaires"])
        somme[3] += _decimal(l["Beneficiaires"])
        somme[10] += _decimal(l["Depenses"])
        if len(options) > 1 or len(lignes) == 1:
            _ecrire(ws, r, 4, _option(l["Option"]))
        if l["HorsContrat"]:
            for colonne in (5, 6, 7, 8, 9, 11, 12, 13, 14, 19):
                _ecrire(ws, r, colonne, None, MONTANT)
            _ecrire(ws, r, 10, l["Depenses"], MONTANT)
            _ecrire(ws, r, 20, HORS_CONTRAT)
            continue
        # Résultats des formules de la ligne, calculés comme elles
        prime = _decimal(l["PrimeBase"]) + _decimal(l["Majoration"])
        sante = prime - _decimal(l["PartIA"]) - _decimal(l["PartAFA"])
        periode = sante / DOUZE * _decimal(l["Mois"])
        sp = _decimal(l["Depenses"]) / periode if periode > 0 else ZERO
        montant = prime * _decimal(l["TauxCommercial"])
        suivante = ZERO if l["Sortie"] else prime + montant
        for colonne, valeur in ((5, l["PrimeBase"]), (6, l["Majoration"]), (7, prime), (8, sante), (9, periode), (14, montant), (19, suivante)):
            somme[colonne] += _decimal(valeur)
        _ecrire(ws, r, 5, l["PrimeBase"], MONTANT)
        _ecrire(ws, r, 6, l["Majoration"], MONTANT)
        _ecrire_formule(resultats, ws, r, 7, f"=E{r}+F{r}", prime, MONTANT)
        parts = "".join(f"-{_nombre_formule(x)}" for x in (l["PartIA"], l["PartAFA"]) if x)
        _ecrire_formule(resultats, ws, r, 8, f"=G{r}{parts}", sante, MONTANT)
        _ecrire_formule(resultats, ws, r, 9, f"=H{r}/12*{_nombre_formule(l['Mois'])}", periode, MONTANT)
        _ecrire(ws, r, 10, l["Depenses"], MONTANT)
        _ecrire_formule(resultats, ws, r, 11, f"=IF(I{r}>0,J{r}/I{r},0)", sp, POURCENT)
        _ecrire_formule(resultats, ws, r, 12, formule_bareme(f"K{r}"), _texte_taux(taux_bareme(sp)))
        _ecrire(ws, r, 13, l["TauxCommercial"], _taux_format(l["TauxCommercial"]))
        _ecrire_formule(resultats, ws, r, 14, f"=G{r}*M{r}", montant, MONTANT)
        if l["Sortie"]:
            _ecrire(ws, r, 19, 0, MONTANT, fond="assure")
        else:
            _ecrire_formule(resultats, ws, r, 19, f"=G{r}+N{r}", suivante, MONTANT, fond="assure")
        _ecrire(ws, r, 20, SORTIE if l["Sortie"] else None)
    derniere = total - 1
    sp_total = somme[10] / somme[9] if somme[9] > 0 else ZERO
    if len(options) == 1 and len(lignes) > 1:
        _fusionner(ws, premiere, 4, derniere, 4, _option(next(iter(options))))
    for colonne, formule, resultat, format_ in ((15, f"=H{total}", somme[8], MONTANT), (16, f"=I{total}", somme[9], MONTANT),
                                                (17, f"=J{total}", somme[10], MONTANT),
                                                (18, f"=IF(P{premiere}>0,Q{premiere}/P{premiere},0)", sp_total, POURCENT)):
        _fusionner(ws, premiere, colonne, derniere, colonne, formule, format_)
        if resultats is not None:
            resultats.noter(ws.cell(premiere, colonne), resultat)
    _fusionner(ws, total, 1, total, 2, "TOTAL")
    ws.row_dimensions[total].height = 24
    _ecrire_formule(resultats, ws, total, 3, f"=SUM(C{premiere}:C{derniere})", somme[3])
    _ecrire(ws, total, 4, None)
    for colonne in (5, 6, 7, 8, 9, 10, 14, 19):
        lettre = get_column_letter(colonne)
        _ecrire_formule(resultats, ws, total, colonne, f"=SUM({lettre}{premiere}:{lettre}{derniere})", somme[colonne], MONTANT)
    _ecrire_formule(resultats, ws, total, 11, f"=IF(I{total}>0,J{total}/I{total},0)", sp_total, POURCENT)
    _ecrire(ws, total, 12, None)
    _ecrire(ws, total, 13, None)
    _ecrire_formule(resultats, ws, total, 15, f"=H{total}", somme[8], MONTANT)
    _ecrire_formule(resultats, ws, total, 16, f"=I{total}", somme[9], MONTANT)
    _ecrire_formule(resultats, ws, total, 17, f"=J{total}", somme[10], MONTANT)
    _ecrire_formule(resultats, ws, total, 18, f"=IF(P{total}>0,Q{total}/P{total},0)", sp_total, POURCENT)
    _ecrire(ws, total, 20, None)


def _feuille_particulier(ws, etat, arrete, resultats=None):
    an = etat["Debut"].year if etat["Debut"] else arrete.year
    au = f"{arrete:%d/%m/%Y}"
    colonnes = [("N°", 6, None), ("ASSURES", 36, None), ("NBRE BENE", 10, None), ("OPTION", 9, None), (f"NOUVELLE PRIME {an}", 15, None),
                ("PRIME SANTE", 15, None), (f"PRIME SANTE AU {au}", 15, None), (f"DEPENSES AU {au}", 15, "depenses"), (f"S/P AU {au}", 12, "sp"),
                ("TAUX D'AJUSTEMENT PROVISOIRE A APPLIQUER", 15, "bareme"), ("TAUX D'AJUSTEMENT PROVISOIRE APPLIQUER A TITRE COMMERCIAL", 17, "commercial"),
                ("MONTANT DE LA MAJORATION", 15, None), (f"PRIME  {an + 1}", 15, "assure")]
    _mise_en_page(ws, colonnes, f"ETAT DETAILLE DES CONSOMMATIONS AU {au} / {etat['Nom']}", len(colonnes))
    premiere = 4
    lignes = [l for l in etat["Lignes"] if not l["HorsContrat"]]
    somme = defaultdict(lambda: ZERO)  # résultats des totaux (SUM) par colonne
    for n, l in enumerate(lignes, 1):
        r = premiere + n - 1
        ws.row_dimensions[r].height = 22
        parts = "".join(f"-{_nombre_formule(x)}" for x in (l["PartIA"], l["PartAFA"]) if x)
        # Résultats des formules de la ligne, calculés comme elles
        prime = _decimal(l["Prime"])
        sante = prime - _decimal(l["PartIA"]) - _decimal(l["PartAFA"])
        periode = sante / DOUZE * _decimal(l["Mois"])
        sp = _decimal(l["Depenses"]) / periode if periode > 0 else ZERO
        montant = prime * _decimal(l["TauxCommercial"])
        suivante = ZERO if l["Sortie"] else prime + montant
        for colonne, valeur in ((5, prime), (6, sante), (7, periode), (8, l["Depenses"]), (12, montant), (13, suivante)):
            somme[colonne] += _decimal(valeur)
        valeurs = [(n, None, None), (l["Assure"], None, "assure"), (l["Beneficiaires"], None, None), (_option(l["Option"]), None, None),
                   (l["Prime"], MONTANT, None), ((f"=E{r}{parts}", sante), MONTANT, None),
                   ((f"=F{r}/12*{_nombre_formule(l['Mois'])}", periode), MONTANT, None), (l["Depenses"], MONTANT, None),
                   ((f"=IF(G{r}>0,H{r}/G{r},0)", sp), POURCENT, None), ((formule_bareme(f"I{r}"), _texte_taux(taux_bareme(sp))), None, None),
                   (l["TauxCommercial"], _taux_format(l["TauxCommercial"]), None), ((f"=E{r}*K{r}", montant), MONTANT, None),
                   (0 if l["Sortie"] else (f"=E{r}+L{r}", suivante), MONTANT, "assure")]
        for colonne, (valeur, format_, fond) in enumerate(valeurs, 1):
            if isinstance(valeur, tuple):
                _ecrire_formule(resultats, ws, r, colonne, valeur[0], valeur[1], format_, fond)
            else:
                _ecrire(ws, r, colonne, valeur, format_, fond)
    total = premiere + max(len(lignes), 1)
    derniere = total - 1
    _fusionner(ws, total, 1, total, 4, "TOTAL")
    ws.row_dimensions[total].height = 24
    for colonne in (5, 6, 7, 8, 12, 13):
        lettre = get_column_letter(colonne)
        _ecrire_formule(resultats, ws, total, colonne, f"=SUM({lettre}{premiere}:{lettre}{derniere})", somme[colonne], MONTANT)
    _ecrire_formule(resultats, ws, total, 9, f"=IF(G{total}>0,H{total}/G{total},0)", somme[8] / somme[7] if somme[7] > 0 else ZERO, POURCENT)
    _ecrire(ws, total, 10, None)
    _ecrire(ws, total, 11, None)


def _nom_feuille(nom, pris):
    base = re.sub(r"[\[\]:*?/\\']", " ", nom).strip()[:31] or "ETAT"
    candidat, n = base, 2
    while candidat.upper() in pris:
        suffixe = f" ({n})"
        candidat, n = base[:31 - len(suffixe)] + suffixe, n + 1
    pris.add(candidat.upper())
    return candidat


def _nom_fichier(arrete, etats):
    natures = {e["Nature"] for e in etats}
    if len(etats) == 1:
        objet = normaliser(etats[0]["Nom"])
    else:
        objet = NATURES[natures.pop()].upper() if len(natures) == 1 else "OREOLE SANTE"
    objet = re.sub(r"[^A-Z0-9 &.-]", " ", objet)
    return re.sub(r"\s+", " ", f"STATISTIQUES AU {arrete:%d-%m-%Y} {objet}").strip() + ".xlsx"


def exporter(donnees):
    """Classeur des états choisis : Cles (sinon tous ceux de la Nature, sinon tous), Taux commerciaux saisis par clé de famille."""
    arrete, etats, _non_rattachees, _releves = calculer(donnees)
    nature = str(donnees.get("Nature") or "").upper()
    cles = {str(c) for c in (donnees.get("Cles") or [])}
    taux = donnees.get("Taux") or {}
    if not isinstance(taux, dict):
        raise ErreurConsommation("Taux commerciaux illisibles.")
    choisis = [e for e in etats if (not cles or e["Cle"] in cles) and (cles or nature not in NATURES or e["Nature"] == nature)]
    if not choisis:
        raise ErreurConsommation("Aucun état à exporter pour ce choix.")
    classeur = Workbook()
    for feuille in list(classeur.worksheets):
        classeur.remove(feuille)
    pris, resultats = set(), Resultats()
    for e in choisis:
        appliquer(e, taux)
        ws = classeur.create_sheet(_nom_feuille(e["Nom"], pris))
        (_feuille_particulier if e["Nature"] == PARTICULIER else _feuille_societe)(ws, e, arrete, resultats)
    classeur.calculation.fullCalcOnLoad = True
    flux = io.BytesIO()
    classeur.save(flux)
    # Primes lisibles sans recalcul (mode protégé d'un fichier téléchargé depuis le serveur, aperçus)
    return resultats.inscrire(flux.getvalue()), _nom_fichier(arrete, choisis), {"Arrete": arrete, "Etats": len(choisis),
                                                                                       "Familles": sum(len(e["Lignes"]) for e in choisis)}


# ------------------------------------------------------------------ routes
@api_view(["GET"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
def vue_statistiques(request):
    return _reponse(statistiques, request.query_params)


@api_view(["POST"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
def vue_export(request):
    try:
        contenu, nom, resume = exporter(request.data)
    except (ErreurConsommation, DatabaseError) as erreur:
        return Response({"error": str(erreur).splitlines()[0] if str(erreur) else "Export impossible."}, status=status.HTTP_400_BAD_REQUEST)
    journaliser(request=request, module="consommations", action="consommations.statistiques", objet_type="statistiques_consommations",
                objet_id=f"{resume['Arrete']:%Y-%m-%d}",
                description=f"Export du fichier statistique Oreole Santé au {resume['Arrete']:%d/%m/%Y} ({resume['Etats']} état(s), {resume['Familles']} familles).")
    reponse = HttpResponse(contenu, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    reponse["Content-Disposition"] = f'attachment; filename="{nom}"'
    return reponse
