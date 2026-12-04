"""
Formule MINENE suivant la taille de la famille (règle de l'utilisateur du 2026-11-25 : « MINENE a plusieurs formules avec un
nombre maximal de personnes par formule : pour une famille de 2 à 3 personnes, au-delà on passe à la formule suivante ; de
même pour une famille de 4 à 6 personnes, en moins on passe à la formule précédente »).

Les tranches sont celles des Réglages Santé MINENE (lephare_sante_formule : SOLO 1, FAMILLE 2 à 3, FAMILLE PLUS 4 à 6, pour
chaque offre commerciale 70-80, 80-80, VTC). La base fait déjà monter une famille quand une personne s'ajoute
(sp_saisie_affilie_sante v6). Ce module range toute famille hors de sa tranche, dans les deux sens, d'un devis non confirmé :
- au retrait d'une personne (POST devissante/suppression/) : FAMILLE PLUS de 4 à 3 personnes -> FAMILLE, FAMILLE à 1 -> SOLO ;
- à l'enregistrement du devis : famille saisie dans une couverture trop grande ou trop petite, devis repris ;
- à l'aperçu des primes, sans rien garder (point de sauvegarde annulé par l'appelant), pour montrer la formule retenue.
La famille passe dans la couverture de la formule adaptée de la même offre commerciale, même collège et même zone, reprise
dans le devis ou créée avec les dates de la couverture d'origine ; une couverture vidée par ce passage est retirée (sauf
aperçu). Seules les familles de l'opérateur de la saisie sont rangées (la base ne tarife que les siennes).

Formule choisie à la main et prime imposée (demande du 2026-12-04 : « permettre de changer de formule pour un adhérent dans un
groupe en maintenant le changement de prime avec l'augmentation ou la réduction des membres d'une famille ; permettre d'imposer
la prime d'un barème comme en auto »), table lephare_minene_famille (migration production 0240, une ligne par famille) :
- une famille passée à la main dans une autre formule de son offre commerciale (plus grande que sa taille, jamais plus petite)
  y reste ; si elle grandit au-delà du maximum de cette formule, ou diminue sous son minimum, la règle de la taille reprend ;
- les montants imposés d'une famille valent pour sa formule ; une famille qui change de formule revient au barème. Depuis la
  migration 0241 (sp_creation_devis_sante v16, demande du 2026-12-04 : « l'imposition doit pouvoir se faire sur toutes ces
  lignes »), chaque montant du tableau des primes s'impose : prime de base, surprime d'âge, surprime d'affection, réduction
  ou majoration (montant), prime Santé, accessoire, prime TTC ; un montant laissé vide reste calculé. Prime visée : TTC
  imposée, sinon prime Santé imposée, sinon montants + réduction ou majoration imposée, sinon taux de l'année ;
- avant la 0241 (v15), seule une prime Santé s'imposait, à la place de la prime de base, des surprimes et de l'ajustement ;
- avenant : choix et primes imposées recopiés avec la composition ; renouvellement : choix seuls (comme en Auto, les primes
  imposées ne sont pas reconduites).
Sans la migration, tout reste comme avant (formule de la taille, barème).
"""

import re
from decimal import Decimal, InvalidOperation

SQL_FAMILLES = """
    SELECT a.idadherent, a.idfiliale, fi.idoffresante, o.idtarif, fi.idcollege, fi.idzonecouverture,
           fi.date_effet::date, fi.date_expiration::date, f.option, f.personnesmin, f.personnesmax,
           (SELECT COUNT(*) FROM stdaffilie x WHERE x.idadherent = a.idadherent AND x.iddevis = a.iddevis) AS taille,
           TRIM(COALESCE(a.nom, '') || ' ' || COALESCE(a.prenom, '')) AS nom, {choix}
    FROM stdadherent a
    JOIN stdfiliale fi ON fi.idfiliale = a.idfiliale
    JOIN stdoffre o ON o.idoffre = fi.idoffresante
    JOIN lephare_sante_formule f ON f.idoffre = fi.idoffresante {jointure}
    WHERE a.iddevis = %s AND a.idoperateur = %s {filtre}
    ORDER BY a.idadherent
"""

SQL_FORMULE_ADAPTEE = """
    SELECT f.idoffre, f.option FROM lephare_sante_formule f JOIN stdoffre o ON o.idoffre = f.idoffre
    WHERE o.idtarif = %s AND COALESCE(o.actif, TRUE) AND %s BETWEEN f.personnesmin AND f.personnesmax
    ORDER BY f.personnesmax, o.idoffre LIMIT 1
"""


# Formule choisie à la main, avec l'option de cette formule (reconnue après un changement d'offre commerciale au
# renouvellement, qui garde l'option)
CHOIX = "c.idoffrechoisie, c.taillechoisie, UPPER(TRIM(fc.option))"
JOINTURE_CHOIX = """
    LEFT JOIN lephare_minene_famille c ON c.idadherent = a.idadherent
    LEFT JOIN lephare_sante_formule fc ON fc.idoffre = c.idoffrechoisie"""
SANS_CHOIX = "NULL::int, NULL::int, NULL::text"

# Montants imposables d'une famille (migration 0241) : clé de l'écran et colonne de lephare_minene_famille
IMPOSABLES = (("PrimeBase", "baseimposee"), ("SurprimeAge", "surprimeageimposee"), ("SurprimeAffection", "surprimeaffectionimposee"),
              ("Ajustement", "ajustementimpose"), ("PrimeSante", "primeimposee"), ("Accessoire", "accessoireimpose"),
              ("PrimeTtc", "primettcimposee"))
LIBELLES = {"PrimeBase": "prime de base", "SurprimeAge": "surprime d'âge", "SurprimeAffection": "surprime d'affection",
            "Ajustement": "réduction ou majoration", "PrimeSante": "prime Santé", "Accessoire": "accessoire", "PrimeTtc": "prime TTC"}


class ErreurFormule(Exception):
    """Aucune formule de l'offre n'accueille la famille : message affiché tel quel."""


def table_disponible(cursor):
    """Table des formules choisies et primes imposées (migration production 0240) présente."""
    cursor.execute("SELECT to_regclass('public.lephare_minene_famille') IS NOT NULL")
    return bool((cursor.fetchone() or [False])[0])


def colonnes_imposition(cursor):
    """Montants imposables un par un (migration production 0241) présents."""
    cursor.execute("""SELECT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = 'public'
                      AND table_name = 'lephare_minene_famille' AND column_name = 'primettcimposee')""")
    return bool((cursor.fetchone() or [False])[0])


def _montant_ou_rien(valeur):
    """Montant saisi (espaces, virgule décimale acceptés) ; None pour un champ vide (montant calculé)."""
    if valeur is None or str(valeur).strip() == "":
        return None
    try:
        return Decimal(re.sub(r"[\s\u202f\u00a0]", "", str(valeur)).replace(",", "."))
    except InvalidOperation as erreur:
        raise ErreurFormule("Montant illisible.") from erreur


def prime_visee(avant, montants, taux_annee, ttc_en_prime=None):
    """Prime Santé d'une famille aux montants imposés (sp_creation_devis_sante v16) : TTC imposée ramenée en prime
    (ttc_en_prime), sinon prime Santé imposée, sinon prime avant ajustement + réduction ou majoration imposée, sinon prime avant
    ajustement au taux de l'année (positif = réduction). avant : prime de base, surprimes et part de surprime saisie."""
    if montants.get("PrimeTtc") is not None and ttc_en_prime is not None:
        return ttc_en_prime
    if montants.get("PrimeSante") is not None:
        return Decimal(montants["PrimeSante"])
    if montants.get("Ajustement") is not None:
        return avant + Decimal(montants["Ajustement"])
    return avant * (1 - Decimal(str(taux_annee or 0)) / 100)


def garder_choix(taille, taille_choisie, mini, maxi):
    """Formule choisie à la main gardée ? Oui tant que la famille ne franchit pas une borne de cette formule dans le sens de
    son changement : en grandissant, au-delà de son maximum ; en diminuant, sous son minimum (règle de la taille alors)."""
    if not taille_choisie or taille == taille_choisie:
        return True
    return taille <= maxi if taille > taille_choisie else taille >= mini


def prime_nette_pour_ttc(ttc, accessoire, taxe_accessoire, taux_taxe):
    """Prime Santé annuelle d'une famille dont la TTC est imposée : TTC = prime + taxe de la prime + accessoire + sa taxe."""
    reste = Decimal(str(ttc)) - Decimal(str(accessoire or 0)) - Decimal(str(taxe_accessoire or 0))
    return (reste / (1 + Decimal(str(taux_taxe or 0)) / 100)).quantize(Decimal("0.0001"))


def _couverture(cursor, user_id, id_devis, offre, college, zone, effet, expiration):
    """Couverture du devis pour cette formule (même collège et zone, celle de l'opérateur d'abord), créée au besoin."""
    cursor.execute("""SELECT idfiliale FROM stdfiliale WHERE iddevis = %s AND idoffresante = %s
                      AND idcollege IS NOT DISTINCT FROM %s AND idzonecouverture IS NOT DISTINCT FROM %s
                      ORDER BY (idoperateur = %s) DESC, idfiliale LIMIT 1""", [id_devis, offre, college, zone, user_id])
    ligne = cursor.fetchone()
    if ligne:
        return ligne[0]
    # Même appel que la saisie d'une couverture (enregistrer_filiale_sante), sans sa validation de transaction : la création
    # fait partie du rangement, annulée avec lui
    cursor.execute("CALL sp_saisie_filiale_sante(%s, %s, %s, %s, %s, CURRENT_DATE, %s, %s, %s, %s, %s);",
                   [college, offre, zone, effet, expiration, "S", user_id, 0, id_devis, ""])
    ligne = cursor.fetchone()
    if not ligne or not ligne[0]:
        raise ErreurFormule(f"Couverture de la formule n° {offre} non créée : {(ligne[2] if ligne and len(ligne) > 2 else '') or 'refus de la base'}.")
    return ligne[0]


def texte(reclassement):
    n = reclassement["Taille"]
    return (f"Famille {reclassement['Famille'] or reclassement['IdAdherent']} ({n} personne{'s' if n > 1 else ''}) : "
            f"elle passe de {reclassement['Avant']} à {reclassement['Apres']}.")


def ranger_familles(cursor, user_id, id_devis, id_adherent=None, retirer_vides=True):
    """Range dans la formule de leur taille les familles MINENE du devis (ou la seule famille id_adherent) qui sont hors de la
    tranche de leur formule. Renvoie la liste des passages {IdAdherent, Famille, Taille, Avant, Apres}. Devis confirmé :
    rien n'est changé. ErreurFormule si aucune formule de l'offre n'accueille une famille trop grande."""
    cursor.execute("SELECT COALESCE(confirme, FALSE) FROM stddevis WHERE iddevis = %s", [id_devis])
    devis = cursor.fetchone()
    if not devis or devis[0]:
        return []
    choix = table_disponible(cursor)
    cursor.execute(SQL_FAMILLES.format(filtre="AND a.idadherent = %s" if id_adherent else "", choix=CHOIX if choix else SANS_CHOIX,
                                       jointure=JOINTURE_CHOIX if choix else ""),
                   [id_devis, user_id] + ([id_adherent] if id_adherent else []))
    familles = cursor.fetchall()
    passages, sources = [], set()
    for ligne in familles:
        (adherent, filiale, offre, tarif, college, zone, effet, expiration, option, mini, maxi, taille, nom) = ligne[:13]
        choisie, taille_choisie, option_choisie = (tuple(ligne[13:16]) + (None, None, None))[:3]
        if not taille:
            continue
        if choisie is not None:
            # Formule choisie à la main : gardée tant que la famille reste dans ses bornes, sinon la règle de la taille reprend
            if option_choisie == (option or "").strip().upper() and garder_choix(taille, taille_choisie, mini, maxi):
                if taille_choisie != taille:
                    cursor.execute("UPDATE lephare_minene_famille SET taillechoisie = %s WHERE idadherent = %s", [taille, adherent])
                continue
            oublier_choix(cursor, adherent)
        if mini <= taille <= maxi:
            continue
        cursor.execute(SQL_FORMULE_ADAPTEE, [tarif, taille])
        adaptee = cursor.fetchone()
        if not adaptee:
            if taille > maxi:
                raise ErreurFormule(f"Famille {nom or adherent} : aucune formule de l'offre n'accueille une famille de {taille} personnes "
                                    f"({maxi} au plus en {option}).")
            continue
        nouvelle_offre, nouvelle_option = adaptee
        if nouvelle_offre == offre:
            continue
        cible = _couverture(cursor, user_id, id_devis, nouvelle_offre, college, zone, effet, expiration)
        cursor.execute("UPDATE stdadherent SET idfiliale = %s WHERE idadherent = %s AND iddevis = %s", [cible, adherent, id_devis])
        sources.add(filiale)
        passages.append({"IdAdherent": adherent, "Famille": nom, "Taille": taille, "Avant": option, "Apres": nouvelle_option})
    if retirer_vides and sources:
        # Couverture vidée par ces passages : elle ne couvre plus personne
        cursor.execute("""DELETE FROM stdfiliale fi WHERE fi.idfiliale = ANY(%s) AND fi.iddevis = %s
                          AND NOT EXISTS (SELECT 1 FROM stdadherent a WHERE a.idfiliale = fi.idfiliale)""", [list(sources), id_devis])
    return passages


def oublier_choix(cursor, id_adherent):
    """La famille n'a plus de formule choisie à la main ; ligne retirée si elle ne porte pas non plus de prime imposée."""
    cursor.execute("UPDATE lephare_minene_famille SET idoffrechoisie = NULL, taillechoisie = NULL WHERE idadherent = %s", [id_adherent])
    cursor.execute("DELETE FROM lephare_minene_famille WHERE idadherent = %s AND idoffrechoisie IS NULL AND idoffreimposee IS NULL",
                   [id_adherent])


def _famille(cursor, user_id, id_devis, id_adherent):
    """Famille MINENE de la saisie de l'opérateur, avec sa formule (ErreurFormule sinon)."""
    if not table_disponible(cursor):
        raise ErreurFormule("Fonction indisponible : la mise à jour de la base (migration production 0240) n'est pas appliquée.")
    cursor.execute("SELECT COALESCE(confirme, FALSE), COALESCE(archive, FALSE) FROM stddevis WHERE iddevis = %s", [id_devis])
    devis = cursor.fetchone()
    if not devis:
        raise ErreurFormule("Devis introuvable.")
    if devis[0] or devis[1]:
        raise ErreurFormule("Devis confirmé ou archivé : ses familles ne changent plus.")
    cursor.execute(SQL_FAMILLES.format(filtre="AND a.idadherent = %s", choix=CHOIX, jointure=JOINTURE_CHOIX),
                   [id_devis, user_id, id_adherent])
    ligne = cursor.fetchone()
    if not ligne:
        raise ErreurFormule("Famille MINENE introuvable dans votre saisie (une saisie commencée par un collègue se continue d'abord).")
    cles = ("IdAdherent", "IdFiliale", "IdOffre", "IdTarif", "IdCollege", "IdZone", "Effet", "Expiration", "Option", "Min", "Max",
            "Taille", "Nom", "IdOffreChoisie", "TailleChoisie", "OptionChoisie")
    return dict(zip(cles, ligne))


def noter_choix(cursor, user_id, id_devis, id_adherent, id_offre):
    """Formule id_offre retenue à la main pour la famille : notée comme choisie si ce n'est pas celle de sa taille (sinon la règle
    de la taille suffit). Renvoie True si le choix est noté ; False aussi sans la migration 0240."""
    if not table_disponible(cursor):
        return False
    cursor.execute("""SELECT o.idtarif, (SELECT COUNT(*) FROM stdaffilie x WHERE x.idadherent = %s AND x.iddevis = %s)
                      FROM stdoffre o WHERE o.idoffre = %s""", [id_adherent, id_devis, id_offre])
    tarif, taille = cursor.fetchone() or (None, 0)
    cursor.execute(SQL_FORMULE_ADAPTEE, [tarif, taille])
    adaptee = cursor.fetchone()
    if adaptee and adaptee[0] == id_offre:
        oublier_choix(cursor, id_adherent)
        return False
    cursor.execute("""INSERT INTO lephare_minene_famille (idadherent, iddevis, idoffrechoisie, taillechoisie, idoperateur, datemodification)
                      VALUES (%s, %s, %s, %s, %s, now())
                      ON CONFLICT (idadherent) DO UPDATE SET iddevis = EXCLUDED.iddevis, idoffrechoisie = EXCLUDED.idoffrechoisie,
                          taillechoisie = EXCLUDED.taillechoisie, idoperateur = EXCLUDED.idoperateur, datemodification = now()""",
                   [id_adherent, id_devis, id_offre, taille, user_id])
    return True


def choisir_formule(cursor, user_id, id_devis, id_adherent, id_offre):
    """Famille d'un devis MINENE en saisie passée à la main dans la formule id_offre de la même offre commerciale (couverture de
    même collège et zone, créée au besoin ; l'ancienne est retirée si elle ne couvre plus personne). Une formule plus petite que
    la famille est refusée. Renvoie le passage {IdAdherent, Famille, Taille, Avant, Apres, Choisie}."""
    f = _famille(cursor, user_id, id_devis, id_adherent)
    cursor.execute("""SELECT f.idoffre, f.option, f.personnesmin, f.personnesmax FROM lephare_sante_formule f
                      JOIN stdoffre o ON o.idoffre = f.idoffre WHERE o.idtarif = %s AND COALESCE(o.actif, TRUE) AND f.idoffre = %s""",
                   [f["IdTarif"], id_offre])
    cible = cursor.fetchone()
    if not cible:
        raise ErreurFormule("Formule d'une autre offre commerciale que celle de la famille.")
    _, option, _, maxi = cible
    if f["Taille"] > maxi:
        raise ErreurFormule(f"Famille {f['Nom'] or id_adherent} : {f['Taille']} personnes, la formule {option} en accueille {maxi} au plus.")
    if id_offre != f["IdOffre"]:
        couverture = _couverture(cursor, user_id, id_devis, id_offre, f["IdCollege"], f["IdZone"], f["Effet"], f["Expiration"])
        cursor.execute("UPDATE stdadherent SET idfiliale = %s WHERE idadherent = %s AND iddevis = %s", [couverture, id_adherent, id_devis])
        cursor.execute("""DELETE FROM stdfiliale fi WHERE fi.idfiliale = %s AND fi.iddevis = %s
                          AND NOT EXISTS (SELECT 1 FROM stdadherent a WHERE a.idfiliale = fi.idfiliale)""", [f["IdFiliale"], id_devis])
    choisie = noter_choix(cursor, user_id, id_devis, id_adherent, id_offre)
    return {"IdAdherent": id_adherent, "Famille": f["Nom"], "Taille": f["Taille"], "Avant": f["Option"], "Apres": option,
            "Choisie": choisie}


def _accessoire_famille(cursor, id_devis, id_offre, accessoire_impose, accessoire_manuel=None):
    """(accessoire, taxe de l'accessoire) d'une famille comme sp_creation_devis_sante v16 : accessoire imposé (0 : sans
    accessoire), sinon accessoire saisi du devis (accessoire_manuel, lu sur le devis s'il n'est pas donné), sinon barème."""
    if accessoire_impose is not None and Decimal(accessoire_impose) == 0:
        return Decimal(0), Decimal(0)
    if accessoire_impose is not None:
        accessoire_manuel = accessoire_impose
    elif accessoire_manuel is None:
        cursor.execute("""SELECT COALESCE(cs.montantaccessoiremanuel, 0) FROM stddevisdetail dd
                          JOIN stdcomplementdevisdetailsante cs ON cs.iddevisdetail = dd.iddevisdetail
                          WHERE dd.iddevis = %s ORDER BY dd.iddevisdetail LIMIT 1""", [id_devis])
        accessoire_manuel = (cursor.fetchone() or [0])[0]
    cursor.execute("""SELECT COALESCE(accessoire_compagnie, 0) + COALESCE(accessoire_intermediaire, 0), COALESCE(taxe_sur_accessoire, 0)
                      FROM fn_get_accessoire_sante_minene(%s, 0, %s, 1)""", [id_offre, accessoire_manuel or 0])
    accessoire, taxe = cursor.fetchone() or (0, 0)
    return Decimal(str(accessoire)), Decimal(str(taxe))


def taux_taxe_sante(cursor, id_devis):
    """Taux de taxe (%) de la prime Santé MINENE (garantie 98) à la date d'effet du devis."""
    cursor.execute("""SELECT t.tauxtaxe FROM stdtauxtaxegarantieproduit t JOIN stddevis d ON d.iddevis = %s
                      WHERE t.idgarantie = 98 AND t.idproduit = 5
                        AND COALESCE(d.dateeffet::date, CURRENT_DATE) BETWEEN t.debutvalidite AND t.finvalidite
                      ORDER BY t.debutvalidite DESC LIMIT 1""", [id_devis])
    return Decimal(str((cursor.fetchone() or [0])[0] or 0))


def imposer_montants(cursor, user_id, id_devis, id_adherent, montants, accessoire_manuel=None):
    """Montants imposés à une famille d'un devis MINENE en saisie, pour sa formule actuelle (sp_creation_devis_sante v16) :
    montants {PrimeBase, SurprimeAge, SurprimeAffection, Ajustement, PrimeSante, Accessoire, PrimeTtc}, chacun vide = calculé ;
    Ajustement signé (négatif = réduction), Accessoire 0 = sans accessoire. Une seule prime visée est gardée : TTC, sinon prime
    Santé, sinon réduction ou majoration. Tout vide : retour au barème. Renvoie {IdAdherent, Famille, Formule, Imposes}."""
    f = _famille(cursor, user_id, id_devis, id_adherent)
    if not colonnes_imposition(cursor):
        raise ErreurFormule("Fonction indisponible : la mise à jour de la base (migration production 0241) n'est pas appliquée.")
    valeurs = {cle: _montant_ou_rien((montants or {}).get(cle)) for cle, _ in IMPOSABLES}
    for cle, valeur in valeurs.items():
        if valeur is not None and valeur < 0 and cle != "Ajustement":
            raise ErreurFormule(f"{LIBELLES[cle][0].upper()}{LIBELLES[cle][1:]} : un montant négatif n'est pas accepté.")
    for cle in ("PrimeSante", "PrimeTtc"):
        if valeurs[cle] is not None and valeurs[cle] <= 0:
            raise ErreurFormule(f"{LIBELLES[cle][0].upper()}{LIBELLES[cle][1:]} imposée : montant positif attendu.")
    if valeurs["PrimeTtc"] is not None:
        valeurs["PrimeSante"] = valeurs["Ajustement"] = None
    elif valeurs["PrimeSante"] is not None:
        valeurs["Ajustement"] = None
    imposes = {cle: valeur for cle, valeur in valeurs.items() if valeur is not None}
    colonnes = [colonne for _, colonne in IMPOSABLES]
    if not imposes:
        cursor.execute(f"UPDATE lephare_minene_famille SET idoffreimposee = NULL, {', '.join(c + ' = NULL' for c in colonnes)} "
                       "WHERE idadherent = %s", [id_adherent])
        cursor.execute("DELETE FROM lephare_minene_famille WHERE idadherent = %s AND idoffrechoisie IS NULL AND idoffreimposee IS NULL",
                       [id_adherent])
        return {"IdAdherent": id_adherent, "Famille": f["Nom"], "Formule": f["Option"], "Imposes": {}}
    if valeurs["PrimeTtc"] is not None:
        accessoire, taxe_accessoire = _accessoire_famille(cursor, id_devis, f["IdOffre"], valeurs["Accessoire"], accessoire_manuel)
        if prime_nette_pour_ttc(valeurs["PrimeTtc"], accessoire, taxe_accessoire, taux_taxe_sante(cursor, id_devis)) <= 0:
            plancher = f"{accessoire + taxe_accessoire:,.0f}".replace(",", " ")
            raise ErreurFormule(f"Prime TTC inférieure à l'accessoire de la famille et à sa taxe ({plancher} F).")
    cursor.execute(f"""INSERT INTO lephare_minene_famille (idadherent, iddevis, idoffreimposee, {', '.join(colonnes)}, idoperateur,
                                                          datemodification)
                       VALUES (%s, %s, %s, {', '.join(['%s'] * len(colonnes))}, %s, now())
                       ON CONFLICT (idadherent) DO UPDATE SET iddevis = EXCLUDED.iddevis, idoffreimposee = EXCLUDED.idoffreimposee,
                           {', '.join(f'{c} = EXCLUDED.{c}' for c in colonnes)}, idoperateur = EXCLUDED.idoperateur,
                           datemodification = now()""",
                   [id_adherent, id_devis, f["IdOffre"], *[valeurs[cle] for cle, _ in IMPOSABLES], user_id])
    return {"IdAdherent": id_adherent, "Famille": f["Nom"], "Formule": f["Option"],
            "Imposes": {cle: float(valeur) for cle, valeur in imposes.items()}}


def impositions_familles(cursor, id_devis):
    """{idadherent : {IdOffre, PrimeBase, SurprimeAge, SurprimeAffection, Ajustement, PrimeSante, Accessoire, PrimeTtc}} des
    familles d'un devis aux montants imposés (Decimal, None = calculé) ; {} sans la migration 0240. Sans la 0241, la prime
    imposée de la v15 : prime de base, sans surprime ni ajustement."""
    if not table_disponible(cursor):
        return {}
    if not colonnes_imposition(cursor):
        cursor.execute("""SELECT c.idadherent, c.idoffreimposee, c.primeimposee FROM lephare_minene_famille c
                          JOIN stdadherent a ON a.idadherent = c.idadherent
                          WHERE a.iddevis = %s AND c.idoffreimposee IS NOT NULL AND c.primeimposee > 0""", [id_devis])
        return {a: {"IdOffre": o, "PrimeBase": Decimal(str(p)), "SurprimeAge": Decimal(0), "SurprimeAffection": Decimal(0),
                    "Ajustement": Decimal(0), "PrimeSante": None, "Accessoire": None, "PrimeTtc": None}
                for a, o, p in cursor.fetchall()}
    cursor.execute(f"""SELECT c.idadherent, c.idoffreimposee, {', '.join('c.' + colonne for _, colonne in IMPOSABLES)}
                       FROM lephare_minene_famille c JOIN stdadherent a ON a.idadherent = c.idadherent
                       WHERE a.iddevis = %s AND c.idoffreimposee IS NOT NULL""", [id_devis])
    return {ligne[0]: {"IdOffre": ligne[1], **{cle: (Decimal(str(v)) if v is not None else None)
                                               for (cle, _), v in zip(IMPOSABLES, ligne[2:])}}
            for ligne in cursor.fetchall()}


def reglages_familles(cursor, id_devis):
    """Formules choisies et montants imposés des familles d'un devis, avec les formules MINENE des offres commerciales de ses
    couvertures (taille min et max) : {Disponible, Imposition (migration 0241), Familles: [...], Formules: [...]}."""
    if not table_disponible(cursor):
        return {"Disponible": False, "Imposition": False, "Familles": [], "Formules": []}
    imposition = colonnes_imposition(cursor)
    imposees = impositions_familles(cursor, id_devis)
    cursor.execute("""SELECT c.idadherent, c.idoffrechoisie, c.taillechoisie, c.idoffreimposee
                      FROM lephare_minene_famille c JOIN stdadherent a ON a.idadherent = c.idadherent
                      WHERE a.iddevis = %s ORDER BY c.idadherent""", [id_devis])
    familles = [{"IdAdherent": a, "IdOffreChoisie": oc, "TailleChoisie": tc, "IdOffreImposee": oi,
                 "Imposes": {cle: float(v) for cle, v in imposees.get(a, {}).items() if cle != "IdOffre" and v is not None}}
                for a, oc, tc, oi in cursor.fetchall()]
    cursor.execute("""SELECT f.idoffre, o.libelleoffre, o.idtarif, f.option, f.personnesmin, f.personnesmax
                      FROM lephare_sante_formule f JOIN stdoffre o ON o.idoffre = f.idoffre
                      WHERE COALESCE(o.actif, TRUE)
                        AND o.idtarif IN (SELECT o2.idtarif FROM stdfiliale fi JOIN stdoffre o2 ON o2.idoffre = fi.idoffresante
                                          WHERE fi.iddevis = %s)
                      ORDER BY o.idtarif, f.personnesmax, f.idoffre""", [id_devis])
    formules = [{"IdOffre": i, "Libelle": l, "IdTarif": t, "Option": op, "PersonnesMin": mi, "PersonnesMax": ma}
                for i, l, t, op, mi, ma in cursor.fetchall()]
    return {"Disponible": True, "Imposition": imposition, "Familles": familles, "Formules": formules}


def reporter_reglages(cursor, correspondance, id_devis_cible, avec_primes=True):
    """Formules choisies (et montants imposés si avec_primes) des familles d'un devis recopiées sur leurs familles dans un autre
    devis : correspondance {ancien idadherent : nouveau}, dans l'ordre de la recopie de sp_avenant_creation_devis_initial.
    Avenant : tout ; renouvellement : formules seules. Une famille recopiée dans une formule plus grande que sa taille (choisie
    avant la migration 0240) garde aussi la formule du contrat. Renvoie le nombre de familles reprises."""
    if not correspondance or not table_disponible(cursor):
        return 0
    anciens, nouveaux = list(correspondance.keys()), list(correspondance.values())
    colonnes = [colonne for _, colonne in IMPOSABLES] if colonnes_imposition(cursor) else ["primeimposee"]
    cursor.execute(f"""
        INSERT INTO lephare_minene_famille (idadherent, iddevis, idoffrechoisie, taillechoisie, idoffreimposee, {', '.join(colonnes)},
                                           idoperateur, datemodification)
        SELECT n.nouveau, %s, c.idoffrechoisie, c.taillechoisie, CASE WHEN %s THEN c.idoffreimposee END,
               {', '.join(f'CASE WHEN %s THEN c.{c} END' for c in colonnes)}, c.idoperateur, now()
        FROM lephare_minene_famille c
        JOIN unnest(%s::int[], %s::int[]) AS n(ancien, nouveau) ON n.ancien = c.idadherent
        WHERE EXISTS (SELECT 1 FROM stdadherent a WHERE a.idadherent = n.nouveau AND a.iddevis = %s)
          AND (c.idoffrechoisie IS NOT NULL OR (%s AND c.idoffreimposee IS NOT NULL))
        ON CONFLICT (idadherent) DO NOTHING
    """, [id_devis_cible, avec_primes, *([avec_primes] * len(colonnes)), anciens, nouveaux, id_devis_cible, avec_primes])
    reprises = cursor.rowcount
    cursor.execute("""
        INSERT INTO lephare_minene_famille (idadherent, iddevis, idoffrechoisie, taillechoisie, idoperateur, datemodification)
        SELECT a.idadherent, a.iddevis, fi.idoffresante, t.taille, a.idoperateur, now()
        FROM stdadherent a
        JOIN stdfiliale fi ON fi.idfiliale = a.idfiliale
        JOIN lephare_sante_formule f ON f.idoffre = fi.idoffresante
        CROSS JOIN LATERAL (SELECT COUNT(*) AS taille FROM stdaffilie x WHERE x.idadherent = a.idadherent AND x.iddevis = a.iddevis) t
        WHERE a.iddevis = %s AND a.idadherent = ANY(%s) AND t.taille > 0 AND t.taille < f.personnesmin
        ON CONFLICT (idadherent) DO UPDATE SET idoffrechoisie = EXCLUDED.idoffrechoisie, taillechoisie = EXCLUDED.taillechoisie
        WHERE lephare_minene_famille.idoffrechoisie IS NULL
    """, [id_devis_cible, nouveaux])
    return reprises + cursor.rowcount
