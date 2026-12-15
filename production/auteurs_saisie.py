"""
Auteur de la saisie des devis et des contrats (demande du 2026-12-15 : « fais apparaître le nom de la personne qui l'a faite,
pas besoin de droit pour cela »). Visible par tous ceux qui voient le devis ou le contrat, au contraire du caissier d'un
encaissement (encaissements_police.py, droit encaissements.auteur).

L'auteur est stddevis.idoperateur, recopié sur le contrat par sp_confirmation_devis. Les procédures d'URANUS sp_creation_devis
(Automobile), sp_creation_devis_ia et sp_creation_devis_voyage, ainsi que la création MRH, ne l'écrivaient pas : signer_devis le
pose à la création. Pour les devis créés avant, il est retrouvé dans le journal d'audit quand il y figure.
"""

import logging

from django.db import DatabaseError, connection, transaction

from .encaissements_police import SQL_NOM_COMPTE

logger = logging.getLogger(__name__)

# Saisie Santé : l'identifiant journalisé y est celui d'une formule, d'un adhérent ou d'un affilié, pas toujours celui du devis
HORS_SANTE = "chemin NOT LIKE '/api/devissante/%%'"


def signer_devis(id_devis, id_utilisateur):
    """Auteur d'un devis qui vient d'être créé ; à ne pas appeler sur une modification. Un auteur déjà inscrit est gardé, et un
    échec ici ne fait pas perdre le devis enregistré."""
    if not id_devis or not id_utilisateur:
        return
    try:
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute(
                "UPDATE stddevis SET idoperateur = %s WHERE iddevis = %s AND COALESCE(idoperateur, 0) = 0",
                [id_utilisateur, id_devis],
            )
    except DatabaseError:
        logger.exception("Auteur du devis %s non enregistré", id_devis)


def _noms_comptes(cursor, identifiants):
    if not identifiants:
        return {}
    cursor.execute(f"SELECT u.id, {SQL_NOM_COMPTE} FROM account_uranususer u WHERE u.id = ANY(%s)", [sorted(identifiants)])
    return dict(cursor.fetchall())


def _auteurs_journalises(cursor, ids_devis):
    """{iddevis: compte} de la première opération de saisie journalisée. Seulement pour les devis créés depuis l'ouverture du
    journal : sur un devis plus ancien, la première opération connue peut être la modification d'un collègue."""
    if not ids_devis:
        return {}
    cursor.execute(
        f"""SELECT MIN(CASE WHEN objet_id ~ '^[0-9]+$' THEN objet_id::bigint END) FROM institutionnel_auditlogcima
            WHERE module = 'devis' AND action = 'devis.create' AND objet_type = 'devis' AND resultat = 'SUCCES' AND {HORS_SANTE}""",
        [],
    )
    premier = cursor.fetchone()[0]
    recents = [str(i) for i in ids_devis if premier and i >= premier]
    if not recents:
        return {}
    cursor.execute(
        f"""SELECT DISTINCT ON (objet_id) objet_id, utilisateur_id FROM institutionnel_auditlogcima
            WHERE objet_type = 'devis' AND objet_id = ANY(%s) AND action IN ('devis.create', 'devis.update')
              AND resultat = 'SUCCES' AND utilisateur_id IS NOT NULL AND {HORS_SANTE}
            ORDER BY objet_id, id""",
        [recents],
    )
    return {int(objet): compte for objet, compte in cursor.fetchall()}


def _confirmations(cursor, ids_devis):
    """{iddevis: compte} de la confirmation du devis en contrat, d'après le journal."""
    if not ids_devis:
        return {}
    cursor.execute(
        """SELECT DISTINCT ON (objet_id) objet_id, utilisateur_id FROM institutionnel_auditlogcima
           WHERE objet_type = 'devis' AND objet_id = ANY(%s) AND action = 'devis.validate' AND resultat = 'SUCCES'
             AND utilisateur_id IS NOT NULL
           ORDER BY objet_id, id DESC""",
        [[str(i) for i in ids_devis]],
    )
    return {int(objet): compte for objet, compte in cursor.fetchall()}


def auteurs(saisies, confirmations=False):
    """{clé: {"saisi_par", "confirme_par"}} pour [(clé, iddevis, idoperateur)], en quelques requêtes pour toute la page. Nom vide
    quand il n'a jamais été enregistré ; confirme_par seulement avec confirmations=True (contrats)."""
    saisies = list(saisies)
    if not saisies:
        return {}
    with connection.cursor() as cursor:
        journal = _auteurs_journalises(cursor, sorted({devis for _, devis, compte in saisies if devis and not compte}))
        valides = _confirmations(cursor, sorted({devis for _, devis, _ in saisies if devis})) if confirmations else {}
        comptes = {cle: (compte or journal.get(devis), valides.get(devis)) for cle, devis, compte in saisies}
        noms = _noms_comptes(cursor, {c for paire in comptes.values() for c in paire if c})
    return {
        cle: {"saisi_par": noms.get(saisi, ""), "confirme_par": noms.get(confirme, "")}
        for cle, (saisi, confirme) in comptes.items()
    }


def auteurs_devis(devis):
    return auteurs((d.pk, d.pk, d.idoperateur) for d in devis)


def auteurs_contrats(contrats):
    return auteurs(((c.pk, c.iddevis_id, c.idoperateur) for c in contrats), confirmations=True)
