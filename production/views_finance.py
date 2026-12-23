"""
Flux financiers du cabinet après l'encaissement des primes (Code CIMA) :

1. État récapitulatif des encaissements : montant, mode, référence et statut de chaque ligne
   encaissée (quittance), par compagnie.
2. Reversement à la compagnie : le cabinet reverse la prime encaissée ENTIÈRE (le courtier ne
   déduit pas sa commission des primes à reverser). Procédures d'URANUS sp_enregistrement_reversement
   (montants par ligne d'encaissement, numéro de reversement) et sp_validation_reversement (paiement
   à la compagnie : chèque, virement…). Bordereau de reversement au modèle d'OREOLE (Compagnie,
   Client, Branche, Police, Quittance, Avenant, dates, prime nette, accessoire, taxe, TTC, commission).
3. Réclamation des commissions : bordereau récapitulatif (en général mensuel) des quittances
   reversées cochées, qui réclame à l'assureur la commission due au cabinet.
4. Encaissement des commissions : règlement de l'assureur (chèque, virement, espèces, paiement mobile) imputé sur les
   lignes du bordereau ; chèque préenregistré une fois et débité au fur et à mesure : cheques_commission.py ; états des commissions payées et non payées (chiffre d'affaires du
   cabinet = commissions, pas émissions).

Commission due d'une quittance = commission du contrat (prime HT hors FGA et CEDEAO x taux,
stdcontrat.commissionintermediaire) + accessoires du cabinet (stdcontrat.accessoireintermediaire), réclamée entière
dès le premier reversement de la quittance, comme sur les bordereaux d'OREOLE (1175 : commission entière au 1er
acompte) ; les reversements suivants de la quittance (solde) ne portent plus de commission. Bordereaux, courriers et
tableau de reversement au modèle d'OREOLE : production/views_bordereaux.py.

Encaissements repris d'URANUS (saisis en décembre 2025, encaissés jusqu'au 14/11/2025) : réputés
reversés hors LE PHARE, ils ne sont pas proposés au reversement (DEBUT_REVERSEMENTS).
"""

import re
from collections import OrderedDict
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from django.db import connection, transaction
from rest_framework import permissions, status
from rest_framework.authentication import BasicAuthentication
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.response import Response

from configuration_api.parametrage import valeur_parametre
from institutionnel.authentication import KnoxOrDemoTokenAuthentication
from autorisations.permissions import DroitDeLaRoute
from autorisations.rbac import a_le_droit

from .filtres_finance import (
    CHAMPS_COMMISSION, CHAMPS_ENCAISSEMENT, correspond, libelle_produits, produits_demandes, recherche_demandee, retenir, texte_filtres,
)
from .models import BordereauReversement
from .reste_encaissement import reste_a_encaisser

AUTHENTIFICATION = [KnoxOrDemoTokenAuthentication, BasicAuthentication]
# Premier jour des encaissements saisis dans LE PHARE (avant : reprise d'URANUS) ; réglable dans
# l'admin (Le cabinet > Règles de gestion, paramètre « finance.debut_reversements »)
DEBUT_REVERSEMENTS = date(2025, 12, 1)


def debut_reversements():
    return valeur_parametre("finance.debut_reversements", DEBUT_REVERSEMENTS)
ZERO = Decimal("0")


class ErreurFinance(Exception):
    """Saisie refusée : message affiché tel quel."""


class AConfirmer(ErreurFinance):
    """Saisie probablement en double : acceptée si l'utilisateur confirme (même appel avec Confirme à vrai)."""


class EcrituresAdministrateur(DroitDeLaRoute):
    """Lecture pour tout utilisateur connecté ; reversements, réclamations et règlements de commissions selon les
    droits attribués (reversements, commissions : DroitDeLaRoute, séparation des tâches de la garde)."""


def _franc(valeur):
    return Decimal(valeur or 0).quantize(Decimal("1"), rounding=ROUND_HALF_UP)


def _nombre(valeur):
    return float(valeur) if valeur is not None else 0.0


def _date(valeur, champ, obligatoire=True):
    if not valeur:
        if obligatoire:
            raise ErreurFinance(f"{champ} : à renseigner.")
        return None
    if isinstance(valeur, date):
        return valeur
    texte = str(valeur).strip()[:10]
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(texte, fmt).date()
        except ValueError:
            continue
    raise ErreurFinance(f"{champ} : date invalide ({valeur!r}).")


def _entier(valeur, champ, obligatoire=True):
    try:
        nombre = int(valeur or 0)
    except (TypeError, ValueError):
        raise ErreurFinance(f"{champ} : valeur invalide.")
    if obligatoire and nombre <= 0:
        raise ErreurFinance(f"{champ} : à renseigner.")
    return nombre


def _montant(valeur, champ):
    try:
        montant = Decimal(str(valeur).replace(" ", "").replace(",", "."))
    except (InvalidOperation, TypeError):
        raise ErreurFinance(f"{champ} : montant invalide.")
    if montant <= 0:
        raise ErreurFinance(f"{champ} : doit être positif.")
    return montant


def _lignes(sql, params=None):
    with connection.cursor() as cursor:
        cursor.execute(sql, params or [])
        colonnes = [c[0] for c in cursor.description]
        return [dict(zip(colonnes, ligne)) for ligne in cursor.fetchall()]


def _erreur(exc):
    message = str(exc).split("\n")[0]
    reponse = {"error": message}
    if isinstance(exc, AConfirmer):
        reponse["AConfirmer"] = True
    return Response(reponse, status=status.HTTP_400_BAD_REQUEST)


def _iso(valeur):
    if valeur is None:
        return None
    if isinstance(valeur, datetime):
        valeur = valeur.date()
    return valeur.isoformat()


def _produits(parametres):
    """?produit= : nos des produits demandés (vide : tous)."""
    try:
        return produits_demandes(parametres.get("produit"))
    except ValueError as erreur:
        raise ErreurFinance(str(erreur))


# ------------------------------------------------------------------ ordre du règlement
# À l'ordre de qui est le règlement du client décide de la suite, partout (bordereaux, état des encaissements, cockpit) :
# - CABINET : le cabinet détient la prime, il la reverse entière (bordereau de reversement de prime), puis réclame sa commission ;
# - COMPAGNIE : chèque ou virement à l'ordre de la compagnie, mode « A la compagnie » et toute prime en espèces (demande du
#   2026-10-20) : rien à reverser, la prime passe au bordereau de réclamation de commission.
# Package Oreole Santé : l'argent reste au cabinet, qui reverse leur part à NSIA (IA) et ALLIANZ (AFA), quel que soit le mode
# (décision du 2026-11-05) ; la part Santé ne se reverse pas (gérée sans assureur, consigne du 2026-11-24 : SQL_EST_OREOLE).
CABINET, COMPAGNIE = "CABINET", "COMPAGNIE"
MODE_A_LA_COMPAGNIE = 28  # stdmodeencaissement « A la compagnie » (CHQ, banque) : chèque du client transmis
# e : stdencaissement, m : stdmodeencaissement
SQL_ORDRE = f"""CASE WHEN (e.idmodepaiement = {MODE_A_LA_COMPAGNIE} OR e.ordrereglement = 'COMPAGNIE'
                      OR UPPER(TRIM(COALESCE(m.abregereglement, ''))) = 'ESP')
                 AND NOT EXISTS (SELECT 1 FROM stddetailencaissement dx JOIN stdquittance qx ON qx.numeroquittance = dx.numeroquittance
                                 JOIN stdcontrat cx ON cx.idquittance = qx.idquittance
                                 JOIN lephare_oreole_package px ON cx.iddevis IN (px.iddevis_sante, px.iddevis_ia, px.iddevis_afa)
                                 WHERE dx.idencaissement = e.idencaissement)
                THEN 'COMPAGNIE' ELSE 'CABINET' END"""


# ------------------------------------------------------------------ lignes d'encaissement
# Une ligne par quittance encaissée : encaissement (mode, référence), quittance, contrat
# (avenant, commission), compagnie, branche, client, chèque éventuel
SQL_LIGNES_ENCAISSEMENT = """
    SELECT de.iddetailencaissement, e.idencaissement, e.numeropiece, e.dateencaissement::date AS dateencaissement,
           COALESCE(e.piece_annulee, FALSE) AS annulee, e.motifannulation,
           m.idmodeencaissement AS idmode, m.libellemodepaiement AS mode, UPPER(TRIM(COALESCE(m.abregereglement, ''))) AS abrege,
           COALESCE(NULLIF(TRIM(e.numerocheque), ''), NULLIF(TRIM(e.numerobordereau), ''), NULLIF(TRIM(e.numerorecuoperateur), ''),
                    NULLIF(TRIM(e.compte_compensation), ''), e.referencetransaction::text, '') AS reference,
           CASE WHEN UPPER(TRIM(COALESCE(b.libelle, ''))) IN ('', 'NEANT', 'AUCUNE', 'AUCUN') THEN NULL ELSE TRIM(b.libelle) END AS banque,
           de.montant_encaissement, COALESCE(de.montantreglement, 0) AS montantreverse,
           q.idquittance, q.numeroquittance, q.numeropolice, q.dateemission, q.dateeffet::date AS dateeffet,
           q.dateexpiration::date AS dateexpiration, q.primenette, q.accessoire, q.taxe, q.primettc,
           ct.idcontrat, ct.numeroavenant, COALESCE(ct.commissionintermediaire, 0) AS commission,
           COALESCE(ct.accessoireintermediaire, 0) AS acccourtier,
           cie.idcompagnie, cie.raisonsociale AS compagnie, p.libelleproduit AS branche,
           TRIM(cl.nom || ' ' || COALESCE(cl.prenoms, '')) AS client,
           ch.statut AS statutcheque, e.datecheque, e.datereceptioncheque, """ + SQL_ORDRE + """ AS ordre,
           CASE WHEN op.iddevis_sante IS NOT NULL AND COALESCE(q.primettc, 0) > 0
                THEN LEAST((COALESCE(ct.primenette, 0) + COALESCE(ct.accessoirecompagnie, 0)) / q.primettc, 1) END AS partcompagnie,
           op.iddevis_sante IS NOT NULL AS sansreversement
    FROM stddetailencaissement de
    JOIN stdencaissement e ON e.idencaissement = de.idencaissement
    JOIN stdquittance q ON q.numeroquittance = de.numeroquittance
    LEFT JOIN LATERAL (SELECT c.idcontrat, c.iddevis, c.numeroavenant, c.commissionintermediaire, c.accessoireintermediaire, c.idcompagnie,
                              c.primenette, c.accessoirecompagnie
                       FROM stdcontrat c WHERE c.idquittance = q.idquittance ORDER BY c.idcontrat LIMIT 1) ct ON TRUE
    LEFT JOIN lephare_oreole_package op ON op.iddevis_sante = ct.iddevis
    LEFT JOIN stdcompagnie cie ON cie.idcompagnie = COALESCE(ct.idcompagnie, q.idaperiteur)
    LEFT JOIN stdproduit p ON p.idproduit = q.idproduit
    LEFT JOIN stdclient cl ON cl.idclient = q.idclient
    LEFT JOIN stdmodeencaissement m ON m.idmodeencaissement = e.idmodepaiement
    LEFT JOIN stdbanque b ON b.idbanque = e.idbanque
    LEFT JOIN LATERAL (SELECT c.statut FROM stdchequeoperation op JOIN stdcheque c ON c.idcheque = op.idcheque
                       WHERE op.idencaissement = e.idencaissement ORDER BY op.idoperation DESC LIMIT 1) ch ON TRUE
"""

LIBELLES_STATUT = {
    "ANNULE": "Annulé",
    "IMPAYE": "Chèque impayé",
    "REVERSE": "Reversé à la compagnie",
    "PARTIEL": "Partiellement reversé",
    "A_REVERSER": "À reverser",
    "TRANSMIS": "Transmis à la compagnie",
    "A_RECLAMER": "Commission à réclamer",
    "DECAISSEMENT": "Décaissement (déduit)",
    "DEDUIT": "Couvert par un décaissement",
    "REPRIS": "Repris d'URANUS",
    "SANS_REVERSEMENT": "Sans reversement (Oreole Santé)",
}

# Modes qui sortent de l'argent d'une quittance (enregistrés en positif par la caisse) : leur
# montant est compté en négatif et déduit du reste à reverser de la quittance
MODES_DECAISSEMENT = {"DMA"}  # Décaissement de prime mal affectée


def _est_decaissement(ligne):
    return ligne["abrege"] in MODES_DECAISSEMENT


# Oreole Santé, part Santé (consigne du 2026-11-24) : « Oreole Santé n'est pas géré par un assureur donc pas de reversement
# de prime ni de réclamation de commission, c'est juste les frais de gestion qui sont facturés par OREOLE ». Comme un régime
# autofinancé (RAFAS) : MCI est le gestionnaire, pas un assureur ; la cotisation reste au cabinet, qui garde ses honoraires et
# ses frais courtiers à l'encaissement (chiffre_affaires.lire_percu). L'IA (NSIA) et l'AFA (ALLIANZ CI VIE) du package restent
# des primes d'assureurs : reversées et commissionnées comme les autres. {ct} : contrat de la quittance q.
SQL_EST_OREOLE = "EXISTS (SELECT 1 FROM lephare_oreole_package opk WHERE opk.iddevis_sante = {ct}.iddevis)"
SANS_REVERSEMENT = "cotisation Oreole Santé, gérée sans assureur : elle ne se reverse pas"
SQL_ACC_COURTIER = "CASE WHEN " + SQL_EST_OREOLE + " THEN 0 ELSE COALESCE({ct}.accessoireintermediaire, 0) END"
SQL_PART_COMPAGNIE = ("CASE WHEN " + SQL_EST_OREOLE + " AND COALESCE(q.primettc, 0) > 0 "
                      "THEN LEAST((COALESCE({ct}.primenette, 0) + COALESCE({ct}.accessoirecompagnie, 0)) / q.primettc, 1) END")


def part_compagnie(montant, part):
    """Part d'un montant de quittance revenant à la compagnie : tout, sauf en Oreole Santé (SQL_PART_COMPAGNIE)."""
    if part is None or montant is None:
        return montant
    return (montant * part).quantize(Decimal(1), rounding=ROUND_HALF_UP)


def _est_direct(ligne):
    """Règlement reçu par la compagnie (SQL_ORDRE) : bordereau de réclamation de commission, jamais de reversement."""
    return ligne.get("ordre") == COMPAGNIE


def _a_reverser(ligne):
    """Part de l'encaissement due à la compagnie : tout, sauf la part Santé d'Oreole Santé, qui ne se reverse pas."""
    if ligne.get("sansreversement"):
        return ZERO
    return part_compagnie(ligne["montant_encaissement"], ligne.get("partcompagnie"))


def _restes_nets(numeros_quittance):
    """Reste à reverser de chaque ligne d'encaissement, décaissements de la quittance déduits :
    reste net de la quittance = encaissé − reversé − décaissé (au moins 0), réparti sur ses
    lignes d'encaissement dans l'ordre chronologique."""
    if not numeros_quittance:
        return {}
    toutes = _lignes(
        SQL_LIGNES_ENCAISSEMENT
        + " WHERE de.numeroquittance = ANY(%s) AND NOT COALESCE(e.piece_annulee, FALSE) AND de.montant_encaissement > 0"
        + " ORDER BY e.dateencaissement, de.iddetailencaissement",
        [list(numeros_quittance)],
    )
    par_quittance = {}
    for l in toutes:
        par_quittance.setdefault(l["numeroquittance"], []).append(l)
    restes = {}
    for lignes in par_quittance.values():
        encaissements = [l for l in lignes if not _est_decaissement(l)]
        decaisse = sum((l["montant_encaissement"] for l in lignes if _est_decaissement(l)), ZERO)
        net = max(sum((max(_a_reverser(l) - l["montantreverse"], ZERO) for l in encaissements), ZERO) - decaisse, ZERO)
        for l in encaissements:
            part = min(max(_a_reverser(l) - l["montantreverse"], ZERO), net)
            restes[l["iddetailencaissement"]] = part
            net -= part
    return restes


def _statut_encaissement(ligne, reste_net=None):
    if ligne["annulee"]:
        return "IMPAYE" if ligne["statutcheque"] in ("IMPAYE", "REENCAISSE") else "ANNULE"
    if _est_decaissement(ligne):
        return "DECAISSEMENT"
    if ligne.get("sansreversement"):
        # Reversée à MCI avant la consigne du 2026-11-24 : le bordereau reste lisible jusqu'à son annulation
        return "REVERSE" if ligne["montantreverse"] > 0 else "SANS_REVERSEMENT"
    if ligne["montantreverse"] >= _a_reverser(ligne) > 0:
        return "TRANSMIS" if _est_direct(ligne) else "REVERSE"
    if ligne["dateencaissement"] and ligne["dateencaissement"] < debut_reversements() and ligne["montantreverse"] == 0:
        return "REPRIS"
    if reste_net is not None and reste_net <= 0:
        return "DEDUIT"
    if _est_direct(ligne):
        return "A_RECLAMER"
    if ligne["montantreverse"] > 0:
        return "PARTIEL"
    return "A_REVERSER"


def _ligne_bordereau(ligne):
    """Colonnes du bordereau d'OREOLE (une quittance)."""
    return {
        "IdDetailEncaissement": ligne["iddetailencaissement"],
        "Compagnie": ligne["compagnie"] or "",
        "IdCompagnie": ligne["idcompagnie"],
        "Client": ligne["client"] or "",
        "Branche": ligne["branche"] or "",
        "NumeroPolice": ligne["numeropolice"] or "",
        "NumeroQuittance": ligne["numeroquittance"],
        "NumeroAvenant": (ligne["numeroavenant"] or "").strip(),
        "DateEmission": _iso(ligne["dateemission"]),
        "DateEffet": _iso(ligne["dateeffet"]),
        "DateExpiration": _iso(ligne["dateexpiration"]),
        "PrimeNette": _nombre(ligne["primenette"]),
        "Accessoire": _nombre(ligne["accessoire"]),
        "Taxe": _nombre(ligne["taxe"]),
        "PrimeTtc": _nombre(ligne["primettc"]),
        "Commission": _nombre(ligne["commission"]),
    }


def _ligne_encaissement(ligne, restes=None):
    """restes : reste à reverser net par ligne (_restes_nets), décaissements de la quittance déduits. Règlement à l'ordre de la
    compagnie : rien n'est détenu par le cabinet, son montant passe en « DirectATransmettre » (commission à réclamer)."""
    reste_net = (restes or {}).get(ligne["iddetailencaissement"]) if restes is not None else None
    statut = _statut_encaissement(ligne, reste_net)
    if statut in ("A_REVERSER", "PARTIEL", "A_RECLAMER"):
        reste = reste_net if reste_net is not None else max(_a_reverser(ligne) - ligne["montantreverse"], ZERO)
    else:
        reste = ZERO
    signe = -1 if statut == "DECAISSEMENT" else 1
    return {
        **_ligne_bordereau(ligne),
        "IdEncaissement": ligne["idencaissement"],
        "NumeroPiece": ligne["numeropiece"] or "",
        "DateEncaissement": _iso(ligne["dateencaissement"]),
        "Mode": ligne["mode"] or "",
        "IdMode": ligne["idmode"],
        "Reference": ligne["reference"] or "",
        "Banque": ligne["banque"] or "",
        # Chèque : date d'émission et date de réception au cabinet (DateEncaissement = date de saisie)
        "DateCheque": _iso(ligne["datecheque"]),
        "DateReceptionCheque": _iso(ligne["datereceptioncheque"]),
        # Décaissement : compté en négatif (déduit des totaux et du reste à reverser)
        "Montant": _nombre(ligne["montant_encaissement"]) * signe,
        "MontantReverse": _nombre(ligne["montantreverse"]),
        "Ordre": ligne.get("ordre") or CABINET,
        "ResteAReverser": _nombre(ZERO if statut == "A_RECLAMER" else reste),
        "DirectATransmettre": _nombre(reste if statut == "A_RECLAMER" else ZERO),
        "Statut": statut,
        "LibelleStatut": LIBELLES_STATUT[statut],
        "MotifAnnulation": (ligne["motifannulation"] or "").strip(),
    }


def encaissements_a_reverser():
    """Primes détenues par le cabinet et encore à reverser, toutes compagnies, décaissements déduits (cockpit, conventions,
    tableau de bord). Les primes réglées à l'ordre de la compagnie n'en font pas partie : le cabinet ne les doit pas, l'écran
    des reversements les propose au bordereau de réclamation de commission."""
    lignes = _lignes(
        SQL_LIGNES_ENCAISSEMENT + """
        WHERE NOT COALESCE(e.piece_annulee, FALSE) AND de.montant_encaissement > COALESCE(de.montantreglement, 0)
          AND e.dateencaissement::date >= %s
        """,
        [debut_reversements()],
    )
    restes = _restes_nets({l["numeroquittance"] for l in lignes})
    return [l for l in (_ligne_encaissement(l, restes) for l in lignes if not _est_decaissement(l)) if l["ResteAReverser"] > 0]


# ------------------------------------------------------------------ recherche d'un règlement
# Référence du règlement : numéro du chèque, du virement ou de la traite, bordereau d'espèces, reçu de l'opérateur, compensation, transaction
SQL_REFERENCE_REGLEMENT = """COALESCE(NULLIF(TRIM(e.numerocheque), ''), NULLIF(TRIM(e.numerobordereau), ''), NULLIF(TRIM(e.numerorecuoperateur), ''),
    NULLIF(TRIM(e.compte_compensation), ''), e.referencetransaction::text, '')"""
MAX_REGLEMENTS_TROUVES = 60


def rechercher_reglements(parametres):
    """À quoi a servi un règlement, quel qu'en soit le mode (demande du 2026-11-05) : recherche par référence, pièce, émetteur, quittance,
    police, client ou montant ; chaque règlement revient avec toutes les quittances qu'il a payées, même si une seule correspond."""
    texte = " ".join(str(parametres.get("q") or "").split())
    mode = _entier(parametres.get("mode"), "Mode", obligatoire=False)
    du = _date(parametres.get("du"), "Du", obligatoire=False)
    au = _date(parametres.get("au"), "Au", obligatoire=False)
    if len(texte) < 2 and not mode:
        raise ErreurFinance("Saisissez au moins 2 caractères : numéro du chèque ou du virement, police, quittance, client, émetteur.")
    conditions, params = [], []
    if len(texte) >= 2:
        motif = "%" + texte.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        champs = ["e.numerocheque", "e.numerobordereau", "e.numerorecuoperateur", "e.compte_compensation", "e.numeropiece", "e.referencetransaction::text",
                  "e.nomtireurcheque", "de.numeroquittance", "q.numeropolice", "TRIM(COALESCE(cl.nom, '') || ' ' || COALESCE(cl.prenoms, ''))"]
        possibles = [f"{champ} ILIKE %s" for champ in champs]
        params += [motif] * len(champs)
        chiffres = texte.replace(" ", "")
        if chiffres.isdigit():
            possibles.append("de.montant_encaissement = %s")
            params.append(int(chiffres))
        conditions.append("(" + " OR ".join(possibles) + ")")
    if mode:
        conditions.append("e.idmodepaiement = %s")
        params.append(mode)
    if du:
        conditions.append("e.dateencaissement::date >= %s")
        params.append(du)
    if au:
        conditions.append("e.dateencaissement::date <= %s")
        params.append(au)
    trouves = _lignes(
        f"""SELECT e.idencaissement, e.idmodepaiement, e.idbanque, {SQL_REFERENCE_REGLEMENT} AS reference, e.dateencaissement
            FROM stdencaissement e
            LEFT JOIN stddetailencaissement de ON de.idencaissement = e.idencaissement
            LEFT JOIN stdquittance q ON q.numeroquittance = de.numeroquittance
            LEFT JOIN stdclient cl ON cl.idclient = q.idclient
            WHERE {" AND ".join(conditions)}
            GROUP BY e.idencaissement ORDER BY e.dateencaissement DESC, e.idencaissement DESC LIMIT %s""",
        params + [MAX_REGLEMENTS_TROUVES * 3],
    )

    def cle(ligne):
        # Un même chèque, virement ou bordereau peut servir plusieurs fois : c'est un seul règlement
        return (ligne["idmodepaiement"], ligne["idbanque"], ligne["reference"]) if ligne["reference"] else ("PIECE", ligne["idencaissement"])

    cles = list(OrderedDict.fromkeys(cle(t) for t in trouves))
    tronque = len(cles) > MAX_REGLEMENTS_TROUVES
    cles = cles[:MAX_REGLEMENTS_TROUVES]
    ids = {c[1] for c in cles if c[0] == "PIECE"}
    instruments = [c for c in cles if c[0] != "PIECE"]
    if instruments:
        for autre in _lignes(
            f"""SELECT e.idencaissement, e.idmodepaiement, e.idbanque, {SQL_REFERENCE_REGLEMENT} AS reference FROM stdencaissement e
                WHERE e.idmodepaiement = ANY(%s) AND {SQL_REFERENCE_REGLEMENT} = ANY(%s)""",
            [list({c[0] for c in instruments}), list({c[2] for c in instruments})],
        ):
            if cle(autre) in instruments:
                ids.add(autre["idencaissement"])
    if not ids:
        return {"Reglements": [], "Tronque": False}
    ids = list(ids)
    # Contre-passations d'une annulation écartées : la ligne d'origine porte le statut « Annulé »
    brutes = _lignes(SQL_LIGNES_ENCAISSEMENT + """ WHERE e.idencaissement = ANY(%s) AND de.montant_encaissement > 0
                     ORDER BY e.dateencaissement, e.idencaissement, de.iddetailencaissement""", [ids])
    restes = _restes_nets({l["numeroquittance"] for l in brutes})
    complements = {c["idencaissement"]: c for c in _lignes(
        f"""SELECT e.idencaissement, e.idmodepaiement, e.idbanque, {SQL_REFERENCE_REGLEMENT} AS reference, NULLIF(TRIM(e.nomtireurcheque), '') AS emetteur,
                   COALESCE(NULLIF(TRIM(u.name), ''), NULLIF(TRIM(u.email), ''), 'Compte n° ' || u.id) AS operateur, e.datecheque, e.datereceptioncheque
            FROM stdencaissement e LEFT JOIN account_uranususer u ON u.id = e.idutilisateur WHERE e.idencaissement = ANY(%s)""", [ids])}
    cheques = {c["idencaissement"]: c for c in _lignes(
        """SELECT op.idencaissement, c.idcheque, c.montantinitial, c.soldedisponible, c.statut, c.datedepot
           FROM stdchequeoperation op JOIN stdcheque c ON c.idcheque = op.idcheque WHERE op.idencaissement = ANY(%s)""", [ids])}
    encaisses = {q["numeroquittance"]: q["encaisse"] for q in _lignes(
        "SELECT numeroquittance, COALESCE(mt_encaisse, 0) AS encaisse FROM stdquittance WHERE numeroquittance = ANY(%s)", [list({l["numeroquittance"] for l in brutes})])}
    libelles_cheque = {"A_DEPOSER": "À déposer", "ENCAISSE": "Encaissé", "IMPAYE": "Impayé", "REENCAISSE": "Réencaissé",
                       "ANNULE": "Annulé définitivement"}
    groupes = OrderedDict((c, None) for c in cles)
    for brute in brutes:
        complement = complements[brute["idencaissement"]]
        groupe = groupes.get(cle(complement))
        if groupe is None:
            if cle(complement) not in groupes:
                continue
            groupe = groupes[cle(complement)] = {
                "Cle": "-".join(str(x) for x in cle(complement)), "Mode": brute["mode"] or "", "Reference": brute["reference"] or "", "Banque": brute["banque"] or "",
                "Emetteur": complement["emetteur"] or "", "DateCheque": _iso(complement["datecheque"]), "DateReception": _iso(complement["datereceptioncheque"]),
                "Cheque": None, "Montant": 0.0, "MontantReverse": 0.0, "Pieces": [], "Lignes": [],
            }
        cheque = cheques.get(brute["idencaissement"])
        if cheque and not groupe["Cheque"]:
            groupe["Cheque"] = {"IdCheque": cheque["idcheque"], "MontantInitial": _nombre(cheque["montantinitial"]),
                                "SoldeDisponible": _nombre(cheque["soldedisponible"]), "Statut": cheque["statut"],
                                "LibelleStatut": libelles_cheque.get(cheque["statut"], cheque["statut"] or ""), "DateDepot": _iso(cheque["datedepot"])}
        ligne = _ligne_encaissement(brute, restes)
        ligne.update({"IdContrat": brute["idcontrat"], "Operateur": complement["operateur"] or "",
                      "ResteDuQuittance": _nombre(reste_a_encaisser(brute["primettc"], encaisses.get(brute["numeroquittance"])))})
        groupe["Lignes"].append(ligne)
        if ligne["NumeroPiece"] and ligne["NumeroPiece"] not in groupe["Pieces"]:
            groupe["Pieces"].append(ligne["NumeroPiece"])
        if ligne["Statut"] not in ("ANNULE", "IMPAYE"):
            groupe["Montant"] += ligne["Montant"]
            groupe["MontantReverse"] += ligne["MontantReverse"]
    reglements = [g for g in groupes.values() if g]
    for groupe in reglements:
        groupe["NombrePolices"] = len({l["NumeroPolice"] for l in groupe["Lignes"]})
        groupe["NombreQuittances"] = len({l["NumeroQuittance"] for l in groupe["Lignes"]})
        groupe["Annule"] = all(l["Statut"] in ("ANNULE", "IMPAYE") for l in groupe["Lignes"])
    return {"Reglements": reglements, "Tronque": tronque}


@api_view(["GET"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
def recherche_reglements(request):
    """GET /api/finance/encaissements/recherche/?q=&mode=&du=&au= : à quoi a servi un règlement. Qui l'a saisi (Operateur)
    n'est envoyé qu'avec le droit encaissements.auteur."""
    try:
        resultat = rechercher_reglements(request.query_params)
    except ErreurFinance as erreur:
        return _erreur(erreur)
    resultat["VoirAuteur"] = a_le_droit(request.user, DROIT_AUTEUR_ENCAISSEMENT)
    lignes = [ligne for reglement in resultat["Reglements"] for ligne in reglement["Lignes"]]
    if resultat["VoirAuteur"]:
        noms = _operateurs({ligne["IdEncaissement"] for ligne in lignes})
        for ligne in lignes:
            ligne["Operateur"], ligne["SaisieLe"] = noms.get(ligne["IdEncaissement"], ("", None))
    else:
        for ligne in lignes:
            ligne.pop("Operateur", None)
    return Response(resultat)


@api_view(["GET"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
def etat_encaissements(request):
    """GET /api/finance/encaissements/?du=&au=&compagnie=&mode=&statut= : état récapitulatif ; « Saisi par » (Operateur) de
    chaque ligne avec le droit encaissements.auteur."""
    try:
        return Response(donnees_etat_encaissements(request.query_params, utilisateur=request.user))
    except ErreurFinance as erreur:
        return _erreur(erreur)


DROIT_AUTEUR_ENCAISSEMENT = "encaissements.auteur"


def _operateurs(ids_encaissement):
    """{idencaissement: (nom de l'utilisateur qui a saisi la pièce, jour de saisie si elle n'a pas d'auteur)} ; adresse si
    le compte n'a pas de nom. Sans auteur : pièce reprise de l'ancien logiciel (entrée en base les 02 et 03/12/2025)."""
    from .encaissements_police import SQL_NOM_COMPTE

    if not ids_encaissement:
        return {}
    return {l["idencaissement"]: (l["nom"] or "", None if l["nom"] or not l["jour"] else l["jour"].isoformat()) for l in _lignes(
        f"""SELECT e.idencaissement, CASE WHEN u.id IS NULL THEN NULL ELSE {SQL_NOM_COMPTE} END AS nom, e.datesaisie::date AS jour
            FROM stdencaissement e LEFT JOIN account_uranususer u ON u.id = e.idutilisateur
            WHERE e.idencaissement = ANY(%s)""", [list(ids_encaissement)])}


def donnees_etat_encaissements(parametres, utilisateur=None):
    """État des encaissements (écran, bordereau récapitulatif imprimé et Excel) : une ligne par quittance encaissée
    du … au … (date de saisie), filtres compagnie, produit, mode, statut et recherche ; annulés et chèques impayés hors totaux."""
    du = _date(parametres.get("du"), "Du", obligatoire=False) or date(date.today().year, 1, 1)
    au = _date(parametres.get("au"), "Au", obligatoire=False) or date.today()
    if du > au:
        raise ErreurFinance("Le début de la période dépasse sa fin.")
    # Contre-passations d'une annulation (montants négatifs) écartées : la ligne d'origine porte
    # le statut « Annulé » et son motif
    conditions, params = ["e.dateencaissement::date BETWEEN %s AND %s", "de.montant_encaissement > 0"], [du, au]
    if parametres.get("compagnie"):
        conditions.append("cie.idcompagnie = %s")
        params.append(_entier(parametres["compagnie"], "Compagnie"))
    if parametres.get("mode"):
        conditions.append("e.idmodepaiement = %s")
        params.append(_entier(parametres["mode"], "Mode"))
    produits, recherche = _produits(parametres), recherche_demandee(parametres.get("q"))
    if produits:
        conditions.append("q.idproduit = ANY(%s)")
        params.append(produits)
    brutes = _lignes(SQL_LIGNES_ENCAISSEMENT + " WHERE " + " AND ".join(conditions) + " ORDER BY e.dateencaissement, e.idencaissement, de.iddetailencaissement", params)
    restes = _restes_nets({l["numeroquittance"] for l in brutes})
    lignes = retenir([_ligne_encaissement(l, restes) for l in brutes], recherche, CHAMPS_ENCAISSEMENT)
    statut = parametres.get("statut")
    if statut:
        lignes = [l for l in lignes if l["Statut"] == statut]
    # Qui a saisi chaque pièce : seulement avec le droit « Voir qui a encaissé » (vide : historique repris de l'ancien logiciel)
    voir_auteur = utilisateur is not None and a_le_droit(utilisateur, DROIT_AUTEUR_ENCAISSEMENT)
    if voir_auteur:
        noms = _operateurs({l["IdEncaissement"] for l in lignes})
        for l in lignes:
            l["Operateur"], l["SaisieLe"] = noms.get(l["IdEncaissement"], ("", None))

    def totaux(cle):
        resultat = {}
        for l in lignes:
            if l["Statut"] in ("ANNULE", "IMPAYE"):
                continue
            groupe = resultat.setdefault(l[cle] or "-", {"Libelle": l[cle] or "-", "Nombre": 0, "Montant": 0.0, "Reverse": 0.0})
            groupe["Nombre"] += 1
            groupe["Montant"] += l["Montant"]
            groupe["Reverse"] += l["MontantReverse"]
        return sorted(resultat.values(), key=lambda g: -g["Montant"])

    valides = [l for l in lignes if l["Statut"] not in ("ANNULE", "IMPAYE")]
    return {
        "Du": du.isoformat(), "Au": au.isoformat(), "Filtres": texte_filtres(libelle_produits(produits), recherche),
        "Lignes": lignes,
        "ParMode": totaux("Mode"),
        "ParCompagnie": totaux("Compagnie"),
        "ParStatut": [
            {"Statut": s, "Libelle": LIBELLES_STATUT[s], "Nombre": sum(1 for l in lignes if l["Statut"] == s),
             "Montant": sum(l["Montant"] for l in lignes if l["Statut"] == s)}
            for s in LIBELLES_STATUT if any(l["Statut"] == s for l in lignes)
        ],
        "Total": {"Nombre": len(valides), "Montant": sum(l["Montant"] for l in valides),
                  "Reverse": sum(l["MontantReverse"] for l in valides),
                  "ResteAReverser": sum(l["ResteAReverser"] for l in valides),
                  "DirectATransmettre": sum(l["DirectATransmettre"] for l in valides)},
        "DebutReversements": debut_reversements().isoformat(),
        "VoirAuteur": voir_auteur,
    }


# ------------------------------------------------------------------ reversements
@api_view(["GET"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
def lignes_a_reverser(request):
    """GET /api/finance/reversements/a-reverser/?compagnie= : primes encaissées non encore reversées."""
    try:
        id_compagnie = _entier(request.query_params.get("compagnie"), "Compagnie")
    except ErreurFinance as erreur:
        return _erreur(erreur)
    lignes = _lignes(
        SQL_LIGNES_ENCAISSEMENT + """
        WHERE cie.idcompagnie = %s AND NOT COALESCE(e.piece_annulee, FALSE)
          AND de.montant_encaissement > COALESCE(de.montantreglement, 0)
          AND e.dateencaissement::date >= %s
        ORDER BY e.dateencaissement, de.iddetailencaissement
        """,
        [id_compagnie, debut_reversements()],
    )
    # Décaissements jamais reversés : déduits du reste à reverser de leur quittance
    restes = _restes_nets({l["numeroquittance"] for l in lignes})
    resultat = [_ligne_encaissement(l, restes) for l in lignes if not _est_decaissement(l)]
    return Response({
        "Lignes": [l for l in resultat if l["ResteAReverser"] > 0],
        "DebutReversements": debut_reversements().isoformat(),
    })


def _entete_reversement(ligne):
    valide = bool(ligne["valide"])
    return {
        "IdReversement": ligne["idreversement"],
        "Numero": (ligne["numeroreversement"] or "").strip(),
        "DateReversement": _iso(ligne["datereversement"]),
        "IdCompagnie": ligne["idcompagnie"],
        "Compagnie": ligne["compagnie"] or "",
        "Montant": _nombre(ligne["montantreversement"]),
        "NombreQuittances": ligne["nombre"],
        "Commissions": _nombre(ligne["commissions"]),
        "Valide": valide,
        "DateValidation": _iso(ligne["datevalidation"]),
        "Mode": ligne["mode"] or "",
        "Reference": (ligne["numerocheque"] or ligne["comptecompensation"] or "").strip(),
        "Banque": ligne["banque"] or "",
        "Statut": "PAYE" if valide else "A_PAYER",
        "LibelleStatut": "Payé à la compagnie" if valide else "À payer à la compagnie",
    }


# Commission due au cabinet sur une ligne de reversement : commission et accessoires du cabinet en entier sur le premier
# reversement (non annulé) de la quittance, rien sur les suivants ; rien sur la part Santé d'Oreole Santé, dont les honoraires
# sont gardés à l'encaissement et ne se réclament pas (SQL_EST_OREOLE)
COMMISSION_DUE = """CASE WHEN """ + SQL_EST_OREOLE + """ THEN 0
    WHEN {d}.iddetailreversement = (
        SELECT MIN(d1.iddetailreversement) FROM stddetailreversement d1
        JOIN stdreversementcompagnie r1 ON r1.idreversement = d1.idreversement AND NOT COALESCE(r1.pieceannulee, FALSE)
        JOIN stddetailencaissement de1 ON de1.iddetailencaissement = d1.iddetailencaissement
        WHERE de1.numeroquittance = {de}.numeroquittance)
    THEN COALESCE({ct}.commissionintermediaire, 0) + """ + SQL_ACC_COURTIER + """
    ELSE 0 END"""


SQL_REVERSEMENTS = """
    SELECT r.idreversement, r.numeroreversement, r.datereversement, r.idcompagnie, cie.raisonsociale AS compagnie,
           r.montantreversement, r.valide, r.datevalidation, r.numerocheque, r.comptecompensation,
           m.libellemodepaiement AS mode, NULLIF(TRIM(b.libelle), '') AS banque,
           (SELECT COUNT(*) FROM stddetailreversement d WHERE d.idreversement = r.idreversement) AS nombre,
           (SELECT COALESCE(SUM(""" + COMMISSION_DUE.format(d="d", de="de", ct="ct") + """), 0)
            FROM stddetailreversement d
            JOIN stddetailencaissement de ON de.iddetailencaissement = d.iddetailencaissement
            JOIN stdquittance q ON q.numeroquittance = de.numeroquittance
            LEFT JOIN LATERAL (SELECT c.iddevis, c.commissionintermediaire, c.accessoireintermediaire FROM stdcontrat c
                               WHERE c.idquittance = q.idquittance ORDER BY c.idcontrat LIMIT 1) ct ON TRUE
            WHERE d.idreversement = r.idreversement) AS commissions
    FROM stdreversementcompagnie r
    LEFT JOIN stdcompagnie cie ON cie.idcompagnie = r.idcompagnie
    LEFT JOIN stdmodeencaissement m ON m.idmodeencaissement = r.idmodereversement
    LEFT JOIN stdbanque b ON b.idbanque = r.idbanque
    WHERE NOT COALESCE(r.pieceannulee, FALSE)
"""


def _lire_reversement(id_reversement):
    entetes = _lignes(SQL_REVERSEMENTS + " AND r.idreversement = %s", [id_reversement])
    if not entetes:
        return None
    lignes = _lignes(
        SQL_LIGNES_ENCAISSEMENT.replace(
            "FROM stddetailencaissement de",
            "FROM stddetailreversement dr JOIN stddetailencaissement de ON de.iddetailencaissement = dr.iddetailencaissement",
        ).replace("SELECT de.iddetailencaissement,", "SELECT dr.iddetailreversement, dr.montantreverse AS montantdetailreverse, "
                  + COMMISSION_DUE.format(d="dr", de="de", ct="ct") + " AS commissiondue, de.iddetailencaissement,")
        + " WHERE dr.idreversement = %s ORDER BY e.dateencaissement, de.iddetailencaissement",
        [id_reversement],
    )
    details = []
    for l in lignes:
        details.append({
            **_ligne_bordereau(l),
            "IdDetailReversement": l["iddetailreversement"],
            "NumeroPiece": l["numeropiece"] or "",
            "DateEncaissement": _iso(l["dateencaissement"]),
            "Mode": l["mode"] or "",
            "Reference": l["reference"] or "",
            "MontantReverse": _nombre(l["montantdetailreverse"]),
            "CommissionDue": _nombre(l["commissiondue"]),
        })
    return {**_entete_reversement(entetes[0]), "Lignes": details}


@api_view(["GET", "POST"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated, EcrituresAdministrateur])
def reversements(request):
    """GET /api/finance/reversements/?compagnie=&du=&au= ; POST : reverser des primes encaissées.
    POST { IdCompagnie, DateReversement, Lignes: [{ IdDetailEncaissement, Montant }] }"""
    if request.method == "GET":
        conditions, params = [], []
        if request.query_params.get("compagnie"):
            conditions.append("r.idcompagnie = %s")
            params.append(int(request.query_params["compagnie"]))
        try:
            for cle, operateur in (("du", ">="), ("au", "<=")):
                if request.query_params.get(cle):
                    conditions.append(f"r.datereversement {operateur} %s")
                    params.append(_date(request.query_params[cle], cle))
        except ErreurFinance as erreur:
            return _erreur(erreur)
        sql = SQL_REVERSEMENTS + "".join(f" AND {c}" for c in conditions) + " ORDER BY r.datereversement DESC, r.idreversement DESC"
        return Response({"Reversements": [_entete_reversement(l) for l in _lignes(sql, params)]})

    try:
        donnees = request.data
        id_compagnie = _entier(donnees.get("IdCompagnie"), "Compagnie")
        date_reversement = _date(donnees.get("DateReversement") or date.today(), "Date du reversement")
        lignes = donnees.get("Lignes") or []
        if not lignes:
            raise ErreurFinance("Cochez au moins une prime encaissée à reverser.")
        ids = [_entier(l.get("IdDetailEncaissement"), "Ligne d'encaissement") for l in lignes]
        montants = [_montant(l.get("Montant"), "Montant à reverser") for l in lignes]
        if len(set(ids)) != len(ids):
            raise ErreurFinance("Une même ligne d'encaissement est cochée deux fois.")
        # Les lignes doivent être des primes de cette compagnie, encaissées et non annulées
        controle = _lignes(
            SQL_LIGNES_ENCAISSEMENT + " WHERE de.iddetailencaissement = ANY(%s)", [ids]
        )
        par_id = {l["iddetailencaissement"]: l for l in controle}
        restes = _restes_nets({l["numeroquittance"] for l in controle})
        for id_ligne, montant in zip(ids, montants):
            ligne = par_id.get(id_ligne)
            if not ligne:
                raise ErreurFinance(f"Ligne d'encaissement {id_ligne} introuvable.")
            if ligne["idcompagnie"] != id_compagnie:
                raise ErreurFinance(f"La quittance {ligne['numeroquittance']} n'est pas une affaire de cette compagnie.")
            if ligne["annulee"]:
                raise ErreurFinance(f"L'encaissement de la quittance {ligne['numeroquittance']} est annulé.")
            if _est_decaissement(ligne):
                raise ErreurFinance(f"La quittance {ligne['numeroquittance']} : un décaissement ne se reverse pas.")
            if ligne["sansreversement"]:
                raise ErreurFinance(f"La quittance {ligne['numeroquittance']} : {SANS_REVERSEMENT}.")
            if _est_direct(ligne):
                raise ErreurFinance(f"La quittance {ligne['numeroquittance']} a été réglée à l'ordre de la compagnie : elle ne se reverse pas, "
                                    "elle passe au bordereau de réclamation de commission.")
            # Reste net : décaissements de la quittance déduits
            reste = restes.get(id_ligne, ZERO)
            if montant > reste:
                raise ErreurFinance(
                    f"Quittance {ligne['numeroquittance']} : {f'{montant:,.0f}'.replace(',', ' ')} F dépasse le reste à reverser "
                    f"({f'{reste:,.0f}'.replace(',', ' ')} F, décaissements déduits)."
                )
        total = sum(montants)
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute(
                "CALL sp_enregistrement_reversement(%s, %s, %s::integer[], %s::numeric[], NULL, %s, 1, %s, '', '', '', '', 0, '')",
                [request.user.id, id_compagnie, ids, montants, date_reversement, total],
            )
            id_reversement, message = cursor.fetchone()
            if not id_reversement:
                raise ErreurFinance(message or "Le reversement n'a pas été enregistré.")
    except ErreurFinance as erreur:
        return _erreur(erreur)
    except Exception as erreur:  # message de la procédure (RAISE EXCEPTION)
        return _erreur(erreur)
    return Response(_lire_reversement(id_reversement), status=status.HTTP_201_CREATED)


@api_view(["GET"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
def reversement(request, id_reversement):
    """GET /api/finance/reversements/<id>/ : en-tête et lignes du bordereau de reversement."""
    resultat = _lire_reversement(id_reversement)
    if not resultat:
        return Response({"error": "Reversement introuvable."}, status=status.HTTP_404_NOT_FOUND)
    return Response(resultat)


# Paiement d'un bordereau de reversement par le cabinet : chèque, virement (demande du 2026-10-21) ou espèces (demande du
# 2026-11-23) ; la banque ne se saisit que pour un chèque ou un virement
MODES_PAIEMENT_CABINET = ("CHQ", "VIR", "ESP")
MODES_PAIEMENT_CABINET_BANQUE = ("CHQ", "VIR")


def controle_paiement_cabinet(donnees):
    """Paiement d'un bordereau de reversement par le cabinet : par chèque, par virement ou en espèces ; banque du cabinet
    obligatoire pour un chèque ou un virement, numéro obligatoire pour un chèque. Renvoie le mode de paiement."""
    id_mode = _entier(donnees.get("IdMode"), "Paiement (chèque, virement ou espèces)")
    mode = _lignes(
        "SELECT UPPER(TRIM(COALESCE(abregereglement, ''))) AS abrege, LOWER(COALESCE(libellemodepaiement, '')) AS libelle "
        "FROM stdmodeencaissement WHERE idmodeencaissement = %s", [id_mode])
    # « À la compagnie » (chèque du client) et « Espèce PPA » ne sont pas des paiements du cabinet
    if (not mode or mode[0]["abrege"] not in MODES_PAIEMENT_CABINET
            or "compagnie" in mode[0]["libelle"] or "ppa" in mode[0]["libelle"]):
        raise ErreurFinance("Paiement de la compagnie : par chèque, par virement ou en espèces.")
    if mode[0]["abrege"] in MODES_PAIEMENT_CABINET_BANQUE and _entier(donnees.get("IdBanque"), "Banque", obligatoire=False) <= 1:
        raise ErreurFinance("Banque du cabinet : à renseigner.")
    if mode[0]["abrege"] == "CHQ" and not str(donnees.get("NumeroCheque") or "").strip():
        raise ErreurFinance("N° du chèque : à renseigner.")
    return id_mode


def date_paiement_cabinet(valeur, id_mode, id_banque=0, numero="", id_reversement=0):
    """Date portée par le chèque ou le virement du cabinet, imprimée au bas du bordereau et dans le courrier : jamais supposée pour un
    chèque ou un virement (espèces : le jour même), ni postérieure à aujourd'hui ; un même chèque ne porte qu'une date."""
    lignes = _lignes("SELECT UPPER(TRIM(COALESCE(abregereglement, ''))) AS abrege FROM stdmodeencaissement WHERE idmodeencaissement = %s", [id_mode])
    abrege = lignes[0]["abrege"] if lignes else ""
    libelle = {"CHQ": "Date du chèque", "VIR": "Date du virement"}.get(abrege, "Date du paiement")
    jour = _date(valeur or (None if abrege in MODES_PAIEMENT_CABINET_BANQUE else date.today()), libelle)
    if jour > date.today():
        raise ErreurFinance(f"{libelle} : le {jour:%d/%m/%Y} n'est pas encore passé, vérifiez l'année.")
    numero = str(numero or "").strip()
    if abrege == "CHQ" and numero:
        autres = _lignes(
            """SELECT r.datereversement, COALESCE(NULLIF(TRIM(b.numero), ''), TRIM(r.numeroreversement)) AS bordereau
               FROM stdreversementcompagnie r JOIN stdmodeencaissement m ON m.idmodeencaissement = r.idmodereversement AND UPPER(TRIM(m.abregereglement)) = 'CHQ'
               LEFT JOIN lephare_bordereau_reversement b ON b.idreversement = r.idreversement
               WHERE r.valide AND NOT COALESCE(r.pieceannulee, FALSE) AND COALESCE(b.nature, 'REVERSEMENT') = 'REVERSEMENT' AND r.idbanque = %s
                 AND UPPER(TRIM(r.numerocheque)) = UPPER(%s) AND r.datereversement <> %s AND r.idreversement <> %s
               ORDER BY r.idreversement DESC LIMIT 1""", [_entier(id_banque, "Banque", obligatoire=False), numero, jour, id_reversement or 0])
        if autres:
            raise ErreurFinance(f"Le chèque n° {numero} est déjà enregistré à la date du {autres[0]['datereversement']:%d/%m/%Y} "
                                f"(bordereau N° {autres[0]['bordereau']}) : vérifiez le numéro ou la date.")
    return jour


@api_view(["POST"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated, EcrituresAdministrateur])
def valider_reversement(request, id_reversement):
    """POST /api/finance/reversements/<id>/valider/ : paiement du reversement à la compagnie.
    { IdMode, IdBanque, NumeroCheque, NomEmetteur, ReferenceCompensation, DateReversement }"""
    try:
        donnees = request.data
        id_mode = controle_paiement_cabinet(donnees)
        date_reversement = date_paiement_cabinet(donnees.get("DateReversement"), id_mode, donnees.get("IdBanque"), donnees.get("NumeroCheque"),
                                                 id_reversement)
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute(
                "CALL sp_validation_reversement(%s, %s, %s, %s, %s, %s, %s, '', %s, '')",
                [
                    request.user.id, id_reversement, id_mode, date_reversement,
                    _entier(donnees.get("IdBanque"), "Banque", obligatoire=False) or 1,
                    str(donnees.get("NumeroCheque") or "").strip()[:50],
                    str(donnees.get("NomEmetteur") or "").strip()[:50],
                    str(donnees.get("ReferenceCompensation") or "").strip()[:50],
                ],
            )
    except ErreurFinance as erreur:
        return _erreur(erreur)
    except Exception as erreur:
        return _erreur(erreur)
    return Response(_lire_reversement(id_reversement))


# ------------------------------------------------------------------ commissions
# Lignes de reversements PAYÉS à la compagnie : commission due, réclamée, payée, reste
SQL_COMMISSIONS = """
    SELECT d.iddetailreversement, r.idreversement, r.numeroreversement, r.datereversement, r.idcompagnie,
           cie.raisonsociale AS compagnie, d.montantreverse, q.idquittance, q.numeroquittance, q.numeropolice,
           q.primenette, q.primettc, q.dateeffet::date AS dateeffet, q.dateexpiration::date AS dateexpiration,
           q.idproduit, p.libelleproduit AS branche,
           TRIM(cl.nom || ' ' || COALESCE(cl.prenoms, '')) AS client, ct.numeroavenant,
           CASE WHEN UPPER(TRIM(COALESCE(ct.numeropolicecompagnie, ''))) IN ('', 'RAS', 'NEANT') THEN NULL
                ELSE TRIM(ct.numeropolicecompagnie) END AS policecompagnie,
           COALESCE(ct.taux_commission, 0) AS taux, COALESCE(ct.commissionintermediaire, 0) AS commissionht,
           """ + SQL_ACC_COURTIER.format(ct="ct") + """ AS acccourtier, """ + SQL_PART_COMPAGNIE.format(ct="ct") + """ AS partcompagnie,
           public.fn_lephare_prime_ht(ct.primenette, ct.accessoire, ct.taxe, ct.fga, ct.cedeao, ct.primettc, ct.primeimposee) AS primeht,
           bo.numero AS numerobordereau, COALESCE(bo.datebordereau, r.datereversement) AS datebordereau,
           """ + COMMISSION_DUE.format(d="d", de="de", ct="ct") + """ AS commissiondue,
           rc.id AS idreclamation, rc.reference AS reclamation, rc.date_emission AS datereclamation,
           COALESCE((SELECT SUM(dp.montant_commission_paye) FROM std_detail_paiement_commission dp
                     WHERE dp.detail_reversement_id = d.iddetailreversement AND NOT dp.est_annule), 0) AS commissionpayee
    FROM stddetailreversement d
    JOIN stdreversementcompagnie r ON r.idreversement = d.idreversement
    JOIN stddetailencaissement de ON de.iddetailencaissement = d.iddetailencaissement
    JOIN stdquittance q ON q.numeroquittance = de.numeroquittance
    LEFT JOIN LATERAL (SELECT c.* FROM stdcontrat c WHERE c.idquittance = q.idquittance ORDER BY c.idcontrat LIMIT 1) ct ON TRUE
    LEFT JOIN lephare_bordereau_reversement bo ON bo.idreversement = r.idreversement
    LEFT JOIN stdcompagnie cie ON cie.idcompagnie = r.idcompagnie
    LEFT JOIN stdproduit p ON p.idproduit = q.idproduit
    LEFT JOIN stdclient cl ON cl.idclient = q.idclient
    LEFT JOIN LATERAL (SELECT x.id, x.reference, x.date_emission FROM std_detail_reclamation_commission dx
                       JOIN std_reclamation_commission x ON x.id = dx.reclamation_id
                       WHERE dx.detail_reversement_id = d.iddetailreversement AND x.statut <> 'ANNULEE'
                       ORDER BY x.id DESC LIMIT 1) rc ON TRUE
    WHERE r.valide AND NOT COALESCE(r.pieceannulee, FALSE) AND NOT COALESCE(bo.annule, FALSE)
"""

LIBELLES_COMMISSION = {
    "A_RECLAMER": "À réclamer",
    "RECLAMEE": "Réclamée, non payée",
    "PARTIELLE": "Partiellement payée",
    "PAYEE": "Payée",
}


def _branche(id_produit, libelle):
    """Libellé de la branche des bordereaux d'OREOLE (« Automobile », « Individuelle Accidents »…)."""
    from .views_bordereaux import _branche as branche_bordereau  # import différé : views_bordereaux importe ce module

    return branche_bordereau(id_produit, libelle)


def _ligne_commission(l):
    due, payee = _franc(l["commissiondue"]), _franc(l["commissionpayee"])
    if due > 0 and payee >= due:
        statut = "PAYEE"
    elif payee > 0:
        statut = "PARTIELLE"
    elif l["idreclamation"]:
        statut = "RECLAMEE"
    else:
        statut = "A_RECLAMER"
    return {
        "IdDetailReversement": l["iddetailreversement"],
        "IdReversement": l["idreversement"],
        "NumeroReversement": (l["numeroreversement"] or "").strip(),
        "DateReversement": _iso(l["datereversement"]),
        "IdCompagnie": l["idcompagnie"],
        "Compagnie": l["compagnie"] or "",
        "IdQuittance": l["idquittance"],
        "NumeroQuittance": l["numeroquittance"],
        "NumeroPolice": l["numeropolice"] or "",
        "NumeroAvenant": (l["numeroavenant"] or "").strip(),
        "Branche": l["branche"] or "",
        "Client": l["client"] or "",
        "DateEffet": _iso(l["dateeffet"]),
        "DateExpiration": _iso(l["dateexpiration"]),
        "IdProduit": l["idproduit"],
        "Assurance": _branche(l["idproduit"], l["branche"]),
        "PoliceCompagnie": l["policecompagnie"] or "",
        "NumeroBordereau": l["numerobordereau"],
        "DateBordereau": _iso(l["datebordereau"]),
        "PrimeNette": _nombre(l["primenette"]),
        "PrimeHT": _nombre(round(l["primeht"] or 0)),
        "PrimeTtc": _nombre(part_compagnie(l["primettc"], l["partcompagnie"])),
        "Taux": _nombre(l["taux"]),
        "CommissionHT": _nombre(l["commissionht"]),
        "AccCourtier": _nombre(l["acccourtier"]),
        "MontantReverse": _nombre(l["montantreverse"]),
        "CommissionDue": _nombre(due),
        "CommissionPayee": _nombre(payee),
        "Reste": _nombre(max(due - payee, ZERO)),
        "IdReclamation": l["idreclamation"],
        "Reclamation": l["reclamation"] or "",
        "DateReclamation": _iso(l["datereclamation"]),
        "Statut": statut,
        "LibelleStatut": LIBELLES_COMMISSION[statut],
    }


def _commissions(id_compagnie=None, du=None, au=None, ids=None, id_reclamation=None, produits=None, recherche="", id_reversement=None):
    conditions, params = [], []
    if id_reversement:
        conditions.append("r.idreversement = %s")
        params.append(id_reversement)
    if id_compagnie:
        conditions.append("r.idcompagnie = %s")
        params.append(id_compagnie)
    if du:
        conditions.append("r.datereversement >= %s")
        params.append(du)
    if au:
        conditions.append("r.datereversement <= %s")
        params.append(au)
    if ids is not None:
        conditions.append("d.iddetailreversement = ANY(%s)")
        params.append(list(ids))
    if id_reclamation:
        conditions.append("d.iddetailreversement IN (SELECT detail_reversement_id FROM std_detail_reclamation_commission WHERE reclamation_id = %s)")
        params.append(id_reclamation)
    if produits:
        conditions.append("q.idproduit = ANY(%s)")
        params.append(list(produits))
    sql = SQL_COMMISSIONS + "".join(f" AND {c}" for c in conditions) + " ORDER BY r.datereversement, d.iddetailreversement"
    # Reversements suivants d'une quittance (solde) : sans commission, la commission entière étant due au premier
    lignes = [_ligne_commission(l) for l in _lignes(sql, params) if l["commissiondue"] or l["commissionpayee"]]
    return retenir(lignes, recherche, CHAMPS_COMMISSION)


def _totaux_commissions(lignes):
    return {
        "Nombre": len(lignes),
        "PrimesReversees": sum(l["MontantReverse"] for l in lignes),
        "CommissionDue": sum(l["CommissionDue"] for l in lignes),
        "CommissionPayee": sum(l["CommissionPayee"] for l in lignes),
        "Reste": sum(l["Reste"] for l in lignes),
    }


# Regroupements du filtre « statut » de l'état des commissions (en plus des statuts de LIBELLES_COMMISSION)
FILTRES_COMMISSION = {
    "PAYEES": lambda l: l["CommissionPayee"] > 0,
    "NON_PAYEES": lambda l: l["Reste"] > 0,
    # Réclamées à l'assureur, pas encore payées en totalité (bordereau récapitulatif émis)
    "RECLAMEES": lambda l: bool(l["IdReclamation"]) and l["Reste"] > 0,
}


def _tableau_commissions(lignes, jour):
    """Situation des commissions de toutes les quittances de la sélection (compagnie, produit, période, recherche), quel que soit le filtre
    de statut du tableau : synthèse, nombre et montant par filtre, synthèse par compagnie, règlements des assureurs imputés
    sur ces quittances (par mois du règlement, ce mois-ci, derniers reçus) et bordereaux en attente de règlement."""
    compteurs = {"A_RECLAMER": [l for l in lignes if l["Statut"] == "A_RECLAMER"], "TOUTES": lignes}
    compteurs.update({cle: [l for l in lignes if retenue(l)] for cle, retenue in FILTRES_COMMISSION.items()})
    montant = {"PAYEES": "CommissionPayee", "TOUTES": "CommissionDue"}

    par_compagnie = OrderedDict()
    for l in lignes:
        par_compagnie.setdefault((l["IdCompagnie"], l["Compagnie"]), []).append(l)
    compagnies = [{"IdCompagnie": i, "Compagnie": c, **_synthese_commissions(ls)} for (i, c), ls in par_compagnie.items()]
    compagnies.sort(key=lambda g: (-g["CommissionDue"], g["Compagnie"]))

    reglements = _reglements_commissions([l["IdDetailReversement"] for l in lignes if l["CommissionPayee"]])
    par_mois = {}
    for p in reglements:
        cle = (p["DatePaiement"] or "")[:7]
        par_mois[cle] = par_mois.get(cle, 0) + p["Montant"]
    # Douze derniers mois, jusqu'au mois du jour (mois sans règlement à 0)
    mois = [date(jour.year + (jour.month - 1 - k) // 12, (jour.month - 1 - k) % 12 + 1, 1).strftime("%Y-%m") for k in range(11, -1, -1)]

    en_attente = [l for l in compteurs["RECLAMEES"] if l["DateReclamation"]]
    plus_ancienne = min((l["DateReclamation"] for l in en_attente), default=None)
    return {
        **_synthese_commissions(lignes),
        "Compteurs": {
            cle: {"Nombre": len(ls), "Montant": round(sum(l[montant.get(cle, "Reste")] for l in ls), 2)}
            for cle, ls in compteurs.items()
        },
        "ParCompagnie": compagnies,
        "Encaissements": {
            "ParMois": [{"Mois": m, "Montant": round(par_mois.get(m, 0), 2)} for m in mois],
            "CeMois": round(par_mois.get(jour.strftime("%Y-%m"), 0), 2),
            "NombreReglements": len(reglements),
            "Derniers": sorted(reglements, key=lambda p: (p["DatePaiement"] or "", p["IdPaiement"]), reverse=True)[:5],
        },
        "BordereauxEnAttente": len({l["IdReclamation"] for l in compteurs["RECLAMEES"]}),
        "PlusAncienneReclamation": plus_ancienne,
        "AncienneteMax": _jours(plus_ancienne, jour),
    }


@api_view(["GET"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
def etat_commissions(request):
    """GET /api/finance/commissions/?compagnie=&produit=&du=&au=&q=&statut= : quittances reversées et leur commission.
    statut : A_RECLAMER, RECLAMEE, PARTIELLE, PAYEE ou PAYEES / NON_PAYEES / RECLAMEES (regroupements).
    Lignes, Total et ParCompagnie suivent le statut ; Synthese porte sur toutes les quittances de la compagnie, du produit, de
    la période et de la recherche (commissions encaissées, en attente, à réclamer), situation au jour."""
    try:
        id_compagnie, du, au = _filtres_recapitulatif(request)
        affaires = _filtres_affaires(request)
    except ErreurFinance as erreur:
        return _erreur(erreur)
    toutes = _commissions(id_compagnie, du, au, **affaires)
    statut = request.query_params.get("statut")
    if statut in FILTRES_COMMISSION:
        lignes = [l for l in toutes if FILTRES_COMMISSION[statut](l)]
    elif statut:
        lignes = [l for l in toutes if l["Statut"] == statut]
    else:
        lignes = toutes
    par_compagnie = {}
    for l in lignes:
        groupe = par_compagnie.setdefault(l["Compagnie"], [])
        groupe.append(l)
    return Response({
        "Lignes": lignes,
        "Total": _totaux_commissions(lignes),
        "ParCompagnie": [{"Compagnie": c, **_totaux_commissions(ls)} for c, ls in sorted(par_compagnie.items())],
        "Synthese": _tableau_commissions(toutes, date.today()),
        "Situation": date.today().isoformat(),
    })


# ------------------------------------------------------------------ état récapitulatif des commissions
def _synthese_commissions(lignes):
    """Commissions dues = payées + en attente de paiement ; l'attente distingue les commissions réclamées à l'assureur
    (bordereau récapitulatif émis, règlement attendu) de celles qui ne sont pas encore réclamées."""
    def somme(valeurs):
        return round(sum(valeurs), 2)

    due = somme(l["CommissionDue"] for l in lignes)
    payee = somme(l["CommissionPayee"] for l in lignes)
    reclamee = somme(l["Reste"] for l in lignes if l["IdReclamation"])
    a_reclamer = somme(l["Reste"] for l in lignes if not l["IdReclamation"])
    return {
        "Nombre": len(lignes),
        "PrimesReversees": somme(l["MontantReverse"] for l in lignes),
        "CommissionDue": due,
        "CommissionPayee": payee,
        "EnAttenteReclamee": reclamee,
        "EnAttenteAReclamer": a_reclamer,
        "EnAttente": round(reclamee + a_reclamer, 2),
        "TauxRecouvrement": round(payee * 100 / due, 1) if due else 0.0,
    }


def cumul_reclamations(lignes, du=None, au=None):
    """Réclamations de commission émises du … au … (date d'émission du bordereau récapitulatif, annulées exclues), d'après
    les lignes de _commissions : commission réclamée cumulée, part déjà payée par les assureurs, reste et nombre de
    bordereaux (cadre « Reste à percevoir » du cockpit et du tableau de bord)."""
    debut, fin = _iso(du), _iso(au)
    retenues = [l for l in lignes if l["IdReclamation"] and l["DateReclamation"]
                and (not debut or l["DateReclamation"] >= debut) and (not fin or l["DateReclamation"] <= fin)]
    return {
        "Montant": round(sum(l["CommissionDue"] for l in retenues)),
        "Payees": round(sum(l["CommissionPayee"] for l in retenues)),
        "Reste": round(sum(l["Reste"] for l in retenues)),
        "Nombre": len({l["IdReclamation"] for l in retenues}),
    }


def _jours(depuis, jour):
    return (jour - date.fromisoformat(depuis[:10])).days if depuis else None


# Modes du règlement d'une commission par l'assureur (commissions.models.PaiementCommission.MODES_PAIEMENT)
MODES_REGLEMENT_COMMISSION = {"CHQ": "Chèque", "VIR": "Virement", "ESP": "Espèces", "PYM": "Paiement mobile"}


def _reglements_commissions(ids):
    """Règlements des assureurs imputés sur ces lignes de reversement (iddetailreversement), du plus ancien au plus récent :
    montant du règlement et part imputée sur ces lignes (Montant), dont le total est celui de leurs commissions payées."""
    if not ids:
        return []
    return [
        {
            "IdPaiement": p["id"], "Reference": p["reference"], "DatePaiement": _iso(p["date_paiement"]),
            "Compagnie": (p["compagnie"] or "").strip(), "IdReclamation": p["reclamation_id"], "Reclamation": p["reclamation"] or "",
            "Mode": MODES_REGLEMENT_COMMISSION.get(p["mode_paiement"], "Virement"),
            "ReferencePaiement": p["reference_paiement"] or "", "Banque": p["banque"] or "",
            "Nombre": p["nombre"], "MontantReglement": _nombre(p["montant_total"]), "Montant": _nombre(p["impute"]),
        }
        for p in _lignes(
            """
            SELECT pc.id, pc.reference, pc.date_paiement, pc.mode_paiement, pc.reference_paiement, pc.montant_total, pc.reclamation_id,
                   CASE WHEN UPPER(TRIM(COALESCE(bq.libelle, ''))) IN ('', 'NEANT', 'AUCUNE', 'AUCUN') THEN NULL
                        ELSE TRIM(bq.libelle) END AS banque,
                   COALESCE((SELECT STRING_AGG(DISTINCT x2.reference, ', ') FROM std_detail_paiement_commission dp2
                             JOIN std_detail_reclamation_commission dx2 ON dx2.detail_reversement_id = dp2.detail_reversement_id
                             JOIN std_reclamation_commission x2 ON x2.id = dx2.reclamation_id AND x2.statut <> 'ANNULEE'
                             WHERE dp2.paiement_id = pc.id AND NOT dp2.est_annule), x.reference) AS reclamation,
                   cie.raisonsociale AS compagnie,
                   SUM(dp.montant_commission_paye) AS impute, COUNT(DISTINCT dp.detail_reversement_id) AS nombre
            FROM std_detail_paiement_commission dp
            JOIN std_paiement_commission pc ON pc.id = dp.paiement_id
            LEFT JOIN std_reclamation_commission x ON x.id = pc.reclamation_id
            LEFT JOIN stdcompagnie cie ON cie.idcompagnie = pc.compagnie_id
            LEFT JOIN stdbanque bq ON bq.idbanque = pc.idbanque
            WHERE dp.detail_reversement_id = ANY(%s) AND NOT dp.est_annule
            GROUP BY pc.id, bq.libelle, x.reference, cie.raisonsociale
            ORDER BY pc.date_paiement, pc.id
            """,
            [list(ids)],
        )
    ]


def recapitulatif_commissions(id_compagnie=None, du=None, au=None, jour=None, produits=None, recherche=""):
    """État récapitulatif des commissions des primes reversées du … au … (date du reversement), situation au jour :
    synthèse par compagnie et par mois, règlements reçus des assureurs, bordereaux réclamés en attente de règlement
    (ancienneté depuis leur émission) et commissions pas encore réclamées. Les règlements sont comptés pour la part
    imputée sur ces quittances : leur total est celui des commissions payées."""
    jour = jour or date.today()
    lignes = _commissions(id_compagnie, du, au, produits=produits, recherche=recherche)
    par_compagnie, par_mois, par_reclamation, a_reclamer = OrderedDict(), OrderedDict(), OrderedDict(), OrderedDict()
    for l in sorted(lignes, key=lambda l: (l["Compagnie"], l["IdCompagnie"] or 0)):
        par_compagnie.setdefault((l["IdCompagnie"], l["Compagnie"]), []).append(l)
    for l in lignes:  # dans l'ordre des reversements
        par_mois.setdefault((l["DateReversement"] or "")[:7], []).append(l)
        if l["IdReclamation"]:
            par_reclamation.setdefault(l["IdReclamation"], []).append(l)
        elif l["Reste"] > 0:
            a_reclamer.setdefault((l["IdCompagnie"], l["Compagnie"]), []).append(l)

    reclamations = []
    for id_reclamation, ls in par_reclamation.items():
        reste = round(sum(l["Reste"] for l in ls), 2)
        if reste <= 0:
            continue
        reclamations.append({
            "IdReclamation": id_reclamation, "Reference": ls[0]["Reclamation"], "IdCompagnie": ls[0]["IdCompagnie"],
            "Compagnie": ls[0]["Compagnie"], "DateEmission": ls[0]["DateReclamation"],
            "Anciennete": _jours(ls[0]["DateReclamation"], jour), "Nombre": len(ls),
            "CommissionReclamee": round(sum(l["CommissionDue"] for l in ls), 2),
            "CommissionPayee": round(sum(l["CommissionPayee"] for l in ls), 2), "Reste": reste,
        })
    reclamations.sort(key=lambda r: (r["DateEmission"] or "", r["Reference"]))

    non_reclamees = []
    for (id_cie, compagnie), ls in sorted(a_reclamer.items(), key=lambda e: e[0][1]):
        plus_ancien = min(l["DateReversement"] or "" for l in ls) or None
        non_reclamees.append({
            "IdCompagnie": id_cie, "Compagnie": compagnie, "Nombre": len(ls),
            "Montant": round(sum(l["Reste"] for l in ls), 2), "PlusAncien": plus_ancien,
            "Anciennete": _jours(plus_ancien, jour),
        })

    reglements = _reglements_commissions([l["IdDetailReversement"] for l in lignes if l["CommissionPayee"]])

    nom = ""
    if id_compagnie:
        from .views_bordereaux import reglages_compagnie  # import différé : views_bordereaux importe ce module

        raison = next((l["Compagnie"] for l in lignes), "") or (
            (_lignes("SELECT raisonsociale FROM stdcompagnie WHERE idcompagnie = %s", [id_compagnie]) or [{}])[0]
            .get("raisonsociale") or "")
        nom = reglages_compagnie(id_compagnie, raison)["NomBordereau"]
    return {
        "IdCompagnie": id_compagnie, "Compagnie": nom, "Du": _iso(du), "Au": _iso(au), "Situation": jour.isoformat(),
        "Filtres": texte_filtres(libelle_produits(produits), recherche),
        "Total": _synthese_commissions(lignes),
        "ParCompagnie": [{"IdCompagnie": i, "Compagnie": c, **_synthese_commissions(ls)} for (i, c), ls in par_compagnie.items()],
        "ParMois": [{"Mois": m, **_synthese_commissions(ls)} for m, ls in par_mois.items()],
        "Reglements": reglements,
        "Reclamations": reclamations,
        "NonReclamees": non_reclamees,
        "Lignes": lignes,
    }


def _filtres_recapitulatif(request):
    du = _date(request.query_params.get("du"), "Du", obligatoire=False)
    au = _date(request.query_params.get("au"), "Au", obligatoire=False)
    if du and au and du > au:
        raise ErreurFinance("Le début de la période dépasse sa fin.")
    return _entier(request.query_params.get("compagnie"), "Compagnie", obligatoire=False) or None, du, au


def _filtres_affaires(request):
    """?produit= et ?q= des états de commissions, en plus de la compagnie et de la période."""
    return {"produits": _produits(request.query_params), "recherche": recherche_demandee(request.query_params.get("q"))}


@api_view(["GET"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
def etat_recapitulatif_commissions(request):
    """GET /api/finance/commissions/recapitulatif/?compagnie=&produit=&du=&au=&q= : commissions payées et en attente de paiement
    (réclamées ou non) des primes reversées sur la période, par compagnie et par mois."""
    try:
        return Response(recapitulatif_commissions(*_filtres_recapitulatif(request), **_filtres_affaires(request)))
    except ErreurFinance as erreur:
        return _erreur(erreur)


def _paiements_reclamation(reclamation):
    """Règlements de l'assureur imputés sur les lignes du bordereau : montant du règlement, part imputée sur ce bordereau et
    autres bordereaux de la compagnie réglés par le même chèque ou virement (demande du 2026-12-10). Bordereau annulé : il
    n'a jamais reçu de règlement, ses lignes ont pu être réclamées et réglées sur un autre bordereau. Un règlement dont
    toutes les lignes sont annulées (débit d'un chèque préenregistré annulé) n'y figure plus."""
    return _lignes(
        """
        SELECT pc.id, pc.reference, pc.date_paiement, pc.mode_paiement, pc.reference_paiement, pc.montant_total,
               CASE WHEN UPPER(TRIM(COALESCE(bq.libelle, ''))) IN ('', 'NEANT', 'AUCUNE', 'AUCUN') THEN NULL
                    ELSE TRIM(bq.libelle) END AS banque,
               COALESCE((SELECT SUM(dp.montant_commission_paye) FROM std_detail_paiement_commission dp
                         JOIN std_detail_reclamation_commission dx ON dx.detail_reversement_id = dp.detail_reversement_id
                                                                   AND dx.reclamation_id = %(r)s
                         WHERE dp.paiement_id = pc.id AND NOT dp.est_annule), 0) AS impute,
               (SELECT STRING_AGG(DISTINCT x.reference, ', ') FROM std_detail_paiement_commission dp
                JOIN std_detail_reclamation_commission dx ON dx.detail_reversement_id = dp.detail_reversement_id
                JOIN std_reclamation_commission x ON x.id = dx.reclamation_id AND x.statut <> 'ANNULEE' AND x.id <> %(r)s
                WHERE dp.paiement_id = pc.id AND NOT dp.est_annule) AS autres
        FROM std_paiement_commission pc
        LEFT JOIN stdbanque bq ON bq.idbanque = pc.idbanque
        WHERE (pc.reclamation_id = %(r)s
               AND (EXISTS (SELECT 1 FROM std_detail_paiement_commission d WHERE d.paiement_id = pc.id AND NOT d.est_annule)
                    OR NOT EXISTS (SELECT 1 FROM std_detail_paiement_commission d WHERE d.paiement_id = pc.id)))
           OR (%(actif)s AND EXISTS (SELECT 1 FROM std_detail_paiement_commission dp
                                     JOIN std_detail_reclamation_commission dx ON dx.detail_reversement_id = dp.detail_reversement_id
                                                                               AND dx.reclamation_id = %(r)s
                                     WHERE dp.paiement_id = pc.id AND NOT dp.est_annule))
        ORDER BY pc.date_paiement, pc.id
        """,
        {"r": reclamation.id, "actif": reclamation.statut != "ANNULEE"},
    )


def _reclamation_json(reclamation, avec_lignes=False):
    paiements = _paiements_reclamation(reclamation)
    total_paye = ZERO if reclamation.statut == "ANNULEE" else sum((p["impute"] for p in paiements), ZERO)
    resultat = {
        "IdReclamation": reclamation.id,
        "Reference": reclamation.reference,
        "IdCompagnie": reclamation.compagnie_id,
        "Compagnie": reclamation.compagnie.RaisonSociale,
        "PeriodeDebut": _iso(reclamation.periode_debut),
        "PeriodeFin": _iso(reclamation.periode_fin),
        "DateEmission": _iso(reclamation.date_emission),
        "MontantPrimes": _nombre(reclamation.montant_primes),
        "MontantCommissions": _nombre(reclamation.montant_commissions),
        "MontantPaye": _nombre(total_paye),
        # Bordereau annulé (jamais réglé) : plus rien n'est dû à son titre, ses quittances redeviennent à réclamer
        "Reste": ZERO if reclamation.statut == "ANNULEE" else _nombre(max(reclamation.montant_commissions - total_paye, ZERO)),
        "Statut": reclamation.statut,
        "LibelleStatut": dict(reclamation.STATUTS).get(reclamation.statut, reclamation.statut),
        "NombreQuittances": reclamation.details.count(),
        "Notes": reclamation.notes,
        "Paiements": [
            {
                "IdPaiement": p["id"], "Reference": p["reference"], "DatePaiement": _iso(p["date_paiement"]),
                "Mode": MODES_REGLEMENT_COMMISSION.get(p["mode_paiement"], "Virement"), "ReferencePaiement": p["reference_paiement"] or "",
                "Banque": p["banque"] or "", "Montant": _nombre(p["montant_total"]), "Impute": _nombre(p["impute"]),
                "AutresBordereaux": p["autres"] or "",
            }
            for p in paiements
        ],
    }
    if avec_lignes:
        resultat["Lignes"] = _commissions(id_reclamation=reclamation.id)
    return resultat


def _reference_bordereau(lignes, jour):
    """Référence d'une réclamation ou d'un paiement de commissions : numérotation des bordereaux (code courtier de la
    première prime + mois + exercice + « B » + n° du mois)."""
    from production.views_bordereaux import numero_bordereau

    premiere = min(lignes, key=lambda l: (l.get("DateReversement") or "", l.get("IdDetailReversement") or 0))
    return numero_bordereau(premiere["NumeroQuittance"], jour)


def _reclamations_des_affaires(produits, recherche):
    """Bordereaux de réclamation qui portent au moins une quittance de ces produits et de cette recherche (n° du bordereau, compagnie,
    client, police, quittance, référence du règlement), bordereaux annulés compris."""
    lignes = _lignes(
        """
        SELECT x.id, x.reference, cie.raisonsociale AS compagnie, q.numeroquittance, q.numeropolice,
               TRIM(cl.nom || ' ' || COALESCE(cl.prenoms, '')) AS client,
               (SELECT STRING_AGG(DISTINCT CONCAT_WS(' ', pc.reference, pc.reference_paiement), ' ') FROM std_detail_paiement_commission dp
                JOIN std_paiement_commission pc ON pc.id = dp.paiement_id
                WHERE dp.detail_reversement_id = dx.detail_reversement_id AND NOT dp.est_annule AND x.statut <> 'ANNULEE') AS reglements
        FROM std_reclamation_commission x
        JOIN std_detail_reclamation_commission dx ON dx.reclamation_id = x.id
        JOIN stdquittance q ON q.idquittance = dx.quittance_id
        LEFT JOIN stdcompagnie cie ON cie.idcompagnie = x.compagnie_id
        LEFT JOIN stdclient cl ON cl.idclient = q.idclient
        WHERE NOT %s OR q.idproduit = ANY(%s)
        """,
        [bool(produits), list(produits)],
    )
    return {l["id"] for l in lignes if correspond(recherche, [v for cle, v in l.items() if cle != "id"])}


def _creer_reclamation(id_compagnie, lignes, debut, fin, utilisateur, reference, notes="", date_emission=None):
    """Réclamation de la commission des lignes données (_commissions), à appeler dans une transaction."""
    from commissions.models import DetailReclamationCommission, ReclamationCommission

    objet = ReclamationCommission.objects.create(
        reference=reference, compagnie_id=id_compagnie, periode_debut=debut, periode_fin=fin, date_emission=date_emission or date.today(),
        montant_primes=sum(Decimal(str(l["MontantReverse"])) for l in lignes),
        montant_commissions=sum(Decimal(str(l["CommissionDue"])) for l in lignes), notes=notes[:2000], created_by=utilisateur,
    )
    DetailReclamationCommission.objects.bulk_create([
        DetailReclamationCommission(
            reclamation=objet, detail_reversement_id=l["IdDetailReversement"], quittance_id=l["IdQuittance"],
            montant_prime_reversee=Decimal(str(l["MontantReverse"])), montant_commission=Decimal(str(l["CommissionDue"])),
        )
        for l in lignes
    ])
    return objet


def reclamer_bordereau_direct(id_reversement, id_compagnie, numero, date_bordereau, debut, fin, utilisateur):
    """Primes réglées à l'ordre de la compagnie : le bordereau remis est lui-même la réclamation de la commission (même n°,
    même date). Ses quittances sont donc « Réclamées » dans les commissions, sans second bordereau à émettre. None si aucune
    commission n'est due (solde d'une quittance dont la commission suit le premier bordereau)."""
    lignes = [l for l in _commissions(id_reversement=id_reversement) if l["CommissionDue"] > 0 and not l["IdReclamation"]]
    if not lignes:
        return None
    return _creer_reclamation(id_compagnie, lignes, debut, fin, utilisateur, reference=numero, date_emission=date_bordereau)


@api_view(["GET", "POST"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated, EcrituresAdministrateur])
def reclamations(request):
    """GET /api/finance/commissions/reclamations/?compagnie=&produit=&du=&au=&q= (période : émission du bordereau) ;
    POST : bordereau récapitulatif de
    reversement (réclamation des commissions) { IdCompagnie, PeriodeDebut, PeriodeFin,
    DetailsReversement: [id], Notes }"""
    from commissions.models import ReclamationCommission
    from configuration_api.models import Compagnie

    if request.method == "GET":
        requete = ReclamationCommission.objects.select_related("compagnie").order_by("-date_emission", "-id")
        try:
            id_compagnie, du, au = _filtres_recapitulatif(request)
            affaires = _filtres_affaires(request)
        except ErreurFinance as erreur:
            return _erreur(erreur)
        if id_compagnie:
            requete = requete.filter(compagnie_id=id_compagnie)
        if du:
            requete = requete.filter(date_emission__gte=du)
        if au:
            requete = requete.filter(date_emission__lte=au)
        if affaires["produits"] or affaires["recherche"]:
            requete = requete.filter(pk__in=_reclamations_des_affaires(**affaires))
        return Response({"Reclamations": [_reclamation_json(r) for r in requete]})

    try:
        donnees = request.data
        id_compagnie = _entier(donnees.get("IdCompagnie"), "Compagnie")
        compagnie = Compagnie.objects.filter(pk=id_compagnie).first()
        if not compagnie:
            raise ErreurFinance("Compagnie inconnue.")
        debut = _date(donnees.get("PeriodeDebut"), "Début de période")
        fin = _date(donnees.get("PeriodeFin"), "Fin de période")
        if debut > fin:
            raise ErreurFinance("Le début de la période dépasse sa fin.")
        ids = sorted({_entier(i, "Ligne de reversement") for i in (donnees.get("DetailsReversement") or [])})
        if not ids:
            raise ErreurFinance("Cochez au moins une quittance reversée.")
        with transaction.atomic():
            # Lignes de reversement verrouillées avant les contrôles : deux bordereaux émis en même temps ne
            # peuvent pas réclamer la même quittance (le second voit la réclamation du premier)
            from production.models import DetailReversement

            list(DetailReversement.objects.select_for_update().filter(pk__in=ids).values_list("pk", flat=True))
            lignes = _commissions(ids=ids)
            if len(lignes) != len(ids):
                raise ErreurFinance("Certaines quittances ne sont pas dans un reversement payé à la compagnie.")
            for l in lignes:
                if l["IdCompagnie"] != id_compagnie:
                    raise ErreurFinance(f"La quittance {l['NumeroQuittance']} a été reversée à une autre compagnie.")
                if l["IdReclamation"]:
                    raise ErreurFinance(f"La quittance {l['NumeroQuittance']} est déjà réclamée ({l['Reclamation']}).")
                if l["CommissionDue"] <= 0:
                    raise ErreurFinance(f"La quittance {l['NumeroQuittance']} n'a pas de commission.")
            reclamation = _creer_reclamation(id_compagnie, lignes, debut, fin, request.user, notes=str(donnees.get("Notes") or ""),
                                             reference=_reference_bordereau(lignes, date.today()))
    except ErreurFinance as erreur:
        return _erreur(erreur)
    return Response(_reclamation_json(reclamation, avec_lignes=True), status=status.HTTP_201_CREATED)


@api_view(["GET"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
def reclamation(request, id_reclamation):
    """GET /api/finance/commissions/reclamations/<id>/ : bordereau, lignes et règlements reçus."""
    from commissions.models import ReclamationCommission

    objet = ReclamationCommission.objects.select_related("compagnie").filter(pk=id_reclamation).first()
    if not objet:
        return Response({"error": "Bordereau de réclamation introuvable."}, status=status.HTTP_404_NOT_FOUND)
    return Response(_reclamation_json(objet, avec_lignes=True))


@api_view(["POST"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated, EcrituresAdministrateur])
def annuler_reclamation(request, id_reclamation):
    """POST /api/finance/commissions/reclamations/<id>/annuler/ : bordereau émis par erreur, sans règlement."""
    from commissions.models import ReclamationCommission

    with transaction.atomic():
        # Bordereau verrouillé : un règlement enregistré en même temps ne peut pas se retrouver sur un bordereau annulé
        objet = ReclamationCommission.objects.select_for_update().filter(pk=id_reclamation).first()
        if not objet:
            return Response({"error": "Bordereau de réclamation introuvable."}, status=status.HTTP_404_NOT_FOUND)
        if objet.statut == "ANNULEE":
            return _erreur("Ce bordereau est déjà annulé.")
        if _paiements_reclamation(objet):
            return _erreur("Ce bordereau a déjà reçu un règlement de commission : il ne peut plus être annulé.")
        # Réclamation née d'un bordereau direct (reclamer_bordereau_direct) : un seul document, annulé d'un seul endroit
        if BordereauReversement.objects.filter(numero=objet.reference, nature=BordereauReversement.NATURE_RECLAMATION, annule=False).exists():
            return _erreur(f"La réclamation {objet.reference} est le bordereau remis à la compagnie : annulez ce bordereau dans "
                           "« Reversements aux compagnies ».")
        objet.statut = "ANNULEE"
        objet.notes = (objet.notes + "\n" if objet.notes else "") + f"Annulé le {date.today():%d/%m/%Y} : {str(request.data.get('Motif') or '').strip()}"
        objet.save(update_fields=["statut", "notes"])
    return Response(_reclamation_json(objet))


# Règlement d'une commission par l'assureur. Demande du 2026-12-10 : un même chèque ne s'encaisse qu'une fois ; quand il règle
# plusieurs affaires (quittances d'un ou de plusieurs bordereaux de la compagnie), la somme des affaires est égale à son montant.
CENTIME = Decimal("0.01")
LIBELLES_INSTRUMENT = {"CHQ": ("Le chèque", "du chèque"), "VIR": ("Le virement", "du virement"),
                       "ESP": ("Le reçu", "reçu"), "PYM": ("Le paiement mobile", "reçu")}


def francs_texte(valeur):
    """« 1 250 000 », « 1 250 000,50 » : montant d'un message."""
    v = Decimal(str(valeur)).quantize(CENTIME)
    entier, centimes = divmod(abs(v), 1)
    return ("-" if v < 0 else "") + f"{int(entier):,}".replace(",", " ") + (f",{int(centimes * 100):02d}" if centimes else "")


def cle_reglement(mode, reference, id_banque=None):
    """Clé d'un règlement : chèque = n° et banque ; virement, paiement mobile, reçu d'espèces = référence ; sans espaces,
    ponctuation ni casse (« BA-197 4814 » = « ba1974814 »), ni zéros de tête pour un chèque (« 0001234 » = « 1234 »). None sans
    référence (espèces sans n° de reçu : pas de contrôle)."""
    ref = re.sub(r"[^0-9A-Z]", "", str(reference or "").upper())
    if not ref:
        return None
    if mode == "CHQ":
        ref = ref.lstrip("0") or ref
    return (mode, ref, int(id_banque or 0) if mode == "CHQ" else 0)


def _reglement_deja_saisi(cle, autre_banque=False):
    """Règlement de commission déjà enregistré avec ce chèque (ou cette référence), toutes compagnies et tous bordereaux
    confondus ; un règlement dont toutes les lignes sont annulées ne compte plus. autre_banque : même n° de chèque, mais
    enregistré sur une autre banque (banque mal choisie, ou en double dans la liste)."""
    if not cle:
        return None
    for p in _lignes(
        """
        SELECT pc.id, pc.reference, pc.date_paiement, pc.mode_paiement, pc.reference_paiement, pc.idbanque,
               x.reference AS reclamation, NULLIF(TRIM(bq.libelle), '') AS banque
        FROM std_paiement_commission pc
        LEFT JOIN std_reclamation_commission x ON x.id = pc.reclamation_id
        LEFT JOIN stdbanque bq ON bq.idbanque = pc.idbanque
        WHERE pc.mode_paiement = %s AND TRIM(COALESCE(pc.reference_paiement, '')) <> ''
          AND (EXISTS (SELECT 1 FROM std_detail_paiement_commission d WHERE d.paiement_id = pc.id AND NOT d.est_annule)
               OR NOT EXISTS (SELECT 1 FROM std_detail_paiement_commission d WHERE d.paiement_id = pc.id))
        ORDER BY pc.id
        """,
        [cle[0]],
    ):
        trouvee = cle_reglement(p["mode_paiement"], p["reference_paiement"], p["idbanque"])
        if trouvee and trouvee[:2] == cle[:2] and (trouvee[2] != cle[2]) == autre_banque:
            return p
    return None


def message_deja_saisi(p, conseil=True):
    banque = f" ({p['banque']})" if p["mode_paiement"] == "CHQ" and p.get("banque") else ""
    bordereau = f", bordereau {p['reclamation']}" if p.get("reclamation") else ""
    return (f"{LIBELLES_INSTRUMENT[p['mode_paiement']][0]} {p['reference_paiement']}{banque} est déjà encaissé : règlement "
            f"{p['reference']} du {p['date_paiement']:%d/%m/%Y}{bordereau}."
            + (" S'il règle plusieurs affaires, cochez-les toutes dans un seul encaissement." if conseil else ""))


def imputer_reglement(montant, disponibles, affaires=None, mode="CHQ"):
    """Parts du règlement par ligne de reversement : [(ligne, part)].
    affaires : [{IdDetailReversement, Montant}] cochées à l'écran parmi les lignes disponibles (réclamées, reste dû), chacune
    au plus sa commission restante, leur somme égale au montant du règlement. Sans affaires (ancien appel), le montant est
    imputé dans l'ordre des lignes du bordereau, sans dépasser la commission restant due."""
    montant = Decimal(str(montant)).quantize(CENTIME)
    if affaires is None:
        reste_total = sum((Decimal(str(l["Reste"])) for l in disponibles), ZERO)
        if montant > reste_total:
            raise ErreurFinance(f"Le règlement ({francs_texte(montant)} F) dépasse la commission restant due sur ce bordereau "
                                f"({francs_texte(reste_total)} F).")
        parts, a_imputer = [], montant
        for l in disponibles:
            if a_imputer <= 0:
                break
            part = min(Decimal(str(l["Reste"])), a_imputer)
            parts.append((l, part))
            a_imputer -= part
        return parts
    if not affaires:
        raise ErreurFinance("Cochez les affaires réglées.")
    par_id = {l["IdDetailReversement"]: l for l in disponibles}
    parts, vues = [], set()
    for a in affaires:
        ident = _entier(a.get("IdDetailReversement"), "Affaire")
        if ident in vues:
            raise ErreurFinance("Une même affaire est cochée deux fois.")
        vues.add(ident)
        l = par_id.get(ident)
        if not l:
            raise ErreurFinance("Une affaire cochée n'est plus en attente de règlement sur un bordereau de cette compagnie : "
                                "rouvrez l'encaissement.")
        part = _montant(a.get("Montant"), f"Quittance {l['NumeroQuittance']}").quantize(CENTIME)
        reste = Decimal(str(l["Reste"])).quantize(CENTIME)
        if part > reste:
            raise ErreurFinance(f"Quittance {l['NumeroQuittance']} : {francs_texte(part)} F dépasse la commission restante "
                                f"({francs_texte(reste)} F).")
        parts.append((l, part))
    total = sum((p for _, p in parts), ZERO)
    if total != montant:
        raise ErreurFinance(f"La somme des affaires ({francs_texte(total)} F) doit être égale au montant "
                            f"{LIBELLES_INSTRUMENT.get(mode, LIBELLES_INSTRUMENT['CHQ'])[1]} ({francs_texte(montant)} F) : "
                            f"écart de {francs_texte(abs(montant - total))} F.")
    return parts


def verrou_reglements():
    """Règlements et chèques de commission traités l'un après l'autre, jusqu'à la fin de la transaction : un même chèque saisi
    sur deux postes, deux règlements sur les mêmes quittances ou deux débits du même solde ne passent pas tous les deux."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(hashtext('lephare.reglement_commission'))")


def actualiser_statut_bordereaux(ids):
    """Statut de bordereaux de réclamation d'après leurs lignes : payé quand plus rien n'y reste dû, partiel dès qu'un
    règlement y est imputé, émis sinon (débit annulé)."""
    from commissions.models import ReclamationCommission

    for id_rc in ids:
        lignes = _commissions(id_reclamation=id_rc)
        if sum(l["Reste"] for l in lignes) <= 0:
            statut = "PAYEE"
        else:
            statut = "PARTIELLE" if any(l["CommissionPayee"] > 0 for l in lignes) else "EMISE"
        ReclamationCommission.objects.filter(pk=id_rc).exclude(statut="ANNULEE").update(statut=statut)


def _instrument_saisi(donnees):
    """Règlement saisi à l'encaissement : (mode, référence, banque, montant)."""
    from configuration_api.models import Banque

    mode = str(donnees.get("Mode") or "").upper()
    if mode not in MODES_REGLEMENT_COMMISSION:
        raise ErreurFinance("Mode de règlement : chèque, virement, espèces ou paiement mobile.")
    reference_paiement = str(donnees.get("ReferencePaiement") or "").strip()[:50]
    # Espèces : n° du reçu facultatif ; chèque, virement, paiement mobile : référence obligatoire
    if not reference_paiement and mode != "ESP":
        raise ErreurFinance({
            "CHQ": "Le n° du chèque est à renseigner.", "VIR": "La référence du virement est à renseigner.",
            "PYM": "Le n° du reçu de l'opérateur de paiement mobile est à renseigner.",
        }[mode])
    # Espèces et paiement mobile : sans banque
    id_banque = _entier(donnees.get("IdBanque"), "Banque", obligatoire=False) if mode in ("CHQ", "VIR") else 0
    # Tout chèque porte sa banque (demande du 2026-10-21) ; 1 = « NEANT »
    if mode == "CHQ" and id_banque <= 1:
        raise ErreurFinance("La banque du chèque est à renseigner.")
    banque = Banque.objects.filter(pk=id_banque).first() if id_banque else None
    return mode, reference_paiement, banque, _montant(donnees.get("Montant"), "Montant du règlement")


def enregistrer_reglement(donnees, utilisateur, id_reclamation=None, id_cheque=None):
    """Règlement de l'assureur imputé sur les quittances réclamées de la compagnie. Deux origines :
    - règlement saisi (mode, référence, banque, montant) : jamais encaissé, somme des affaires = montant ; un chèque
      préenregistré saisi par son n° et sa banque est reconnu et débité de ce montant ;
    - chèque préenregistré (IdCheque) : n°, banque et compagnie du chèque, montant débité = somme des affaires, au plus son
      solde (production/cheques_commission.py)."""
    from commissions.models import DetailPaiementCommission, PaiementCommission, ReclamationCommission
    from production.models import DetailReversement, Quittance
    from .cheques_commission import cheque_a_debiter, cheque_reconnu, controler_unique

    date_paiement = _date(donnees.get("DatePaiement") or date.today(), "Date du règlement")
    affaires = donnees.get("Affaires")
    if affaires is not None and (not isinstance(affaires, list) or not all(isinstance(a, dict) for a in affaires)):
        raise ErreurFinance("Affaires : liste attendue.")
    id_cheque = id_cheque or _entier(donnees.get("IdCheque"), "Chèque préenregistré", obligatoire=False)
    if not id_cheque:
        mode, reference_paiement, banque, montant = _instrument_saisi(donnees)
    with transaction.atomic():
        verrou_reglements()
        objet = cheque = None
        if id_reclamation:
            objet = ReclamationCommission.objects.select_for_update().select_related("compagnie").filter(pk=id_reclamation).first()
            if not objet:
                raise ErreurFinance("Bordereau de réclamation introuvable.")
            if objet.statut == "ANNULEE":
                raise ErreurFinance("Ce bordereau est annulé.")
        if id_cheque:
            affaires = affaires or []
            montant = sum((_montant(a.get("Montant"), "Montant réglé").quantize(CENTIME) for a in affaires), ZERO)
        else:
            cle = cle_reglement(mode, reference_paiement, banque.pk if banque else None)
            id_cheque = cheque_reconnu(cle)
            if not id_cheque:
                controler_unique(cle, confirme=bool(donnees.get("Confirme")), reglement=True)
        if id_cheque:
            cheque = cheque_a_debiter(id_cheque, montant, date_paiement, objet)
            mode, reference_paiement, banque = "CHQ", cheque.numero, cheque.banque
        compagnie = cheque.compagnie if cheque else objet.compagnie
        if affaires is None:
            disponibles = [l for l in _commissions(id_reclamation=objet.id) if l["Reste"] > 0]
        else:
            ids = sorted({_entier(a.get("IdDetailReversement"), "Affaire") for a in affaires})
            # Bordereaux des affaires verrouillés (annulation simultanée), puis lignes relues
            touches = {l["IdReclamation"] for l in _commissions(ids=ids) if l["IdReclamation"]}
            list(ReclamationCommission.objects.select_for_update().filter(pk__in=touches).values_list("pk", flat=True))
            disponibles = [l for l in _commissions(ids=ids)
                           if l["IdCompagnie"] == compagnie.pk and l["IdReclamation"] and l["Reste"] > 0]
        parts = imputer_reglement(montant, disponibles, affaires, mode)
        reclamations_reglees = list(dict.fromkeys(l["IdReclamation"] for l, _ in parts))
        # Bordereau de rattachement : celui d'où l'on encaisse s'il est réglé, sinon celui de la première affaire
        if objet and (objet.id in reclamations_reglees or not reclamations_reglees):
            rattachement = objet
        else:
            rattachement = ReclamationCommission.objects.get(pk=reclamations_reglees[0])
        paiement = PaiementCommission.objects.create(
            reference=_reference_bordereau([l for l, _ in parts] or _commissions(id_reclamation=rattachement.id), date_paiement),
            compagnie=compagnie, date_paiement=date_paiement, montant_total=montant,
            statut="VALIDE", notes=str(donnees.get("Notes") or "")[:2000], created_by=utilisateur,
            mode_paiement=mode, reference_paiement=reference_paiement, banque=banque, reclamation=rattachement, cheque_commission=cheque,
        )
        for l, part in parts:
            DetailPaiementCommission.objects.create(
                paiement=paiement,
                quittance=Quittance.objects.get(pk=l["IdQuittance"]),
                detail_reversement=DetailReversement.objects.get(pk=l["IdDetailReversement"]),
                montant_prime_reversee=Decimal(str(l["MontantReverse"])),
                taux_commission=(Decimal(str(l["CommissionDue"])) * 100 / Decimal(str(l["MontantReverse"]))).quantize(Decimal("0.01")) if l["MontantReverse"] else ZERO,
                montant_commission_du=Decimal(str(l["CommissionDue"])),
                montant_commission_paye=part,
                reference_affaire=l["NumeroQuittance"],
            )
        actualiser_statut_bordereaux(reclamations_reglees or [rattachement.id])
    return paiement


@api_view(["POST"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated, EcrituresAdministrateur])
def encaisser_commission(request, id_reclamation):
    """POST /api/finance/commissions/reclamations/<id>/paiements/ : règlement de l'assureur.
    { DatePaiement, Mode: CHQ|VIR|ESP|PYM, IdBanque, ReferencePaiement, Montant, Notes,
      Affaires: [{ IdDetailReversement, Montant }] } ; les affaires sont des quittances réclamées de la compagnie, sur ce
    bordereau ou sur d'autres, et leur somme est égale au montant du règlement. Sans Affaires, le montant est imputé sur
    les lignes du bordereau, dans l'ordre. Un même chèque (n° et banque) ou une même référence ne s'encaisse qu'une fois.
    Chèque préenregistré : { IdCheque, DatePaiement, Notes, Affaires }, débité de la somme des affaires ; saisi par son n° et
    sa banque, il est reconnu et débité de même."""
    from commissions.models import ReclamationCommission

    try:
        paiement = enregistrer_reglement(request.data, request.user, id_reclamation=id_reclamation)
    except (ErreurFinance, ValueError) as erreur:  # ValueError : contrôles de DetailPaiementCommission.save
        return _erreur(erreur)
    objet = ReclamationCommission.objects.select_related("compagnie").get(pk=id_reclamation)
    # Règlement enregistré et chèque préenregistré débité : l'écran y joint l'image du chèque (production/images_cheques.py)
    return Response({**_reclamation_json(objet, avec_lignes=True), "IdPaiement": paiement.id,
                     "IdChequeCommission": paiement.cheque_commission_id}, status=status.HTTP_201_CREATED)
