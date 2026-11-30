"""
Correction d'un contrat par un fichier réimporté (Administration > Corrections > Corriger un contrat, onglet « Fichier »).

Demande du 2026-11-30 : « pour les branches de production où il y a importation de fichier, lors de la correction permets la
correction avec importation de fichier ». Branches concernées : flotte Automobile, Individuelle Accidents, Multirisque Habitation,
Santé (MINENE et classique) et Vie (AFA, retraite), dont l'écran importe la composition d'un fichier Excel.

1. Ouverture (motif obligatoire) : le devis du contrat redevient modifiable ; l'écran de la branche s'y ouvre et réimporte le
   fichier corrigé avec son import habituel, puis enregistre le devis comme d'habitude.
2. Confirmation du devis (bouton habituel, production.database.save_contract) : au lieu d'un nouveau contrat, le contrat d'origine
   est refait depuis le devis (sp_lephare_correction_contrat : objets assurés, garanties, montants, détail de quittance) puis sa
   quittance et le solde du client sont alignés (recalcul_contrat._aligner_quittance). Le contrat garde son numéro de police, sa
   quittance, ses encaissements et son historique ; refus si la nouvelle prime TTC est inférieure à l'encaissé.
3. Abandon : seulement si le devis n'a pas été modifié depuis l'ouverture (empreinte), le contrat restant alors tel quel.

Refus à l'ouverture : branche sans import, mouvement autre qu'une affaire nouvelle ou un renouvellement, contrat annulé, mouvement
plus récent ou devis d'avenant en cours sur la police, affaire antérieure (page Affaires antérieures), prime reversée à la compagnie,
commission réclamée ou payée, attestation éditée, certificats ou voyages de transport, sinistre déclaré. Les encaissements ne bloquent pas.

Package Oreole Santé (demande du 2026-11-30 : « prévoir l'option de changer le fichier dans une police déjà validée ») : ses trois polices
(Santé, IA, AFA) se corrigent ensemble. Leurs trois devis sont rouverts, l'écran Oreole Santé réimporte le classeur corrigé, et « Confirmer
et émettre » (sante/oreole.emettre) refait chacune des polices déjà émises par la même voie. Une IA ou une AFA émise ne se retire pas ainsi.
"""

import logging

from django.db import connection, transaction
from django.utils import timezone

from autorisations.journal import completer_audit
from autorisations.rbac import a_le_droit

from .recalcul_contrat import ErreurRecalcul, _aligner_quittance
from .renouvellement import MODULES, _lignes
from .suppression import CODES_BASE

logger = logging.getLogger(__name__)

# Produits dont l'écran importe la composition d'un fichier (Automobile : flotte seulement)
PRODUITS_IMPORT = {1: "flotte Automobile", 2: "Individuelle Accidents", 4: "Multirisque Habitation", 5: "Santé", 10: "Vie"}
OUVERTE, APPLIQUEE, ABANDONNEE = "OUVERTE", "APPLIQUEE", "ABANDONNEE"
# Droits de l'outil (comme l'ouverture et l'abandon, production/corrections.vue_correction_fichier)
DROIT_ACCES_CORRECTIONS, DROIT_CORRECTION = "corrections.view", "contrats.admin_update"


class ErreurCorrectionFichier(ValueError):
    """Refus affiché tel quel."""


class PermissionCorrectionFichier(ErreurCorrectionFichier):
    """Confirmation d'un devis en correction par un utilisateur sans les droits de l'outil de correction."""


def _contrat(cursor, id_contrat, verrou=False):
    lignes = _lignes(cursor, f"""
        SELECT c.idcontrat, c.iddevis, c.idquittance, c.idclient, c.idproduit, COALESCE(c.flotte, FALSE) AS flotte, c.numeropolice,
               c.numeropolicecompagnie, c.primettc, COALESCE(c.idcontratannulation, 0) AS annule, a.codeavenant,
               TRIM(a.libelleavenant) AS mouvement, q.numeroquittance, COALESCE(q.mt_encaisse, 0) AS encaisse, d.numerodevis,
               COALESCE(d.confirme, FALSE) AS devis_confirme, TRIM(COALESCE(p.libelleproduit, '')) AS produit
        FROM stdcontrat c
        JOIN stdavenant a ON a.idavenant = c.idavenant
        LEFT JOIN stdquittance q ON q.idquittance = c.idquittance
        LEFT JOIN stddevis d ON d.iddevis = c.iddevis
        LEFT JOIN stdproduit p ON p.idproduit = c.idproduit
        WHERE c.idcontrat = %s {"FOR UPDATE OF c" if verrou else ""}""", [id_contrat])
    return lignes[0] if lignes else None


def _existe(cursor, sql, params):
    cursor.execute(sql, params)
    return cursor.fetchone()


def correction_ouverte(cursor, id_devis=None, id_contrat=None):
    """Correction ouverte d'un devis ou d'un contrat, None sinon."""
    condition, valeur = ("iddevis", id_devis) if id_devis else ("idcontrat", id_contrat)
    lignes = _lignes(cursor, f"""
        SELECT id, idcontrat, iddevis, motif, numeropolice, numeroquittance, empreinte, ttcavant, idouvertpar, dateouverture
        FROM lephare_correction_contrat WHERE {condition} = %s AND statut = %s ORDER BY id DESC LIMIT 1""", [valeur, OUVERTE])
    return lignes[0] if lignes else None


def blocages(cursor, c, a_l_ouverture=True, oreole=False):
    """Ce qui empêche de corriger le contrat par un fichier (liste vide : correction possible). oreole : police d'un package Oreole
    Santé corrigé en entier (les trois polices ensemble)."""
    id_contrat, id_devis, police = c["idcontrat"], c["iddevis"], (c["numeropolice"] or "").strip()
    liste = []
    if c["idproduit"] not in PRODUITS_IMPORT or (c["idproduit"] == 1 and not c["flotte"]):
        liste.append("Cette branche ne s'importe pas d'un fichier : corrigez le contrat champ par champ.")
        return liste
    if c["codeavenant"] not in CODES_BASE:
        liste.append(f"Mouvement « {c['mouvement'].lower()} » : seule une affaire nouvelle ou un renouvellement se corrige par un fichier.")
    if c["annule"]:
        liste.append("Ce contrat a été annulé ou résilié.")
    if a_l_ouverture and c["devis_confirme"] is False:
        liste.append("Le devis de ce contrat n'est pas confirmé : une correction est peut-être déjà en cours.")
    if _existe(cursor, "SELECT 1 FROM lephare_reprise WHERE idcontrat = %s LIMIT 1", [id_contrat]):
        liste.append("Affaire antérieure : elle se corrige depuis la page Affaires antérieures.")
    if not oreole and _est_oreole(cursor, id_devis):
        liste.append("Package Oreole Santé : ses trois polices se corrigent ensemble.")
    recent = _lignes(cursor, """
        SELECT TRIM(a.libelleavenant) AS mouvement, c.dateeffet::date AS effet FROM stdcontrat c JOIN stdavenant a ON a.idavenant = c.idavenant
        WHERE TRIM(c.numeropolice) = %s AND c.idcontrat > %s ORDER BY c.idcontrat DESC LIMIT 1""", [police, id_contrat])
    if recent:
        liste.append(f"Un mouvement plus récent existe sur cette police ({recent[0]['mouvement'].lower()} du {recent[0]['effet']:%d/%m/%Y}).")
    enfant = _existe(cursor, """SELECT numerodevis FROM stddevis WHERE idoldhist = %s AND iddevis <> %s
                                AND NOT COALESCE(confirme, FALSE) AND NOT COALESCE(archive, FALSE) LIMIT 1""", [id_devis, id_devis])
    if enfant:
        liste.append(f"Le devis d'avenant ou de renouvellement {enfant[0]} est en cours sur ce contrat.")
    if c["idquittance"]:
        q = c["idquittance"]
        if _existe(cursor, """SELECT 1 FROM std_detail_reclamation_commission WHERE quittance_id = %(q)s
                              UNION ALL SELECT 1 FROM std_detail_paiement_commission WHERE quittance_id = %(q)s LIMIT 1""", {"q": q}):
            liste.append("La commission de cette quittance a été réclamée ou payée.")
        if _existe(cursor, """SELECT 1 FROM stddetailreversement dr JOIN stddetailencaissement de ON de.iddetailencaissement = dr.iddetailencaissement
                              WHERE de.numeroquittance = %s LIMIT 1""", [c["numeroquittance"]]):
            liste.append(f"La prime de la quittance {c['numeroquittance']} a été reversée à la compagnie.")
    attestation = _existe(cursor, """SELECT TRIM(attestation) FROM stdcontratdetail
                                     WHERE idcontrat = %s AND TRIM(COALESCE(attestation, '')) <> '' LIMIT 1""", [id_contrat])
    if attestation:
        liste.append(f"L'attestation {attestation[0]} a été éditée sur ce contrat.")
    if _existe(cursor, """SELECT 1 FROM stdimportationcertificatdevis WHERE iddevis = %(d)s
                          UNION ALL SELECT 1 FROM lephare_transport_voyage WHERE idcontrat = %(c)s LIMIT 1""", {"d": id_devis, "c": id_contrat}):
        liste.append("Des certificats ou des voyages de transport sont enregistrés sur cette police.")
    if _existe(cursor, "SELECT 1 FROM institutionnel_sinistredelegue WHERE police_num IN (%s, %s) LIMIT 1",
               [police, (c["numeropolicecompagnie"] or police).strip()]):
        liste.append("Un sinistre est déclaré sur cette police.")
    return liste


def _est_oreole(cursor, id_devis):
    return bool(_existe(cursor, """SELECT 1 FROM lephare_oreole_package WHERE %(d)s IN (iddevis_sante, iddevis_ia, iddevis_afa) LIMIT 1""",
                        {"d": id_devis}))


def _package(cursor, id_contrat):
    """Package Oreole Santé d'un contrat Santé, IA ou AFA, None hors Oreole Santé."""
    from sante.oreole import package_du_contrat

    return package_du_contrat(cursor, id_contrat)


def _contrats_du_package(cursor, package, verrou=False):
    """Polices émises du package (Santé d'abord), chacune avec son libellé."""
    contrats = []
    for cle, libelle in (("iddevis_sante", "Santé"), ("iddevis_ia", "IA"), ("iddevis_afa", "AFA")):
        if not package.get(cle):
            continue
        cursor.execute("""SELECT idcontrat FROM stdcontrat WHERE iddevis = %s AND COALESCE(idcontratannulation, 0) = 0
                          ORDER BY idcontrat DESC LIMIT 1""", [package[cle]])
        ligne = cursor.fetchone()
        if ligne:
            contrats.append((libelle, _contrat(cursor, ligne[0], verrou=verrou)))
    return contrats


def _route(c, package=None):
    """Écran où le devis rouvert se corrige."""
    if package:
        return f"/user/quotes/oreole-sante/nouveau?edit={package['iddevis_sante']}"
    return f"/user/quotes/{MODULES.get(c['idproduit'])}?edit={c['iddevis']}"


def empreinte(cursor, id_devis):
    """État du devis (montants, objets assurés, garanties, personnes Santé et AFA) résumé en une empreinte."""
    cursor.execute("""
        SELECT md5(concat_ws('|',
            (SELECT concat_ws(';', primenette, accessoire, taxe, primettc, primeannuelle) FROM stddevis WHERE iddevis = %(d)s),
            (SELECT string_agg(concat_ws(';', iddevisdetail, matricule, primenette, primeannuelle, idoffre), ',' ORDER BY iddevisdetail)
             FROM stddevisdetail WHERE iddevis = %(d)s),
            (SELECT string_agg(concat_ws(';', g.iddevisdet, g.idgarantie, g.acquise, g.capital, g.primenette), ',' ORDER BY g.iddevisdet, g.idgarantie)
             FROM stddevisdetgarantie g JOIN stddevisdetail x ON x.iddevisdetail = g.iddevisdet WHERE x.iddevis = %(d)s),
            (SELECT string_agg(concat_ws(';', idaffilie, nom, prenom, datenaissance, lien), ',' ORDER BY idaffilie)
             FROM stdaffilie WHERE iddevis = %(d)s)))""", {"d": id_devis})
    return cursor.fetchone()[0]


def _module(c):
    return MODULES.get(c["idproduit"])


def etat(id_contrat):
    """Onglet « Fichier » : branche, correction possible ou non (et pourquoi), correction ouverte."""
    with connection.cursor() as cursor:
        c = _contrat(cursor, id_contrat)
        if not c:
            raise ErreurCorrectionFichier("Contrat introuvable.")
        package = _package(cursor, id_contrat)
        if package:
            return _etat_package(cursor, package)
        ouverte = correction_ouverte(cursor, id_contrat=id_contrat)
        refus = [] if ouverte else blocages(cursor, c)
        return {
            "IdContrat": id_contrat, "IdDevis": c["iddevis"], "NumeroDevis": c["numerodevis"], "NumeroPolice": c["numeropolice"],
            "Module": _module(c), "Route": _route(c), "Branche": PRODUITS_IMPORT.get(c["idproduit"], c["produit"]),
            "Importable": c["idproduit"] in PRODUITS_IMPORT and (c["idproduit"] != 1 or c["flotte"]),
            "Blocages": refus,
            "Correction": None if not ouverte else {
                "Id": ouverte["id"], "Motif": ouverte["motif"], "DateOuverture": ouverte["dateouverture"].isoformat() if ouverte["dateouverture"] else None,
                "TtcAvant": float(ouverte["ttcavant"] or 0), "Modifiee": empreinte(cursor, c["iddevis"]) != ouverte["empreinte"],
            },
        }


def _etat_package(cursor, package):
    contrats = _contrats_du_package(cursor, package)
    if not contrats or contrats[0][0] != "Santé":
        raise ErreurCorrectionFichier("Police Santé du package introuvable.")
    sante = contrats[0][1]
    ouvertes = [(libelle, c, correction_ouverte(cursor, id_devis=c["iddevis"])) for libelle, c in contrats]
    ouvertes = [(libelle, c, o) for libelle, c, o in ouvertes if o]
    refus = []
    if not ouvertes:
        for libelle, c in contrats:
            refus += [f"Police {libelle} : {r}" for r in blocages(cursor, c, oreole=True)]
    premiere = ouvertes[0][2] if ouvertes else None
    return {
        "IdContrat": sante["idcontrat"], "IdDevis": sante["iddevis"], "NumeroDevis": sante["numerodevis"], "NumeroPolice": sante["numeropolice"],
        "Module": "oreole-sante", "Route": _route(sante, package), "Branche": "Oreole Santé", "Importable": True, "Package": True,
        "Polices": [{"Produit": libelle, "NumeroPolice": c["numeropolice"]} for libelle, c in contrats],
        "Blocages": refus,
        "Correction": None if not premiere else {
            "Id": premiere["id"], "Motif": premiere["motif"],
            "DateOuverture": premiere["dateouverture"].isoformat() if premiere["dateouverture"] else None,
            "TtcAvant": float(sum((o["ttcavant"] or 0) for _l, _c, o in ouvertes)),
            "Modifiee": any(empreinte(cursor, c["iddevis"]) != o["empreinte"] for _l, c, o in ouvertes),
        },
    }


def _ouvrir_package(request, package, motif):
    with transaction.atomic(), connection.cursor() as cursor:
        contrats = _contrats_du_package(cursor, package, verrou=True)
        if not contrats or contrats[0][0] != "Santé":
            raise ErreurCorrectionFichier("Police Santé du package introuvable.")
        if any(correction_ouverte(cursor, id_devis=c["iddevis"]) for _l, c in contrats):
            raise ErreurCorrectionFichier("Une correction par fichier est déjà ouverte sur ce package : continuez-la.")
        refus = [f"Police {libelle} : {r}" for libelle, c in contrats for r in blocages(cursor, c, oreole=True)]
        if refus:
            raise ErreurCorrectionFichier(" ".join(refus))
        for _libelle, c in contrats:
            cursor.execute(
                """INSERT INTO lephare_correction_contrat (idcontrat, iddevis, statut, motif, numeropolice, numeroquittance, empreinte, ttcavant,
                                                          idouvertpar, dateouverture)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, NOW())""",
                [c["idcontrat"], c["iddevis"], OUVERTE, motif, c["numeropolice"] or "", c["numeroquittance"] or "", empreinte(cursor, c["iddevis"]),
                 c["primettc"] or 0, request.user.id])
            cursor.execute("UPDATE stddevis SET confirme = FALSE WHERE iddevis = %s", [c["iddevis"]])
            cursor.execute("UPDATE stdnumerosaisiesante SET saisieencours = TRUE, datemaj = CURRENT_TIMESTAMP WHERE iddevis = %s", [c["iddevis"]])
    sante = contrats[0][1]
    polices = ", ".join(libelle for libelle, _c in contrats)
    completer_audit(request, module="corrections", action="corrections.contrat_fichier", objet_type="contrat", objet_id=sante["idcontrat"],
                    motif=motif, description=f"Oreole Santé, police {sante['numeropolice']} : correction par fichier ouverte ({polices})",
                    avant={"PrimeTtc": float(sum((c["primettc"] or 0) for _l, c in contrats))})
    return {"IdDevis": sante["iddevis"], "Module": "oreole-sante", "Route": _route(sante, package), "NumeroPolice": sante["numeropolice"],
            "Message": f"Correction ouverte : le package {sante['numerodevis']} s'ouvre dans l'écran Oreole Santé."}


def _abandonner_package(request, package, motif):
    with transaction.atomic(), connection.cursor() as cursor:
        contrats = _contrats_du_package(cursor, package, verrou=True)
        ouvertes = [(c, correction_ouverte(cursor, id_devis=c["iddevis"])) for _l, c in contrats]
        ouvertes = [(c, o) for c, o in ouvertes if o]
        if not ouvertes:
            raise ErreurCorrectionFichier("Aucune correction par fichier n'est ouverte sur ce package.")
        if any(empreinte(cursor, c["iddevis"]) != o["empreinte"] for c, o in ouvertes):
            raise ErreurCorrectionFichier("Le package a été modifié depuis l'ouverture : émettez-le pour appliquer la correction aux polices, "
                                          "ou réimportez le fichier d'origine avant d'abandonner.")
        for c, o in ouvertes:
            cursor.execute("UPDATE stddevis SET confirme = TRUE WHERE iddevis = %s", [c["iddevis"]])
            cursor.execute("UPDATE stdnumerosaisiesante SET saisieencours = FALSE, datemaj = CURRENT_TIMESTAMP WHERE iddevis = %s AND saisieencours",
                           [c["iddevis"]])
            cursor.execute("""UPDATE lephare_correction_contrat SET statut = %s, idfermepar = %s, datefermeture = NOW(),
                                     motif = motif || ' / abandon : ' || %s WHERE id = %s""", [ABANDONNEE, request.user.id, motif, o["id"]])
    sante = contrats[0][1]
    completer_audit(request, module="corrections", action="corrections.contrat_fichier", objet_type="contrat", objet_id=sante["idcontrat"],
                    motif=motif, description=f"Oreole Santé, police {sante['numeropolice']} : correction par fichier abandonnée, polices inchangées")
    return {"Message": f"Correction abandonnée : les polices du package {sante['numeropolice']} sont inchangées."}


def ouvrir(request, id_contrat, motif):
    with connection.cursor() as cursor:
        package = _package(cursor, id_contrat)
    if package:
        return _ouvrir_package(request, package, motif)
    with transaction.atomic(), connection.cursor() as cursor:
        c = _contrat(cursor, id_contrat, verrou=True)
        if not c:
            raise ErreurCorrectionFichier("Contrat introuvable.")
        if correction_ouverte(cursor, id_contrat=id_contrat):
            raise ErreurCorrectionFichier("Une correction par fichier est déjà ouverte sur ce contrat : continuez-la.")
        refus = blocages(cursor, c)
        if refus:
            raise ErreurCorrectionFichier(" ".join(refus))
        cursor.execute(
            """INSERT INTO lephare_correction_contrat (idcontrat, iddevis, statut, motif, numeropolice, numeroquittance, empreinte, ttcavant,
                                                      idouvertpar, dateouverture)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, NOW()) RETURNING id""",
            [id_contrat, c["iddevis"], OUVERTE, motif, c["numeropolice"] or "", c["numeroquittance"] or "", empreinte(cursor, c["iddevis"]),
             c["primettc"] or 0, request.user.id])
        id_correction = cursor.fetchone()[0]
        # Devis de nouveau modifiable dans l'écran de sa branche (import compris) ; saisie Santé rouverte
        cursor.execute("UPDATE stddevis SET confirme = FALSE WHERE iddevis = %s", [c["iddevis"]])
        cursor.execute("UPDATE stdnumerosaisiesante SET saisieencours = TRUE, datemaj = CURRENT_TIMESTAMP WHERE iddevis = %s", [c["iddevis"]])
    completer_audit(request, module="corrections", action="corrections.contrat_fichier", objet_type="contrat", objet_id=id_contrat, motif=motif,
                    description=f"Police {c['numeropolice']} : correction par fichier ouverte (devis {c['numerodevis']} rouvert)",
                    avant={"PrimeTtc": float(c["primettc"] or 0)})
    return {"Id": id_correction, "IdDevis": c["iddevis"], "Module": _module(c), "Route": _route(c), "NumeroPolice": c["numeropolice"],
            "Message": f"Correction ouverte : le devis {c['numerodevis']} s'ouvre dans l'écran de sa branche."}


def abandonner(request, id_contrat, motif):
    with connection.cursor() as cursor:
        package = _package(cursor, id_contrat)
    if package:
        return _abandonner_package(request, package, motif)
    with transaction.atomic(), connection.cursor() as cursor:
        c = _contrat(cursor, id_contrat, verrou=True)
        ouverte = correction_ouverte(cursor, id_contrat=id_contrat) if c else None
        if not ouverte:
            raise ErreurCorrectionFichier("Aucune correction par fichier n'est ouverte sur ce contrat.")
        if empreinte(cursor, c["iddevis"]) != ouverte["empreinte"]:
            raise ErreurCorrectionFichier("Le devis a été modifié depuis l'ouverture : confirmez-le pour appliquer la correction au contrat, "
                                          "ou réimportez le fichier d'origine avant d'abandonner.")
        cursor.execute("UPDATE stddevis SET confirme = TRUE WHERE iddevis = %s", [c["iddevis"]])
        cursor.execute("UPDATE stdnumerosaisiesante SET saisieencours = FALSE, datemaj = CURRENT_TIMESTAMP WHERE iddevis = %s AND saisieencours",
                       [c["iddevis"]])
        cursor.execute("""UPDATE lephare_correction_contrat SET statut = %s, idfermepar = %s, datefermeture = NOW(),
                                 motif = motif || ' / abandon : ' || %s WHERE id = %s""", [ABANDONNEE, request.user.id, motif, ouverte["id"]])
    completer_audit(request, module="corrections", action="corrections.contrat_fichier", objet_type="contrat", objet_id=id_contrat, motif=motif,
                    description=f"Police {c['numeropolice']} : correction par fichier abandonnée, contrat inchangé")
    return {"Message": f"Correction abandonnée : le contrat {c['numeropolice']} est inchangé."}


def disponible(cursor):
    """Migration production 0233 appliquée (table des corrections et sp_lephare_correction_contrat) ?"""
    cursor.execute("SELECT to_regclass('public.lephare_correction_contrat') IS NOT NULL")
    return bool(cursor.fetchone()[0])


def appliquer(cursor, id_devis, utilisateur=None):
    """Confirmation d'un devis en correction (vue confirmationdevis) : le contrat d'origine est refait depuis le devis. Retour :
    id du contrat corrigé, ou None si aucune correction n'est ouverte sur ce devis (confirmation habituelle)."""
    if not disponible(cursor):
        return None
    ouverte = correction_ouverte(cursor, id_devis=id_devis)
    if not ouverte:
        return None
    # La confirmation réécrit un contrat émis : droits de l'outil de correction exigés, pas seulement celui de confirmer un devis
    if utilisateur is None or not (a_le_droit(utilisateur, DROIT_CORRECTION) and a_le_droit(utilisateur, DROIT_ACCES_CORRECTIONS)):
        raise PermissionCorrectionFichier(
            f"Ce devis corrige le contrat {ouverte['numeropolice']} : sa confirmation est réservée aux utilisateurs habilités à "
            "corriger les contrats (Administration > Corrections).")
    c = _contrat(cursor, ouverte["idcontrat"], verrou=True)
    if not c or c["iddevis"] != id_devis:
        raise ErreurCorrectionFichier("Contrat de la correction introuvable.")
    refus = blocages(cursor, c, a_l_ouverture=False, oreole=_est_oreole(cursor, id_devis))
    if refus:
        raise ErreurCorrectionFichier("Correction impossible : " + " ".join(refus))
    cursor.execute("CALL sp_lephare_correction_contrat(%s, %s, %s)", [id_devis, c["idcontrat"], ""])
    try:
        _aligner_quittance(cursor, c["idcontrat"])
    except ErreurRecalcul as erreur:
        raise ErreurCorrectionFichier(str(erreur)) from erreur
    cursor.execute("SELECT primettc FROM stdcontrat WHERE idcontrat = %s", [c["idcontrat"]])
    ttc = cursor.fetchone()[0]
    cursor.execute("""UPDATE lephare_correction_contrat SET statut = %s, ttcapres = %s, idfermepar = %s, datefermeture = %s
                      WHERE id = %s""", [APPLIQUEE, ttc, getattr(utilisateur, "id", None), timezone.now(), ouverte["id"]])
    logger.info("Correction par fichier appliquée : contrat %s, devis %s, TTC %s -> %s", c["idcontrat"], id_devis, ouverte["ttcavant"], ttc)
    return c["idcontrat"]


def correction_du_devis(id_devis):
    """Bandeau des écrans de branche : correction ouverte sur ce devis (police, date, motif), None sinon."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT to_regclass('public.lephare_correction_contrat') IS NOT NULL")
        if not cursor.fetchone()[0]:
            return None
        ouverte = correction_ouverte(cursor, id_devis=id_devis)
        if not ouverte:
            return None
        return {"IdContrat": ouverte["idcontrat"], "NumeroPolice": ouverte["numeropolice"], "NumeroQuittance": ouverte["numeroquittance"],
                "Motif": ouverte["motif"], "DateOuverture": ouverte["dateouverture"].isoformat() if ouverte["dateouverture"] else None}
