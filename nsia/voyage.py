"""
Devis et polices Voyage par NSIA (service Voyage de la passerelle, partenaire Cover-Edge), demande du 2026-12-25
« implémente le parcours de toutes les branches de production impactées par l'API ».

Parcours (guide de la passerelle, rubrique Assurance voyage) :
- destinations de la filiale (GET /voyage/filiales, `availableDestinations`) et plans (GET /voyage/plans : catégorie,
  destination, âges et durées admis), lus et gardés comme les référentiels Auto ;
- devis (POST /voyage/devis) : catégorie, destination, dates, âge du voyageur le plus âgé (il fait le tarif) et nombre
  d'enfants, d'adultes et de seniors ; NSIA rend des produits, chacun avec son `quote_code` valable 2 jours ;
- souscription (POST /voyage/souscription) avec le `quote_code`, le souscripteur et les voyageurs : `policy_id` ; puis
  police (GET /voyage/polices/{id}) pour son numéro et certificat (GET …/certificat) pour le lien du PDF.

Comme en Auto, « NSIA EVO fait la loi » : le prix du produit retenu remplace la grille OREOLE du devis (imposé sur le
devis par le serveur au rattachement, jamais repris d'un montant envoyé par l'écran). Passerelle fermée, en panne ou
écritures non permises : grille OREOLE, signalée à l'écran.

À confirmer au premier devis réel de recette : la documentation ne décrit pas la réponse du devis (aucun exemple). Les
produits sont cherchés sous `products` (guide), leur prix sous les noms usuels (CLES_TTC…). Faute de prix lisible, le
produit est montré sans prix et ne peut pas être retenu (grille OREOLE, signalée). Prix donné sans son détail : la prime
nette et la taxe s'en déduisent avec l'accessoire et le taux de taxe de la grille OREOLE de la même saisie (taxe =
(prime nette + accessoire) × taux, comme fn_garantie_offre_voyage), et la cotation le note (decomposition = "oreole").
"""

import logging
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from django.db import connection, transaction
from django.utils import timezone

from production.imposition_devis import imposer_primes

from . import passerelle, referentiels
from .auto import ErreurCotation, _auteur, _verifier_proprietaire
from .config import configuration
from .models import CotationNsia

logger = logging.getLogger(__name__)

PRODUIT = "VOYAGE"
ID_PRODUIT_VOYAGE = 3  # stdproduit : Assurance voyage (NewVoyageQuotePage, production/views_devis_voyage.py)
CATEGORIES = ("STANDARD", "ETUDIANT", "Pèlerinage")  # documentation de POST /voyage/devis
MODE_DEVIS = "LIVE"  # en-tête x-quote-mode : valeur par défaut documentée
VALIDITE_JOURS = 2  # quote_code valable 2 jours (guide)
TAUX_TAXE_DEFAUT = Decimal("8")  # taxe des grilles Voyage NSIA d'OREOLE (production 0069), faute de grille applicable
# Tranches d'âge de la Côte d'Ivoire (guide) : enfants 0 à 18 ans, adultes 19 à 65 ans, seniors à partir de 66 ans
AGE_ADULTE, AGE_SENIOR = 19, 66

CLES_LISTE = ("products", "produits", "quotes", "offers", "plans")
CLES_ENVELOPPE = ("data", "quote", "result", "devis")
CLES_TTC = ("total_premium", "totalPremium", "premium_total", "total_price", "totalPrice", "gross_premium",
            "grossPremium", "prime_ttc", "primeTtc", "total_amount", "totalAmount", "price", "premium", "amount", "total")
CLES_NETTE = ("net_premium", "netPremium", "premium_net", "net_price", "netPrice", "prime_nette", "primeNette")
CLES_TAXES = ("taxes", "tax", "tax_amount", "taxAmount", "total_tax", "totalTax", "vat")
CLES_FRAIS = ("fees", "fee", "accessories", "accessoires", "policy_fee", "policyFee", "admin_fee", "adminFee")
CLES_SOUS_PRIX = ("price", "pricing", "prices", "premium", "premiums", "tarif", "amounts")
CLES_VALEUR = ("amount", "value", "total", "ttc", "gross")
CLES_LIBELLE = ("product_name", "productName", "plan_name", "planName", "name", "label", "libelle", "title")
CLES_CODE = ("product_code", "productCode", "plan_code", "planCode", "code", "id")
CLES_GARANTIES = ("coverages", "guarantees", "garanties", "benefits", "covers")


def _entetes(cfg):
    return {"x-country": cfg.filiale, "x-quote-mode": MODE_DEVIS, "accept-language": cfg.langue}


def _texte(valeur):
    return str(valeur if valeur is not None else "").strip()


def _date(valeur):
    try:
        return date.fromisoformat(_texte(valeur)[:10])
    except ValueError:
        return None


def _aujourdhui():
    return date.today()


def _decimal(valeur):
    if isinstance(valeur, bool) or valeur in (None, ""):
        return None
    if isinstance(valeur, (int, float, Decimal)):
        return Decimal(str(valeur))
    if isinstance(valeur, str):
        texte = valeur.replace("\u202f", "").replace("\xa0", "").replace(" ", "").replace(",", ".")
        texte = "".join(c for c in texte if c.isdigit() or c in ".-")
        try:
            return Decimal(texte) if texte not in ("", "-", ".") else None
        except InvalidOperation:
            return None
    if isinstance(valeur, dict):
        for cle in CLES_VALEUR:
            if cle in valeur:
                trouve = _decimal(valeur[cle])
                if trouve is not None:
                    return trouve
    return None


def _entier(valeur):
    return int(Decimal(valeur).quantize(Decimal(1), rounding=ROUND_HALF_UP)) if valeur is not None else 0


def age_au(naissance, jour):
    return jour.year - naissance.year - ((jour.month, jour.day) < (naissance.month, naissance.day))


# ------------------------------------------------------------------ référentiels Voyage
def _filiale_publique(filiale):
    """Ce qui est gardé de la filiale : jamais le compte technique de NSIA chez son partenaire (username, baseUrl)."""
    return {"code": filiale.get("code"), "nom": filiale.get("name"), "devise": filiale.get("currency"),
            "destination_defaut": filiale.get("defaultDestination"),
            "destinations": [d for d in filiale.get("availableDestinations") or [] if isinstance(d, str)]}


def _plan_public(plan):
    return {"categorie": _texte(plan.get("category")), "destination": _texte(plan.get("destination")),
            "age_min": plan.get("min_age"), "age_max": plan.get("max_age"), "jours_min": plan.get("min_days"),
            "jours_max": plan.get("max_days"), "composition": plan.get("composition") or []}


def lire_referentiels(utilisateur=None, session=None):
    """Destinations de la filiale et plans Voyage, lus chez NSIA (lectures seules) et gardés."""
    cfg = configuration()
    rapport = referentiels.nouveau_rapport()
    reponse = passerelle.lire("voyage.filiales", "/voyage/filiales", utilisateur=utilisateur, session=session,
                              entetes=_entetes(cfg))
    filiales = reponse.data if isinstance(reponse.data, list) else []
    filiale = next((f for f in filiales if isinstance(f, dict) and _texte(f.get("code")).upper() == cfg.filiale), None)
    rapport["lus"] += 1
    if filiale is None:
        rapport["erreurs"].append(f"Filiale {cfg.filiale} absente de la liste Voyage de NSIA.")
    elif referentiels.enregistrer("voyage_filiale", _filiale_publique(filiale), produit=PRODUIT, idechange=reponse.echange):
        rapport["changes"] += 1
    reponse = passerelle.lire("voyage.plans", "/voyage/plans", {"country": cfg.filiale}, utilisateur=utilisateur,
                              session=session, entetes=_entetes(cfg))
    plans = [_plan_public(p) for p in (reponse.data if isinstance(reponse.data, list) else []) if isinstance(p, dict)]
    rapport["lus"] += 1
    if referentiels.enregistrer("voyage_plans", plans, produit=PRODUIT, idechange=reponse.echange):
        rapport["changes"] += 1
    return rapport


def _referentiel(nature):
    from .models import ReferentielNsia

    ligne = ReferentielNsia.objects.filter(environnement=configuration().environnement, nature=nature, produit=PRODUIT).first()
    return ligne.donnees if ligne else None


def _referentiels(utilisateur=None):
    filiale, plans = _referentiel("voyage_filiale"), _referentiel("voyage_plans")
    if filiale is None or plans is None:
        lire_referentiels(utilisateur=utilisateur)
        filiale, plans = _referentiel("voyage_filiale"), _referentiel("voyage_plans")
    if not filiale or plans is None:
        raise ErreurCotation("Destinations ou plans Voyage de NSIA introuvables.")
    return filiale, plans


MONDE = ("MONDE", "MONDE_ENTIER", "WORLDWIDE")


def _plans_de(plans, categorie, destination):
    """Plans de la catégorie pour la destination (« Worldwide… » pour les destinations monde) ; à défaut, ceux de la
    catégorie (Étudiant et Pèlerinage n'ont qu'un plan monde)."""
    de_la_categorie = [p for p in plans if p.get("categorie") == categorie]
    exacts = [p for p in de_la_categorie if p.get("destination", "").upper() == destination.upper()
              or (destination.upper() in MONDE and p.get("destination", "").upper().startswith("WORLDWIDE"))]
    return exacts or de_la_categorie


def _limites(plans):
    def borne(cle, fonction):
        valeurs = [p.get(cle) for p in plans if isinstance(p.get(cle), (int, float))]
        return fonction(valeurs) if valeurs else None
    return {"age_min": borne("age_min", min), "age_max": borne("age_max", max),
            "jours_min": borne("jours_min", min), "jours_max": borne("jours_max", max)}


def preparation(utilisateur=None):
    """Ce que l'écran Voyage doit savoir avant de demander un devis à NSIA."""
    cfg = configuration()
    base = {"produit": PRODUIT, "environnement": cfg.environnement, "disponible": cfg.utilisable,
            "ecritures": cfg.ecritures, "emissions": cfg.ecritures and cfg.emissions}
    if not cfg.utilisable:
        return {**base, "applicable": False, "raison": "Passerelle NSIA fermée."}
    try:
        filiale, plans = _referentiels(utilisateur)
    except passerelle.ErreurNsia as erreur:
        return {**base, "applicable": False, "panne": erreur.indisponible, "raison": erreur.message}
    except ErreurCotation as erreur:
        return {**base, "applicable": False, "raison": erreur.message}
    categories = [c for c in CATEGORIES if any(p.get("categorie") == c for p in plans)] or list(CATEGORIES)
    destinations = filiale.get("destinations") or sorted({p.get("destination") for p in plans if p.get("destination")})
    limites = {c: {d: _limites(_plans_de(plans, c, d)) for d in destinations} for c in categories}
    return {**base, "applicable": True, "categories": categories, "destinations": destinations,
            "destination_defaut": filiale.get("destination_defaut") or "", "devise": filiale.get("devise") or "",
            "limites": limites, "validite_jours": VALIDITE_JOURS}


# ------------------------------------------------------------------ lecture de la réponse du devis
def _liste_produits(data, profondeur=0):
    if profondeur > 3:
        return []
    if isinstance(data, list):
        return [p for p in data if isinstance(p, dict) and p.get("quote_code")]
    if not isinstance(data, dict):
        return []
    for cle in CLES_LISTE:
        if isinstance(data.get(cle), list):
            trouves = [p for p in data[cle] if isinstance(p, dict) and p.get("quote_code")]
            if trouves:
                return trouves
    for cle in CLES_ENVELOPPE:
        if isinstance(data.get(cle), (dict, list)):
            trouves = _liste_produits(data[cle], profondeur + 1)
            if trouves:
                return trouves
    return [data] if data.get("quote_code") else []


def _chercher(produit, cles):
    """Premier montant lu sous l'une des clés, au premier niveau puis dans un bloc de prix (price, pricing…)."""
    for cle in cles:
        if cle in produit:
            valeur = _decimal(produit[cle])
            if valeur is not None:
                return valeur
    for bloc in CLES_SOUS_PRIX:
        sous = produit.get(bloc)
        if isinstance(sous, dict):
            for cle in cles:
                if cle in sous:
                    valeur = _decimal(sous[cle])
                    if valeur is not None:
                        return valeur
    return None


def _premier_texte(produit, cles):
    for cle in cles:
        valeur = produit.get(cle)
        if isinstance(valeur, (str, int)) and _texte(valeur):
            return _texte(valeur)
    return ""


def _garanties(produit):
    for cle in CLES_GARANTIES:
        liste = produit.get(cle)
        if isinstance(liste, list):
            noms = []
            for g in liste[:40]:
                nom = _premier_texte(g, CLES_LIBELLE + CLES_CODE) if isinstance(g, dict) else _texte(g)
                if nom:
                    noms.append(nom[:120])
            return noms
    return []


def lire_produit(produit):
    """Produit du devis tel que l'écran le montre : code, libellé, prix TTC et son détail s'ils sont lisibles."""
    ttc = _chercher(produit, CLES_TTC)
    nette, taxes, frais = _chercher(produit, CLES_NETTE), _chercher(produit, CLES_TAXES), _chercher(produit, CLES_FRAIS)
    return {
        "quote_code": _texte(produit.get("quote_code"))[:40], "code": _premier_texte(produit, CLES_CODE)[:60],
        "libelle": _premier_texte(produit, CLES_LIBELLE)[:150],
        "prime_ttc": _entier(ttc) if ttc is not None and ttc > 0 else None,
        "prime_nette": _entier(nette) if nette is not None else None,
        "taxes": _entier(taxes) if taxes is not None else None,
        "accessoires": _entier(frais) if frais is not None else None,
        "garanties": _garanties(produit),
    }


def decomposer(produit, accessoire_oreole=0, taux_oreole=None):
    """Prime nette, accessoire et taxe d'un prix NSIA : son détail s'il tombe juste au franc, sinon déduits du TTC avec
    l'accessoire et le taux de taxe de la grille OREOLE (taxe = (prime nette + accessoire) × taux)."""
    ttc = Decimal(produit["prime_ttc"])
    nette, taxes, frais = produit.get("prime_nette"), produit.get("taxes"), produit.get("accessoires")
    if nette is not None and taxes is not None:
        frais = frais if frais is not None else int(ttc) - nette - taxes
        if frais >= 0 and abs(nette + taxes + frais - ttc) <= 1:
            return {"prime_nette": Decimal(nette), "accessoire": Decimal(frais), "taxe": ttc - nette - frais,
                    "prime_ttc": ttc, "decomposition": "nsia"}
    taux = taux_oreole if taux_oreole is not None and taux_oreole >= 0 else TAUX_TAXE_DEFAUT
    base = (ttc * 100 / (100 + taux)).quantize(Decimal(1), rounding=ROUND_HALF_UP)  # prime nette + accessoire
    accessoire = min(Decimal(accessoire_oreole or 0), base)
    return {"prime_nette": base - accessoire, "accessoire": accessoire, "taxe": ttc - base, "prime_ttc": ttc,
            "decomposition": "oreole"}


def _bareme(valeurs):
    """Grille OREOLE de la même saisie envoyée par l'écran : accessoire, taux de taxe et TTC (pour l'écart)."""
    valeurs = valeurs if isinstance(valeurs, dict) else {}
    nette, accessoire, taxe, ttc = (_decimal(valeurs.get(c)) for c in ("prime_nette", "accessoire", "taxe", "prime_ttc"))
    taux = None
    if taxe is not None and nette is not None and nette + (accessoire or 0) > 0:
        taux = (taxe * 100 / (nette + (accessoire or 0))).quantize(Decimal("0.01"))
    return {"accessoire": accessoire or Decimal(0), "taux": taux,
            "ttc": _entier(ttc) if ttc is not None and 0 < ttc < 10**12 else None}


# ------------------------------------------------------------------ devis
def _voyageurs(age):
    if age < AGE_ADULTE:
        return {"adults_count": 0, "children_count": 1, "seniors_count": 0}
    if age < AGE_SENIOR:
        return {"adults_count": 1, "children_count": 0, "seniors_count": 0}
    return {"adults_count": 0, "children_count": 0, "seniors_count": 1}


def _saisie(donnees, prep):
    categorie, destination = _texte(donnees.get("categorie")), _texte(donnees.get("destination"))
    if categorie not in prep["categories"]:
        raise ErreurCotation("Choisissez la catégorie Voyage NSIA.")
    if destination not in prep["destinations"]:
        raise ErreurCotation("Choisissez la destination NSIA.")
    depart, retour, naissance = (_date(donnees.get(c)) for c in ("date_depart", "date_retour", "date_naissance"))
    if not depart or not retour or retour < depart:
        raise ErreurCotation("Dates du voyage à vérifier.")
    if depart < _aujourdhui():
        raise ErreurCotation("La date de départ ne peut pas précéder aujourd'hui pour NSIA.")
    if not naissance or naissance > _aujourdhui():
        raise ErreurCotation("Date de naissance du voyageur à vérifier.")
    age = age_au(naissance, _aujourdhui())  # âge à la date du jour, comme la grille OREOLE (fn_grille_voyage)
    jours = (retour - depart).days + 1
    limites = prep["limites"].get(categorie, {}).get(destination) or {}
    if limites.get("age_max") is not None and age > limites["age_max"]:
        raise ErreurCotation(f"NSIA n'assure pas ce voyage au-delà de {limites['age_max']} ans (voyageur de {age} ans).")
    if limites.get("jours_max") is not None and jours > limites["jours_max"]:
        raise ErreurCotation(f"NSIA n'assure pas ce voyage au-delà de {limites['jours_max']} jours ({jours} jours).")
    return categorie, destination, depart, retour, age


def _montants_retenus(produit, bareme):
    if not produit or produit.get("prime_ttc") is None:
        return {"prime_nette": Decimal(0), "accessoires_compagnie": Decimal(0), "taxes": Decimal(0), "prime_ttc": Decimal(0)}, ""
    d = decomposer(produit, bareme["accessoire"], bareme["taux"])
    return {"prime_nette": d["prime_nette"], "accessoires_compagnie": d["accessoire"], "taxes": d["taxe"],
            "prime_ttc": d["prime_ttc"]}, d["decomposition"]


def _produit_suggere(produits, precedent="", libelle_oreole=""):
    """Produit retenu d'office : le même que la cotation précédente, sinon celui dont le libellé est dans l'offre OREOLE,
    sinon le premier dont le prix est lisible."""
    lisibles = [p for p in produits if p.get("prime_ttc") is not None]
    if precedent:
        meme = next((p for p in lisibles if p.get("code") and p["code"] == precedent), None)
        if meme:
            return meme
    cible = f" {_texte(libelle_oreole).upper()} "
    proches = sorted((p for p in lisibles if p.get("libelle") and f" {p['libelle'].upper()} " in cible),
                     key=lambda p: -len(p["libelle"]))
    return (proches or lisibles or [None])[0]


def date_devis(cotation):
    """Date du devis NSIA (validité de son quote_code) : notée à la cotation ; la date de la ligne change aussi quand le
    produit retenu change ou que la cotation est rattachée, sans que NSIA refasse le devis."""
    texte = _texte((cotation.choix or {}).get("date_devis"))
    if texte:
        try:
            return datetime.fromisoformat(texte)
        except ValueError:
            pass
    return cotation.date_cotation


def expiree(cotation):
    jour = date_devis(cotation)
    return bool(jour) and timezone.now() - jour > timedelta(days=VALIDITE_JOURS)


def derniere(iddevis):
    if not iddevis:
        return None
    return (CotationNsia.objects.filter(iddevis=iddevis, environnement=configuration().environnement, produit=PRODUIT)
            .order_by("-date_cotation", "-id").first())


def coter(donnees, utilisateur=None):
    """Devis demandé à NSIA pour le voyage saisi. Lève ErreurCotation (rien n'est envoyé) ou passerelle.ErreurNsia."""
    cfg = configuration()
    prep = preparation(utilisateur=utilisateur)
    if not prep.get("applicable"):
        raise ErreurCotation(prep.get("raison") or "Passerelle NSIA indisponible.")
    categorie, destination, depart, retour, age = _saisie(donnees, prep)
    iddevis = int(_decimal(donnees.get("iddevis")) or 0) or None
    precedente = derniere(iddevis) if iddevis else None
    if precedente is None and _texte(donnees.get("police")):
        precedente = CotationNsia.objects.filter(environnement=cfg.environnement, produit=PRODUIT,
                                                 police=_texte(donnees.get("police"))).first()
    if precedente is not None:
        _verifier_proprietaire(precedente, iddevis, utilisateur)

    corps = {"country": cfg.filiale, "category": categorie, "destination": destination, "start_date": depart.isoformat(),
             "end_date": retour.isoformat(), "oldest_traveler_age": age, **_voyageurs(age)}
    reponse = passerelle.appeler("voyage.devis", "POST", "/voyage/devis", params={"country": cfg.filiale}, corps=corps,
                                 ecriture=True, objet="devis", idobjet=iddevis, utilisateur=utilisateur, entetes=_entetes(cfg))
    produits = [lire_produit(p) for p in _liste_produits(reponse.data)]
    produits = [p for p in produits if p["quote_code"]]
    if not produits:
        raise passerelle.NsiaRefus("NSIA n'a proposé aucun produit Voyage pour ce voyage.", echange=reponse.echange)
    bareme = _bareme(donnees.get("bareme"))
    ancien_code = ((precedente.choix or {}).get("produit") or "") if precedente else ""
    retenu = _produit_suggere(produits, ancien_code, donnees.get("offre_oreole"))
    montants, decomposition = _montants_retenus(retenu, bareme)
    police = (retenu or produits[0])["quote_code"]
    valeurs = {
        "produit": PRODUIT, "categorie": categorie[:10], "offre": ((retenu or {}).get("code") or "")[:60],
        "libelle_offre": ((retenu or {}).get("libelle") or "")[:150], "garanties": (retenu or {}).get("garanties") or [],
        "choix": {"destination": destination, "categorie": categorie, "age": age, "voyageurs": _voyageurs(age),
                  "produits": produits, "produit": (retenu or {}).get("code") or "", "decomposition": decomposition,
                  "date_devis": timezone.now().isoformat(),
                  "bareme": {"accessoire": str(bareme["accessoire"]), "taux": str(bareme["taux"]) if bareme["taux"] is not None else None},
                  **({"bareme_oreole": bareme["ttc"]} if bareme["ttc"] else {})},
        "date_effet": depart, "date_expiration": retour, "messages": [], "idechange": reponse.echange,
        "accessoires_courtier": Decimal(0), "fga": Decimal(0), "cedeao": Decimal(0), **montants,
    }
    if iddevis:
        valeurs["iddevis"] = iddevis
    cotation = CotationNsia.objects.filter(environnement=cfg.environnement, police=police).first()
    if cotation is None:
        idoperateur, operateur = _auteur(utilisateur)
        cotation = CotationNsia(environnement=cfg.environnement, police=police, idoperateur=idoperateur, operateur=operateur)
    for champ, valeur in valeurs.items():
        setattr(cotation, champ, valeur)
    cotation.save()
    return cotation


def choisir_produit(pk, code, utilisateur=None, iddevis=None):
    """Autre produit du même devis NSIA retenu (aucun appel à NSIA : chaque produit a déjà son quote_code). Cotation déjà
    rattachée : seulement depuis son devis (désigné par la demande), jamais une fois le devis confirmé, et le prix du
    produit retenu y est imposé aussitôt (devis OREOLE et police émise restent d'accord)."""
    cotation = CotationNsia.objects.filter(pk=pk, produit=PRODUIT).first()
    if cotation is None:
        raise ErreurCotation("Devis Voyage NSIA introuvable.")
    _verifier_proprietaire(cotation, iddevis, utilisateur)
    if ((cotation.choix or {}).get("emission") or {}).get("policy_id"):
        raise ErreurCotation("La police Voyage NSIA est déjà émise : son produit ne change plus.")
    if cotation.iddevis:
        with connection.cursor() as cursor:
            if _devis_voyage(cursor, cotation.iddevis)[1]:
                raise ErreurCotation("Ce devis est confirmé : son produit NSIA ne change plus.")
    produit = next((p for p in (cotation.choix or {}).get("produits") or [] if p.get("code") == code), None)
    if produit is None or produit.get("prime_ttc") is None:
        raise ErreurCotation("Produit NSIA introuvable ou sans prix.")
    bareme_garde = (cotation.choix or {}).get("bareme") or {}
    bareme = {"accessoire": _decimal(bareme_garde.get("accessoire")) or Decimal(0), "taux": _decimal(bareme_garde.get("taux"))}
    montants, decomposition = _montants_retenus(produit, bareme)
    if CotationNsia.objects.filter(environnement=cotation.environnement, police=produit["quote_code"]).exclude(pk=pk).exists():
        raise ErreurCotation("Ce produit NSIA est déjà retenu par une autre cotation.")
    cotation.police = produit["quote_code"]
    cotation.offre, cotation.libelle_offre = (produit.get("code") or "")[:60], (produit.get("libelle") or "")[:150]
    cotation.garanties = produit.get("garanties") or []
    cotation.choix = {**(cotation.choix or {}), "produit": produit.get("code") or "", "decomposition": decomposition}
    for champ, valeur in montants.items():
        setattr(cotation, champ, valeur)
    if not cotation.iddevis:
        cotation.save()
        return cotation
    with transaction.atomic():
        cotation.save()
        return rattacher(cotation.pk, cotation.iddevis, utilisateur=utilisateur)


def vue(cotation):
    if cotation is None:
        return None
    from .auto import vue as vue_auto

    choix = cotation.choix or {}
    jour = date_devis(cotation)
    return {**vue_auto(cotation), "destination": choix.get("destination"), "categorie_voyage": choix.get("categorie"),
            "age": choix.get("age"), "produits": choix.get("produits") or [], "produit_retenu": choix.get("produit") or "",
            "decomposition": choix.get("decomposition") or "", "date_devis": jour.isoformat() if jour else None,
            "expire": expiree(cotation) and not (choix.get("emission") or {}).get("policy_id"),
            "emission": _emission_publique(choix.get("emission"))}


def _emission_publique(emission):
    """Police Voyage émise, pour l'écran : numéro et liens du certificat (jamais l'identifiant technique ni l'échange)."""
    if not isinstance(emission, dict) or not emission:
        return None
    vue = {cle: emission.get(cle) for cle in ("policy_number", "date", "etat", "message") if emission.get(cle) not in (None, "")}
    if emission.get("policy_id"):
        vue["emise"] = True
    if emission.get("certificats"):
        vue["certificats"] = list(emission["certificats"])
    return vue or None


# ------------------------------------------------------------------ rattachement : prix NSIA imposé au devis OREOLE
def _devis_voyage(cursor, iddevis):
    cursor.execute("SELECT idproduit, COALESCE(confirme, FALSE), primenette, accessoire, taxe, primettc, "
                   "COALESCE(primeimposee, FALSE) FROM stddevis WHERE iddevis = %s", [iddevis])
    ligne = cursor.fetchone()
    if not ligne or ligne[0] != ID_PRODUIT_VOYAGE:
        raise ErreurCotation("Ce devis n'est pas un devis Voyage.")
    return ligne


def rattacher(pk, iddevis, utilisateur=None, bareme_oreole=None):
    """Devis Voyage OREOLE enregistré : la cotation NSIA lui est rattachée et son prix y est imposé (en-tête, contrat
    éventuel, garanties ventilées : production/imposition_devis.py). Le détail manquant se déduit de la grille OREOLE
    que le devis vient d'enregistrer (accessoire, taux de taxe)."""
    cotation = CotationNsia.objects.filter(pk=pk, produit=PRODUIT).first()
    if cotation is None:
        raise ErreurCotation("Devis Voyage NSIA introuvable.")
    if not (cotation.iddevis and cotation.iddevis == iddevis):
        _verifier_proprietaire(cotation, iddevis, utilisateur)
    if not cotation.prime_ttc or cotation.prime_ttc <= 0:
        raise ErreurCotation("Le devis NSIA n'a pas de prix lisible : il ne peut pas être appliqué.")
    with transaction.atomic(), connection.cursor() as cursor:
        _, confirme, pn, acc, taxe, ttc, imposee = _devis_voyage(cursor, iddevis)
        if confirme:
            raise ErreurCotation("Ce devis est confirmé : son prix ne change plus.")
        choix = dict(cotation.choix or {})
        if (choix.get("decomposition") == "oreole" and not imposee and pn is not None
                and (Decimal(pn or 0) + Decimal(acc or 0)) > 0):
            # Grille que sp_creation_devis_voyage vient d'appliquer : la référence du serveur, pas celle de l'écran
            taux = (Decimal(taxe or 0) * 100 / (Decimal(pn or 0) + Decimal(acc or 0))).quantize(Decimal("0.01"))
            produit = next((p for p in choix.get("produits") or [] if p.get("code") == choix.get("produit")), None)
            if produit and produit.get("prime_ttc") is not None:
                d = decomposer(produit, Decimal(acc or 0), taux)
                cotation.prime_nette, cotation.accessoires_compagnie, cotation.taxes = d["prime_nette"], d["accessoire"], d["taxe"]
                choix["bareme"] = {"accessoire": str(Decimal(acc or 0)), "taux": str(taux)}
        bareme = _bareme({"prime_ttc": bareme_oreole})["ttc"] or (int(ttc) if ttc and not imposee else None)
        if bareme:
            choix["bareme_oreole"] = bareme
        cotation.iddevis = iddevis
        cotation.choix = choix
        cotation.save()
        imposer_primes(cursor, iddevis, cotation.prime_nette, cotation.prime_nette, cotation.accessoires_compagnie,
                       cotation.taxes, 0, 0, cotation.prime_ttc)
    return cotation


# ------------------------------------------------------------------ souscription (police Voyage chez NSIA)
def _personne(cursor, idclient):
    cursor.execute("SELECT c.nom, c.prenoms, c.datenaissance, c.email, c.mobile, c.telephone, q.libelle "
                   "FROM stdclient c LEFT JOIN stdqualite q ON q.idqualite = c.idqualite WHERE c.idclient = %s", [idclient])
    ligne = cursor.fetchone()
    if not ligne:
        return None
    nom, prenoms, naissance, email, mobile, telephone, qualite = ligne
    return {"nom": _texte(nom), "prenoms": _texte(prenoms), "naissance": naissance, "email": _texte(email),
            "mobile": _texte(mobile) or _texte(telephone), "qualite": _texte(qualite).upper()}


def _titre(qualite):
    return "MME" if qualite.startswith(("MADAME", "MME", "MLLE", "MADEMOISELLE")) else "M"


def _jour(valeur):
    if valeur is None:
        return ""
    return (valeur.date() if hasattr(valeur, "date") and not isinstance(valeur, date) else valeur).isoformat()[:10]


def corps_souscription(iddevis, cotation):
    """Titulaire et voyageur de la police NSIA d'après le devis OREOLE. Un devis Voyage OREOLE couvre un seul voyageur,
    seul à avoir son passeport dans le devis : il est le titulaire (policy_holder) et le bénéficiaire de la police NSIA,
    comme dans l'exemple testé de la documentation ; le souscripteur OREOLE reste celui du devis et du contrat OREOLE.
    Lève ErreurCotation s'il manque une donnée exigée par NSIA (prénoms, nom, date de naissance, e-mail, passeport,
    téléphone)."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT d.idclient, d.idassure, dd.datemec, c.numeropasseport, pv.libelle_pays "
                       "FROM stddevis d LEFT JOIN stddevisdetail dd ON dd.iddevis = d.iddevis "
                       "LEFT JOIN stdcomplementdevisdetailvoyage c ON c.iddevisdetail = dd.iddevisdetail "
                       "LEFT JOIN stdpays pv ON pv.id_pays = c.idpaysvoyageur WHERE d.iddevis = %s "
                       "ORDER BY dd.iddevisdetail LIMIT 1", [iddevis])
        ligne = cursor.fetchone()
        if not ligne:
            raise ErreurCotation("Devis Voyage introuvable.")
        idclient, idassure, naissance, passeport, pays = ligne
        voyageur = _personne(cursor, idassure or idclient)
    if not voyageur:
        raise ErreurCotation("Voyageur introuvable.")
    telephone = "".join(ch for ch in voyageur["mobile"] if ch.isdigit())
    naissance = naissance or voyageur["naissance"]
    manque = [libelle for libelle, present in (
        ("les prénoms du voyageur", voyageur["prenoms"]), ("le nom du voyageur", voyageur["nom"]),
        ("la date de naissance du voyageur", naissance), ("l'e-mail du voyageur", voyageur["email"]),
        ("le numéro de passeport du voyageur", _texte(passeport)), ("le téléphone du voyageur", len(telephone) >= 8),
    ) if not present]
    if manque:
        raise ErreurCotation("À compléter avant l'émission Voyage NSIA : " + ", ".join(manque) + ".", champs=manque)
    personne = {"title": _titre(voyageur["qualite"]), "first_name": voyageur["prenoms"], "last_name": voyageur["nom"],
                "birth_date": _jour(naissance), "email": voyageur["email"], "passport_number": _texte(passeport),
                "phone_number": telephone, **({"residence_country": _texte(pays)} if pays else {})}
    titulaire, beneficiaire = personne, dict(personne)
    cfg = configuration()
    return {"country": cfg.filiale, "language_code": cfg.langue, "quote_code": cotation.police,
            "policy_holder": titulaire, "beneficiaries": [beneficiaire]}


def _premier(data, cles):
    if isinstance(data, dict):
        for cle in cles:
            if data.get(cle) not in (None, ""):
                return data[cle]
        for cle in CLES_ENVELOPPE + ("policy",):
            if isinstance(data.get(cle), dict):
                trouve = _premier(data[cle], cles)
                if trouve not in (None, ""):
                    return trouve
    return None


def _liens_certificat(data):
    pieces = _premier(data, ("attachments",)) or []
    return [p.get("content_url") for p in pieces if isinstance(p, dict) and p.get("content_url")][:5]


def emettre(iddevis, utilisateur=None):
    """Police Voyage NSIA du devis confirmé : souscription, puis numéro de police et lien du certificat. Rend la
    cotation (choix["emission"]) ; lève ErreurCotation ou passerelle.ErreurNsia. Une police déjà émise n'est jamais
    redemandée."""
    cotation = derniere(iddevis)
    if cotation is None:
        return None
    emission = (cotation.choix or {}).get("emission") or {}
    if emission.get("policy_id"):
        return cotation
    if expiree(cotation):
        raise ErreurCotation(f"Devis Voyage NSIA du {timezone.localtime(date_devis(cotation)):%d/%m/%Y} expiré (valable "
                             f"{VALIDITE_JOURS} jours) : rouvrez le devis pour le coter de nouveau.")
    corps = corps_souscription(iddevis, cotation)
    cfg = configuration()
    reponse = passerelle.appeler("voyage.souscription", "POST", "/voyage/souscription", params={"country": cfg.filiale},
                                 corps=corps, ecriture=True, objet="devis", idobjet=iddevis, utilisateur=utilisateur,
                                 entetes=_entetes(cfg))
    policy_id = _texte(_premier(reponse.data, ("policy_id", "policyId", "id")))
    if not policy_id:
        raise passerelle.NsiaIndisponible("NSIA n'a pas rendu l'identifiant de la police Voyage.", echange=reponse.echange)
    emission = {"policy_id": policy_id, "date": timezone.now().isoformat(), "echange": reponse.echange}
    _garder_emission(cotation, emission)
    numero = _texte(_premier(reponse.data, ("policy_number", "policyNumber")))
    try:
        if not numero:
            police = passerelle.lire("voyage.police", f"/voyage/polices/{policy_id}", {"country": cfg.filiale},
                                     utilisateur=utilisateur, entetes=_entetes(cfg), objet="devis", idobjet=iddevis)
            numero = _texte(_premier(police.data, ("policy_number", "policyNumber", "number")))
        certificat = passerelle.lire("voyage.certificat", f"/voyage/polices/{policy_id}/certificat", {"country": cfg.filiale},
                                     utilisateur=utilisateur, entetes=_entetes(cfg), objet="devis", idobjet=iddevis)
        emission["certificats"] = _liens_certificat(certificat.data)
    except passerelle.ErreurNsia as erreur:  # police émise : seul son détail manque, relu plus tard
        logger.warning("Police Voyage NSIA %s émise, détail non lu : %s", policy_id, erreur.message)
    if numero:
        emission["policy_number"] = numero[:50]
        noter_police_compagnie(iddevis, numero[:50])
    _garder_emission(cotation, emission)
    return cotation


def _garder_emission(cotation, emission):
    cotation.choix = {**(cotation.choix or {}), "emission": emission}
    cotation.save(update_fields=["choix"])


def noter_police_compagnie(iddevis, numero):
    """Numéro de police NSIA gardé à côté du numéro OREOLE : N° de police compagnie du devis (la confirmation le recopie
    sur le contrat, sp_confirmation_devis) et du contrat s'il existe déjà."""
    with connection.cursor() as cursor:
        cursor.execute("UPDATE stddevis SET numeropolicecompagnie = %s WHERE iddevis = %s", [numero, iddevis])
        cursor.execute("UPDATE stdcontrat SET numeropolicecompagnie = %s WHERE iddevis = %s", [numero, iddevis])
