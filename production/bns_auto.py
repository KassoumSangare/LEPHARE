"""
BNS Automobile selon l'ancienneté du client sans sinistre (demande du 2026-12-07 : « en auto on a la BNS, elle s'applique en
tenant compte de l'ancienneté du client sans sinistre : 1re année 0 %, 2e année 10 %, 3e année 19 %, 4e année 25 %,
5e année 30 %, 6e année et au-delà 35 %. Pour la 1re et la 2e année, le taux s'affiche sous forme d'une liste déroulante
que l'utilisateur choisira ; pour les autres années, il s'applique automatiquement, sans choix extérieur »).

Barème et nombre d'années au choix : réglages auto.bns.* (Administration > Réglages Automobile), valeurs du code par défaut.

Ancienneté (année d'assurance sans sinistre à la date d'effet du devis), pour l'assuré (le souscripteur s'il n'y en a pas) :
- couverture Automobile continue : ses contrats Automobile (souscripteur ou assuré) antérieurs à la date d'effet ; une
  interruption de plus d'un an, ou plus d'un an sans contrat avant la date d'effet, remet l'ancienneté à la 1re année ;
  une résiliation ou une annulation arrête la couverture de sa police à sa date ;
- dernier sinistre (dossiers de sinistre, par numéro de police du client, sauf dossier rejeté) : l'ancienneté repart de
  sa date de survenance ;
- année = années pleines depuis le début retenu, plus un ;
- un taux déjà accordé sur un contrat de cette couverture (choisi la 1re ou la 2e année, par exemple d'après le relevé
  d'un autre assureur) se poursuit : son année du barème plus les années écoulées depuis l'effet de ce contrat. L'année
  retenue est la plus élevée des deux.

Années au choix (1re et 2e) : l'écran propose le barème en liste ; au-delà, le taux est celui du barème, imposé aussi à
l'enregistrement (save_quotation), quel que soit le taux envoyé.
"""

from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from rest_framework import permissions, status
from rest_framework.authentication import BasicAuthentication
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.response import Response

from django.db import connection

from institutionnel.authentication import KnoxOrDemoTokenAuthentication

ID_PRODUIT_AUTO = 1
# (année, taux) : 6e année et au-delà au dernier taux
BAREME_ORIGINE = ((1, Decimal(0)), (2, Decimal(10)), (3, Decimal(19)), (4, Decimal(25)), (5, Decimal(30)), (6, Decimal(35)))
ANNEES_AU_CHOIX = 2
INTERRUPTION_MAX = timedelta(days=365)
# Actes qui ne couvrent pas une période ; résiliation et annulations arrêtent la couverture de leur police
ACTES_SANS_COUVERTURE = ("ANL", "ANP", "RES", "RET", "SUS")
ACTES_FIN_COUVERTURE = ("ANL", "ANP", "RES")
SINISTRE_REJETE = "rejet"


class ErreurBns(ValueError):
    pass


def _parametre(cle, defaut):
    from configuration_api.parametrage import valeur_parametre

    valeur = valeur_parametre(cle, defaut)
    try:
        return Decimal(str(valeur))
    except (InvalidOperation, TypeError, ValueError):
        return Decimal(defaut)


def bareme():
    """[(année, taux)] du barème réglé (auto.bns.annee_1 à auto.bns.annee_6)."""
    return [(annee, _parametre(f"auto.bns.annee_{annee}", taux)) for annee, taux in BAREME_ORIGINE]


def annees_au_choix():
    return max(0, int(_parametre("auto.bns.annees_au_choix", ANNEES_AU_CHOIX)))


def taux_de_l_annee(annee, lignes=None):
    lignes = lignes or bareme()
    return lignes[min(max(int(annee), 1), len(lignes)) - 1][1]


def annee_du_taux(taux, lignes=None):
    """Année du barème d'un taux accordé : la plus élevée dont le taux ne le dépasse pas (34 % : 5e année)."""
    lignes = lignes or bareme()
    taux = Decimal(taux or 0)
    retenue = 1
    for annee, t in lignes:
        if t <= taux:
            retenue = annee
    return retenue


def libelle_annee(annee, dernier):
    if annee >= dernier:
        return f"{dernier}e année et plus"
    return "1re année" if annee == 1 else f"{annee}e année"


def _annees_pleines(debut, fin):
    return max(0, fin.year - debut.year - ((fin.month, fin.day) < (debut.month, debut.day)))


def _jour(valeur):
    if isinstance(valeur, datetime):
        return valeur.date()
    return valeur


def anciennete(cursor, id_client, date_effet, lignes=None):
    """{"Annee", "Depuis", "DernierSinistre"} de la personne à la date d'effet (voir l'en-tête)."""
    lignes = lignes or bareme()
    if not id_client:
        return {"Annee": 1, "Depuis": None, "DernierSinistre": None}
    cursor.execute(
        """SELECT ct.idcontrat, TRIM(COALESCE(ct.numeropolice, '')), TRIM(COALESCE(ct.numeropolicecompagnie, '')),
                  ct.dateeffet::date, ct.dateexpiration::date, COALESCE(a.codeavenant, ''),
                  (SELECT MAX(ca.bns) FROM stdcontratdetail cd
                   JOIN stdcomplementcontratdetailauto ca ON ca.idcontratdetail = cd.idcontratdetail
                   WHERE cd.idcontrat = ct.idcontrat)
           FROM stdcontrat ct
           LEFT JOIN stdavenant a ON a.idavenant = ct.idavenant
           WHERE ct.idproduit = %s AND (ct.idclient = %s OR ct.idassure = %s) AND ct.dateeffet::date < %s""",
        [ID_PRODUIT_AUTO, id_client, id_client, date_effet],
    )
    contrats = cursor.fetchall()
    # Dates de résiliation ou d'annulation de chaque police
    arrets = {}
    for _, police, _, effet, _, acte, _ in contrats:
        if acte in ACTES_FIN_COUVERTURE and police:
            arrets.setdefault(police, []).append(effet)
    periodes = []
    for _, police, _, effet, expiration, acte, bns in contrats:
        if acte in ACTES_SANS_COUVERTURE:
            continue
        fin = _jour(expiration) or effet
        # Résiliée ou annulée pendant la période : couverte jusqu'à cette date
        fin = min([fin] + [d for d in arrets.get(police, []) if effet <= d <= fin])
        periodes.append((effet, fin, bns))
    if not periodes:
        return {"Annee": 1, "Depuis": None, "DernierSinistre": None}

    # Couverture continue jusqu'à la date d'effet, en remontant depuis la période la plus récente
    periodes.sort(key=lambda p: p[1], reverse=True)
    if date_effet - periodes[0][1] > INTERRUPTION_MAX:
        return {"Annee": 1, "Depuis": None, "DernierSinistre": None}
    debut = periodes[0][0]
    chaine = [periodes[0]]
    for periode in periodes[1:]:
        if debut - periode[1] > INTERRUPTION_MAX:
            break
        debut = min(debut, periode[0])
        chaine.append(periode)

    polices = sorted({p for c in contrats for p in (c[1], c[2]) if p})
    dernier_sinistre = None
    if polices:
        cursor.execute(
            """SELECT MAX(date_survenance) FROM institutionnel_sinistredelegue
               WHERE TRIM(police_num) = ANY(%s) AND date_survenance >= %s AND date_survenance < %s
                 AND LOWER(COALESCE(statut, '')) NOT LIKE %s""",
            [polices, debut, date_effet, f"%{SINISTRE_REJETE}%"],
        )
        dernier_sinistre = cursor.fetchone()[0]
    depuis = max(debut, dernier_sinistre) if dernier_sinistre else debut
    annee = _annees_pleines(depuis, date_effet) + 1
    # Taux accordé sur un contrat de la couverture (depuis le dernier sinistre) : poursuivi d'année en année
    for effet, _, bns in chaine:
        if effet >= depuis and bns:
            annee = max(annee, annee_du_taux(bns, lignes) + _annees_pleines(effet, date_effet))
    return {"Annee": annee, "Depuis": depuis, "DernierSinistre": dernier_sinistre}


def bns(cursor, id_client, date_effet):
    """BNS de la personne à la date d'effet : année, taux, choix laissé à l'utilisateur et barème proposé."""
    lignes = bareme()
    dernier = len(lignes)
    calcul = anciennete(cursor, id_client, date_effet, lignes)
    annee = calcul["Annee"]
    au_choix = annee <= annees_au_choix()
    return {
        "Annee": annee,
        "LibelleAnnee": libelle_annee(annee, dernier),
        "Taux": taux_de_l_annee(annee, lignes),
        "AuChoix": au_choix,
        "Depuis": calcul["Depuis"],
        "DernierSinistre": calcul["DernierSinistre"],
        "Bareme": [{"Annee": a, "Taux": t, "Libelle": f"{libelle_annee(a, dernier)} : {_pourcentage(t)}"} for a, t in lignes],
    }


def _pourcentage(taux):
    taux = Decimal(taux)
    texte = f"{taux:.2f}".rstrip("0").rstrip(".").replace(".", ",")
    return f"{texte} %"


def bns_a_appliquer(cursor, id_client, date_effet, bns_saisi):
    """Taux à enregistrer : celui du barème au-delà des années au choix ; sinon le taux choisi, qui doit être un taux du
    barème (ErreurBns)."""
    resultat = bns(cursor, id_client, date_effet)
    if not resultat["AuChoix"]:
        return resultat["Taux"]
    saisi = Decimal(str(bns_saisi or 0))
    taux = [ligne["Taux"] for ligne in resultat["Bareme"]]
    if saisi not in taux:
        raise ErreurBns(
            f"BNS de {_pourcentage(saisi)} : choisir un taux du barème ({', '.join(_pourcentage(t) for t in taux)})."
        )
    return saisi


def _date(valeur):
    texte = str(valeur or "").strip()[:10]
    for format_ in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(texte, format_).date()
        except ValueError:
            continue
    return None


@api_view(["GET"])
@authentication_classes([KnoxOrDemoTokenAuthentication, BasicAuthentication])
@permission_classes([permissions.IsAuthenticated])
def bns_client(request):
    """GET /api/auto/bns/?client=<id>&assure=<id>&date_effet=AAAA-MM-JJ : BNS de l'assuré (le souscripteur sans assuré)
    à la date d'effet ; sans client : 1re année. N'écrit rien. Droit « Consulter les devis » (autorisations/garde.py) ;
    ni le début de l'ancienneté ni la date du dernier sinistre ne sont renvoyés (l'écran n'en a pas besoin)."""
    date_effet = _date(request.query_params.get("date_effet")) or date.today()
    try:
        id_client = int(request.query_params.get("assure") or 0) or int(request.query_params.get("client") or 0)
    except ValueError:
        return Response({"error": "Client : identifiant attendu."}, status=status.HTTP_400_BAD_REQUEST)
    with connection.cursor() as cursor:
        resultat = bns(cursor, id_client, date_effet)
    return Response({
        "Annee": resultat["Annee"], "LibelleAnnee": resultat["LibelleAnnee"], "Taux": float(resultat["Taux"]),
        "AuChoix": resultat["AuChoix"], "Bareme": [{**l, "Taux": float(l["Taux"])} for l in resultat["Bareme"]],
    })
