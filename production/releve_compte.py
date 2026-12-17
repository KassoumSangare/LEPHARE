"""
Relevé de compte d'un client, au format du relevé OREOLE remis au client quand un devis Dommages est
confirmé (document reçu le 2026-10-08 : relevé STEP BY STEP du 13/01/2026, 13 cautions NSIA) : une ligne
par quittance — période, branche, opération (« Assurance CAUTION - Police N°… »), prime TTC,
encaissement, solde — et la compagnie à l'ordre de laquelle le chèque est établi.

Lignes proposées : la quittance du contrat demandé, puis les quittances non soldées du même client
(contrats non annulés, toutes branches), les plus anciennes d'abord ; l'écran laisse choisir celles à
imprimer. Encaissement = montant encaissé de la quittance (mt_encaisse), comme le dossier client 360°.
"""

from datetime import datetime

from .reste_encaissement import reste_a_encaisser, sql_reste

ID_PRODUIT_DOMMAGES = 9
ID_AVENANT_AFFAIRE_NOUVELLE = 1


def _iso(valeur):
    if valeur is None:
        return None
    if isinstance(valeur, datetime):
        valeur = valeur.date()
    return valeur.isoformat()


def _montant(valeur):
    return int(round(float(valeur or 0)))


def _sans_prefixe(libelle):
    """« ASSURANCE CAUTION » → « CAUTION » (le relevé écrit « Assurance CAUTION »)."""
    libelle = " ".join(str(libelle or "").split()).upper()
    return libelle[len("ASSURANCE "):] if libelle.startswith("ASSURANCE ") else libelle


def releve_compte(cursor, idcontrat):
    """Client du contrat et lignes proposées pour son relevé (None si le contrat n'existe pas)."""
    cursor.execute(
        """
        SELECT c.idclient, TRIM(COALESCE(cl.nom, '') || ' ' || COALESCE(cl.prenoms, ''))
        FROM stdcontrat c LEFT JOIN stdclient cl ON cl.idclient = c.idclient
        WHERE c.idcontrat = %s
        """,
        [idcontrat],
    )
    client = cursor.fetchone()
    if not client:
        return None
    # Quittances non soldées : un reliquat de moins de 5 F compte comme soldé
    cursor.execute(
        f"""
        SELECT c.idcontrat, c.numeropolice, c.numeropolicecompagnie, c.idproduit, p.libelleproduit, cat.libelle,
               c.idavenant, a.textemouvement, q.idquittance, q.numeroquittance,
               COALESCE(q.dateeffet, c.dateeffet), COALESCE(q.dateexpiration, c.dateexpiration),
               COALESCE(q.primettc, c.primettc), COALESCE(q.mt_encaisse, 0),
               c.idcompagnie, co.raisonsociale, doc.ordrecheque
        FROM stdcontrat c
        LEFT JOIN stdquittance q ON q.idquittance = c.idquittance
        LEFT JOIN stdproduit p ON p.idproduit = c.idproduit
        LEFT JOIN stdavenant a ON a.idavenant = c.idavenant
        LEFT JOIN stdcompagnie co ON co.idcompagnie = c.idcompagnie
        LEFT JOIN lephare_compagnie_document doc ON doc.idcompagnie = c.idcompagnie
        LEFT JOIN LATERAL (
            SELECT t.libelle FROM stdcontratdetail cd JOIN stdtarif t ON t.idtarif = cd.idtarif
            WHERE cd.idcontrat = c.idcontrat ORDER BY cd.idcontratdetail LIMIT 1
        ) cat ON c.idproduit = %s
        WHERE c.idclient = %s AND COALESCE(c.idcontratannulation, 0) = 0
          AND (c.idcontrat = %s
               OR (q.idquittance IS NOT NULL AND q.primettc > 0 AND {sql_reste()} > 0))
        ORDER BY COALESCE(q.dateeffet, c.dateeffet), c.idcontrat
        """,
        [ID_PRODUIT_DOMMAGES, client[0], idcontrat],
    )
    lignes = []
    for (id_contrat, police, police_cie, id_produit, produit, categorie, id_avenant, mouvement, id_quittance,
         numero_quittance, effet, expiration, ttc, encaisse, id_compagnie, compagnie, ordre) in cursor.fetchall():
        branche = _sans_prefixe(categorie if id_produit == ID_PRODUIT_DOMMAGES and categorie else produit)
        numero = (police_cie or "").strip() or police or ""
        operation = f"Assurance {branche} - Police N°{numero}"
        if id_avenant and id_avenant != ID_AVENANT_AFFAIRE_NOUVELLE and mouvement:
            operation += f" ({str(mouvement).strip().capitalize()})"
        solde = _montant(reste_a_encaisser(ttc, encaisse))
        ttc, encaisse = _montant(ttc), _montant(encaisse)
        lignes.append({
            "IdContrat": id_contrat,
            "IdQuittance": id_quittance,
            "NumeroQuittance": numero_quittance or "",
            "NumeroPolice": numero,
            "NumeroPoliceCabinet": police or "",
            "Produit": produit or "",
            "Branche": branche.capitalize(),
            "Operation": operation,
            "DateEffet": _iso(effet),
            "DateExpiration": _iso(expiration),
            "PrimeTtc": ttc,
            "Encaissement": encaisse,
            "Solde": solde,
            "IdCompagnie": id_compagnie,
            "Compagnie": compagnie or "",
            # « Chèque à l'ordre de » : réglé par compagnie (Compagnies partenaires > Documents imprimés)
            "OrdreCheque": (ordre or "").strip() or compagnie or "",
            "ContratCourant": id_contrat == idcontrat,
        })
    return {"IdContrat": idcontrat, "Client": {"IdClient": client[0], "Nom": client[1]}, "Lignes": lignes}


# ------------------------------------------------------------------ extrait de compte d'un client (fiche client)
# Demande du 2026-12-03 : « dans la partie clientèle on doit pouvoir tirer le relevé de compte d'un client », modèle OREOLE
# « EXTRAIT DE COMPTE » (AFRICA FORWARDING SERVICES, période 2027, fait le 01/12/2026) : par ligne, période, opération
# (« Renouvellement police Multirisque Professionnelle N°… », « Incorporation Imma AB994LC police N°… » sous « Automobile »),
# débit, crédit, solde et nature de l'encaissement ; total. Le modèle porte des polices émises et des numéros de devis
# (renouvellements de la période proposés avant leur émission).
# Lignes proposées pour la période [du, au] :
#  - quittances des contrats du client (non annulés, prime TTC positive) dont la période croise celle du relevé, et
#    quittances plus anciennes non soldées ; débit = prime TTC, crédit = encaissé (mt_encaisse), solde = reste dû ;
#  - devis non confirmés ni archivés du client dont la période croise celle du relevé : renouvellements et incorporations
#    retenus d'office, autres devis proposés sans être cochés (cotations non acceptées).

ACTES = {"AFN": "Affaire nouvelle", "REN": "Renouvellement", "INC": "Incorporation", "RET": "Retrait", "MOD": "Modification",
         "CHV": "Changement de véhicule", "CHI": "Changement d'immatriculation", "CHN": "Changement de nom",
         "ANA": "Annulation d'attestation", "RES": "Résiliation", "SUS": "Suspension",
         "REV": "Remise en vigueur", "PRG": "Prorogation"}
DEVIS_RETENUS = ("REN", "INC")
ACTES_VEHICULES = ("INC", "RET", "CHV", "CHI")
ID_PRODUIT_AUTO = 1
# Branche imprimée : nom du produit, ou catégorie du contrat quand elle distingue la garantie (MRP, RC, Dommages)
BRANCHES = {1: "Automobile", 2: "Individuelle Accidents", 3: "Assurance Voyage", 4: "Multirisque Habitation", 5: "Santé",
            6: "Transport", 10: "Vie"}
PRODUITS_PAR_CATEGORIE = (7, 8, 9)
SIGLES = {"RC", "IA", "MRH", "MRP", "TPV", "TPM", "VTC", "CGA", "MINENE", "AFA", "CI", "P/C"}
PETITS_MOTS = {"DE", "DU", "DES", "LA", "LE", "LES", "ET", "POUR", "AU", "AUX", "D'", "L'", "A", "EN", "SUR"}


def _casse(libelle):
    """« RC PROFESSIONNELLE » → « RC Professionnelle », « MULTIRISQUE PROFESSIONNELLE » → « Multirisque Professionnelle »."""
    mots = " ".join(str(libelle or "").split()).upper().split(" ")
    sortie = []
    for i, mot in enumerate(mots):
        nu = mot.strip("()")
        if nu in SIGLES:
            sortie.append(mot)
        elif i and nu in PETITS_MOTS:
            sortie.append(mot.lower())
        else:
            sortie.append(mot.capitalize())
    return " ".join(sortie).strip()


def _branche(id_produit, produit, categorie):
    if id_produit in PRODUITS_PAR_CATEGORIE and categorie:
        return _casse(_sans_prefixe(categorie))
    return BRANCHES.get(id_produit) or _casse(_sans_prefixe(produit))


def _acte(code, libelle):
    code = (code or "").strip().upper()
    return ACTES.get(code) or (str(libelle or "").strip().capitalize() if libelle else "Émission")


def _precision(id_produit, code, flotte, immatriculations, nombre):
    """« Imma AB994LC » d'une incorporation ou d'un retrait de véhicule, « flotte » d'un renouvellement de flotte."""
    code = (code or "").strip().upper()
    if id_produit == ID_PRODUIT_AUTO and code in ACTES_VEHICULES and nombre:
        return f"Imma {immatriculations}" if nombre <= 3 else f"{nombre} véhicules"
    if id_produit == ID_PRODUIT_AUTO and flotte:
        return "flotte"
    return ""


def _operations(acte, precision, branche, numero):
    debut = " ".join(p for p in (acte, precision) if p)
    return (f"{debut} police {branche} N°{numero}", f"{debut} police N°{numero}")


SQL_CATEGORIE = """
    LEFT JOIN LATERAL (
        SELECT t.libelle FROM {detail} x JOIN stdtarif t ON t.idtarif = x.idtarif
        WHERE x.{cle} = {alias}.{cle} ORDER BY x.{ident} LIMIT 1
    ) cat ON {alias}.idproduit IN (7, 8, 9)
    LEFT JOIN LATERAL (
        SELECT string_agg(DISTINCT TRIM(x.matricule), ', ') AS immatriculations, COUNT(DISTINCT TRIM(x.matricule)) AS nombre
        FROM {detail} x WHERE x.{cle} = {alias}.{cle} AND TRIM(COALESCE(x.matricule, '')) <> ''
    ) imm ON {alias}.idproduit = 1 AND av.codeavenant IN ('INC', 'RET', 'CHV', 'CHI')"""

SQL_NATURE = """
    LEFT JOIN LATERAL (
        SELECT string_agg(DISTINCT CASE
                   WHEN TRIM(COALESCE(e.numerocheque, '')) <> ''
                   THEN TRIM(m.libellemodepaiement) || ' n° ' || TRIM(e.numerocheque) || COALESCE(' ' || NULLIF(TRIM(b.libelle), ''), '')
                   ELSE TRIM(m.libellemodepaiement) END, ', ') AS nature
        FROM stddetailencaissement de
        JOIN stdencaissement e ON e.idencaissement = de.idencaissement
        LEFT JOIN stdmodeencaissement m ON m.idmodeencaissement = e.idmodepaiement
        LEFT JOIN stdbanque b ON b.idbanque = e.idbanque
        WHERE de.numeroquittance = q.numeroquittance AND NOT COALESCE(e.piece_annulee, FALSE)
          AND COALESCE(de.montant_encaissement, 0) > 0
    ) enc ON TRUE"""


def extrait_compte_client(cursor, idclient, du, au):
    """Client (nom, adresse) et lignes proposées pour son extrait de compte du <du> au <au> (None si le client n'existe pas)."""
    cursor.execute(
        """SELECT cl.idclient, TRIM(COALESCE(cl.nom, '') || ' ' || COALESCE(cl.prenoms, '')),
                  TRIM(COALESCE(cl.adresse1, '')), TRIM(COALESCE(cl.adresse2, '')), TRIM(COALESCE(v.libelle, ''))
           FROM stdclient cl LEFT JOIN stdville v ON v.idville = cl.idville WHERE cl.idclient = %s""",
        [idclient],
    )
    client = cursor.fetchone()
    if not client:
        return None
    adresse = " ".join(p for p in ((client[2] or client[3]), client[4]) if p)

    cursor.execute(
        f"""
        SELECT c.idcontrat, TRIM(COALESCE(c.numeropolice, '')), c.idproduit, p.libelleproduit, cat.libelle, av.codeavenant,
               av.libelleavenant, COALESCE(c.flotte, FALSE), imm.immatriculations, COALESCE(imm.nombre, 0), q.numeroquittance,
               COALESCE(q.dateeffet, c.dateeffet)::date, COALESCE(q.dateexpiration, c.dateexpiration)::date,
               COALESCE(q.primettc, 0), COALESCE(q.mt_encaisse, 0), TRIM(COALESCE(co.raisonsociale, '')), enc.nature
        FROM stdcontrat c
        JOIN stdquittance q ON q.idquittance = c.idquittance
        LEFT JOIN stdproduit p ON p.idproduit = c.idproduit
        LEFT JOIN stdavenant av ON av.idavenant = c.idavenant
        LEFT JOIN stdcompagnie co ON co.idcompagnie = c.idcompagnie
        {SQL_CATEGORIE.format(detail="stdcontratdetail", cle="idcontrat", alias="c", ident="idcontratdetail")}
        {SQL_NATURE}
        WHERE c.idclient = %(client)s AND COALESCE(c.idcontratannulation, 0) = 0 AND COALESCE(q.primettc, 0) > 0
          AND COALESCE(q.dateeffet, c.dateeffet)::date <= %(au)s
          AND (COALESCE(q.dateexpiration, c.dateexpiration, q.dateeffet, c.dateeffet)::date >= %(du)s OR {sql_reste()} > 0)
        """,
        {"client": idclient, "du": du, "au": au},
    )
    lignes = []
    for (id_contrat, police, id_produit, produit, categorie, code, libelle_avenant, flotte, immatriculations, nombre,
         numero_quittance, effet, expiration, ttc, encaisse, compagnie, nature) in cursor.fetchall():
        branche = _branche(id_produit, produit, categorie)
        acte = _acte(code, libelle_avenant)
        precision = _precision(id_produit, code, flotte, immatriculations, nombre)
        complete, courte = _operations(acte, precision, branche, police)
        lignes.append({
            "Cle": f"C{id_contrat}", "Nature": "Contrat", "IdContrat": id_contrat, "IdDevis": None, "Numero": police,
            "NumeroQuittance": (numero_quittance or "").strip(), "IdProduit": id_produit, "Branche": branche,
            "Acte": acte, "Operation": complete, "OperationCourte": courte,
            "DateEffet": _iso(effet), "DateExpiration": _iso(expiration),
            "Debit": _montant(ttc), "Credit": _montant(encaisse), "Solde": _montant(reste_a_encaisser(ttc, encaisse)),
            "NatureEncaissement": nature or "", "Compagnie": compagnie, "Retenue": True,
        })

    cursor.execute(
        f"""
        SELECT d.iddevis, TRIM(COALESCE(d.numerodevis, '')), d.idproduit, p.libelleproduit, cat.libelle, av.codeavenant,
               av.libelleavenant, COALESCE(d.flotte, FALSE), imm.immatriculations, COALESCE(imm.nombre, 0),
               d.dateeffet::date, d.dateexpiration::date, COALESCE(d.primettc, 0), TRIM(COALESCE(co.raisonsociale, ''))
        FROM stddevis d
        LEFT JOIN stdproduit p ON p.idproduit = d.idproduit
        LEFT JOIN stdavenant av ON av.idavenant = d.idavenant
        LEFT JOIN stdcompagnie co ON co.idcompagnie = d.idcompagnie
        {SQL_CATEGORIE.format(detail="stddevisdetail", cle="iddevis", alias="d", ident="iddevisdetail")}
        WHERE d.idclient = %(client)s AND NOT COALESCE(d.confirme, FALSE) AND NOT COALESCE(d.archive, FALSE)
          AND COALESCE(d.primettc, 0) > 0 AND d.dateeffet::date <= %(au)s
          AND COALESCE(d.dateexpiration, d.dateeffet)::date >= %(du)s
        """,
        {"client": idclient, "du": du, "au": au},
    )
    for (id_devis, numero, id_produit, produit, categorie, code, libelle_avenant, flotte, immatriculations, nombre,
         effet, expiration, ttc, compagnie) in cursor.fetchall():
        branche = _branche(id_produit, produit, categorie)
        acte = _acte(code, libelle_avenant)
        precision = _precision(id_produit, code, flotte, immatriculations, nombre)
        complete, courte = _operations(acte, precision, branche, numero)
        lignes.append({
            "Cle": f"D{id_devis}", "Nature": "Devis", "IdContrat": None, "IdDevis": id_devis, "Numero": numero,
            "NumeroQuittance": "", "IdProduit": id_produit, "Branche": branche, "Acte": acte,
            "Operation": complete, "OperationCourte": courte, "DateEffet": _iso(effet), "DateExpiration": _iso(expiration),
            "Debit": _montant(ttc), "Credit": 0, "Solde": _montant(ttc), "NatureEncaissement": "", "Compagnie": compagnie,
            "Retenue": (code or "").strip().upper() in DEVIS_RETENUS,
        })

    # Branche après branche (Automobile, Multirisque, RC…), puis par date d'effet, comme le modèle
    lignes.sort(key=lambda l: (l["IdProduit"] or 0, l["Branche"], l["DateEffet"] or "", l["Numero"]))
    return {
        "Client": {"IdClient": client[0], "Nom": client[1], "Adresse": adresse},
        "Du": _iso(du), "Au": _iso(au), "Lignes": lignes,
    }
