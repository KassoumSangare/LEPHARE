"""
Doublons possibles à l'enregistrement d'un contrat (demande du 2026-12-18) : avant qu'un devis devienne contrat, le système
signale les contrats du même client, dans la même branche, aux mêmes dates d'effet et d'échéance :
- affaire déjà validée en contrat ;
- contrat dont la prime est déjà encaissée (en tout ou en partie).
Le signalement est informatif : l'utilisateur poursuit l'enregistrement ou revient au devis. La confirmation elle-même
(POST /api/confirmationdevis, émissions Oreole Santé et MINENE, finalisation d'une reprise) ne le contrôle pas.

Règles retenues :
- seul un nouveau contrat est contrôlé (affaire nouvelle, renouvellement, reprise ou transfert de portefeuille) ; un avenant
  agit sur une police existante ;
- branche = produit ; pour MRP, RC et Dommages, la catégorie du contrat aussi (comme le relevé de compte du client) ;
- contrats annulés ou résiliés écartés ; le contrat qu'une correction par fichier refait n'est pas un doublon ;
- un package (Oreole Santé, MINENE) est contrôlé avec ses devis liés encore en devis ;
- le même véhicule (Auto) ou le même assuré est indiqué, pour distinguer un vrai doublon de deux affaires voisines
  (deux voyageurs d'un même souscripteur, deux véhicules d'un même client).

GET /api/devis/<iddevis>/doublons-contrat/
"""
from django.db import connection
from rest_framework import permissions
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.response import Response

from .releve_compte import BRANCHES, PRODUITS_PAR_CATEGORIE, _branche
from .renouvellement import AUTHENTIFICATION, _lignes
from .reste_encaissement import reste_a_encaisser

ACTES_NOUVEAU_CONTRAT = ["AFN", "REN", "RPP", "TRP"]
ID_PRODUIT_AUTO = 1

# Catégorie (MRP, RC, Dommages) et immatriculations d'un devis ou d'un contrat <alias>
_CATEGORIE = """LEFT JOIN LATERAL (
        SELECT TRIM(t.libelle) AS libelle FROM {detail} x JOIN stdtarif t ON t.idtarif = x.idtarif
        WHERE x.{cle} = {alias}.{cle} ORDER BY x.{ident} LIMIT 1
    ) cat ON {alias}.idproduit IN (7, 8, 9)"""
_IMMATRICULATIONS = """ARRAY(SELECT DISTINCT UPPER(REPLACE(TRIM(x.matricule), ' ', '')) FROM {detail} x
                            WHERE x.{cle} = {alias}.{cle} AND TRIM(COALESCE(x.matricule, '')) <> '')"""


def _devis_du_controle(cursor, id_devis):
    """Le devis et, s'il ouvre un package, ses devis liés encore en devis : Oreole Santé (lephare_oreole_package), MINENE (IA et
    RC portant le numéro du devis Santé en police connexe)."""
    ids = [id_devis]
    for ligne in _lignes(cursor, """
            SELECT unnest(ARRAY[p.iddevis_sante, p.iddevis_ia, p.iddevis_afa]) AS iddevis FROM lephare_oreole_package p
            WHERE %(d)s IN (p.iddevis_sante, p.iddevis_ia, p.iddevis_afa)
            UNION
            SELECT l.iddevis FROM stddevis d JOIN stddevis l ON TRIM(l.numeropoliceconnexe) = TRIM(d.numerodevis)
            WHERE d.iddevis = %(d)s AND TRIM(COALESCE(d.numerodevis, '')) <> ''""", {"d": id_devis}):
        if ligne["iddevis"] and ligne["iddevis"] not in ids:
            ids.append(ligne["iddevis"])
    return ids


def _devis(cursor, ids):
    return _lignes(cursor, f"""
        SELECT d.iddevis, TRIM(d.numerodevis) AS numerodevis, d.idclient, d.idproduit, d.idassure, d.dateeffet::date AS effet,
               d.dateexpiration::date AS echeance, COALESCE(d.confirme, FALSE) AS confirme, TRIM(a.codeavenant) AS codeavenant,
               p.libelleproduit AS produit, cat.libelle AS categorie,
               {_IMMATRICULATIONS.format(detail="stddevisdetail", cle="iddevis", alias="d")} AS immatriculations
        FROM stddevis d JOIN stdavenant a ON a.idavenant = d.idavenant LEFT JOIN stdproduit p ON p.idproduit = d.idproduit
        {_CATEGORIE.format(detail="stddevisdetail", cle="iddevis", alias="d", ident="iddevisdetail")}
        WHERE d.iddevis = ANY(%s) ORDER BY d.iddevis""", [ids])


def _contrats(cursor, d):
    """Contrats en vigueur du même client, du même produit et aux mêmes dates qu'un devis."""
    return _lignes(cursor, f"""
        SELECT c.idcontrat, TRIM(c.numeropolice) AS numeropolice, TRIM(a.libelleavenant) AS acte, c.idassure,
               COALESCE(NULLIF(TRIM(c.assure), ''), TRIM(COALESCE(cl.nom, '') || ' ' || COALESCE(cl.prenoms, ''))) AS assure,
               c.dateemission::date AS emission, COALESCE(q.primettc, c.primettc, 0) AS ttc, COALESCE(q.mt_encaisse, 0) AS encaisse,
               TRIM(co.raisonsociale) AS compagnie, cat.libelle AS categorie,
               {_IMMATRICULATIONS.format(detail="stdcontratdetail", cle="idcontrat", alias="c")} AS immatriculations
        FROM stdcontrat c JOIN stdavenant a ON a.idavenant = c.idavenant
        LEFT JOIN stdquittance q ON q.idquittance = c.idquittance
        LEFT JOIN stdclient cl ON cl.idclient = c.idassure
        LEFT JOIN stdcompagnie co ON co.idcompagnie = c.idcompagnie
        {_CATEGORIE.format(detail="stdcontratdetail", cle="idcontrat", alias="c", ident="idcontratdetail")}
        WHERE c.idclient = %(client)s AND c.idproduit = %(produit)s
          AND c.dateeffet::date = %(effet)s AND c.dateexpiration::date = %(echeance)s
          AND COALESCE(c.idcontratannulation, 0) = 0 AND COALESCE(c.iddevis, 0) <> %(devis)s
          AND TRIM(a.codeavenant) = ANY(%(actes)s)
        ORDER BY c.dateemission DESC, c.idcontrat DESC""",
        {"client": d["idclient"], "produit": d["idproduit"], "effet": d["effet"], "echeance": d["echeance"],
         "devis": d["iddevis"], "actes": ACTES_NOUVEAU_CONTRAT})


def _date(jour):
    return jour.strftime("%d/%m/%Y") if jour else ""


def _montant(valeur):
    """« 125 000 F » en espaces insécables : le montant ne se coupe pas en fin de ligne."""
    return f"{round(float(valeur or 0)):,}".replace(",", "\u00a0") + "\u00a0F"


def situation(ttc, encaisse):
    """« encaissee » (plus rien à encaisser), « partielle » (une partie encaissée) ou « validee » (rien encaissé)."""
    if float(encaisse or 0) <= 0:
        return "validee"
    return "encaissee" if reste_a_encaisser(ttc, encaisse) == 0 else "partielle"


def constat(etat, emission, ttc, encaisse):
    if etat == "encaissee":
        return f"Contrat déjà encaissé : {_montant(encaisse)} sur {_montant(ttc)}."
    if etat == "partielle":
        return f"Contrat déjà encaissé en partie : {_montant(encaisse)} sur {_montant(ttc)}."
    return f"Affaire déjà validée en contrat le {_date(emission)}, prime de {_montant(ttc)} non encaissée."


def _meme_objet(d, c):
    """Véhicule commun (Auto), sinon même assuré."""
    if d["idproduit"] == ID_PRODUIT_AUTO:
        communes = sorted(set(d["immatriculations"] or []) & set(c["immatriculations"] or []))
        return f"Même véhicule : {', '.join(communes)}." if communes else ""
    if d["idassure"] and d["idassure"] == c["idassure"]:
        return "Même assuré."
    return ""


def _objet(id_produit, c):
    immatriculations = [i for i in (c["immatriculations"] or []) if i]
    if id_produit == ID_PRODUIT_AUTO and immatriculations:
        if len(immatriculations) > 3:
            return f"{len(immatriculations)} véhicules"
        return ", ".join(immatriculations)
    return c["assure"] or ""


def doublons(cursor, id_devis):
    """Contrats qui doublonneraient le contrat du devis (et de ses devis liés), du plus récent au plus ancien."""
    from .correction_fichier import correction_ouverte

    if correction_ouverte(cursor, id_devis=id_devis):
        return []
    resultat = []
    for d in _devis(cursor, _devis_du_controle(cursor, id_devis)):
        if d["confirme"] or d["codeavenant"] not in ACTES_NOUVEAU_CONTRAT or not (d["idclient"] and d["effet"] and d["echeance"]):
            continue
        for c in _contrats(cursor, d):
            if d["idproduit"] in PRODUITS_PAR_CATEGORIE and d["categorie"] and c["categorie"] and d["categorie"] != c["categorie"]:
                continue
            etat = situation(c["ttc"], c["encaisse"])
            resultat.append({
                "IdDevis": d["iddevis"], "NumeroDevis": d["numerodevis"], "IdContrat": c["idcontrat"],
                "NumeroPolice": c["numeropolice"], "Branche": _branche(d["idproduit"], d["produit"] or BRANCHES.get(d["idproduit"], ""), c["categorie"]),
                "Acte": (c["acte"] or "").capitalize(), "Objet": _objet(d["idproduit"], c), "MemeObjet": _meme_objet(d, c),
                "Compagnie": c["compagnie"] or "", "DateEffet": d["effet"].isoformat(), "DateExpiration": d["echeance"].isoformat(),
                "DateEmission": c["emission"].isoformat() if c["emission"] else None,
                "PrimeTtc": float(c["ttc"] or 0), "Encaisse": float(c["encaisse"] or 0),
                "Situation": etat, "Constat": constat(etat, c["emission"], c["ttc"], c["encaisse"]),
            })
    return resultat


@api_view(["GET"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
def vue_doublons(request, iddevis):
    with connection.cursor() as cursor:
        liste = doublons(cursor, iddevis)
    return Response({"Doublons": liste})
