"""
Réduction socioprofessionnelle et bonus-malus Automobile NSIA (manuel tarifaire v4, dossier TARIF_REVISE, demande du
2026-12-17 : « identifie les modifications que les contenus de ces fichiers apportent au projet, et applique les »).

Prime de référence (manuel, Partie 1, §3 à §6) : prime de base, moins la réduction socioprofessionnelle et la réduction flotte ;
le bonus ou le malus s'applique ensuite.

- Réduction socioprofessionnelle du conducteur habituel : classes a à f (réglages auto.socioprofessionnel.*). Combinée à la
  réduction commerciale saisie (1 - (1 - c) x (1 - s)) : le moteur l'applique là où il applique la réduction commerciale,
  jamais sur la RC (règle de l'utilisateur du 2026-12-03).
- Malus d'un contrat mono-véhicule : coefficient de l'année précédente (au moins 1, le bonus n'est pas repris : l'ancienneté
  sans sinistre repart après un sinistre), multiplié par 1,15 par sinistre responsable et 1,075 par sinistre à responsabilité
  partagée, plafonné à 1,52 ; ramené à 1 après 2 années consécutives sans accident (production/bns_auto.py).
- Flotte de 2 à 10 véhicules : bonus 0,2 x (V - 2S) / V, malus 0,45 x (2S - V) / V ; plus de 10 véhicules : selon le S/P de
  l'année écoulée (moins de 33 % : bonus 20 % ; 70 à 160 % : malus 5 à 45 % ; au-delà : Bureau central de tarification).
- Taux enregistré dans la colonne BNS du véhicule, signé : positif = bonus, négatif = malus. Le moteur applique le malus aussi à
  la RC (fn_calcul_prime_prorata v4), jamais le bonus.
Détail saisi et taux retenus : lephare_auto_reduction_vehicule (rechargement de l'écran). Autres compagnies : rien ne change.
"""

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from django.db import connection
from rest_framework import permissions, status
from rest_framework.authentication import BasicAuthentication
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.response import Response

from institutionnel.authentication import KnoxOrDemoTokenAuthentication

NSIA = 1
CENT = Decimal(100)
CENTIEME = Decimal("0.01")
# Classe, professions, taux d'origine
CLASSES = (
    ("a", "Salariés, employés de bureau, fonctionnaires", Decimal(5)),
    ("b", "Exploitants agricoles et professions connexes", Decimal(5)),
    ("c", "Artisans : sculpteur, menuisier, bijoutier", Decimal(5)),
    ("d", "Religieux : évêque, prêtre, pasteur, imam, sœur", Decimal(10)),
    ("e", "Retraités, conjoints au foyer, sans emploi", Decimal(10)),
    ("f", "Agents commerciaux, de recouvrement, VRP", Decimal(0)),
)
MALUS_SINISTRE = Decimal("1.15")
MALUS_PARTAGE = Decimal("1.075")
MALUS_PLAFOND = Decimal("1.52")
ANNEES_RETOUR = 2
FLOTTE_PETITE = 10
# S/P de la flotte (bornes hautes comprises) -> malus en %
MALUS_SP = ((Decimal(80), Decimal(5)), (Decimal(100), Decimal(15)), (Decimal(130), Decimal(30)), (Decimal(160), Decimal(45)))
SP_BONUS, SP_MALUS, BONUS_SP = Decimal(33), Decimal(70), Decimal(20)


class ErreurBonusMalus(ValueError):
    pass


def _parametre(cle, defaut):
    from configuration_api.parametrage import valeur_parametre

    try:
        return Decimal(str(valeur_parametre(cle, defaut)))
    except (InvalidOperation, TypeError, ValueError):
        return Decimal(defaut)


def taux_classe(classe):
    for code, _, taux in CLASSES:
        if code == classe:
            return _parametre(f"auto.socioprofessionnel.{code}", taux)
    return Decimal(0)


def combiner(commercial, socio):
    """Taux équivalent à la réduction commerciale puis la réduction socioprofessionnelle, en %."""
    reste = (1 - Decimal(commercial or 0) / CENT) * (1 - Decimal(socio or 0) / CENT)
    return ((1 - reste) * CENT).quantize(CENTIEME, rounding=ROUND_HALF_UP)


def taux_du_coefficient(coefficient):
    """BNS signé d'un coefficient : 1,15 -> -15 ; 0,90 -> 10."""
    return ((1 - Decimal(coefficient)) * CENT).quantize(CENTIEME, rounding=ROUND_HALF_UP)


def coefficient_du_taux(taux):
    return 1 - Decimal(taux or 0) / CENT


def coefficient_malus(responsables, partages, precedent=1):
    """Coefficient mono-véhicule après les sinistres de l'année écoulée."""
    coefficient = max(Decimal(1), Decimal(precedent or 1))
    coefficient *= _parametre("auto.malus.sinistre_responsable", MALUS_SINISTRE) ** int(responsables or 0)
    coefficient *= _parametre("auto.malus.sinistre_partage", MALUS_PARTAGE) ** int(partages or 0)
    return min(coefficient, _parametre("auto.malus.plafond", MALUS_PLAFOND))


def taux_flotte(vehicules, sinistres=None, sp=None):
    """BNS signé d'une flotte selon les sinistres (2 à 10 véhicules) ou le S/P (plus de 10) de l'année écoulée."""
    vehicules = Decimal(vehicules or 0)
    if vehicules <= 0:
        raise ErreurBonusMalus("Flotte : nombre moyen de véhicules de l'année écoulée attendu.")
    if vehicules <= FLOTTE_PETITE:
        if sinistres is None:
            raise ErreurBonusMalus("Flotte : nombre de sinistres responsables de l'année écoulée attendu.")
        ecart = vehicules - 2 * int(sinistres)
        facteur = Decimal("0.2") if ecart > 0 else Decimal("0.45")
        return (facteur * ecart / vehicules * CENT).quantize(CENTIEME, rounding=ROUND_HALF_UP)
    if sp is None:
        raise ErreurBonusMalus("Flotte de plus de 10 véhicules : S/P de l'année écoulée attendu.")
    sp = Decimal(sp)
    if sp < SP_BONUS:
        return BONUS_SP
    if sp < SP_MALUS:
        return Decimal(0)
    for borne, malus in MALUS_SP:
        if sp <= borne:
            return -malus
    raise ErreurBonusMalus(
        "S/P de la flotte au-delà de 160 % : tarif du Bureau central de tarification, la prime est à imposer.")


def _entier(valeur, libelle, maximum=999):
    if valeur in (None, ""):
        return None
    try:
        nombre = int(Decimal(str(valeur)))
    except (InvalidOperation, TypeError, ValueError):
        raise ErreurBonusMalus(f"{libelle} : nombre entier attendu.")
    if not 0 <= nombre <= maximum:
        raise ErreurBonusMalus(f"{libelle} : entre 0 et {maximum}.")
    return nombre


def _decimal(valeur, libelle, minimum=Decimal(0), maximum=Decimal(9999)):
    if valeur in (None, ""):
        return None
    try:
        nombre = Decimal(str(valeur).replace(",", "."))
    except (InvalidOperation, TypeError, ValueError):
        raise ErreurBonusMalus(f"{libelle} : nombre attendu.")
    if not minimum <= nombre <= maximum:
        raise ErreurBonusMalus(f"{libelle} : entre {minimum} et {maximum}.")
    return nombre


def lire_saisie(donnees):
    """Champs de l'écran (tous facultatifs)."""
    classe = str(donnees.get("ClasseSocioprofessionnelle") or "").strip().lower()
    if classe and classe not in {c[0] for c in CLASSES}:
        raise ErreurBonusMalus("Statut socioprofessionnel du conducteur : classe a à f attendue.")
    commercial = donnees.get("TauxReductionCommerciale")
    return {
        "classe": classe,
        "commercial": _decimal(commercial, "Réduction commerciale", maximum=CENT) if commercial not in (None, "") else None,
        "responsables": _entier(donnees.get("SinistresResponsables"), "Sinistres responsables"),
        "partages": _entier(donnees.get("SinistresPartages"), "Sinistres à responsabilité partagée"),
        "precedent": _decimal(donnees.get("CoefficientPrecedent"), "Coefficient de l'année précédente", Decimal(1), MALUS_PLAFOND * 2),
        "flotte_vehicules": _decimal(donnees.get("FlotteVehiculesMoyen"), "Nombre moyen de véhicules", Decimal(0), Decimal(9999)),
        "flotte_sinistres": _entier(donnees.get("FlotteSinistres"), "Sinistres responsables de la flotte", 9999),
        "flotte_sp": _decimal(donnees.get("FlotteSp"), "S/P de la flotte", Decimal(0), Decimal(9999)),
    }


def _categorie(cursor, id_tarif):
    cursor.execute("SELECT TRIM(codecategorie) FROM stdtarif WHERE idtarif = %s", [id_tarif])
    ligne = cursor.fetchone()
    return ligne[0] if ligne else ""


def taux_a_appliquer(cursor, donnees, id_compagnie, id_tarif, id_client, date_effet, flotte, taux_reduction):
    """{"TauxReduction", "Bns" (None : BNS selon l'ancienneté, production/bns_auto.py), "detail"} ; None hors NSIA.
    taux_reduction : réduction envoyée (déjà combinée par l'écran) ; la réduction commerciale saisie est
    TauxReductionCommerciale quand l'écran l'envoie."""
    if int(id_compagnie or 0) != NSIA or _categorie(cursor, id_tarif) == "204":
        return None
    saisie = lire_saisie(donnees)
    commercial = saisie["commercial"] if saisie["commercial"] is not None else Decimal(taux_reduction or 0)
    socio = taux_classe(saisie["classe"]) if saisie["classe"] else Decimal(0)
    bns = None
    if flotte:
        if saisie["flotte_sinistres"] is not None or saisie["flotte_sp"] is not None:
            bns = taux_flotte(saisie["flotte_vehicules"], saisie["flotte_sinistres"], saisie["flotte_sp"])
    else:
        sinistres = (saisie["responsables"] or 0) + (saisie["partages"] or 0)
        if sinistres:
            precedent = saisie["precedent"]
            if precedent is None:
                from .bns_auto import anciennete

                malus = anciennete(cursor, id_client, date_effet).get("Malus")
                precedent = coefficient_du_taux(malus) if malus else Decimal(1)
            bns = taux_du_coefficient(coefficient_malus(saisie["responsables"], saisie["partages"], precedent))
        elif saisie["precedent"] is not None and saisie["precedent"] > 1:
            # Coefficient de malus d'un précédent assureur, sans sinistre depuis : gardé
            bns = taux_du_coefficient(min(saisie["precedent"], _parametre("auto.malus.plafond", MALUS_PLAFOND)))
    return {
        "TauxReduction": combiner(commercial, socio) if socio else commercial,
        "Bns": bns,
        "detail": {**saisie, "commercial": commercial, "socio": socio},
    }


def limiter_cumul(resultat, bns, taux_reduction):
    """Taux de réduction à enregistrer, BNS retenu connu : la réduction socioprofessionnelle s'arrête au maximum des réductions
    cumulées, une réduction commerciale qui le dépasse est refusée (production/plafond_reductions.py)."""
    from .plafond_reductions import controler

    if not resultat:
        controler(bns, taux_reduction)
        return taux_reduction
    detail = resultat["detail"]
    retenue = controler(bns, detail["commercial"], detail["socio"])
    if retenue < detail["socio"]:
        detail["socio"] = retenue
        resultat["TauxReduction"] = combiner(detail["commercial"], retenue)
    return resultat["TauxReduction"]


def noter(cursor, id_devis, id_devis_detail, resultat, bns):
    """Détail du véhicule après son enregistrement ; sans réduction socioprofessionnelle ni sinistre déclaré : ligne retirée."""
    if not id_devis_detail:
        return
    d = resultat["detail"] if resultat else None
    if not d or not (d["classe"] or resultat["Bns"] is not None or any(
            d[c] is not None for c in ("responsables", "partages", "precedent", "flotte_sinistres", "flotte_sp"))):
        cursor.execute("DELETE FROM lephare_auto_reduction_vehicule WHERE iddevisdetail = %s", [id_devis_detail])
        return
    cursor.execute(
        """INSERT INTO lephare_auto_reduction_vehicule (iddevisdetail, iddevis, classe_socioprofessionnelle, taux_socioprofessionnel,
               taux_commercial, sinistres_responsables, sinistres_partages, coefficient_precedent, flotte_vehicules, flotte_sinistres,
               flotte_sp, taux_bonus_malus, datemodification)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, now())
           ON CONFLICT (iddevisdetail) DO UPDATE SET iddevis = EXCLUDED.iddevis,
               classe_socioprofessionnelle = EXCLUDED.classe_socioprofessionnelle, taux_socioprofessionnel = EXCLUDED.taux_socioprofessionnel,
               taux_commercial = EXCLUDED.taux_commercial, sinistres_responsables = EXCLUDED.sinistres_responsables,
               sinistres_partages = EXCLUDED.sinistres_partages, coefficient_precedent = EXCLUDED.coefficient_precedent,
               flotte_vehicules = EXCLUDED.flotte_vehicules, flotte_sinistres = EXCLUDED.flotte_sinistres, flotte_sp = EXCLUDED.flotte_sp,
               taux_bonus_malus = EXCLUDED.taux_bonus_malus, datemodification = now()""",
        [id_devis_detail, id_devis, d["classe"], d["socio"], d["commercial"], d["responsables"], d["partages"], d["precedent"],
         d["flotte_vehicules"], d["flotte_sinistres"], d["flotte_sp"], bns],
    )


def disponible(cursor):
    cursor.execute("SELECT to_regclass('public.lephare_auto_reduction_vehicule') IS NOT NULL")
    return bool(cursor.fetchone()[0])


def _nombre(valeur):
    return None if valeur is None else float(valeur)


@api_view(["GET"])
@authentication_classes([KnoxOrDemoTokenAuthentication, BasicAuthentication])
@permission_classes([permissions.IsAuthenticated])
def reductions_devis(request, iddevis):
    """GET /api/auto/reductions/<iddevis>/ : classes socioprofessionnelles réglées et, par véhicule du devis, la saisie
    enregistrée (réduction commerciale hors réduction socioprofessionnelle, sinistres). Droit « Consulter les devis »."""
    with connection.cursor() as cursor:
        vehicules = []
        if disponible(cursor):
            cursor.execute(
                """SELECT iddevisdetail, classe_socioprofessionnelle, taux_socioprofessionnel, taux_commercial, sinistres_responsables,
                          sinistres_partages, coefficient_precedent, flotte_vehicules, flotte_sinistres, flotte_sp, taux_bonus_malus
                   FROM lephare_auto_reduction_vehicule WHERE iddevis = %s ORDER BY iddevisdetail""",
                [iddevis],
            )
            for l in cursor.fetchall():
                vehicules.append({
                    "IdDevisDetail": l[0], "ClasseSocioprofessionnelle": l[1], "TauxSocioprofessionnel": _nombre(l[2]),
                    "TauxReductionCommerciale": _nombre(l[3]), "SinistresResponsables": l[4], "SinistresPartages": l[5],
                    "CoefficientPrecedent": _nombre(l[6]), "FlotteVehiculesMoyen": _nombre(l[7]), "FlotteSinistres": l[8],
                    "FlotteSp": _nombre(l[9]), "Bns": _nombre(l[10]),
                })
    return Response({"Vehicules": vehicules}, status=status.HTTP_200_OK)
