"""
Individuelle Accidents : nom d'un assuré corrigé sur un devis (demande du 2026-12-14 : « après importation de fichier on doit
pouvoir modifier le nom d'un membre ou retirer un membre »).

L'assuré d'une ligne de devis est une fiche client (matricule = n° de fiche sur 20 chiffres). Corriger son nom ne change que ce
devis :
- une fiche existe déjà à ce nom et à cette date de naissance : la ligne la reprend ;
- la fiche ne sert qu'à ce devis (cas d'un import) : elle est corrigée ;
- elle sert ailleurs (autre devis, contrat, souscripteur, adhérent...) : elle reste telle quelle, la ligne reçoit une nouvelle
  fiche avec les mêmes coordonnées et bénéficiaires.
Le nom n'entre pas dans le tarif : la ligne garde ses primes, et ses montants exacts (fichier, renouvellement) la suivent.
"""

from customer.fusion import liens_presents

from .ia_montants_imposes import deplacer


def matricule_ia(id_assure):
    """Lien assuré - ligne de devis ou de contrat IA (sp_enregistrement_assure_ia)."""
    return str(int(id_assure)).rjust(20, "0")


def client_existant(cursor, nom, prenoms, date_naissance):
    """Fiche client aux mêmes nom, prénoms et date de naissance (clé unique posée par le déclencheur de stdclient,
    trg_clients_cle_unique) : reprise plutôt que recréée. Sans cela une personne déjà connue (assuré Santé MINENE
    incorporé en IA, ancien assuré, fiche archivée) faisait échouer l'enregistrement sur stdclient_cle_unique_key.
    Les fiches portant une CNI ont une autre clé : une nouvelle fiche reste possible pour elles."""
    cursor.execute(
        "SELECT idclient FROM stdclient WHERE cle_unique = 'COMP-' || LOWER(TRIM(%s)) || '|' || LOWER(TRIM(%s)) || '|' || %s::date::text "
        "ORDER BY idclient LIMIT 1",
        [nom, prenoms, date_naissance],
    )
    ligne = cursor.fetchone()
    return ligne[0] if ligne else 0


def fiche_partagee(cursor, id_assure, id_devis):
    """La fiche sert ailleurs que sur ce devis : autre devis, contrat, quittance, adhérent..., ou souscripteur de ce devis."""
    for table, colonne, _cle in liens_presents(cursor):
        if colonne == "idassure" and table in ("stdayantdroitia", "lephare_sauvegarde_part_ayant_droit_ia"):
            continue  # bénéficiaires de l'assuré lui-même
        ce_devis = " AND iddevis <> %s" if (table, colonne) == ("stddevis", "idassure") else ""
        cursor.execute(f'SELECT 1 FROM {table} WHERE "{colonne}" = %s{ce_devis} LIMIT 1',
                       [id_assure, id_devis] if ce_devis else [id_assure])
        if cursor.fetchone():
            return True
    matricule = matricule_ia(id_assure)
    cursor.execute(
        """SELECT 1 WHERE EXISTS (SELECT 1 FROM stddevisdetail WHERE matricule = %s AND iddevis <> %s)
                      OR EXISTS (SELECT 1 FROM stdcontratdetail WHERE matricule = %s)""",
        [matricule, id_devis, matricule],
    )
    return bool(cursor.fetchone())


def _copier_beneficiaires(cursor, ancienne, nouvelle):
    """Bénéficiaires de l'ancienne fiche repris par la nouvelle, sauf si elle en a déjà (ils sont rattachés à l'assuré)."""
    cursor.execute(
        """INSERT INTO stdayantdroitia (idassure, nomayantdroit, prenomsayantdroit, part, idqualiteayantdroit)
           SELECT %s, nomayantdroit, prenomsayantdroit, part, idqualiteayantdroit FROM stdayantdroitia
           WHERE idassure = %s AND NOT EXISTS (SELECT 1 FROM stdayantdroitia WHERE idassure = %s)
           ORDER BY idayantdroit""",
        [nouvelle, ancienne, nouvelle],
    )


def _nouvelle_fiche(cursor, ancienne, nom, prenoms, date_naissance):
    """Fiche au nom corrigé, avec les coordonnées de l'ancienne."""
    from customer.models import Client
    from .import_assures import insert_new_assure

    source = Client.objects.get(pk=ancienne)
    fiche = insert_new_assure({
        "Nom": nom, "Prenoms": prenoms, "DateNaissance": date_naissance, "LieuNaissance": source.LieuNaissance or "",
        "AdressePostale": source.Adresse1 or "", "AdresseGeographique": source.Adresse2 or "", "NumeroTelephone": source.Telephone or "",
        "NumeroMobile": source.Mobile or "", "Email": source.Email or "", "Fonction": source.Fonction or "",
    })
    cursor.execute("UPDATE stdclient SET idqualite = (SELECT idqualite FROM stdclient WHERE idclient = %s) WHERE idclient = %s",
                   [ancienne, fiche.IdClient])
    return fiche.IdClient


def corriger_nom(cursor, id_devis, id_assure, nom, prenoms, date_naissance):
    """Fiche de l'assuré au nom corrigé (n° de fiche), selon les trois cas décrits en tête de module."""
    nom, prenoms = " ".join(str(nom or "").split()).upper(), " ".join(str(prenoms or "").split()).upper()
    if not nom:
        raise ValueError("le nom est obligatoire.")
    cursor.execute("SELECT UPPER(TRIM(COALESCE(nom, ''))), UPPER(TRIM(COALESCE(prenoms, ''))), TRIM(COALESCE(cnipat, '')) "
                   "FROM stdclient WHERE idclient = %s FOR UPDATE", [id_assure])
    fiche = cursor.fetchone()
    if not fiche:
        raise ValueError("fiche client introuvable.")
    if (nom, prenoms) == fiche[:2]:
        return id_assure
    autre = client_existant(cursor, nom, prenoms, date_naissance)
    if autre == id_assure:
        autre = 0
    if not autre and fiche_partagee(cursor, id_assure, id_devis):
        autre = _nouvelle_fiche(cursor, id_assure, nom, prenoms, date_naissance)
    if autre:
        _copier_beneficiaires(cursor, id_assure, autre)
        return autre
    # Clé anti-doublon du nom recalculée par le déclencheur ; celle d'une pièce d'identité ne change pas
    cursor.execute("UPDATE stdclient SET nom = %s, prenoms = %s, datenaissance = %s, datemaj = NOW(), "
                   "cle_unique = CASE WHEN %s = '' THEN NULL ELSE cle_unique END WHERE idclient = %s",
                   [nom, prenoms, date_naissance, fiche[2], id_assure])
    return id_assure


def rattacher_ligne(cursor, id_devis, id_devis_detail, id_assure):
    """Ligne du devis passée sur la fiche de cet assuré, avec ses montants exacts. Renvoie True si la fiche a changé."""
    matricule = matricule_ia(id_assure)
    cursor.execute("SELECT TRIM(matricule) FROM stddevisdetail WHERE iddevisdetail = %s AND iddevis = %s", [id_devis_detail, id_devis])
    ancien = (cursor.fetchone() or [None])[0]
    if ancien is None or ancien.zfill(20) == matricule:
        return False
    cursor.execute("SELECT 1 FROM stddevisdetail WHERE iddevis = %s AND matricule = %s AND iddevisdetail <> %s", [id_devis, matricule, id_devis_detail])
    if cursor.fetchone():
        raise ValueError("cette personne figure déjà parmi les assurés du devis.")
    cursor.execute("UPDATE stddevisdetail SET matricule = %s WHERE iddevisdetail = %s", [matricule, id_devis_detail])
    # Contrat individuel : l'assuré est aussi celui de l'en-tête
    cursor.execute("UPDATE stddevis SET idassure = %s WHERE iddevis = %s AND NOT COALESCE(flotte, FALSE)", [id_assure, id_devis])
    deplacer(cursor, id_devis, ancien, matricule)
    return True
