"""
Renouvellement chez une autre compagnie (demande du 2026-12-10 : « un véhicule assuré chez AMSA peut, au renouvellement de son
contrat, décider de se faire assurer par NSIA : le système doit permettre cela »).

Le numéro de police commence par le code du cabinet chez la compagnie (StdIntermediaireCompagnie, sp_generer_numero_police) :
le contrat de la nouvelle compagnie prend donc une nouvelle police, dans la série de cette compagnie.

- Préparation (production/renouvellement.py) : le devis de renouvellement (mêmes objets, nouvelle période) est créé comme
  d'habitude, puis passé à la compagnie choisie (numéro du devis réaligné, n° de police de l'ancienne compagnie retiré). Il
  s'ouvre dans son écran de saisie, où il est retarifé au barème de la nouvelle compagnie.
- Confirmation (database.save_contract) : un devis de renouvellement dont la compagnie n'est plus celle du contrat renouvelé
  (choisie à la préparation ou changée dans l'écran) devient une affaire nouvelle (AFN) : sp_confirmation_devis attribue la
  police de la nouvelle compagnie et garde le lien (StdContrat.IdOldHist = contrat renouvelé). Ce contrat renouvelé est marqué
  « transfere » : l'ancienne police compte alors comme renouvelée (portefeuille, échéances, courriers, avis d'échéance,
  affaires antérieures), tant que le contrat de la nouvelle compagnie n'est pas annulé.
"""

ID_AVENANT_AFN = 1


class ErreurChangementCompagnie(ValueError):
    """Refus affiché tel quel."""


def sql_renouvelee_ailleurs(alias="c"):
    """Condition SQL vraie quand la police du contrat <alias> a été renouvelée chez une autre compagnie après son effet :
    contrat de la police marqué « transfere » et contrat non annulé d'une autre police qui en est issu (IdOldHist)."""
    return f"""EXISTS (SELECT 1 FROM stdcontrat o_cc
                       JOIN stdcontrat x_cc ON x_cc.idoldhist = o_cc.idcontrat AND x_cc.numeropolice <> o_cc.numeropolice
                       WHERE o_cc.numeropolice = {alias}.numeropolice AND COALESCE(o_cc.transfere, FALSE)
                         AND COALESCE(x_cc.idcontratannulation, 0) = 0 AND x_cc.dateeffet > {alias}.dateeffet)"""


def _lignes(cursor, sql, params=None):
    cursor.execute(sql, params or [])
    colonnes = [c[0] for c in cursor.description]
    return [dict(zip(colonnes, l)) for l in cursor.fetchall()]


def renouvelee_ailleurs(cursor, numero_police, date_effet):
    """Nouvelle police d'une police renouvelée chez une autre compagnie après date_effet : {police, compagnie, effet} ou None."""
    lignes = _lignes(cursor, """
        SELECT x.numeropolice AS police, TRIM(co.raisonsociale) AS compagnie, x.dateeffet::date AS effet
        FROM stdcontrat o JOIN stdcontrat x ON x.idoldhist = o.idcontrat AND x.numeropolice <> o.numeropolice
        LEFT JOIN stdcompagnie co ON co.idcompagnie = x.idcompagnie
        WHERE o.numeropolice = %s AND COALESCE(o.transfere, FALSE) AND COALESCE(x.idcontratannulation, 0) = 0 AND x.dateeffet > %s
        ORDER BY x.dateeffet DESC, x.idcontrat DESC LIMIT 1""", [numero_police, date_effet])
    return lignes[0] if lignes else None


def message_renouvelee_ailleurs(police, ailleurs):
    return (f"La police {police} a déjà été renouvelée chez {ailleurs['compagnie']} sous la police {ailleurs['police']} "
            f"(effet du {ailleurs['effet']:%d/%m/%Y}).")


def compagnies_possibles(cursor, id_intermediaire):
    """Compagnies actives chez lesquelles le cabinet a un code (StdIntermediaireCompagnie) : la police y est numérotable."""
    return [{"IdCompagnie": l["idcompagnie"], "Compagnie": l["compagnie"]} for l in _lignes(cursor, """
        SELECT co.idcompagnie, TRIM(co.raisonsociale) AS compagnie
        FROM stdcompagnie co
        WHERE co.idcompagnie > 0 AND COALESCE(co.active, TRUE)
          AND EXISTS (SELECT 1 FROM stdintermediairecompagnie ic WHERE ic.idcompagnie = co.idcompagnie AND ic.idintermediaire = %s
                        AND COALESCE(TRIM(ic.codeintermediaire), '') <> '')
        ORDER BY TRIM(co.raisonsociale)""", [id_intermediaire])]


def passer_a_la_compagnie(cursor, id_devis, id_compagnie):
    """Devis de renouvellement passé à une autre compagnie : n° de police de l'ancienne compagnie retiré, numéro du devis réaligné
    sur la série de la nouvelle (sp_aligner_numero_devis, sans attendre le déclencheur différé)."""
    cursor.execute("UPDATE stddevis SET idcompagnie = %s, numeropolicecompagnie = NULL WHERE iddevis = %s", [id_compagnie, id_devis])
    cursor.execute("CALL sp_aligner_numero_devis(%s)", [id_devis])


def preparer_confirmation(cursor, id_devis):
    """Avant sp_confirmation_devis. Devis de renouvellement : refusé si la police a déjà été renouvelée chez une autre compagnie ;
    compagnie différente de celle du contrat renouvelé : le devis devient une affaire nouvelle de la nouvelle compagnie (nouvelle
    police), refusé si la police a déjà été renouvelée. Rend l'id du contrat renouvelé à marquer après la confirmation, sinon None."""
    lignes = _lignes(cursor, """
        SELECT a.codeavenant, d.idcompagnie, o.idcontrat, o.numeropolice, o.idcompagnie AS ancienne, o.dateeffet::date AS effet
        FROM stddevis d JOIN stdavenant a ON a.idavenant = d.idavenant
        JOIN LATERAL (SELECT c.* FROM stdcontrat c WHERE c.iddevis = d.idoldhist ORDER BY c.idcontrat DESC LIMIT 1) o ON TRUE
        WHERE d.iddevis = %s AND NOT COALESCE(d.confirme, FALSE)""", [id_devis])
    if not lignes or lignes[0]["codeavenant"] != "REN":
        return None
    l = lignes[0]
    ailleurs = renouvelee_ailleurs(cursor, l["numeropolice"], l["effet"])
    if ailleurs:
        raise ErreurChangementCompagnie(message_renouvelee_ailleurs(l["numeropolice"], ailleurs)
                                        + " Ce devis de renouvellement ne peut plus être confirmé.")
    if not l["idcompagnie"] or l["idcompagnie"] == l["ancienne"]:
        return None
    deja = _lignes(cursor, """
        SELECT c.numeropolice FROM stdcontrat c JOIN stdavenant a ON a.idavenant = c.idavenant
        WHERE c.numeropolice = %s AND a.codeavenant = 'REN' AND COALESCE(c.idcontratannulation, 0) = 0 AND c.dateeffet > %s
        LIMIT 1""", [l["numeropolice"], l["effet"]])
    if deja:
        raise ErreurChangementCompagnie(f"La police {l['numeropolice']} est déjà renouvelée : elle ne peut plus l'être chez une "
                                        "autre compagnie.")
    cursor.execute("UPDATE stddevis SET idavenant = %s WHERE iddevis = %s", [ID_AVENANT_AFN, id_devis])
    return l["idcontrat"]


def marquer_ancienne_police(cursor, id_contrat_renouvele):
    """Après la confirmation : le contrat renouvelé chez une autre compagnie est marqué « transfere »."""
    cursor.execute("UPDATE stdcontrat SET transfere = TRUE WHERE idcontrat = %s", [id_contrat_renouvele])
