"""
Automobile : cumul des réductions accordées (consigne de l'utilisateur du 2026-12-21 : « en auto la somme des réductions à accorder ne
doit pas excéder 40 %, c'est-à-dire la somme BNS + réduction commerciale <= 40 % »), toutes compagnies.

- Somme des taux : BNS (bonus de la flotte compris ; un malus compte pour 0) + réduction commerciale + réduction socioprofessionnelle NSIA,
  enregistrée avec la réduction commerciale (production/bonus_malus_auto.py). La réduction flotte paramétrée n'entre pas dans la somme.
- Le BNS vient de l'ancienneté : c'est la réduction commerciale qui est limitée à ce qu'il laisse ; la réduction socioprofessionnelle
  passe avant la réduction commerciale et s'arrête elle aussi au maximum.
- Contrôlé à l'écran (utils/bonusMalusAuto.js), à l'enregistrement (save_quotation) et à la confirmation d'une affaire nouvelle ou d'un
  renouvellement, dont les taux peuvent venir du contrat renouvelé. Les autres avenants gardent les taux du contrat (une résiliation
  ne doit pas être refusée pour un taux accordé avant la règle) ; un véhicule incorporé suit la règle.
Maximum : réglage auto.reduction_totale_max (Administration > Réglages Automobile), 40 % sans lui.
"""

from decimal import Decimal, InvalidOperation

PARAMETRE = "auto.reduction_totale_max"
MAXIMUM = Decimal(40)
CENTIEME = Decimal("0.01")
# Actes où des réductions sont accordées : affaire nouvelle, renouvellement, véhicule incorporé
ACTES_ENREGISTREMENT = ("AFN", "REN", "INC")
ACTES_CONFIRMATION = ("AFN", "REN")


class ErreurPlafondReductions(ValueError):
    pass


def maximum():
    from configuration_api.parametrage import valeur_parametre

    try:
        return Decimal(str(valeur_parametre(PARAMETRE, MAXIMUM)))
    except (InvalidOperation, TypeError, ValueError):
        return MAXIMUM


def _taux(valeur):
    return Decimal(str(valeur or 0)).quantize(CENTIEME)


def _texte(taux):
    return f"{_taux(taux):.2f}".rstrip("0").rstrip(".").replace(".", ",") + " %"


def reste_apres_bns(bns, plafond=None):
    """Taux encore accordable une fois le BNS déduit (malus : le maximum entier)."""
    plafond = maximum() if plafond is None else plafond
    return max(Decimal(0), plafond - max(Decimal(0), _taux(bns)))


def controler(bns, commercial, socio=0):
    """Réduction socioprofessionnelle retenue ; ErreurPlafondReductions si la réduction commerciale dépasse ce qui reste."""
    plafond = maximum()
    reste = reste_apres_bns(bns, plafond)
    retenue = min(_taux(socio), reste)
    commercial = _taux(commercial)
    if commercial > reste - retenue:
        parts = [("BNS", max(Decimal(0), _taux(bns))), ("réduction socioprofessionnelle", retenue), ("réduction commerciale", commercial)]
        detail = " + ".join(f"{nom} {_texte(taux)}" for nom, taux in parts if taux)
        raise ErreurPlafondReductions(
            f"{detail} = {_texte(sum(taux for _, taux in parts))} : le total des réductions ne peut pas dépasser {_texte(plafond)}. "
            f"Réduction commerciale : {_texte(reste - retenue)} au plus.")
    return retenue


def verifier_confirmation(cursor, id_devis):
    """Devis Automobile d'affaire nouvelle ou de renouvellement : refusé si un véhicule dépasse le maximum (devis enregistré avant la
    règle, ou renouvellement encore aux taux du contrat)."""
    cursor.execute(
        """SELECT TRIM(COALESCE(dd.matricule, '')), COALESCE(c.bns, 0), COALESCE(dd.tauxreduction, 0)
           FROM stddevis d
           JOIN stdavenant a ON a.idavenant = d.idavenant
           JOIN stddevisdetail dd ON dd.iddevis = d.iddevis
           LEFT JOIN stdcomplementdevisdetailauto c ON c.iddevisdetail = dd.iddevisdetail
           WHERE d.iddevis = %s AND d.idproduit = 1 AND a.codeavenant = ANY(%s)
           ORDER BY GREATEST(COALESCE(c.bns, 0), 0) + COALESCE(dd.tauxreduction, 0) DESC, dd.iddevisdetail LIMIT 1""",
        [id_devis, list(ACTES_CONFIRMATION)],
    )
    ligne = cursor.fetchone()
    if not ligne:
        return
    matricule, bns, reduction = ligne
    try:
        controler(bns, reduction)
    except ErreurPlafondReductions as erreur:
        raise ErreurPlafondReductions(
            f"{f'Véhicule {matricule} : ' if matricule else ''}{erreur} Ouvrez le devis et enregistrez-le de nouveau, puis confirmez-le.") from None
