"""
Cotation Auto mono par NSIA EVO (étape 3 de l'intégration, décisions de l'utilisateur du 2026-12-24).

« NSIA EVO fait la loi » : le prix rendu par NSIA remplace le calcul OREOLE du devis (l'écran l'enregistre comme une prime
imposée, ventilée sur les garanties). Passerelle indisponible, fermée ou écritures non permises : le devis est calculé au
barème OREOLE et l'écran le signale. Chaque cotation crée un devis chez NSIA ; son numéro (police) est renvoyé à chaque
recalcul, si bien que le devis NSIA reste unique et modifiable (« les devis doivent être modifiables »).

Constaté en recette le 2026-12-24 (devis d'essai au nom de SANGARE KASSOUM) : la réponse donne primeNette (hors FGA et
hors carte brune, taxée), accessoiresCompagnie, accessoiresCourtier, taxes (14,5 % de la prime nette), fga et primeTtc ;
avec la garantie CB (carte brune CEDEAO), primeTtc dépasse de 1 000 F la somme des montants détaillés, sans CB elle
tombe juste. Cet écart est donc rangé en CEDEAO, comme OREOLE la range (hors prime nette, non taxée).
"""

import copy
import logging
import re
from datetime import date
from decimal import Decimal, InvalidOperation

from django.db import connection

from . import correspondances, passerelle, referentiels
from .config import configuration
from .models import CotationNsia

logger = logging.getLogger(__name__)

# Catégories OREOLE (stdcategorie.codecategorie, grilles stdtarif) cotées par NSIA : mêmes codes que NSIA. La 204
# (transport public de voyageurs) relève du Pool TPV, hors de cette étape.
CATEGORIES = {"201": "CIAUTO", "202": "CIAUTO", "203": "CIAUTO", "205": "CICYLCO", "207": "CIAUTO", "208": "CIAUTO",
              "209": "CIAUTO", "210": "CIAUTO", "212": "CIAUTO"}

# Variables du formulaire NSIA remplies avec la saisie du devis OREOLE ; les autres se choisissent dans le panneau NSIA
FOURNIS = ("immatriculation", "genre", "energie", "puissance", "nombrePlace", "valeurNeuf", "valeurDeclaree",
           "dateCirculation", "marque", "remorque", "Valeuraccessoires", "ChargeUtiles")

# Type de client NSIA d'une personne morale d'après sa qualité OREOLE (stdqualite) ; toute autre : ENTREPRISE
TYPES_PERSONNE_MORALE = {5: "ONG", 6: "ONG", 10: "ONG", 9: "ETAT"}

# Durées de l'écran Auto (dureeId) en mois ; 5 = durée libre, envoyée en jours
DUREES_MOIS = {1: 1, 2: 3, 3: 6, 4: 12}


class ErreurCotation(Exception):
    """Données du devis insuffisantes pour NSIA : rien n'est envoyé, le message dit quoi compléter."""

    def __init__(self, message, champs=None):
        super().__init__(message)
        self.message = message
        self.champs = champs or []


def produit_de(categorie):
    return CATEGORIES.get(str(categorie or "").strip())


def _texte(valeur):
    return str(valeur if valeur is not None else "").strip()


def _entier(valeur):
    try:
        return int(Decimal(str(valeur).replace(" ", "").replace("\u202f", "").replace(",", ".")))
    except (InvalidOperation, ValueError, TypeError):
        return 0


def _montant(valeur):
    try:
        return Decimal(str(valeur if valeur is not None else 0))
    except (InvalidOperation, ValueError):
        return Decimal(0)


def _date(valeur):
    texte = _texte(valeur)[:10]
    try:
        return date.fromisoformat(texte)
    except ValueError:
        return None


# ------------------------------------------------------------------ référentiels de la catégorie
def _formulaire_et_offres(produit, categorie, type_client, utilisateur=None):
    """Formulaire de cotation et offres de la catégorie : ceux déjà lus, sinon lus chez NSIA (lecture seule) et gardés."""
    formulaire = referentiels.formulaire(produit, categorie, type_client, "cotation")
    offres, _ = referentiels.offres(produit, categorie)
    if formulaire is None or offres is None:
        referentiels.lire_categorie(produit, categorie, utilisateur=utilisateur)
        formulaire = referentiels.formulaire(produit, categorie, type_client, "cotation")
        offres, _ = referentiels.offres(produit, categorie)
    if formulaire is None or offres is None:
        raise ErreurCotation("Formulaire ou offres NSIA de cette catégorie introuvables.")
    return formulaire, offres


def _vue_option(option):
    return {"code": option.get("code"), "libelle": option.get("libelle") or option.get("code"), "parent": option.get("parent") or ""}


def _vue_champ(champ, marque=""):
    options = champ.get("options") or []
    if champ.get("champParent") == "marque" and marque:
        options = [o for o in options if (o.get("parent") or "") == marque]
    return {
        "variable": champ.get("variable"), "libelle": (champ.get("libelle") or champ.get("variable") or "").strip(),
        "type": champ.get("type") or "text", "obligatoire": bool(champ.get("obligatoire")),
        "defaut": champ.get("valeurDefaut") or "", "parent": champ.get("champParent") or "",
        "garantie": champ.get("garantie") or "", "options": [_vue_option(o) for o in options],
    }


def _vue_offre(offre):
    return {
        "code": offre.get("code"), "libelle": (offre.get("libelle") or "").strip(),
        "combinaison": bool(offre.get("combinaisonGarantie")),
        "garanties": [{"code": g.get("code"), "libelle": (g.get("libelle") or "").strip(), "obligatoire": bool(g.get("obligatoire"))}
                      for g in offre.get("garanties") or []],
    }


# ------------------------------------------------------------------ client et véhicule OREOLE
def _client_oreole(idclient):
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT c.nom, c.prenoms, c.mobile, c.telephone, c.idqualite, q.libelle, q.codequalite, q.typepersonne, c.particulier "
            "FROM stdclient c LEFT JOIN stdqualite q ON q.idqualite = c.idqualite WHERE c.idclient = %s", [idclient])
        ligne = cursor.fetchone()
    if not ligne:
        raise ErreurCotation("Client introuvable.")
    nom, prenoms, mobile, telephone, idqualite, qualite, code_qualite, type_personne, particulier = ligne
    # Personne morale : qualité de type entreprise, ou fiche marquée entreprise (même règle que l'écran, « F » ou « 0 »)
    return {"nom": _texte(nom), "prenoms": _texte(prenoms), "mobile": _texte(mobile) if _mobile(mobile) else _texte(telephone),
            "idqualite": idqualite, "qualite": _texte(qualite), "code_qualite": _texte(code_qualite),
            "morale": type_personne == 2 or _texte(particulier) in ("F", "0")}


def type_client(idclient):
    try:
        return "entreprise" if idclient and _client_oreole(idclient)["morale"] else "particulier"
    except ErreurCotation:
        return "particulier"


def _mobile(numero):
    """Premier numéro de la fiche (certaines en ont plusieurs : « 07… / 05… »), en chiffres, sans l'indicatif 225 (format
    local accepté en recette le 2026-12-25 : 0700000000). Aucun numéro d'au moins 8 chiffres : vide."""
    for morceau in re.split(r"[/;,]|\bet\b|\bou\b", _texte(numero), flags=re.IGNORECASE):
        chiffres = re.sub(r"\D", "", morceau)
        if chiffres.startswith("00"):
            chiffres = chiffres[2:]
        if len(chiffres) > 10 and chiffres.startswith("225"):
            chiffres = chiffres[3:]
        if len(chiffres) >= 8:
            return chiffres
    return ""


def _code(liste, valeur_oreole, libelle, code_oreole, champ):
    """Code NSIA d'une valeur OREOLE accepté par le champ de la catégorie : correspondance retenue, sinon rapprochement
    sans ambiguïté, sinon option unique du champ (catégorie 201 : un seul genre, VOITURE)."""
    options = (champ or {}).get("options") or []
    codes = {o.get("code") for o in options}
    retenu = correspondances.code_nsia(liste, valeur_oreole)
    if retenu and (not codes or retenu in codes):
        return retenu
    trouves = [o for o in correspondances.candidats(libelle, code_oreole, options)]
    if len(trouves) == 1:
        return trouves[0]["code"]
    if len(options) == 1:
        return options[0].get("code")
    return None


NEUTRES = ("NEANT", "NON", "AUCUN", "AUCUNE")


def valeur_par_defaut(champ):
    """Valeur par défaut d'un champ : son code (NSIA la donne parfois en libellé, « ESSENTIEL ») ; une valeur absente des
    options (INDIVIDUELLE CHAUFFEUR : « NON » pour OP1 / OP2) cède la place à l'option neutre (NEANT)."""
    options = champ.get("options") or []
    defaut = champ.get("valeurDefaut")
    if not options:
        return defaut if defaut not in (None, "") else None
    par_libelle = {correspondances.normaliser(o.get("libelle")): o.get("code") for o in options}
    codes = {o.get("code") for o in options}
    if defaut in codes:
        return defaut
    if correspondances.normaliser(defaut) in par_libelle and defaut not in (None, ""):
        return par_libelle[correspondances.normaliser(defaut)]
    if defaut not in (None, ""):
        return next((par_libelle[n] for n in NEUTRES if n in par_libelle), None)
    return options[0].get("code") if len(options) == 1 else None


def _libelle_table(table, colonne_id, colonne_texte, identifiant, colonne_code=None):
    if identifiant in (None, ""):
        return "", ""
    code = f", {colonne_code}" if colonne_code else ", NULL"
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT {colonne_texte}{code} FROM {table} WHERE {colonne_id} = %s", [identifiant])
        ligne = cursor.fetchone()
    return (_texte(ligne[0]), _texte(ligne[1])) if ligne else ("", "")


def _corps_client(idclient, formulaire):
    client = _client_oreole(idclient)
    champs = {c.get("champ"): c for c in formulaire.get("client") or []}
    manque = []
    corps = {"controleUnicite": False, "nom": client["nom"], "mobile": _mobile(client["mobile"]), "mobileIndicatif": "+225"}
    if client["morale"]:
        corps["typeClient"] = TYPES_PERSONNE_MORALE.get(client["idqualite"], "ENTREPRISE")
        corps["nom"] = " ".join(p for p in (client["nom"], client["prenoms"]) if p)
    else:
        corps["typeClient"] = "PARTICULIER"
        corps["prenoms"] = client["prenoms"]
        if "genre" in champs:
            genre = _code("civilite", client["idqualite"], client["qualite"], client["code_qualite"], champs["genre"])
            if not genre and client["idqualite"] is None:
                manque.append("la civilité du souscripteur, absente de sa fiche")
            elif not genre:
                manque.append(f"la civilité « {client['qualite']} » du client (Correspondances NSIA)")
            corps["genre"] = genre or ""
        if "prenoms" in champs and champs["prenoms"].get("obligatoire") and not client["prenoms"]:
            manque.append("les prénoms du client")
    if not corps["nom"]:
        manque.append("le nom du client")
    if "mobile" in champs and champs["mobile"].get("obligatoire") and len(corps["mobile"]) < 8:
        manque.append("le numéro de mobile du client")
    return corps, manque


def _champs_risque(vehicule, choix, formulaire):
    """Champs du véhicule envoyés à NSIA : saisie du devis pour FOURNIS, choix du panneau NSIA pour le reste."""
    par_variable = {c.get("variable"): c for c in formulaire.get("risque") or []}
    v = vehicule or {}
    champs, manque, signales = {}, [], set()

    def code(liste, cle_id, table, colonne_id, colonne_texte, colonne_code, variable, libelle_manque):
        if variable not in par_variable:
            return
        libelle, code_oreole = _libelle_table(table, colonne_id, colonne_texte, v.get(cle_id), colonne_code)
        trouve = _code(liste, v.get(cle_id), libelle or v.get(f"{cle_id}_libelle"), code_oreole, par_variable[variable])
        if trouve:
            champs[variable] = trouve
        else:
            signales.add(variable)
            manque.append(f"{libelle_manque} « {libelle or 'non renseigné'} » (Correspondances NSIA)")

    code("genre", "idgenre", "stdgenrevehicule", "idgenre", "libellegenre", "codegenre", "genre", "le genre")
    code("energie", "idenergie", "stdenergie", "idenergie", "libelle", "codeenergie", "energie", "l'énergie")
    code("marque", "idmarque", "stdmarque", "idmarque", "libellemarque", None, "marque", "la marque")
    simples = {
        "immatriculation": _texte(v.get("immatriculation")).upper(),
        "puissance": str(_entier(v.get("puissance"))) if _entier(v.get("puissance")) else "",
        "nombrePlace": str(_entier(v.get("nombrePlace"))) if _entier(v.get("nombrePlace")) else "",
        "valeurNeuf": str(_entier(v.get("valeurNeuf"))),
        "valeurDeclaree": str(_entier(v.get("valeurDeclaree"))),
        "Valeuraccessoires": str(_entier(v.get("valeurAccessoires"))),
        "dateCirculation": _texte(v.get("dateCirculation"))[:10],
        "remorque": "OUI" if v.get("remorque") else "NON",
        "ChargeUtiles": str(_entier(v.get("chargeUtile"))) if _entier(v.get("chargeUtile")) else "",
    }
    for variable, valeur in simples.items():
        if variable in par_variable:
            champs[variable] = valeur
    for variable, valeur in (choix or {}).items():
        if variable in par_variable and variable not in FOURNIS:
            champs[variable] = _texte(valeur)
    for variable, champ in par_variable.items():
        if variable not in champs or (champ.get("options") and champs[variable] not in {o.get("code") for o in champ["options"]}
                                      and variable not in ("genre", "energie", "marque")):
            defaut = valeur_par_defaut(champ)
            if defaut is not None:
                champs[variable] = defaut
            elif variable in champs and not champs[variable]:
                del champs[variable]
        if champ.get("obligatoire") and champs.get(variable, "") == "" and variable not in signales:
            manque.append(f"« {(champ.get('libelle') or variable).strip()} »")
    return champs, manque


def _aujourdhui():
    return date.today()


DATE_EFFET_PASSEE = "La date d'effet ne peut pas précéder aujourd'hui pour NSIA."


def _periode(periode):
    effet, expiration = _date(periode.get("dateEffet")), _date(periode.get("dateExpiration"))
    if not effet or not expiration or expiration < effet:
        raise ErreurCotation("Dates d'effet et d'expiration à vérifier.")
    # Guide de la passerelle NSIA : la date d'effet ne peut pas être antérieure au jour de la demande
    if effet < _aujourdhui():
        raise ErreurCotation(DATE_EFFET_PASSEE)
    mois = DUREES_MOIS.get(_entier(periode.get("dureeId")))
    corps = {"dateEffet": effet.isoformat(), "dateExpiration": expiration.isoformat()}
    if mois:
        corps.update(duree=mois, unite="MOIS")
    else:
        corps.update(duree=(expiration - effet).days + 1, unite="JOUR")
    return corps


def _offre(offres, code_offre, garanties_choisies):
    offre = next((o for o in offres or [] if o.get("code") == code_offre), None)
    if offre is None:
        raise ErreurCotation("Choisissez l'offre NSIA.")
    if not offre.get("combinaisonGarantie"):
        return offre, []
    obligatoires = [g["code"] for g in offre.get("garanties") or [] if g.get("obligatoire")]
    permises = {g["code"] for g in offre.get("garanties") or []}
    choisies = [c for c in garanties_choisies or [] if c in permises and c not in obligatoires]
    return offre, obligatoires + choisies


# ------------------------------------------------------------------ vues
def preparation(categorie, idclient=None, idmarque=None, utilisateur=None):
    """Ce que l'écran Auto doit savoir avant de coter : passerelle utilisable, offres NSIA et champs à choisir."""
    cfg = configuration()
    produit = produit_de(categorie)
    base = {"categorie": _texte(categorie), "produit": produit, "environnement": cfg.environnement,
            "disponible": cfg.utilisable, "ecritures": cfg.ecritures}
    if not produit:
        return {**base, "applicable": False, "raison": "Catégorie non cotée par la passerelle NSIA."}
    if not cfg.utilisable:
        return {**base, "applicable": False, "raison": "Passerelle NSIA fermée."}
    client = None
    if idclient:
        try:
            client = _client_oreole(idclient)
        except ErreurCotation:
            client = None
    genre_client = "entreprise" if client and client["morale"] else "particulier"
    try:
        formulaire, offres = _formulaire_et_offres(produit, _texte(categorie), genre_client, utilisateur=utilisateur)
    except passerelle.ErreurNsia as erreur:
        return {**base, "applicable": False, "panne": erreur.indisponible, "raison": erreur.message}
    except ErreurCotation as erreur:
        return {**base, "applicable": False, "raison": erreur.message}
    marque = ""
    if idmarque:
        champ_marque = next((c for c in formulaire.get("risque") or [] if c.get("variable") == "marque"), None)
        libelle, _ = _libelle_table("stdmarque", "idmarque", "libellemarque", idmarque)
        marque = _code("marque", idmarque, libelle, "", champ_marque) or ""
    # Civilité exigée par NSIA mais absente de la fiche du particulier : l'écran du devis la fait choisir
    demande_genre = any(c.get("champ") == "genre" for c in formulaire.get("client") or [])
    civilite_manquante = bool(client) and not client["morale"] and demande_genre and client["idqualite"] is None
    return {
        **base, "applicable": True, "type_client": genre_client, "marque": marque, "civilite_manquante": civilite_manquante,
        "offres": [_vue_offre(o) for o in offres or []],
        "champs": [_vue_champ(c, marque) for c in formulaire.get("risque") or [] if c.get("variable") not in FOURNIS],
    }


def vue(cotation):
    if cotation is None:
        return None
    entier = lambda m: int(m) if m == int(m) else float(m)  # noqa: E731
    bareme = _bareme((cotation.choix or {}).get("bareme_oreole"))
    return {
        "id": cotation.pk, "environnement": cotation.environnement, "police": cotation.police, "avenant": cotation.avenant,
        "client_nsia": cotation.client_nsia, "identifiant_risque": cotation.identifiant_risque, "produit": cotation.produit,
        "categorie": cotation.categorie, "offre": cotation.offre, "libelle_offre": cotation.libelle_offre,
        "garanties": cotation.garanties, "choix": _choix_public(cotation.choix), "iddevis": cotation.iddevis,
        "prime_nette": entier(cotation.prime_nette), "accessoires": entier(cotation.accessoires_compagnie + cotation.accessoires_courtier),
        "accessoires_compagnie": entier(cotation.accessoires_compagnie), "accessoires_courtier": entier(cotation.accessoires_courtier),
        "taxes": entier(cotation.taxes), "fga": entier(cotation.fga), "cedeao": entier(cotation.cedeao),
        "prime_ttc": entier(cotation.prime_ttc), "messages": cotation.messages,
        "bareme_oreole": bareme, "ecart": entier(cotation.prime_ttc - bareme) if bareme is not None else None,
        "date_effet": cotation.date_effet, "date_expiration": cotation.date_expiration,
        "date_cotation": cotation.date_cotation, "operateur": cotation.operateur,
        "flotte": bool((cotation.choix or {}).get("flotte")),
        "risques": [{c: r.get(c) for c in ("cle", "categorie", "offre", "libelle_offre", "prime_nette", "prime_ttc")}
                    for r in (cotation.choix or {}).get("risques") or [] if isinstance(r, dict)],
        "emission": _emission_publique((cotation.choix or {}).get("emission")),
    }


def _choix_public(choix):
    """Choix renvoyés à l'écran : sans le corps envoyé à NSIA ni les saisies de l'émission (données du client)."""
    return {cle: valeur for cle, valeur in (choix or {}).items()
            if cle not in CHOIX_INTERNES + CHOIX_GARDES + ("risques",)}


def _emission_publique(emission):
    if not isinstance(emission, dict) or not emission:
        return None
    return {cle: emission.get(cle) for cle in ("police", "policy_number", "avenant", "client", "date", "etat", "message")
            if emission.get(cle) not in (None, "")} or None


def derniere(iddevis):
    """Dernière cotation NSIA rattachée à un devis OREOLE (environnement en cours)."""
    if not iddevis:
        return None
    return (CotationNsia.objects.filter(iddevis=iddevis, environnement=configuration().environnement)
            .order_by("-date_cotation").first())


def _auteur(utilisateur):
    if utilisateur is None:
        return None, ""
    nom = (getattr(utilisateur, "name", "") or (utilisateur.get_full_name() if hasattr(utilisateur, "get_full_name") else "")
           or getattr(utilisateur, "email", "") or "")
    return getattr(utilisateur, "pk", None), str(nom)[:150]


def montants(donnees):
    """Montants d'une réponse de cotation NSIA ; CEDEAO = TTC moins la somme des montants détaillés (jamais négative)."""
    prime_nette = _montant(donnees.get("primeNette"))
    acc_compagnie = _montant(donnees.get("accessoiresCompagnie"))
    acc_courtier = _montant(donnees.get("accessoiresCourtier"))
    taxes = _montant(donnees.get("taxes"))
    fga = _montant(donnees.get("fga"))
    ttc = _montant(donnees.get("primeTtc"))
    ecart = ttc - (prime_nette + acc_compagnie + acc_courtier + taxes + fga)
    return {"prime_nette": prime_nette, "accessoires_compagnie": acc_compagnie, "accessoires_courtier": acc_courtier,
            "taxes": taxes, "fga": fga, "cedeao": ecart if ecart > 0 else Decimal(0), "prime_ttc": ttc}


MAX_VEHICULES = 200
# Données de la cotation gardées pour l'émission et jamais renvoyées à l'écran (vue)
CHOIX_INTERNES = ("corps",)
# Saisies de l'émission (nsia/emission.py) : gardées d'une cotation à la suivante
CHOIX_GARDES = ("emission_saisie", "emission_pieces", "emission")


def cle_vehicule(valeur):
    """Immatriculation réduite (lettres et chiffres en majuscules), comme production/documents_auto.py."""
    return re.sub(r"[^A-Z0-9]", "", _texte(valeur).upper())


def _elements(donnees):
    """Véhicules à coter : ceux de la flotte (donnees["vehicules"]), sinon le véhicule du devis mono."""
    if isinstance(donnees.get("vehicules"), list):
        return [v for v in donnees["vehicules"] if isinstance(v, dict)], True
    return [{"categorie": donnees.get("categorie"), "vehicule": donnees.get("vehicule"), "offre": donnees.get("offre"),
             "garanties": donnees.get("garanties"), "choix": donnees.get("choix")}], False


def _identifiants(reprise):
    """Identifiants NSIA des risques d'une flotte déjà cotée, par immatriculation : un recalcul modifie les mêmes risques."""
    if reprise is None:
        return {}
    risques = (reprise.choix or {}).get("risques")
    if isinstance(risques, list):
        return {cle_vehicule(r.get("cle")): r.get("identifiant") or "" for r in risques if isinstance(r, dict)}
    return {}


def avec_libelles(message, corps, mode):
    """Refus de NSIA par champ (« pieceIdentite : Pièce d'identité requise ») avec les libellés du formulaire NSIA de la
    cotation ou de l'émission (« « PIÈCE D'IDENTITÉ » : Pièce d'identité requise »)."""
    libelles = {}
    client = corps.get("client") or {}
    type_client = "particulier" if _texte(client.get("typeClient")).upper() == "PARTICULIER" else "entreprise"
    for risque in corps.get("risques") or []:
        formulaire = referentiels.formulaire(corps.get("produit"), risque.get("categorie"), type_client, mode) or {}
        libelles.update({c.get("champ"): c.get("libelle") for c in formulaire.get("client") or [] if c.get("champ")})
        libelles.update({c.get("variable"): c.get("libelle") for c in formulaire.get("risque") or [] if c.get("variable")})
    for nom, libelle in sorted(libelles.items(), key=lambda paire: -len(paire[0])):
        if _texte(libelle):
            message = re.sub(rf"(?<![\w«]){re.escape(nom)}(?=\s*:)", lambda _, texte=_texte(libelle): f"« {texte} »", message)
    return message


def coter(donnees, utilisateur=None):
    """Demande le prix à NSIA (création ou modification du devis NSIA) et garde la cotation. Un devis flotte envoie tous
    ses véhicules dans la même cotation (un risque par véhicule, chacun avec sa catégorie, son offre et ses options) ;
    NSIA rend le prix de chacun et le total. Lève ErreurCotation (données à compléter, rien n'est envoyé) ou
    passerelle.ErreurNsia (refus, panne, accès, écritures fermées)."""
    cfg = configuration()
    elements, flotte = _elements(donnees)
    if not elements:
        raise ErreurCotation("Ajoutez au moins un véhicule.")
    if len(elements) > MAX_VEHICULES:
        raise ErreurCotation(f"Une cotation NSIA compte au plus {MAX_VEHICULES} véhicules.")
    hors = [_texte((e.get("vehicule") or {}).get("immatriculation")) or _texte(e.get("categorie"))
            for e in elements if not produit_de(e.get("categorie"))]
    if hors:
        raise ErreurCotation("Catégorie non cotée par la passerelle NSIA" + (f" : {', '.join(hors)}." if flotte else "."))
    produits = {produit_de(e.get("categorie")) for e in elements}
    if len(produits) > 1:
        raise ErreurCotation("Flotte de voitures et de deux-roues : NSIA cote un produit à la fois.")
    produit = produits.pop()
    idclient = donnees.get("idclient")
    if not idclient:
        raise ErreurCotation("Choisissez le client.")
    iddevis = _entier(donnees.get("iddevis")) or None
    genre_client = type_client(idclient)

    # Numéro du devis NSIA et identifiants des risques repris de la cotation gardée ici, jamais de la demande
    reprise = _cotation_a_reprendre(cfg, _texte(donnees.get("police")), iddevis, utilisateur)
    if reprise is not None and ((reprise.choix or {}).get("emission") or {}).get("police"):
        raise ErreurCotation("La police NSIA de ce devis est émise : il ne se recote plus.")
    identifiants = _identifiants(reprise)
    client, risques, details, manque, vus = None, [], [], [], set()
    for element in elements:
        categorie = _texte(element.get("categorie"))
        formulaire, offres = _formulaire_et_offres(produit, categorie, genre_client, utilisateur=utilisateur)
        if client is None:
            client, manque_client = _corps_client(idclient, formulaire)
            manque += manque_client
        champs, manque_risque = _champs_risque(element.get("vehicule"), element.get("choix"), formulaire)
        immat = champs.get("immatriculation") or _texte((element.get("vehicule") or {}).get("immatriculation")).upper()
        prefixe = f"{immat or 'véhicule sans immatriculation'} : " if flotte else ""
        if flotte and cle_vehicule(immat) in vus:
            raise ErreurCotation(f"Le véhicule {immat} figure deux fois dans la flotte.")
        vus.add(cle_vehicule(immat))
        try:
            offre, garanties = _offre(offres, _texte(element.get("offre")), element.get("garanties"))
        except ErreurCotation as erreur:
            raise ErreurCotation(prefixe + erreur.message) from None
        manque += [prefixe + m for m in manque_risque]
        # Mono : le seul risque du devis NSIA, même si l'immatriculation a été corrigée ; flotte : par immatriculation
        identifiant = identifiants.get(cle_vehicule(immat), "") if flotte else (reprise.identifiant_risque if reprise else "")
        risques.append({"identifiant": identifiant, "categorie": categorie, "offre": offre["code"], "champs": champs,
                        "garanties": garanties})
        details.append({"cle": immat, "categorie": categorie, "offre": offre["code"],
                         "libelle_offre": (offre.get("libelle") or "").strip()[:150], "garanties_choisies": garanties,
                         "champs": {k: v for k, v in champs.items() if k not in FOURNIS}})
    if manque:
        raise ErreurCotation("À compléter pour la cotation NSIA : " + ", ".join(manque) + ".", champs=manque)

    corps = {"police": reprise.police if reprise else "", "produit": produit, "client": client,
             "periode": _periode(donnees.get("periode") or {}), "risques": risques}
    if cfg.intermediaire:
        corps["intermediaire"] = cfg.intermediaire

    try:
        reponse = passerelle.appeler("auto.cotation", "POST", "/api/produit/cotation", corps=corps, ecriture=True,
                                     objet="devis", idobjet=iddevis, utilisateur=utilisateur)
    except passerelle.NsiaRefus as erreur:
        erreur.message = avec_libelles(erreur.message, corps, "cotation")
        raise
    data = reponse.data or {}
    if not data.get("police"):
        raise passerelle.NsiaIndisponible("NSIA n'a pas rendu de numéro de devis.", echange=reponse.echange)
    rendus = [r for r in data.get("risques") or [] if isinstance(r, dict)]
    par_cle = {cle_vehicule(r.get("cle") or (r.get("champs") or {}).get("immatriculation")): r for r in rendus}
    for rang, detail in enumerate(details):
        rendu = par_cle.get(cle_vehicule(detail["cle"])) or (rendus[rang] if rang < len(rendus) else {})
        detail.update(identifiant=_texte(rendu.get("identifiant")), garanties=rendu.get("garanties") or detail["garanties_choisies"],
                      prime_nette=float(_montant(rendu.get("primeNette"))), prime_ttc=float(_montant(rendu.get("primeTtc"))))
    # Corps gardé pour l'émission (même corps, guide NSIA) : numéro du devis NSIA et identifiants des risques reçus
    garde = copy.deepcopy(corps)
    garde["police"] = _texte(data["police"])
    for rang, detail in enumerate(details):
        garde["risques"][rang]["identifiant"] = detail["identifiant"]
    premier = details[0]
    choix = {"champs": premier["champs"], "garanties": premier["garanties_choisies"], "corps": garde}
    if flotte:
        choix.update(flotte=True, risques=details)
    valeurs = {
        "avenant": _texte(data.get("avenant")), "client_nsia": _texte(data.get("client")),
        "identifiant_risque": "" if flotte else premier["identifiant"], "produit": produit, "categorie": premier["categorie"],
        "offre": premier["offre"], "libelle_offre": f"Flotte de {len(details)} véhicules" if flotte else premier["libelle_offre"],
        "garanties": [] if flotte else premier["garanties"], "choix": choix,
        "date_effet": _date(data.get("dateEffet")), "date_expiration": _date(data.get("dateExpiration")),
        "messages": data.get("messages") or [], "idechange": reponse.echange, **montants(data),
    }
    if iddevis:
        valeurs["iddevis"] = iddevis
    return _enregistrer(cfg, _texte(data["police"]), valeurs, utilisateur)


def _verifier_proprietaire(cotation, iddevis, utilisateur):
    """Une cotation rattachée ne sert qu'à son devis ; pas encore rattachée, qu'à l'opérateur qui l'a demandée."""
    if cotation.iddevis:
        if cotation.iddevis != iddevis:
            raise ErreurCotation("Cette cotation NSIA appartient à un autre devis.")
    elif cotation.idoperateur != getattr(utilisateur, "pk", None):
        raise ErreurCotation("Cette cotation NSIA appartient à un autre utilisateur.")


def _cotation_a_reprendre(cfg, police_demandee, iddevis, utilisateur):
    """Devis NSIA à recalculer : celui de la demande s'il est à ce devis OREOLE ou à cet opérateur, sinon le dernier du
    devis. Un numéro inconnu ici (autre environnement) n'est jamais envoyé : NSIA ouvre alors un nouveau devis."""
    precedente = derniere(iddevis) if iddevis else None
    if not police_demandee:
        return precedente
    existante = CotationNsia.objects.filter(environnement=cfg.environnement, police=police_demandee).first()
    if existante is None:
        return precedente
    _verifier_proprietaire(existante, iddevis, utilisateur)
    return existante


def _enregistrer(cfg, police, valeurs, utilisateur):
    """Cotation gardée par numéro NSIA ; l'auteur est celui de la première demande, jamais remplacé par un recalcul."""
    cotation = CotationNsia.objects.filter(environnement=cfg.environnement, police=police).first()
    if cotation is None:
        idoperateur, operateur = _auteur(utilisateur)
        cotation = CotationNsia(environnement=cfg.environnement, police=police, idoperateur=idoperateur, operateur=operateur)
    gardes = {cle: valeur for cle, valeur in (cotation.choix or {}).items() if cle in CHOIX_GARDES}
    for champ, valeur in valeurs.items():
        setattr(cotation, champ, valeur)
    if gardes:
        cotation.choix = {**(cotation.choix or {}), **gardes}
    cotation.save()
    return cotation


def _bareme(valeur):
    """Prime TTC du barème OREOLE envoyée par l'écran (entier positif), sinon None."""
    montant = _entier(valeur) if valeur not in (None, "") else 0
    return montant if 0 < montant < 10**12 else None


def rattacher(pk, iddevis, utilisateur=None, bareme_oreole=None):
    """Devis OREOLE enregistré : sa cotation NSIA lui est rattachée (recalculs suivants sur le même devis NSIA). Avec
    elle, la prime TTC que le barème OREOLE donnait pour la même saisie : l'écart s'affiche sur les fiches. Un recalcul
    chez NSIA l'efface (coter), l'enregistrement suivant du devis la remet. Flotte : le prix NSIA est imposé au devis
    ici, véhicule par véhicule (nsia/imposition.py) ; en mono, l'écran l'impose à l'enregistrement (correction du devis)."""
    cotation = CotationNsia.objects.filter(pk=pk).first()
    if cotation is None or cotation.produit not in set(CATEGORIES.values()):
        raise ErreurCotation("Cotation NSIA introuvable.")
    if (cotation.choix or {}).get("flotte"):
        from django.db import transaction

        from .imposition import imposer_flotte

        if cotation.iddevis and cotation.iddevis != iddevis:
            raise ErreurCotation("Cette cotation NSIA appartient à un autre devis.")
        if not cotation.iddevis:
            _verifier_proprietaire(cotation, iddevis, utilisateur)
        with transaction.atomic(), connection.cursor() as cursor:
            cotation.iddevis = iddevis
            bareme = _bareme(bareme_oreole)
            if bareme is None:
                # TTC du barème OREOLE : celle que l'enregistrement de la flotte vient de totaliser, avant imposition
                cursor.execute("SELECT primettc, COALESCE(primeimposee, FALSE) FROM stddevis WHERE iddevis = %s", [iddevis])
                ligne = cursor.fetchone()
                if ligne and ligne[0] and not ligne[1]:
                    bareme = _bareme(ligne[0])
            if bareme is not None:
                cotation.choix = {**(cotation.choix or {}), "bareme_oreole": bareme}
            cotation.save(update_fields=["iddevis", "choix"])
            imposer_flotte(cursor, iddevis, cotation)
        return cotation
    champs = []
    if not (cotation.iddevis and cotation.iddevis == iddevis):
        _verifier_proprietaire(cotation, iddevis, utilisateur)
        cotation.iddevis = iddevis
        champs.append("iddevis")
    bareme = _bareme(bareme_oreole)
    if bareme is not None and (cotation.choix or {}).get("bareme_oreole") != bareme:
        cotation.choix = {**(cotation.choix or {}), "bareme_oreole": bareme}
        champs.append("choix")
    if champs:
        cotation.save(update_fields=champs)
    return cotation
