"""
Renouvellement d'un contrat depuis LE PHARE (compte rendu de la séance du 12-10-2026) : page de préparation
puis devis de renouvellement, sous la même police (sp_confirmation_devis reprend le numéro de police pour un
avenant REN).

- GET  /api/renouvellement/<idcontrat>/ : préparation (n'écrit rien) — nouvelle période, objets assurés de la
  période en cours (incorporations et modifications comprises, retraits écartés : fn_liste_objets_assures),
  pour l'Automobile valeur vénale recalculée selon l'âge (tableau de dépréciation), objets retirés en cours de
  période, devis de renouvellement déjà ouvert.
- POST /api/renouvellement/<idcontrat>/ {DateEffet, DateExpiration, Exclure: [matricules], ValeursVenales:
  {matricule: valeur}} : sp_avenant_initiation (avenant REN, sp_avenant_renouvellement), puis retrait des
  objets exclus et valeurs vénales : le tableau de dépréciation s'applique d'office (demande du 2026-12-21, elles étaient
  souvent remplacées à la main), la valeur reçue ne sert qu'à un véhicule que le tableau ne couvre pas.
- Santé : les objets sont les familles (adhérents et leurs affiliés, clé « ADH-<idadherent> »), reconduites avec
  leur couverture par sp_avenant_creation_devis_initial v5 ; une famille décochée est retirée du devis. Contrat
  repris d'URANUS sans adhérent en base : ligne du contrat, les familles se saisissent dans le devis. Le devis s'ouvre ensuite dans son écran de saisie, où il est
  retarifé à l'enregistrement (ajouts, garanties) puis confirmé en contrat.
- Voyage non annuel et Transport (sauf la police annuelle hors GUCE) : refusé (règle du 2026-12-02,
  production/contrats_renouvelables.py).
- Individuelle Accidents, y compris celle d'un package Oreole Santé ou MINENE, et RC chef de famille MINENE : renouvelées
  seules, sans la Santé ni les autres polices du package, et confirmées seules (règles du 2026-12-09) ; le devis sort tarifé.
- Changement de compagnie (demande du 2026-12-10) : IdCompagnie au POST, parmi les compagnies où le cabinet a un code ; le devis
  passe à cette compagnie et sera confirmé sous une nouvelle police (production/changement_compagnie.py). Une police déjà
  renouvelée chez une autre compagnie ne se renouvelle plus.
- Individuelle Accidents de groupe avec la liste Excel de la nouvelle période (demande du 2026-12-15) : POST multipart, la préparation
  en JSON dans « Donnees » et la liste dans « FichierExcel » (production/renouvellement_ia.py).
- Durée (demande du 2026-12-21) : la nouvelle période reconduit celle du contrat, lue sur ses dates (6 mois restent 6 mois), et non sur
  son code de durée, parfois faux ; elle suit aussi une date d'effet modifiée à la préparation.
"""

import json
from contextlib import nullcontext
from datetime import date, datetime, timedelta

from dateutil.relativedelta import relativedelta
from django.db import DatabaseError, connection, transaction
from django.utils import timezone
from rest_framework import permissions, status
from rest_framework.authentication import BasicAuthentication
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.response import Response

from autorisations.rbac import a_le_droit
from institutionnel.authentication import KnoxOrDemoTokenAuthentication
from sante.formules_minene import reporter_reglages

from .changement_compagnie import compagnies_possibles, message_renouvelee_ailleurs, passer_a_la_compagnie, renouvelee_ailleurs
from .contrats_renouvelables import ID_PRODUIT_TRANSPORT, message_non_renouvelable, se_renouvelle

AUTHENTIFICATION = [KnoxOrDemoTokenAuthentication, BasicAuthentication]
CODES_BASE = ("AFN", "REN", "RPP", "TRP")
# Écran de saisie qui rouvre le devis, par produit
MODULES = {1: "auto", 2: "ia", 3: "voyage", 4: "mrh", 5: "sante", 7: "mrp", 8: "rc", 9: "tous-dommages", 10: "afa"}
ID_PRODUIT_SANTE = 5
ID_PRODUIT_IA = 2
ID_PRODUIT_RC = 8
ID_PRODUIT_VIE = 10
PREFIXE_FAMILLE = "ADH-"
# Durées standard, en mois : mensuelle, trimestrielle, semestrielle, annuelle
MOIS_STANDARD = (1, 3, 6, 12)


class ErreurRenouvellement(Exception):
    """Renouvellement refusé : message affiché tel quel."""


def _lignes(cursor, sql, params=None):
    cursor.execute(sql, params or [])
    colonnes = [c[0] for c in cursor.description]
    return [dict(zip(colonnes, l)) for l in cursor.fetchall()]


def _date(valeur):
    if not valeur:
        return None
    if isinstance(valeur, datetime):
        return valeur.date()
    if isinstance(valeur, date):
        return valeur
    texte = str(valeur).strip()[:10]
    for format_ in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(texte, format_).date()
        except ValueError:
            continue
    raise ErreurRenouvellement(f"Date illisible : {valeur}.")


def _iso(valeur):
    return valeur.isoformat() if isinstance(valeur, (date, datetime)) else valeur


SQL_CONTRAT_BASE = """
        SELECT c.idcontrat, c.iddevis, c.numeropolice, c.idproduit, c.idcompagnie, c.idintermediaire, c.idclient, c.idassure, c.flotte,
               c.dateeffet::date AS dateeffet, c.dateexpiration::date AS dateexpiration, c.idduree, c.primettc,
               COALESCE(TRIM(c.numeropoliceconnexe), '') AS policeconnexe, a.codeavenant, p.libelleproduit AS produit, co.raisonsociale AS compagnie,
               TRIM(COALESCE(cl.nom, '') || ' ' || COALESCE(cl.prenoms, '')) AS client
        FROM stdcontrat AS c
        JOIN stdavenant AS a ON a.idavenant = c.idavenant
        LEFT JOIN stdproduit AS p ON p.idproduit = c.idproduit
        LEFT JOIN stdcompagnie AS co ON co.idcompagnie = c.idcompagnie
        LEFT JOIN stdclient AS cl ON cl.idclient = c.idclient"""


def _contrat_base(cursor, id_contrat):
    """Contrat de base de la période en cours (affaire nouvelle ou dernier renouvellement) de la police."""
    lignes = _lignes(cursor, "SELECT numeropolice, COALESCE(idcontratannulation, 0) AS annule FROM stdcontrat WHERE idcontrat = %s", [id_contrat])
    if not lignes:
        raise ErreurRenouvellement("Contrat introuvable.")
    if lignes[0]["annule"]:
        raise ErreurRenouvellement("Contrat annulé ou résilié : il ne peut pas être renouvelé.")
    police = lignes[0]["numeropolice"]
    base = _lignes(cursor, f"""{SQL_CONTRAT_BASE}
        WHERE c.numeropolice = %s AND a.codeavenant IN {CODES_BASE} AND COALESCE(c.idcontratannulation, 0) = 0
        ORDER BY c.dateeffet DESC, c.idcontrat DESC
        LIMIT 1
    """, [police])
    if not base:
        raise ErreurRenouvellement("Aucune affaire nouvelle ni renouvellement en vigueur pour cette police.")
    if any(l["annule"] for l in _lignes(cursor, f"""
            SELECT 1 AS annule FROM stdcontrat c JOIN stdavenant a ON a.idavenant = c.idavenant
            WHERE c.numeropolice = %s AND a.codeavenant = 'RES' AND c.dateeffet >= %s""", [police, base[0]["dateeffet"]])):
        raise ErreurRenouvellement("Police résiliée : elle ne peut pas être renouvelée.")
    ailleurs = renouvelee_ailleurs(cursor, police, base[0]["dateeffet"])
    if ailleurs:
        raise ErreurRenouvellement(message_renouvelee_ailleurs(police, ailleurs))
    return base[0]


def contrat_base_periode(cursor, id_contrat, jour=None):
    """Contrat de base de la période du contrat donné, pour une incorporation ou une modification en cours de contrat (demande du
    2026-12-11 : « tant que la date d'échéance du contrat n'est pas encore arrivée, on doit pouvoir faire des incorporations sans
    impacter le contrat déjà émis pour l'année N+1 ») : l'affaire nouvelle ou le renouvellement lui-même, sinon, pour un avenant, celui
    dont la période contient sa date d'effet. Période suivante déjà émise (même police ou autre compagnie) : la période du contrat
    reste ouverte jusqu'à son échéance (jour compris) ; échue, l'avenant se fait sur le contrat en cours de la police, même s'il est
    déjà renouvelé lui aussi.
    Dernière période de la police : _contrat_base, inchangé. sp_avenant_creation_devis_initial v8 (migration production 0254) place
    l'avenant dans la même période."""
    jour = jour or timezone.localdate()
    contrat = _lignes(cursor, "SELECT numeropolice, dateeffet::date AS dateeffet, COALESCE(idcontratannulation, 0) AS annule FROM stdcontrat WHERE idcontrat = %s",
                      [id_contrat])
    if not contrat or contrat[0]["annule"] or not contrat[0]["dateeffet"]:
        return _contrat_base(cursor, id_contrat)
    police = contrat[0]["numeropolice"]
    base = _lignes(cursor, f"""{SQL_CONTRAT_BASE}
        WHERE c.numeropolice = %s AND a.codeavenant IN {CODES_BASE} AND COALESCE(c.idcontratannulation, 0) = 0 AND c.dateeffet::date <= %s
        ORDER BY (c.idcontrat = %s) DESC, c.dateeffet DESC, c.idcontrat DESC
        LIMIT 1
    """, [police, contrat[0]["dateeffet"], id_contrat])
    if not base or not base[0]["dateexpiration"]:
        return _contrat_base(cursor, id_contrat)
    base = base[0]
    suivante = _lignes(cursor, f"""{SQL_CONTRAT_BASE}
        WHERE c.numeropolice = %s AND a.codeavenant IN {CODES_BASE} AND COALESCE(c.idcontratannulation, 0) = 0
          AND (c.dateeffet::date > %s OR (c.dateeffet::date = %s AND c.idcontrat > %s))
        ORDER BY c.dateeffet DESC, c.idcontrat DESC
        LIMIT 1
    """, [police, base["dateeffet"], base["dateeffet"], base["idcontrat"]])
    ailleurs = renouvelee_ailleurs(cursor, police, base["dateeffet"])
    if (not suivante and not ailleurs) or jour > base["dateexpiration"]:
        # Période échue : celle qui couvre le jour, si son propre renouvellement est déjà émis
        en_cours = [] if not suivante or jour <= base["dateexpiration"] else _lignes(cursor, f"""
            SELECT c.idcontrat FROM stdcontrat c JOIN stdavenant a ON a.idavenant = c.idavenant
            WHERE c.numeropolice = %s AND a.codeavenant IN {CODES_BASE} AND COALESCE(c.idcontratannulation, 0) = 0
              AND %s BETWEEN c.dateeffet::date AND c.dateexpiration::date
            ORDER BY c.dateeffet DESC, c.idcontrat DESC LIMIT 1""", [police, jour])
        if en_cours:
            return contrat_base_periode(cursor, en_cours[0]["idcontrat"], jour)
        # Dernière période, ou police échue : comme avant (renouvelée ailleurs : refusé)
        return _contrat_base(cursor, id_contrat)
    if _lignes(cursor, """
            SELECT 1 FROM stdcontrat c JOIN stdavenant a ON a.idavenant = c.idavenant
            WHERE c.numeropolice = %s AND a.codeavenant = 'RES' AND COALESCE(c.idcontratannulation, 0) = 0
              AND c.dateeffet::date BETWEEN %s AND %s""", [police, base["dateeffet"], base["dateexpiration"]]):
        raise ErreurRenouvellement("Police résiliée pendant cette période : aucun avenant n'est possible.")
    if not avenants_par_periode(cursor):
        raise ErreurRenouvellement("Ce contrat est déjà renouvelé : la mise à jour de la base (migration production 0254) doit être appliquée "
                                   "pour y faire un avenant avant son échéance.")
    return base


def souscripteur_actuel(cursor, base):
    """Souscripteur (idclient) de la police : celui du dernier avenant de changement de nom de la période du contrat de base, sinon
    le sien. Les contrats déjà émis gardent leur nom."""
    cursor.execute(
        """SELECT c.idclient FROM stdcontrat c JOIN stdavenant a ON a.idavenant = c.idavenant
           WHERE c.numeropolice = %s AND a.codeavenant = 'CHN' AND COALESCE(c.idcontratannulation, 0) = 0
             AND c.dateeffet::date BETWEEN %s AND %s
           ORDER BY c.dateeffet DESC, c.idcontrat DESC LIMIT 1""",
        [base["numeropolice"], base["dateeffet"], base["dateexpiration"]],
    )
    ligne = cursor.fetchone()
    return ligne[0] if ligne else base["idclient"]


def au_nom_actuel(cursor, base):
    """Complète le contrat de base du souscripteur actuel de la police (« souscripteur ») et de son nom (« client »)."""
    base["souscripteur"] = souscripteur_actuel(cursor, base)
    if base["souscripteur"] != base["idclient"]:
        base["client"] = _lignes(cursor, "SELECT TRIM(COALESCE(nom, '') || ' ' || COALESCE(prenoms, '')) AS nom FROM stdclient WHERE idclient = %s",
                                 [base["souscripteur"]])[0]["nom"]
    return base


def reporter_nouveau_nom(cursor, base, id_devis, id_client=None):
    """Devis d'avenant ou de renouvellement recopié du contrat de base : mis au nom du souscripteur actuel de la police (ou de
    id_client, avenant de changement de nom). L'assuré suit quand il était le souscripteur."""
    id_client = id_client or souscripteur_actuel(cursor, base)
    if id_client != base["idclient"]:
        cursor.execute("""UPDATE stddevis SET idassure = CASE WHEN COALESCE(idassure, 0) IN (0, idclient) THEN %s ELSE idassure END, idclient = %s
                          WHERE iddevis = %s""", [id_client, id_client, id_devis])


def avenants_par_periode(cursor):
    """Migration production 0254 appliquée : fn_liste_objets_assures_periode et sp_avenant_creation_devis_initial v8, qui place un
    avenant dans la période de sa date d'effet."""
    cursor.execute("SELECT EXISTS (SELECT 1 FROM pg_proc WHERE proname = 'fn_liste_objets_assures_periode')")
    return cursor.fetchone()[0]


def objets_de_la_periode(cursor, police, debut=None, fin=None):
    """Matricules des objets assurés de la police sur la période du contrat [debut, fin] (incorporations, modifications et retraits de
    cette période seulement : fn_liste_objets_assures_periode) ; sans début ou avant la migration 0254 : ceux de la dernière période
    (fn_liste_objets_assures)."""
    if debut and avenants_par_periode(cursor):
        cursor.execute("SELECT matricule FROM fn_liste_objets_assures_periode(%s, %s, %s)", [police, debut, fin])
    else:
        cursor.execute("SELECT matricule FROM fn_liste_objets_assures(%s)", [police])
    return [m for (m,) in cursor.fetchall()]


def _verifier_renouvelable(cursor, base):
    """Voyage non annuel et Transport (hors police annuelle hors GUCE) : pas de renouvellement (production/contrats_renouvelables.py)."""
    if not se_renouvelle(cursor, base["idcontrat"]):
        raise ErreurRenouvellement(message_non_renouvelable(base["idproduit"]))


def _mois_entiers(effet, expiration):
    """Nombre de mois d'une période qui tombe juste (01/01 au 30/06 : 6 ; 31/08 au 30/09 : 1), 0 sinon."""
    lendemain = expiration + timedelta(days=1)
    ecart = (lendemain.year - effet.year) * 12 + lendemain.month - effet.month
    for mois in (ecart, ecart - 1):
        if mois > 0 and (effet + relativedelta(months=mois) == lendemain
                         or effet - timedelta(days=1) + relativedelta(months=mois) == expiration):
            return mois
    return 0


def _sur_l_annee_civile(base):
    """Polices de groupe arrêtées au 31 décembre, à prime entière même la première année, incomplète (IA, Santé, Vie, RC chef de famille
    liée à une police Santé) : leur renouvellement couvre l'année civile."""
    return ((base["dateexpiration"].month, base["dateexpiration"].day) == (12, 31)
            and (base["idproduit"] in (ID_PRODUIT_IA, ID_PRODUIT_SANTE, ID_PRODUIT_VIE)
                 or (base["idproduit"] == ID_PRODUIT_RC and bool(base["policeconnexe"]))))


def _periode(cursor, base, date_effet=None, date_expiration=None):
    """Nouvelle période : lendemain de l'échéance, ou date d'effet choisie, et même durée que la période qui s'achève. Le code de durée
    n'est pas lu (voyage annuel codé « mensuel ») et fn_get_nouvelle_periode_couverture n'est plus appelée : elle rendait un semestre
    du 01/01 au 30/06 jusqu'au 30/12, un jour trop court."""
    effet = _date(date_effet) or base["dateexpiration"] + timedelta(days=1)
    if date_effet and date_expiration:
        return effet, _date(date_expiration)
    mois = _mois_entiers(base["dateeffet"], base["dateexpiration"])
    if mois not in MOIS_STANDARD and _sur_l_annee_civile(base):
        return effet, date(effet.year, 12, 31)
    duree = relativedelta(months=mois) if mois else relativedelta(base["dateexpiration"] + timedelta(days=1), base["dateeffet"])
    return effet, effet + duree - timedelta(days=1)


def _devis_familles(cursor, base):
    """Devis dont les familles sont reconduites (sp_avenant_creation_devis_initial v7) : dernier contrat émis de la période
    qui en porte (affaire nouvelle ou renouvellement, puis avenants de modification : changement de formule, incorporation)."""
    cursor.execute(
        """SELECT c.iddevis FROM stdcontrat c JOIN stdavenant a ON a.idavenant = c.idavenant
           WHERE c.numeropolice = %s AND a.codeavenant IN ('AFN', 'REN', 'RPP', 'TRP', 'MOD')
             AND COALESCE(c.idcontratannulation, 0) = 0 AND c.dateeffet >= %s
             AND EXISTS (SELECT 1 FROM stdadherent ad WHERE ad.iddevis = c.iddevis)
           ORDER BY c.idcontrat DESC LIMIT 1""",
        [base["numeropolice"], base["dateeffet"]],
    )
    ligne = cursor.fetchone()
    return ligne[0] if ligne else base["iddevis"]


def _familles_sante(cursor, iddevis, date_effet):
    """Familles Santé d'un devis reconduites au renouvellement (même filtre que sp_avenant_creation_devis_initial v5 :
    adhérents actifs, non sortis avant la nouvelle date d'effet), dans l'ordre de leur recopie."""
    return _lignes(cursor, """
        SELECT a.idadherent, TRIM(COALESCE(a.nom, '') || ' ' || COALESCE(a.prenom, '')) AS assure,
               a.datenaissance::date AS datenaissance, a.dateadhesion::date AS dateadhesion,
               COALESCE(NULLIF(TRIM(a.matricule), ''), '') AS matricule, f.nom_filiale,
               (SELECT COUNT(*) FROM stdaffilie x WHERE x.idadherent = a.idadherent AND COALESCE(x.actif, TRUE)
                  AND (x.datesortie IS NULL OR x.datesortie > %s)) AS personnes
        FROM stdadherent a LEFT JOIN stdfiliale f ON f.idfiliale = a.idfiliale
        WHERE a.iddevis = %s AND COALESCE(a.actif, TRUE) AND (a.datesortie IS NULL OR a.datesortie > %s)
        ORDER BY a.idadherent
    """, [date_effet, iddevis, date_effet])


def _objets(cursor, base, date_effet):
    """Objets assurés de la période (véhicules, assurés) avec, en Automobile, la valeur vénale du tableau."""
    if base["idproduit"] == ID_PRODUIT_SANTE:
        familles = _familles_sante(cursor, _devis_familles(cursor, base), date_effet)
        if familles:
            return [{
                "Matricule": f"{PREFIXE_FAMILLE}{f['idadherent']}", "Famille": True, "NumeroAdherent": f["matricule"],
                "Assure": f["assure"], "DateNaissance": _iso(f["datenaissance"]), "Personnes": f["personnes"],
                "Categorie": f["nom_filiale"] or "", "Avenant": base["codeavenant"], "Depuis": _iso(f["dateadhesion"]),
            } for f in familles]
    lignes = _lignes(cursor, """
        SELECT L.matricule, L.idcontrat, L.idcontratdetail, a.codeavenant, c.dateeffet::date AS depuis,
               cd.idtarif, t.codecategorie, t.libelle AS categorie, cd.idoffre, o.libelleoffre AS offre,
               cd.idmarque, m.libellemarque AS marque, cd.modelevehicule, cd.idgenrevehicule, g.libellegenre AS genre,
               cd.idtypevehicule, cd.idcarrosserie, cd.chargeutile, cd.nombreplace, cd.puissancefiscale,
               cd.datemec::date AS datemec, cd.valeurneuve, cd.valeurvenale, cd.primenette, cd.idassure,
               TRIM(COALESCE(cl.nom, '') || ' ' || COALESCE(cl.prenoms, '')) AS assure, cl.datenaissance::date AS datenaissance
        FROM fn_liste_objets_assures(%s) AS L
        JOIN stdcontratdetail AS cd ON cd.idcontratdetail = L.idcontratdetail
        JOIN stdcontrat AS c ON c.idcontrat = L.idcontrat
        JOIN stdavenant AS a ON a.idavenant = c.idavenant
        LEFT JOIN stdtarif AS t ON t.idtarif = cd.idtarif
        LEFT JOIN stdoffre AS o ON o.idoffre = cd.idoffre
        LEFT JOIN stdmarque AS m ON m.idmarque = cd.idmarque
        LEFT JOIN stdgenrevehicule AS g ON g.idgenre = cd.idgenrevehicule
        -- Assuré : en IA le matricule est le numéro du client assuré (sur 20 chiffres)
        LEFT JOIN stdclient AS cl ON cl.idclient = CASE WHEN c.idproduit = 2 AND L.matricule ~ '^0*[0-9]{1,18}$' THEN LTRIM(L.matricule, '0')::bigint
                                                        ELSE cd.idassure END
    """, [base["numeropolice"]])
    objets = []
    for l in lignes:
        objet = {
            "Matricule": l["matricule"], "Avenant": l["codeavenant"], "Depuis": _iso(l["depuis"]),
            "Categorie": f"{l['codecategorie'] or ''} {l['categorie'] or ''}".strip(), "Offre": l["offre"],
            "PrimeNette": float(l["primenette"] or 0),
        }
        if base["idproduit"] == 1:
            cursor.execute(
                "SELECT classe, age_mois, taux, valeur_venale, explication FROM fn_lephare_depreciation(%s, %s, %s, %s, %s, %s, %s, %s)",
                [l["idgenrevehicule"], l["idtypevehicule"], l["idcarrosserie"], l["codecategorie"], l["chargeutile"] or 0,
                 l["valeurneuve"] or 0, l["datemec"], date_effet],
            )
            dv = cursor.fetchone()
            objet.update({
                "Marque": l["marque"], "Modele": l["modelevehicule"], "Genre": l["genre"], "Places": l["nombreplace"],
                "DateMec": _iso(l["datemec"]), "ValeurNeuve": float(l["valeurneuve"] or 0),
                "ValeurVenaleContrat": float(l["valeurvenale"] or 0),
                "ValeurVenaleTableau": None if dv[3] is None else float(dv[3]),
                "Explication": dv[4], "AgeMois": dv[1], "IdOffre": l["idoffre"], "CodeCategorie": l["codecategorie"],
            })
        else:
            objet.update({"Assure": l["assure"], "DateNaissance": _iso(l["datenaissance"]), "IdContratDetail": l["idcontratdetail"]})
        objets.append(objet)
    return objets


def valeurs_venales(objets, saisies):
    """Valeur vénale des véhicules renouvelés : celle du tableau de dépréciation d'office, la saisie seulement pour un véhicule que le
    tableau ne couvre pas (valeur neuve, mise en circulation ou ligne du tableau manquante). Sans saisie, celle du contrat reste."""
    retenues = {}
    for matricule, objet in objets.items():
        cle = str(matricule).strip()
        valeur = objet["ValeurVenaleTableau"] if objet["ValeurVenaleTableau"] is not None else saisies.get(cle)
        if valeur is None:
            continue
        try:
            montant = round(float(str(valeur).replace(" ", "").replace(",", ".")))
        except ValueError as erreur:
            raise ErreurRenouvellement(f"Valeur vénale illisible pour {cle}.") from erreur
        if montant < 0:
            raise ErreurRenouvellement(f"Valeur vénale négative pour {cle}.")
        retenues[cle] = montant
    return retenues


def _retraits(cursor, base):
    return [
        {"Matricule": l["matricule"], "Avenant": l["codeavenant"], "Date": _iso(l["dateeffet"])}
        for l in _lignes(cursor, """
            SELECT DISTINCT TRIM(cd.matricule) AS matricule, a.codeavenant, c.dateeffet::date AS dateeffet
            FROM stdcontratdetail cd JOIN stdcontrat c ON c.idcontrat = cd.idcontrat JOIN stdavenant a ON a.idavenant = c.idavenant
            WHERE c.numeropolice = %s AND a.codeavenant IN ('RET', 'ANL', 'ANP') AND c.dateeffet >= %s
            ORDER BY 3 DESC
        """, [base["numeropolice"], base["dateeffet"]])
    ]


def _devis_en_cours(cursor, base):
    """Devis REN non confirmés de la période, puis, pour une IA d'Oreole Santé, son devis dans un renouvellement du package en cours ;
    PackageOreole : devis Santé de ce package (0 hors package)."""
    encours = _lignes(cursor, """
        SELECT d.iddevis AS "IdDevis", d.numerodevis AS "NumeroDevis", d.dateeffet::date AS "DateEffet", d.primettc AS "PrimeTtc",
               COALESCE((SELECT p.iddevis_sante FROM lephare_oreole_package p WHERE p.iddevis_ia = d.iddevis LIMIT 1), 0) AS "PackageOreole"
        FROM stddevis d JOIN stdavenant a ON a.idavenant = d.idavenant
        WHERE a.codeavenant = 'REN' AND NOT COALESCE(d.confirme, FALSE) AND NOT COALESCE(d.archive, FALSE) AND d.idoldhist = %s
        ORDER BY d.iddevis DESC
    """, [base["iddevis"]])
    if base["idproduit"] == ID_PRODUIT_IA:
        # Package Oreole Santé de la police Santé en cours de renouvellement, IA cochée (son devis peut être une affaire nouvelle)
        vus = {d["IdDevis"] for d in encours}
        encours += [d for d in _lignes(cursor, """
            SELECT i.iddevis AS "IdDevis", i.numerodevis AS "NumeroDevis", i.dateeffet::date AS "DateEffet", i.primettc AS "PrimeTtc",
                   p.iddevis_sante AS "PackageOreole"
            FROM stdcontrat ci
            JOIN stdcontrat cs ON cs.idproduit = %s AND TRIM(cs.numeropolice) = TRIM(COALESCE(ci.numeropoliceconnexe, ''))
            JOIN lephare_oreole_package p ON p.acte = 'REN' AND p.idcontratbase = cs.idcontrat
            JOIN stddevis s ON s.iddevis = p.iddevis_sante AND NOT COALESCE(s.confirme, FALSE) AND NOT COALESCE(s.archive, FALSE)
            JOIN stddevis i ON i.iddevis = p.iddevis_ia AND NOT COALESCE(i.confirme, FALSE) AND NOT COALESCE(i.archive, FALSE)
            WHERE ci.idcontrat = %s
            ORDER BY i.iddevis DESC
        """, [ID_PRODUIT_SANTE, base["idcontrat"]]) if d["IdDevis"] not in vus]
    return encours


def _finaliser(cursor, id_devis):
    """Primes de l'en-tête calculées par la base depuis les lignes, comme à l'enregistrement de l'écran (sp_finalisation_devis)."""
    cursor.execute("SELECT idclient, COALESCE(idassure, idclient), COALESCE(flotte, FALSE) FROM stddevis WHERE iddevis = %s", [id_devis])
    id_client, id_assure, flotte = cursor.fetchone()
    cursor.execute("CALL sp_finalisation_devis(%s, %s, %s, %s, %s)", [id_devis, id_client, id_assure, flotte, ""])
    cursor.fetchone()


def _etat_mensuel(cursor, base):
    """Retraite complémentaire (Vie, état mensuel des cotisations) : le mois suivant se crée dans l'écran Vie avec le fichier du
    souscripteur, pas en recopiant le total du mois précédent (production/vie_retraite.py). None pour les autres polices."""
    if base["idproduit"] != 10:
        return None
    from .vie_retraite import etat_mensuel_de_police

    return etat_mensuel_de_police(cursor, base)


def _reconduire_montants_ia(cursor, base, id_devis):
    from .ia_montants_imposes import OFFRES_HORS_MONTANTS_GARDES, appliquer, enregistrer, montants_du_contrat

    objets = [{"Matricule": l["matricule"], "IdContrat": l["idcontrat"]} for l in _lignes(cursor, "SELECT matricule, idcontrat FROM fn_liste_objets_assures(%s)",
                                                                                         [base["numeropolice"]])]
    montants = montants_du_contrat(cursor, objets)
    # Capitaux lus là où l'écran les lit (fn_assure_ia_info : valeur vénale = décès, valeur à neuf = infirmité). Le capital des garanties 19 et 17
    # vaut 0 pour les tarifs CGA : l'enregistrement de l'écran y voyait des capitaux changés et effaçait les montants reconduits (devis à l'accessoire seul)
    lignes = _lignes(cursor, """
        SELECT TRIM(dd.matricule) AS matricule, dd.idoffre,
               COALESCE(NULLIF(dd.valeurvenale, 0),
                        (SELECT g.capital FROM stddevisdetgarantie g WHERE g.iddevisdet = dd.iddevisdetail AND g.idgarantie = 19 LIMIT 1)) AS deces,
               COALESCE(NULLIF(dd.valeurneuve, 0),
                        (SELECT g.capital FROM stddevisdetgarantie g WHERE g.iddevisdet = dd.iddevisdetail AND g.idgarantie = 17 LIMIT 1)) AS infirmite
        FROM stddevisdetail dd WHERE dd.iddevis = %s""", [id_devis])
    a_garder = [{"Matricule": l["matricule"], "PrimeNette": montants[l["matricule"]][0], "Accessoire": montants[l["matricule"]][1],
                 "PrimeTtc": montants[l["matricule"]][2], "CapitalDeces": l["deces"], "CapitalInfirmite": l["infirmite"], "IdOffre": l["idoffre"]}
                for l in lignes if l["matricule"] in montants and l["idoffre"] not in OFFRES_HORS_MONTANTS_GARDES]
    # Montants non gardés (IA MINENE, tarifée sur les adhérents de la police Santé ; base sans la migration 0214) : primes calculées
    # aussitôt depuis les lignes recopiées, comme à l'enregistrement de l'écran. Avant, l'en-tête restait à 0 F et une confirmation
    # directe depuis le registre aurait donné un contrat et une quittance à 0 F
    if not a_garder or not enregistrer(cursor, id_devis, a_garder, "RENOUVELLEMENT"):
        from .minene_package import tarifer_ia_seule

        if not tarifer_ia_seule(cursor, id_devis):
            _finaliser(cursor, id_devis)
        return
    _finaliser(cursor, id_devis)
    appliquer(cursor, id_devis)


@api_view(["GET", "POST"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
def renouvellement(request, pk):
    try:
        with connection.cursor() as curseur_oreole:
            curseur_oreole.execute(
                """SELECT c.idproduit FROM stdcontrat c JOIN lephare_oreole_package p ON c.iddevis IN (p.iddevis_sante, p.iddevis_ia, p.iddevis_afa)
                   WHERE c.idcontrat = %s LIMIT 1""", [pk])
            lien = curseur_oreole.fetchone()
            # L'IA d'un package se renouvelle seule depuis sa fiche, sans la Santé ni l'AFA (règle de l'utilisateur du 2026-12-09)
            if lien and lien[0] != ID_PRODUIT_IA:
                raise ErreurRenouvellement("Police Oreole Santé : le renouvellement des polices liées se fait depuis le bloc Oreole Santé de la fiche du contrat.")
            # Transport : la règle vaut pour toute la police (contrat GUCE « émission de certificat » sans affaire nouvelle à renouveler)
            curseur_oreole.execute("SELECT idproduit FROM stdcontrat WHERE idcontrat = %s", [pk])
            produit = curseur_oreole.fetchone()
            if produit and produit[0] == ID_PRODUIT_TRANSPORT and not se_renouvelle(curseur_oreole, pk):
                raise ErreurRenouvellement(message_non_renouvelable(ID_PRODUIT_TRANSPORT))
        if request.method == "GET":
            with connection.cursor() as cursor:
                base = au_nom_actuel(cursor, _contrat_base(cursor, pk))
                _verifier_renouvelable(cursor, base)
                effet, expiration = _periode(cursor, base, request.query_params.get("date_effet"), request.query_params.get("date_expiration"))
                encours = _devis_en_cours(cursor, base)
                for d in encours:
                    d["DateEffet"], d["PrimeTtc"] = _iso(d["DateEffet"]), float(d["PrimeTtc"] or 0)
                objets, import_assures = _objets(cursor, base, effet), False
                if base["idproduit"] == ID_PRODUIT_IA:
                    from .anti_doublons.appariement import personnes_du_contrat
                    from .renouvellement_ia import import_possible, marquer_doublons

                    assures = personnes_du_contrat(cursor, [o["IdContratDetail"] for o in objets])
                    import_assures = import_possible(base, assures) and a_le_droit(request.user, "imports.excel")
                    marquer_doublons(assures, objets)
                return Response({
                    "Contrat": {
                        "IdContrat": base["idcontrat"], "IdDevis": base["iddevis"], "NumeroPolice": base["numeropolice"],
                        "IdProduit": base["idproduit"], "Produit": base["produit"], "Compagnie": base["compagnie"],
                        "Client": base["client"], "Flotte": bool(base["flotte"]), "DateEffet": _iso(base["dateeffet"]),
                        "DateExpiration": _iso(base["dateexpiration"]), "PrimeTtc": float(base["primettc"] or 0),
                        "Avenant": base["codeavenant"], "Module": MODULES.get(base["idproduit"]),
                        "IdCompagnie": base["idcompagnie"],
                    },
                    # Compagnies possibles pour la nouvelle période (changement d'assureur : nouvelle police à la confirmation)
                    "Compagnies": compagnies_possibles(cursor, base["idintermediaire"]),
                    "Periode": {"DateEffet": _iso(effet), "DateExpiration": _iso(expiration)},
                    "Objets": objets,
                    "Retraits": _retraits(cursor, base),
                    # Individuelle Accidents de groupe : liste Excel des assurés de la nouvelle période
                    "ImportAssures": import_assures,
                    "DevisEnCours": encours,
                    "EtatMensuel": _etat_mensuel(cursor, base),
                })

        donnees, fichier = request.data, request.FILES.get("FichierExcel")
        if fichier:
            from .renouvellement_ia import fichier_temporaire

            if not a_le_droit(request.user, "imports.excel"):
                raise ErreurRenouvellement("Votre rôle ne permet pas d'importer un fichier Excel.")
            try:
                donnees = json.loads(donnees.get("Donnees") or "{}")
            except ValueError as erreur:
                raise ErreurRenouvellement("Préparation du renouvellement illisible.") from erreur
        exclure = {str(m).strip() for m in (donnees.get("Exclure") or []) if str(m).strip()}
        valeurs = {str(k).strip(): v for k, v in (donnees.get("ValeursVenales") or {}).items()}
        bilan_import = None
        with fichier_temporaire(fichier) if fichier else nullcontext() as chemin, transaction.atomic(), connection.cursor() as cursor:
            base = _contrat_base(cursor, pk)
            _verifier_renouvelable(cursor, base)
            etat = _etat_mensuel(cursor, base)
            if etat:
                from .vie_retraite import message_renouvellement

                raise ErreurRenouvellement(message_renouvellement(etat))
            # IA déjà renouvelée avec son package Oreole Santé (devis en cours) : pas de second devis pour la même période
            avec_package = next((d for d in _devis_en_cours(cursor, base) if d["PackageOreole"]), None)
            if avec_package:
                raise ErreurRenouvellement(
                    f"Le renouvellement de cette IA est déjà préparé avec le devis Oreole Santé de la police (devis IA n° {avec_package['NumeroDevis']}) : "
                    "poursuivez-le depuis ce devis, ou décochez-y l'IA pour la renouveler seule.")
            effet, expiration = _periode(cursor, base, donnees.get("DateEffet"), donnees.get("DateExpiration"))
            if effet <= base["dateexpiration"]:
                raise ErreurRenouvellement("La nouvelle période doit commencer après l'échéance du contrat.")
            if expiration < effet:
                raise ErreurRenouvellement("La date d'expiration doit suivre la date d'effet.")
            # Changement de compagnie : une compagnie où le cabinet a un code (la nouvelle police y sera numérotée)
            try:
                id_compagnie = int(donnees.get("IdCompagnie") or 0) or base["idcompagnie"]
            except (TypeError, ValueError) as erreur:
                raise ErreurRenouvellement("Compagnie illisible.") from erreur
            changement = id_compagnie != base["idcompagnie"]
            if changement and id_compagnie not in {c["IdCompagnie"] for c in compagnies_possibles(cursor, base["idintermediaire"])}:
                raise ErreurRenouvellement("Cette compagnie n'est pas proposée : le cabinet n'y a pas de code pour numéroter la police.")
            objets = {o["Matricule"]: o for o in _objets(cursor, base, effet)}
            if fichier:
                from .anti_doublons.appariement import personnes_du_contrat
                from .renouvellement_ia import import_possible

                assures = personnes_du_contrat(cursor, [o["IdContratDetail"] for o in objets.values()]) if base["idproduit"] == ID_PRODUIT_IA else []
                if not import_possible(base, assures):
                    raise ErreurRenouvellement("Cette police ne se renouvelle pas avec une liste d'assurés.")
            # Liste Excel : elle peut remplacer tous les assurés
            tous_retires = bool(objets) and exclure >= set(objets)
            if tous_retires and not fichier:
                raise ErreurRenouvellement("Tous les objets assurés sont retirés : rien à renouveler.")
            cursor.execute("SELECT idavenant FROM stdavenant WHERE codeavenant = 'REN'")
            id_avenant = cursor.fetchone()[0]
            cursor.execute(
                "CALL sp_avenant_initiation(%s, %s, %s, %s, %s, %s, '', 0, '')",
                [request.user.id, base["idcontrat"], id_avenant, date.today(), effet, expiration],
            )
            id_devis, message = cursor.fetchone()
            if not id_devis:
                raise ErreurRenouvellement(message or "Devis de renouvellement refusé par la base.")
            reporter_nouveau_nom(cursor, base, id_devis)
            if changement:
                passer_a_la_compagnie(cursor, id_devis, id_compagnie)
            # Santé MINENE : formules choisies à la main reconduites (pas les primes imposées, comme en Automobile), familles
            # recopiées dans l'ordre ; une famille retirée ci-dessous emporte la sienne
            if base["idproduit"] == ID_PRODUIT_SANTE:
                anciennes_familles = [f["idadherent"] for f in _familles_sante(cursor, _devis_familles(cursor, base), effet)]
                cursor.execute("SELECT idadherent FROM stdadherent WHERE iddevis = %s ORDER BY idadherent", [id_devis])
                nouvelles_familles = [l[0] for l in cursor.fetchall()]
                if anciennes_familles and len(anciennes_familles) == len(nouvelles_familles):
                    reporter_reglages(cursor, dict(zip(anciennes_familles, nouvelles_familles)), id_devis, avec_primes=False)
            # Objets retirés à la préparation : ôtés du devis de renouvellement (encore jamais tarifé)
            retires = []
            # Santé : familles décochées retirées (adhérent et affiliés) ; les familles sont recopiées dans l'ordre
            familles_exclues = {m for m in exclure if m.startswith(PREFIXE_FAMILLE)}
            if base["idproduit"] == ID_PRODUIT_SANTE and familles_exclues:
                anciennes = [f["idadherent"] for f in _familles_sante(cursor, _devis_familles(cursor, base), effet)]
                cursor.execute("SELECT idadherent FROM stdadherent WHERE iddevis = %s ORDER BY idadherent", [id_devis])
                nouvelles = [l[0] for l in cursor.fetchall()]
                if len(anciennes) != len(nouvelles):
                    raise ErreurRenouvellement("Familles du devis de renouvellement différentes de celles du contrat : retrait impossible.")
                correspondance = dict(zip(anciennes, nouvelles))
                for cle in sorted(familles_exclues):
                    try:
                        nouvelle = correspondance[int(cle[len(PREFIXE_FAMILLE):])]
                    except (KeyError, ValueError) as erreur:
                        raise ErreurRenouvellement(f"Famille inconnue : {cle}.") from erreur
                    cursor.execute("DELETE FROM stdaffilie WHERE idadherent = %s", [nouvelle])
                    cursor.execute("DELETE FROM stdadherent WHERE idadherent = %s", [nouvelle])
                    retires.append(cle)
                exclure = exclure - familles_exclues
            for matricule in exclure:
                cursor.execute(
                    "SELECT iddevisdetail FROM stddevisdetail WHERE iddevis = %s AND TRIM(matricule) = %s", [id_devis, matricule]
                )
                for (id_detail,) in cursor.fetchall():
                    for table, colonne in (("stddevisdetgarantie", "iddevisdet"), ("stdcomplementdevisdetailauto", "iddevisdetail"),
                                           ("stdcomplementdevisdetailvoyage", "iddevisdetail"), ("stdcomplementdevisdetaildommage", "iddevisdetail"),
                                           ("stdcomplementdevisdetailsante", "iddevisdetail"), ("stdcomplementdevisdetailrc", "iddevisdetail")):
                        cursor.execute(f"DELETE FROM {table} WHERE {colonne} = %s", [id_detail])
                    cursor.execute("DELETE FROM stddevisdetail WHERE iddevisdetail = %s", [id_detail])
                    retires.append(matricule)
            for matricule, montant in (valeurs_venales(objets, valeurs) if base["idproduit"] == 1 else {}).items():
                cursor.execute(
                    "UPDATE stddevisdetail SET valeurvenale = %s WHERE iddevis = %s AND TRIM(matricule) = %s",
                    [montant, id_devis, matricule],
                )
            # Santé MINENE : sp_creation_devis_sante applique au renouvellement le taux d'ajustement de l'an dernier à la
            # prime de base, puis le taux saisi ; le taux recopié du contrat est remis à 0 pour ne pas l'appliquer deux
            # fois (0 : même tarif que l'an dernier, le producteur saisit l'ajustement de l'année selon le S/P)
            if base["idproduit"] == ID_PRODUIT_SANTE:
                cursor.execute(
                    """
                    UPDATE stdcomplementdevisdetailsante AS cs SET tauxreductioncommerciale = 0
                    FROM stddevisdetail AS dd
                    WHERE dd.iddevisdetail = cs.iddevisdetail AND dd.iddevis = %s AND fn_offre_automatisee_minene_sante(dd.idoffre)
                    """,
                    [id_devis],
                )
            # Automobile : le devis de renouvellement est retarifé au barème (âge, valeurs vénales) ; les primes
            # imposées du contrat ne sont pas reconduites (le producteur peut en imposer de nouvelles)
            if base["idproduit"] == 1:
                cursor.execute("UPDATE stddevis SET primeimposee = FALSE WHERE iddevis = %s", [id_devis])
                cursor.execute("UPDATE stddevisdetail SET primeimposee = FALSE WHERE iddevis = %s", [id_devis])
            # Police connexe (IA et RC MINENE : police Santé liée) reprise du contrat : sp_avenant_initiation ne la recopie pas, et sans elle
            # le recalcul d'une IA MINENE est refusé (« Le numéro de police MINENE n'a pas été renseigné »)
            cursor.execute(
                """UPDATE stddevis d SET numeropoliceconnexe = c.numeropoliceconnexe FROM stdcontrat c
                   WHERE d.iddevis = %s AND c.idcontrat = %s AND COALESCE(TRIM(d.numeropoliceconnexe), '') = ''
                     AND COALESCE(TRIM(c.numeropoliceconnexe), '') <> ''""",
                [id_devis, base["idcontrat"]],
            )
            # Individuelle Accidents : chaque assuré garde ses montants du contrat renouvelé (ceux du fichier importé s'ils sont connus),
            # sans nouveau calcul au tarif ; une ligne dont les capitaux ou l'offre changent repart au tarif (production/ia_montants_imposes.py)
            # (autre compagnie : pas de montants imposés de l'ancienne, primes recalculées depuis les lignes puis à l'écran)
            if base["idproduit"] == ID_PRODUIT_IA:
                if not tous_retires:
                    if changement:
                        _finaliser(cursor, id_devis)
                    else:
                        _reconduire_montants_ia(cursor, base, id_devis)
                # Liste Excel de la nouvelle période : un assuré du contrat garde sa ligne, aux capitaux et primes du fichier
                if fichier:
                    from .renouvellement_ia import importer_dans_le_devis

                    bilan_import = importer_dans_le_devis(cursor, assures, id_devis, chemin, request.user.id)
            # RC chef de famille MINENE : renouvelée seule, sans la Santé ni l'IA (règle du 2026-12-09) ; le devis sortait à 0 F, il est
            # tarifé sur les adhérents de la police Santé. Échec : devis gardé, tarifé de nouveau à la confirmation (message rendu)
            if base["idproduit"] == ID_PRODUIT_RC:
                from .minene_package import ErreurMinene, tarifer_rc_seule

                try:
                    with transaction.atomic():
                        tarifer_rc_seule(cursor, id_devis, request.user.id)
                except ErreurMinene as erreur:
                    message = " ".join(filter(None, [message, f"{erreur} Le devis sera tarifé de nouveau à sa confirmation."]))
            cursor.execute("SELECT d.numerodevis, TRIM(co.raisonsociale) FROM stddevis d LEFT JOIN stdcompagnie co ON co.idcompagnie = d.idcompagnie "
                           "WHERE d.iddevis = %s", [id_devis])
            numero, compagnie = cursor.fetchone()
        return Response({
            "IdDevis": id_devis, "NumeroDevis": numero, "Module": MODULES.get(base["idproduit"]),
            "ChangementCompagnie": changement, "Compagnie": compagnie,
            "Retires": sorted(set(retires)), "Message": message,
            "DateEffet": _iso(effet), "DateExpiration": _iso(expiration), "Import": bilan_import,
        }, status=status.HTTP_201_CREATED)
    except ErreurRenouvellement as erreur:
        return Response({"error": str(erreur)}, status=status.HTTP_400_BAD_REQUEST)
    except DatabaseError as erreur:
        # Message de la procédure (« Cet avenant a été déjà renouvellé »…), sans la trace PL/pgSQL
        return Response({"error": str(erreur).splitlines()[0].split(" : ")[0][:300]}, status=status.HTTP_400_BAD_REQUEST)
