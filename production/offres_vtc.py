"""
Offres VTC d'une compagnie (manuel tarifaire NSIA v4, partie 3, migration production 0259) : contrat d'un an ferme, véhicule
de 0 à 2 ans, ni RC ni recours (souscrits au Pool TPV), aucune réduction flotte.

Une offre VTC est une offre Automobile dont le libellé contient « VTC ». L'âge maximum et la durée minimum sont des réglages de
la compagnie (Administration > Barème automobile > Montants du moteur) ; sans eux, aucune limite.
"""

from dateutil.relativedelta import relativedelta
from django.db import connection

from configuration_api.parametrage import valeur_parametre


def est_offre_vtc(id_offre):
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT 1 FROM stdoffre AS o JOIN stdtarif AS t ON t.idtarif = o.idtarif"
            " WHERE o.idoffre = %s AND UPPER(o.libelleoffre) LIKE %s AND t.codecategorie LIKE %s",
            [id_offre, "%VTC%", "2%"],
        )
        return cursor.fetchone() is not None


def _reglage(id_compagnie, code):
    valeur = valeur_parametre(f"auto.moteur.{id_compagnie}.vtc.{code}")
    return int(valeur) if valeur not in (None, "") else None


def refus_vtc(id_compagnie, id_offre, date_effet, date_expiration, date_mec, controler_duree=True):
    """Motif du refus d'une offre VTC pour ce véhicule et cette période, ou None. controler_duree=False : véhicule incorporé
    dans une flotte, assuré jusqu'à l'échéance de la police."""
    if not est_offre_vtc(id_offre):
        return None
    duree_minimum = _reglage(id_compagnie, "duree_minimum_mois")
    if controler_duree and duree_minimum and date_effet and date_expiration:
        # Un contrat du 1er janvier au 31 décembre couvre 12 mois
        if date_expiration + relativedelta(days=1) < date_effet + relativedelta(months=duree_minimum):
            return f"Offre VTC : contrat de {duree_minimum} mois ferme, sans durée plus courte."
    age_maximum = _reglage(id_compagnie, "age_maximum")
    if age_maximum is not None and date_effet and date_mec and date_mec + relativedelta(years=age_maximum) < date_effet:
        return f"Offre VTC : réservée aux véhicules de {age_maximum} ans au plus à la date d'effet."
    return None
