"""
Cockpit opérationnel (/user/dashboard) : chiffres réels de la base, en un appel ; chaque bloc n'est calculé et envoyé
qu'avec son droit (« Bloc … » du groupe Cockpit opérationnel d'Administration > Rôles, production/blocs_tableaux.py).

GET /api/cockpit/
"""
import logging
import math
import time
from datetime import date, timedelta

from django.db import connection
from django.utils import timezone
from rest_framework import permissions
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.response import Response

from autorisations.rbac import a_le_droit
from configuration_api.parametrage import entier_parametre, valeur_parametre

from . import chiffre_affaires, views_finance
from .blocs_tableaux import blocs_cockpit, chiffre_affaires_selon_blocs
from .contrats_renouvelables import sql_se_renouvelle
from .reste_encaissement import sql_reste
from .views_reprise import AUTHENTIFICATION

logger = logging.getLogger(__name__)
# Fonds RAFAS en alerte pour la cloche : recalculés au plus toutes les 2 minutes (la cloche se relit à chaque changement d'écran)
_RAFAS_CLOCHE = {"instant": None, "valeur": []}

# Échéances suivies : contrats échus depuis moins de … jours (non renouvelés) et à échoir d'ici … ; valeurs d'origine des réglages
# alertes.cockpit_echus_jours et alertes.cockpit_echeance_jours (Le cabinet & règles de gestion)
ECHUS_DEPUIS_JOURS = 30
ECHEANCE_JOURS = 30
LIGNES_LISTE = 8
# Sinistres et questionnaires dont le traitement est terminé
SINISTRES_CLOS = ("Réglé", "Clôturé", "Rejeté")
QUESTIONNAIRE_TRAITE = "Devis établi"

CONTRAT_VALIDE = "COALESCE(c.idcontratannulation, 0) = 0"
# Chiffre d'affaires d'un contrat c : règle de production/chiffre_affaires (Oreole Santé : commission OREOLE seule)
CA_CONTRAT = chiffre_affaires.SQL_CHIFFRE_AFFAIRES
# Devis du registre (vue Production) : ni archivé ni confirmé, hors devis d'affaires antérieures à finaliser
DEVIS_NON_CONFIRME = """COALESCE(d.archive, FALSE) = FALSE AND COALESCE(d.confirme, FALSE) = FALSE
    AND d.iddevis NOT IN (SELECT iddevis FROM lephare_reprise_devis)
    AND LOWER(COALESCE(d.statut, '')) NOT LIKE '%%confirm%%' AND LOWER(COALESCE(d.statut, '')) NOT LIKE '%%contrat%%'"""
# Devis réellement émis : saisie enregistrée (numéro attribué) à prime non nulle, comme la cloche, hors devis des
# affaires antérieures (saisis après coup, confirmés d'office)
DEVIS_ENREGISTRE = """COALESCE(TRIM(d.numerodevis), '') <> '' AND COALESCE(d.primettc, 0) > 0 AND d.primettc <> 'NaN'
    AND NOT EXISTS (SELECT 1 FROM lephare_reprise rp WHERE rp.iddevis = d.iddevis)
    AND d.iddevis NOT IN (SELECT iddevis FROM lephare_reprise_devis)"""


def _lignes(cursor, sql, params=None):
    cursor.execute(sql, params or [])
    colonnes = [c[0] for c in cursor.description]
    return [dict(zip(colonnes, ligne)) for ligne in cursor.fetchall()]


def _une(cursor, sql, params=None):
    return _lignes(cursor, sql, params)[0]


def _franc(valeur):
    # Prime invalide (NaN : devis importé d'un fichier à cellules vides) comptée pour zéro
    nombre = float(valeur or 0)
    return 0 if math.isnan(nombre) else round(nombre)


def _iso(valeur):
    return valeur.isoformat()[:10] if valeur else None


def _meme_jour(jour, annee):
    try:
        return jour.replace(year=annee)
    except ValueError:  # 29 février
        return jour.replace(year=annee, day=28)


def echeances_polices(cursor, du, au):
    """Polices dont la dernière période (affaire nouvelle ou renouvellement) expire du … au …, sans renouvellement plus
    récent ni résiliation (cockpit, suivi commercial) ; seulement les contrats qui se renouvellent (ni Voyage non annuel
    ni Transport, production/contrats_renouvelables.py)."""
    return _lignes(cursor, f"""
        SELECT c.idcontrat, c.iddevis, c.numeropolice, c.dateexpiration::date AS dateexpiration, c.primettc,
               {CA_CONTRAT} AS chiffre_affaires,
               TRIM(COALESCE(cl.nom, '') || ' ' || COALESCE(cl.prenoms, '')) AS client, p.libelleproduit AS produit,
               co.raisonsociale AS compagnie, c.idproduit, NULLIF(TRIM(cl.telephone), '') AS telephone,
               -- Devis de renouvellement déjà préparé (page de renouvellement : rattaché au devis du contrat). Ensemble
               -- calculé une seule fois (jointure) : un EXISTS corrélé relisait toute la table des devis pour chaque
               -- police (25 000 devis × 143 polices : 3 s, jusqu'à l'expiration de la requête sur un serveur plus lent)
               (en_cours.idoldhist IS NOT NULL) AS devis_en_cours
        FROM stdcontrat c
        JOIN stdavenant a ON a.idavenant = c.idavenant
        LEFT JOIN stdclient cl ON cl.idclient = c.idclient
        LEFT JOIN stdproduit p ON p.idproduit = c.idproduit
        LEFT JOIN stdcompagnie co ON co.idcompagnie = c.idcompagnie
        LEFT JOIN (SELECT DISTINCT d.idoldhist FROM stddevis d JOIN stdavenant da ON da.idavenant = d.idavenant
                   WHERE da.codeavenant = 'REN' AND NOT COALESCE(d.confirme, FALSE) AND NOT COALESCE(d.archive, FALSE)
                     AND d.idoldhist IS NOT NULL) en_cours ON en_cours.idoldhist = c.iddevis
        WHERE {CONTRAT_VALIDE} AND a.codeavenant IN ('AFN', 'REN')
          AND c.dateexpiration::date BETWEEN %s AND %s
          AND {sql_se_renouvelle('c')}
          AND NOT EXISTS (SELECT 1 FROM stdcontrat r JOIN stdavenant ra ON ra.idavenant = r.idavenant
                          WHERE r.numeropolice = c.numeropolice AND COALESCE(r.idcontratannulation, 0) = 0
                            AND ((ra.codeavenant = 'REN' AND r.dateeffet > c.dateeffet)
                                 OR (ra.codeavenant = 'RES' AND r.dateeffet >= c.dateeffet)))
        ORDER BY c.dateexpiration, c.idcontrat
    """, [du, au])


def _branches(cursor, jour, avec_ca):
    """Bloc « Production par branche » : actes et primes TTC émis depuis le 1er janvier ; avec_ca : chiffre d'affaires de
    chaque branche (droit « Chiffre d'affaires dans les autres blocs »), actes de l'exercice rattachés à leur date d'effet
    (production/chiffre_affaires.py)."""
    p = chiffre_affaires.periode({"debut": date(jour.year, 1, 1), "au": jour, "debut_n1": date(jour.year - 1, 1, 1),
                                  "au_n1": _meme_jour(jour, jour.year - 1)})
    lignes = _lignes(cursor, f"""
        SELECT c.idproduit, COALESCE(p.libelleproduit, 'Autres') AS branche, COUNT(*) FILTER (WHERE x.emis) AS nombre,
               SUM(c.primettc) FILTER (WHERE x.emis) AS ttc, SUM({CA_CONTRAT}) FILTER (WHERE x.exercice) AS chiffre_affaires
        FROM stdcontrat c LEFT JOIN stdproduit p ON p.idproduit = c.idproduit
        CROSS JOIN LATERAL (SELECT c.dateemission::date BETWEEN %(debut)s AND %(au)s AS emis,
                                   {chiffre_affaires.SQL_EXERCICE} AS exercice) x
        WHERE {CONTRAT_VALIDE} AND (x.emis OR {'x.exercice' if avec_ca else 'FALSE'})
        GROUP BY 1, 2 ORDER BY {'5' if avec_ca else '4'} DESC NULLS LAST, 4 DESC NULLS LAST
    """, p)
    return [{"IdProduit": b["idproduit"], "Branche": b["branche"], "Nombre": b["nombre"], "PrimeTtc": _franc(b["ttc"]),
             **({"ChiffreAffaires": _franc(b["chiffre_affaires"])} if avec_ca else {})} for b in lignes]


def _primes_emises(cursor, jour):
    """Bloc « Primes émises » : depuis le 1er janvier, ce mois-ci, et à la même date de l'an dernier."""
    debut, debut_mois = date(jour.year, 1, 1), jour.replace(day=1)
    debut_n1, jour_n1 = date(jour.year - 1, 1, 1), _meme_jour(jour, jour.year - 1)
    total = _une(cursor, f"""
        SELECT COUNT(*) FILTER (WHERE c.dateemission::date BETWEEN %(debut)s AND %(jour)s) AS nombre,
               COALESCE(SUM(c.primettc) FILTER (WHERE c.dateemission::date BETWEEN %(debut)s AND %(jour)s), 0) AS ttc,
               COUNT(*) FILTER (WHERE c.dateemission::date BETWEEN %(debut_mois)s AND %(jour)s) AS nombre_mois,
               COALESCE(SUM(c.primettc) FILTER (WHERE c.dateemission::date BETWEEN %(debut_mois)s AND %(jour)s), 0) AS ttc_mois,
               COUNT(*) FILTER (WHERE c.dateemission::date BETWEEN %(debut_n1)s AND %(jour_n1)s) AS nombre_n1,
               COALESCE(SUM(c.primettc) FILTER (WHERE c.dateemission::date BETWEEN %(debut_n1)s AND %(jour_n1)s), 0) AS ttc_n1,
               COUNT(*) FILTER (WHERE a.codeavenant = 'AFN' AND c.dateemission::date BETWEEN %(debut)s AND %(jour)s) AS nouvelles,
               COUNT(*) FILTER (WHERE a.codeavenant = 'REN' AND c.dateemission::date BETWEEN %(debut)s AND %(jour)s) AS renouvellements
        FROM stdcontrat c JOIN stdavenant a ON a.idavenant = c.idavenant
        WHERE {CONTRAT_VALIDE} AND c.dateemission::date BETWEEN %(debut_n1)s AND %(jour)s
    """, {"debut": debut, "jour": jour, "debut_mois": debut_mois, "debut_n1": debut_n1, "jour_n1": jour_n1})
    return {
        "Annee": {"Nombre": total["nombre"], "PrimeTtc": _franc(total["ttc"]),
                  "AffairesNouvelles": total["nouvelles"], "Renouvellements": total["renouvellements"]},
        "Mois": {"Nombre": total["nombre_mois"], "PrimeTtc": _franc(total["ttc_mois"])},
        "AnneePrecedente": {"Nombre": total["nombre_n1"], "PrimeTtc": _franc(total["ttc_n1"]), "Au": _iso(jour_n1)},
    }


def _polices_en_vigueur(cursor, jour):
    """Polices dont la période d'affaire nouvelle ou de renouvellement couvre le jour, police non résiliée."""
    return _une(cursor, f"""
        SELECT COUNT(DISTINCT c.numeropolice) AS n FROM stdcontrat c JOIN stdavenant a ON a.idavenant = c.idavenant
        WHERE {CONTRAT_VALIDE} AND a.codeavenant IN ('AFN', 'REN') AND %s BETWEEN c.dateeffet::date AND c.dateexpiration::date
          AND NOT EXISTS (SELECT 1 FROM stdcontrat r JOIN stdavenant ra ON ra.idavenant = r.idavenant
                          WHERE r.numeropolice = c.numeropolice AND ra.codeavenant = 'RES'
                            AND COALESCE(r.idcontratannulation, 0) = 0 AND r.dateeffet >= c.dateeffet)
    """, [jour])["n"]


def delais_echeances():
    """(échues depuis, à échoir dans) en jours : réglages de l'administration, sinon 30 et 30."""
    return (entier_parametre("alertes.cockpit_echus_jours", ECHUS_DEPUIS_JOURS),
            entier_parametre("alertes.cockpit_echeance_jours", ECHEANCE_JOURS))


def _echeances_suivies(cursor, jour):
    """Polices échues depuis moins de « échues depuis » jours ou à échoir dans les « à échoir dans » jours (delais_echeances)."""
    echus, echeance = delais_echeances()
    return echeances_polices(cursor, jour - timedelta(days=echus), jour + timedelta(days=echeance))


def _compte_echeances(echeances, jour):
    return {"Echues": sum(1 for e in echeances if e["dateexpiration"] < jour),
            "AEchoir": sum(1 for e in echeances if e["dateexpiration"] >= jour)}


def _lignes_echeances(echeances, jour, avec_ca):
    """Bloc « Échéances à suivre » : les plus proches du jour, dans l'ordre des dates ; avec_ca : commission en jeu au
    renouvellement (celle de la période qui s'achève)."""
    proches = sorted(sorted(echeances, key=lambda e: abs((e["dateexpiration"] - jour).days))[:LIGNES_LISTE],
                     key=lambda e: (e["dateexpiration"], e["idcontrat"]))
    return [{
        "IdContrat": e["idcontrat"], "NumeroPolice": e["numeropolice"], "Client": e["client"], "Produit": e["produit"],
        "Compagnie": e["compagnie"], "DateExpiration": _iso(e["dateexpiration"]),
        "Jours": (e["dateexpiration"] - jour).days, "PrimeTtc": _franc(e["primettc"]), "DevisEnCours": e["devis_en_cours"],
        **({"ChiffreAffaires": _franc(e["chiffre_affaires"])} if avec_ca else {}),
    } for e in proches]


def _derniers_contrats(cursor, jour, avec_ca):
    """Bloc « Derniers contrats émis » : avec leur règlement ; avec_ca : commission de chaque contrat."""
    derniers = _lignes(cursor, f"""
        SELECT c.idcontrat, c.numeropolice, c.dateemission::date AS dateemission, c.dateeffet::date AS dateeffet,
               c.dateexpiration::date AS dateexpiration, c.primettc, a.libelleavenant AS avenant,
               TRIM(COALESCE(cl.nom, '') || ' ' || COALESCE(cl.prenoms, '')) AS client, p.libelleproduit AS produit,
               co.raisonsociale AS compagnie, {sql_reste()} AS reste, {CA_CONTRAT} AS chiffre_affaires
        FROM (
            -- Les derniers contrats sont choisis d'abord, puis seuls ceux-là sont joints : la requête
            -- joignait les 21 000 contrats à cinq tables avant de n'en garder que quelques-uns
            SELECT c.* FROM stdcontrat c
            WHERE {CONTRAT_VALIDE} AND c.dateemission::date <= %s
              AND EXISTS (SELECT 1 FROM stdavenant a WHERE a.idavenant = c.idavenant)
            ORDER BY c.dateemission DESC, c.idcontrat DESC
            LIMIT %s
        ) c
        JOIN stdavenant a ON a.idavenant = c.idavenant
        LEFT JOIN stdquittance q ON q.idquittance = c.idquittance
        LEFT JOIN stdclient cl ON cl.idclient = c.idclient
        LEFT JOIN stdproduit p ON p.idproduit = c.idproduit
        LEFT JOIN stdcompagnie co ON co.idcompagnie = c.idcompagnie
        ORDER BY c.dateemission DESC, c.idcontrat DESC
    """, [jour, LIGNES_LISTE])
    return [{
        "IdContrat": c["idcontrat"], "NumeroPolice": c["numeropolice"], "Client": c["client"], "Produit": c["produit"],
        "Compagnie": c["compagnie"], "Avenant": c["avenant"], "DateEmission": _iso(c["dateemission"]),
        "DateEffet": _iso(c["dateeffet"]), "DateExpiration": _iso(c["dateexpiration"]),
        "PrimeTtc": _franc(c["primettc"]), "Reste": _franc(c["reste"]),
        **({"ChiffreAffaires": _franc(c["chiffre_affaires"])} if avec_ca else {}),
    } for c in derniers]


def _devis(cursor, jour):
    # Mêmes fenêtres que la vue Production : devis en cours émis durant les N dernières années, devis expirés émis
    # depuis le 1er janvier de l'année N - k (Administration > Le cabinet)
    annees = int(valeur_parametre("devis.registre_annees", 3))
    annees_expires = int(valeur_parametre("devis.registre_expires_annees", 1))
    limite = _meme_jour(jour, jour.year - annees)
    debut_expires = date(jour.year - annees_expires, 1, 1)
    compte = _une(cursor, f"""
        SELECT COUNT(*) FILTER (WHERE {DEVIS_NON_CONFIRME} AND d.dateexpiration::date >= %(jour)s AND d.dateemission::date >= %(limite)s) AS en_cours,
               COALESCE(SUM(NULLIF(d.primettc, 'NaN')) FILTER (WHERE {DEVIS_NON_CONFIRME} AND d.dateexpiration::date >= %(jour)s
                                                  AND d.dateemission::date >= %(limite)s), 0) AS ttc_en_cours,
               COUNT(*) FILTER (WHERE {DEVIS_NON_CONFIRME} AND d.dateexpiration::date < %(jour)s AND d.dateemission::date >= %(debut_expires)s) AS expires,
               COUNT(*) FILTER (WHERE {DEVIS_ENREGISTRE} AND d.dateemission::date BETWEEN %(debut)s AND %(jour)s) AS emis,
               COUNT(*) FILTER (WHERE {DEVIS_ENREGISTRE} AND d.dateemission::date BETWEEN %(debut)s AND %(jour)s
                                  AND COALESCE(d.confirme, FALSE)) AS confirmes
        FROM stddevis d
        WHERE d.dateemission::date >= LEAST(%(limite)s, %(debut_expires)s)
    """, {"jour": jour, "limite": limite, "debut_expires": debut_expires, "debut": date(jour.year, 1, 1)})
    derniers = _lignes(cursor, f"""
        SELECT d.iddevis, d.numerodevis, d.idproduit, d.dateemission::date AS dateemission,
               d.dateexpiration::date AS dateexpiration, d.primettc,
               TRIM(COALESCE(cl.nom, '') || ' ' || COALESCE(cl.prenoms, '')) AS client, p.libelleproduit AS produit,
               co.raisonsociale AS compagnie
        FROM stddevis d
        LEFT JOIN stdclient cl ON cl.idclient = d.idclient
        LEFT JOIN stdproduit p ON p.idproduit = d.idproduit
        LEFT JOIN stdcompagnie co ON co.idcompagnie = d.idcompagnie
        WHERE {DEVIS_NON_CONFIRME} AND d.dateexpiration::date >= %s AND d.dateemission::date >= %s
        ORDER BY d.dateemission DESC, d.iddevis DESC
        LIMIT %s
    """, [jour, limite, LIGNES_LISTE])
    return {
        "EnCours": compte["en_cours"], "PrimeTtcEnCours": _franc(compte["ttc_en_cours"]),
        "Expires": compte["expires"], "ExpiresDepuis": _iso(debut_expires),
        "EmisAnnee": compte["emis"], "ConfirmesAnnee": compte["confirmes"],
        "TauxTransformation": round(compte["confirmes"] * 100 / compte["emis"], 1) if compte["emis"] else 0.0,
        "Derniers": [{
            "IdDevis": d["iddevis"], "NumeroDevis": d["numerodevis"] or f"DEV-{d['iddevis']}", "IdProduit": d["idproduit"],
            "Client": d["client"], "Produit": d["produit"], "Compagnie": d["compagnie"],
            "DateEmission": _iso(d["dateemission"]), "DateExpiration": _iso(d["dateexpiration"]),
            "Jours": (d["dateexpiration"] - jour).days if d["dateexpiration"] else None, "PrimeTtc": _franc(d["primettc"]),
        } for d in derniers],
    }


def _encaisse(cursor, jour):
    """Bloc « Encaissé » : depuis le 1er janvier et ce mois-ci ; décaissement de prime mal affectée compté en négatif,
    comme l'état des encaissements."""
    debut, debut_mois = date(jour.year, 1, 1), jour.replace(day=1)
    montant = "CASE WHEN UPPER(TRIM(COALESCE(m.abregereglement, ''))) = ANY(%(decaissements)s) THEN -de.montant_encaissement ELSE de.montant_encaissement END"
    encaisse = _une(cursor, f"""
        SELECT COUNT(DISTINCT e.idencaissement) FILTER (WHERE e.dateencaissement::date >= %(debut_mois)s) AS pieces_mois,
               COALESCE(SUM({montant}) FILTER (WHERE e.dateencaissement::date >= %(debut_mois)s), 0) AS mois,
               COUNT(DISTINCT e.idencaissement) AS pieces_annee, COALESCE(SUM({montant}), 0) AS annee
        FROM stddetailencaissement de
        JOIN stdencaissement e ON e.idencaissement = de.idencaissement
        LEFT JOIN stdmodeencaissement m ON m.idmodeencaissement = e.idmodepaiement
        WHERE NOT COALESCE(e.piece_annulee, FALSE) AND e.dateencaissement::date BETWEEN %(debut)s AND %(jour)s
    """, {"debut": debut, "debut_mois": debut_mois, "jour": jour, "decaissements": sorted(views_finance.MODES_DECAISSEMENT)})
    return {
        "Mois": {"Pieces": encaisse["pieces_mois"], "Montant": _franc(encaisse["mois"])},
        "Annee": {"Pieces": encaisse["pieces_annee"], "Montant": _franc(encaisse["annee"])},
    }


def _reste_a_encaisser(cursor, jour):
    """Bloc « Reste à encaisser » : même règle que la caisse (quittance du contrat non soldée, reliquat de moins de 5 F
    compté nul)."""
    reste = _une(cursor, f"""
        SELECT COUNT(*) FILTER (WHERE q.dateemission::date >= %(debut)s) AS nombre,
               COALESCE(SUM({sql_reste()}) FILTER (WHERE q.dateemission::date >= %(debut)s), 0) AS montant,
               COUNT(*) FILTER (WHERE q.dateemission::date < %(debut)s) AS nombre_ant,
               COALESCE(SUM({sql_reste()}) FILTER (WHERE q.dateemission::date < %(debut)s), 0) AS montant_ant
        FROM stdquittance q
        WHERE {sql_reste()} > 0
          AND EXISTS (SELECT 1 FROM stdcontrat c WHERE c.idquittance = q.idquittance AND c.numeropolice = q.numeropolice
                        AND {CONTRAT_VALIDE})
    """, {"debut": date(jour.year, 1, 1)})
    return {"Nombre": reste["nombre"], "Montant": _franc(reste["montant"]),
            "NombreAnterieur": reste["nombre_ant"], "MontantAnterieur": _franc(reste["montant_ant"])}


def _cheques(cursor, jour):
    """Chèques à déposer d'ici un mois, dont ceux déjà échus (bloc « À traiter »)."""
    cheques = _une(cursor, """
        SELECT COUNT(*) FILTER (WHERE dateecheance <= %s) AS a_deposer, COUNT(*) FILTER (WHERE dateecheance < %s) AS echus,
               COALESCE(SUM(montantinitial) FILTER (WHERE dateecheance <= %s), 0) AS montant
        FROM stdcheque WHERE statut = 'A_DEPOSER'
    """, [jour + timedelta(days=31), jour, jour + timedelta(days=31)])
    return {"ADeposer": cheques["a_deposer"], "Echus": cheques["echus"], "Montant": _franc(cheques["montant"])}


def _reversements():
    """Primes encaissées par le cabinet, à reverser aux compagnies : lignes « Reversement de prime » de l'écran des reversements."""
    a_reverser = views_finance.encaissements_a_reverser()
    plus_ancien = min((l["DateEncaissement"] for l in a_reverser if l["DateEncaissement"]), default=None)
    return {
        "Nombre": len(a_reverser), "Montant": _franc(sum(l["ResteAReverser"] for l in a_reverser)),
        "Compagnies": len({l["IdCompagnie"] for l in a_reverser}), "PlusAncien": plus_ancien,
    }


def _commissions(jour):
    recap = views_finance.recapitulatif_commissions(jour=jour)
    total = recap["Total"]
    return {
        "AReclamer": _franc(total["EnAttenteAReclamer"]), "Reclamees": _franc(total["EnAttenteReclamee"]),
        "Payees": _franc(total["CommissionPayee"]), "TauxRecouvrement": total["TauxRecouvrement"],
        "BordereauxEnAttente": len(recap["Reclamations"]),
        # Réclamations de commission émises depuis le 1er janvier (cumul, payées comprises)
        "ReclamationsCumul": views_finance.cumul_reclamations(recap["Lignes"], date(jour.year, 1, 1), jour),
    }


def _chiffre_affaires(cursor, jour, commissions):
    """Chiffre d'affaires du cabinet de l'exercice (actes rattachés à leur date d'effet), comparé à l'exercice précédent connu
    à la même date de l'an dernier, et ce mois-ci."""
    p = {"debut": date(jour.year, 1, 1), "au": jour, "debut_n1": date(jour.year - 1, 1, 1), "au_n1": _meme_jour(jour, jour.year - 1)}
    ca = chiffre_affaires.calculer(cursor, p, en_attente=commissions)
    mois = ca["ParMois"][jour.month - 1]
    return {
        **{cle: valeur for cle, valeur in ca.items() if cle not in ("ParMois", "PercuParProduit", "PercuParCompagnie")},
        "AuPrecedent": _iso(p["au_n1"]),
        "Mois": {"Total": mois["ChiffreAffaires"] or 0, "Percu": mois["Percu"] or 0},
        # Chiffre d'affaires de chaque mois de l'exercice (null : mois à venir), petites colonnes de la tuile
        "Mensuel": [m["ChiffreAffaires"] for m in ca["ParMois"]],
    }


@api_view(["GET"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
def cockpit(request):
    """Chaque bloc n'est calculé et envoyé qu'avec son droit (Administration > Rôles, groupe « Cockpit opérationnel »,
    production/blocs_tableaux.py) ; « Blocs » : noms des blocs accordés. Les points du bloc « À traiter » exigent en plus le
    droit de consulter leur module."""
    jour = timezone.localdate()
    utilisateur = request.user
    blocs = blocs_cockpit(utilisateur)
    voit = blocs.__contains__
    avec_ca = voit("commissions_listes")
    echus, echeance = delais_echeances()
    resultat = {"Jour": jour.isoformat(), "Exercice": jour.year, "Blocs": sorted(blocs),
                "DelaisEcheances": {"EchusDepuisJours": echus, "EcheanceJours": echeance}}
    # Calculs partagés par plusieurs blocs : faits une seule fois
    memoire = {}

    def une_fois(cle, calcul):
        if cle not in memoire:
            memoire[cle] = calcul()
        return memoire[cle]

    def commissions():
        return une_fois("commissions", lambda: _commissions(jour))

    def reversements():
        return une_fois("reversements", _reversements)

    with connection.cursor() as cursor:
        def echeances():
            return une_fois("echeances", lambda: _echeances_suivies(cursor, jour))

        def devis():
            return une_fois("devis", lambda: _devis(cursor, jour))

        if voit("chiffre_affaires") or voit("percu") or voit("reste_a_percevoir"):
            ca = _chiffre_affaires(cursor, jour, commissions() if voit("reste_a_percevoir") else None)
            resultat["ChiffreAffaires"] = chiffre_affaires_selon_blocs(ca, blocs)
            if voit("reste_a_percevoir"):
                resultat["ChiffreAffaires"]["Reclamations"] = {
                    "Cumul": commissions()["ReclamationsCumul"], "BordereauxEnAttente": commissions()["BordereauxEnAttente"]}
        if voit("primes"):
            resultat["Primes"] = _primes_emises(cursor, jour)
        if voit("polices"):
            resultat["Polices"] = {"EnVigueur": _polices_en_vigueur(cursor, jour), **_compte_echeances(echeances(), jour)}
            if avec_ca:
                # Commissions en jeu sur les échéances suivies (période qui s'achève), toutes lignes comprises
                resultat["Polices"]["ChiffreAffaires"] = _franc(sum(_franc(e["chiffre_affaires"]) for e in echeances()))
        if voit("devis"):
            resultat["Devis"] = {cle: devis()[cle] for cle in ("EnCours", "PrimeTtcEnCours", "Expires", "ExpiresDepuis")}
        if voit("transformation"):
            resultat["Transformation"] = {cle: devis()[cle] for cle in ("EmisAnnee", "ConfirmesAnnee", "TauxTransformation")}
        if voit("encaisse"):
            resultat["Encaisse"] = _encaisse(cursor, jour)
        if voit("reste_a_encaisser"):
            resultat["ResteAEncaisser"] = _reste_a_encaisser(cursor, jour)
        if voit("branches"):
            resultat["ParBranche"] = _branches(cursor, jour, avec_ca)
        if voit("echeances"):
            resultat["Echeances"] = {"Lignes": _lignes_echeances(echeances(), jour, avec_ca)}
        if voit("derniers_devis"):
            resultat["DerniersDevis"] = devis()["Derniers"]
        if voit("derniers_contrats"):
            resultat["DerniersContrats"] = _derniers_contrats(cursor, jour, avec_ca)

        a_traiter = {}
        if voit("a_traiter"):
            if a_le_droit(utilisateur, "contrats.view"):
                a_traiter["Polices"] = _compte_echeances(echeances(), jour)
            if a_le_droit(utilisateur, "devis.view"):
                a_traiter["Devis"] = {"Expires": devis()["Expires"], "ExpiresDepuis": devis()["ExpiresDepuis"]}
            if a_le_droit(utilisateur, "encaissements.view"):
                a_traiter["Cheques"] = _cheques(cursor, jour)
            if a_le_droit(utilisateur, "sinistres.view"):
                s = _une(cursor, "SELECT COUNT(*) AS n, COALESCE(SUM(montant_reclame), 0) AS m FROM institutionnel_sinistredelegue "
                                 "WHERE statut <> ALL(%s)", [list(SINISTRES_CLOS)])
                a_traiter["Sinistres"] = {"Ouverts": s["n"], "MontantReclame": _franc(s["m"])}
            if a_le_droit(utilisateur, "crm.view"):
                a_traiter["Questionnaires"] = _une(
                    cursor, "SELECT COUNT(*) AS n FROM lephare_questionnaire_prospect WHERE statut <> %s", [QUESTIONNAIRE_TRAITE])["n"]
    if voit("a_reverser"):
        resultat["Reversements"] = reversements()
    if voit("commissions"):
        resultat["Commissions"] = {cle: commissions()[cle] for cle in ("AReclamer", "Reclamees", "BordereauxEnAttente")}
    if voit("a_traiter"):
        if a_le_droit(utilisateur, "reversements.view"):
            r = reversements()
            a_traiter["Reversements"] = {"Montant": r["Montant"], "Nombre": r["Nombre"], "Compagnies": r["Compagnies"]}
        if a_le_droit(utilisateur, "commissions.view"):
            a_traiter["CommissionsAReclamer"] = commissions()["AReclamer"]
        resultat["ATraiter"] = a_traiter
    return Response(resultat)


# Cloche de la barre du haut : alertes à suivre, et non plus le journal des messages affichés (consigne du 2026-10-26 :
# « pas besoin d'incrémenter la cloche quand on enregistre un devis, un contrat… : affiche juste le message »)
ALERTE_ECHEANCE_JOURS = 30
ALERTES_MAX = 50


@api_view(["GET"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
def alertes(request):
    """
    GET /api/alertes/ : alertes de la cloche, selon les droits.

    Devis (devis.view) : devis non confirmés dont l'échéance (date d'expiration) tombe dans les N prochains jours, ou
    échus depuis N jours au plus (un devis expiré reste confirmable, avec ses dates : relancer le client avant).
    N = « devis.alerte_echeance_jours » (Administration > Le cabinet, 30 par défaut). Les saisies jamais enregistrées
    (sans numéro) et les devis à prime nulle sont écartés. Les chèques à déposer restent lus par /api/chequesalertes/.

    Fonds RAFAS (rafas.view) : entités dont la provision disponible est sous le seuil d'alerte (15 000 000 F), avec l'appel de
    fonds conseillé (sante/rafas.py alertes_cloche).
    """
    jour = timezone.localdate()
    resultat = {"Jour": jour.isoformat()}
    if a_le_droit(request.user, "devis.view"):
        jours = int(valeur_parametre("devis.alerte_echeance_jours", ALERTE_ECHEANCE_JOURS))
        with connection.cursor() as cursor:
            lignes = _lignes(cursor, f"""
                SELECT d.iddevis, d.numerodevis, d.idproduit, d.dateexpiration::date AS dateexpiration, d.primettc,
                       TRIM(COALESCE(cl.nom, '') || ' ' || COALESCE(cl.prenoms, '')) AS client, p.libelleproduit AS produit
                FROM stddevis d
                LEFT JOIN stdclient cl ON cl.idclient = d.idclient
                LEFT JOIN stdproduit p ON p.idproduit = d.idproduit
                WHERE {DEVIS_NON_CONFIRME} AND COALESCE(TRIM(d.numerodevis), '') <> '' AND COALESCE(d.primettc, 0) > 0
                  AND d.dateexpiration::date BETWEEN %s AND %s
                ORDER BY d.dateexpiration, d.iddevis
                LIMIT %s
            """, [jour - timedelta(days=jours), jour + timedelta(days=jours), ALERTES_MAX])
        devis = [{
            "IdDevis": d["iddevis"], "NumeroDevis": d["numerodevis"], "IdProduit": d["idproduit"], "Produit": d["produit"],
            "Client": d["client"], "DateExpiration": _iso(d["dateexpiration"]), "Jours": (d["dateexpiration"] - jour).days,
            "PrimeTtc": _franc(d["primettc"]),
        } for d in lignes]
        resultat["Devis"] = {
            "Jours": jours,
            "AEcheance": [d for d in devis if d["Jours"] >= 0],
            "Echus": sorted((d for d in devis if d["Jours"] < 0), key=lambda d: d["Jours"], reverse=True),
        }
    if a_le_droit(request.user, "rafas.view"):
        # Une panne de ce calcul ne prive pas la cloche des devis
        try:
            if _RAFAS_CLOCHE["instant"] is None or time.monotonic() - _RAFAS_CLOCHE["instant"] > 120:
                from sante.rafas import alertes_cloche
                _RAFAS_CLOCHE.update(valeur=alertes_cloche(jour), instant=time.monotonic())
            resultat["Rafas"] = _RAFAS_CLOCHE["valeur"]
        except Exception:
            logger.exception("Alertes RAFAS de la cloche")
            resultat["Rafas"] = []
    return Response(resultat)
