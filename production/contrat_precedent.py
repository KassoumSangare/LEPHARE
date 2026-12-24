"""
Numéro de police d'un devis à confirmer (erreur signalée le 2026-12-24 : « une valeur NULL viole la contrainte NOT NULL de la
colonne numeropolice » à la confirmation des devis).

sp_confirmation_devis attribue une nouvelle police à une affaire nouvelle, un remplacement ou un transfert (AFN, RPP, TRP :
sp_generer_numero_police, code du cabinet chez la compagnie) ; tout autre devis (renouvellement, modification, résiliation...)
reprend la police du contrat dont il est issu, retrouvé par StdDevis.IdOldHist (identifiant du devis de ce contrat).

Les devis repris d'URANUS n'ont pas ce lien (IdOldHist = 0) : l'affaire nouvelle, ses renouvellements et ses avenants y portent
le même numéro de devis. Sans lien, la police lue était vide et l'insertion du contrat échouait. Avant la confirmation
(database.save_contract) :

- relier_contrat_precedent : un tel devis est rattaché au dernier contrat de base (AFN, REN, RPP, TRP) de son affaire, même
  numéro de devis, effet antérieur (ou du même jour pour un avenant). Copie PROD du 2026-12-23 : un numéro de devis ne porte
  jamais deux polices. Sans contrat retrouvé, la confirmation est refusée avec un message.
- verifier_code_intermediaire : une police neuve demande le code du cabinet chez la compagnie (StdIntermediaireCompagnie).
"""

CODES_NOUVELLE_POLICE = ("AFN", "RPP", "TRP")
CODES_BASE = ("AFN", "REN", "RPP", "TRP")


def _devis(cursor, id_devis):
    cursor.execute(
        """SELECT TRIM(COALESCE(a.codeavenant, '')), TRIM(COALESCE(a.libelleavenant, '')), COALESCE(d.idoldhist, 0),
                  TRIM(COALESCE(d.numerodevis, '')), d.dateeffet::date, d.idintermediaire, d.idcompagnie
           FROM stddevis d LEFT JOIN stdavenant a ON a.idavenant = d.idavenant
           WHERE d.iddevis = %s AND NOT COALESCE(d.confirme, FALSE)""",
        [id_devis],
    )
    return cursor.fetchone()


def relier_contrat_precedent(cursor, id_devis):
    """Devis qui reprend une police sans contrat d'origine retrouvable : IdOldHist pris sur le dernier contrat de base de la même
    affaire (même numéro de devis), sinon refus. Rend l'identifiant du devis rattaché, ou None si rien n'a changé."""
    ligne = _devis(cursor, id_devis)
    if not ligne or ligne[0] in CODES_NOUVELLE_POLICE:
        return None
    code, libelle, id_old, numero, effet = ligne[:5]
    if id_old:
        cursor.execute(
            "SELECT 1 FROM stdcontrat WHERE iddevis = %s AND COALESCE(TRIM(numeropolice), '') <> '' LIMIT 1", [id_old])
        if cursor.fetchone():
            return None
    cursor.execute(
        """SELECT c.iddevis
           FROM stdcontrat c
           JOIN stddevis x ON x.iddevis = c.iddevis
           JOIN stdavenant a ON a.idavenant = c.idavenant
           WHERE TRIM(x.numerodevis) = %(numero)s AND x.iddevis <> %(devis)s AND COALESCE(TRIM(c.numeropolice), '') <> ''
             AND TRIM(a.codeavenant) = ANY(%(base)s) AND c.dateeffet::date <= %(effet)s
           ORDER BY (NOT %(renouvellement)s OR c.dateeffet::date < %(effet)s) DESC, c.dateeffet DESC, c.idcontrat DESC
           LIMIT 1""",
        # Renouvellement : la période précédente d'abord, avant un contrat de même effet
        {"numero": numero, "devis": id_devis, "base": list(CODES_BASE), "effet": effet, "renouvellement": code == "REN"},
    )
    trouve = cursor.fetchone()
    if not trouve:
        acte = f" ({libelle.lower()})" if libelle else ""
        date_effet = f" avant le {effet:%d/%m/%Y}" if effet else ""
        raise ValueError(
            f"Le devis {numero}{acte} ne retrouve pas le contrat dont il reprend le numéro de police : aucun contrat confirmé "
            f"de cette affaire{date_effet}. Faites ce mouvement depuis la fiche du contrat."
        )
    cursor.execute("UPDATE stddevis SET idoldhist = %s WHERE iddevis = %s", [trouve[0], id_devis])
    return trouve[0]


def verifier_code_intermediaire(cursor, id_devis):
    """Affaire nouvelle, remplacement, transfert : le numéro de police commence par le code du cabinet chez la compagnie ; sans ce
    code, sp_generer_numero_police rendrait une police vide."""
    ligne = _devis(cursor, id_devis)
    if not ligne or ligne[0] not in CODES_NOUVELLE_POLICE:
        return
    id_intermediaire, id_compagnie = ligne[5], ligne[6]
    cursor.execute(
        """SELECT 1 FROM stdintermediairecompagnie
           WHERE idintermediaire = %s AND idcompagnie = %s AND COALESCE(TRIM(codeintermediaire), '') <> ''""",
        [id_intermediaire, id_compagnie],
    )
    if cursor.fetchone():
        return
    cursor.execute("SELECT TRIM(raisonsociale) FROM stdcompagnie WHERE idcompagnie = %s", [id_compagnie])
    compagnie = (cursor.fetchone() or ["cette compagnie"])[0] or "cette compagnie"
    raise ValueError(
        f"Le cabinet n'a pas de code intermédiaire chez {compagnie} : le numéro de police ne peut pas être attribué. "
        "Renseignez ce code avant de confirmer."
    )
