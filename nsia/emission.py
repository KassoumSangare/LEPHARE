"""
Émission des polices chez NSIA à la confirmation d'un devis coté par NSIA (Auto mono et flotte, Voyage).

Décisions prises le 2026-12-25 (demande « implémente le parcours de toutes les branches de production impactées par
l'API », sans réponse de NSIA sur ces points) :
- l'émission précède la confirmation OREOLE, dans la même action (production/views.py, create_contract) : NSIA refuse
  la police (données, règle métier) ou il manque une donnée exigée à l'émission : le devis n'est pas confirmé et l'écran
  dit quoi compléter ; NSIA ne répond pas : le contrat OREOLE est créé et la police NSIA reste « à émettre », depuis la
  fiche du contrat (même règle que la cotation : bascule temporaire sur OREOLE, signalée) ;
- les deux numéros sont gardés : celui d'OREOLE (numéro de police du contrat) et celui de NSIA, inscrit comme
  « N° de police compagnie » du devis (recopié sur le contrat par sp_confirmation_devis) et du contrat ;
- l'émission n'est jamais faite sans le réglage du serveur NSIA_EMISSIONS (nsia/config.py), en plus des écritures :
  fermée, la confirmation se fait dans OREOLE seul et la fiche le dit ;
- NSIA ne dédoublonne pas (recette du 2026-12-25 : même devis Voyage souscrit deux fois = deux polices ; même requestId
  = deux devis Auto) : une émission à la fois par devis (verrou PostgreSQL), état « envoi » gardé avant l'appel, et une
  demande restée sans réponse sûre (délai dépassé, connexion coupée, erreur du serveur de NSIA) devient « à vérifier » :
  Voyage, la police est cherchée chez NSIA (polices du compte, même passeport et mêmes dates) avant toute nouvelle
  souscription ; Auto (aucune lecture de police chez NSIA EVO), renvoi seulement quand l'utilisateur dit avoir vérifié
  auprès de NSIA que la police n'existe pas (journal d'audit).

Auto : POST /api/produit/contrat, « même corps » que la cotation (guide, étape 4), avec le numéro du devis NSIA et les
champs que le formulaire NSIA d'émission ajoute (client : date de naissance, activité, ville, adresse, e-mail… ;
véhicule : carrosserie, couleur, nom sur la carte grise, pièces). Ils sont pris de la fiche du client, du véhicule du
devis et de ses pièces (carte grise du devis, carte d'identité du client), sinon de la saisie faite à la confirmation
(gardée avec la cotation, jamais sur la fiche). Fichiers envoyés en data:…;base64, comme les autres pièces de la passerelle.
"""

import base64
import copy
import logging
import posixpath
import uuid
from contextlib import contextmanager
from datetime import datetime
from decimal import Decimal

from django.db import DatabaseError, connection, transaction
from django.utils import timezone

from . import correspondances, passerelle, referentiels, voyage
from .auto import CATEGORIES, ErreurCotation, avec_libelles, cle_vehicule, montants
from .config import configuration
from .models import CotationNsia

logger = logging.getLogger(__name__)

PRODUITS_AUTO = set(CATEGORIES.values())
TAILLE_MAX_MO = 10
# Champs NSIA d'émission pris de la fiche du client OREOLE (stdclient)
CLIENT_FICHE = {"dateNaissance": "datenaissance", "email": "email", "adresse": "adresse1", "adressePostale": "adresse2",
                "telephone": "telephone"}
CLIENT_LISTES = {"ville": ("ville", "idville"), "activite": ("activite", "idprofession")}
EN_ATTENTE, FERMEE, EMISE = "en_attente", "fermee", "emise"
# Demande d'émission partie (état gardé avant l'envoi) ; partie sans réponse sûre : NSIA a pu émettre la police. NSIA ne
# dédoublonne pas (recette du 2026-12-25 : même devis Voyage souscrit deux fois = deux polices ; même requestId = deux
# devis Auto) : une telle demande n'est jamais renvoyée sans vérification
ENVOI, A_VERIFIER = "envoi", "a_verifier"
# Police Voyage émise dont le numéro ou le certificat n'a pas pu être lu juste après : relus au prochain essai ;
# retrouvée chez NSIA en plusieurs exemplaires après une souscription sans réponse : doublons à faire annuler par NSIA
A_COMPLETER, A_SIGNALER = "a_completer", "a_signaler"
CLE_VERROU = 74210  # pg_try_advisory_lock(CLE_VERROU, id de la cotation) : une émission à la fois par devis NSIA


class EmissionAVerifier(ErreurCotation):
    """Police peut-être émise chez NSIA (demande précédente restée sans réponse sûre) : rien n'est renvoyé."""


def ouverte(cfg=None):
    cfg = cfg or configuration()
    return cfg.utilisable and cfg.ecritures and cfg.emissions


@contextmanager
def verrou_emission(cotation):
    """Une seule émission à la fois pour un devis NSIA, même entre deux processus du serveur (double clic, deux onglets) :
    verrou de session PostgreSQL, rendu à la fin quoi qu'il arrive."""
    if connection.vendor != "postgresql":
        yield
        return
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_lock(%s, %s)", [CLE_VERROU, cotation.pk])
        pris = cursor.fetchone()[0]
    if not pris:
        raise ErreurCotation("Émission NSIA déjà en cours pour ce devis : patientez quelques secondes puis rouvrez la fiche.")
    try:
        yield
    finally:
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_unlock(%s, %s)", [CLE_VERROU, cotation.pk])


def incertaine(emission):
    """Demande d'émission partie dont l'issue n'est pas connue (réponse incertaine, ou serveur arrêté pendant l'envoi)."""
    return (emission or {}).get("etat") in (ENVOI, A_VERIFIER)


def _quand(iso):
    try:
        return f"{timezone.localtime(datetime.fromisoformat(iso)):%d/%m/%Y à %H h %M}"
    except (TypeError, ValueError):
        return ""


def marquer_envoi(cotation):
    """Juste avant d'envoyer la demande d'émission : état gardé (un arrêt brutal du serveur la laisse « à vérifier »).
    Rend l'état d'avant, remis si la demande échoue sans avoir pu être faite."""
    precedent = dict((cotation.choix or {}).get("emission") or {})
    _garder(cotation, {**{c: v for c, v in precedent.items() if c not in ("etat", "message")}, "etat": ENVOI,
                       "envoi": timezone.now().isoformat()})
    return precedent


def apres_echec(cotation, precedent, erreur):
    """Demande d'émission en échec : peut-être faite par NSIA (réponse incertaine) = « à vérifier », sinon état d'avant."""
    if getattr(erreur, "incertaine", False):
        envoi = ((cotation.choix or {}).get("emission") or {}).get("envoi") or timezone.now().isoformat()
        _garder(cotation, {**{c: v for c, v in precedent.items() if c not in ("etat", "message")}, "etat": A_VERIFIER,
                           "envoi": envoi, "message": f"Demande d'émission du {_quand(envoi)} restée sans réponse sûre de "
                                                      f"NSIA ({erreur.message.rstrip('.')}) : la police a pu être émise."})
    else:
        _garder(cotation, precedent)


def cotation_du_devis(iddevis):
    """Dernière cotation NSIA du devis (Auto ou Voyage), environnement en cours."""
    if not iddevis:
        return None
    return (CotationNsia.objects.filter(iddevis=iddevis, environnement=configuration().environnement)
            .order_by("-date_cotation", "-id").first())


def _texte(valeur):
    return str(valeur if valeur is not None else "").strip()


# ------------------------------------------------------------------ champs de l'émission Auto
def _type_formulaire(corps):
    return "particulier" if _texte((corps.get("client") or {}).get("typeClient")).upper() == "PARTICULIER" else "entreprise"


def _champs_en_plus(produit, categorie, type_client):
    """Champs que le formulaire NSIA d'émission ajoute à celui de la cotation (client, véhicule)."""
    contrat = referentiels.formulaire(produit, categorie, type_client, "contrat")
    cotation = referentiels.formulaire(produit, categorie, type_client, "cotation") or {}
    if contrat is None:
        referentiels.lire_categorie(produit, categorie)
        contrat = referentiels.formulaire(produit, categorie, type_client, "contrat")
        cotation = referentiels.formulaire(produit, categorie, type_client, "cotation") or {}
    if contrat is None:
        raise ErreurCotation("Formulaire NSIA d'émission introuvable pour cette catégorie.")
    deja_client = {c.get("champ") for c in cotation.get("client") or []}
    deja_risque = {c.get("variable") for c in cotation.get("risque") or []}
    client = [c for c in contrat.get("client") or [] if c.get("champ") and c.get("champ") not in deja_client]
    risque = [c for c in contrat.get("risque") or [] if c.get("variable") and c.get("variable") not in deja_risque]
    return client, risque


def _applicable(champ, valeurs):
    """Conditions du formulaire NSIA (preuve GPS si Gps = OUI, pièce d'identité d'un particulier…)."""
    for condition in champ.get("conditions") or []:
        valeur = _texte(valeurs.get(condition.get("champ")))
        attendue = _texte(condition.get("valeur"))
        operateur = _texte(condition.get("operateur")).lower()
        if operateur == "egal" and valeur != attendue:
            return False
        if operateur == "different" and valeur == attendue:
            return False
    return True


def _client_fiche(idclient):
    with connection.cursor() as cursor:
        cursor.execute("SELECT nom, prenoms, datenaissance, email, adresse1, adresse2, telephone, idville, idprofession "
                       "FROM stdclient WHERE idclient = %s", [idclient])
        ligne = cursor.fetchone()
    if not ligne:
        return {}
    cles = ("nom", "prenoms", "datenaissance", "email", "adresse1", "adresse2", "telephone", "idville", "idprofession")
    return dict(zip(cles, ligne))


def _vehicules_devis(iddevis):
    with connection.cursor() as cursor:
        cursor.execute("SELECT matricule, numchassis, idcarrosserie FROM stddevisdetail WHERE iddevis = %s ORDER BY iddevisdetail",
                       [iddevis])
        return {cle_vehicule(m): {"numchassis": _texte(c), "idcarrosserie": i} for m, c, i in cursor.fetchall()}


def _pieces_devis(iddevis, idclient):
    """Pièces déjà jointes : cartes grises du devis par véhicule, carte d'identité du client."""
    from production.models import DocumentAuto, DocumentClient

    cartes = {}
    for doc in DocumentAuto.objects.filter(iddevis=iddevis, type_document=DocumentAuto.CARTE_GRISE).select_related("piece").order_by("id"):
        cartes.setdefault(doc.matricule or "", []).append(doc.piece)
    identite = [d.piece for d in DocumentClient.objects.filter(idclient=idclient).select_related("piece").order_by("id")]
    return cartes, identite


def _code_liste(liste, identifiant, options):
    if identifiant in (None, ""):
        return ""
    code = correspondances.code_nsia(liste, identifiant)
    codes = {o.get("code") for o in options or []}
    return code if code and (not codes or code in codes) else ""


def _jour(valeur):
    if not valeur:
        return ""
    return (valeur.date() if hasattr(valeur, "hour") else valeur).isoformat()[:10]


def _vue_champ(champ, cle, valeur, source, fichier=None):
    return {"cle": cle, "libelle": (champ.get("libelle") or cle).strip(), "type": champ.get("type") or "text",
            "obligatoire": bool(champ.get("obligatoire")), "valeur": valeur, "source": source,
            "options": [{"code": o.get("code"), "libelle": o.get("libelle") or o.get("code")} for o in champ.get("options") or []],
            "extensions": champ.get("extensions") or [], "fichier": fichier}


def champs_auto(cotation):
    """Champs NSIA de l'émission avec leur valeur (fiche, devis, pièces, saisie) et ce qui manque."""
    choix = cotation.choix or {}
    corps = choix.get("corps")
    if not isinstance(corps, dict) or not corps.get("risques"):
        raise ErreurCotation("Cotation NSIA antérieure à l'émission : rouvrez le devis et enregistrez-le pour le coter de nouveau.")
    type_client = _type_formulaire(corps)
    saisie = choix.get("emission_saisie") or {}
    pieces_saisies = choix.get("emission_pieces") or {}
    fiche = _client_fiche(_idclient(cotation))
    vehicules = _vehicules_devis(cotation.iddevis)
    cartes, identite = _pieces_devis(cotation.iddevis, _idclient(cotation))
    flotte = bool(choix.get("flotte"))
    manques, client_vue, risques_vue = [], [], []
    valeurs_client = {"typeClient": _texte((corps.get("client") or {}).get("typeClient")).upper()}
    nom_complet = " ".join(p for p in (_texte(fiche.get("nom")), _texte(fiche.get("prenoms"))) if p)

    client_champs = None
    for rang, risque in enumerate(corps["risques"]):
        champs_client, champs_risque = _champs_en_plus(corps["produit"], risque.get("categorie"), type_client)
        if client_champs is None:
            client_champs = champs_client
            for champ in champs_client:
                nom = champ["champ"]
                valeur, source = _texte((saisie.get("client") or {}).get(nom)), "saisie"
                if not valeur and nom in CLIENT_FICHE:
                    valeur, source = (_jour(fiche.get(CLIENT_FICHE[nom])) if nom == "dateNaissance"
                                      else _texte(fiche.get(CLIENT_FICHE[nom]))), "fiche"
                if not valeur and nom in CLIENT_LISTES:
                    liste, colonne = CLIENT_LISTES[nom]
                    valeur, source = _code_liste(liste, fiche.get(colonne), champ.get("options")), "fiche"
                valeurs_client[nom] = valeur
                client_vue.append(_vue_champ(champ, nom, valeur, source if valeur else ""))
                if champ.get("obligatoire") and not valeur:
                    manques.append(f"« {champ.get('libelle') or nom} » du client")
        cle = cle_vehicule((risque.get("champs") or {}).get("immatriculation"))
        vehicule = vehicules.get(cle) or (next(iter(vehicules.values()), {}) if not flotte else {})
        saisie_risque = (saisie.get("risques") or {}).get(cle) or {}
        valeurs = {**(risque.get("champs") or {}), **valeurs_client}
        vue_risque = []
        cartes_vehicule = cartes.get(cle if flotte else "", []) or (cartes.get(cle, []) if not flotte else [])
        for champ in champs_risque:
            variable = champ["variable"]
            fichier, valeur, source = None, _texte(saisie_risque.get(variable)), "saisie" if saisie_risque.get(variable) else ""
            if champ.get("type") == "file":
                piece_id = pieces_saisies.get(f"{cle}|{variable}") or pieces_saisies.get(f"*|{variable}")
                if piece_id:
                    fichier, source = {"piece": piece_id, "origine": "Pièce jointe à l'émission"}, "saisie"
                elif variable == "carteGriseRecto" and cartes_vehicule:
                    fichier, source = {"piece": cartes_vehicule[0].pk, "origine": "Carte grise du devis"}, "devis"
                elif variable == "carteGriseVerso" and len(cartes_vehicule) > 1:
                    fichier, source = {"piece": cartes_vehicule[1].pk, "origine": "Carte grise du devis"}, "devis"
                elif variable == "pieceIdentite" and identite:
                    fichier, source = {"piece": identite[0].pk, "origine": "Carte d'identité de la fiche du client"}, "fiche"
                valeur = "fichier" if fichier else ""
            elif not valeur:
                if variable == "numeroChassis":
                    valeur = _texte(vehicule.get("numchassis")).upper()
                elif variable == "carrosserie":
                    valeur = _code_liste("carrosserie", vehicule.get("idcarrosserie"), champ.get("options"))
                elif variable == "NomCarteGrises":
                    valeur = nom_complet
                elif variable == "AdresseAssures":
                    valeur = _texte(fiche.get("adresse1"))
                elif variable == "typePieceVehicule" and cartes_vehicule:
                    valeur = "CARTE_GRISE"
                elif variable == "typePieceIdentite" and identite:
                    valeur = "CNI"
                source = "devis" if valeur else ""
            valeurs[variable] = valeur
            vue_risque.append((champ, variable, valeur, source, fichier))
        visibles = []
        for champ, variable, valeur, source, fichier in vue_risque:
            if not _applicable(champ, valeurs):
                continue
            visibles.append(_vue_champ(champ, variable, "" if champ.get("type") == "file" else valeur, source, fichier))
            if champ.get("obligatoire") and not valeur:
                manques.append(f"« {champ.get('libelle') or variable} »" + (f" du véhicule {cle}" if flotte else ""))
        risques_vue.append({"cle": cle, "rang": rang, "champs": visibles})
    return {"type_client": type_client, "client": client_vue, "risques": risques_vue, "manques": manques}


def _idclient(cotation):
    with connection.cursor() as cursor:
        cursor.execute("SELECT idclient FROM stddevis WHERE iddevis = %s", [cotation.iddevis])
        ligne = cursor.fetchone()
    return ligne[0] if ligne else None


def _donnee_fichier(piece_id):
    from production.models import PieceJointe

    piece = PieceJointe.objects.filter(pk=piece_id).first()
    if piece is None or not piece.fichier:
        raise ErreurCotation("Une pièce jointe de l'émission est introuvable sur ce serveur : joignez-la de nouveau.")
    with piece.fichier.open("rb") as flux:
        contenu = flux.read()
    return f"data:{piece.type_fichier or 'application/octet-stream'};base64,{base64.b64encode(contenu).decode('ascii')}"


def corps_auto(cotation):
    """Corps de l'émission Auto : celui de la dernière cotation, numéro du devis NSIA et champs d'émission ajoutés."""
    etat = champs_auto(cotation)
    if etat["manques"]:
        raise ErreurCotation("À compléter pour l'émission NSIA : " + ", ".join(etat["manques"]) + ".", champs=etat["manques"])
    corps = copy.deepcopy((cotation.choix or {})["corps"])
    corps["police"] = cotation.police
    for champ in etat["client"]:
        if champ["valeur"]:
            corps["client"][champ["cle"]] = champ["valeur"]
    for vue_risque in etat["risques"]:
        risque = corps["risques"][vue_risque["rang"]]
        champs = risque.setdefault("champs", {})
        for champ in vue_risque["champs"]:
            if champ["type"] == "file" and champ.get("fichier"):
                # Pièces dans « fichiers » du risque, jamais dans ses champs : la recette refuse une pièce dans les champs
                # (« champ inconnu pour cette catégorie ») et la demande là (« risques[0].fichiers.pieceIdentite »), 2026-12-25
                risque.setdefault("fichiers", {})[champ["cle"]] = _donnee_fichier(champ["fichier"]["piece"])
            elif champ["valeur"]:
                champs[champ["cle"]] = champ["valeur"]
    return corps


# ------------------------------------------------------------------ saisie faite à la confirmation
def enregistrer_saisie(iddevis, donnees, fichiers):
    """Champs d'émission saisis (gardés avec la cotation, jamais envoyés à NSIA ici) ; fichiers en pièces jointes."""
    from production.documents_auto import _verifier_fichier
    from production.models import PieceJointe

    cotation = cotation_du_devis(iddevis)
    if cotation is None or cotation.produit not in PRODUITS_AUTO:
        raise ErreurCotation("Ce devis n'a pas de cotation NSIA Automobile.")
    if ((cotation.choix or {}).get("emission") or {}).get("police"):
        raise ErreurCotation("La police NSIA est déjà émise.")
    etat = champs_auto(cotation)
    permis_client = {c["cle"]: c for c in etat["client"]}
    permis_risques = {r["cle"]: {c["cle"]: c for c in r["champs"]} for r in etat["risques"]}
    saisie = copy.deepcopy((cotation.choix or {}).get("emission_saisie") or {})
    for nom, valeur in ((donnees or {}).get("client") or {}).items():
        champ = permis_client.get(nom)
        if champ is None or champ["type"] == "file":
            continue
        valeur = _texte(valeur)[:200]
        if champ["options"] and valeur and valeur not in {o["code"] for o in champ["options"]}:
            raise ErreurCotation(f"Valeur refusée pour « {champ['libelle']} ».")
        saisie.setdefault("client", {})[nom] = valeur
    for cle, valeurs in ((donnees or {}).get("risques") or {}).items():
        permis = permis_risques.get(cle_vehicule(cle))
        if permis is None or not isinstance(valeurs, dict):
            continue
        for variable, valeur in valeurs.items():
            champ = permis.get(variable)
            if champ is None or champ["type"] == "file":
                continue
            valeur = _texte(valeur)[:200]
            if champ["options"] and valeur and valeur not in {o["code"] for o in champ["options"]}:
                raise ErreurCotation(f"Valeur refusée pour « {champ['libelle']} ».")
            saisie.setdefault("risques", {}).setdefault(cle_vehicule(cle), {})[variable] = valeur
    pieces = dict((cotation.choix or {}).get("emission_pieces") or {})
    nouvelles = []
    for nom_champ, fichier in (fichiers or {}).items():
        cle, _, variable = str(nom_champ).partition("|")
        if cle == "*":  # même pièce pour tous les véhicules (pièce d'identité du client d'une flotte)
            demandee = any(permis.get(variable, {}).get("type") == "file" for permis in permis_risques.values())
        else:
            cle = cle_vehicule(cle)
            demandee = permis_risques.get(cle, {}).get(variable, {}).get("type") == "file"
        if not demandee:
            raise ErreurCotation("Pièce non demandée par NSIA pour ce devis.")
        reconnu, erreur = _verifier_fichier(fichier)
        if erreur:
            raise ErreurCotation(erreur)
        type_mime, extension = reconnu
        nouvelles.append((f"{cle}|{variable}", fichier, type_mime, extension))
    with transaction.atomic():
        for cle_piece, fichier, type_mime, extension in nouvelles:
            nom = posixpath.basename(str(fichier.name or "").replace("\\", "/"))[:200] or f"piece.{extension}"
            piece = PieceJointe(nom_original=nom, type_fichier=type_mime, taille=fichier.size)
            piece.fichier.save(f"nsia_{uuid.uuid4().hex}.{extension}", fichier, save=False)
            piece.save()
            pieces[cle_piece] = piece.pk
        cotation.choix = {**(cotation.choix or {}), "emission_saisie": saisie, "emission_pieces": pieces}
        cotation.save(update_fields=["choix"])
    return cotation


# ------------------------------------------------------------------ émission
def _prix_emission(cursor, cotation, data):
    """Prix rendu à l'émission différent de la cotation (à plus de 1 F) : NSIA fait la loi, il est imposé au devis."""
    nouveaux = montants(data)
    if not nouveaux["prime_ttc"] or abs(nouveaux["prime_ttc"] - Decimal(cotation.prime_ttc)) <= 1:
        return False
    from production.imposition_devis import imposer_primes

    for champ, valeur in nouveaux.items():
        setattr(cotation, champ, valeur)
    if (cotation.choix or {}).get("flotte"):
        from .imposition import imposer_flotte

        rendus = {cle_vehicule(r.get("cle") or (r.get("champs") or {}).get("immatriculation")): r
                  for r in data.get("risques") or [] if isinstance(r, dict)}
        risques = []
        for r in cotation.choix.get("risques") or []:
            rendu = rendus.get(cle_vehicule(r.get("cle"))) or {}
            risques.append({**r, "prime_nette": float(Decimal(str(rendu.get("primeNette") or 0))) or r.get("prime_nette"),
                            "prime_ttc": float(Decimal(str(rendu.get("primeTtc") or 0))) or r.get("prime_ttc")})
        cotation.choix = {**cotation.choix, "risques": risques}
        cotation.save()
        imposer_flotte(cursor, cotation.iddevis, cotation)
    else:
        cotation.save()
        imposer_primes(cursor, cotation.iddevis, cotation.prime_nette, cotation.prime_nette,
                       cotation.accessoires_compagnie + cotation.accessoires_courtier, cotation.taxes, cotation.fga,
                       cotation.cedeao, cotation.prime_ttc)
    return True


def _garder(cotation, emission):
    cotation.choix = {**(cotation.choix or {}), "emission": emission}
    cotation.save(update_fields=["choix"])


def emettre_auto(cotation, utilisateur=None, imposer_prix=True):
    corps = corps_auto(cotation)
    precedent = marquer_envoi(cotation)
    try:
        reponse = passerelle.appeler("auto.emission", "POST", "/api/produit/contrat", corps=corps, ecriture=True,
                                     objet="devis", idobjet=cotation.iddevis, utilisateur=utilisateur)
    except passerelle.ErreurNsia as erreur:
        if isinstance(erreur, passerelle.NsiaRefus):
            erreur.message = avec_libelles(erreur.message, corps, "contrat")
        apres_echec(cotation, precedent, erreur)
        raise
    data = reponse.data or {}
    police = _texte(data.get("police"))
    if not police:
        erreur = passerelle.NsiaIndisponible("NSIA a répondu sans le numéro de la police.", echange=reponse.echange,
                                             incertaine=True)
        apres_echec(cotation, precedent, erreur)
        raise erreur
    emission = {"etat": EMISE, "police": police[:50], "avenant": _texte(data.get("avenant"))[:50],
                "client": _texte(data.get("client"))[:40], "date": timezone.now().isoformat(), "echange": reponse.echange}
    _garder(cotation, emission)
    voyage.noter_police_compagnie(cotation.iddevis, police[:50])
    if data.get("primeTtc") not in (None, ""):
        if imposer_prix:
            with transaction.atomic(), connection.cursor() as cursor:
                if _prix_emission(cursor, cotation, data):
                    emission["message"] = "Prix NSIA de l'émission appliqué au devis."
        elif abs(montants(data)["prime_ttc"] - Decimal(cotation.prime_ttc)) > 1:
            emission["message"] = f"Prix NSIA à l'émission : {int(montants(data)['prime_ttc']):,} F TTC.".replace(",", " ")
        _garder(cotation, emission)
    return cotation


def emettre(iddevis, utilisateur=None, apres_confirmation=False, verifiee=False):
    """Police NSIA du devis (Auto ou Voyage), une émission à la fois par devis. Rend la cotation, ou None si le devis n'a
    pas été coté par NSIA. Demande précédente restée sans réponse sûre : Voyage, la police est d'abord cherchée chez
    NSIA ; Auto (aucune lecture de police chez NSIA EVO), EmissionAVerifier tant que l'utilisateur n'a pas dit l'avoir
    vérifiée auprès de NSIA (`verifiee`)."""
    cotation = cotation_du_devis(iddevis)
    if cotation is None:
        return None
    with verrou_emission(cotation):
        cotation.refresh_from_db()
        if cotation.produit == voyage.PRODUIT:
            return voyage.emettre(iddevis, utilisateur=utilisateur, cotation=cotation)
        emission = (cotation.choix or {}).get("emission") or {}
        if emission.get("police"):
            return cotation
        if incertaine(emission) and not verifiee:
            raise EmissionAVerifier(
                f"Police NSIA à vérifier : la demande d'émission du {_quand(emission.get('envoi'))} est restée sans réponse "
                f"sûre de NSIA, qui a pu émettre la police du devis {cotation.police}. Vérifiez auprès de NSIA qu'elle "
                "n'existe pas avant de l'émettre de nouveau.")
        return emettre_auto(cotation, utilisateur=utilisateur, imposer_prix=not apres_confirmation)


def _noter_attente(cotation, etat, message):
    emission = dict((cotation.choix or {}).get("emission") or {})
    if emission.get("police") or emission.get("policy_id") or incertaine(emission):
        return
    emission.update(etat=etat, message=message[:300], date=timezone.now().isoformat())
    _garder(cotation, emission)


def etat(iddevis):
    """État de l'émission NSIA d'un devis pour l'écran (fenêtre de confirmation, fiches)."""
    cotation = cotation_du_devis(iddevis)
    if cotation is None:
        return {"concerne": False}
    choix = cotation.choix or {}
    emission = choix.get("emission") or {}
    reponse = {"concerne": True, "produit": cotation.produit, "police_devis": cotation.police, "ouverte": ouverte(),
               "emise": bool(emission.get("police") or emission.get("policy_id")),
               "emission": {c: emission.get(c) for c in ("etat", "police", "policy_number", "avenant", "date", "message")
                            if emission.get(c)},
               # Auto : renvoi seulement après vérification auprès de NSIA ; Voyage : police cherchée chez NSIA d'abord
               "a_verifier": incertaine(emission) and cotation.produit != voyage.PRODUIT}
    # Champs d'émission seulement si l'émission est ouverte : la fiche d'un devis ne relit pas les formulaires NSIA pour rien
    if cotation.produit in PRODUITS_AUTO and not reponse["emise"] and reponse["ouverte"]:
        try:
            reponse.update(champs_auto(cotation))
        except ErreurCotation as erreur:
            reponse["manques"] = [erreur.message]
    return reponse


def avant_confirmation(iddevis, utilisateur=None):
    """Émission NSIA avant la confirmation OREOLE. Rend None (confirmer) ou (code HTTP, corps) pour arrêter la confirmation."""
    try:
        cotation = cotation_du_devis(iddevis)
    except DatabaseError:  # tables de la passerelle absentes : pas de cotation NSIA possible
        return None
    if cotation is None:
        return None
    emission = (cotation.choix or {}).get("emission") or {}
    if emission.get("police") or emission.get("policy_id"):
        return None
    if not ouverte():
        _noter_attente(cotation, FERMEE, "Émission NSIA fermée sur ce serveur : contrat créé dans OREOLE seul.")
        return None
    try:
        emettre(iddevis, utilisateur=utilisateur)
    except EmissionAVerifier as erreur:
        # Police peut-être émise lors d'un essai précédent : contrat OREOLE créé, police NSIA à vérifier depuis sa fiche
        logger.warning("Police NSIA du devis %s à vérifier : %s", iddevis, erreur.message)
    except ErreurCotation as erreur:
        return 400, {"code": "nsia_emission", "error": erreur.message, "champs": erreur.champs, "iddevis": iddevis}
    except passerelle.NsiaRefus as erreur:
        return 400, {"code": "nsia_refus", "error": f"NSIA refuse la police : {erreur.message}", "iddevis": iddevis}
    except passerelle.ErreurNsia as erreur:
        # Passerelle en panne, accès refusé ou opération bloquée : contrat OREOLE créé, police NSIA à émettre ensuite ;
        # demande restée sans réponse sûre : police à vérifier (état déjà gardé, jamais remplacé ici)
        cotation.refresh_from_db()
        _noter_attente(cotation, EN_ATTENTE, erreur.message)
        logger.warning("Police NSIA du devis %s non émise : %s", iddevis, erreur.message)
    return None
