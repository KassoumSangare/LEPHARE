"""
Accessoires (coûts de police) : service unique de calcul (demande du 2026-12-16, nouveau barème NSIA).

Les montants sont en base, jamais dans le code :
- barème daté d'une compagnie (lephare_accessoire_bareme, lephare_accessoire_regle ; Administration > Accessoires > Barèmes
  datés) : il s'applique aux affaires et avenants qui prennent effet à partir de sa date d'effet, jusqu'au barème suivant ;
- à défaut, ancien barème (stdaccessoire et réglages IA), sans changement : autres compagnies, affaires antérieures, Santé,
  offres exclues (MINENE) ;
- engins à 2 ou 3 roues (offre d'un tarif de catégorie 205) : accessoire par engin (fn_get_accessoire_moto, réglage
  « Accessoire par engin » des montants du moteur, 1 000 F comme au manuel NSIA), quelle que soit la date, comme à
  l'enregistrement du devis (sp_finalisation_devis).

Le calcul est celui des fonctions PostgreSQL de production 0258 (fn_get_accessoire_police, fn_lephare_accessoire_regle), que
lisent aussi la tarification et la finalisation des devis : écran, devis, contrat et quittance donnent le même montant. Ce
module en donne en plus le détail (branche, tranche, formule) montré avant validation.

Ce qui est émis n'est jamais recalculé : à l'émission, le barème appliqué est figé dans lephare_quittance_bareme.

POST /api/accessoires/calcul/ {IdCompagnie, IdProduit, IdOffre, PrimeNette, DateEffet, DateExpiration, Vehicules, Cas,
Unites} : montant et détail, rien n'est écrit.
"""

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from django.db import connection
from rest_framework import permissions, status
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.response import Response

from .renouvellement import AUTHENTIFICATION, _date

AUTO_MONO, AUTO_FLOTTE, RISQUES_DIVERS = "AUTO_MONO", "AUTO_FLOTTE", "RISQUES_DIVERS"
TRANSPORT_AERIEN, TRANSPORT_MARITIME, TRANSPORT_TERRESTRE, TRANSPORT_CORPS_RC = (
    "TRANSPORT_AERIEN", "TRANSPORT_MARITIME", "TRANSPORT_TERRESTRE", "TRANSPORT_CORPS_RC")
AVENANT = "AVENANT_"
ID_PRODUIT_AUTO = 1
CATEGORIE_ENGINS = "205"
# Transport hors GUCE : ligne du barème selon le mode (ferroviaire et fluvial : non prévus par NSIA, réglages transport.cout_*)
CAS_TRANSPORT = {"AERIEN": TRANSPORT_AERIEN, "MARITIME": TRANSPORT_MARITIME, "TERRESTRE": TRANSPORT_TERRESTRE}
UNITES = {AUTO_FLOTTE: ("véhicule", "véhicules"), TRANSPORT_TERRESTRE: ("camion", "camions"), "AVENANT_INC": ("véhicule", "véhicules")}
ZERO = Decimal("0")


def _d(valeur):
    return valeur if isinstance(valeur, Decimal) else Decimal(str(valeur or 0))


def _franc(valeur):
    return _d(valeur).quantize(Decimal("1"), rounding=ROUND_HALF_UP)


def _f(montant):
    return f"{_franc(montant):,}".replace(",", " ") + " F"


def _taux(taux):
    return f"{_d(taux).normalize():f}".replace(".", ",") + " %"


def disponible(cursor):
    """Barèmes datés installés (production 0258) ; sinon l'ancien barème seul."""
    cursor.execute("SELECT to_regproc('public.fn_get_accessoire_police') IS NOT NULL AND to_regclass('public.lephare_accessoire_regle') IS NOT NULL")
    return bool(cursor.fetchone()[0])


def cas_du_produit(produit, vehicules=1):
    """Ligne du barème d'une affaire (même règle que fn_lephare_accessoire_cas), None : branche sans barème daté."""
    if produit == ID_PRODUIT_AUTO:
        return AUTO_FLOTTE if (vehicules or 1) >= 2 else AUTO_MONO
    return RISQUES_DIVERS if produit in (4, 7, 8, 9) else None


def formule(regle, prime, unites):
    """Formule d'une ligne de barème en clair : « 8 000 F + 2 000 F x 8 véhicules » ; un montant fixe n'a que son montant."""
    termes = []
    if _d(regle["taux"]):
        termes.append(f"{_taux(regle['taux'])} de {_f(prime)}")
    if _d(regle["montant"]):
        termes.append(_f(regle["montant"]))
    if _d(regle["montantunite"]):
        nombre = max(int(unites or 1) - int(regle["unitescomprises"] or 0), 0)
        singulier, pluriel = UNITES.get(regle["cas"], ("unité", "unités"))
        if nombre or not termes:
            supplement = f" au-delà de {regle['unitescomprises']}" if regle["unitescomprises"] else ""
            termes.append(f"{_f(regle['montantunite'])} x {nombre} {singulier if nombre <= 1 else pluriel}{supplement}")
    texte = " + ".join(termes) or _f(0)
    return texte + (f", minimum {_f(regle['minimum'])}" if _d(regle["minimum"]) else "")


def tranche(regle, plafond_precedent):
    """« Plus de 250 000 F à 500 000 F » ; vide pour une ligne sans tranche de prime."""
    if regle["primemax"] is None:
        return f"Plus de {_f(plafond_precedent)}" if plafond_precedent is not None else ""
    return f"Plus de {_f(plafond_precedent)} à {_f(regle['primemax'])}" if plafond_precedent is not None else f"Jusqu'à {_f(regle['primemax'])}"


def _duree_texte(regle):
    mini, maxi = regle["dureemin"], regle["dureemax"]
    if mini is None and maxi is None:
        return ""
    return f"{maxi} mois" if mini == maxi else (f"{mini} à {maxi} mois" if mini and maxi else (f"Jusqu'à {maxi} mois" if maxi else f"Dès {mini} mois"))


def calculer_cas(cursor, compagnie, cas, prime, date_effet, duree=None, unites=1, offre=None):
    """
    Accessoire d'une ligne du barème daté, avec son détail ; None si la compagnie n'a pas de barème daté à cette date (ou pas de
    ligne pour ce cas) : l'ancien calcul s'applique.
    """
    date_effet = _date(date_effet)
    if not cas or not date_effet or not disponible(cursor):
        return None
    cursor.execute(
        """SELECT x.accessoire, b.id, b.libelle, b.dateeffet, r.cas, r.montant, r.taux, r.montantunite,
                  r.unitescomprises, r.minimum, r.primemax, r.dureemin, r.dureemax,
                  (SELECT MAX(p.primemax) FROM lephare_accessoire_regle p
                   WHERE p.idbareme = r.idbareme AND p.cas = r.cas AND p.dureemin IS NOT DISTINCT FROM r.dureemin
                     AND p.dureemax IS NOT DISTINCT FROM r.dureemax AND (r.primemax IS NULL OR p.primemax < r.primemax)) AS precedent
           FROM fn_lephare_accessoire_regle(%s, %s, %s::numeric, %s::date, %s::integer, %s::integer, %s::integer) x
           JOIN lephare_accessoire_bareme b ON b.id = x.idbareme JOIN lephare_accessoire_regle r ON r.id = x.idregle""",
        [compagnie, cas, _d(prime), date_effet, duree, unites or 1, offre or None])
    ligne = cursor.fetchone()
    if not ligne:
        return None
    regle = dict(zip([c[0] for c in cursor.description], ligne))
    from configuration_api.models import RegleAccessoire

    return {
        "Total": _franc(regle["accessoire"]), "Cas": cas, "Branche": dict(RegleAccessoire.CAS).get(cas, cas),
        "Tranche": tranche(regle, regle["precedent"]), "Duree": _duree_texte(regle), "Formule": formule(regle, _d(prime), unites),
        "IdBareme": regle["id"], "Bareme": regle["libelle"], "DateEffetBareme": regle["dateeffet"],
    }


def duree_mois(cursor, date_effet, date_expiration):
    """Durée en mois, un mois entamé compté entier ; None si une date manque."""
    if not date_effet or not date_expiration or not disponible(cursor):
        return None
    cursor.execute("SELECT fn_lephare_duree_mois(%s::date, %s::date)", [date_effet, date_expiration])
    return cursor.fetchone()[0]


def part_cabinet(cursor, compagnie):
    """Part du cabinet (%) dans les accessoires, réglée sur la fiche de la compagnie ; None : anciens barèmes séparés."""
    cursor.execute("SELECT fn_lephare_part_accessoires_cabinet(%s)", [compagnie])
    return cursor.fetchone()[0]


def offre_engins(cursor, offre):
    """Offre Automobile d'engins à 2 ou 3 roues (tarif de catégorie 205)."""
    if not offre:
        return False
    cursor.execute("SELECT TRIM(t.codecategorie) = %s FROM stdoffre o JOIN stdtarif t ON t.idtarif = o.idtarif WHERE o.idoffre = %s",
                   [CATEGORIE_ENGINS, offre])
    ligne = cursor.fetchone()
    return bool(ligne and ligne[0])


def accessoire_police(cursor, compagnie, produit, offre, prime, date_effet, date_expiration=None, vehicules=1):
    """
    Accessoire d'une affaire : {"Total", "Compagnie", "Cabinet", "TaxeAccessoire", "Detail"}. Detail : None à l'ancien barème.
    Même fonction que la finalisation des devis ; sans production 0258, fn_get_accessoire. Engins à 2 ou 3 roues : accessoire
    par engin, sans barème.
    """
    parametres = [_d(prime), produit, offre or 0, compagnie, date_effet]
    if produit == ID_PRODUIT_AUTO and offre_engins(cursor, offre):
        cursor.execute("SELECT * FROM fn_get_accessoire_moto(%s::numeric, %s, %s, %s, %s::date, %s::integer)", [*parametres, vehicules or 1])
        compagnie_, cabinet, taxe = [_d(x) for x in (cursor.fetchone() or (0, 0, 0))]
        return {"Total": compagnie_ + cabinet, "Compagnie": compagnie_, "Cabinet": cabinet, "TaxeAccessoire": taxe, "Detail": None}
    if disponible(cursor):
        cursor.execute("SELECT * FROM fn_get_accessoire_police(%s::numeric, %s, %s, %s, %s::date, %s::date, %s::integer)",
                       [*parametres, date_expiration, vehicules or 1])
    else:
        cursor.execute("SELECT * FROM fn_get_accessoire(%s::numeric, %s, %s, %s, %s::date)", parametres)
    compagnie_, cabinet, taxe = [_d(x) for x in (cursor.fetchone() or (0, 0, 0))]
    detail = calculer_cas(cursor, compagnie, cas_du_produit(produit, vehicules), prime, date_effet,
                          duree_mois(cursor, date_effet, date_expiration), vehicules, offre)
    return {"Total": compagnie_ + cabinet, "Compagnie": compagnie_, "Cabinet": cabinet, "TaxeAccessoire": taxe, "Detail": detail}


def vers_json(valeur):
    if isinstance(valeur, Decimal):
        return float(valeur)
    if isinstance(valeur, dict):
        return {cle: vers_json(v) for cle, v in valeur.items()}
    return valeur.isoformat() if hasattr(valeur, "isoformat") else valeur


def _entier(donnees, cle, defaut=0):
    try:
        return int(donnees.get(cle) or defaut)
    except (TypeError, ValueError) as erreur:
        raise ValueError(f"{cle} : nombre entier attendu.") from erreur


@api_view(["POST"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
def calcul(request):
    """POST /api/accessoires/calcul/ : accessoire d'une affaire ou d'un cas précis, avec son détail."""
    d = request.data or {}
    try:
        prime = Decimal(str(d.get("PrimeNette") or 0))
        compagnie, produit, offre = (_entier(d, c) for c in ("IdCompagnie", "IdProduit", "IdOffre"))
        vehicules, unites = _entier(d, "Vehicules", 1), _entier(d, "Unites", 1)
    except (InvalidOperation, ValueError) as erreur:
        return Response({"error": "Prime nette : montant attendu." if isinstance(erreur, InvalidOperation) else str(erreur)},
                        status=status.HTTP_400_BAD_REQUEST)
    effet, expiration = _date(d.get("DateEffet")), _date(d.get("DateExpiration"))
    if not compagnie or not produit or not effet:
        return Response({"error": "Compagnie, produit et date d'effet sont requis."}, status=status.HTTP_400_BAD_REQUEST)
    cas = str(d.get("Cas") or "").upper()
    with connection.cursor() as cursor:
        if cas:
            detail = calculer_cas(cursor, compagnie, cas, prime, effet, None, unites, offre)
            resultat = {"Total": detail["Total"], "Detail": detail} if detail else None
        else:
            resultat = accessoire_police(cursor, compagnie, produit, offre, prime, effet, expiration, vehicules)
    return Response({"BaremeDate": bool(resultat and resultat["Detail"]), **vers_json(resultat or {"Total": None, "Detail": None})})
