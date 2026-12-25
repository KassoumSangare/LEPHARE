"""
Prix NSIA d'une flotte Auto imposé au devis OREOLE (rattachement de la cotation, nsia/auto.py), côté serveur : l'écran
de la flotte n'impose rien lui-même (sp_correction_devis appliquerait sa liste de garanties à tous les véhicules).

1. Chaque véhicule du devis (stddevisdetail, par immatriculation) reçoit la prime nette que NSIA lui donne : ses garanties
   acquises, hors FGA (2) et CEDEAO (3), y sont ramenées au prorata de leurs primes calculées, aux plus forts restes, la
   RC gardée si la prime la couvre, taxe de chaque garantie à son taux : la règle de sp_lephare_ventiler_prime_imposee
   (v2), appliquée à un seul véhicule.
2. L'en-tête du devis reçoit les totaux NSIA (production/imposition_devis.py) ; la ventilation globale qui suit ne change
   plus rien, les véhicules retombant déjà sur la prime nette imposée.

Les primes par véhicule ne sont imposées que si leur somme est la prime nette totale rendue par NSIA (à 1 F par véhicule
près) : sinon, seuls les totaux le sont, ventilés sur toute la flotte au prorata.
"""

from decimal import ROUND_FLOOR, ROUND_HALF_UP, Decimal

from production.imposition_devis import imposer_primes

from .auto import ErreurCotation, cle_vehicule

ID_PRODUIT_AUTO = 1
GARANTIES_HORS_VENTILATION = (2, 3)  # FGA, CEDEAO


def _taux(cursor, idgarantie, jour):
    cursor.execute(
        "SELECT tauxtaxe FROM stdtauxtaxegarantieproduit WHERE idgarantie = %s AND idproduit = %s "
        "AND %s BETWEEN debutvalidite AND finvalidite LIMIT 1", [idgarantie, ID_PRODUIT_AUTO, jour])
    ligne = cursor.fetchone()
    return Decimal(ligne[0]) if ligne and ligne[0] is not None else None


def ventiler_vehicule(cursor, iddetail, cible, jour):
    """Garanties acquises d'un véhicule ramenées à la prime nette `cible` (hors FGA et CEDEAO). Rend l'écart appliqué."""
    cursor.execute(
        """SELECT g.iddevisdetgarantie, g.idgarantie, COALESCE(g.primenette, 0), COALESCE(g.primeannuelle, 0),
                  COALESCE(g.taxe, 0),
                  EXISTS (SELECT 1 FROM stdsousgarantie s WHERE s.idsousgarantie = g.idgarantie AND s.idgarantie = 1)
           FROM stddevisdetgarantie g
           WHERE g.iddevisdet = %s AND COALESCE(g.acquise, FALSE) AND g.idgarantie NOT IN (2, 3)
           ORDER BY g.iddevisdetgarantie""", [iddetail])
    lignes = [{"id": r[0], "garantie": r[1], "ancienne": Decimal(r[2]), "pa": Decimal(r[3]), "taxe": Decimal(r[4]), "rc": r[5]}
              for r in cursor.fetchall()]
    cible = Decimal(cible).quantize(Decimal(1), rounding=ROUND_HALF_UP)
    total = sum(l["ancienne"] for l in lignes)
    if total <= 0 or abs(total - cible) <= 1:
        return Decimal(0)
    rc = sum(l["ancienne"] for l in lignes if l["rc"])
    autres = total - rc
    if rc > 0 and autres > 0 and cible - rc > 0:
        ventilees, cible_ventilee = [l for l in lignes if not l["rc"]], cible - rc
    else:
        ventilees, cible_ventilee = lignes, cible
    base = sum(l["ancienne"] for l in ventilees)
    bruts = [(l, cible_ventilee * l["ancienne"] / base) for l in ventilees]
    for l, brut in bruts:
        l["nouvelle"] = brut.to_integral_value(rounding=ROUND_FLOOR)
    reste = int(cible_ventilee - sum(l["nouvelle"] for l in ventilees))
    for rang, (l, _) in enumerate(sorted(bruts, key=lambda x: (-(x[1] - x[1].to_integral_value(rounding=ROUND_FLOOR)), -x[1], x[0]["id"]))):
        if rang < reste:
            l["nouvelle"] += 1
    for l in ventilees:
        taux = _taux(cursor, l["garantie"], jour)
        rapport = l["nouvelle"] / l["ancienne"] if l["ancienne"] > 0 else None
        taxe = (l["nouvelle"] * taux / 100).quantize(Decimal(1), rounding=ROUND_HALF_UP) if taux is not None else (
            (l["taxe"] * rapport).quantize(Decimal(1), rounding=ROUND_HALF_UP) if rapport is not None else l["taxe"])
        pa = (l["pa"] * rapport).quantize(Decimal(1), rounding=ROUND_HALF_UP) if rapport is not None else l["pa"]
        cursor.execute("UPDATE stddevisdetgarantie SET primenette = %s, primeannuelle = %s, taxe = %s WHERE iddevisdetgarantie = %s",
                       [l["nouvelle"], pa, taxe, l["id"]])
    ecart = sum(l["nouvelle"] - l["ancienne"] for l in ventilees)
    cursor.execute("UPDATE stddevisdetail SET primenette = COALESCE(primenette, 0) + %s WHERE iddevisdetail = %s", [ecart, iddetail])
    cursor.execute(
        "UPDATE stddevisdetail SET taxeenregistrement = (SELECT COALESCE(SUM(COALESCE(g.taxe, 0)), 0) FROM stddevisdetgarantie g "
        "WHERE g.iddevisdet = %s AND g.idgarantie <> 2) WHERE iddevisdetail = %s", [iddetail, iddetail])
    return ecart


def imposer_flotte(cursor, iddevis, cotation):
    """Prix NSIA de la flotte imposé au devis iddevis (à appeler dans une transaction). Rend le nombre de véhicules
    imposés un à un (0 : totaux seulement)."""
    cursor.execute("SELECT COALESCE(confirme, FALSE), COALESCE(flotte, FALSE), dateeffet::date, primeannuelle, idproduit "
                   "FROM stddevis WHERE iddevis = %s", [iddevis])
    entete = cursor.fetchone()
    if not entete or entete[4] != ID_PRODUIT_AUTO:
        raise ErreurCotation("Devis Automobile introuvable.")
    confirme, flotte, jour, prime_annuelle, _ = entete
    if confirme:
        raise ErreurCotation("Ce devis est confirmé : son prix ne change plus.")
    if not flotte:
        raise ErreurCotation("Ce devis n'est pas une flotte.")
    cursor.execute("SELECT iddevisdetail, matricule FROM stddevisdetail WHERE iddevis = %s ORDER BY iddevisdetail", [iddevis])
    vehicules = {cle_vehicule(m): i for i, m in cursor.fetchall()}
    risques = {cle_vehicule(r.get("cle")): r for r in (cotation.choix or {}).get("risques") or [] if isinstance(r, dict)}
    if set(vehicules) != set(risques):
        absents = sorted(set(vehicules) - set(risques))
        en_trop = sorted(set(risques) - set(vehicules))
        details = ([f"non cotés : {', '.join(absents)}"] if absents else []) + ([f"retirés du devis : {', '.join(en_trop)}"] if en_trop else [])
        raise ErreurCotation("La flotte enregistrée ne correspond plus à la cotation NSIA (" + " ; ".join(details) + ") : recotez-la.")
    nettes = {cle: Decimal(str(r.get("prime_nette") or 0)) for cle, r in risques.items()}
    un_a_un = all(v > 0 for v in nettes.values()) and abs(sum(nettes.values()) - Decimal(cotation.prime_nette)) <= len(nettes)
    if un_a_un:
        for cle, iddetail in vehicules.items():
            ventiler_vehicule(cursor, iddetail, nettes[cle], jour)
    duree_annee = cotation.date_effet and cotation.date_expiration and (cotation.date_expiration - cotation.date_effet).days >= 364
    pa = cotation.prime_nette if duree_annee or not prime_annuelle else prime_annuelle
    imposer_primes(cursor, iddevis, pa, cotation.prime_nette, cotation.accessoires_compagnie + cotation.accessoires_courtier,
                   cotation.taxes, cotation.fga, cotation.cedeao, cotation.prime_ttc)
    return len(vehicules) if un_a_un else 0
