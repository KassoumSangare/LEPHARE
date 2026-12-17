"""
Gestion des chèques utilisés (demande du 2026-12-17 : « après annulation et/ou définitif d'un chèque on doit décider du sort de ce
chèque, le supprimer du système ou autre cas, c'est-à-dire prévoir les différents cas d'erreur », puis « fais une partie dédiée à la
gestion des chèques utilisés »).

Fiche d'un chèque du portefeuille : ses pièces, ses réencaissements, son journal, et les cas d'erreur qui valent pour son statut. Chaque
cas mène à une action ; le serveur dit lesquelles sont permises et pourquoi les autres ne le sont pas :

  REJETE              rejeté par la banque               chèque en service -> annulé, à réencaisser (statut IMPAYE)
  REGULARISATION      le client régularise               chèque annulé -> réencaissement (même chèque représenté ou autre moyen)
  ERREUR_AFFECTATION  mauvais client, quittance, montant en service : annulé puis réutilisé à la caisse ; annulé : réutilisé
  ERREUR_REFERENCE    n°, banque ou montant mal saisis   chèque corrigé, ses pièces en cours suivent
  ANNULATION_ERRONEE  annulé par erreur                  annulé : même chèque réencaissé ; annulé définitivement : rétabli
  RENDU               rendu au client, perdu ou volé     annulé définitivement, gardé pour mémoire (refusé s'il revient)
  INEXISTANT          saisi par erreur ou en double      pièces en cours contre-passées, chèque supprimé du système

Suppression : refusée si le chèque a réellement servi (réencaissement en cours, annulation reportée sur lui) ou si une prime qu'il
règle est déjà reversée à la compagnie. Le chèque supprimé est décrit en entier au journal d'audit (action
encaissements.cheque.suppression) ; ses pièces annulées gardent son numéro et sa banque.

Droits : annuler, corriger, rétablir, supprimer = « Annuler un encaissement » (encaissements.cancel, motif obligatoire) ; réencaisser
et réutiliser un chèque déjà annulé = « Encaisser une prime » (encaissements.create), comme au Portefeuille des règlements.

Routes : GET cheques/<id>/gestion/, POST cheques/<id>/correction/, POST cheques/<id>/suppression/.
"""

import logging
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from django.db import DatabaseError, connection, transaction
from rest_framework import permissions, status
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.exceptions import APIException
from rest_framework.response import Response

from autorisations.journal import completer_audit
from autorisations.rbac import a_le_droit
from core.date_parser import date_emission_du_jour

from .decaissements import SQL_REFERENCE, SQL_REVERSE, rouvrir_cheque_origine
from .renouvellement import AUTHENTIFICATION, _lignes

logger = logging.getLogger(__name__)

MOTIF_MINIMUM = 5
DROIT_ANNULER = "Réservé au droit « Annuler un encaissement »."
DROIT_ENCAISSER = "Réservé au droit « Encaisser une prime »."
STATUTS = {"A_DEPOSER": "À déposer", "ENCAISSE": "Encaissé", "IMPAYE": "Annulé", "REENCAISSE": "Réencaissé",
           "ANNULE": "Annulé définitivement"}
# Ordre d'affichage des cas
ORDRE_CAS = ("REJETE", "REGULARISATION", "ERREUR_AFFECTATION", "ERREUR_REFERENCE", "ANNULATION_ERRONEE", "RENDU", "INEXISTANT")


class ErreurGestion(Exception):
    """Action refusée : message affiché tel quel."""


# ------------------------------------------------------------------ outils
def _nombre(valeur):
    return float(valeur) if valeur is not None else 0.0


def _iso(valeur):
    return valeur.isoformat() if hasattr(valeur, "isoformat") else valeur


def _francs(montant):
    return f"{Decimal(montant or 0):,.0f} F".replace(",", " ")


def _motif(valeur):
    motif = " ".join(str(valeur or "").split())
    if len(motif) < MOTIF_MINIMUM:
        raise ErreurGestion("Précisez le motif (5 caractères au moins).")
    return motif[:200]


def _jour(valeur):
    """Date d'annulation : le jour même par défaut, jamais dans le futur."""
    jour = date_emission_du_jour()
    if valeur in (None, ""):
        return jour
    try:
        lue = valeur if isinstance(valeur, date) else datetime.strptime(str(valeur)[:10], "%Y-%m-%d").date()
    except ValueError as erreur:
        raise ErreurGestion("Date d'annulation illisible.") from erreur
    if lue > jour:
        raise ErreurGestion("La date d'annulation ne peut pas être dans le futur.")
    return lue


def normaliser_numero(numero):
    """N° de chèque comparé sans espaces, ponctuation ni casse : « ba 1974814 » = « BA1974814 »."""
    return re.sub(r"[^0-9A-Z]", "", str(numero or "").upper())


def _message(erreur):
    """Message lisible d'une erreur levée par database.decaisser_cheque_impaye (ValidationError de DRF, ServiceError)."""
    detail = getattr(erreur, "detail", None) or str(erreur)
    while isinstance(detail, (list, tuple, dict)) and detail:
        detail = next(iter(detail.values())) if isinstance(detail, dict) else detail[0]
    return str(detail).split("\n")[0] or "Enregistrement refusé."


def _table(cursor, nom):
    cursor.execute("SELECT to_regclass(%s) IS NOT NULL", [f"public.{nom}"])
    return bool(cursor.fetchone()[0])


# ------------------------------------------------------------------ état du chèque
def _etat(cursor, id_cheque, verrou=False):
    lignes = _lignes(cursor, f"""
        SELECT c.idcheque, TRIM(c.numerocheque) AS numero, c.idbanque, TRIM(COALESCE(b.libelle, '')) AS banque, c.montantinitial,
               c.soldedisponible, c.statut, c.idclient, NULLIF(TRIM(COALESCE(cl.nom, '') || ' ' || COALESCE(cl.prenoms, '')), '') AS client,
               c.datesaisie, c.dateecheance, c.datedepot, c.datedecaissement, TRIM(COALESCE(c.motifdecaissement, '')) AS motif,
               c.montantimpaye, TRIM(COALESCE(c.observation, '')) AS observation
        FROM stdcheque c
        LEFT JOIN stdbanque b ON b.idbanque = c.idbanque
        LEFT JOIN stdclient cl ON cl.idclient = c.idclient
        WHERE c.idcheque = %s {"FOR UPDATE OF c" if verrou else ""}""", [id_cheque])
    if not lignes:
        raise ErreurGestion("Chèque introuvable.")
    e = lignes[0]
    e["pieces"] = _lignes(cursor, f"""
        SELECT e.idencaissement, TRIM(e.numeropiece) AS numeropiece, e.dateencaissement::date AS date, op.montantoperation AS montant,
               COALESCE(e.piece_annulee, FALSE) AS annulee, TRIM(COALESCE(e.motifannulation, '')) AS motifannulation, e.idchequeimpaye,
               u.name AS operateur, COALESCE(e.ordrereglement, 'CABINET') AS ordre, {SQL_REVERSE} AS reverse,
               (SELECT STRING_AGG(TRIM(de.numeroquittance), ', ' ORDER BY de.iddetailencaissement) FROM stddetailencaissement de
                WHERE de.idencaissement = e.idencaissement AND de.montant_encaissement > 0) AS quittances,
               (SELECT STRING_AGG(DISTINCT NULLIF(TRIM(COALESCE(cl.nom, '') || ' ' || COALESCE(cl.prenoms, '')), ''), ', ')
                FROM stddetailencaissement de JOIN stdquittance q ON q.numeroquittance = de.numeroquittance
                JOIN stdclient cl ON cl.idclient = q.idclient WHERE de.idencaissement = e.idencaissement) AS clients
        FROM stdchequeoperation op
        JOIN stdencaissement e ON e.idencaissement = op.idencaissement
        LEFT JOIN account_uranususer u ON u.id = e.idutilisateur
        WHERE op.idcheque = %s
        ORDER BY e.idencaissement""", [id_cheque])
    actives = [p["idencaissement"] for p in e["pieces"] if not p["annulee"]]
    e["bordereaux"] = []
    if actives:
        cursor.execute("""
            SELECT DISTINCT COALESCE(NULLIF(TRIM(b.numero), ''), TRIM(r.numeroreversement))
            FROM stddetailencaissement de
            JOIN stddetailreversement d ON d.iddetailencaissement = de.iddetailencaissement
            JOIN stdreversementcompagnie r ON r.idreversement = d.idreversement AND NOT COALESCE(r.pieceannulee, FALSE)
            LEFT JOIN lephare_bordereau_reversement b ON b.idreversement = r.idreversement
            WHERE de.idencaissement = ANY(%s)""", [actives])
        e["bordereaux"] = sorted(n for (n,) in cursor.fetchall() if n)
    e["reencaissements"] = _lignes(cursor, f"""
        SELECT e.idencaissement, TRIM(e.numeropiece) AS numeropiece, e.dateencaissement::date AS date, e.montantencaissement AS montant,
               TRIM(COALESCE(m.libellemodepaiement, '')) AS mode, {SQL_REFERENCE} AS reference, COALESCE(e.piece_annulee, FALSE) AS annulee,
               TRIM(COALESCE(e.referencereencaissement, '')) AS references_saisies
        FROM stdencaissement e
        LEFT JOIN stdmodeencaissement m ON m.idmodeencaissement = e.idmodepaiement
        WHERE e.idchequeimpaye = %s AND e.montantencaissement > 0
        ORDER BY e.idencaissement""", [id_cheque])
    e["reports"] = 0
    if _table(cursor, "lephare_decaissement"):
        cursor.execute("SELECT COUNT(*) FROM lephare_decaissement WHERE idchequeorigine = %s", [id_cheque])
        e["reports"] = cursor.fetchone()[0]
    e["doublons"] = _lignes(cursor, """
        SELECT c.idcheque, TRIM(c.numerocheque) AS numero, TRIM(COALESCE(b.libelle, '')) AS banque, c.statut, c.montantinitial
        FROM stdcheque c LEFT JOIN stdbanque b ON b.idbanque = c.idbanque
        WHERE REGEXP_REPLACE(UPPER(c.numerocheque), '[^0-9A-Z]', '', 'g') = %s AND c.idcheque <> %s
        ORDER BY c.idcheque""", [normaliser_numero(e["numero"]), id_cheque])
    return e


def faits(e):
    """Ce que la décision doit savoir d'un chèque (_etat)."""
    actives = [p for p in e["pieces"] if not p["annulee"]]
    reverses = [p for p in actives if p["reverse"]]
    en_cours = [r for r in e["reencaissements"] if not r["annulee"]]
    reencaisse = sum((Decimal(r["montant"] or 0) for r in en_cours), Decimal("0"))
    return {
        "statut": e["statut"],
        "pieces_actives": len(actives),
        "reverse": bool(reverses),
        "bordereaux": e["bordereaux"],
        "reencaissements": [r["numeropiece"] for r in en_cours],
        "reports": e["reports"],
        "reste": max(Decimal(e["montantimpaye"] or 0) - reencaisse, Decimal("0")),
    }


def cas_du_cheque(f, encaisser, annuler):
    """Cas d'erreur qui valent pour ce chèque : [{Code, Action, Raison}] dans l'ordre d'affichage ; Raison vide = permis.
    f : faits() ; encaisser, annuler : droits « Encaisser une prime » et « Annuler un encaissement » de l'utilisateur."""
    statut = f["statut"]
    sans_annuler = "" if annuler else DROIT_ANNULER
    sans_encaisser = "" if encaisser else DROIT_ENCAISSER
    reverse = ""
    if f["reverse"]:
        bordereaux = f["bordereaux"]
        reverse = (f"Une prime réglée par ce chèque est déjà reversée à la compagnie"
                   + (f" (bordereau{'x' if len(bordereaux) > 1 else ''} N° {', '.join(bordereaux)})" if bordereaux else "")
                   + " : annulez d'abord le bordereau dans Reversements aux compagnies.")
    en_service = statut == "ENCAISSE" and f["pieces_actives"] > 0
    annule = statut in ("IMPAYE", "REENCAISSE")
    cas = {}
    if en_service:
        cas["REJETE"] = ("ANNULER_A_REENCAISSER", sans_annuler or reverse)
        cas["ERREUR_AFFECTATION"] = ("ANNULER_PUIS_REUTILISER", sans_annuler or reverse)
    if statut == "IMPAYE":
        cas["REGULARISATION"] = ("REENCAISSER", sans_encaisser or ("" if f["reste"] > 0 else "Les quittances de ce chèque sont déjà réencaissées."))
        cas["ANNULATION_ERRONEE"] = ("REENCAISSER_MEME_CHEQUE", sans_encaisser)
    if annule:
        cas["ERREUR_AFFECTATION"] = ("REUTILISER", sans_encaisser)
    if statut == "ANNULE":
        cas["ANNULATION_ERRONEE"] = ("RETABLIR", sans_annuler)
    cas["ERREUR_REFERENCE"] = ("CORRIGER", sans_annuler)
    if statut != "ANNULE":
        cas["RENDU"] = ("ANNULER_DEFINITIVEMENT", sans_annuler or reverse)
    servi = ""
    if f["reencaissements"]:
        servi = (f"Ce chèque a été réencaissé (pièce {', '.join(f['reencaissements'])}) : il a bien existé et reste au portefeuille"
                 + (" pour garder ce lien." if statut == "ANNULE" else ". Choisissez plutôt « Rendu au client, perdu ou volé »."))
    elif f["reports"]:
        servi = "Une annulation de règlement est reportée sur ce chèque : il reste au portefeuille pour garder ce lien."
    cas["INEXISTANT"] = ("SUPPRIMER", sans_annuler or reverse or servi)
    return [{"Code": code, "Action": cas[code][0], "Raison": cas[code][1]} for code in ORDRE_CAS if code in cas]


def _cas(user, e):
    return cas_du_cheque(faits(e), a_le_droit(user, "encaissements.create"), a_le_droit(user, "encaissements.cancel"))


def _refus(user, e, code):
    for cas in _cas(user, e):
        if cas["Code"] == code:
            return cas["Raison"]
    return f"Ce cas ne vaut pas pour un chèque {STATUTS.get(e['statut'], e['statut']).lower()}."


def _journal(cursor, id_cheque):
    return [{"Date": _iso(l["date_creation"]), "Auteur": l["auteur"] or "", "Description": l["description"] or "", "Motif": l["motif"] or ""}
            for l in _lignes(cursor, """
                SELECT date_creation, auteur, description, motif FROM institutionnel_auditlogcima
                WHERE objet_type = 'cheque' AND objet_id = %s AND resultat = 'SUCCES'
                ORDER BY date_creation DESC LIMIT 20""", [str(id_cheque)])]


def _instantane(e):
    """Description complète du chèque, gardée au journal (avant d'une correction ou d'une suppression)."""
    return {
        "Numero": e["numero"], "Banque": e["banque"], "IdBanque": e["idbanque"], "Montant initial": _nombre(e["montantinitial"]),
        "Solde": _nombre(e["soldedisponible"]), "Statut": STATUTS.get(e["statut"], e["statut"]), "Client": e["client"] or "",
        "Saisi le": _iso(e["datesaisie"]), "Déposé le": _iso(e["datedepot"]), "Dépôt prévu le": _iso(e["dateecheance"]),
        "Annulé le": _iso(e["datedecaissement"]), "Motif de l'annulation": e["motif"], "Observation": e["observation"],
        "Pièces": [f"{p['numeropiece']} : {_francs(p['montant'])}{' (annulée)' if p['annulee'] else ''} - {p['quittances'] or ''}"
                   for p in e["pieces"]],
    }


# ------------------------------------------------------------------ fiche
def fiche(user, id_cheque):
    with connection.cursor() as cursor:
        e = _etat(cursor, id_cheque)
        journal = _journal(cursor, id_cheque)
    f = faits(e)
    actives = [p for p in e["pieces"] if not p["annulee"]]
    return {
        "Cheque": {
            "Id": e["idcheque"], "Numero": e["numero"], "IdBanque": e["idbanque"], "Banque": e["banque"],
            "Montant": _nombre(e["montantinitial"]), "Solde": _nombre(e["soldedisponible"]),
            "Affecte": _nombre(sum((Decimal(p["montant"] or 0) for p in actives), Decimal("0"))),
            "Statut": e["statut"], "LibelleStatut": STATUTS.get(e["statut"], e["statut"]), "Client": e["client"] or "",
            "SaisiLe": _iso(e["datesaisie"]), "DeposeLe": _iso(e["datedepot"]), "DepotPrevuLe": _iso(e["dateecheance"]),
            "AnnuleLe": _iso(e["datedecaissement"]), "Motif": e["motif"], "MontantAnnule": _nombre(e["montantimpaye"]),
            "ResteAReencaisser": _nombre(f["reste"]), "Observation": e["observation"], "Bordereaux": e["bordereaux"],
        },
        "Pieces": [{"IdEncaissement": p["idencaissement"], "NumeroPiece": p["numeropiece"], "Date": _iso(p["date"]),
                    "Montant": _nombre(p["montant"]), "Annulee": bool(p["annulee"]), "MotifAnnulation": p["motifannulation"],
                    "Quittances": p["quittances"] or "", "Clients": p["clients"] or "", "Operateur": p["operateur"] or "",
                    "Reverse": bool(p["reverse"]), "Ordre": p["ordre"]} for p in e["pieces"]],
        "Reencaissements": [{"IdEncaissement": r["idencaissement"], "NumeroPiece": r["numeropiece"], "Date": _iso(r["date"]),
                             "Montant": _nombre(r["montant"]), "Mode": r["mode"], "Reference": r["reference"] or r["references_saisies"],
                             "Annulee": bool(r["annulee"])} for r in e["reencaissements"]],
        "Doublons": [{"Id": d["idcheque"], "Numero": d["numero"], "Banque": d["banque"], "Statut": STATUTS.get(d["statut"], d["statut"]),
                      "Montant": _nombre(d["montantinitial"])} for d in e["doublons"]],
        "Journal": journal,
        "Cas": _cas(user, e),
    }


# ------------------------------------------------------------------ correction du n°, de la banque, du montant
def corriger(user, id_cheque, donnees):
    """N°, banque ou montant mal saisis : le chèque est corrigé, ses pièces en cours prennent le bon n° et la bonne banque. Ses pièces
    annulées gardent ce qui avait été saisi (l'ancienne valeur est au journal et dans l'observation du chèque)."""
    motif = _motif(donnees.get("motif"))
    with transaction.atomic(), connection.cursor() as cursor:
        e = _etat(cursor, id_cheque, verrou=True)
        refus = _refus(user, e, "ERREUR_REFERENCE")
        if refus:
            raise ErreurGestion(refus)
        numero = re.sub(r"[^\w \-/.]", "", " ".join(str(donnees.get("numero") or e["numero"]).split()), flags=re.UNICODE).upper()[:50]
        if not normaliser_numero(numero):
            raise ErreurGestion("Saisissez le numéro du chèque.")
        try:
            id_banque = int(donnees.get("id_banque") or e["idbanque"] or 1)
        except (TypeError, ValueError) as erreur:
            raise ErreurGestion("Banque inconnue.") from erreur
        if id_banque <= 1:
            raise ErreurGestion("Choisissez la banque du chèque.")
        cursor.execute("SELECT TRIM(libelle) FROM stdbanque WHERE idbanque = %s", [id_banque])
        banque = cursor.fetchone()
        if not banque:
            raise ErreurGestion("Banque inconnue.")
        try:
            montant = Decimal(str(donnees.get("montant_initial") if donnees.get("montant_initial") not in (None, "") else e["montantinitial"])
                              .replace(" ", "").replace(" ", "").replace(",", "."))
        except (InvalidOperation, ValueError) as erreur:
            raise ErreurGestion("Montant du chèque illisible.") from erreur
        actives = [p for p in e["pieces"] if not p["annulee"]]
        utilise = sum((Decimal(p["montant"] or 0) for p in actives), Decimal("0"))
        if montant <= 0:
            raise ErreurGestion("Le montant du chèque doit être positif.")
        if montant < utilise:
            raise ErreurGestion(f"Ce chèque règle encore {_francs(utilise)} : son montant ne peut pas descendre en dessous.")

        avant, apres = {}, {}
        if numero != e["numero"]:
            avant["Numéro"], apres["Numéro"] = e["numero"], numero
        if id_banque != e["idbanque"]:
            avant["Banque"], apres["Banque"] = e["banque"], banque[0]
        if montant != Decimal(e["montantinitial"]):
            avant["Montant"], apres["Montant"] = _nombre(e["montantinitial"]), _nombre(montant)
        if not avant:
            raise ErreurGestion("Rien n'a changé.")
        if "Numéro" in avant or "Banque" in avant:
            cursor.execute("""SELECT TRIM(c.numerocheque), c.statut FROM stdcheque c
                              WHERE REGEXP_REPLACE(UPPER(c.numerocheque), '[^0-9A-Z]', '', 'g') = %s AND c.idbanque = %s AND c.idcheque <> %s""",
                           [normaliser_numero(numero), id_banque, id_cheque])
            autre = cursor.fetchone()
            if autre:
                raise ErreurGestion(
                    f"Le chèque n° {autre[0]} de la banque {banque[0]} est déjà au portefeuille ({STATUTS.get(autre[1], autre[1]).lower()}) : "
                    "si c'est le même chèque, celui-ci est un doublon. Choisissez « Saisi par erreur ou en double ».")

        # Montant corrigé : un chèque en service garde ce que ses pièces en cours n'utilisent pas ; annulé, il le retrouvera à sa
        # réutilisation. N° ou banque seuls : le solde enregistré ne bouge pas (rapprochement dans la section Corrections)
        solde = Decimal(e["soldedisponible"] or 0)
        if "Montant" in avant and e["statut"] in ("ENCAISSE", "A_DEPOSER"):
            solde = montant - utilise
        lisible = {k: (_francs(avant[k]), _francs(apres[k])) if k == "Montant" else (avant[k], apres[k]) for k in avant}
        trace = f"{', '.join(f'{k.lower()} {a} corrigé en {b}' for k, (a, b) in lisible.items())} le {date_emission_du_jour():%d/%m/%Y}"
        historique = f"{e['observation']} ; {trace[0].upper()}{trace[1:]}" if e["observation"] else f"{trace[0].upper()}{trace[1:]}"
        historique = historique if len(historique) <= 255 else "…" + historique[-254:]
        cursor.execute("""UPDATE stdcheque SET numerocheque = %s, idbanque = %s, montantinitial = %s, soldedisponible = %s, observation = %s
                          WHERE idcheque = %s""", [numero, id_banque, montant, min(solde, montant), historique, id_cheque])
        pieces = [p["idencaissement"] for p in actives]
        if pieces and ("Numéro" in avant or "Banque" in avant):
            cursor.execute("UPDATE stdencaissement SET numerocheque = %s, idbanque = %s, updated_at = now() WHERE idencaissement = ANY(%s)",
                           [numero, id_banque, pieces])
    message = (f"Chèque n° {numero} corrigé ({', '.join(k.lower() for k in avant)})"
               + (f", reporté sur {len(pieces)} pièce(s) en cours" if pieces and ("Numéro" in avant or "Banque" in avant) else "") + ".")
    if e["bordereaux"] and ("Numéro" in avant or "Banque" in avant):
        message += f" Le bordereau N° {', '.join(e['bordereaux'])} déjà remis à la compagnie porte encore l'ancienne référence."
    return {"Message": message, "Avant": avant, "Apres": apres, "Pieces": pieces, "motif": motif}


# ------------------------------------------------------------------ suppression du système
def supprimer(user, id_cheque, donnees):
    """Chèque qui n'existe pas (saisi par erreur ou en double) : ses pièces en cours sont contre-passées (quittances de nouveau à
    encaisser), puis il est retiré du système. Tout ce qu'il était reste au journal d'audit."""
    from .database import decaisser_cheque_impaye
    from .models import Cheque

    motif = _motif(donnees.get("motif"))
    jour = _jour(donnees.get("date_annulation"))
    with transaction.atomic():
        with connection.cursor() as cursor:
            e = _etat(cursor, id_cheque, verrou=True)
        refus = _refus(user, e, "INEXISTANT")
        if refus:
            raise ErreurGestion(refus)
        instantane = _instantane(e)
        actives = [p for p in e["pieces"] if not p["annulee"]]
        annules = []
        if actives:
            try:
                resultat = decaisser_cheque_impaye(user, id_cheque, f"chèque saisi par erreur ou en double, supprimé : {motif}", jour, definitif=True)
            except APIException as erreur:
                raise ErreurGestion(_message(erreur)) from erreur
            annules = resultat["pieces"]
        with connection.cursor() as cursor:
            # Il ne réencaisse plus le chèque impayé d'origine de ses pièces : celui-ci redevient à réencaisser
            for id_origine in sorted({p["idchequeimpaye"] for p in e["pieces"] if p["idchequeimpaye"] and p["idchequeimpaye"] != id_cheque}):
                rouvrir_cheque_origine(cursor, id_origine)
        # Opérations du chèque supprimées avec lui ; ses anciens réencaissements, tous annulés, perdent le lien
        Cheque.objects.filter(id_cheque=id_cheque).delete()
    quittances = sorted({q.strip() for p in actives for q in (p["quittances"] or "").split(",") if q.strip()})
    message = f"Chèque n° {e['numero']} ({e['banque']}) supprimé du système."
    if annules:
        message += (f" {len(annules)} encaissement(s) annulé(s) : {'la quittance' if len(quittances) == 1 else 'les quittances'} "
                    f"{', '.join(quittances)} {'est' if len(quittances) == 1 else 'sont'} de nouveau à encaisser.")
    return {"Message": message, "Avant": instantane, "Pieces": annules, "Quittances": quittances, "Numero": e["numero"], "motif": motif}


# ------------------------------------------------------------------ routes
def _reponse(request, fonction, *args, description=None):
    try:
        resultat = fonction(*args)
    except ErreurGestion as erreur:
        return Response({"erreur": str(erreur)}, status=status.HTTP_400_BAD_REQUEST)
    except DatabaseError as erreur:
        logger.exception("Gestion des chèques : erreur de base")
        return Response({"erreur": str(erreur).split("\n")[0]}, status=status.HTTP_400_BAD_REQUEST)
    if description:
        completer_audit(request, objet_type="cheque", objet_id=args[1], description=resultat["Message"], avant=resultat.get("Avant"),
                        apres=resultat.get("Apres") or {"Pièces annulées": resultat.get("Pieces") or []})
    resultat.pop("motif", None)
    return Response(resultat)


@api_view(["GET"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
def vue_fiche(request, id_cheque):
    # Défense en profondeur : la garde centrale exige déjà ce droit (autorisations/garde.py)
    if not a_le_droit(request.user, "encaissements.view"):
        return Response({"erreur": "Accès refusé : droit « Consulter la caisse » requis."}, status=status.HTTP_403_FORBIDDEN)
    return _reponse(request, fiche, request.user, id_cheque)


@api_view(["POST"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
def vue_correction(request, id_cheque):
    return _reponse(request, corriger, request.user, id_cheque, request.data, description=True)


@api_view(["POST"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
def vue_suppression(request, id_cheque):
    return _reponse(request, supprimer, request.user, id_cheque, request.data, description=True)
