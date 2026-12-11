"""
Consommations MINENE Santé (demande du 2026-11-19 : « comme en Oreole Santé, en MINENE Santé il y a un fichier de consommation à importer ;
le système doit faire les différentes statistiques avec plus de détail »).

Le gestionnaire (MCI) remet le détail des sinistres MINENE en états personnalisés (feuille ETATS PERSONNALISES, garant OREOLEMINENE) :
une ligne par prestation, tiers payant (TP) ou remboursement direct (RD), avec le type d'affection. L'import est celui des consommations
(sante/consommations.py, format reconnu à la colonne NPrestations). Ici, l'analyse des prestations MINENE :
- indicateurs, mois, mode de prise en charge (TP / RD), familles de prestations, types d'affection, profil (statut, sexe, âge) ;
- familles (assuré principal), rattachées aux contrats MINENE de LE PHARE et taux de sinistralité calculés comme la statistique
  (sante.consommations_statistiques_minene, clause d'ajustement des conditions particulières, demande du 2026-12-09 : « revoir la
  cohérence du mode de calcul ») : rattachement par la famille du gestionnaire ou par le nom ; P = prime nette émise de la police
  (contrat et avenants, sans taxes ni frais) répartie sur ses familles ; exercice civil de l'arrêté, comme la CP (2026-12-10) : prime
  acquise = P x mois couverts depuis le 1er janvier ou l'entrée de la famille / 12 ; S = dépenses des relevés clôturés du 1er janvier à
  l'arrêté (soins depuis l'entrée de la famille dans la police) ; taux = S / prime
  acquise (rythme prolongé sur 12 mois) ; arrêté = fin de la période demandée, sinon dernière clôture des relevés ; « À surveiller » dès
  que la clause d'ajustement majore la prime (71 %, S/P arrondi à l'unité comme la clause ; auparavant 50 %, seuil de perte du tiers
  payant, règle retirée le 2026-12-11), « Prime dépassée » à 100 % ;
- portefeuille MINENE de LE PHARE (familles des contrats en vigueur à l'arrêté) : primes acquises face aux dépenses, par formule ;
- centres exécutants et communes, médecins, actes, délais des soins à la clôture ;
- anomalies : règles F01 à F10 des consommations (detecter_fraude) sur les seules prestations MINENE.

- entreprises (souscripteur du relevé, demande du 2026-11-20 : « affichage par entreprise et détail de sa consommation ») : consommation,
  souscripteurs LE PHARE rattachés (par leurs familles ou par le nom), primes acquises et S/P de leurs contrats (celui de la
  statistique) ; avec ?entreprise= ou ?police=, toute l'analyse porte sur la sélection (ses contrats LE PHARE compris).

GET /api/consommations/minene/?du&au&police&entreprise : rien n'est écrit (droit consommations.view par la garde).
"""

import re
import unicodedata
from collections import Counter, defaultdict
from decimal import ROUND_HALF_UP, Decimal
from statistics import median

from django.db import connection
from rest_framework import permissions, status
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.response import Response

from autorisations.rbac import a_le_droit
from production.renouvellement import AUTHENTIFICATION, _lignes

from .consommations import ErreurConsommation, colonnes_detail, detecter_fraude, lire_date

GARANT_MINENE = "OREOLEMINENE"
ZERO = Decimal("0")
TYPES = {"TP": "Tiers payant", "RD": "Remboursement direct", "HO": "Hospitalisation"}
STATUTS = {"A": "Assuré", "C": "Conjoint(e)", "E": "Enfant"}
SEXES = {"F": "Femmes", "M": "Hommes"}
TRANCHES = [(0, 5, "0 à 5 ans"), (6, 17, "6 à 17 ans"), (18, 35, "18 à 35 ans"), (36, 55, "36 à 55 ans"), (56, 200, "56 ans et plus")]
SEUIL_SURVEILLANCE, SEUIL_DEPASSEMENT = Decimal("0.71"), Decimal("1")
TOP = 12


def _n(v):
    return float(v) if v is not None else 0.0


def _iso(v):
    return v.isoformat() if hasattr(v, "isoformat") else v


def _age(naissance, jour):
    if not naissance or not jour:
        return None
    return jour.year - naissance.year - ((jour.month, jour.day) < (naissance.month, naissance.day))


def _tranche(age):
    if age is None:
        return "Âge inconnu"
    return next((t for debut, fin, t in TRANCHES if debut <= age <= fin), "Âge inconnu")


def _cumul():
    return {"Prestations": 0, "Reclame": ZERO, "Rembourse": ZERO, "Beneficiaires": set(), "Familles": set()}


def _ajouter(cumul, p):
    cumul["Prestations"] += 1
    cumul["Reclame"] += p["mt_reclame"] or ZERO
    cumul["Rembourse"] += p["mt_rembourse"] or ZERO
    cumul["Beneficiaires"].add(p["matricule_beneficiaire"])
    cumul["Familles"].add(p["matricule_assure"])


def _sortie(cle, libelle, cumul, total_rembourse, **autres):
    rembourse = cumul["Rembourse"]
    return {
        "Code": cle, "Libelle": libelle, "Prestations": cumul["Prestations"], "Beneficiaires": len(cumul["Beneficiaires"]),
        "Familles": len(cumul["Familles"]), "Reclame": _n(cumul["Reclame"]), "Rembourse": _n(rembourse),
        "Part": _n(rembourse / total_rembourse) if total_rembourse else 0.0,
        "CoutMoyen": _n(rembourse / cumul["Prestations"]) if cumul["Prestations"] else 0.0, **autres,
    }


def _repartition(prestations, cle, libelle=lambda c: c or "Non renseigné", total=ZERO, limite=None):
    groupes = defaultdict(_cumul)
    for p in prestations:
        _ajouter(groupes[cle(p)], p)
    lignes = [_sortie(c, libelle(c), g, total) for c, g in groupes.items()]
    lignes.sort(key=lambda l: (-l["Rembourse"], str(l["Libelle"])))
    return lignes[:limite] if limite else lignes


def _situation(taux, seuil=SEUIL_SURVEILLANCE, contrat=None):
    """Situation face aux primes acquises : majoration de la clause (S/P arrondi à l'unité, comme ses tranches), prime dépassée ; contrat
    sans prime acquise à l'arrêté (famille entrée après) : normale."""
    if taux is None:
        return "NORMALE" if contrat else "SANS_CONTRAT"
    if taux >= SEUIL_DEPASSEMENT:
        return "DEPASSEE"
    if (Decimal(taux) * 100).quantize(Decimal(1), ROUND_HALF_UP) >= Decimal(seuil) * 100:
        return "A_SURVEILLER"
    return "NORMALE"


def famille_du_matricule(matricule):
    """Matricule de famille du gestionnaire : celui du membre sans ses deux derniers chiffres (1571000402 -> 15710004 = MatriculeA)."""
    return matricule // 100 if matricule and matricule >= 100 else None


def entreprise_de(p):
    """Entreprise de la prestation : souscripteur du relevé du gestionnaire (SOAC, SOCIETE DE PETROLE ET DERIVES…), à défaut le nom de sa police."""
    return (p.get("souscripteur") or p.get("police") or "").strip() or "Non renseignée"


def index_contrats(etats):
    """Lignes des états de la statistique MINENE par famille du gestionnaire : code de la famille et familles du relevé que la
    statistique lui a rattachées (par le nom compris) ; les familles du contrat avant les familles absentes du contrat."""
    index = {}
    for hors_contrat in (False, True):
        for e in etats:
            for l in e["Lignes"]:
                if l["HorsContrat"] == hors_contrat:
                    for code in [l["Code"], *l.get("CodesReleve", [])]:
                        if code:
                            index.setdefault(code, (e, l))
    return index


def contrat_de(index, p):
    """(état, ligne) de la statistique pour une prestation : par sa famille du gestionnaire, sinon par celle de son bénéficiaire."""
    return index.get(p["matricule_assure"]) or index.get(famille_du_matricule(p["matricule_beneficiaire"]))


def etats_rattaches(prestations, etats, entreprise=""):
    """États (souscripteurs LE PHARE) d'une sélection de prestations : ceux de leurs familles, et ceux au nom de l'entreprise."""
    index = index_contrats(etats)
    cles = {c[0]["Cle"] for c in (contrat_de(index, p) for p in prestations) if c}
    if entreprise:
        cles |= polices_par_nom(entreprise, {e["Cle"]: e["Nom"] for e in etats})
    return [e for e in etats if e["Cle"] in cles]


def cle_nom(texte, parentheses=True):
    """Nom comparable : majuscules sans accents ni ponctuation ; sans la précision entre parenthèses si parentheses est faux."""
    t = unicodedata.normalize("NFKD", str(texte or "")).encode("ascii", "ignore").decode().upper()
    if not parentheses:
        t = re.sub(r"\(.*?\)", " ", t)
    return " ".join(re.sub(r"[^A-Z0-9]+", " ", t).split())


def polices_par_nom(entreprise, souscripteurs):
    """Clés ({clé: souscripteur}, polices ou états MINENE de LE PHARE) dont le souscripteur porte le nom de l'entreprise du relevé, avec
    ou sans la précision entre parenthèses (« SOAC ( SYSTEM OUEST AFRICAIN D'ACCREDITATION ) » = « SOAC ») : rattachement de l'entreprise
    quand les matricules du gestionnaire manquent aux fiches des membres."""
    cles = {cle_nom(entreprise), cle_nom(entreprise, False)} - {""}
    return {police for police, nom in (souscripteurs or {}).items() if cles & {cle_nom(nom), cle_nom(nom, False)}}


def _principal(montants):
    """Clé du plus gros montant d'un cumul ({clé: montant}), vide s'il n'y en a pas."""
    return max(montants.items(), key=lambda kv: kv[1])[0] if montants else ""


def _contrats(etats):
    """Primes acquises et dépenses (S) des contrats d'une liste d'états de la statistique, familles du contrat."""
    lignes = [l for e in etats for l in e["Lignes"] if not l["HorsContrat"]]
    acquises = sum((e["Totaux"]["PrimeSantePeriode"] for e in etats), ZERO)
    depenses = sum((e["Totaux"]["Depenses"] for e in etats), ZERO)
    return lignes, acquises, depenses


def _par_entreprise(prestations, index, etats, familles, mois, total, seuil=SEUIL_SURVEILLANCE):
    """Consommation de chaque entreprise (souscripteur du relevé) : prestations, modes de prise en charge, premier poste et première
    affection, série mensuelle ; souscripteurs LE PHARE rattachés (par les familles, ou par le nom), primes acquises et dépenses de leurs
    contrats, S/P de la statistique et familles à surveiller."""
    groupes = defaultdict(_cumul)
    infos = defaultdict(lambda: {"Npol": set(), "Etats": set(), "Modes": defaultdict(lambda: ZERO),
                                 "Postes": defaultdict(lambda: ZERO), "Affections": defaultdict(lambda: ZERO), "Mois": defaultdict(lambda: ZERO)})
    noms_etats = {e["Cle"]: e["Nom"] for e in etats}
    for p in prestations:
        cle = entreprise_de(p)
        montant = p["mt_rembourse"] or ZERO
        _ajouter(groupes[cle], p)
        info = infos[cle]
        if p.get("npol"):
            info["Npol"].add(str(p["npol"]))
        cible = contrat_de(index, p)
        if cible:
            info["Etats"].add(cible[0]["Cle"])
        info["Modes"][(p.get("type") or "").upper()] += montant
        info["Postes"][p.get("famille") or "Non renseigné"] += montant
        if p.get("type_affection"):
            info["Affections"][p["type_affection"]] += montant
        if p.get("date_soins_retenue"):
            info["Mois"][p["date_soins_retenue"].strftime("%Y-%m")] += montant
    surveillees = Counter(f["Entreprise"] for f in familles if f["Situation"] in ("DEPASSEE", "A_SURVEILLER"))
    lignes = []
    for cle, g in groupes.items():
        info = infos[cle]
        info["Etats"] |= polices_par_nom(cle, noms_etats)
        retenus = [e for e in etats if e["Cle"] in info["Etats"]]
        lignes_contrat, acquises, depenses = _contrats(retenus)
        taux = depenses / acquises if acquises else None
        lignes.append(_sortie(
            cle, cle, g, total,
            PolicesGestionnaire=sorted(info["Npol"]), PolicesLePhare=sorted({p["Police"] for e in retenus for p in e["Polices"]}),
            CoutMoyenBeneficiaire=_n(g["Rembourse"] / len(g["Beneficiaires"])) if g["Beneficiaires"] else 0.0,
            TiersPayant=_n(info["Modes"].get("TP", ZERO)), RemboursementDirect=_n(info["Modes"].get("RD", ZERO)),
            PremierPoste=_principal(info["Postes"]), PremiereAffection=_principal(info["Affections"]),
            Serie=[_n(info["Mois"].get(m, ZERO)) for m in mois],
            FamillesPortefeuille=len(lignes_contrat), PersonnesPortefeuille=sum(l["Beneficiaires"] or 0 for l in lignes_contrat),
            PrimesAcquises=_n(acquises) if acquises else None, RembourseRattache=_n(depenses) if retenus else 0.0,
            Taux=_n(taux) if taux is not None else None, Situation=_situation(taux, seuil, bool(retenus)),
            FamillesSurveillees=surveillees.get(cle, 0),
        ))
    lignes.sort(key=lambda l: (-l["Rembourse"], l["Libelle"]))
    return lignes


def analyser(prestations, etats, mois_couverts=None, seuil=SEUIL_SURVEILLANCE):
    """
    Analyse pure des prestations MINENE.
    prestations : lignes de lephare_sante_prestation (date_soins_retenue, montants, matricules, famille, type, type_affection, sexe...) ;
    etats : états de la statistique MINENE à l'arrêté, appliqués (consommations_statistiques_minene.sinistralite) : souscripteurs LE PHARE,
      lignes par famille (Code et CodesReleve du gestionnaire, Police, Option, Prime, PrimeSantePeriode, Depenses, SP, Beneficiaires),
      totaux ; ils portent les primes, les dépenses et les taux (portefeuille de l'analyse) ;
    mois_couverts : nombre de mois de la période analysée, affiché (défaut : mois distincts des soins) ;
    seuil : S/P dès lequel la clause d'ajustement majore la prime (« À surveiller »).
    """
    index = index_contrats(etats)

    total_reclame = sum((p["mt_reclame"] or ZERO for p in prestations), ZERO)
    total = sum((p["mt_rembourse"] or ZERO for p in prestations), ZERO)
    exclusions = sum((p.get("exclusion") or ZERO for p in prestations), ZERO)
    depassements = sum((p.get("depassement") or ZERO for p in prestations), ZERO)
    mois = sorted({p["date_soins_retenue"].strftime("%Y-%m") for p in prestations if p.get("date_soins_retenue")})
    nb_mois = max(1, mois_couverts or len(mois))
    beneficiaires = {p["matricule_beneficiaire"] for p in prestations}
    familles_conso = {p["matricule_assure"] for p in prestations}

    # Mois
    par_mois = defaultdict(_cumul)
    for p in prestations:
        if p.get("date_soins_retenue"):
            _ajouter(par_mois[p["date_soins_retenue"].strftime("%Y-%m")], p)
    serie = [_sortie(m, m, par_mois[m], total) for m in mois]

    # Profil
    def sexe(p):
        return (p.get("sexe") or p.get("genre") or "").strip().upper()[:1]

    profil_age = defaultdict(lambda: {"F": ZERO, "M": ZERO, "Beneficiaires": set()})
    for p in prestations:
        tranche = _tranche(_age(p.get("date_naissance"), p.get("date_soins_retenue")))
        profil_age[tranche][sexe(p) if sexe(p) in ("F", "M") else "F"] += p["mt_rembourse"] or ZERO
        profil_age[tranche]["Beneficiaires"].add(p["matricule_beneficiaire"])
    ordre = [t for _d, _f, t in TRANCHES] + ["Âge inconnu"]
    pyramide = [{"Tranche": t, "Femmes": _n(profil_age[t]["F"]), "Hommes": _n(profil_age[t]["M"]),
                 "Beneficiaires": len(profil_age[t]["Beneficiaires"])} for t in ordre if t in profil_age]

    # Familles (assuré principal du relevé) et leur contrat LE PHARE : S/P de la famille dans la statistique
    par_famille = defaultdict(_cumul)
    noms, polices_mci, entreprises, cibles = {}, {}, {}, {}
    for p in prestations:
        _ajouter(par_famille[p["matricule_assure"]], p)
        noms.setdefault(p["matricule_assure"], p.get("assure") or p.get("souscripteur") or "")
        polices_mci.setdefault(p["matricule_assure"], p.get("police") or "")
        entreprises.setdefault(p["matricule_assure"], entreprise_de(p))
        if not cibles.get(p["matricule_assure"]):
            cibles[p["matricule_assure"]] = contrat_de(index, p)
    familles = []
    for matricule, g in par_famille.items():
        _e, l = cibles.get(matricule) or (None, None)
        contrat = l if l and not l["HorsContrat"] else None
        taux = contrat["SP"] if contrat else None
        familles.append(_sortie(
            matricule, noms.get(matricule) or str(matricule), g, total,
            PoliceGestionnaire=polices_mci.get(matricule, ""), Entreprise=entreprises.get(matricule, ""),
            PoliceLePhare=contrat["Police"] if contrat else "", Formule=contrat["Option"] if contrat else "",
            PrimeNette=_n(contrat["Prime"]) if contrat else None, PrimeAcquise=_n(contrat["PrimeSantePeriode"]) if contrat else None,
            DepensesContrat=_n(contrat["Depenses"]) if contrat else None, Taux=_n(taux) if taux is not None else None,
            Projection=_n(taux) if taux is not None else None, Situation=_situation(taux, seuil, contrat),
        ))
    familles.sort(key=lambda l: (-l["Rembourse"], l["Libelle"]))

    # Portefeuille MINENE de LE PHARE : familles des contrats à l'arrêté, primes acquises et dépenses de la statistique, par formule
    lignes_contrat, primes_acquises, rembourse_lie = _contrats(etats)
    par_formule = defaultdict(lambda: {"Familles": 0, "Personnes": 0, "Primes": ZERO, "Acquises": ZERO, "Rembourse": ZERO, "Consommatrices": 0})
    for l in lignes_contrat:
        x = par_formule[l["Option"] or "Formule inconnue"]
        x["Familles"] += 1
        x["Personnes"] += l["Beneficiaires"] or 0
        x["Primes"] += l["Prime"]
        x["Acquises"] += l["PrimeSantePeriode"]
        x["Rembourse"] += l["Depenses"]
        x["Consommatrices"] += 1 if l["Depenses"] else 0
    formules = []
    for nom, x in sorted(par_formule.items(), key=lambda kv: -kv[1]["Primes"]):
        formules.append({
            "Formule": nom, "Familles": x["Familles"], "Personnes": x["Personnes"], "Consommatrices": x["Consommatrices"],
            "PrimesAnnuelles": _n(x["Primes"]), "PrimesAcquises": _n(x["Acquises"]), "Rembourse": _n(x["Rembourse"]),
            "Taux": _n(x["Rembourse"] / x["Acquises"]) if x["Acquises"] else None,
            "CoutMoyenFamille": _n(x["Rembourse"] / x["Familles"]) if x["Familles"] else 0.0,
        })
    primes_annuelles = sum((l["Prime"] for l in lignes_contrat), ZERO)
    personnes_portefeuille = sum(l["Beneficiaires"] or 0 for l in lignes_contrat)

    # Prestataires et actes
    centres = defaultdict(_cumul)
    localites_centres = {}
    for p in prestations:
        cle = p.get("centre_executant") or "Non renseigné"
        _ajouter(centres[cle], p)
        localites_centres.setdefault(cle, p.get("localite_centre") or "")
    liste_centres = sorted((_sortie(c, c, g, total, Localite=localites_centres.get(c, "")) for c, g in centres.items()),
                           key=lambda l: -l["Rembourse"])
    actes = defaultdict(_cumul)
    libelles_actes = {}
    for p in prestations:
        cle = p.get("code_acte") or p.get("acte") or "Non renseigné"
        _ajouter(actes[cle], p)
        libelles_actes.setdefault(cle, p.get("acte") or cle)
    liste_actes = sorted((_sortie(c, libelles_actes[c], g, total) for c, g in actes.items()), key=lambda l: (-l["Rembourse"], -l["Prestations"]))
    delais = [(p["date_cloture"] - p["date_soins_retenue"]).days for p in prestations
              if p.get("date_cloture") and p.get("date_soins_retenue") and p["date_cloture"] >= p["date_soins_retenue"]]

    # Tableau croisé familles de prestations x mois (chaleur)
    croise = defaultdict(lambda: defaultdict(lambda: ZERO))
    for p in prestations:
        if p.get("date_soins_retenue"):
            croise[p.get("famille") or "Non renseigné"][p["date_soins_retenue"].strftime("%Y-%m")] += p["mt_rembourse"] or ZERO
    chaleur = [{"Libelle": fam, "Valeurs": [_n(v[m]) for m in mois], "Total": _n(sum(v.values(), ZERO))}
               for fam, v in sorted(croise.items(), key=lambda kv: -sum(kv[1].values(), ZERO))]

    # Entreprises (souscripteurs du relevé)
    liste_entreprises = _par_entreprise(prestations, index, etats, familles, mois, total, seuil)

    # Constats rédigés
    constats = []
    if len(liste_entreprises) > 1:
        e = liste_entreprises[0]
        constats.append(f"Première entreprise consommatrice : {e['Libelle']}, {round(e['Part'] * 100)} % des remboursements "
                        f"({len(liste_entreprises)} entreprises sur la période).")
    types = _repartition(prestations, lambda p: (p.get("type") or "").upper(), lambda c: TYPES.get(c, c or "Non renseigné"), total)
    affections = _repartition(prestations, lambda p: p.get("type_affection") or "", total=total)
    familles_prest = _repartition(prestations, lambda p: p.get("famille") or "", total=total)
    if familles_prest:
        f = familles_prest[0]
        constats.append(f"{f['Libelle'].capitalize()} : premier poste, {round(f['Part'] * 100)} % des remboursements.")
    if affections and affections[0]["Libelle"] != "Non renseigné":
        a = affections[0]
        constats.append(f"Affection la plus coûteuse : {a['Libelle']}, {round(a['Part'] * 100)} % des remboursements.")
    if total_reclame:
        constats.append(f"Prise en charge : {round(total / total_reclame * 100)} % des montants réclamés, le reste à la charge des assurés.")
    surveillees = [f for f in familles if f["Situation"] in ("DEPASSEE", "A_SURVEILLER")]
    if surveillees:
        constats.append(f"{len(surveillees)} famille(s) à au moins {round(seuil * 100)} % de leur prime acquise : majoration de la clause d'ajustement.")
    sans_contrat = [f for f in familles if f["Situation"] == "SANS_CONTRAT"]
    if sans_contrat:
        constats.append(f"{len(sans_contrat)} famille(s) du relevé absente(s) des contrats MINENE de LE PHARE en vigueur.")
    if familles:
        part_top = sum(f["Rembourse"] for f in familles[:max(1, len(familles) // 5)]) / _n(total) if total else 0
        constats.append(f"Les 20 % de familles les plus consommatrices pèsent {round(part_top * 100)} % des remboursements.")

    return {
        "Periode": {"Mois": mois, "NombreMois": nb_mois,
                    "Du": _iso(min((p["date_soins_retenue"] for p in prestations if p.get("date_soins_retenue")), default=None)),
                    "Au": _iso(max((p["date_soins_retenue"] for p in prestations if p.get("date_soins_retenue")), default=None))},
        "Indicateurs": {
            "Prestations": len(prestations), "Beneficiaires": len(beneficiaires), "Familles": len(familles_conso),
            "Reclame": _n(total_reclame), "Rembourse": _n(total), "PartAssures": _n(total_reclame - total), "Exclusions": _n(exclusions),
            "Depassements": _n(depassements), "TauxPriseEnCharge": _n(total / total_reclame) if total_reclame else None,
            "CoutMoyenPrestation": _n(total / len(prestations)) if prestations else 0.0,
            "CoutMoyenBeneficiaire": _n(total / len(beneficiaires)) if beneficiaires else 0.0,
            "FamillesPortefeuille": len(lignes_contrat), "PersonnesPortefeuille": personnes_portefeuille,
            "PrimesAnnuelles": _n(primes_annuelles), "PrimesAcquises": _n(primes_acquises), "RembourseRattache": _n(rembourse_lie),
            "TauxConsommation": _n(rembourse_lie / primes_acquises) if primes_acquises else None,
            "TauxFrequence": _n(Decimal(len(beneficiaires)) / Decimal(personnes_portefeuille)) if personnes_portefeuille else None,
            "DelaiMedian": median(delais) if delais else None,
        },
        "ParMois": serie,
        "ParType": types,
        "ParFamillePrestation": familles_prest,
        "ParAffection": affections,
        "ParStatut": _repartition(prestations, lambda p: (p.get("statut") or "").upper(), lambda c: STATUTS.get(c, "Non renseigné"), total),
        "ParSexe": _repartition(prestations, sexe, lambda c: SEXES.get(c, "Non renseigné"), total),
        "Pyramide": pyramide,
        "Familles": familles,
        "Entreprises": liste_entreprises,
        "Formules": formules,
        "Centres": liste_centres[:TOP],
        "Localites": _repartition(prestations, lambda p: p.get("localite_centre") or "", total=total, limite=TOP),
        "Medecins": _repartition(prestations, lambda p: p.get("medecin") or "", total=total, limite=TOP),
        "Actes": liste_actes[:15],
        "Chaleur": {"Mois": mois, "Lignes": chaleur},
        "Constats": constats,
    }


# ------------------------------------------------------------------ base
SQL_ENTREPRISE = "COALESCE(NULLIF(TRIM(p.souscripteur), ''), NULLIF(TRIM(p.police), ''), 'Non renseignée')"


def _prestations(cursor, params):
    detail = colonnes_detail(cursor)
    condition, valeurs = ["p.garant = %s"], [GARANT_MINENE]
    for cle, op in (("du", ">="), ("au", "<=")):
        jour = lire_date(params.get(cle))
        if jour:
            condition.append(f"p.date_soins_retenue {op} %s")
            valeurs.append(jour)
    police = str(params.get("police") or "").strip()
    if police:
        condition.append("(p.police = %s OR p.npol::text = %s)")
        valeurs += [police, police]
    # Entreprise : souscripteur du relevé (entreprise_de), à défaut le nom de la police
    entreprise = str(params.get("entreprise") or "").strip()
    if entreprise:
        condition.append(f"{SQL_ENTREPRISE} = %s")
        valeurs.append(entreprise)
    lignes = _lignes(cursor, f"""
        SELECT p.*, e.genre, e.date_effet, e.actif AS actif_effectif, e.date_sortie, e.statut AS statut_effectif,
               (e.matricule_beneficiaire IS NOT NULL) AS dans_effectif, '' AS bareme
        FROM lephare_sante_prestation p
        LEFT JOIN lephare_sante_effectif e ON e.matricule_beneficiaire = p.matricule_beneficiaire AND e.garant = '{GARANT_MINENE}'
        WHERE {' AND '.join(condition)}
        ORDER BY p.date_soins_retenue, p.numero_prest""", valeurs)
    for p in lignes:
        for champ in ("type_affection", "code_affection", "code_acte", "sexe", "localite_centre"):
            if champ not in detail:
                p.setdefault(champ, None)
        # Sexe du relevé MINENE à défaut de l'effectif (règle F05 des anomalies)
        p["genre"] = (p.get("genre") or p.get("sexe") or "").strip()
    return lignes


def _anomalies(prestations):
    """Règles F01 à F10 des consommations sur les seules prestations MINENE : bénéficiaires signalés, par niveau, et règles déclenchées."""
    if not prestations:
        return {"Signales": 0, "Niveaux": {}, "Regles": [], "Beneficiaires": []}
    signaux, scores = detecter_fraude(prestations)
    regles = Counter(s["Regle"] for s in signaux)
    liste = sorted(scores.values(), key=lambda x: (-x["Score"], -x["Montant"]))
    return {
        "Signales": len(scores), "Niveaux": dict(Counter(x["Niveau"] for x in scores.values())),
        "Regles": [{"Regle": r, "Signaux": n} for r, n in regles.most_common()],
        "Beneficiaires": [{k: x.get(k) for k in ("MatriculeBeneficiaire", "Beneficiaire", "Police", "Score", "Niveau", "Montant", "Regles")}
                          for x in liste[:15]],
    }


def analyse(params):
    # Import différé : la statistique MINENE importe ce module (garant, noms, familles du gestionnaire)
    from .consommations_statistiques_minene import sinistralite

    with connection.cursor() as cursor:
        prestations = _prestations(cursor, params)
        polices = [l["police"] for l in _lignes(cursor, """SELECT DISTINCT police FROM lephare_sante_prestation WHERE garant = %s AND police <> ''
                                                          ORDER BY 1""", [GARANT_MINENE])]
        entreprises = [l["entreprise"] for l in _lignes(cursor, f"""SELECT DISTINCT {SQL_ENTREPRISE} AS entreprise FROM lephare_sante_prestation p
                                                                   WHERE p.garant = %s ORDER BY 1""", [GARANT_MINENE])]
        releves = _lignes(cursor, """SELECT r.idreleve, r.fichier, r.dateimport, r.cloture_du, r.cloture_au, r.lignes, r.nouvelles
                                     FROM lephare_sante_releve r WHERE r.garants LIKE %s ORDER BY r.idreleve DESC LIMIT 12""", [f"%{GARANT_MINENE}%"])
    du, au = lire_date(params.get("du")), lire_date(params.get("au"))
    mois = None
    if du and au and au >= du:
        mois = (au.year - du.year) * 12 + au.month - du.month + 1
    # Contrats MINENE de LE PHARE, primes et S/P de la statistique à l'arrêté : fin de la période demandée, sinon dernière clôture
    arrete, etats, seuil = sinistralite(au)
    entreprise = str(params.get("entreprise") or "").strip()
    fiche = None
    if entreprise or str(params.get("police") or "").strip():
        # Une entreprise ou une police du gestionnaire : les contrats de ses familles, ou souscrits au nom de l'entreprise
        etats = etats_rattaches(prestations, etats, entreprise)
    if entreprise:
        fiche = {"Nom": entreprise, "PolicesLePhare": sorted({p["Police"] for e in etats for p in e["Polices"]}),
                 "PolicesGestionnaire": sorted({str(p["npol"]) for p in prestations if p.get("npol")})}
    resultat = analyser(prestations, etats, mois, seuil)
    resultat["Arrete"] = _iso(arrete)
    resultat["Seuil"] = _n(seuil)
    resultat["Anomalies"] = _anomalies(prestations)
    resultat["Filtres"] = {"Polices": polices, "Entreprises": entreprises}
    resultat["Entreprise"] = fiche
    resultat["Releves"] = [{"Id": r["idreleve"], "Fichier": r["fichier"], "Date": _iso(r["dateimport"]), "ClotureDu": _iso(r["cloture_du"]),
                            "ClotureAu": _iso(r["cloture_au"]), "Lignes": r["lignes"], "Nouvelles": r["nouvelles"]} for r in releves]
    resultat["DetailDisponible"] = bool(prestations) and any(p.get("type_affection") for p in prestations)
    return resultat


@api_view(["GET"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
def vue_minene(request):
    try:
        resultat = analyse(request.query_params)
        # Comme la fiche famille : les anomalies (bénéficiaires, scores, niveaux) ne se lisent qu'avec le droit de la détection
        if not a_le_droit(request.user, "consommations.fraude"):
            resultat["Anomalies"] = None
        return Response(resultat)
    except ErreurConsommation as erreur:
        return Response({"error": str(erreur)}, status=status.HTTP_400_BAD_REQUEST)
