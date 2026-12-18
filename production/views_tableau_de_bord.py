"""
Tableau de bord de la direction (/admin/dashboard) : chiffre d'affaires du cabinet (courtier : commissions et accessoires,
production/chiffre_affaires.py), primes placées et encaissements sur un exercice, comparés à la même période de
l'exercice précédent, par mois, par branche et par compagnie, et alertes de conformité à la date du jour. Chiffres réels
de la base, mêmes règles que le cockpit, la caisse, les reversements et les commissions. Chaque bloc n'est envoyé qu'avec
son droit (« Bloc … » du groupe Tableau de bord d'Administration > Rôles, production/blocs_tableaux.py).

GET /api/tableau-de-bord/?exercice=2026 (droit tableau.view, « Consulter le tableau de bord », depuis le 2026-11-24 ;
avant : reporting.view, qui en tient lieu tant que la migration autorisations 0018 n'est pas appliquée)
"""
from datetime import date, timedelta

from django.db import connection
from django.utils import timezone
from rest_framework import permissions, status
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.response import Response

from autorisations.models import DemandeAutorisation, StatutDemande
from autorisations.rbac import a_le_droit
from configuration_api.parametrage import entier_parametre
from institutionnel.models import ConventionAssureur

from . import chiffre_affaires, views_finance
from .blocs_tableaux import blocs_tableau, chiffre_affaires_selon_blocs
from .reste_encaissement import sql_reste
from .views_cockpit import CONTRAT_VALIDE, _franc, _lignes, _meme_jour, _une
from .views_reprise import AUTHENTIFICATION

DROIT = "tableau.view"
EXERCICES_PROPOSES = 6
COMPAGNIES_AFFICHEES = 8
# Délai de reversement des primes encaissées quand la convention de la compagnie n'en fixe pas ; prime non soldée … jours après
# l'effet ; commissions réclamées sans règlement depuis plus de … jours. Valeurs d'origine des réglages alertes.delai_reversement_jours,
# alertes.impaye_apres_jours et alertes.reclamation_ancienne_jours (Le cabinet & règles de gestion)
DELAI_REVERSEMENT_JOURS = 30
IMPAYE_APRES_JOURS = 30
RECLAMATION_ANCIENNE_JOURS = 60

# Catégorie des états CIMA de chaque produit (correspondance de fn_etat_cima_source d'URANUS)
CATEGORIES_CIMA = {
    1: "Automobile", 2: "Assurance des personnes", 3: "Assurance des personnes", 4: "Incendie et multirisques",
    5: "Assurance des personnes", 6: "Transport", 7: "Incendie et multirisques", 8: "Responsabilité civile",
    9: "Autres dommages aux biens", 10: "Vie",
}

# Montant d'une ligne d'encaissement : décaissement de prime mal affectée compté en négatif, comme la caisse
MONTANT_ENCAISSE = ("CASE WHEN UPPER(TRIM(COALESCE(m.abregereglement, ''))) = ANY(%(decaissements)s) "
                    "THEN -de.montant_encaissement ELSE de.montant_encaissement END")


def _taux(part, total):
    return round(float(part) * 100 / float(total), 1) if total else None


def _exercices(cursor, annee_courante):
    annees = [l["annee"] for l in _lignes(cursor, """
        SELECT DISTINCT EXTRACT(YEAR FROM dateemission)::int AS annee FROM stdcontrat
        WHERE dateemission IS NOT NULL AND EXTRACT(YEAR FROM dateemission) <= %s ORDER BY 1 DESC LIMIT %s
    """, [annee_courante, EXERCICES_PROPOSES])]
    return sorted(set(annees) | {annee_courante}, reverse=True)[:EXERCICES_PROPOSES]


def _production(cursor, p):
    """Primes émises sur la période (date d'émission) ; le chiffre d'affaires, rattaché à l'exercice de la date d'effet, est
    à part (production/chiffre_affaires.py)."""
    t = _une(cursor, f"""
        SELECT COUNT(*) FILTER (WHERE x.n) AS nombre, COALESCE(SUM(c.primettc) FILTER (WHERE x.n), 0) AS ttc,
               COALESCE(SUM(c.primenette) FILTER (WHERE x.n), 0) AS pn,
               COUNT(*) FILTER (WHERE x.n AND a.codeavenant = 'AFN') AS afn,
               COUNT(*) FILTER (WHERE x.n AND a.codeavenant = 'REN') AS ren,
               COUNT(*) FILTER (WHERE x.n1) AS nombre_n1, COALESCE(SUM(c.primettc) FILTER (WHERE x.n1), 0) AS ttc_n1
        FROM stdcontrat c JOIN stdavenant a ON a.idavenant = c.idavenant
        CROSS JOIN LATERAL (SELECT c.dateemission::date BETWEEN %(debut)s AND %(au)s AS n,
                                   c.dateemission::date BETWEEN %(debut_n1)s AND %(au_n1)s AS n1) x
        WHERE {CONTRAT_VALIDE} AND c.dateemission::date BETWEEN %(debut_n1)s AND %(au)s
    """, p)
    return {
        "Nombre": t["nombre"], "PrimeTtc": _franc(t["ttc"]), "PrimeNette": _franc(t["pn"]),
        "AffairesNouvelles": t["afn"], "Renouvellements": t["ren"], "Avenants": t["nombre"] - t["afn"] - t["ren"],
        "Precedent": {"Nombre": t["nombre_n1"], "PrimeTtc": _franc(t["ttc_n1"])},
    }


def _par_mois(cursor, p):
    """Primes TTC émises par mois (exercice et précédent) et encaissements par mois de l'exercice."""
    emis = _lignes(cursor, f"""
        SELECT EXTRACT(YEAR FROM c.dateemission)::int AS annee, EXTRACT(MONTH FROM c.dateemission)::int AS mois,
               SUM(c.primettc) AS ttc
        FROM stdcontrat c WHERE {CONTRAT_VALIDE} AND c.dateemission::date BETWEEN %(debut_n1)s AND %(au)s
        GROUP BY 1, 2
    """, p)
    encaisse = _lignes(cursor, f"""
        SELECT EXTRACT(MONTH FROM e.dateencaissement)::int AS mois, SUM({MONTANT_ENCAISSE}) AS montant
        FROM stddetailencaissement de
        JOIN stdencaissement e ON e.idencaissement = de.idencaissement
        LEFT JOIN stdmodeencaissement m ON m.idmodeencaissement = e.idmodepaiement
        WHERE NOT COALESCE(e.piece_annulee, FALSE) AND e.dateencaissement::date BETWEEN %(debut)s AND %(au)s
        GROUP BY 1
    """, p)
    annee = p["debut"].year
    ttc = {(l["annee"], l["mois"]): l["ttc"] for l in emis}
    enc = {l["mois"]: l["montant"] for l in encaisse}
    return [{
        "Mois": m,
        # Mois à venir de l'exercice en cours : pas de chiffre (et non zéro)
        "PrimeTtc": _franc(ttc.get((annee, m))) if m <= p["au"].month else None,
        "PrimeTtcPrecedent": _franc(ttc.get((annee - 1, m))),
        "Encaisse": _franc(enc.get(m)) if m <= p["au"].month else None,
    } for m in range(1, 13)]


# Primes des actes émis sur la période (x.emis) et chiffre d'affaires des actes de l'exercice (x.exercice, date d'effet :
# production/chiffre_affaires.py), par branche ou par compagnie
_PRIMES_ET_CHIFFRE_AFFAIRES = f"""
               COUNT(*) FILTER (WHERE x.emis) AS nombre, SUM(NULLIF(c.primettc, 'NaN')) FILTER (WHERE x.emis) AS ttc,
               SUM(NULLIF(c.primenette, 'NaN')) FILTER (WHERE x.emis) AS pn,
               SUM(NULLIF(c.commissionintermediaire, 'NaN')) FILTER (WHERE x.exercice) AS commission,
               SUM({chiffre_affaires.SQL_ACCESSOIRES_CABINET}) FILTER (WHERE x.exercice) AS accessoires,
               SUM(NULLIF(c.primenette, 'NaN')) FILTER (WHERE x.exercice) AS pn_exercice"""
_EMIS_OU_EXERCICE = f"""CROSS JOIN LATERAL (SELECT c.dateemission::date BETWEEN %(debut)s AND %(au)s AS emis,
                                           {chiffre_affaires.SQL_EXERCICE} AS exercice) x
        WHERE {CONTRAT_VALIDE} AND (x.emis OR x.exercice)"""


def _par_branche(cursor, p, ca):
    production = _lignes(cursor, f"""
        SELECT c.idproduit, {_PRIMES_ET_CHIFFRE_AFFAIRES}
        FROM stdcontrat c {_EMIS_OU_EXERCICE}
        GROUP BY 1
    """, p)
    # Encaissements saisis sur l'exercice : primes de l'exercice et des exercices antérieurs
    encaissements = _lignes(cursor, f"""
        SELECT q.idproduit, (q.dateemission::date >= %(debut)s) AS exercice, SUM({MONTANT_ENCAISSE}) AS montant
        FROM stddetailencaissement de
        JOIN stdencaissement e ON e.idencaissement = de.idencaissement
        LEFT JOIN stdmodeencaissement m ON m.idmodeencaissement = e.idmodepaiement
        LEFT JOIN stdquittance q ON q.numeroquittance = de.numeroquittance
        WHERE NOT COALESCE(e.piece_annulee, FALSE) AND e.dateencaissement::date BETWEEN %(debut)s AND %(au)s
        GROUP BY 1, 2
    """, p)
    # Recouvrement des primes émises sur l'exercice : quittances des contrats, encaissé à ce jour (reliquat de moins
    # de 5 F compté nul)
    recouvrement = _lignes(cursor, f"""
        SELECT q.idproduit, COUNT(*) FILTER (WHERE {sql_reste()} > 0) AS impayees,
               SUM(q.primettc) AS ttc, SUM(LEAST(GREATEST(COALESCE(q.mt_encaisse, 0), 0), q.primettc)) AS encaisse,
               SUM({sql_reste()}) AS reste
        FROM stdquittance q
        WHERE q.primettc > 0 AND q.idquittance IN (
            SELECT c.idquittance FROM stdcontrat c
            WHERE {CONTRAT_VALIDE} AND c.dateemission::date BETWEEN %(debut)s AND %(au)s)
        GROUP BY 1
    """, p)
    produits = {l["idproduit"]: l["libelleproduit"] for l in _lignes(cursor, "SELECT idproduit, libelleproduit FROM stdproduit")}

    branches = {}

    def branche(id_produit):
        return branches.setdefault(id_produit, {
            "IdProduit": id_produit,
            "Branche": views_finance._branche(id_produit, produits.get(id_produit)) if id_produit else "Sans branche",
            "CategorieCima": CATEGORIES_CIMA.get(id_produit, "Autres"),
            "Nombre": 0, "PrimeTtc": 0.0, "PrimeNette": 0.0, "Commission": 0.0, "Accessoires": 0.0, "ChiffreAffaires": 0.0,
            "EncaisseExercice": 0.0, "EncaisseAnterieur": 0.0, "PrimeEmiseQuittancee": 0.0, "EncaisseSurEmissions": 0.0,
            "ResteAEncaisser": 0.0, "QuittancesImpayees": 0, "ChiffreAffairesPercu": 0.0,
        })

    # Prime nette des actes de l'exercice : base du taux de commission de la branche
    pn_exercice = {}
    for l in production:
        b = branche(l["idproduit"])
        commission, accessoires = float(l["commission"] or 0), float(l["accessoires"] or 0)
        b.update(Nombre=l["nombre"], PrimeTtc=float(l["ttc"] or 0), PrimeNette=float(l["pn"] or 0),
                 Commission=commission, Accessoires=accessoires, ChiffreAffaires=commission + accessoires)
        pn_exercice[l["idproduit"]] = float(l["pn_exercice"] or 0)
    for l in encaissements:
        b = branche(l["idproduit"])
        b["EncaisseExercice" if l["exercice"] else "EncaisseAnterieur"] += float(l["montant"] or 0)
    for l in recouvrement:
        b = branche(l["idproduit"])
        b.update(PrimeEmiseQuittancee=float(l["ttc"] or 0), EncaisseSurEmissions=float(l["encaisse"] or 0),
                 ResteAEncaisser=float(l["reste"] or 0), QuittancesImpayees=l["impayees"])
    # Chiffre d'affaires de l'exercice déjà perçu : règlements des compagnies, commission OREOLE d'Oreole Santé gardée à
    # l'encaissement, affaires antérieures soldées (production/chiffre_affaires.py)
    for id_produit, montant in ca["PercuParProduit"].items():
        branche(id_produit)["ChiffreAffairesPercu"] += float(montant)

    resultat = []
    # Branches dans l'ordre du chiffre d'affaires du cabinet, puis des primes
    for b in sorted(branches.values(), key=lambda b: (-b["ChiffreAffaires"], -b["PrimeTtc"], b["Branche"])):
        ligne = {k: (_franc(v) if isinstance(v, float) else v) for k, v in b.items()}
        ligne["TauxRecouvrement"] = _taux(b["EncaisseSurEmissions"], b["PrimeEmiseQuittancee"])
        ligne["TauxCommission"] = _taux(b["ChiffreAffaires"], pn_exercice.get(b["IdProduit"], 0))
        resultat.append(ligne)
    return resultat


def _par_compagnie(cursor, p, ca):
    lignes = _lignes(cursor, f"""
        SELECT c.idcompagnie, COALESCE(TRIM(co.raisonsociale), 'Compagnie non renseignée') AS compagnie,
               {_PRIMES_ET_CHIFFRE_AFFAIRES}
        FROM stdcontrat c LEFT JOIN stdcompagnie co ON co.idcompagnie = c.idcompagnie {_EMIS_OU_EXERCICE}
        GROUP BY 1, 2
    """, p)
    percu = dict(ca["PercuParCompagnie"])
    resultat = [{"IdCompagnie": l["idcompagnie"], "Compagnie": l["compagnie"], "Nombre": l["nombre"],
                 "PrimeTtc": _franc(l["ttc"]), "Commission": _franc(l["commission"]), "Accessoires": _franc(l["accessoires"]),
                 "ChiffreAffaires": _franc(l["commission"]) + _franc(l["accessoires"]),
                 "ChiffreAffairesPercu": percu.pop(l["idcompagnie"], 0)} for l in lignes]
    # Commissions déjà perçues sur l'exercice d'une compagnie sans acte rattaché (compagnie du règlement différente de celle
    # du contrat)
    if percu:
        noms = {l["idcompagnie"]: (l["raisonsociale"] or "").strip() for l in _lignes(
            cursor, "SELECT idcompagnie, raisonsociale FROM stdcompagnie WHERE idcompagnie = ANY(%s)", [[k for k in percu if k]])}
        resultat += [{"IdCompagnie": k, "Compagnie": noms.get(k) or "Compagnie non renseignée", "Nombre": 0, "PrimeTtc": 0,
                      "Commission": 0, "Accessoires": 0, "ChiffreAffaires": 0, "ChiffreAffairesPercu": v} for k, v in percu.items() if v]
    resultat.sort(key=lambda c: (-c["ChiffreAffaires"], -c["PrimeTtc"], c["Compagnie"]))
    if len(resultat) > COMPAGNIES_AFFICHEES:
        autres = resultat[COMPAGNIES_AFFICHEES - 1:]
        resultat = resultat[:COMPAGNIES_AFFICHEES - 1] + [{
            "IdCompagnie": None, "Compagnie": f"Autres compagnies, {len(autres)}",
            **{cle: sum(a[cle] for a in autres) for cle in ("Nombre", "PrimeTtc", "Commission", "Accessoires", "ChiffreAffaires",
                                                             "ChiffreAffairesPercu")},
        }]
    return resultat


def _situation(cursor, jour, du=None, au=None):
    """Situation au jour, quel que soit l'exercice affiché : reversements, commissions, chèques, impayés, dérogations ;
    sauf le cumul des réclamations de commission, émises sur l'exercice affiché (du … au …)."""
    delai_defaut = entier_parametre("alertes.delai_reversement_jours", DELAI_REVERSEMENT_JOURS)
    impaye_apres = entier_parametre("alertes.impaye_apres_jours", IMPAYE_APRES_JOURS)
    reclamation_ancienne = entier_parametre("alertes.reclamation_ancienne_jours", RECLAMATION_ANCIENNE_JOURS)
    # Primes encaissées à reverser, au-delà du délai de la convention de la compagnie (réglage de l'administration sinon)
    delais = {c.idcompagnie: c.delai_reversement_jours for c in ConventionAssureur.objects.exclude(idcompagnie=None)
              if c.delai_reversement_jours}
    a_reverser = views_finance.encaissements_a_reverser()
    en_retard = []
    for l in a_reverser:
        delai = delais.get(l["IdCompagnie"]) or delai_defaut
        if l["DateEncaissement"] and (jour - date.fromisoformat(l["DateEncaissement"])).days > delai:
            en_retard.append(l)
    plus_ancien = min((l["DateEncaissement"] for l in a_reverser if l["DateEncaissement"]), default=None)

    recap = views_finance.recapitulatif_commissions(jour=jour)
    total = recap["Total"]
    anciennes = [r for r in recap["Reclamations"] if (r["Anciennete"] or 0) > reclamation_ancienne]

    cheques = _une(cursor, """
        SELECT COUNT(*) AS n, COALESCE(SUM(montantinitial), 0) AS m FROM stdcheque
        WHERE statut = 'A_DEPOSER' AND dateecheance < %s
    """, [jour])
    # Polices en vigueur dont la prime n'est pas soldée … jours après l'effet (la garantie suit le paiement de la prime)
    impayes = _une(cursor, f"""
        SELECT COUNT(*) AS n, COALESCE(SUM({sql_reste()}), 0) AS m
        FROM stdquittance q
        WHERE {sql_reste()} > 0 AND q.dateeffet::date < %s AND q.dateexpiration::date >= %s
          AND EXISTS (SELECT 1 FROM stdcontrat c WHERE c.idquittance = q.idquittance AND c.numeropolice = q.numeropolice
                        AND {CONTRAT_VALIDE})
    """, [jour - timedelta(days=impaye_apres), jour])
    derogations = DemandeAutorisation.objects.filter(statut=StatutDemande.EN_ATTENTE).count()

    return {
        "Reversements": {
            "Nombre": len(a_reverser), "Montant": _franc(sum(l["ResteAReverser"] for l in a_reverser)),
            "Compagnies": len({l["IdCompagnie"] for l in a_reverser}), "PlusAncien": plus_ancien,
            "EnRetard": {"Nombre": len(en_retard), "Montant": _franc(sum(l["ResteAReverser"] for l in en_retard)),
                         "Compagnies": len({l["IdCompagnie"] for l in en_retard})},
            "DelaiJours": delai_defaut,
        },
        "Commissions": {
            "AReclamer": _franc(total["EnAttenteAReclamer"]), "Reclamees": _franc(total["EnAttenteReclamee"]),
            "Payees": _franc(total["CommissionPayee"]), "TauxRecouvrement": total["TauxRecouvrement"],
            "ReclamationsAnciennes": {"Nombre": len(anciennes), "Montant": _franc(sum(r["Reste"] for r in anciennes)),
                                      "ApresJours": reclamation_ancienne},
            "ReclamationsCumul": views_finance.cumul_reclamations(recap["Lignes"], du or date(jour.year, 1, 1), au or jour),
        },
        "ChequesEchus": {"Nombre": cheques["n"], "Montant": _franc(cheques["m"])},
        "Impayes": {"Nombre": impayes["n"], "Montant": _franc(impayes["m"]), "ApresJours": impaye_apres},
        "DerogationsEnAttente": derogations,
    }


def _alertes(s):
    """Points de conformité à traiter, les plus urgents d'abord (seulement ceux qui comptent au moins un élément)."""
    r, c = s["Reversements"], s["Commissions"]
    alertes = []
    if r["EnRetard"]["Nombre"]:
        alertes.append({
            "Code": "reversements_retard", "Ton": "critique", "Vers": "/admin/remittances?nature=REVERSEMENT", "Droit": "reversements.view",
            "Libelle": f"Primes encaissées non reversées au-delà du délai de la convention ({r['DelaiJours']} jours sinon)",
            "Nombre": r["EnRetard"]["Nombre"], "Montant": r["EnRetard"]["Montant"],
        })
    if s["ChequesEchus"]["Nombre"]:
        alertes.append({
            "Code": "cheques_echus", "Ton": "critique", "Vers": "/user/cheques", "Droit": "encaissements.view",
            "Libelle": "Chèques arrivés à échéance et pas encore déposés en banque",
            "Nombre": s["ChequesEchus"]["Nombre"], "Montant": s["ChequesEchus"]["Montant"],
        })
    if s["Impayes"]["Nombre"]:
        alertes.append({
            "Code": "impayes", "Ton": "attention", "Vers": "/user/cash", "Droit": "encaissements.view",
            "Libelle": f"Polices en vigueur dont la prime n'est pas soldée {s['Impayes']['ApresJours']} jours après l'effet",
            "Nombre": s["Impayes"]["Nombre"], "Montant": s["Impayes"]["Montant"],
        })
    if c["ReclamationsAnciennes"]["Nombre"]:
        alertes.append({
            "Code": "reclamations_anciennes", "Ton": "attention", "Vers": "/admin/commissions", "Droit": "commissions.view",
            "Libelle": f"Bordereaux de commissions réclamés sans règlement depuis plus de {c['ReclamationsAnciennes']['ApresJours']} jours",
            "Nombre": c["ReclamationsAnciennes"]["Nombre"], "Montant": c["ReclamationsAnciennes"]["Montant"],
        })
    if s["DerogationsEnAttente"]:
        alertes.append({
            "Code": "derogations", "Ton": "attention", "Vers": "/admin/approvals", "Droit": "approbations.view",
            "Libelle": "Demandes de dérogation en attente de décision", "Nombre": s["DerogationsEnAttente"], "Montant": None,
        })
    if c["AReclamer"]:
        alertes.append({
            "Code": "commissions_a_reclamer", "Ton": "info", "Vers": "/admin/commissions", "Droit": "commissions.view",
            "Libelle": "Commissions des primes reversées pas encore réclamées aux compagnies", "Nombre": None,
            "Montant": c["AReclamer"],
        })
    return alertes


@api_view(["GET"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
def tableau_de_bord(request):
    if not a_le_droit(request.user, DROIT):
        return Response({"detail": "Droit « Consulter le tableau de bord » requis."}, status=status.HTTP_403_FORBIDDEN)
    jour = timezone.localdate()
    try:
        exercice = int(request.query_params.get("exercice") or jour.year)
    except (TypeError, ValueError):
        return Response({"detail": "Exercice invalide."}, status=status.HTTP_400_BAD_REQUEST)
    if not 2000 <= exercice <= jour.year:
        return Response({"detail": f"Exercice hors limites : de 2000 à {jour.year}."}, status=status.HTTP_400_BAD_REQUEST)

    # Exercice en cours : arrêté au jour, comparé à la même date de l'an dernier ; exercice clos : année entière. Chiffre
    # d'affaires : actes de l'exercice (date d'effet) connus au jour, l'exercice précédent tel qu'il était connu à la même
    # date de l'an dernier (exercice en cours) ou au jour (exercice clos, comparé entier)
    au = jour if exercice == jour.year else date(exercice, 12, 31)
    p = chiffre_affaires.periode({
        "debut": date(exercice, 1, 1), "au": au, "debut_n1": date(exercice - 1, 1, 1), "au_n1": _meme_jour(au, exercice - 1),
        "jour": jour, "jour_n1": _meme_jour(jour, jour.year - 1) if exercice == jour.year else jour,
        "decaissements": sorted(views_finance.MODES_DECAISSEMENT)})
    with connection.cursor() as cursor:
        situation = _situation(cursor, jour, p["debut"], au)
        # Chiffre d'affaires du cabinet : commissions et accessoires acquis, perçus, en attente (courtier, 2026-11-12)
        ca = chiffre_affaires.calculer(cursor, p, en_attente=situation["Commissions"])
        production = _production(cursor, p)
        branches = _par_branche(cursor, p, ca)
        par_mois = _par_mois(cursor, p)
        for ligne, revenu in zip(par_mois, ca["ParMois"]):
            ligne.update({cle: valeur for cle, valeur in revenu.items() if cle != "Mois"})
        resultat = {
            "Jour": jour.isoformat(), "Exercice": exercice, "Exercices": _exercices(cursor, jour.year),
            "Du": p["debut"].isoformat(), "Au": au.isoformat(), "AuPrecedent": p["au_n1"].isoformat(),
            "EnCours": exercice == jour.year,
            "Production": production,
            "ParMois": par_mois,
            "ParBranche": branches,
            "ParCompagnie": _par_compagnie(cursor, p, ca),
        }
    # Régimes autofinancés (RAFAS) : la commission du courtier sur les cotisations fait partie du chiffre d'affaires du cabinet
    # (demande du 2026-11-10) ; elle n'a pas de prime d'assurance ni d'encaissement de prime. Factures dont la période
    # commence dans l'exercice, comme le chiffre d'affaires (production/chiffre_affaires.py)
    if ca["Rafas"] or ca["Percu"]["Rafas"]:
        branches.append({
            "IdProduit": None, "Branche": "RAFAS - Régime autofinancé", "CategorieCima": "Assurance des personnes",
            "Nombre": ca["RafasFactures"], "PrimeTtc": 0, "PrimeNette": 0, "Commission": ca["Rafas"], "Accessoires": 0,
            "ChiffreAffaires": ca["Rafas"], "EncaisseExercice": 0, "EncaisseAnterieur": 0, "PrimeEmiseQuittancee": 0,
            "EncaisseSurEmissions": 0, "ResteAEncaisser": 0, "QuittancesImpayees": 0, "ChiffreAffairesPercu": ca["Percu"]["Rafas"],
            "TauxRecouvrement": None, "TauxCommission": _taux(ca["Rafas"], ca["RafasBase"]), "BaseCommission": ca["RafasBase"],
            "LibelleBase": "des cotisations du régime",
        })
        branches.sort(key=lambda b: (-b["ChiffreAffaires"], -b["PrimeTtc"], b["Branche"]))

    somme = lambda cle: sum(b[cle] for b in branches)  # noqa: E731
    emis_quittance = somme("PrimeEmiseQuittancee")
    resultat["Encaissements"] = {
        "Total": somme("EncaisseExercice") + somme("EncaisseAnterieur"),
        "SurExercice": somme("EncaisseExercice"), "SurAnterieurs": somme("EncaisseAnterieur"),
        "PrimeEmise": emis_quittance, "EncaisseSurEmissions": somme("EncaisseSurEmissions"),
        "ResteAEncaisser": somme("ResteAEncaisser"), "QuittancesImpayees": somme("QuittancesImpayees"),
        "TauxRecouvrement": _taux(somme("EncaisseSurEmissions"), emis_quittance),
    }
    resultat["ChiffreAffaires"] = {
        **{cle: valeur for cle, valeur in ca.items() if cle not in ("ParMois", "PercuParProduit", "PercuParCompagnie")},
        # Part des primes TTC des actes de l'exercice qui revient au cabinet
        "PartDesPrimes": _taux(ca["Commissions"] + ca["Accessoires"], ca["PrimeTtc"]),
    }
    resultat["Situation"] = situation
    resultat["Alertes"] = _alertes(situation)
    return Response(_selon_blocs(resultat, blocs_tableau(request.user), request.user))


# Champs du chiffre d'affaires dans les lignes par branche et par compagnie (droit « Chiffre d'affaires dans les autres blocs »)
CHAMPS_CA_LISTES = ("Commission", "Accessoires", "ChiffreAffaires", "ChiffreAffairesPercu", "TauxCommission", "BaseCommission",
                    "LibelleBase")
# Champs de chaque bloc de graphique mensuel et de chaque tuile des encaissements
CHAMPS_MOIS = {"ca_par_mois": ("ChiffreAffaires", "ChiffreAffairesPrecedent", "Percu"),
               "primes_par_mois": ("PrimeTtc", "PrimeTtcPrecedent", "Encaisse")}
CHAMPS_ENCAISSEMENTS = {"encaisse": ("Total", "SurExercice", "SurAnterieurs"),
                        "recouvrement": ("TauxRecouvrement", "EncaisseSurEmissions", "ResteAEncaisser", "QuittancesImpayees",
                                         "PrimeEmise")}


def _selon_blocs(resultat, blocs, utilisateur):
    """Réduit la réponse aux blocs accordés (Administration > Rôles, groupe « Tableau de bord », production/blocs_tableaux.py) :
    rien n'est envoyé au navigateur pour un bloc non accordé. « Blocs » : noms des blocs accordés."""
    voit = blocs.__contains__
    ca_listes = voit("ca_listes")
    situation = resultat.pop("Situation")

    ca = chiffre_affaires_selon_blocs(resultat.pop("ChiffreAffaires"), blocs)
    if ca is not None:
        if voit("reste_a_percevoir"):
            ca["Reclamations"] = {"Cumul": situation["Commissions"]["ReclamationsCumul"]}
        resultat["ChiffreAffaires"] = ca

    production = resultat.pop("Production")
    if voit("primes"):
        production.pop("Commission", None)
        production["Precedent"].pop("Commission", None)
        resultat["Production"] = production

    encaissements = resultat.pop("Encaissements")
    garder = {champ for bloc, champs in CHAMPS_ENCAISSEMENTS.items() if voit(bloc) for champ in champs}
    if garder:
        resultat["Encaissements"] = {cle: valeur for cle, valeur in encaissements.items() if cle in garder}

    garder = {"Mois"} | {champ for bloc, champs in CHAMPS_MOIS.items() if voit(bloc) for champ in champs}
    resultat["ParMois"] = [{cle: valeur for cle, valeur in m.items() if cle in garder} for m in resultat["ParMois"]]

    for cle, bloc, libelle in (("ParBranche", "branches", "Branche"), ("ParCompagnie", "compagnies", "Compagnie")):
        lignes = resultat[cle] if voit(bloc) else []
        if not ca_listes:
            # Sans le chiffre d'affaires : ligne RAFAS (commission seule) et compagnies sans acte retirées, ordre des primes
            lignes = [l for l in lignes if l.get("Nombre") or l.get("PrimeTtc")]
            for ligne in lignes:
                for champ in CHAMPS_CA_LISTES:
                    ligne.pop(champ, None)
            lignes.sort(key=lambda l, libelle=libelle: (-(l.get("PrimeTtc") or 0), l.get(libelle) or ""))
        resultat[cle] = lignes

    alertes = resultat.pop("Alertes")
    if voit("alertes"):
        # Chaque alerte exige aussi le droit de consulter son module (elle ouvre son écran)
        resultat["Alertes"] = [a for a in alertes if a_le_droit(utilisateur, a["Droit"])]
        # Note sous les alertes : primes à reverser et commissions en attente, selon le droit de consulter leur module
        resultat["Situation"] = {cle: situation[cle] for cle, droit in (("Reversements", "reversements.view"),
                                                                        ("Commissions", "commissions.view"))
                                 if a_le_droit(utilisateur, droit)}
    resultat["Blocs"] = sorted(blocs)
    return resultat
