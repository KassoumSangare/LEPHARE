"""
Réduction flotte Automobile (demande du 2026-12-07 : « s'assurer que le taux de réduction des flottes paramétré s'applique,
sinon il doit être applicable pour les futures flottes »).

Le réglage existait (Administration > Paramétrage flotte, table stdreductionflotte : tranche de nombre de véhicules par
compagnie, taux CIMA, tarifaire et commercial) mais aucun enregistrement ne l'appliquait : sp_application_reduction_flotte et
fn_reduction_prime_flotte n'étaient jamais appelées, et l'annexe imprimait le taux de la tranche sans qu'il ait été déduit.

Règles retenues :
- Tranche : nombre de véhicules du devis (devis d'incorporation : véhicules déjà assurés par la police en plus), compagnie et
  date d'effet ; taux = le plus fort du taux CIMA et du taux tarifaire, puis la réduction commerciale de la tranche, comme
  sp_application_reduction_flotte.
- Garanties réduites : celles où le moteur applique la réduction commerciale (fn_lephare_auto_taux_reduction_cp), jamais la
  RC ni le FGA ni la CEDEAO (règle de l'utilisateur du 2026-12-03 : « en automobile aucune réduction ne doit s'appliquer sur
  la RC »), ni le Pool TPV, ni les offres VTC (manuel NSIA v4). Prime nette seule, comme le BNS et la réduction commerciale du moteur : la prime annuelle reste
  celle du barème.
- Véhicules tarifés au barème seulement (sp_creation_devis, marqués par marquer_bareme) : un véhicule recopié d'un contrat
  par un avenant garde sa prime ; une prime imposée (garantie saisie à la main, prime ventilée d'un récapitulatif imposé,
  incorporation forfaitaire) n'est pas réduite.
- Catégories (manuel NSIA v4, Partie 1, §3) : réduction accordée aux véhicules des catégories 201, 202, 203, 205, 209, 210 et
  212 seulement ; ceux des catégories 204, 206, 207 et 208 et les offres VTC ne sont ni réduits ni comptés dans la taille de la
  flotte (un véhicule sans tarif connu, repris d'URANUS, reste compté).
- La prime de base de chaque garantie est gardée (lephare_auto_flotte_garantie) : la flotte qui change de tranche est
  recalculée depuis le barème, sans réduction sur une prime déjà réduite.
- Devis et contrats enregistrés avant : inchangés.

Sans la migration production 0245 (tables absentes), rien n'est fait : les devis s'enregistrent comme avant.
"""

from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction

from .incorporation import _cle_immatriculation, _devis_incorporation
from .renouvellement import objets_de_la_periode

ID_PRODUIT_AUTO = 1
CENT = Decimal(100)
CATEGORIES_FLOTTE = ["201", "202", "203", "205", "209", "210", "212"]
# Véhicule dans le champ de la flotte : catégorie de la liste (ou tarif inconnu), offre autre que VTC
DANS_LA_FLOTTE = """(t.idtarif IS NULL OR TRIM(t.codecategorie) = ANY(%s))
                    AND UPPER(COALESCE(o.libelleoffre, '')) NOT LIKE '%%VTC%%'"""


def _entier(valeur):
    return Decimal(valeur or 0).quantize(Decimal(1), rounding=ROUND_HALF_UP)


def disponible(cursor):
    """Tables de la réduction flotte présentes (migration production 0245)."""
    cursor.execute(
        "SELECT to_regclass('public.lephare_auto_flotte_vehicule') IS NOT NULL"
        " AND to_regclass('public.lephare_auto_flotte_garantie') IS NOT NULL"
    )
    return bool(cursor.fetchone()[0])


def marquer_bareme(cursor, id_devis, id_devis_detail):
    """Véhicule de flotte que sp_creation_devis vient de tarifer au barème : il entre dans la réduction flotte, ses garanties
    repartent de leurs primes actuelles (celles du barème)."""
    if not (id_devis and id_devis_detail) or not disponible(cursor):
        return
    with transaction.atomic():
        cursor.execute("DELETE FROM lephare_auto_flotte_garantie WHERE iddevisdetail = %s", [id_devis_detail])
        cursor.execute(
            """INSERT INTO lephare_auto_flotte_vehicule (iddevisdetail, iddevis, effectif, tauxreduction, tauxcommercial, datemodification)
               VALUES (%s, %s, 0, 0, 0, now())
               ON CONFLICT (iddevisdetail) DO UPDATE SET iddevis = EXCLUDED.iddevis, datemodification = now()""",
            [id_devis_detail, id_devis],
        )


def noter_garanties_saisies(cursor, id_devis_detail, garanties):
    """Garanties d'un véhicule écrites par « Garanties de l'offre » (appliquer_garanties_vehicule_flotte), avant appliquer() :
    - prime imposée (« imposee ») : gardée telle quelle, jamais réduite ;
    - prime égale à celle déjà réduite : la garantie garde sa prime de base ;
    - autre prime (barème rechargé, garantie ajoutée) : nouvelle prime de base."""
    if not disponible(cursor):
        return
    cursor.execute("SELECT 1 FROM lephare_auto_flotte_vehicule WHERE iddevisdetail = %s", [id_devis_detail])
    if not cursor.fetchone():
        return
    imposees = {int(g["id_garantie"]) for g in garanties if g.get("imposee")}
    cursor.execute(
        """SELECT g.iddevisdetgarantie, g.idgarantie, g.primenette, t.primenette
           FROM stddevisdetgarantie g
           LEFT JOIN lephare_auto_flotte_garantie t ON t.iddevisdetgarantie = g.iddevisdetgarantie
           WHERE g.iddevisdet = %s""",
        [id_devis_detail],
    )
    for id_ligne, id_garantie, prime_nette, prime_reduite in cursor.fetchall():
        if id_garantie in imposees:
            _noter(cursor, id_ligne, id_devis_detail, prime_nette, prime_nette, True)
        elif prime_reduite is not None and _entier(prime_reduite) != _entier(prime_nette):
            cursor.execute("DELETE FROM lephare_auto_flotte_garantie WHERE iddevisdetgarantie = %s", [id_ligne])


def _noter(cursor, id_ligne, id_devis_detail, base, reduite, fixe):
    cursor.execute(
        """INSERT INTO lephare_auto_flotte_garantie (iddevisdetgarantie, iddevisdetail, primenettebase, primenette, fixe)
           VALUES (%s, %s, %s, %s, %s)
           ON CONFLICT (iddevisdetgarantie) DO UPDATE SET iddevisdetail = EXCLUDED.iddevisdetail,
               primenettebase = EXCLUDED.primenettebase, primenette = EXCLUDED.primenette, fixe = EXCLUDED.fixe""",
        [id_ligne, id_devis_detail, base, reduite, fixe],
    )


def _effectif(cursor, id_devis, code_avenant):
    """Véhicules de la flotte pour la tranche : ceux du devis ; incorporation : plus ceux déjà assurés par la police. Seuls les
    véhicules des catégories de la réduction flotte comptent."""
    cursor.execute(
        f"""SELECT d.matricule, {DANS_LA_FLOTTE}
            FROM stddevisdetail d LEFT JOIN stdtarif t ON t.idtarif = d.idtarif LEFT JOIN stdoffre o ON o.idoffre = d.idoffre
            WHERE d.iddevis = %s""",
        [CATEGORIES_FLOTTE, id_devis],
    )
    lignes = cursor.fetchall()
    effectif = sum(1 for _, compte in lignes if compte)
    if code_avenant == "INC":
        devis = _devis_incorporation(cursor, id_devis)
        if devis and devis["police"]:
            du_devis = {_cle_immatriculation(m) for m, _ in lignes}
            # Véhicules de la période du contrat incorporé (un contrat déjà renouvelé ne compte pas ceux du renouvellement)
            assures = objets_de_la_periode(cursor, devis["police"], devis.get("debut"), devis.get("dateexpiration"))
            cursor.execute(
                f"""SELECT DISTINCT cd.matricule
                    FROM stdcontratdetail cd JOIN stdcontrat c ON c.idcontrat = cd.idcontrat
                    LEFT JOIN stdtarif t ON t.idtarif = cd.idtarif LEFT JOIN stdoffre o ON o.idoffre = cd.idoffre
                    WHERE TRIM(c.numeropolice) = TRIM(%s) AND NOT ({DANS_LA_FLOTTE})""",
                [devis["police"], CATEGORIES_FLOTTE],
            )
            hors_flotte = {_cle_immatriculation(m) for (m,) in cursor.fetchall()}
            effectif += len({_cle_immatriculation(m) for m in assures} - du_devis - hors_flotte)
    return effectif


def tranche(cursor, id_compagnie, effectif, date_effet):
    """(taux de réduction, taux commercial) de la tranche paramétrée ; (0, 0) sans tranche."""
    cursor.execute(
        """SELECT GREATEST(COALESCE(tauxreduction, 0), COALESCE(tauxreductiontarifaire, 0)), COALESCE(tauxreductioncommerciale, 0)
           FROM stdreductionflotte
           WHERE idcompagnie = %s AND idproduit = %s AND %s BETWEEN nombreminimum AND nombremaximum
             AND %s BETWEEN debutvalidite AND finvalidite
           ORDER BY debutvalidite DESC, idreductionflotte DESC
           LIMIT 1""",
        [id_compagnie, ID_PRODUIT_AUTO, effectif, date_effet],
    )
    ligne = cursor.fetchone()
    return (Decimal(ligne[0]), Decimal(ligne[1])) if ligne else (Decimal(0), Decimal(0))


def reduire(base, taux, commercial):
    """Prime nette réduite : taux de la tranche puis réduction commerciale, chacun arrondi au franc
    (sp_application_reduction_flotte)."""
    prime = _entier(Decimal(base) * (1 - Decimal(taux) / CENT))
    return _entier(prime * (1 - Decimal(commercial) / CENT))


def taux_global(taux, commercial):
    """Taux équivalent aux deux réductions successives, en %."""
    reste = (1 - Decimal(taux) / CENT) * (1 - Decimal(commercial) / CENT)
    return ((1 - reste) * CENT).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def appliquer(cursor, id_devis):
    """Réduction flotte d'un devis Automobile flotte non confirmé, à appeler avant sp_finalisation_devis.
    Renvoie {"effectif", "taux", "commercial", "vehicules"} ou None (devis hors champ, migration absente)."""
    if not id_devis or not disponible(cursor):
        return None
    cursor.execute(
        """SELECT d.idcompagnie, d.idproduit, d.dateeffet::date, COALESCE(d.flotte, FALSE), COALESCE(d.confirme, FALSE),
                  a.codeavenant
           FROM stddevis d LEFT JOIN stdavenant a ON a.idavenant = d.idavenant
           WHERE d.iddevis = %s""",
        [id_devis],
    )
    devis = cursor.fetchone()
    if not devis:
        return None
    id_compagnie, id_produit, date_effet, flotte, confirme, code_avenant = devis
    if id_produit != ID_PRODUIT_AUTO or not flotte or confirme:
        return None
    cursor.execute(
        """SELECT v.iddevisdetail FROM lephare_auto_flotte_vehicule v
           JOIN stddevisdetail d ON d.iddevisdetail = v.iddevisdetail
           WHERE d.iddevis = %s""",
        [id_devis],
    )
    vehicules = [r[0] for r in cursor.fetchall()]
    if not vehicules:
        return None

    effectif = _effectif(cursor, id_devis, code_avenant)
    incorporation = _devis_incorporation(cursor, id_devis) if code_avenant == "INC" else None
    if incorporation and incorporation["forfaitaire"]:
        # Affaire forfaitaire : prime nette du fichier, sans réduction
        taux, commercial = Decimal(0), Decimal(0)
    else:
        taux, commercial = tranche(cursor, id_compagnie, effectif, date_effet)

    with transaction.atomic():
        cursor.execute(
            """SELECT g.iddevisdetgarantie, g.iddevisdet, g.primenette, t.primenettebase, t.primenette, COALESCE(t.fixe, FALSE),
                      t.iddevisdetgarantie IS NOT NULL,
                      public.fn_lephare_auto_taux_reduction_cp(%s, tr.codecategorie, g.idgarantie, 'COMMERCIALE', 1) > 0
                          AND UPPER(COALESCE(o.libelleoffre, '')) NOT LIKE '%%VTC%%'
                          AND (tr.idtarif IS NULL OR TRIM(tr.codecategorie) = ANY(%s)),
                      COALESCE(tx.tauxtaxe, 0)
               FROM stddevisdetgarantie g
               JOIN stddevisdetail d ON d.iddevisdetail = g.iddevisdet
               LEFT JOIN stdtarif tr ON tr.idtarif = d.idtarif
               LEFT JOIN stdoffre o ON o.idoffre = d.idoffre
               LEFT JOIN lephare_auto_flotte_garantie t ON t.iddevisdetgarantie = g.iddevisdetgarantie
               LEFT JOIN LATERAL (
                   SELECT tt.tauxtaxe FROM stdtauxtaxegarantieproduit tt
                   WHERE tt.idgarantie = g.idgarantie AND tt.idproduit = %s AND %s BETWEEN tt.debutvalidite AND tt.finvalidite
                   ORDER BY tt.debutvalidite DESC LIMIT 1
               ) tx ON TRUE
               WHERE g.iddevisdet = ANY(%s) AND g.idgarantie <> 2
               ORDER BY g.iddevisdetgarantie""",
            [id_compagnie, CATEGORIES_FLOTTE, ID_PRODUIT_AUTO, date_effet, vehicules],
        )
        modifies, reduits = set(), set()
        for (id_ligne, id_detail, prime, base_notee, reduite_notee, fixe, notee, eligible, taux_taxe) in cursor.fetchall():
            prime = _entier(prime)
            if notee and not fixe and _entier(reduite_notee) != prime:
                # Prime changée hors de la réduction (ventilation d'un récapitulatif imposé, correction) : imposée
                fixe = True
            if fixe:
                base = prime
            elif notee:
                base = _entier(base_notee)
            else:
                base = prime
            if not eligible and not notee:
                continue
            nouvelle = base if (fixe or not eligible) else reduire(base, taux, commercial)
            _noter(cursor, id_ligne, id_detail, base, nouvelle, fixe)
            if nouvelle < base:
                reduits.add(id_detail)
            if nouvelle != prime:
                cursor.execute(
                    "UPDATE stddevisdetgarantie SET primenette = %s, taxe = ROUND((%s * %s) / 100, 0) WHERE iddevisdetgarantie = %s",
                    [nouvelle, nouvelle, taux_taxe, id_ligne],
                )
                modifies.add(id_detail)

        if modifies:
            # Totaux des véhicules modifiés, comme appliquer_garanties_vehicule_flotte : FGA = 2 % de la RC
            cursor.execute(
                """UPDATE stddevisdetail AS dd
                   SET primeannuelle = m.primeannuelle + m.fgaannuelle, primenette = m.primenette, fga = m.fganette,
                       taxeenregistrement = m.taxe
                   FROM (SELECT iddevisdet, SUM(primeannuelle) AS primeannuelle, SUM(primenette) AS primenette,
                                SUM(CASE WHEN idgarantie = 1 THEN ROUND(primenette * 0.02, 0) ELSE 0 END) AS fganette,
                                SUM(CASE WHEN idgarantie = 1 THEN ROUND(primeannuelle * 0.02, 0) ELSE 0 END) AS fgaannuelle,
                                SUM(taxe) AS taxe
                         FROM stddevisdetgarantie WHERE iddevisdet = ANY(%s) AND idgarantie <> 2 GROUP BY iddevisdet) AS m
                   WHERE m.iddevisdet = dd.iddevisdetail""",
                [list(modifies)],
            )
        global_ = taux_global(taux, commercial)
        cursor.execute(
            """UPDATE stdcomplementdevisdetailauto
               SET tauxreductionflotte = CASE WHEN iddevisdetail = ANY(%s) THEN %s ELSE 0 END
               WHERE iddevisdetail = ANY(%s)""",
            [list(reduits), global_, vehicules],
        )
        cursor.execute(
            """UPDATE lephare_auto_flotte_vehicule
               SET effectif = %s, tauxreduction = %s, tauxcommercial = %s, datemodification = now()
               WHERE iddevisdetail = ANY(%s)""",
            [effectif, taux, commercial, vehicules],
        )
    return {"effectif": effectif, "taux": taux, "commercial": commercial, "vehicules": len(vehicules), "reduits": len(reduits)}


def taux_applique(cursor, id_devis):
    """(taux, taux commercial) de la réduction flotte déduite des primes du devis ; (0, 0) si aucune prime n'a été réduite
    (devis enregistré avant la réduction flotte, flotte hors tranche, garanties toutes exclues)."""
    if not id_devis or not disponible(cursor):
        return Decimal(0), Decimal(0)
    cursor.execute(
        """SELECT COALESCE(MAX(v.tauxreduction), 0), COALESCE(MAX(v.tauxcommercial), 0)
           FROM lephare_auto_flotte_vehicule v
           JOIN stddevisdetail d ON d.iddevisdetail = v.iddevisdetail
           WHERE d.iddevis = %s
             AND EXISTS (SELECT 1 FROM lephare_auto_flotte_garantie g
                         WHERE g.iddevisdetail = v.iddevisdetail AND NOT g.fixe AND g.primenette < g.primenettebase)""",
        [id_devis],
    )
    taux, commercial = cursor.fetchone()
    return Decimal(taux), Decimal(commercial)
