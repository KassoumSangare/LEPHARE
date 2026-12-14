"""
RAFAS : valeurs par défaut d'une nouvelle convention et barèmes de prise en charge types, transcrits de l'annexe I de la convention RAFAS EXAT
AGRICULTURE 2024-2025 (reprise telle quelle par l'avenant n°1 2025-2026) : collège 1 (AM/O) et collège 2 (CADRE), taux de 80 %. Chaque collège
d'une convention garde sa copie du barème, modifiable à l'écran.

Une ligne de barème : Rubrique, Prestation, Taux (%), Plafond (F CFA), Observation, Garanti, Accord (entente préalable), Controle :
- OPTIQUE : plafond par bénéficiaire sur deux années civiles ;
- DENTAIRE : soins dentaires, plafond par bénéficiaire et par exercice (l'annexe ne précise pas l'unité : « Plafond 100 000 FCFA ») ;
- PROTHESE_DENTAIRE : prothèses dentaires, plafond par bénéficiaire et par exercice.
"""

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
# 2026-12-14 pour CLUB SAINT MICHEL, 7 familles et 2,5 M de cotisations par an : « met seuil à 1,5M et le montant d'appel sera saisi ») ;
# appel 0 = montant saisi à chaque appel de fonds. Un exercice peut fixer d'autres valeurs (montants_entites, migration production 0255).
MONTANTS_ENTITES = {"CLUB SAINT MICHEL": {"seuil": 1500000, "appel": 0}}
# Quota d'alerte automatique du barème : à partir du 15e bon de prise en charge, à partir de 200 000 F de frais pharmaceutiques
ALERTE_BONS = 15
ALERTE_PHARMACIE = 200000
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


def cotisation_convention(entite, categorie):
    """Cotisation annuelle par famille fixée par la convention pour un collège de cette entité et de cette catégorie (entité comparée sans
    accents ni casse), sinon None."""
    cle = normaliser(entite)
    return next((v for (e, c), v in COTISATIONS_CONVENTION.items() if c == categorie and normaliser(e) == cle), None) if cle else None


def college_type(categorie, libelle=""):
    return {"libelle": libelle, "categorie": categorie, "cotisation": 0, "familles": 0, "plafond_famille": PLAFONDS_FAMILLE[categorie],
            "bareme": bareme_type(categorie)}


def modeles():
    """Valeurs proposées à l'écran pour une nouvelle convention."""
    return {"Convention": DEFAUTS_CONVENTION, "Exercice": DEFAUTS_EXERCICE, "Colleges": {c: college_type(c) for c in ("AM/O", "CADRES")},
            "AlerteBons": ALERTE_BONS, "AlertePharmacie": ALERTE_PHARMACIE}
