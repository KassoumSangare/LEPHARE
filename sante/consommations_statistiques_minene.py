"""
Consommations MINENE Santé : état détaillé des consommations de chaque souscripteur (demande du 2026-12-02 : « pour la statistique en
minéné », modèle d'OREOLE « ETAT DES CONSOMMATIONS 2026 - SOCIETE DE PETROLE ET DERIVES.xlsx »).

Le classeur d'OREOLE (une feuille par souscripteur) :
- une ligne : ASSURES (souscripteur), NBRE (familles), OPTION, PRIME DE BASE (primes de base des formules), MAJORATION POUR PATHOLOGIE
  ANTERIEURE, SURPRIME D'AGE, PRIME HT SANTE de l'exercice (primes nettes émises : contrats et avenants de la période), PRIME SANTE TTC,
  PRIME SANTE AU <arrêté> = TTC / 12 x mois, DEPENSES AU <arrêté> (remboursements des relevés du gestionnaire), S/P = dépenses / prime de
  la période, TAUX D'AJUSTEMENT A APPLIQUER (clause d'ajustement des conditions particulières : réglage sante.minene.clause_ajustement),
  PRIME MINENE SANTE de l'exercice suivant = (HT x (1 + taux), arrondie au franc, + accessoires du barème) x (1 + taxe), PRIME INDIVIDUELLE
  ACCIDENTS et PRIME RC CHEF DE FAMILLE (forfait MINENE par famille, si souscrites), total ;
- puis la LISTE DES ASSURES (assurés principaux) : code famille et matricule du gestionnaire, noms, prénoms, sexe, parenté, naissance.
Sources :
- polices MINENE Santé en vigueur à l'arrêté (affaire nouvelle, renouvellement, reprise), réunies par souscripteur ; familles en vigueur et
  primes de la période (production.periode_contrat : contrat et avenants, incorporations comprises) ; surprimes recalculées par
  sante.utils.bordereau_primes_sante (état des cotisations) ; IA et RC selon les cases du package (production.minene_package.lire_choix) ;
- dépenses : lephare_sante_prestation du garant OREOLEMINENE, clôture du relevé jusqu'à l'arrêté, soins depuis l'effet de la police ;
  rattachées par la famille du gestionnaire (matricule sans ses deux derniers chiffres), sinon par le nom du souscripteur du relevé, la
  famille d'une police sans matricule étant retrouvée par le nom de l'assuré principal (orthographe près) ; le reste est rendu à part
  (dépenses sans contrat MINENE en vigueur) ;
- arrêté par défaut : dernière clôture des relevés MINENE, au plus tard le 30 septembre (S/P de la clause d'ajustement).
GET  /api/consommations/minene/statistiques/?arrete=AAAA-MM-JJ   états de tous les souscripteurs (droit consommations.view)
POST /api/consommations/minene/statistiques/export/              classeur Excel au modèle OREOLE : Arrete, Cles, Taux (droit consommations.view)
"""

import datetime as dt
import io
import re
from collections import Counter, defaultdict
from decimal import ROUND_HALF_UP, Decimal
from difflib import SequenceMatcher

from django.db import DatabaseError, connection
from django.http import HttpResponse
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from rest_framework import permissions, status
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.response import Response

from autorisations.journal import journaliser
from configuration_api.parametrage import valeur_parametre
from production.minene_connexes import forfait_adherent
from production.minene_package import ID_PRODUIT_SANTE, SQL_MINENE, lire_choix
from production.periode_contrat import periode_contrat
from production.renouvellement import AUTHENTIFICATION, _lignes

from .consommations import ErreurConsommation, _reponse, lire_date, normaliser
from .consommations_minene import GARANT_MINENE, cle_nom, famille_du_matricule
from .consommations_statistiques import _json, _nom_feuille, _taux_saisi, matricule_gestionnaire, mois_couverts, releves_par_mois
from .excel_resultats import Resultats
from .utils import bordereau_primes_sante

ZERO = Decimal(0)
UN = Decimal(1)
CENT = Decimal(100)
DOUZE = Decimal(12)
# Clause des conditions particulières MINENE (cp_MINENE.pdf), valeur par défaut du réglage sante.minene.clause_ajustement (migration
# configuration_api 0083)
CLAUSE_DEFAUT = "\n".join([
    "à 50 % | Perte du bénéfice du tiers payant",
    "de 51% à 65% | Réduction de 10%",
    "de 66% à 70% | Aucune modification",
    "de 71 à 80% | 15% de majoration",
    "de 81% à 90% | 20% de majoration",
    "de 91% à 100% | 30% de majoration",
    "de 101% à 110% | 35% de majoration",
    "de 111% à 115% | 45% de majoration",
    "Au-delà de 115% | Résiliation pour ordre de la police en vue d’une nouvelle étude statistique pour une éventuelle nouvelle offre",
])
PARENTES = {"A": 0, "C": 1, "E": 2}


def _arrondi(valeur):
    return Decimal(valeur or 0).quantize(UN, ROUND_HALF_UP)


# ------------------------------------------------------------------ clause d'ajustement
def taux_de(texte):
    """Taux d'une ligne de la clause (fraction) : « Réduction de 10% » -> -0,10, « 15% de majoration » -> 0,15, « Aucune modification » -> 0 ;
    None pour une mesure sans taux (perte du tiers payant, résiliation pour ordre)."""
    t = normaliser(texte)
    if "AUCUNE MODIFICATION" in t:
        return ZERO
    trouve = re.search(r"(\d+(?:[.,]\d+)?)\s*%", t)
    if not trouve:
        return None
    valeur = Decimal(trouve.group(1).replace(",", ".")) / CENT
    if re.search(r"REDUCTION|RISTOURNE|BAISSE|DIMINUTION", t):
        return -valeur
    if re.search(r"MAJORATION|HAUSSE|AUGMENTATION", t):
        return valeur
    return None


def lire_clause(texte):
    """Tranches de la clause « rapport S/P | ajustement », une par ligne : bornes en pourcentage entier incluses (None : ouverte), taux
    (taux_de) et libellé de l'ajustement."""
    tranches = []
    for ligne in str(texte or "").splitlines():
        if "|" not in ligne:
            continue
        gauche, droite = (x.strip() for x in ligne.split("|", 1))
        nombres = [int(n) for n in re.findall(r"\d+", gauche)]
        if not nombres:
            continue
        g = re.sub(r"[^A-Z]", "", normaliser(gauche))
        if "DELA" in g or "PLUSDE" in g or "SUPERIEUR" in g:
            bornes = (nombres[0] + 1, None)
        elif len(nombres) >= 2:
            bornes = (nombres[0], nombres[1])
        else:
            bornes = (None, nombres[0])
        tranches.append({"Min": bornes[0], "Max": bornes[1], "Taux": taux_de(droite), "Libelle": droite})
    return tranches


def clause_en_vigueur():
    return lire_clause(valeur_parametre("sante.minene.clause_ajustement", CLAUSE_DEFAUT) or CLAUSE_DEFAUT)


def tranche_clause(sp, tranches):
    """Tranche de la clause pour un S/P (fraction), le pourcentage arrondi à l'unité (54,6 % -> 55 %, « de 51% à 65% ») ; None sans S/P."""
    if sp is None:
        return None
    pourcent = int((Decimal(str(sp)) * CENT).quantize(UN, ROUND_HALF_UP))
    return next((t for t in tranches if (t["Min"] is None or pourcent >= t["Min"]) and (t["Max"] is None or pourcent <= t["Max"])), None)


def arrete_par_defaut(derniere_cloture, aujourdhui=None):
    """Dernière clôture des relevés MINENE (sinon fin du mois précédent), au plus tard le 30 septembre de son année (S/P de la clause)."""
    if not derniere_cloture:
        derniere_cloture = (aujourdhui or dt.date.today()).replace(day=1) - dt.timedelta(days=1)
    return min(derniere_cloture, dt.date(derniere_cloture.year, 9, 30))


# ------------------------------------------------------------------ rattachement des dépenses
def _mot_proche(a, b):
    """Même mot à l'orthographe près (« PHILIPPE » / « PILIPE », « HERMANN » / « HERMAN ») ou initiale (« F. » / « FABRICE »)."""
    if a == b:
        return True
    if len(a) == 1 or len(b) == 1:
        return a[0] == b[0]
    return min(len(a), len(b)) >= 4 and SequenceMatcher(None, a, b).ratio() >= 0.8


def meme_personne(nom_releve, nom_lephare):
    """Même assuré : chaque mot du nom le plus court (au moins deux mots de plus d'une lettre) retrouve un mot distinct de l'autre, à
    l'identique d'abord, puis à l'orthographe près ou par son initiale (« GORI JEAN PHILIPPE F. » = « GORI JEAN PILIPE FABRICE »)."""
    a, b = cle_nom(nom_releve).split(), cle_nom(nom_lephare).split()
    petit, grand = (a, b) if len(a) <= len(b) else (b, a)
    if sum(1 for m in petit if len(m) > 1) < 2:
        return False
    restants, a_rapprocher = list(grand), []
    for mot in petit:
        if mot in restants:
            restants.remove(mot)
        else:
            a_rapprocher.append(mot)
    for mot in sorted(a_rapprocher, key=len, reverse=True):
        trouve = next((x for x in restants if _mot_proche(mot, x)), None)
        if trouve is None:
            return False
        restants.remove(trouve)
    return True


def _cles_nom(nom):
    return {cle_nom(nom), cle_nom(nom, False)} - {""}


def rattacher(etats, prestations):
    """Codes du gestionnaire des familles sans matricule (nom de l'assuré principal dans les relevés du souscripteur), puis dépenses de
    chaque prestation dans son état : par la famille du gestionnaire, sinon par le nom du souscripteur du relevé (famille retrouvée par le
    nom de l'assuré). Soins antérieurs à l'effet de la police écartés. Renvoie les prestations rattachées à aucun état."""
    par_nom = {}
    for e in etats:
        for cle in _cles_nom(e["Nom"]):
            par_nom.setdefault(cle, e)

    def etat_du_nom(p):
        return next((par_nom[c] for c in _cles_nom(p["souscripteur"]) | _cles_nom(p["police"]) if c in par_nom), None)

    # Familles du gestionnaire nommées dans les relevés du souscripteur : code des familles que LE PHARE n'a pas
    noms_releve = defaultdict(Counter)
    for p in prestations:
        if p["matricule_assure"] and p["assure"]:
            noms_releve[p["matricule_assure"]][p["assure"]] += 1
    connus = {f["Code"] for e in etats for f in e["Familles"] if f["Code"]}
    for e in etats:
        codes_etat = {p["matricule_assure"] for p in prestations if p["matricule_assure"] and etat_du_nom(p) is e} - connus
        for f in e["Familles"]:
            if f["Code"]:
                continue
            trouve = [code for code in codes_etat if any(meme_personne(nom, f"{f['Nom']} {f['Prenoms']}") for nom in noms_releve[code])]
            if len(trouve) == 1:
                f["Code"] = trouve[0]
                connus.add(trouve[0])
                codes_etat.discard(trouve[0])
    par_code = {f["Code"]: (e, f) for e in etats for f in e["Familles"] if f["Code"]}
    # Matricule de l'assuré principal chez le gestionnaire
    for p in prestations:
        cible = par_code.get(p["matricule_assure"])
        if cible and p["statut"] == "A" and p["matricule_beneficiaire"]:
            cible[1]["MatriculeReleve"] = p["matricule_beneficiaire"]
    sans_etat = []
    for p in prestations:
        cible = par_code.get(p["matricule_assure"]) or par_code.get(famille_du_matricule(p["matricule_beneficiaire"]))
        e, f = cible if cible else (etat_du_nom(p), None)
        if e is None:
            sans_etat.append(p)
            continue
        if f is None:
            f = next((x for x in e["Familles"] if not x["Code"] and meme_personne(p["assure"], f"{x['Nom']} {x['Prenoms']}")), None)
        debut = (f or e)["Debut"]
        if p["date_soins_retenue"] and debut and p["date_soins_retenue"] < debut:
            continue
        montant = Decimal(p["mt_rembourse"] or 0)
        e["Depenses"] += montant
        e["Prestations"] += 1
        if f is None:
            e["NonAttribuees"] += montant
        else:
            f["Depenses"] += montant
            f["Prestations"] += 1
    return sans_etat


def non_rattachees(prestations):
    """Dépenses sans contrat MINENE en vigueur, par souscripteur et police du gestionnaire."""
    groupes = defaultdict(lambda: {"Familles": set(), "Prestations": 0, "Depenses": ZERO})
    for p in prestations:
        g = groupes[(p["souscripteur"] or "", str(p["npol"] or p["police"] or ""))]
        g["Familles"].add(p["matricule_assure"])
        g["Prestations"] += 1
        g["Depenses"] += Decimal(p["mt_rembourse"] or 0)
    return sorted(({"Souscripteur": s, "Police": pol, "Familles": len(g["Familles"]), "Prestations": g["Prestations"], "Depenses": g["Depenses"]}
                   for (s, pol), g in groupes.items()), key=lambda x: -x["Depenses"])


# ------------------------------------------------------------------ calcul d'un état
def option_etat(familles):
    """OPTION de l'état : la formule commune, sinon le nombre de familles de chaque formule (« 4 FAMILLE, 1 FAMILLE PLUS »)."""
    compte = Counter(f["Option"] or "-" for f in familles)
    if len(compte) <= 1:
        return next(iter(compte), "")
    return ", ".join(f"{n} {option}" for option, n in sorted(compte.items(), key=lambda kv: (-kv[1], kv[0])))


def appliquer(etat, tranches, taux=None):
    """S/P, tranche de la clause, taux retenu (saisi, sinon celui de la clause, 0 pour une mesure sans taux) et primes de l'exercice suivant."""
    sp = etat["Depenses"] / etat["PrimePeriode"] if etat["PrimePeriode"] else None
    tranche = tranche_clause(sp, tranches)
    clause = tranche["Taux"] if tranche and tranche["Taux"] is not None else ZERO
    saisi = _taux_saisi(taux) if taux not in (None, "") else None
    retenu = clause if saisi is None else saisi
    sante = _arrondi((_arrondi(etat["PrimeHT"] * (UN + retenu)) + etat["Accessoire"]) * (UN + etat["TauxTaxe"] / CENT))
    ia, rc = etat["UnitaireIA"] * etat["FamillesIA"], etat["UnitaireRC"] * etat["FamillesRC"]
    etat.update({"SP": sp, "Tranche": tranche, "TauxClause": clause, "Taux": retenu, "PrimeSanteSuivante": sante, "PrimeIA": ia,
                 "PrimeRC": rc, "TotalSuivant": sante + ia + rc})
    return etat


def construire(polices, familles, tarifs, prestations, arrete):
    """États par souscripteur. polices : lignes de SQL_POLICES complétées (periode, composition, choix, taxe, forfaits IA et RC) ;
    familles : {iddevis de composition: personnes} ; tarifs : {idadherent: (prime de base, pathologie, âge)} de l'état des cotisations,
    à défaut prime de base de la formule. Renvoie (états, prestations sans état)."""
    etats = {}
    for pol in polices:
        cle = f"C{pol['idclient']}" if pol["idclient"] else f"P{pol['police']}"
        e = etats.setdefault(cle, {
            "Cle": cle, "Nom": pol["client"] or pol["police"], "IdClient": pol["idclient"], "Polices": [], "Familles": [], "Debut": None,
            "Echeance": None, "PrimeHTBrute": ZERO, "PrimeTTCBrute": ZERO, "Accessoire": ZERO, "TauxTaxe": pol["taux_taxe"],
            "UnitaireIA": pol["unitaire_ia"], "UnitaireRC": pol["unitaire_rc"], "FamillesIA": 0, "FamillesRC": 0,
            "Depenses": ZERO, "Prestations": 0, "NonAttribuees": ZERO,
        })
        periode = pol["periode"]
        totaux = periode["Totaux"] if periode else {"PrimeNette": pol["primenette"], "PrimeTtc": pol["primettc"]}
        personnes = familles.get(pol["composition"], [])
        groupes = defaultdict(list)
        for p in personnes:
            groupes[p["idadherent"]].append(p)
        nombre = 0
        for idadherent, membres in groupes.items():
            membres.sort(key=lambda m: (PARENTES.get(m["lien"], 3), m["idaffilie"]))
            principal = membres[0]
            codes = Counter(famille_du_matricule(matricule_gestionnaire(m["matricule"])) for m in membres)
            codes.pop(None, None)
            base, pathologie, age = tarifs.get(idadherent, (Decimal(principal["primebase"] or 0), ZERO, ZERO))
            e["Familles"].append({
                "Cle": f"A{idadherent}", "IdAdherent": idadherent, "Police": pol["police"], "Debut": pol["effet"],
                "Code": codes.most_common(1)[0][0] if codes else None, "MatriculeLePhare": matricule_gestionnaire(principal["matricule"]),
                "MatriculeReleve": None, "Nom": principal["nom"], "Prenoms": principal["prenoms"], "Sexe": principal["sexe"],
                "Parente": principal["lien"] or "A", "Naissance": principal["naissance"], "Option": principal["option"] or "",
                "Personnes": len(membres), "PrimeBase": Decimal(base), "Pathologie": Decimal(pathologie),
                "SurprimeAge": Decimal(age), "Accessoire": Decimal(principal["accessoire"] or 0), "Depenses": ZERO, "Prestations": 0,
            })
            nombre += 1
        e["Polices"].append({"Police": pol["police"], "Acte": pol["codeavenant"], "Effet": pol["effet"], "Echeance": pol["echeance"],
                             "Mouvements": [m["Avenant"] for m in (periode or {}).get("Mouvements", [])], "Familles": nombre,
                             "PrimeNette": Decimal(str(totaux["PrimeNette"] or 0)), "PrimeTtc": Decimal(str(totaux["PrimeTtc"] or 0)),
                             "IA": pol["choix"]["IA"], "RC": pol["choix"]["RC"]})
        e["PrimeHTBrute"] += Decimal(str(totaux["PrimeNette"] or 0))
        e["PrimeTTCBrute"] += Decimal(str(totaux["PrimeTtc"] or 0))
        e["FamillesIA"] += nombre if pol["choix"]["IA"] else 0
        e["FamillesRC"] += nombre if pol["choix"]["RC"] else 0
        e["Debut"] = min(filter(None, [e["Debut"], pol["effet"]]))
        e["Echeance"] = max(filter(None, [e["Echeance"], pol["echeance"]]))
    liste = sorted(etats.values(), key=lambda x: normaliser(x["Nom"]))
    sans_etat = rattacher(liste, prestations)
    for e in liste:
        e["Familles"].sort(key=lambda f: (f["Code"] is None, f["Code"] or 0, normaliser(f"{f['Nom']} {f['Prenoms']}")))
        for f in e["Familles"]:
            # Matricule de l'assuré principal : celui des relevés, sinon celui de LE PHARE, sinon la numérotation du gestionnaire (code de
            # la famille suivi de 01, comme tous les assurés principaux des relevés)
            f["Matricule"] = f.pop("MatriculeReleve") or f.pop("MatriculeLePhare") or (f["Code"] * 100 + 1 if isinstance(f["Code"], int) else None)
            f.pop("MatriculeLePhare", None)
        e["Nombre"] = len(e["Familles"])
        e["Option"] = option_etat(e["Familles"])
        e["PrimeBase"] = sum((f["PrimeBase"] for f in e["Familles"]), ZERO)
        e["Pathologie"] = sum((f["Pathologie"] for f in e["Familles"]), ZERO)
        e["SurprimeAge"] = sum((f["SurprimeAge"] for f in e["Familles"]), ZERO)
        e["Accessoire"] = sum((f["Accessoire"] for f in e["Familles"]), ZERO)
        # Primes émises au franc près : elles fondent la prime de l'exercice suivant comme dans le classeur
        e["PrimeHT"], e["PrimeTTC"] = _arrondi(e.pop("PrimeHTBrute")), _arrondi(e.pop("PrimeTTCBrute"))
        e["Annee"] = (e["Debut"] or arrete).year
        e["Mois"] = mois_couverts(e["Debut"], arrete)
        e["PrimePeriode"] = e["PrimeTTC"] * e["Mois"] / DOUZE
    return liste, sans_etat


# ------------------------------------------------------------------ base
SQL_POLICES = f"""
    SELECT c.idcontrat, c.iddevis, TRIM(c.numeropolice) AS police, a.codeavenant, c.dateeffet::date AS effet, c.dateexpiration::date AS echeance,
           c.idclient, c.idcompagnie, COALESCE(c.primenette, 0) AS primenette, COALESCE(c.primettc, 0) AS primettc,
           TRIM(COALESCE(cl.nom, '') || ' ' || COALESCE(cl.prenoms, '')) AS client,
           (SELECT dd.idoffre FROM stddevisdetail dd WHERE dd.iddevis = c.iddevis ORDER BY dd.iddevisdetail LIMIT 1) AS idoffre
    FROM stdcontrat c
    JOIN stddevis d ON d.iddevis = c.iddevis
    JOIN stdavenant a ON a.idavenant = c.idavenant
    LEFT JOIN stdclient cl ON cl.idclient = c.idclient
    WHERE c.idproduit = {ID_PRODUIT_SANTE} AND COALESCE(c.idcontratannulation, 0) = 0 AND a.codeavenant IN ('AFN', 'REN', 'RPP', 'TRP')
      AND {SQL_MINENE} AND c.dateeffet::date <= %(arrete)s AND c.dateexpiration::date >= %(arrete)s
      AND NOT EXISTS (SELECT 1 FROM stdcontrat r JOIN stdavenant ar ON ar.idavenant = r.idavenant
                      WHERE TRIM(r.numeropolice) = TRIM(c.numeropolice) AND ar.codeavenant = 'RES'
                        AND COALESCE(r.idcontratannulation, 0) = 0 AND r.dateeffet::date <= %(arrete)s)
    ORDER BY TRIM(c.numeropolice), c.dateeffet DESC, c.idcontrat DESC
"""

# Personnes en vigueur à l'arrêté d'un devis de composition ; formule de la couverture de la famille, sinon celle du devis
SQL_PERSONNES = """
    SELECT ad.iddevis, ad.idadherent, af.idaffilie, TRIM(COALESCE(af.lien, '')) AS lien, TRIM(COALESCE(af.nom, '')) AS nom,
           TRIM(COALESCE(af.prenom, '')) AS prenoms, TRIM(COALESCE(af.sexe, '')) AS sexe, af.datenaissance::date AS naissance,
           TRIM(COALESCE(af.matricule, '')) AS matricule, x.idoffre, COALESCE(NULLIF(TRIM(sf.option), ''), TRIM(o.libelleoffre)) AS option,
           sf.primebase
    FROM stdadherent ad
    JOIN stdaffilie af ON af.idadherent = ad.idadherent AND af.iddevis = ad.iddevis
    LEFT JOIN stdfiliale f ON f.idfiliale = ad.idfiliale
    CROSS JOIN LATERAL (SELECT COALESCE((SELECT s.idoffre FROM lephare_sante_formule s WHERE s.idoffre = f.idoffresante),
                                        (SELECT dd.idoffre FROM stddevisdetail dd WHERE dd.iddevis = ad.iddevis ORDER BY dd.iddevisdetail LIMIT 1))
                        AS idoffre) x
    LEFT JOIN stdoffre o ON o.idoffre = x.idoffre
    LEFT JOIN lephare_sante_formule sf ON sf.idoffre = x.idoffre
    WHERE ad.iddevis = ANY(%(devis)s)
      AND COALESCE(ad.actif, TRUE) AND (ad.datesortie IS NULL OR ad.datesortie::date > %(arrete)s)
      AND COALESCE(af.actif, TRUE) AND (af.datesortie IS NULL OR af.datesortie::date > %(arrete)s)
"""

SQL_PRESTATIONS = """
    SELECT p.numero_prest, p.date_cloture, p.date_soins_retenue, p.mt_rembourse, p.matricule_beneficiaire, p.matricule_assure, p.npol,
           TRIM(COALESCE(p.souscripteur, '')) AS souscripteur, TRIM(COALESCE(p.police, '')) AS police, UPPER(TRIM(COALESCE(p.statut, ''))) AS statut,
           TRIM(COALESCE(p.assure, '')) AS assure
    FROM lephare_sante_prestation p
    WHERE p.garant = %s AND p.date_cloture BETWEEN %s AND %s
    ORDER BY p.date_cloture, p.numero_prest
"""


def _arrete(cursor, params):
    demande = lire_date(params.get("arrete") or params.get("Arrete"))
    if demande:
        return demande
    cursor.execute("SELECT MAX(date_cloture) FROM lephare_sante_prestation WHERE garant = %s", [GARANT_MINENE])
    return arrete_par_defaut((cursor.fetchone() or [None])[0])


def _charger(cursor, arrete):
    polices, vues = [], set()
    for pol in _lignes(cursor, SQL_POLICES, {"arrete": arrete}):
        if pol["police"] in vues:
            continue
        vues.add(pol["police"])
        pol["periode"] = periode_contrat(cursor, pol["idcontrat"])
        pol["composition"] = (pol["periode"] or {}).get("IdDevisComposition") or pol["iddevis"]
        pol["choix"] = lire_choix(cursor, pol["iddevis"])
        cursor.execute("SELECT fn_get_taux_taxe(%s, %s, %s, %s)", [pol["idcompagnie"], ID_PRODUIT_SANTE, pol["idoffre"], pol["echeance"] + dt.timedelta(days=1)])
        pol["taux_taxe"] = Decimal((cursor.fetchone() or [0])[0] or 0)
        polices.append(pol)
    familles, accessoires = defaultdict(list), {}
    if polices:
        for p in _lignes(cursor, SQL_PERSONNES, {"devis": [pol["composition"] for pol in polices], "arrete": arrete}):
            if p["idoffre"] not in accessoires:
                cursor.execute("SELECT accessoire_compagnie FROM fn_get_accessoire_sante_minene(%s, 0, 0, 1)", [p["idoffre"]])
                accessoires[p["idoffre"]] = Decimal((cursor.fetchone() or [0])[0] or 0)
            p["accessoire"] = accessoires[p["idoffre"]]
            familles[p["iddevis"]].append(p)
        # IA et RC de l'exercice suivant : forfait MINENE par famille (production.minene_connexes)
        suivant = max(pol["echeance"] for pol in polices) + dt.timedelta(days=1)
        unitaires = {produit: Decimal(str(forfait_adherent(cursor, produit, suivant)[1]["PrimeTtc"])) for produit in ("ia", "rc")}
        for pol in polices:
            pol["unitaire_ia"], pol["unitaire_rc"] = unitaires["ia"], unitaires["rc"]
    debut = min((pol["effet"] for pol in polices), default=dt.date(arrete.year, 1, 1))
    prestations = _lignes(cursor, SQL_PRESTATIONS, [GARANT_MINENE, debut, arrete])
    return polices, familles, prestations, debut


def _tarifs(polices):
    """Prime de base, surprimes d'affection et d'âge de chaque famille avant l'ajustement de l'année, recalculées comme l'état des
    cotisations MINENE (sante.utils.bordereau_primes_sante : une ligne par personne, prime de base sur l'assuré principal)."""
    resultat = {}
    for pol in polices:
        bordereau = bordereau_primes_sante(pol["composition"], pol["periode"]) or {}
        for ligne in bordereau.get("Lignes", []):
            base, pathologie, age = resultat.get(ligne["IdAdherent"], (ZERO, ZERO, ZERO))
            resultat[ligne["IdAdherent"]] = (base + Decimal(ligne["PrimeBase"] or 0), pathologie + Decimal(ligne["SurprimeAffection"] or 0),
                                             age + Decimal(ligne["SurprimeAge"] or 0))
    return resultat


def calculer(params):
    with connection.cursor() as cursor:
        arrete = _arrete(cursor, params)
        polices, familles, prestations, debut = _charger(cursor, arrete)
    etats, sans_etat = construire(polices, familles, _tarifs(polices), prestations, arrete)
    return arrete, debut, etats, non_rattachees(sans_etat), releves_par_mois(prestations)


def statistiques(params):
    arrete, debut, etats, sans_contrat, releves = calculer(params)
    tranches = clause_en_vigueur()
    for e in etats:
        appliquer(e, tranches)
    return _json({"Arrete": arrete, "Du": debut, "Releves": releves, "Clause": tranches, "Etats": etats, "NonRattachees": sans_contrat})


# ------------------------------------------------------------------ export Excel au modèle OREOLE
POLICE = "Arial Narrow"
TRAIT = Side(style="thin", color="000000")
BORDURE = Border(left=TRAIT, right=TRAIT, top=TRAIT, bottom=TRAIT)
GRIS, GRIS_LISTE, JAUNE, BLEU = "F2F2F2", "D9D9D9", "FFFF00", "DDEBF7"
NOIR, ROUGE = "FF000000", "FFFF0000"
MONTANT, POURCENT, DATE_COURTE = "#,##0", "0.00%", "mm-dd-yy"
TOTAL = "#,##0_ ;\\-#,##0\\ "
LARGEURS = {"A": 22.43, "B": 11.57, "C": 14.71, "D": 15.14, "E": 20.57, "F": 19, "G": 16.57, "H": 17.29, "I": 20.86, "J": 19.43, "K": 14.29,
            "L": 18, "M": 22.86, "N": 20, "O": 20, "P": 18.86, "Q": 23.57}
LIGNE_ENTETE, LIGNE_ETAT, LIGNE_TITRE_LISTE, LIGNE_ENTETE_LISTE = 5, 6, 10, 14


def _cellule(ws, ref, valeur, *, gras=False, rouge=False, fond=None, format_=None, taille=18, bordure=True):
    c = ws[ref]
    c.value = int(valeur) if isinstance(valeur, Decimal) and valeur == valeur.to_integral_value() else (
        float(valeur) if isinstance(valeur, Decimal) else valeur)
    c.font = Font(name=POLICE, size=taille, bold=gras, color=ROUGE if rouge else NOIR)
    c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    if bordure:
        c.border = BORDURE
    if fond:
        c.fill = PatternFill("solid", fgColor=fond)
    if format_:
        c.number_format = format_
    return c


def _fusion(ws, plage, valeur, **style):
    debut, fin = plage.split(":")
    for ligne in ws[plage]:
        for c in ligne:
            _cellule(ws, c.coordinate, valeur if c.coordinate == debut else None, **style)
    ws.merge_cells(f"{debut}:{fin}")


def _nombre_formule(valeur):
    valeur = Decimal(valeur or 0)
    return str(int(valeur)) if valeur == valeur.to_integral_value() else format(valeur.normalize(), "f")


def _code(valeur):
    return int(valeur) if valeur not in (None, "") and str(valeur).isdigit() else (valeur or None)


def feuille_etat(ws, etat, arrete, resultats=None):
    """Feuille du classeur d'OREOLE pour un souscripteur : ligne de l'état (A à Q) puis liste des assurés principaux.
    resultats (excel_resultats.Resultats) : résultat de chaque formule, enregistré avec elle."""
    an, au = etat["Annee"], f"{arrete:%d/%m/%Y}"
    for lettre, largeur in LARGEURS.items():
        ws.column_dimensions[lettre].width = largeur
    ws.merge_cells("A1:Q1")
    titre = ws["A1"]
    titre.value = f"ETAT DETAILLE DES CONSOMMATIONS AU {au} P/C {etat['Nom']}"
    titre.font = Font(name="Calibri", size=22, bold=True)
    titre.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 53.25
    entetes = {"A": "ASSURES", "B": "NBRE", "C": "OPTION", "D": "PRIME DE BASE", "E": "MAJORATION POUR PATHOLOGIE ANTERIEURE",
               "F": "SURPRIME D'AGE", "G": f" PRIME HT  SANTE {an}", "H": f"PRIME SANTE TTC {an}", "I": f"PRIME SANTE  Au {au}",
               "J": f"DEPENSES  Au {au}", "M": "TAUX D'AJUSTEMENT A APPLIQUER", "N": f"PRIME MINENE SANTE {an + 1}",
               "O": "PRIME INDIVIDUELLE ACCIDENTS", "P": "PRIME RC CHEF DE FAMILLE", "Q": f"PRIME MINENE SANTE {an + 1}"}
    r = LIGNE_ENTETE
    for lettre, libelle in entetes.items():
        _cellule(ws, f"{lettre}{r}", libelle, gras=True, fond=JAUNE if lettre == "M" else BLEU if lettre == "N" else GRIS)
    _fusion(ws, f"K{r}:L{r}", f"S/P Au {au}", gras=True, fond=GRIS)
    ws.row_dimensions[r].height = 147
    r = LIGNE_ETAT
    taxe = UN + etat["TauxTaxe"] / CENT
    valeurs = [
        ("A", etat["Nom"], {"gras": True}), ("B", etat["Nombre"], {}), ("C", etat["Option"], {}),
        ("D", etat["PrimeBase"], {"format_": MONTANT}), ("E", etat["Pathologie"], {"format_": MONTANT}),
        ("F", etat["SurprimeAge"], {"format_": MONTANT}), ("G", etat["PrimeHT"], {"gras": True, "format_": MONTANT}),
        ("H", etat["PrimeTTC"], {"gras": True, "format_": MONTANT}),
        ("I", f"=H{r}/12*{_nombre_formule(etat['Mois'])}", {"gras": True, "rouge": True, "format_": MONTANT}),
        ("J", etat["Depenses"], {"gras": True, "rouge": True, "format_": MONTANT}),
        ("M", etat["Taux"], {"gras": True, "rouge": True,
                             "format_": "0%" if (etat["Taux"] * CENT) == (etat["Taux"] * CENT).to_integral_value() else POURCENT}),
        ("N", f"=ROUND((ROUND(G{r}*(1+M{r}),0)+{_nombre_formule(etat['Accessoire'])})*{_nombre_formule(taxe)},0)",
         {"gras": True, "fond": JAUNE, "format_": MONTANT}),
        ("O", etat["PrimeIA"], {"gras": True, "format_": MONTANT}), ("P", etat["PrimeRC"], {"gras": True, "format_": MONTANT}),
        ("Q", f"=SUM(N{r}:P{r})", {"gras": True, "fond": JAUNE, "format_": TOTAL}),
    ]
    for lettre, valeur, style in valeurs:
        _cellule(ws, f"{lettre}{r}", valeur, **style)
    _fusion(ws, f"K{r}:L{r}", f"=IF(I{r}>0,J{r}/I{r},0)", gras=True, rouge=True, format_=POURCENT)
    if resultats is not None:
        # Résultats des formules, calculés comme elles (fichier lu sans recalcul : mode protégé, aperçus)
        nombre = lambda v: v if isinstance(v, Decimal) else Decimal(str(v or 0))  # noqa: E731
        periode = nombre(etat["PrimeTTC"]) / 12 * nombre(etat["Mois"])
        suivante = _arrondi((_arrondi(nombre(etat["PrimeHT"]) * (UN + nombre(etat["Taux"]))) + nombre(etat["Accessoire"])) * taxe)
        for ref, resultat in ((f"I{r}", periode), (f"K{r}", nombre(etat["Depenses"]) / periode if periode > 0 else ZERO), (f"N{r}", suivante),
                              (f"Q{r}", suivante + nombre(etat["PrimeIA"]) + nombre(etat["PrimeRC"]))):
            resultats.noter(ws[ref], resultat)
    ws.row_dimensions[r].height = 142.5
    for ligne in range(r + 1, LIGNE_ENTETE_LISTE):
        ws.row_dimensions[ligne].height = 23.25
    ws.merge_cells(f"E{LIGNE_TITRE_LISTE}:L{LIGNE_TITRE_LISTE}")
    c = ws[f"E{LIGNE_TITRE_LISTE}"]
    c.value = f"LISTE DES ASSURES - Police SANTE P/C {etat['Nom']}"
    c.font = Font(name=POLICE, size=22, bold=True)
    c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[LIGNE_TITRE_LISTE].height = 27
    r = LIGNE_ENTETE_LISTE
    for lettre, libelle in (("E", "CODE FAMILLE "), ("F", "MATRICULE"), ("G", "NOMS "), ("J", "SEXE"), ("K", "PARENTE"), ("L", "DATE DE NAISSANCE")):
        _cellule(ws, f"{lettre}{r}", libelle, gras=True, fond=GRIS_LISTE)
    _fusion(ws, f"H{r}:I{r}", "PRENOMS", gras=True, fond=GRIS_LISTE)
    ws.row_dimensions[r].height = 61.5
    for f in etat["Familles"]:
        r += 1
        for lettre, valeur, format_ in (("E", _code(f["Code"]), None), ("F", _code(f["Matricule"]), None), ("G", f["Nom"], None),
                                        ("J", f["Sexe"], None), ("K", f["Parente"], None), ("L", f["Naissance"], DATE_COURTE)):
            _cellule(ws, f"{lettre}{r}", valeur, fond="FFFFFF", format_=format_)
        _fusion(ws, f"H{r}:I{r}", f["Prenoms"], fond="FFFFFF")
        ws.row_dimensions[r].height = 61.5
    ws.print_area = f"A1:Q{max(r, LIGNE_ENTETE_LISTE)}"
    ws.sheet_view.zoomScale = 60
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True


def nom_fichier(arrete, etats):
    objet = normaliser(etats[0]["Nom"]) if len(etats) == 1 else "MINENE SANTE"
    objet = re.sub(r"\s+", " ", re.sub(r"[^A-Z0-9 &.-]", " ", objet)).strip()
    return f"ETAT DES CONSOMMATIONS {arrete.year} - {objet}.xlsx"


def exporter(donnees):
    """Classeur des états choisis (Cles, sinon tous), une feuille par souscripteur ; Taux : taux d'ajustement saisis par clé d'état."""
    arrete, _debut, etats, _sans_contrat, _releves = calculer(donnees)
    cles = {str(c) for c in (donnees.get("Cles") or [])}
    taux = donnees.get("Taux") or {}
    if not isinstance(taux, dict):
        raise ErreurConsommation("Taux d'ajustement illisibles.")
    choisis = [e for e in etats if not cles or e["Cle"] in cles]
    if not choisis:
        raise ErreurConsommation("Aucun état à exporter pour ce choix.")
    tranches = clause_en_vigueur()
    classeur = Workbook()
    for feuille in list(classeur.worksheets):
        classeur.remove(feuille)
    pris, resultats = set(), Resultats()
    for e in choisis:
        appliquer(e, tranches, taux.get(e["Cle"]))
        feuille_etat(classeur.create_sheet(_nom_feuille(e["Nom"], pris)), e, arrete, resultats)
    classeur.calculation.fullCalcOnLoad = True
    flux = io.BytesIO()
    classeur.save(flux)
    # Primes lisibles sans recalcul (mode protégé d'un fichier téléchargé depuis le serveur, aperçus)
    return resultats.inscrire(flux.getvalue()), nom_fichier(arrete, choisis), {"Arrete": arrete, "Etats": len(choisis), "Familles": sum(e["Nombre"] for e in choisis)}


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
                objet_id=f"MINENE {resume['Arrete']:%Y-%m-%d}",
                description=f"Export de l'état des consommations MINENE Santé au {resume['Arrete']:%d/%m/%Y} ({resume['Etats']} état(s), {resume['Familles']} familles).")
    reponse = HttpResponse(contenu, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    reponse["Content-Disposition"] = f'attachment; filename="{nom}"'
    return reponse
