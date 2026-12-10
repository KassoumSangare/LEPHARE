"""
Consommations MINENE Santé : état détaillé des consommations de chaque souscripteur, famille par famille.
- 2026-12-02 : « pour la statistique en minéné » (classeur d'OREOLE « ETAT DES CONSOMMATIONS 2026 - SOCIETE DE PETROLE ET DERIVES »).
- 2026-12-08 : « tiens compte des conditions particulières de MINENE Santé ; le fichier export doit être comme celui d'Oreole Santé »
  (conditions particulières de la police 1186123263154C) : même classeur que la statistique Oreole Santé (consommations_statistiques.py),
  une feuille par souscripteur, une ligne par famille, mise en page société (entreprise) ou particulier (personne physique), et règles
  des conditions particulières.
Règles des conditions particulières :
- clause d'ajustement (2026-12-10 : « la majoration doit se faire selon cette CP ») : S/P de l'EXERCICE CIVIL N, comme la CP : S =
  dépenses de santé réglées aux prestataires (remboursements des relevés du gestionnaire) du 1er janvier N à l'arrêté (au plus tard le
  30 septembre), prolongées jusqu'au 31 décembre au rythme observé ; P = primes nettes de taxes et de frais émises (contrat et avenants) ;
  d'où S/P = dépenses / (prime nette x mois couverts / 12). Une famille d'une police renouvelée, reprise ou transférée en cours d'année
  compte depuis le 1er janvier (auparavant : depuis l'effet du renouvellement, ses soins de janvier à l'échéance étaient écartés) ; une
  famille entrée en cours d'année (affaire nouvelle, incorporation) compte depuis son entrée ;
- prime de la famille (2026-12-10 : « la majoration commence lorsque le rapport S/P est de 71 à 80 % », famille à 10 % de S/P dont la
  prime suivante était majorée) : une prime ne s'écarte de la prime de base de la formule que par les surprimes de la CP (âge, affection
  chronique) et par la clause d'ajustement. Affaire nouvelle : prime de l'état des cotisations (barème et surprimes), aucune clause n'a
  encore joué ; l'écart avec la prime émise n'est pas reporté sur les familles (police 069Y : 8 067 088 F émis pour 5 265 150 F au
  barème, soit 53 % de « majoration » sans fondement). Renouvellement, reprise, transfert : prime nette émise de la police répartie sur
  ses familles, qui porte l'ajustement de l'exercice précédent (classeur OREOLE de la Société de Pétrole et Dérivés) ;
- taux d'ajustement provisoire : tranche de la clause (réglage sante.minene.clause_ajustement) pour le S/P arrondi à l'unité ; sous la
  première tranche, aucun ajustement ; tranche sans taux (au-delà de 115 % : résiliation pour ordre de la police) : 0 % proposé ;
- taux à titre commercial : par défaut celui de la clause pour le S/P du contrat (l'ajustement porte sur les primes de la police),
  modifiable à l'écran et repris dans l'export ;
- observations de chaque famille : seuil de la clause (« à 50 % » : perte du bénéfice du tiers payant, basculement en mode remboursement
  dès que le taux de sinistralité atteint 50 % ; à défaut de ligne dans la clause, réglage sante.minene.seuil_sinistralite), plafond
  annuel de la formule atteint, quotas d'alerte du barème (bons de prise en charge, frais pharmaceutiques, par bénéficiaire) ; au total,
  la mesure du contrat (résiliation pour ordre) ;
- prime de l'exercice suivant : prime nette ajustée, prime santé TTC = (prime nette ajustée arrondie + accessoires du barème) x (1 + taxe),
  IA et RC chef de famille (forfait MINENE par famille, si souscrites), total MINENE.
Sources :
- polices MINENE Santé en vigueur à l'arrêté (affaire nouvelle, renouvellement, reprise), réunies par souscripteur ; familles en vigueur
  (production.periode_contrat : incorporations comprises) ; prime de base, surprimes et ajustement de chaque famille recalculés par
  sante.utils.bordereau_primes_sante (état des cotisations), puis ramenés aux primes nettes émises de la police ; IA et RC selon les
  cases du package (production.minene_package.lire_choix) ;
- dépenses : lephare_sante_prestation du garant OREOLEMINENE, clôture du relevé du 1er janvier N à l'arrêté, soins depuis l'entrée de
  la famille dans la police (entree_famille ; soins d'avant cette entrée : hors S/P, rendus dans les observations et le rapprochement
  avec les relevés) ;
  rattachées par la famille du gestionnaire (matricule sans ses deux derniers chiffres), sinon par le nom du souscripteur du relevé, la
  famille d'une police sans matricule étant retrouvée par le nom de l'assuré principal (orthographe près) ; famille du gestionnaire
  absente du contrat : ligne sans prime ; le reste est rendu à part (dépenses sans contrat MINENE en vigueur) ;
- nature : personne physique (stdqualite.typepersonne 1) = particulier, personne morale = entreprise, sinon particulier si la police n'a
  qu'une famille au nom du souscripteur ;
- arrêté par défaut : dernière clôture des relevés MINENE, au plus tard le 30 septembre (S/P de la clause d'ajustement).
GET  /api/consommations/minene/statistiques/?arrete=AAAA-MM-JJ   états de tous les souscripteurs (droit consommations.view)
POST /api/consommations/minene/statistiques/export/              classeur Excel au modèle OREOLE : Arrete, Nature, Cles, Taux (droit consommations.view)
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
from openpyxl.utils import get_column_letter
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
from .consommations_statistiques import (
    MONTANT, POURCENT, PARTICULIER as NATURE_PARTICULIER, _decimal, _ecrire, _ecrire_formule, _fusionner, _json, _mise_en_page, _nom_feuille,
    _nombre_formule, _taux_format, _taux_saisi, matricule_gestionnaire, mois_couverts, nature_souscripteur, releves_par_mois,
)
from .excel_resultats import Resultats
from .utils import bordereau_primes_sante

ZERO = Decimal(0)
UN = Decimal(1)
CENT = Decimal(100)
DOUZE = Decimal(12)
CENTIME = Decimal("0.01")
ENTREPRISE, PARTICULIER = "ENTREPRISE", "PARTICULIER"
NATURES = {ENTREPRISE: "Entreprises", PARTICULIER: "Particuliers"}
ORDRE_NATURES = [ENTREPRISE, PARTICULIER]
HORS_CONTRAT = "Absente du contrat"
TIERS_PAYANT = "Perte du bénéfice du tiers payant"
ANTERIEURES = "Soins antérieurs à l'entrée dans la police"
# Clause des conditions particulières MINENE (cp_MINENE.pdf, police 1186123263154C), valeur par défaut du réglage
# sante.minene.clause_ajustement (migration configuration_api 0083)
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
# Barème des conditions particulières : seuil de sinistralité (surveillance du portefeuille) et quotas d'alerte automatique
REGLES_DEFAUT = {"SeuilSinistralite": Decimal(50), "QuotaBons": 15, "QuotaPharmacie": Decimal(200000)}
PARENTES = {"A": 0, "C": 1, "E": 2}


def _arrondi(valeur):
    return Decimal(valeur or 0).quantize(UN, ROUND_HALF_UP)


def _francs(valeur):
    """Montant au franc, milliers séparés par une espace : 1 000 000."""
    return f"{int(_arrondi(valeur)):,}".replace(",", " ")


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
    """Lignes de la clause « rapport S/P | ajustement », une par ligne :
    - tranches : bornes en pourcentage entier incluses (None : ouverte), taux (taux_de) et libellé de l'ajustement ;
    - seuils (« à 50 % », sans « de … à », « au-delà », « moins de » ni « jusqu'à ») : mesure prise dès que le S/P atteint ce pourcentage
      (conditions particulières : le taux de sinistralité de l'assuré atteint le seuil de 50 %, il perd le tiers payant), sans tranche de
      prime."""
    lignes = []
    for ligne in str(texte or "").splitlines():
        if "|" not in ligne:
            continue
        gauche, droite = (x.strip() for x in ligne.split("|", 1))
        nombres = [int(n) for n in re.findall(r"\d+", gauche)]
        if not nombres:
            continue
        g = re.sub(r"[^A-Z]", "", normaliser(gauche))
        seuil = False
        if "DELA" in g or "PLUSDE" in g or "SUPERIEUR" in g:
            bornes = (nombres[0] + 1, None)
        elif len(nombres) >= 2:
            bornes = (nombres[0], nombres[1])
        elif "MOINS" in g or "INFERIEUR" in g:
            bornes = (None, nombres[0] - 1)
        elif "JUSQU" in g:
            bornes = (None, nombres[0])
        else:
            bornes, seuil = (nombres[0], None), True
        lignes.append({"Min": bornes[0], "Max": bornes[1], "Taux": None if seuil else taux_de(droite), "Libelle": droite, "Seuil": seuil})
    return lignes


def clause_en_vigueur():
    """Clause du réglage ; sans seuil, celui du barème (réglage sante.minene.seuil_sinistralite : fin du tiers payant)."""
    tranches = lire_clause(valeur_parametre("sante.minene.clause_ajustement", CLAUSE_DEFAUT) or CLAUSE_DEFAUT)
    if not any(t["Seuil"] for t in tranches):
        seuil = valeur_parametre("sante.minene.seuil_sinistralite", REGLES_DEFAUT["SeuilSinistralite"])
        tranches.insert(0, {"Min": Decimal(seuil), "Max": None, "Taux": None, "Libelle": TIERS_PAYANT, "Seuil": True})
    return tranches


def regles_en_vigueur():
    """Quotas d'alerte automatique du barème (réglages de la page « Réglages Santé MINENE »)."""
    return {"QuotaBons": int(valeur_parametre("sante.minene.quota_bons", REGLES_DEFAUT["QuotaBons"])),
            "QuotaPharmacie": Decimal(valeur_parametre("sante.minene.quota_pharmacie", REGLES_DEFAUT["QuotaPharmacie"]))}


def _pourcent(sp):
    return int((Decimal(str(sp)) * CENT).quantize(UN, ROUND_HALF_UP))


def tranche_clause(sp, tranches):
    """Tranche de la clause pour un S/P (fraction), le pourcentage arrondi à l'unité (54,6 % -> 55 %, « de 51% à 65% ») ; None sans S/P ou
    hors des tranches (sous la première : aucun ajustement)."""
    if sp is None:
        return None
    pourcent = _pourcent(sp)
    return next((t for t in tranches if not t.get("Seuil") and (t["Min"] is None or pourcent >= t["Min"])
                 and (t["Max"] is None or pourcent <= t["Max"])), None)


def taux_tranche(tranche):
    """Taux d'ajustement d'une tranche : 0 sans tranche ou pour une mesure sans taux (résiliation pour ordre)."""
    return tranche["Taux"] if tranche and tranche["Taux"] is not None else ZERO


def seuils_atteints(sp, tranches):
    """Seuils de la clause atteints ou dépassés par un S/P (« à 50 % » : S/P >= 50 %)."""
    if sp is None:
        return []
    return [t for t in tranches if t.get("Seuil") and Decimal(str(sp)) * CENT >= Decimal(str(t["Min"]))]


def mesure_courte(libelle):
    """Libellé d'une mesure sans taux dans la colonne du taux : RESILIATION pour la résiliation pour ordre."""
    return "RESILIATION" if "RESILIATION" in normaliser(libelle) else str(libelle)


def texte_taux(tranche):
    """Résultat de formule_clause : « -10% », « 15% », « 0% » sans tranche, RESILIATION pour une mesure sans taux."""
    if tranche is None:
        return "0%"
    if tranche["Taux"] is None:
        return mesure_courte(tranche["Libelle"])
    return f"{format((tranche['Taux'] * CENT).normalize(), 'f')}%"


def formule_clause(ref, tranches):
    """Formule Excel du taux d'ajustement provisoire, construite sur les tranches de la clause (S/P arrondi à l'unité comme
    tranche_clause) : =IF(ROUND(K4*100,0)<51,"0%",IF(ROUND(K4*100,0)<=65,"-10%",…,"RESILIATION"))."""
    r = f"ROUND({ref}*100,0)"
    bandes = sorted((t for t in tranches if not t.get("Seuil")), key=lambda t: (t["Min"] is not None, t["Min"] or 0))
    conditions, precedent, fin = [], None, "0%"
    for t in bandes:
        if t["Min"] is not None and (precedent is None or t["Min"] > precedent + 1):
            conditions.append((f"{r}<{t['Min']}", "0%"))
        if t["Max"] is None:
            fin = texte_taux(t)
            break
        conditions.append((f"{r}<={t['Max']}", texte_taux(t)))
        precedent = t["Max"]
    formule = '"{}"'.format(fin.replace('"', '""'))
    for condition, valeur in reversed(conditions):
        formule = 'IF({},"{}",{})'.format(condition, valeur.replace('"', '""'), formule)
    return "=" + formule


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


def _pharmacie(p):
    return "PHARMA" in normaliser(p.get("famille"))


def _compter(f, p, montant):
    """Dépense d'une prestation dans sa famille (ou sa ligne hors contrat), par bénéficiaire : bons de prise en charge et pharmacie ;
    familles du gestionnaire rattachées (_codes : lien avec l'analyse des consommations)."""
    f["Depenses"] += montant
    f["Prestations"] += 1
    if p["matricule_assure"]:
        f.setdefault("_codes", set()).add(p["matricule_assure"])
    c = f["_beneficiaires"].setdefault(p["matricule_beneficiaire"] or p.get("beneficiaire") or "", {
        "Nom": p.get("beneficiaire") or "", "Bons": 0, "Pharmacie": ZERO})
    c["Bons"] += 1
    if _pharmacie(p):
        c["Pharmacie"] += montant


def rattacher(etats, prestations):
    """Codes du gestionnaire des familles sans matricule (nom de l'assuré principal dans les relevés du souscripteur), puis dépenses de
    chaque prestation dans son état : par la famille du gestionnaire, sinon par le nom du souscripteur du relevé (famille retrouvée par le
    nom de l'assuré ; seule famille d'un état dont le code est inconnu ; sinon ligne de la famille du gestionnaire absente du contrat).
    Soins antérieurs à l'entrée de la famille dans la police (entree_famille) : hors S/P, cumulés dans Anterieures de la famille (de
    l'état pour une famille absente du contrat). Renvoie les prestations rattachées à aucun état."""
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
        if f is None and len(e["Familles"]) == 1 and not e["Familles"][0]["Code"]:
            f = e["Familles"][0]
        entree = (f or e)["Entree"]
        montant = Decimal(p["mt_rembourse"] or 0)
        if p["date_soins_retenue"] and entree and p["date_soins_retenue"] < entree:
            # Soins d'avant l'entrée de la famille dans la police : hors S/P, mais rendus à part
            (f or e)["Anterieures"] += montant
            continue
        if f is None:
            code = p["matricule_assure"] or famille_du_matricule(p["matricule_beneficiaire"]) or 0
            h = e["HorsContrat"].setdefault(code, {"Code": code or None, "Noms": Counter(), "Depenses": ZERO, "Prestations": 0, "_beneficiaires": {}})
            if p["assure"]:
                h["Noms"][p["assure"]] += 1
            f = h
        _compter(f, p, montant)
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


# ------------------------------------------------------------------ calcul des états
def prime_de_reference(police):
    """Prime nette à répartir sur les familles d'une police : la prime émise d'un renouvellement, d'une reprise ou d'un transfert (elle
    porte l'ajustement de l'exercice précédent) ; aucune pour une affaire nouvelle (prime de l'état des cotisations de chaque famille)."""
    if police["codeavenant"] == "AFN":
        return ZERO
    totaux = police["periode"]["Totaux"] if police.get("periode") else {"PrimeNette": police["primenette"]}
    return Decimal(str(totaux["PrimeNette"] or 0))


def repartir(familles, prime_emise):
    """Primes nettes de chaque famille ramenées aux primes nettes émises de leur police (P de la clause), au prorata des primes recalculées
    (état des cotisations), au franc près, l'écart d'arrondi sur la plus forte ; primes recalculées sans prime à répartir (affaire
    nouvelle, prime_de_reference)."""
    total = _arrondi(prime_emise)
    calculees = sum((f["PrimeCalculee"] for f in familles), ZERO)
    if total <= 0 or not familles:
        for f in familles:
            f["Prime"] = _arrondi(f["PrimeCalculee"])
        return
    for f in familles:
        part = f["PrimeCalculee"] / calculees if calculees > 0 else UN / len(familles)
        f["Prime"] = _arrondi(total * part)
    ecart = total - sum(f["Prime"] for f in familles)
    if ecart:
        max(familles, key=lambda f: (f["Prime"], -f["IdAdherent"]))["Prime"] += ecart


def debut_exercice(arrete):
    """Premier jour de l'exercice civil de l'arrêté : début de la période du S/P de la clause d'ajustement."""
    return dt.date(arrete.year, 1, 1)


def entree_famille(police, adhesion):
    """Entrée de la famille dans la police : sa date d'adhésion, au plus tôt l'effet d'une affaire nouvelle ; police renouvelée, reprise
    ou transférée sans date d'adhésion : famille déjà couverte (None)."""
    if police["codeavenant"] == "AFN":
        dates = [d for d in (police["effet"], adhesion) if d]
        return max(dates) if dates else None
    return adhesion


def nature_minene(etat):
    """Particulier (personne physique, ou police d'une seule famille au nom du souscripteur) ou entreprise."""
    nature = nature_souscripteur(etat["Nom"], etat["TypePersonne"], set(), [], [f"{f['Nom']} {f['Prenoms']}" for f in etat["Familles"]])
    return PARTICULIER if nature == NATURE_PARTICULIER else ENTREPRISE


def _beneficiaires(f):
    return sorted(f.pop("_beneficiaires").values(), key=lambda c: (-c["Bons"], c["Nom"]))


def construire(polices, familles, tarifs, prestations, arrete):
    """États par souscripteur, une ligne par famille. polices : lignes de SQL_POLICES complétées (periode, composition, choix, taxe,
    forfaits IA et RC) ; familles : {iddevis de composition: personnes} ; tarifs : {idadherent: {Base, Pathologie, Age, Nette}} de l'état
    des cotisations, à défaut prime de base de la formule. Renvoie (états, prestations sans état)."""
    etats, exercice = {}, debut_exercice(arrete)
    for pol in polices:
        cle = f"C{pol['idclient']}" if pol["idclient"] else f"P{pol['police']}"
        e = etats.setdefault(cle, {
            "Cle": cle, "Nom": pol["client"] or pol["police"], "IdClient": pol["idclient"], "TypePersonne": pol.get("typepersonne"),
            "Polices": [], "Familles": [], "HorsContrat": {}, "Debut": None, "Echeance": None, "Anterieures": ZERO, "Entree": None,
            "_entrees": [],
        })
        periode = pol["periode"]
        totaux = periode["Totaux"] if periode else {"PrimeNette": pol["primenette"], "PrimeTtc": pol["primettc"]}
        groupes = defaultdict(list)
        for p in familles.get(pol["composition"], []):
            groupes[p["idadherent"]].append(p)
        familles_police = []
        for idadherent, membres in groupes.items():
            membres.sort(key=lambda m: (PARENTES.get(m["lien"], 3), m["idaffilie"]))
            principal = membres[0]
            codes = Counter(famille_du_matricule(matricule_gestionnaire(m["matricule"])) for m in membres)
            codes.pop(None, None)
            base_formule = Decimal(principal["primebase"] or 0)
            t = tarifs.get(idadherent) or {"Base": base_formule, "Pathologie": ZERO, "Age": ZERO, "Nette": base_formule}
            entree = entree_famille(pol, principal.get("adhesion"))
            debut = max(exercice, entree) if entree else exercice
            familles_police.append({
                "Cle": f"{cle}-A{idadherent}", "IdAdherent": idadherent, "Police": pol["police"], "Debut": debut, "Entree": entree,
                "Code": codes.most_common(1)[0][0] if codes else None, "MatriculeLePhare": matricule_gestionnaire(principal["matricule"]),
                "MatriculeReleve": None, "Nom": principal["nom"], "Prenoms": principal["prenoms"], "Sexe": principal["sexe"],
                "Naissance": principal["naissance"], "Option": principal["option"] or "", "Beneficiaires": len(membres),
                "PrimeBase": Decimal(t["Base"]), "Pathologie": Decimal(t["Pathologie"]), "SurprimeAge": Decimal(t["Age"]),
                "PrimeCalculee": Decimal(t["Nette"]), "Accessoire": Decimal(principal["accessoire"] or 0), "TauxTaxe": pol["taux_taxe"],
                "IA": pol["unitaire_ia"] if pol["choix"]["IA"] else ZERO, "RC": pol["unitaire_rc"] if pol["choix"]["RC"] else ZERO,
                "Plafond": Decimal(principal["plafond"]) if principal.get("plafond") else None,
                "Mois": mois_couverts(debut, arrete), "Depenses": ZERO, "Prestations": 0, "Anterieures": ZERO, "HorsContrat": False,
                "_beneficiaires": {},
            })
        repartir(familles_police, prime_de_reference(pol))
        e["Familles"].extend(familles_police)
        e["Polices"].append({"Police": pol["police"], "Acte": pol["codeavenant"], "Effet": pol["effet"], "Echeance": pol["echeance"],
                             "Mouvements": [m["Avenant"] for m in (periode or {}).get("Mouvements", [])], "Familles": len(familles_police),
                             "PrimeNette": Decimal(str(totaux["PrimeNette"] or 0)), "PrimeTtc": Decimal(str(totaux["PrimeTtc"] or 0)),
                             "IA": pol["choix"]["IA"], "RC": pol["choix"]["RC"]})
        debut_police = max(exercice, pol["effet"]) if pol["effet"] else exercice
        e["Debut"] = min(filter(None, [e["Debut"], debut_police, *(f["Debut"] for f in familles_police)]))
        e["_entrees"].append(entree_famille(pol, None))
        e["Echeance"] = max(filter(None, [e["Echeance"], pol["echeance"]]))
    liste = list(etats.values())
    for e in liste:
        # Famille absente du contrat : soins antérieurs à l'effet si toutes les polices du souscripteur sont des affaires nouvelles
        entrees = e.pop("_entrees")
        e["Entree"] = min(entrees) if entrees and all(entrees) else None
    sans_etat = rattacher(liste, prestations)
    for e in liste:
        e["Nature"] = nature_minene(e)
        e["Familles"].sort(key=lambda f: (f["Code"] is None, f["Code"] or 0, normaliser(f"{f['Nom']} {f['Prenoms']}")))
        lignes = []
        for f in e.pop("Familles"):
            # Matricule de l'assuré principal : celui des relevés, sinon celui de LE PHARE, sinon la numérotation du gestionnaire (code de
            # la famille suivi de 01, comme tous les assurés principaux des relevés)
            f["Matricule"] = f.pop("MatriculeReleve") or f.pop("MatriculeLePhare") or (f["Code"] * 100 + 1 if isinstance(f["Code"], int) else None)
            f.pop("MatriculeLePhare", None)
            f["Assure"] = f"{f['Nom']} {f['Prenoms']}".strip()
            f["Majoration"] = f["Prime"] - f["PrimeBase"]
            f["PrimeSante"] = f["Prime"]
            f["PrimeSantePeriode"] = (f["Prime"] * f["Mois"] / DOUZE).quantize(CENTIME, ROUND_HALF_UP)
            f["Consommants"] = _beneficiaires(f)
            f["CodesReleve"] = sorted(f.pop("_codes", ()))
            lignes.append(f)
        for code, h in sorted(e.pop("HorsContrat").items(), key=lambda kv: (not kv[0], kv[0] or 0)):
            nom = h["Noms"].most_common(1)[0][0] if h["Noms"] else f"MATRICULE {code}" if code else "FAMILLE NON IDENTIFIEE"
            lignes.append({
                "Cle": f"{e['Cle']}-M{code}", "IdAdherent": None, "Police": "", "Code": code or None, "Matricule": code * 100 + 1 if code else None,
                "Assure": nom, "Nom": nom, "Prenoms": "", "Option": "", "Beneficiaires": len(h["_beneficiaires"]), "HorsContrat": True,
                "PrimeBase": None, "Majoration": None, "Prime": None, "PrimeSante": None, "Mois": None, "PrimeSantePeriode": None,
                "Accessoire": None, "TauxTaxe": None, "IA": None, "RC": None, "Plafond": None, "Anterieures": None,
                "Depenses": h["Depenses"], "Prestations": h["Prestations"], "Consommants": _beneficiaires(h), "CodesReleve": sorted(h.pop("_codes", ())),
            })
        e["Lignes"] = lignes
        e["Annee"] = (e["Debut"] or arrete).year
    liste.sort(key=lambda x: (ORDRE_NATURES.index(x["Nature"]), normaliser(x["Nom"])))
    return liste, sans_etat


def observations(ligne, sp, tranches, regles):
    """Mesures et alertes du barème pour une famille : seuils de la clause, plafond annuel, quotas d'alerte par bénéficiaire."""
    notes = [t["Libelle"] for t in seuils_atteints(sp, tranches)]
    if ligne["Plafond"] and ligne["Depenses"] >= ligne["Plafond"]:
        notes.append(f"Plafond annuel de {_francs(ligne['Plafond'])} F atteint")
    for c in ligne["Consommants"]:
        if c["Bons"] >= regles["QuotaBons"]:
            notes.append(f"Quota d'alerte : {c['Bons']} bons de prise en charge, {c['Nom']}".rstrip(", "))
        if c["Pharmacie"] >= regles["QuotaPharmacie"]:
            notes.append(f"Quota d'alerte : {_francs(c['Pharmacie'])} F de pharmacie, {c['Nom']}".rstrip(", "))
    if ligne.get("Anterieures"):
        notes.append(f"{ANTERIEURES} : {_francs(ligne['Anterieures'])} F, hors S/P")
    return notes


def appliquer(etat, tranches, taux=None, regles=None):
    """S/P, tranche de la clause, taux à titre commercial (saisi par clé de famille, sinon celui de la clause pour le S/P du contrat),
    primes de l'exercice suivant, observations et totaux de l'état."""
    taux, regles = taux or {}, regles or REGLES_DEFAUT
    somme = lambda cle: sum((l[cle] for l in etat["Lignes"] if l[cle] is not None), ZERO)  # noqa: E731
    periode, depenses = somme("PrimeSantePeriode"), somme("Depenses")
    sp_contrat = depenses / periode if periode else None
    tranche_contrat = tranche_clause(sp_contrat, tranches)
    taux_contrat = taux_tranche(tranche_contrat)
    for l in etat["Lignes"]:
        if l["HorsContrat"]:
            l.update({"SP": None, "Tranche": None, "TauxClause": None, "TauxCommercial": None, "Montant": None, "PrimeSuivante": None,
                      "PrimeSanteSuivante": None, "TotalSuivant": None, "Observations": [HORS_CONTRAT]})
            continue
        sp = l["Depenses"] / l["PrimeSantePeriode"] if l["PrimeSantePeriode"] else None
        tranche = tranche_clause(sp, tranches)
        saisi = _taux_saisi(taux[l["Cle"]]) if l["Cle"] in taux else None
        retenu = taux_contrat if saisi is None else saisi
        sante = _arrondi((_arrondi(l["Prime"] * (UN + retenu)) + l["Accessoire"]) * (UN + l["TauxTaxe"] / CENT))
        montant = (l["Prime"] * retenu).quantize(CENTIME, ROUND_HALF_UP)
        l.update({"SP": sp, "Tranche": tranche, "TauxClause": taux_tranche(tranche), "TauxCommercial": retenu, "Montant": montant,
                  "PrimeSuivante": l["Prime"] + montant, "PrimeSanteSuivante": sante, "TotalSuivant": sante + l["IA"] + l["RC"],
                  "Observations": observations(l, sp, tranches, regles)})
    mesure = tranche_contrat["Libelle"] if tranche_contrat and tranche_contrat["Taux"] is None else None
    etat["Totaux"] = {
        "Familles": len(etat["Lignes"]), "Beneficiaires": sum(l["Beneficiaires"] or 0 for l in etat["Lignes"]), "PrimeBase": somme("PrimeBase"),
        "Majoration": somme("Majoration"), "Prime": somme("Prime"), "PrimeSante": somme("PrimeSante"), "PrimeSantePeriode": periode,
        "Depenses": depenses, "SP": sp_contrat, "Tranche": tranche_contrat, "TauxClause": taux_contrat, "Mesure": mesure,
        "Montant": somme("Montant"), "PrimeSuivante": somme("PrimeSuivante"), "PrimeSanteSuivante": somme("PrimeSanteSuivante"),
        "IA": somme("IA"), "RC": somme("RC"), "TotalSuivant": somme("TotalSuivant"),
        "HorsContrat": sum(1 for l in etat["Lignes"] if l["HorsContrat"]),
        "Alertes": sum(1 for l in etat["Lignes"] if not l["HorsContrat"] and any(not n.startswith(ANTERIEURES) for n in l["Observations"])),
        "Anterieures": somme("Anterieures") + etat.get("Anterieures", ZERO),
    }
    return etat


# ------------------------------------------------------------------ base
SQL_POLICES = f"""
    SELECT c.idcontrat, c.iddevis, TRIM(c.numeropolice) AS police, a.codeavenant, c.dateeffet::date AS effet, c.dateexpiration::date AS echeance,
           c.idclient, c.idcompagnie, COALESCE(c.primenette, 0) AS primenette, COALESCE(c.primettc, 0) AS primettc,
           TRIM(COALESCE(cl.nom, '') || ' ' || COALESCE(cl.prenoms, '')) AS client, q.typepersonne,
           (SELECT dd.idoffre FROM stddevisdetail dd WHERE dd.iddevis = c.iddevis ORDER BY dd.iddevisdetail LIMIT 1) AS idoffre
    FROM stdcontrat c
    JOIN stddevis d ON d.iddevis = c.iddevis
    JOIN stdavenant a ON a.idavenant = c.idavenant
    LEFT JOIN stdclient cl ON cl.idclient = c.idclient
    LEFT JOIN stdqualite q ON q.idqualite = cl.idqualite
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
           af.dateadhesion::date AS adhesion, TRIM(COALESCE(af.matricule, '')) AS matricule, x.idoffre,
           COALESCE(NULLIF(TRIM(sf.option), ''), TRIM(o.libelleoffre)) AS option, sf.primebase, sf.plafondannuel AS plafond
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
           TRIM(COALESCE(p.assure, '')) AS assure, TRIM(COALESCE(p.beneficiaire, '')) AS beneficiaire, TRIM(COALESCE(p.famille, '')) AS famille
    FROM lephare_sante_prestation p
    WHERE p.garant = %s AND p.date_cloture BETWEEN %s AND %s
    ORDER BY p.date_cloture, p.numero_prest
"""


# Relevés MINENE clos après le mois de l'arrêté : listés avec ceux de la période, leurs dépenses restent hors du S/P de l'arrêté
SQL_CLOTURES_APRES = """
    SELECT p.date_cloture, COALESCE(p.mt_rembourse, 0) AS mt_rembourse
    FROM lephare_sante_prestation p
    WHERE p.garant = %s AND p.date_cloture >= %s
"""


def mois_suivant(jour):
    """Premier jour du mois qui suit celui de `jour`."""
    return (jour.replace(day=1) + dt.timedelta(days=32)).replace(day=1)


def releves_apres(arrete):
    """Mois des relevés MINENE importés après celui de l'arrêté (arrêté par défaut au 30 septembre : relevé d'octobre et suivants)."""
    with connection.cursor() as cursor:
        return releves_par_mois(_lignes(cursor, SQL_CLOTURES_APRES, [GARANT_MINENE, mois_suivant(arrete)]))


def _arrete(cursor, params):
    texte = str(params.get("arrete") or params.get("Arrete") or "").strip()
    if texte:
        demande = lire_date(texte)
        if not demande:
            raise ErreurConsommation("Date d'arrêté illisible.")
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
    debut = debut_exercice(arrete)
    prestations = _lignes(cursor, SQL_PRESTATIONS, [GARANT_MINENE, debut, arrete])
    return polices, familles, prestations, debut


def _tarifs(polices):
    """Prime de base, surprimes d'affection et d'âge, prime nette (ajustement de l'année compris) de chaque famille, recalculées comme
    l'état des cotisations MINENE (sante.utils.bordereau_primes_sante : une ligne par personne, prime de base sur l'assuré principal)."""
    resultat = {}
    for pol in polices:
        bordereau = bordereau_primes_sante(pol["composition"], pol["periode"]) or {}
        for ligne in bordereau.get("Lignes", []):
            t = resultat.setdefault(ligne["IdAdherent"], {"Base": ZERO, "Pathologie": ZERO, "Age": ZERO, "Nette": ZERO})
            t["Base"] += Decimal(ligne["PrimeBase"] or 0)
            t["Pathologie"] += Decimal(ligne["SurprimeAffection"] or 0)
            t["Age"] += Decimal(ligne["SurprimeAge"] or 0)
            t["Nette"] += Decimal(ligne["PrimeNette"] or 0)
    return resultat


def calculer(params):
    with connection.cursor() as cursor:
        arrete = _arrete(cursor, params)
        polices, familles, prestations, debut = _charger(cursor, arrete)
    etats, sans_etat = construire(polices, familles, _tarifs(polices), prestations, arrete)
    return arrete, debut, etats, non_rattachees(sans_etat), releves_par_mois(prestations)


def statistiques(params):
    arrete, debut, etats, sans_contrat, releves = calculer(params)
    tranches, regles = clause_en_vigueur(), regles_en_vigueur()
    for e in etats:
        appliquer(e, tranches, regles=regles)
    return _json({"Arrete": arrete, "Du": debut, "Releves": releves, "RelevesApres": releves_apres(arrete), "Clause": tranches, "Regles": regles,
                  "Natures": [{"Code": n, "Libelle": NATURES[n]} for n in ORDRE_NATURES], "Etats": etats, "NonRattachees": sans_contrat,
                  "Rapprochement": rapprochement(releves, etats, sans_contrat)})


def seuil_sinistralite(tranches):
    """Seuil de sinistralité de la clause (« à 50 % » : perte du bénéfice du tiers payant), en fraction : 0,5."""
    seuil = next((t["Min"] for t in tranches if t["Seuil"] and t["Min"] is not None), REGLES_DEFAUT["SeuilSinistralite"])
    return Decimal(seuil) / CENT


def sinistralite(arrete=None):
    """S/P des contrats MINENE à l'arrêté, au calcul de la statistique (clause d'ajustement des conditions particulières), pour le suivi
    des consommations (sante.consommations_minene) : arrêté par défaut = dernière clôture des relevés, sans la limite du 30 septembre
    (surveillance du portefeuille en cours de contrat). Renvoie (arrêté, états appliqués, seuil de sinistralité)."""
    with connection.cursor() as cursor:
        if arrete is None:
            cursor.execute("SELECT MAX(date_cloture) FROM lephare_sante_prestation WHERE garant = %s", [GARANT_MINENE])
            arrete = (cursor.fetchone() or [None])[0] or dt.date.today()
        polices, familles, prestations, _debut = _charger(cursor, arrete)
    etats, _sans_etat = construire(polices, familles, _tarifs(polices), prestations, arrete)
    tranches, regles = clause_en_vigueur(), regles_en_vigueur()
    for e in etats:
        appliquer(e, tranches, regles=regles)
    return arrete, etats, seuil_sinistralite(tranches)


def rapprochement(releves, etats, sans_contrat):
    """Dépenses des relevés de la période = dépenses des états (S, familles absentes du contrat comprises) + soins antérieurs à l'entrée
    des familles + dépenses sans contrat MINENE en vigueur : rien ne se perd entre les fichiers importés et la statistique."""
    r = {"Prestations": sum(x["Prestations"] for x in releves), "Depenses": sum((x["Depenses"] for x in releves), ZERO),
         "Etats": sum((e["Totaux"]["Depenses"] for e in etats), ZERO), "Anterieures": sum((e["Totaux"]["Anterieures"] for e in etats), ZERO),
         "SansContrat": sum((x["Depenses"] for x in sans_contrat), ZERO)}
    r["Ecart"] = r["Depenses"] - r["Etats"] - r["Anterieures"] - r["SansContrat"]
    return r


# ------------------------------------------------------------------ export Excel au modèle des statistiques Oreole Santé
def _hauteur(notes, largeur=30):
    """Hauteur d'une ligne dont la cellule des observations porte ces mentions, une par ligne, à la largeur de la colonne."""
    lignes = sum(max(1, -(-len(n) // int(largeur * 1.1))) for n in notes)
    return max(22, 15 * lignes + 6)


def _resultats_ligne(l):
    """Résultats des formules d'une ligne de famille, calculés comme elles (fichier lu sans recalcul : mode protégé, aperçus)."""
    prime = _decimal(l["Prime"])
    periode = prime / DOUZE * _decimal(l["Mois"])
    sp = _decimal(l["Depenses"]) / periode if periode > 0 else ZERO
    montant = prime * _decimal(l["TauxCommercial"])
    suivante = prime + montant
    ttc = _arrondi((_arrondi(suivante) + _decimal(l["Accessoire"])) * (UN + _decimal(l["TauxTaxe"]) / CENT))
    return {"prime": prime, "periode": periode, "sp": sp, "montant": montant, "suivante": suivante, "ttc": ttc,
            "total": ttc + _decimal(l["IA"]) + _decimal(l["RC"])}


def _formule_ttc(colonne_suivante, r, l):
    taxe = UN + _decimal(l["TauxTaxe"]) / CENT
    return f"=ROUND((ROUND({colonne_suivante}{r},0)+{_nombre_formule(l['Accessoire'])})*{_nombre_formule(taxe)},0)"


def _feuille_societe(ws, etat, arrete, tranches, resultats=None):
    an = etat["Debut"].year if etat["Debut"] else arrete.year
    au, du = f"{arrete:%d/%m/%Y}", f"{etat['Debut']:%d-%m}" if etat["Debut"] else "01-01"
    colonnes = [("N°", 6, None), ("ASSURES", 36, None), ("NBRE BENE", 9, None), ("OPTION", 13, None), ("PRIME DE BASE", 14, None),
                ("MAJORATION OU SURPRIME", 14, None), (f"PRIME {an}", 14, None), ("PRIME SANTE", 14, None), (f"PRIME SANTE AU {au}", 15, None),
                (f"DEPENSES AU {au}", 15, "depenses"), (f"S/P AU {au}", 11, "sp"), ("TAUX D'AJUSTEMENT PROVISOIRE A APPLIQUER", 15, "bareme"),
                ("TAUX D'AJUSTEMENT PROVISOIRE APPLIQUER A TITRE COMMERCIAL", 17, "commercial"), ("MONTANT DE LA MAJORATION", 15, None),
                ("PRIME TOTALE SANTE", 15, None), (f"PRIME TOTALE DE LA PERIODE DU {du} AU {au}", 17, None),
                (f"DEPENSES TOTALES DE LA PERIODE DU {du} AU {au}", 17, None), ("S/P", 10, None), (f"PRIME {an + 1}", 14, "assure"),
                (f"PRIME MINENE SANTE TTC {an + 1}", 15, "assure"), ("PRIME INDIVIDUELLE ACCIDENTS", 14, None), ("PRIME RC CHEF DE FAMILLE", 14, None),
                (f"PRIME MINENE {an + 1}", 15, "assure"), ("OBSERVATIONS", 30, None)]
    _mise_en_page(ws, colonnes, f"ETAT DETAILLE DES CONSOMMATIONS AU {au} P/C {etat['Nom']}", len(colonnes))
    premiere = 4
    lignes = etat["Lignes"] or [None]
    total = premiere + len(lignes)
    options = {l["Option"] for l in etat["Lignes"] if not l["HorsContrat"]}
    # Option commune à toutes les familles : une cellule fusionnée, comme les classeurs d'OREOLE
    option_fusionnee = len(options) == 1 and len(lignes) > 1 and not any(l["HorsContrat"] for l in etat["Lignes"])
    somme = defaultdict(lambda: ZERO)  # résultats des totaux (SUM) par colonne
    for n, l in enumerate(lignes, 1):
        r = premiere + n - 1
        ws.row_dimensions[r].height = 22
        if l is None:
            for colonne in range(1, len(colonnes) + 1):
                if colonne not in range(15, 19):
                    _ecrire(ws, r, colonne, None)
            continue
        _ecrire(ws, r, 1, n)
        _ecrire(ws, r, 2, l["Assure"], fond="assure")
        _ecrire(ws, r, 3, l["Beneficiaires"])
        somme[3] += _decimal(l["Beneficiaires"])
        somme[10] += _decimal(l["Depenses"])
        if not option_fusionnee:
            _ecrire(ws, r, 4, l["Option"] or None)
        ws.row_dimensions[r].height = _hauteur(l["Observations"])
        if l["HorsContrat"]:
            for colonne in (5, 6, 7, 8, 9, 11, 12, 13, 14, 19, 20, 21, 22, 23):
                _ecrire(ws, r, colonne, None, MONTANT)
            _ecrire(ws, r, 10, l["Depenses"], MONTANT)
            _ecrire(ws, r, 24, "\n".join(l["Observations"]))
            continue
        x = _resultats_ligne(l)
        for colonne, valeur in ((5, l["PrimeBase"]), (6, l["Majoration"]), (7, x["prime"]), (8, x["prime"]), (9, x["periode"]), (14, x["montant"]),
                                (19, x["suivante"]), (20, x["ttc"]), (21, l["IA"]), (22, l["RC"]), (23, x["total"])):
            somme[colonne] += _decimal(valeur)
        _ecrire(ws, r, 5, l["PrimeBase"], MONTANT)
        _ecrire(ws, r, 6, l["Majoration"], MONTANT)
        _ecrire_formule(resultats, ws, r, 7, f"=E{r}+F{r}", x["prime"], MONTANT)
        _ecrire_formule(resultats, ws, r, 8, f"=G{r}", x["prime"], MONTANT)
        _ecrire_formule(resultats, ws, r, 9, f"=H{r}/12*{_nombre_formule(l['Mois'])}", x["periode"], MONTANT)
        _ecrire(ws, r, 10, l["Depenses"], MONTANT)
        _ecrire_formule(resultats, ws, r, 11, f"=IF(I{r}>0,J{r}/I{r},0)", x["sp"], POURCENT)
        _ecrire_formule(resultats, ws, r, 12, formule_clause(f"K{r}", tranches), texte_taux(tranche_clause(x["sp"], tranches)))
        _ecrire(ws, r, 13, l["TauxCommercial"], _taux_format(l["TauxCommercial"]))
        _ecrire_formule(resultats, ws, r, 14, f"=G{r}*M{r}", x["montant"], MONTANT)
        _ecrire_formule(resultats, ws, r, 19, f"=G{r}+N{r}", x["suivante"], MONTANT, fond="assure")
        _ecrire_formule(resultats, ws, r, 20, _formule_ttc("S", r, l), x["ttc"], MONTANT, fond="assure")
        _ecrire(ws, r, 21, l["IA"], MONTANT)
        _ecrire(ws, r, 22, l["RC"], MONTANT)
        _ecrire_formule(resultats, ws, r, 23, f"=SUM(T{r}:V{r})", x["total"], MONTANT, fond="assure")
        _ecrire(ws, r, 24, "\n".join(l["Observations"]) or None)
    derniere = total - 1
    sp_total = somme[10] / somme[9] if somme[9] > 0 else ZERO
    if option_fusionnee:
        _fusionner(ws, premiere, 4, derniere, 4, next(iter(options)) or None)
    for colonne, formule, resultat, format_ in ((15, f"=H{total}", somme[8], MONTANT), (16, f"=I{total}", somme[9], MONTANT),
                                                (17, f"=J{total}", somme[10], MONTANT),
                                                (18, f"=IF(P{premiere}>0,Q{premiere}/P{premiere},0)", sp_total, POURCENT)):
        _fusionner(ws, premiere, colonne, derniere, colonne, formule, format_)
        if resultats is not None:
            resultats.noter(ws.cell(premiere, colonne), resultat)
    _fusionner(ws, total, 1, total, 2, "TOTAL")
    ws.row_dimensions[total].height = _hauteur([etat["Totaux"]["Mesure"]] if etat["Totaux"]["Mesure"] else [])
    _ecrire_formule(resultats, ws, total, 3, f"=SUM(C{premiere}:C{derniere})", somme[3])
    _ecrire(ws, total, 4, None)
    for colonne in (5, 6, 7, 8, 9, 10, 14, 19, 20, 21, 22, 23):
        lettre = get_column_letter(colonne)
        _ecrire_formule(resultats, ws, total, colonne, f"=SUM({lettre}{premiere}:{lettre}{derniere})", somme[colonne], MONTANT)
    _ecrire_formule(resultats, ws, total, 11, f"=IF(I{total}>0,J{total}/I{total},0)", sp_total, POURCENT)
    # Taux de la clause pour le S/P du contrat : l'ajustement porte sur les primes de la police
    _ecrire_formule(resultats, ws, total, 12, formule_clause(f"K{total}", tranches), texte_taux(tranche_clause(sp_total, tranches)))
    _ecrire(ws, total, 13, None)
    _ecrire_formule(resultats, ws, total, 15, f"=H{total}", somme[8], MONTANT)
    _ecrire_formule(resultats, ws, total, 16, f"=I{total}", somme[9], MONTANT)
    _ecrire_formule(resultats, ws, total, 17, f"=J{total}", somme[10], MONTANT)
    _ecrire_formule(resultats, ws, total, 18, f"=IF(P{total}>0,Q{total}/P{total},0)", sp_total, POURCENT)
    _ecrire(ws, total, 24, etat["Totaux"]["Mesure"])


def _feuille_particulier(ws, etat, arrete, tranches, resultats=None):
    an = etat["Debut"].year if etat["Debut"] else arrete.year
    au = f"{arrete:%d/%m/%Y}"
    colonnes = [("N°", 6, None), ("ASSURES", 36, None), ("NBRE BENE", 10, None), ("OPTION", 13, None), (f"PRIME {an}", 15, None),
                ("PRIME SANTE", 15, None), (f"PRIME SANTE AU {au}", 15, None), (f"DEPENSES AU {au}", 15, "depenses"), (f"S/P AU {au}", 12, "sp"),
                ("TAUX D'AJUSTEMENT PROVISOIRE A APPLIQUER", 15, "bareme"), ("TAUX D'AJUSTEMENT PROVISOIRE APPLIQUER A TITRE COMMERCIAL", 17, "commercial"),
                ("MONTANT DE LA MAJORATION", 15, None), (f"PRIME  {an + 1}", 15, "assure"), (f"PRIME MINENE SANTE TTC {an + 1}", 15, "assure"),
                ("PRIME INDIVIDUELLE ACCIDENTS", 14, None), ("PRIME RC CHEF DE FAMILLE", 14, None), (f"PRIME MINENE {an + 1}", 15, "assure"),
                ("OBSERVATIONS", 30, None)]
    _mise_en_page(ws, colonnes, f"ETAT DETAILLE DES CONSOMMATIONS AU {au} / {etat['Nom']}", len(colonnes))
    premiere = 4
    lignes = [l for l in etat["Lignes"] if not l["HorsContrat"]]
    somme = defaultdict(lambda: ZERO)  # résultats des totaux (SUM) par colonne
    for n, l in enumerate(lignes, 1):
        r = premiere + n - 1
        ws.row_dimensions[r].height = _hauteur(l["Observations"])
        x = _resultats_ligne(l)
        for colonne, valeur in ((5, x["prime"]), (6, x["prime"]), (7, x["periode"]), (8, l["Depenses"]), (12, x["montant"]), (13, x["suivante"]),
                                (14, x["ttc"]), (15, l["IA"]), (16, l["RC"]), (17, x["total"])):
            somme[colonne] += _decimal(valeur)
        valeurs = [(n, None, None), (l["Assure"], None, "assure"), (l["Beneficiaires"], None, None), (l["Option"] or None, None, None),
                   (l["Prime"], MONTANT, None), ((f"=E{r}", x["prime"]), MONTANT, None),
                   ((f"=F{r}/12*{_nombre_formule(l['Mois'])}", x["periode"]), MONTANT, None), (l["Depenses"], MONTANT, None),
                   ((f"=IF(G{r}>0,H{r}/G{r},0)", x["sp"]), POURCENT, None),
                   ((formule_clause(f"I{r}", tranches), texte_taux(tranche_clause(x["sp"], tranches))), None, None),
                   (l["TauxCommercial"], _taux_format(l["TauxCommercial"]), None), ((f"=E{r}*K{r}", x["montant"]), MONTANT, None),
                   ((f"=E{r}+L{r}", x["suivante"]), MONTANT, "assure"), ((_formule_ttc("M", r, l), x["ttc"]), MONTANT, "assure"),
                   (l["IA"], MONTANT, None), (l["RC"], MONTANT, None), ((f"=SUM(N{r}:P{r})", x["total"]), MONTANT, "assure"),
                   ("\n".join(l["Observations"]) or None, None, None)]
        for colonne, (valeur, format_, fond) in enumerate(valeurs, 1):
            if isinstance(valeur, tuple):
                _ecrire_formule(resultats, ws, r, colonne, valeur[0], valeur[1], format_, fond)
            else:
                _ecrire(ws, r, colonne, valeur, format_, fond)
    total = premiere + max(len(lignes), 1)
    derniere = total - 1
    sp_total = somme[8] / somme[7] if somme[7] > 0 else ZERO
    _fusionner(ws, total, 1, total, 4, "TOTAL")
    ws.row_dimensions[total].height = _hauteur([etat["Totaux"]["Mesure"]] if etat["Totaux"]["Mesure"] else [])
    for colonne in (5, 6, 7, 8, 12, 13, 14, 15, 16, 17):
        lettre = get_column_letter(colonne)
        _ecrire_formule(resultats, ws, total, colonne, f"=SUM({lettre}{premiere}:{lettre}{derniere})", somme[colonne], MONTANT)
    _ecrire_formule(resultats, ws, total, 9, f"=IF(G{total}>0,H{total}/G{total},0)", sp_total, POURCENT)
    _ecrire_formule(resultats, ws, total, 10, formule_clause(f"I{total}", tranches), texte_taux(tranche_clause(sp_total, tranches)))
    _ecrire(ws, total, 11, None)
    _ecrire(ws, total, 18, etat["Totaux"]["Mesure"])


def nom_fichier(arrete, etats):
    natures = {e["Nature"] for e in etats}
    if len(etats) == 1:
        objet = normaliser(etats[0]["Nom"])
    else:
        objet = NATURES[natures.pop()].upper() if len(natures) == 1 else ""
    objet = re.sub(r"[^A-Z0-9 &.-]", " ", objet)
    return re.sub(r"\s+", " ", f"STATISTIQUES MINENE SANTE AU {arrete:%d-%m-%Y} {objet}").strip() + ".xlsx"


def exporter(donnees):
    """Classeur des états choisis : Cles (sinon tous ceux de la Nature, sinon tous), une feuille par souscripteur ; Taux : taux à titre
    commercial saisis par clé de famille."""
    arrete, _debut, etats, _sans_contrat, _releves = calculer(donnees)
    nature = str(donnees.get("Nature") or "").upper()
    cles = {str(c) for c in (donnees.get("Cles") or [])}
    taux = donnees.get("Taux") or {}
    if not isinstance(taux, dict):
        raise ErreurConsommation("Taux commerciaux illisibles.")
    choisis = [e for e in etats if (not cles or e["Cle"] in cles) and (cles or nature not in NATURES or e["Nature"] == nature)]
    if not choisis:
        raise ErreurConsommation("Aucun état à exporter pour ce choix.")
    tranches, regles = clause_en_vigueur(), regles_en_vigueur()
    classeur = Workbook()
    for feuille in list(classeur.worksheets):
        classeur.remove(feuille)
    pris, resultats = set(), Resultats()
    for e in choisis:
        appliquer(e, tranches, taux, regles)
        ws = classeur.create_sheet(_nom_feuille(e["Nom"], pris))
        (_feuille_particulier if e["Nature"] == PARTICULIER else _feuille_societe)(ws, e, arrete, tranches, resultats)
    classeur.calculation.fullCalcOnLoad = True
    flux = io.BytesIO()
    classeur.save(flux)
    # Primes lisibles sans recalcul (mode protégé d'un fichier téléchargé depuis le serveur, aperçus)
    return resultats.inscrire(flux.getvalue()), nom_fichier(arrete, choisis), {"Arrete": arrete, "Etats": len(choisis),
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
                objet_id=f"MINENE {resume['Arrete']:%Y-%m-%d}",
                description=f"Export du fichier statistique MINENE Santé au {resume['Arrete']:%d/%m/%Y} ({resume['Etats']} état(s), {resume['Familles']} familles).")
    reponse = HttpResponse(contenu, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    reponse["Content-Disposition"] = f'attachment; filename="{nom}"'
    return reponse
