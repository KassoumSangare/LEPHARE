"""
Contrats qui se renouvellent (règle de l'utilisateur du 2026-12-02 : « Les contrats voyages et transport (GUCE) ne sont pas
renouvelés sauf pour les contrats annuels en voyage »).

- Assurance voyage (produit 3) : seul le contrat annuel se renouvelle, c'est-à-dire une période d'un an jour pour jour
  (365 ou 366 jours, comme le tarif « 1 an » de l'écran Voyage) ou la durée « annuelle » (idduree 4) ;
- Transport (produit 6) : les contrats du GUCE (bordereaux importés, polices d'abonnement reprises d'URANUS) ne se
  renouvellent pas, pas plus que la police au voyage ni la police d'abonnement hors GUCE ; seule la police annuelle hors GUCE
  (« renouvelable d'année en année », production/views_transport_hors_guce.py) se renouvelle ;
- autres branches : inchangées.

Une seule règle pour la page de renouvellement (qui refuse les autres contrats), le portefeuille (statut « À renouveler »,
bouton Renouveler), le cockpit et le suivi commercial (échéances), les affaires antérieures, le courrier de renouvellement et
l'avis d'échéance par SMS. La colonne stdcontrat.renouvelable n'est pas lue : elle vaut faux sur presque tous les contrats.
Une police renouvelée chez une autre compagnie (production/changement_compagnie.py) ne se renouvelle plus : sa suite est la
police de la nouvelle compagnie.
"""

from .changement_compagnie import sql_renouvelee_ailleurs

ID_PRODUIT_VOYAGE = 3
ID_PRODUIT_TRANSPORT = 6
ID_DUREE_ANNUELLE = 4
# Écart entre l'échéance et la date d'effet d'un contrat d'un an (365 ou 366 jours comptés d'une date à l'autre incluse)
ECART_ANNUEL = (364, 365)
POLICE_ANNUELLE_HORS_GUCE = "ANNUELLE"

MESSAGES = {
    ID_PRODUIT_VOYAGE: "Contrat d'assurance voyage non annuel : il ne se renouvelle pas. Un nouveau voyage fait l'objet d'un nouveau devis.",
    ID_PRODUIT_TRANSPORT: "Contrat Transport : il ne se renouvelle pas (seule la police annuelle hors GUCE se renouvelle).",
}


def sql_se_renouvelle(alias="c"):
    """Condition SQL vraie quand le contrat <alias> se renouvelle (colonnes idproduit, idduree, dateeffet, dateexpiration,
    numeropolice de stdcontrat) et que sa police n'a pas été renouvelée chez une autre compagnie."""
    return f"""NOT {sql_renouvelee_ailleurs(alias)} AND COALESCE(CASE {alias}.idproduit
        WHEN {ID_PRODUIT_VOYAGE} THEN (COALESCE({alias}.idduree, 0) = {ID_DUREE_ANNUELLE}
            OR ({alias}.dateexpiration::date - {alias}.dateeffet::date) BETWEEN {ECART_ANNUEL[0]} AND {ECART_ANNUEL[1]})
        WHEN {ID_PRODUIT_TRANSPORT} THEN EXISTS (
            SELECT 1 FROM lephare_transport_affaire ta JOIN stdcontrat tc ON tc.iddevis = ta.iddevis
            WHERE tc.numeropolice = {alias}.numeropolice AND ta.typepolice = '{POLICE_ANNUELLE_HORS_GUCE}')
        ELSE TRUE END, FALSE)"""


def se_renouvelle(cursor, id_contrat):
    """Vrai si le contrat se renouvelle ; faux aussi pour un contrat introuvable."""
    cursor.execute(f"SELECT {sql_se_renouvelle('c')} FROM stdcontrat c WHERE c.idcontrat = %s", [id_contrat])
    ligne = cursor.fetchone()
    return bool(ligne and ligne[0])


def message_non_renouvelable(id_produit):
    return MESSAGES.get(id_produit, "Ce contrat ne se renouvelle pas.")
