"""
RAFAS : valeurs par défaut d'une nouvelle convention et barèmes de prise en charge types, transcrits de l'annexe I de la convention RAFAS EXAT
AGRICULTURE 2024-2025 (reprise telle quelle par l'avenant n°1 2025-2026) : collège 1 (AM/O) et collège 2 (CADRE), taux de 80 %. Chaque collège
d'une convention garde sa copie du barème, modifiable à l'écran.

Une ligne de barème : Rubrique, Prestation, Taux (%), Plafond (F CFA), Observation, Garanti, Accord (entente préalable), Controle :
- OPTIQUE : plafond par bénéficiaire sur deux années civiles ;
- DENTAIRE : soins dentaires, plafond par bénéficiaire et par exercice (l'annexe ne précise pas l'unité : « Plafond 100 000 FCFA ») ;
- PROTHESE_DENTAIRE : prothèses dentaires, plafond par bénéficiaire et par exercice.

Les valeurs ci-dessous sont les valeurs d'origine des réglages rafas.* (Administration > Réglages par branche > Santé > Réglages RAFAS et
consommations santé, droit rafas.manage, demande du 2026-12-17) : les fonctions en minuscules lisent les réglages, avec ces valeurs à
défaut.
"""

from decimal import Decimal

from configuration_api.parametrage import decimal_parametre, entier_parametre, tableau_parametre, texte_parametre

from .rafas_lecture import normaliser

DEFAUTS_CONVENTION = {
    "gestionnaire": "VITALIS SANTE", "nature_risque": "SANTE : REGIME AUTOFINANCE", "taux_soins": 80, "taux_hospitalisation": 80,
    "territoire": "Côte d'Ivoire", "composition_famille": "Mr + Mme + 4 enfants", "enfants_max": 4, "age_adulte": 60, "age_enfant": 21,
    "age_etudiant": 25, "preavis_mois": 2, "delai_remboursement_mois": 3, "delai_contestation_jours": 30,
}
# Fonds : seuil d'alerte et montant d'un appel de fonds en francs (règle de l'utilisateur du 2026-12-09, migration production 0250) ;
# mois_provision et seuil_alerte_mois, l'ancienne règle en mois de dépenses, ne sont plus lus
SEUIL_ALERTE_FONDS = 15000000
MONTANT_APPEL_FONDS = 40000000
DEFAUTS_EXERCICE = {"taux_honoraires": 8.5, "taux_commission": 6.5, "mois_provision": 3, "seuil_alerte_mois": 1,
                    "seuil_alerte_montant": SEUIL_ALERTE_FONDS, "montant_appel": MONTANT_APPEL_FONDS}
# Seuil d'alerte et appel de fonds propres à une entreprise du groupe, à défaut de ceux de l'exercice (réponse de l'utilisateur du
# 2026-12-14 pour CLUB SAINT MICHEL, 7 familles et 2,5 M de cotisations par an : « met seuil à 1,5M »). Montant d'un appel repris des courriers
# d'OREOLE (consigne du 2026-12-18 : « regarde dans les courriers pour avoir le bon montant pour chaque entreprise ») : CLUB SAINT MICHEL
# 1 200 000 F (factures 01-RAF-KOT/APPRORAFAS-024 et 01-RAF-CSM/APPRORAFAS-025, situation de compte 2024) ; EXAT AGRICULTURE 40 000 000 F
# (appels 01 à 03-REM-MUC/APPRORAFAS-026), celui de l'exercice. Appel 0 = montant saisi à chaque appel de fonds. Un exercice peut fixer
# d'autres valeurs (montants_entites, migration production 0255) ; le réglage rafas.montants_entites remplace ce défaut (migration 0264).
MONTANTS_ENTITES = {"CLUB SAINT MICHEL": {"seuil": 1500000, "appel": 1200000}}
# Quota d'alerte automatique du barème : à partir du 15e bon de prise en charge, à partir de 200 000 F de frais pharmaceutiques
ALERTE_BONS = 15
ALERTE_PHARMACIE = 200000
# Analyse des dépenses : familles suivies au-delà de ce montant, proposé d'office
SEUIL_FAMILLE = 400000
PLAFONDS_FAMILLE = {"AM/O": 2500000, "CADRES": 5000000}
# Cotisation annuelle par famille (F CFA) de la convention RAFAS EXAT AGRICULTURE, tableau « COTISATION ANNUELLE PAR COLLEGE » repris par
# l'avenant n°1 : proposée d'office aux collèges d'une nouvelle convention selon leur entité et leur catégorie (demande du 2026-12-10 :
# « pour les montants des cotisations la convention donne déjà, certains champs peuvent être renseignés automatiquement »)
COTISATIONS_CONVENTION = {
    ("EXAT AGRICULTURE", "CADRES"): 701316, ("EXAT AGRICULTURE", "AM/O"): 224400,
    ("CLUB SAINT MICHEL", "CADRES"): 701316, ("CLUB SAINT MICHEL", "AM/O"): 303600,
}

TM = "Ticket modérateur 20 %"


def _ligne(rubrique, prestation, taux: "int | None" = 80, plafond=None, observation="", garanti=True, accord=False, controle=""):
    return {"Rubrique": rubrique, "Prestation": prestation, "Taux": taux, "Plafond": plafond, "Observation": observation,
            "Garanti": garanti, "Accord": accord, "Controle": controle}


def bareme_type(categorie):
    """Barème de l'annexe I pour un collège AM/O (collège 1) ou CADRES (collège 2)."""
    cadres = categorie == "CADRES"
    a, h, m, e = "Soins ambulatoires", "Frais d'hospitalisation", "Maternité et accouchement", "Extension de couverture"
    return [
        _ligne(a, "Consultations et visites : généraliste, spécialiste, professeur, urgence ou garde", observation=TM),
        _ligne(a, "Frais pharmaceutiques et produits", observation=TM),
        _ligne(a, "Kinésithérapie et rééducation", observation="Sur accord préalable, 20 séances au plus", accord=True),
        _ligne(a, "Prothèses orthopédiques, auditives et autres prothèses ; radiologie et imagerie (échographie, électrocardiogramme)",
               taux=None, observation="Non garanti", garanti=False),
        _ligne(a, "Imagerie médicale coûteuse : scanner et autres", observation="Sur accord préalable", accord=True),
        _ligne(a, "Analyses biologiques et travaux de laboratoire", observation=TM),
        _ligne(a, "Soins dentaires, radio panoramique et rétro-dentaire", plafond=200000 if cadres else 100000, observation="Plafond",
               controle="DENTAIRE"),
        _ligne(a, "Prothèses dentaires", plafond=60000 if cadres else 50000, observation="Sur accord préalable", accord=True,
               controle="PROTHESE_DENTAIRE"),
        _ligne(h, "Hospitalisation médicale", observation="Frais réels"),
        _ligne(h, "Hospitalisation chirurgicale", observation="Frais réels"),
        _ligne(h, "Hébergement, y compris séjour de la mère en établissement privé", plafond=25000, observation="Par séjour"),
        _ligne(m, "Frais pré et post-natals", observation=TM),
        _ligne(m, "Échographies et analyses biologiques", observation=TM),
        _ligne(m, "Accouchement simple", plafond=200000 if cadres else 75000, observation="Plafond"),
        _ligne(m, "Accouchement multiple", plafond=250000 if cadres else 100000, observation="Plafond"),
        _ligne(m, "Accouchement chirurgical", plafond=400000 if cadres else 250000, observation="Plafond"),
        _ligne(m, "Forfait accouchement hors structure privée", taux=None, plafond=75000 if cadres else 70000, observation="Forfait"),
        _ligne(e, "Optique : verres et monture (dioptries de -0,25 à +0,25 exclues)", plafond=100000 if cadres else 60000,
               observation="Tous les 2 ans calendaires", controle="OPTIQUE"),
        _ligne(e, "Traitements préventifs : bilan de santé", taux=None, observation="Non garanti", garanti=False),
        _ligne(e, "Ambulance ou SAMU", taux=None, plafond=20000, observation="Par évènement"),
        _ligne(e, "Antirétroviraux pris en charge au public", taux=None, observation="Frais réels"),
    ]


# ------------------------------------------------------------------ réglages de l'administration (valeurs ci-dessus à défaut)
def _nombre(valeur):
    """Decimal -> int s'il est entier, sinon float (valeurs envoyées à l'écran et écrites en base comme avant)."""
    valeur = Decimal(valeur)
    return int(valeur) if valeur == valeur.to_integral_value() else float(valeur)


def seuil_alerte_fonds():
    return int(decimal_parametre("rafas.seuil_alerte", SEUIL_ALERTE_FONDS))


def montant_appel_fonds():
    return int(decimal_parametre("rafas.montant_appel", MONTANT_APPEL_FONDS))


def montants_entites():
    """{entreprise: {"seuil", "appel"}} : seuil et appel propres à une entreprise d'un groupe, à défaut de ceux d'un exercice."""
    defaut = [[e, Decimal(v["seuil"]), Decimal(v["appel"])] for e, v in MONTANTS_ENTITES.items()]
    return {e: {"seuil": int(seuil), "appel": int(appel)} for e, seuil, appel in tableau_parametre("rafas.montants_entites", defaut)}


def defauts_exercice():
    return {**DEFAUTS_EXERCICE,
            "taux_honoraires": _nombre(decimal_parametre("rafas.taux_honoraires", DEFAUTS_EXERCICE["taux_honoraires"])),
            "taux_commission": _nombre(decimal_parametre("rafas.taux_commission", DEFAUTS_EXERCICE["taux_commission"])),
            "seuil_alerte_montant": seuil_alerte_fonds(), "montant_appel": montant_appel_fonds()}


def defauts_convention():
    d = DEFAUTS_CONVENTION
    enfants = entier_parametre("rafas.enfants_max", d["enfants_max"])
    return {**d,
            "gestionnaire": texte_parametre("rafas.gestionnaire", d["gestionnaire"]),
            "taux_soins": _nombre(decimal_parametre("rafas.taux_soins", d["taux_soins"])),
            "taux_hospitalisation": _nombre(decimal_parametre("rafas.taux_hospitalisation", d["taux_hospitalisation"])),
            "enfants_max": enfants,
            "composition_famille": d["composition_famille"] if enfants == d["enfants_max"] else f"Mr + Mme + {enfants} enfant{'s' if enfants > 1 else ''}",
            "age_adulte": entier_parametre("rafas.age_adulte", d["age_adulte"]),
            "age_enfant": entier_parametre("rafas.age_enfant", d["age_enfant"]),
            "age_etudiant": entier_parametre("rafas.age_etudiant", d["age_etudiant"]),
            "preavis_mois": entier_parametre("rafas.preavis_mois", d["preavis_mois"]),
            "delai_remboursement_mois": entier_parametre("rafas.delai_remboursement_mois", d["delai_remboursement_mois"]),
            "delai_contestation_jours": entier_parametre("rafas.delai_contestation_jours", d["delai_contestation_jours"])}


def plafond_famille(categorie):
    cle = {"AM/O": "rafas.plafond_famille_amo", "CADRES": "rafas.plafond_famille_cadres"}[categorie]
    return int(decimal_parametre(cle, PLAFONDS_FAMILLE[categorie]))


def alerte_bons():
    return entier_parametre("rafas.alerte_bons", ALERTE_BONS)


def alerte_pharmacie():
    return int(decimal_parametre("rafas.alerte_pharmacie", ALERTE_PHARMACIE))


def seuil_famille():
    """Seuil proposé d'office dans l'analyse des dépenses (familles suivies au-delà)."""
    return int(decimal_parametre("rafas.seuil_famille", SEUIL_FAMILLE))


def cotisations_convention():
    """{(entreprise, catégorie): cotisation annuelle par famille} fixées par convention."""
    defaut = [[e, c, Decimal(v)] for (e, c), v in COTISATIONS_CONVENTION.items()]
    return {(e, c.upper().replace(" ", "")): int(v) for e, c, v in tableau_parametre("rafas.cotisations_convention", defaut)}


def cotisation_convention(entite, categorie):
    """Cotisation annuelle par famille fixée par la convention pour un collège de cette entité et de cette catégorie (entité comparée sans
    accents ni casse), sinon None."""
    cle = normaliser(entite)
    return next((v for (e, c), v in cotisations_convention().items() if c == categorie and normaliser(e) == cle), None) if cle else None


def college_type(categorie, libelle=""):
    return {"libelle": libelle, "categorie": categorie, "cotisation": 0, "familles": 0, "plafond_famille": plafond_famille(categorie),
            "bareme": bareme_type(categorie)}


def modeles():
    """Valeurs proposées à l'écran pour une nouvelle convention."""
    return {"Convention": defauts_convention(), "Exercice": defauts_exercice(), "Colleges": {c: college_type(c) for c in ("AM/O", "CADRES")},
            "AlerteBons": alerte_bons(), "AlertePharmacie": alerte_pharmacie(),
            # seuil et appel propres aux entreprises d'un groupe : premier versement et alerte de chacune dans l'assistant de création
            "MontantsEntites": [{"Entite": e, "Seuil": v["seuil"], "Appel": v["appel"]} for e, v in montants_entites().items()]}
