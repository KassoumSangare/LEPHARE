"""
Santé hors MINENE : prime saisie pour chaque collège d'un devis (demande du 2026-12-07 : « en santé classique lorsqu'on a
plusieurs collèges permettre la saisie de la prime de chaque collège et faire l'addition de la prime, faire facture unifiée »).

Une prime par couverture du devis (collège, formule, zone : stdfiliale) : par famille (x familles de la couverture), par
affilié (x personnes assurées de la couverture, assurés principaux compris) ou globale ; une seule par couverture.
sp_creation_devis_sante v17 additionne les primes des couvertures sur la garantie principale : un seul devis, une seule facture.
Surprime, accessoire, taxes et réduction ou majoration restent ceux du devis.

Table lephare_sante_prime_couverture (migration production 0244), identifiée par le collège, la formule et la zone de la
couverture : un devis de renouvellement ou d'avenant, dont les couvertures sont recopiées, reprend les primes du devis dont il
est issu tant qu'il n'a pas les siennes (fn_lephare_primes_couverture_sante).
"""
import re
from decimal import ROUND_HALF_UP, Decimal

ZERO = Decimal(0)
CHAMPS = (("PrimeFamille", "primefamille"), ("PrimeAffilie", "primeaffilie"), ("PrimeGlobale", "primeglobale"))
MODES = {"primefamille": "FAMILLE", "primeaffilie": "AFFILIE", "primeglobale": "GLOBALE"}


class ErreurPrimeCouverture(Exception):
    """Saisie refusée : message affiché tel quel."""


def _montant(valeur):
    if valeur in (None, ""):
        return ZERO
    texte = re.sub(r"[\s  ]", "", str(valeur)).replace(",", ".")
    try:
        return Decimal(texte)
    except ArithmeticError as erreur:
        raise ErreurPrimeCouverture(f"Montant illisible : {valeur}.") from erreur


def libelle(college, formule):
    """« Cadre - 100% COTE D'IVOIRE » : collège et formule sans le nom de l'offre commerciale."""
    formule = re.sub(r"^\s*OFFRE\s+SANTE\s+(CLASSIQUE\s+)?", "", str(formule or ""), flags=re.I).strip()
    return " - ".join(t for t in (str(college or "").strip(), formule) if t)


def disponible(cursor):
    """Migration production 0244 appliquée (table et fonction) : sans elle, les écrans Santé restent aux primes du devis."""
    cursor.execute("SELECT to_regprocedure('public.fn_lephare_primes_couverture_sante(integer)') IS NOT NULL")
    return bool(cursor.fetchone()[0])


def primes_resolues(cursor, id_devis):
    """{(idcollege, idoffresante, idzone): {"primefamille": D, "primeaffilie": D, "primeglobale": D}} du devis, ou celles du devis
    dont il est issu ; et le devis qui les porte (None sans prime)."""
    if not disponible(cursor):
        return {}, None
    cursor.execute(
        """SELECT idcollege, idoffresante, idzonecouverture, primefamille, primeaffilie, primeglobale, iddevissource
           FROM public.fn_lephare_primes_couverture_sante(%s)""", [id_devis])
    primes, source = {}, None
    for college, offre, zone, famille, affilie, globale, devis in cursor.fetchall():
        primes[(college, offre, zone)] = {"primefamille": Decimal(famille or 0), "primeaffilie": Decimal(affilie or 0),
                                          "primeglobale": Decimal(globale or 0)}
        source = devis
    return primes, source


def actives(primes):
    return any(v > 0 for p in primes.values() for v in p.values())


def mode(prime):
    """Mode de la prime saisie d'une couverture (FAMILLE, AFFILIE, GLOBALE), vide sans prime."""
    return next((MODES[c] for c in ("primefamille", "primeaffilie", "primeglobale") if prime and prime.get(c, ZERO) > 0), "")


def prime_brute(prime, familles, personnes):
    """Prime de la couverture avant réduction ou majoration : comme sp_creation_devis_sante v17 (couverture sans famille : 0)."""
    if not prime or not familles:
        return ZERO
    if prime["primefamille"] > 0:
        return prime["primefamille"] * familles
    if prime["primeaffilie"] > 0:
        return prime["primeaffilie"] * personnes
    return prime["primeglobale"]


def couvertures(cursor, id_devis, id_operateur=None, facteur=Decimal(1)):
    """Couvertures du devis, chacune avec sa prime saisie (ou reprise) et ses effectifs ; id_operateur : familles de sa saisie
    seulement, comme la procédure. Les familles sont rapprochées par le collège, la formule et la zone de leur couverture.
    PrimeNette : prime de la couverture après la réduction ou la majoration du devis (facteur = 1 - taux / 100), arrondie au
    franc comme sp_creation_devis_sante v17."""
    primes, _ = primes_resolues(cursor, id_devis)
    filtre = " AND a.idoperateur = %s" if id_operateur else ""
    cursor.execute(
        f"""SELECT f.idfiliale, f.nom_filiale, f.idcollege, co.libellecollege, f.idoffresante, o.libelleoffre, f.idzonecouverture,
                   z.libellezone,
                   (SELECT COUNT(DISTINCT a.idadherent) FROM stdadherent a JOIN stdfiliale fa ON fa.idfiliale = a.idfiliale
                    WHERE a.iddevis = f.iddevis{filtre} AND fa.idcollege IS NOT DISTINCT FROM f.idcollege
                      AND fa.idoffresante IS NOT DISTINCT FROM f.idoffresante AND fa.idzonecouverture IS NOT DISTINCT FROM f.idzonecouverture),
                   (SELECT COUNT(af.idaffilie) FROM stdadherent a JOIN stdfiliale fa ON fa.idfiliale = a.idfiliale
                    JOIN stdaffilie af ON af.idadherent = a.idadherent AND af.iddevis = a.iddevis
                    WHERE a.iddevis = f.iddevis{filtre} AND fa.idcollege IS NOT DISTINCT FROM f.idcollege
                      AND fa.idoffresante IS NOT DISTINCT FROM f.idoffresante AND fa.idzonecouverture IS NOT DISTINCT FROM f.idzonecouverture)
            FROM stdfiliale f
            LEFT JOIN stdcollege co ON co.idcollege = f.idcollege
            LEFT JOIN stdoffre o ON o.idoffre = f.idoffresante
            LEFT JOIN stdzonecouverturesante z ON z.idzone = f.idzonecouverture
            WHERE f.iddevis = %s
            ORDER BY f.idfiliale""",
        ([id_operateur, id_operateur] if id_operateur else []) + [id_devis])
    resultat, vues = [], set()
    for (id_filiale, nom, college, libelle_college, offre, formule, zone, libelle_zone, familles, personnes) in cursor.fetchall():
        cle = (college, offre, zone)
        prime = primes.get(cle)
        brute = ZERO if cle in vues else prime_brute(prime, familles or 0, personnes or 0)
        resultat.append({
            "IdFiliale": id_filiale, "NomFiliale": nom or "", "IdCollege": college, "College": libelle_college or "",
            "IdOffreSante": offre, "Formule": formule or "", "IdZone": zone, "Zone": libelle_zone or "",
            "Libelle": libelle(libelle_college, formule) or (nom or ""),
            # Deux couvertures identiques (même collège, formule et zone) : familles comptées une fois
            "Familles": 0 if cle in vues else familles or 0, "Personnes": 0 if cle in vues else personnes or 0,
            "PrimeFamille": float(prime["primefamille"]) if prime else 0.0,
            "PrimeAffilie": float(prime["primeaffilie"]) if prime else 0.0,
            "PrimeGlobale": float(prime["primeglobale"]) if prime else 0.0,
            "Mode": mode(prime),
            "PrimeBrute": float(brute),
            "PrimeNette": float((brute * Decimal(str(facteur))).quantize(Decimal(1), rounding=ROUND_HALF_UP)),
        })
        vues.add(cle)
    return resultat


def prime_brute_totale(cursor, id_devis, id_operateur=None):
    """Somme des primes des couvertures avant réduction ou majoration (None sans prime par couverture)."""
    primes, _ = primes_resolues(cursor, id_devis)
    if not actives(primes):
        return None
    return sum((Decimal(str(c["PrimeBrute"])) for c in couvertures(cursor, id_devis, id_operateur)), ZERO)


def enregistrer(cursor, id_devis, lignes, id_operateur):
    """Primes saisies à l'écran ([{IdFiliale, PrimeFamille, PrimeAffilie, PrimeGlobale}]) : écrites pour toutes les couvertures
    du devis (couverture absente de la liste : sans prime). Toutes vides : le devis revient aux primes saisies pour tout le devis
    (lignes à 0 gardées si le devis d'origine en a, pour ne pas les reprendre). Ne tarife pas.
    Devis non confirmé dont id_operateur a ouvert la saisie, comme le calcul (sp_creation_devis_sante ne tarife que ses familles)."""
    cursor.execute(
        """SELECT COALESCE(d.confirme, FALSE),
                  EXISTS (SELECT 1 FROM stdnumerosaisiesante n WHERE n.iddevis = d.iddevis AND n.idoperateur = %s)
           FROM stddevis d WHERE d.iddevis = %s""", [id_operateur, id_devis])
    etat = cursor.fetchone()
    if not etat:
        raise ErreurPrimeCouverture("Devis introuvable.")
    if etat[0]:
        raise ErreurPrimeCouverture("Devis confirmé : les primes des collèges ne se modifient plus.")
    if not etat[1]:
        raise ErreurPrimeCouverture("Saisie ouverte par un autre opérateur : continuez-la avant de modifier les primes des collèges.")
    cursor.execute(
        """SELECT f.idfiliale, f.idcollege, f.idoffresante, f.idzonecouverture, co.libellecollege, o.libelleoffre
           FROM stdfiliale f LEFT JOIN stdcollege co ON co.idcollege = f.idcollege LEFT JOIN stdoffre o ON o.idoffre = f.idoffresante
           WHERE f.iddevis = %s ORDER BY f.idfiliale""", [id_devis])
    filiales = {l[0]: l for l in cursor.fetchall()}
    saisies = {}
    for brut in lignes or []:
        if not isinstance(brut, dict):
            raise ErreurPrimeCouverture("Primes des collèges illisibles.")
        try:
            id_filiale = int(brut.get("IdFiliale") or 0)
        except (TypeError, ValueError) as erreur:
            raise ErreurPrimeCouverture("Couverture inconnue.") from erreur
        if id_filiale not in filiales:
            raise ErreurPrimeCouverture("Couverture inconnue de ce devis : rechargez le devis.")
        _, _, _, _, college, formule = filiales[id_filiale]
        nom = libelle(college, formule)
        montants = {colonne: _montant(brut.get(champ)) for champ, colonne in CHAMPS}
        if any(v < 0 for v in montants.values()):
            raise ErreurPrimeCouverture(f"{nom} : prime négative.")
        if sum(1 for v in montants.values() if v > 0) > 1:
            raise ErreurPrimeCouverture(f"{nom} : une seule prime, par famille, par affilié ou globale.")
        saisies[id_filiale] = montants
    actives_saisies = any(v > 0 for m in saisies.values() for v in m.values())
    if not disponible(cursor):
        if actives_saisies:
            raise ErreurPrimeCouverture("Prime de chaque collège indisponible : la migration production 0244 n'est pas appliquée.")
        return False
    cursor.execute("DELETE FROM lephare_sante_prime_couverture WHERE iddevis = %s", [id_devis])
    if not actives_saisies:
        primes_origine, _ = primes_resolues(cursor, id_devis)
        if not actives(primes_origine):
            return False
    vues = set()
    for id_filiale, (_, college, offre, zone, _, _) in filiales.items():
        if (college, offre, zone) in vues:
            continue
        vues.add((college, offre, zone))
        m = saisies.get(id_filiale) or {c: ZERO for _, c in CHAMPS}
        cursor.execute(
            """INSERT INTO lephare_sante_prime_couverture (iddevis, idcollege, idoffresante, idzonecouverture, primefamille,
                   primeaffilie, primeglobale, idoperateur, datemodification)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, now())""",
            [id_devis, college, offre, zone, m["primefamille"], m["primeaffilie"], m["primeglobale"], id_operateur])
    return actives_saisies
