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
  d'où S/P = dépenses / (prime nette x mois de l'exercice jusqu'à l'arrêté / 12). Toute famille compte depuis le 1er janvier, celle
  d'une police renouvelée, reprise ou transférée en cours d'année (auparavant : depuis l'effet du renouvellement) comme celle entrée en
  cours d'année (2026-12-11, classeurs finals d'OREOLE au 31/10/2026 : « =G/12*10 » pour les affaires nouvelles du 03/02 et du 21/04 ;
  primes MINENE sans prorata, la prime émise est celle de l'exercice ; auparavant : depuis son entrée) ; ses soins d'avant son entrée
  dans la police restent hors S/P ;
- prime de la famille (2026-12-10 : « la majoration commence lorsque le rapport S/P est de 71 à 80 % », famille à 10 % de S/P dont la
  prime suivante était majorée) : une prime ne s'écarte de la prime de base de la formule que par les surprimes de la CP (âge, affection
  chronique) et par la clause d'ajustement. Affaire nouvelle : prime de l'état des cotisations (barème et surprimes), aucune clause n'a
  encore joué ; l'écart avec la prime émise n'est pas reporté sur les familles (police 069Y : 8 067 088 F émis pour 5 265 150 F au
  barème, soit 53 % de « majoration » sans fondement) : cet écart est affiché avec la police (EcartEmission). Renouvellement, reprise,
  transfert : prime nette émise de la police répartie sur ses familles, qui porte l'ajustement de l'exercice précédent ; la prime d'un
  avenant va aux seules familles qu'il change (2026-12-14, classeur OREOLE de la Société de Pétrole et Dérivés : 489 200 F pour chaque
  famille renouvelée à -10 %, l'avenant pour la famille passée en FAMILLE PLUS ; auparavant étalé sur toutes) ;
- taux d'ajustement provisoire de chaque famille : tranche de la clause (réglage sante.minene.clause_ajustement) pour le S/P de LA
  FAMILLE arrondi à l'unité (2026-12-11 : « S/P appliqué pour la famille pas pour toute la police vu que chaque famille a une
  consommation différente » ; auparavant le S/P du contrat) ; sous la première tranche, aucun ajustement ; tranche sans taux (au-delà de
  115 % : résiliation pour ordre de la police) : RESILIATION, 0 % appliqué ;
- taux à titre commercial : saisi à l'écran pour une famille, il remplace son taux provisoire, et l'export le reprend ;
- observations de chaque famille : plafond annuel de la formule atteint, quotas d'alerte du barème (bons de prise en charge, frais
  pharmaceutiques, par bénéficiaire) ; au total, la mesure du contrat (résiliation pour ordre). Aucune perte du tiers payant à un seuil
  de S/P (2026-12-11 : « cette règle n'a pas lieu d'exister ») ;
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
  rattachées par la reconnaissance des assurés (2026-12-14, sante.consommations_identification : rattachement vérifié, matricule, date de
  naissance et nom), sinon par la famille du gestionnaire (matricule sans ses deux derniers chiffres), sinon par le nom du souscripteur, la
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
from .consommations_identification import familles_reconnues, meme_personne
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
ANTERIEURES = "Soins antérieurs à l'entrée dans la police"
# Clause des conditions particulières MINENE (cp_MINENE.pdf, police 1186123263154C), valeur par défaut du réglage
# sante.minene.clause_ajustement (migration configuration_api 0083) ; 2026-12-11, demande de l'utilisateur (« retire la ligne des 50 %, et
# de 51 % à 65 % : réduction de 10 % c'est plutôt de 0 % à 65 % ») : sans la ligne « à 50 % » (perte du tiers payant, règle retirée),
# réduction de 10 % dès 0 % (migration production 0253)
CLAUSE_DEFAUT = "\n".join([
    "de 0% à 65% | Réduction de 10%",
    "de 66% à 70% | Aucune modification",
    "de 71 à 80% | 15% de majoration",
    "de 81% à 90% | 20% de majoration",
    "de 91% à 100% | 30% de majoration",
    "de 101% à 110% | 35% de majoration",
    "de 111% à 115% | 45% de majoration",
    "Au-delà de 115% | Résiliation pour ordre de la police en vue d’une nouvelle étude statistique pour une éventuelle nouvelle offre",
])
# Barème des conditions particulières : quotas d'alerte automatique
REGLES_DEFAUT = {"QuotaBons": 15, "QuotaPharmacie": Decimal(200000)}
PARENTES = {"A": 0, "C": 1, "E": 2}


def _arrondi(valeur):
    return Decimal(valeur or 0).quantize(UN, ROUND_HALF_UP)


def _francs(valeur):
    """Montant au franc, milliers séparés par une espace : 1 000 000."""
    return f"{int(_arrondi(valeur)):,}".replace(",", " ")


# ------------------------------------------------------------------ clause d'ajustement
def taux_de(texte):
    """Taux d'une ligne de la clause (fraction) : « Réduction de 10% » -> -0,10, « 15% de majoration » -> 0,15, « Aucune modification » -> 0 ;
    None pour une mesure sans taux (résiliation pour ordre)."""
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
    (taux_de) et libellé de l'ajustement. Une ligne à un seul pourcentage, sans « de … à », « au-delà », « moins de » ni « jusqu'à » (« à
    50 % | Perte du bénéfice du tiers payant » d'un ancien réglage) n'est pas une tranche : écartée (règle retirée le 2026-12-11)."""
    lignes = []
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
        elif "MOINS" in g or "INFERIEUR" in g:
            bornes = (None, nombres[0] - 1)
        elif "JUSQU" in g:
            bornes = (None, nombres[0])
        else:
            continue
        lignes.append({"Min": bornes[0], "Max": bornes[1], "Taux": taux_de(droite), "Libelle": droite})
    return lignes


def clause_en_vigueur():
    """Tranches de la clause du réglage sante.minene.clause_ajustement."""
    return lire_clause(valeur_parametre("sante.minene.clause_ajustement", CLAUSE_DEFAUT) or CLAUSE_DEFAUT)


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
    return next((t for t in tranches if (t["Min"] is None or pourcent >= t["Min"]) and (t["Max"] is None or pourcent <= t["Max"])), None)


def taux_tranche(tranche):
    """Taux d'ajustement d'une tranche : 0 sans tranche ou pour une mesure sans taux (résiliation pour ordre)."""
    return tranche["Taux"] if tranche and tranche["Taux"] is not None else ZERO


def mesure_courte(libelle):
    """Libellé d'une mesure sans taux dans la colonne du taux : RESILIATION pour la résiliation pour ordre."""
    return "RESILIATION" if "RESILIATION" in normaliser(libelle) else str(libelle)


def taux_provisoire(tranche):
    """Taux d'ajustement provisoire d'une famille dans le classeur (fraction) : 0 sans tranche, RESILIATION pour une mesure sans taux."""
    if tranche is not None and tranche["Taux"] is None:
        return mesure_courte(tranche["Libelle"])
    return taux_tranche(tranche)


def formule_clause(ref, tranches):
    """Formule Excel du taux d'ajustement provisoire (colonne L du classeur d'OREOLE), construite sur les tranches de la clause en vigueur,
    S/P arrondi à l'unité comme tranche_clause : =IF(ROUND(K4*100,0)<=65,-0.1,IF(ROUND(K4*100,0)<=70,0,…,"RESILIATION")). Résultat en
    fraction (format 0 %) comme taux_provisoire : 0 sous la première tranche ou entre deux tranches, RESILIATION pour une mesure sans taux.
    (Le classeur Société de Pétrole du 2026-12-11 garde l'ancienne formule, qui part de 51 %, corrigée à la main en -10 % plus bas.)"""
    r = f"ROUND({ref}*100,0)"

    def resultat(t):
        v = taux_provisoire(t)
        return '"{}"'.format(v.replace('"', '""')) if isinstance(v, str) else _nombre_formule(v)

    conditions, precedent, fin = [], None, "0"
    for t in sorted(tranches, key=lambda t: (t["Min"] is not None, t["Min"] or 0)):
        # écart avant la tranche (aucun ajustement) ; rien sous une première tranche qui part de 0 %
        if t["Min"] is not None and t["Min"] > (0 if precedent is None else precedent + 1):
            conditions.append((f"{r}<{t['Min']}", "0"))
        if t["Max"] is None:
            fin = resultat(t)
            break
        conditions.append((f"{r}<={t['Max']}", resultat(t)))
        precedent = t["Max"]
    formule = fin
    for condition, valeur in reversed(conditions):
        formule = f"IF({condition},{valeur},{formule})"
    return "=" + formule


def arrete_par_defaut(derniere_cloture, aujourdhui=None):
    """Dernière clôture des relevés MINENE (sinon fin du mois précédent), au plus tard le 30 septembre de son année (S/P de la clause)."""
    if not derniere_cloture:
        derniere_cloture = (aujourdhui or dt.date.today()).replace(day=1) - dt.timedelta(days=1)
    return min(derniere_cloture, dt.date(derniere_cloture.year, 9, 30))


# ------------------------------------------------------------------ rattachement des dépenses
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


def rattacher(etats, prestations, identites=None):
    """identites : familles du gestionnaire reconnues par leurs membres ({code: IdAdherent}, consommations_identification), avant tout le
    reste. Codes du gestionnaire des familles sans matricule (nom de l'assuré principal dans les relevés du souscripteur), puis dépenses de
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

    # Familles reconnues par leurs membres : leur code l'emporte sur un matricule mal saisi au contrat
    par_adherent = {f["IdAdherent"]: (e, f) for e in etats for f in e["Familles"]}
    reconnues = {code: par_adherent[adherent] for code, adherent in (identites or {}).items() if adherent in par_adherent}
    for _e, f in par_adherent.values():
        if f["Code"] in reconnues and reconnues[f["Code"]][1] is not f:
            f["Code"] = None
    for code, (_e, f) in sorted(reconnues.items(), key=lambda kv: kv[0]):
        f["Code"] = code
    # Familles du gestionnaire nommées dans les relevés du souscripteur : code des familles que LE PHARE n'a pas
    noms_releve = defaultdict(Counter)
    for p in prestations:
        if p["matricule_assure"] and p["assure"]:
            noms_releve[p["matricule_assure"]][p["assure"]] += 1
    connus = {f["Code"] for e in etats for f in e["Familles"] if f["Code"]} | set(reconnues)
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
    par_code = {**{f["Code"]: (e, f) for e in etats for f in e["Familles"] if f["Code"]}, **reconnues}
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


def repartir_emissions(familles, emissions):
    """Renouvellement (reprise, transfert) suivi d'avenants : la prime du renouvellement va aux familles qu'il portait, à la formule
    qu'elles avaient ; celle de chaque avenant aux familles qu'il change (entrée, autre formule), au prorata de la hausse de leur prime de
    base, à défaut à toutes. emissions : [{PrimeNette, Familles: [{Identites, PrimeBase}]}], le renouvellement d'abord. Renvoie faux,
    sans rien changer, si une famille d'une émission n'est plus au contrat (répartition d'ensemble : repartir)."""
    if len(emissions or []) < 2 or not familles:
        return False
    bases = []
    for emission in emissions:
        bases_emission = {}
        for x in emission["Familles"]:
            memes = [f for f in familles if f["_identites"] & x["Identites"]]
            if not memes:
                return False
            f = max(memes, key=lambda f: len(f["_identites"] & x["Identites"]))
            bases_emission[f["IdAdherent"]] = Decimal(x["PrimeBase"] or 0)
        bases.append(bases_emission)
    if not bases[0]:
        return False
    parts = dict.fromkeys((f["IdAdherent"] for f in familles), ZERO)

    def ajouter(montant, poids):
        total = sum(poids.values(), ZERO)
        for cle, p in poids.items():
            parts[cle] += montant * p / total if total else montant / len(poids)

    surprimes = {f["IdAdherent"]: f["Pathologie"] + f["SurprimeAge"] for f in familles}
    ajouter(Decimal(str(emissions[0]["PrimeNette"] or 0)), {cle: base + surprimes[cle] for cle, base in bases[0].items()})
    precedentes = bases[0]
    for emission, actuelles in zip(emissions[1:], bases[1:]):
        prime = Decimal(str(emission["PrimeNette"] or 0))
        # Un avenant ne porte parfois que la famille concernée : seules ses hausses comptent, les familles qu'il ne cite pas sont gardées
        changes = {cle: base - precedentes.get(cle, ZERO) for cle, base in actuelles.items() if base != precedentes.get(cle, ZERO)}
        signe = 1 if prime >= 0 else -1
        concernees = {cle: abs(v) for cle, v in changes.items() if v * signe > 0}
        precedentes = {**precedentes, **actuelles}
        if prime:
            ajouter(prime, concernees or {cle: precedentes.get(cle, ZERO) for cle in parts})
    total = _arrondi(sum(parts.values(), ZERO))
    if total <= 0 or min(parts.values()) < 0:
        return False
    for f in familles:
        f["Prime"] = _arrondi(parts[f["IdAdherent"]])
    ecart = total - sum(f["Prime"] for f in familles)
    if ecart:
        max(familles, key=lambda f: (f["Prime"], -f["IdAdherent"]))["Prime"] += ecart
    return True


def identites_famille(membres):
    """Personnes d'une famille, reconnaissables d'un avenant ou d'un renouvellement à l'autre : nom et date de naissance."""
    return {(cle_nom(f"{m['nom']} {m['prenoms']}"), m["naissance"]) for m in membres}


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


def construire(polices, familles, tarifs, prestations, arrete, identites=None):
    """États par souscripteur, une ligne par famille. polices : lignes de SQL_POLICES complétées (periode, composition, choix, taxe,
    forfaits IA et RC) ; familles : {iddevis de composition: personnes} ; tarifs : {idadherent: {Base, Pathologie, Age, Nette}} de l'état
    des cotisations, à défaut prime de base de la formule ; identites : familles du gestionnaire reconnues (rattacher). Renvoie (états,
    prestations sans état)."""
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
            familles_police.append({
                "Cle": f"{cle}-A{idadherent}", "IdAdherent": idadherent, "Police": pol["police"], "Debut": exercice, "Entree": entree,
                "Code": codes.most_common(1)[0][0] if codes else None, "MatriculeLePhare": matricule_gestionnaire(principal["matricule"]),
                "MatriculeReleve": None, "Nom": principal["nom"], "Prenoms": principal["prenoms"], "Sexe": principal["sexe"],
                "Naissance": principal["naissance"], "Option": principal["option"] or "", "Beneficiaires": len(membres),
                "PrimeBase": Decimal(t["Base"]), "Pathologie": Decimal(t["Pathologie"]), "SurprimeAge": Decimal(t["Age"]),
                "PrimeCalculee": Decimal(t["Nette"]), "Accessoire": Decimal(principal["accessoire"] or 0), "TauxTaxe": pol["taux_taxe"],
                "IA": pol["unitaire_ia"] if pol["choix"]["IA"] else ZERO, "RC": pol["unitaire_rc"] if pol["choix"]["RC"] else ZERO,
                "Plafond": Decimal(principal["plafond"]) if principal.get("plafond") else None,
                "Mois": mois_couverts(exercice, arrete), "Depenses": ZERO, "Prestations": 0, "Anterieures": ZERO, "HorsContrat": False,
                "_beneficiaires": {}, "_identites": identites_famille(membres),
            })
        reference = prime_de_reference(pol)
        if not (reference > 0 and repartir_emissions(familles_police, pol.get("emissions"))):
            repartir(familles_police, reference)
        for f in familles_police:
            f.pop("_identites")
        # Affaire nouvelle émise à une autre prime que l'état des cotisations : surprime ou tarif absent du contrat, à corriger
        ecart_emission = Decimal(str(totaux["PrimeNette"] or 0)) - sum((f["Prime"] for f in familles_police), ZERO)
        e["Familles"].extend(familles_police)
        e["Polices"].append({"Police": pol["police"], "Acte": pol["codeavenant"], "Effet": pol["effet"], "Echeance": pol["echeance"],
                             "Mouvements": [m["Avenant"] for m in (periode or {}).get("Mouvements", [])], "Familles": len(familles_police),
                             "PrimeNette": Decimal(str(totaux["PrimeNette"] or 0)), "PrimeTtc": Decimal(str(totaux["PrimeTtc"] or 0)),
                             "PrimeFamilles": sum((f["Prime"] for f in familles_police), ZERO),
                             "EcartEmission": _arrondi(ecart_emission) if abs(ecart_emission) > max(1, len(familles_police)) else ZERO,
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
    sans_etat = rattacher(liste, prestations, identites)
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


def observations(ligne, regles):
    """Alertes du barème pour une famille : plafond annuel, quotas d'alerte par bénéficiaire, soins antérieurs à son entrée."""
    notes = []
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
    """S/P de chaque famille, sa tranche de la clause, taux retenu (TauxCommercial : celui de la tranche de la famille, sinon le taux à
    titre commercial saisi pour sa clé, TauxSaisi), primes de l'exercice suivant, observations et totaux de l'état (S/P du contrat :
    mesure de la police au-delà de 115 %)."""
    taux, regles = taux or {}, regles or REGLES_DEFAUT
    somme = lambda cle: sum((l[cle] for l in etat["Lignes"] if l[cle] is not None), ZERO)  # noqa: E731
    periode, depenses = somme("PrimeSantePeriode"), somme("Depenses")
    sp_contrat = depenses / periode if periode else None
    tranche_contrat = tranche_clause(sp_contrat, tranches)
    taux_contrat = taux_tranche(tranche_contrat)
    for l in etat["Lignes"]:
        if l["HorsContrat"]:
            l.update({"PrimeTtcSante": None, "SP": None, "Tranche": None, "TauxClause": None, "TauxSaisi": None, "TauxCommercial": None,
                      "Montant": None, "PrimeSuivante": None, "PrimeSanteSuivante": None, "TotalSuivant": None, "Observations": [HORS_CONTRAT]})
            continue
        sp = l["Depenses"] / l["PrimeSantePeriode"] if l["PrimeSantePeriode"] else None
        tranche = tranche_clause(sp, tranches)
        saisi = _taux_saisi(taux[l["Cle"]]) if l["Cle"] in taux else None
        # Chaque famille a sa consommation : son ajustement suit son propre S/P, pas celui de la police
        retenu = taux_tranche(tranche) if saisi is None else saisi
        # Majoration ou réduction sur la prime HT de l'année (prime de base + ajustement ou surprime), jamais sur la prime de base, au franc
        # comme les classeurs d'OREOLE (-103 912, et non -103 912,20)
        montant = _arrondi(l["Prime"] * retenu)
        sante = _arrondi((_arrondi(l["Prime"] + montant) + l["Accessoire"]) * (UN + l["TauxTaxe"] / CENT))
        l.update({"PrimeTtcSante": _arrondi((_arrondi(l["Prime"]) + l["Accessoire"]) * (UN + l["TauxTaxe"] / CENT)),
                  "SP": sp, "Tranche": tranche, "TauxClause": taux_tranche(tranche), "TauxSaisi": saisi, "TauxCommercial": retenu, "Montant": montant,
                  "PrimeSuivante": l["Prime"] + montant, "PrimeSanteSuivante": sante, "TotalSuivant": sante + l["IA"] + l["RC"],
                  "Observations": observations(l, regles)})
    mesure = tranche_contrat["Libelle"] if tranche_contrat and tranche_contrat["Taux"] is None else None
    etat["Totaux"] = {
        "Familles": len(etat["Lignes"]), "Beneficiaires": sum(l["Beneficiaires"] or 0 for l in etat["Lignes"]), "PrimeBase": somme("PrimeBase"),
        "Majoration": somme("Majoration"), "Prime": somme("Prime"), "PrimeSante": somme("PrimeSante"), "PrimeTtcSante": somme("PrimeTtcSante"),
        "PrimeSantePeriode": periode,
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
                        AND COALESCE(r.idcontratannulation, 0) = 0 AND r.dateeffet::date BETWEEN c.dateeffet::date AND %(arrete)s)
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
           p.date_naissance, COALESCE(to_jsonb(p) ->> 'sexe', '') AS sexe, p.college,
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


def _emissions(cursor, pol, arrete):
    """Primes nettes du renouvellement et de ses avenants, chacune avec les familles de son devis (repartir_emissions) ; vide pour une
    affaire nouvelle ou sans avenant."""
    contrats = (pol["periode"] or {}).get("Contrats") or []
    if pol["codeavenant"] == "AFN" or len(contrats) < 2:
        return []
    emis = {c["idcontrat"]: c for c in _lignes(cursor, "SELECT idcontrat, iddevis, primenette FROM stdcontrat WHERE idcontrat = ANY(%s)", [contrats])}
    groupes = defaultdict(lambda: defaultdict(list))
    for p in _lignes(cursor, SQL_PERSONNES, {"devis": [c["iddevis"] for c in emis.values()], "arrete": arrete}):
        groupes[p["iddevis"]][p["idadherent"]].append(p)
    return [{"PrimeNette": emis[i]["primenette"],
             "Familles": [{"Identites": identites_famille(membres), "PrimeBase": membres[0]["primebase"]} for membres in groupes[emis[i]["iddevis"]].values()]}
            for i in contrats if i in emis]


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
        pol["emissions"] = _emissions(cursor, pol, arrete)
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
        identites, a_verifier = familles_reconnues(cursor, prestations, arrete)
    etats, sans_etat = construire(polices, familles, _tarifs(polices), prestations, arrete, identites)
    return arrete, debut, etats, non_rattachees(sans_etat), releves_par_mois(prestations), a_verifier


def statistiques(params):
    arrete, debut, etats, sans_contrat, releves, a_verifier = calculer(params)
    tranches, regles = clause_en_vigueur(), regles_en_vigueur()
    for e in etats:
        appliquer(e, tranches, regles=regles)
    return _json({"Arrete": arrete, "Du": debut, "Releves": releves, "RelevesApres": releves_apres(arrete), "Clause": tranches, "Regles": regles,
                  "Natures": [{"Code": n, "Libelle": NATURES[n]} for n in ORDRE_NATURES], "Etats": etats, "NonRattachees": sans_contrat,
                  "Rapprochement": rapprochement(releves, etats, sans_contrat), "PersonnesAVerifier": a_verifier})


def seuil_majoration(tranches):
    """S/P dès lequel la clause majore la prime (« de 71 à 80 % | 15 % de majoration » : 0,71), seuil « À surveiller » du suivi des
    consommations ; 1 si la clause ne majore jamais. Remplace le 2026-12-11 le seuil de perte du tiers payant (50 %), règle retirée."""
    debuts = [t["Min"] for t in tranches if t["Min"] is not None and (t["Taux"] is None or t["Taux"] > 0)]
    return Decimal(min(debuts)) / CENT if debuts else UN


def sinistralite(arrete=None):
    """S/P des contrats MINENE à l'arrêté, au calcul de la statistique (clause d'ajustement des conditions particulières), pour le suivi
    des consommations (sante.consommations_minene) : arrêté par défaut = dernière clôture des relevés, sans la limite du 30 septembre
    (surveillance du portefeuille en cours de contrat). Renvoie (arrêté, états appliqués, seuil de majoration de la clause)."""
    with connection.cursor() as cursor:
        if arrete is None:
            cursor.execute("SELECT MAX(date_cloture) FROM lephare_sante_prestation WHERE garant = %s", [GARANT_MINENE])
            arrete = (cursor.fetchone() or [None])[0] or dt.date.today()
        polices, familles, prestations, _debut = _charger(cursor, arrete)
        identites, _a_verifier = familles_reconnues(cursor, prestations, arrete)
    etats, _sans_etat = construire(polices, familles, _tarifs(polices), prestations, arrete, identites)
    tranches, regles = clause_en_vigueur(), regles_en_vigueur()
    for e in etats:
        appliquer(e, tranches, regles=regles)
    return arrete, etats, seuil_majoration(tranches)


def rapprochement(releves, etats, sans_contrat):
    """Dépenses des relevés de la période = dépenses des états (S, familles absentes du contrat comprises) + soins antérieurs à l'entrée
    des familles + dépenses sans contrat MINENE en vigueur : rien ne se perd entre les fichiers importés et la statistique."""
    r = {"Prestations": sum(x["Prestations"] for x in releves), "Depenses": sum((x["Depenses"] for x in releves), ZERO),
         "Etats": sum((e["Totaux"]["Depenses"] for e in etats), ZERO), "Anterieures": sum((e["Totaux"]["Anterieures"] for e in etats), ZERO),
         "SansContrat": sum((x["Depenses"] for x in sans_contrat), ZERO)}
    r["Ecart"] = r["Depenses"] - r["Etats"] - r["Anterieures"] - r["SansContrat"]
    return r


# ------------------------------------------------------------------ export Excel au format final d'OREOLE (modèle SOAC)
def _resultats_ligne(l):
    """Résultats des formules d'une ligne de famille, calculés comme elles (fichier lu sans recalcul : mode protégé, aperçus)."""
    prime = _decimal(l["Prime"])
    periode = prime / DOUZE * _decimal(l["Mois"])
    sp = _decimal(l["Depenses"]) / periode if periode > 0 else ZERO
    montant = _arrondi(prime * _decimal(l["TauxCommercial"]))
    suivante = prime + montant
    taxe = UN + _decimal(l["TauxTaxe"]) / CENT
    return {"prime": prime, "ttc_an": _arrondi((_arrondi(prime) + _decimal(l["Accessoire"])) * taxe), "periode": periode, "sp": sp,
            "montant": montant, "suivante": suivante, "ttc": _arrondi((_arrondi(suivante) + _decimal(l["Accessoire"])) * taxe)}


def _formule_ttc(colonne, r, l):
    taxe = UN + _decimal(l["TauxTaxe"]) / CENT
    return f"=ROUND((ROUND({colonne}{r},0)+{_nombre_formule(l['Accessoire'])})*{_nombre_formule(taxe)},0)"


# Modèle de sortie retenu (2026-12-11, après le SOAC du même jour) : classeur d'OREOLE « STATISTIQUES MINENE SANTE AU 31-10-2026 SOCIETE DE
# PETROLE ET DERIVES », colonnes A à P, une ligne par famille puis le total. Prime HT de l'année = prime de base + ajustement ou surprime ;
# L = formule de la clause sur le S/P de la famille (formule_clause) ; M = taux à titre commercial saisi (0 % sans saisie, comme le
# modèle) ; N = majoration ou réduction sur la prime HT (règle de l'utilisateur du 2026-12-11), au franc, au taux de L, ou de M s'il est saisi ; O et
# P = primes HT et TTC santé de l'exercice suivant. Ni bloc de période, ni IA, RC, total MINENE, ni observations (restés à l'écran). Même
# feuille pour un particulier (titre « / » au lieu de « P/C »).
HAUTEUR_ENTETE, HAUTEUR_LIGNE, HAUTEUR_TOTAL = 107.25, 51, 55.5
SOMMES = (5, 6, 7, 8, 9, 10, 14, 15, 16)  # colonnes totalisées : E à J, N à P
VERTES = (2, 15, 16)  # ASSURES et primes de l'exercice suivant, sur fond vert


def _colonnes(an, au):
    return [("N°", 6, None), ("ASSURES", 36, None), ("NBRE BENE", 9, None), ("OPTION", 13, None), ("PRIME DE BASE", 14, None),
            ("AJUSTEMENT OU SURPRIME", 13, None), (f"PRIME HT SANTE {an}", 13, None), (f"PRIME TTC SANTE {an}", 13, None),
            (f"PRIME SANTE AU {au}", 15, None), (f"DEPENSES AU {au}", 13, "depenses"), (f"S/P AU {au}", 11, "sp"),
            ("TAUX D'AJUSTEMENT PROVISOIRE A APPLIQUER", 15, "bareme"),
            ("TAUX D'AJUSTEMENT PROVISOIRE APPLIQUER A TITRE COMMERCIAL", 17, "commercial"), ("MONTANT DE LA MAJORATION / REDUCTION", 15, None),
            (f"PRIME HT SANTE {an + 1}", 14, "assure"), (f"PRIME SANTE TTC {an + 1}", 15, "assure")]


def _ligne_vide(ws, r, valeurs):
    """Ligne sans prime (famille du gestionnaire absente du contrat, état sans famille) : valeurs {colonne: valeur}, le reste vide."""
    for colonne in range(1, 17):
        _ecrire(ws, r, colonne, valeurs.get(colonne), MONTANT if colonne >= 5 else None, "assure" if colonne in VERTES else None)


def _ligne_famille(ws, r, n, l, tranches, resultats):
    x = _resultats_ligne(l)
    provisoire = taux_provisoire(l["Tranche"])
    commercial = ZERO if l["TauxSaisi"] is None else l["TauxSaisi"]
    # N : taux de la tranche de la famille (L), sauf taux à titre commercial saisi ou résiliation (M)
    retenu = "L" if l["TauxSaisi"] is None and not isinstance(provisoire, str) else "M"
    _ecrire(ws, r, 1, n)
    _ecrire(ws, r, 2, l["Assure"], fond="assure")
    _ecrire(ws, r, 3, l["Beneficiaires"])
    _ecrire(ws, r, 4, l["Option"] or None)
    _ecrire(ws, r, 5, l["PrimeBase"], MONTANT)
    _ecrire(ws, r, 6, l["Majoration"], MONTANT)
    _ecrire_formule(resultats, ws, r, 7, f"=E{r}+F{r}", x["prime"], MONTANT)
    _ecrire_formule(resultats, ws, r, 8, _formule_ttc("G", r, l), x["ttc_an"], MONTANT)
    _ecrire_formule(resultats, ws, r, 9, f"=G{r}/12*{_nombre_formule(l['Mois'])}", x["periode"], MONTANT)
    _ecrire(ws, r, 10, l["Depenses"], MONTANT)
    _ecrire_formule(resultats, ws, r, 11, f"=IF(I{r}>0,J{r}/I{r},0)", x["sp"], POURCENT)
    _ecrire_formule(resultats, ws, r, 12, formule_clause(f"K{r}", tranches), provisoire, _taux_format(None if isinstance(provisoire, str) else provisoire))
    _ecrire(ws, r, 13, commercial, _taux_format(commercial))
    _ecrire_formule(resultats, ws, r, 14, f"=ROUND(G{r}*{retenu}{r},0)", x["montant"], MONTANT)
    _ecrire_formule(resultats, ws, r, 15, f"=G{r}+N{r}", x["suivante"], MONTANT, fond="assure")
    _ecrire_formule(resultats, ws, r, 16, _formule_ttc("O", r, l), x["ttc"], MONTANT, fond="assure")
    return {5: l["PrimeBase"], 6: l["Majoration"], 7: x["prime"], 8: x["ttc_an"], 9: x["periode"], 14: x["montant"], 15: x["suivante"],
            16: x["ttc"]}


def _feuille(ws, etat, arrete, tranches, resultats=None):
    """Feuille d'un souscripteur au format final : familles du gestionnaire absentes du contrat avec leurs seules dépenses (entreprise),
    écartées pour un particulier."""
    societe = etat["Nature"] != PARTICULIER
    an = etat["Debut"].year if etat["Debut"] else arrete.year
    au = f"{arrete:%d/%m/%Y}"
    colonnes = _colonnes(an, au)
    _mise_en_page(ws, colonnes, f"ETAT DETAILLE DES CONSOMMATIONS AU {au} {'P/C' if societe else '/'} {etat['Nom']}", len(colonnes))
    ws.row_dimensions[3].height = HAUTEUR_ENTETE
    premiere = 4
    lignes = [l for l in etat["Lignes"] if societe or not l["HorsContrat"]]
    somme = defaultdict(lambda: ZERO)  # résultats des totaux (SUM) par colonne
    for n, l in enumerate(lignes or [None], 1):
        r = premiere + n - 1
        ws.row_dimensions[r].height = HAUTEUR_LIGNE
        if l is None:
            _ligne_vide(ws, r, {})
            continue
        somme[3] += _decimal(l["Beneficiaires"])
        somme[10] += _decimal(l["Depenses"])
        if l["HorsContrat"]:
            _ligne_vide(ws, r, {1: n, 2: l["Assure"], 3: l["Beneficiaires"], 10: l["Depenses"]})
            continue
        for colonne, valeur in _ligne_famille(ws, r, n, l, tranches, resultats).items():
            somme[colonne] += _decimal(valeur)
    total = premiere + max(len(lignes), 1)
    derniere = total - 1
    ws.row_dimensions[total].height = HAUTEUR_TOTAL
    _fusionner(ws, total, 1, total, 2, "TOTAL")
    _ecrire_formule(resultats, ws, total, 3, f"=SUM(C{premiere}:C{derniere})", somme[3])
    for colonne in (4, 12, 13):
        _ecrire(ws, total, colonne, None)
    for colonne in SOMMES:
        lettre = get_column_letter(colonne)
        _ecrire_formule(resultats, ws, total, colonne, f"=SUM({lettre}{premiere}:{lettre}{derniere})", somme[colonne], MONTANT)
    sp_total = somme[10] / somme[9] if somme[9] > 0 else ZERO
    _ecrire_formule(resultats, ws, total, 11, f"=IF(I{total}>0,J{total}/I{total},0)", sp_total, POURCENT)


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
    arrete, _debut, etats, _sans_contrat, _releves, _a_verifier = calculer(donnees)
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
        _feuille(ws, e, arrete, tranches, resultats)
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
