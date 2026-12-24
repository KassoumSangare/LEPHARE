"""
Prime imposée d'un devis désigné par son identifiant (correctif du 2026-12-24, erreur « Le devis 118620125D0469A est déjà
confirmé : ses primes ne peuvent plus être imposées » sur un renouvellement non confirmé).

Le numéro d'un devis est celui de l'affaire : l'affaire nouvelle, ses renouvellements et ses avenants le gardent (1 592 devis
non confirmés partageaient ainsi leur numéro avec un devis confirmé dans la copie de production du 2026-12-23).
sp_maj_manuelle_primes (v2, production 0167) retrouve le devis par ce numéro et prend le premier lu : l'imposition globale
était refusée dès qu'un devis confirmé portait le même numéro et, appelée après un contrôle fait sur le bon devis (imposition
garantie par garantie, montants IA gardés), elle aurait réécrit un autre devis du même numéro, sa police et sa quittance.

imposer_primes() fait les écritures de la procédure sur le seul devis demandé : en-tête du devis (« prime imposée »), contrat
qui en est issu et sa quittance, puis ventilation sur les garanties (sp_lephare_ventiler_prime_imposee). FGA et CEDEAO n'existent
qu'en Automobile ; la prime nette enregistrée comprend le FGA.
"""

from decimal import Decimal

ID_PRODUIT_AUTO = 1


def _montant(valeur):
    return Decimal(str(valeur)) if valeur is not None else Decimal("0")


def devis_du_numero(cursor, numero):
    """Devis visés par un numéro seul (écran qui ne transmet pas l'identifiant), parmi les devis non archivés : les devis non
    confirmés ; s'il n'y en a pas, le dernier devis confirmé (l'imposition sera refusée) ; aucun devis : liste vide. Plus d'un
    identifiant : le numéro ne suffit pas à choisir."""
    cursor.execute(
        "SELECT iddevis, COALESCE(confirme, FALSE) FROM stddevis WHERE TRIM(numerodevis) = TRIM(%s) AND NOT COALESCE(archive, FALSE) "
        "ORDER BY iddevis",
        [numero],
    )
    devis = cursor.fetchall()
    non_confirmes = [d[0] for d in devis if not d[1]]
    return non_confirmes or [d[0] for d in devis[-1:]]


def imposer_primes(cursor, iddevis, prime_annuelle, prime_nette, accessoire, taxe, fga, cedeao, prime_ttc):
    """Écritures de sp_maj_manuelle_primes sur le devis iddevis seul. Renvoie False si le devis n'existe pas.

    À appeler dans une transaction : les écritures vont ensemble."""
    cursor.execute("SELECT idproduit FROM stddevis WHERE iddevis = %s", [iddevis])
    ligne = cursor.fetchone()
    if not ligne:
        return False
    pa, pn, acc, tx, ttc = (_montant(v) for v in (prime_annuelle, prime_nette, accessoire, taxe, prime_ttc))
    fga, cedeao = (_montant(fga), _montant(cedeao)) if ligne[0] == ID_PRODUIT_AUTO else (Decimal("0"), Decimal("0"))
    montants = [pa, pn + fga, acc, tx, fga, cedeao, ttc, iddevis]
    cursor.execute(
        "UPDATE stddevis SET primeimposee = TRUE, primeannuelle = %s, primenette = %s, accessoire = %s, taxe = %s, fga = %s, "
        "cedeao = %s, primettc = %s WHERE iddevis = %s",
        montants,
    )
    cursor.execute("SELECT TRIM(COALESCE(numeropolice, '')), COALESCE(idquittance, 0) FROM stdcontrat WHERE iddevis = %s", [iddevis])
    contrat = cursor.fetchone()
    cursor.execute(
        "UPDATE stdcontrat SET primeimposee = TRUE, primeannuelle = %s, primenette = %s, accessoire = %s, taxe = %s, fga = %s, "
        "cedeao = %s, primettc = %s WHERE iddevis = %s",
        montants,
    )
    if contrat and contrat[0] and contrat[1]:
        cursor.execute(
            "UPDATE stdquittance SET primenette = %s, accessoire = %s, taxe = %s, primettc = %s WHERE idquittance = %s AND numeropolice = %s",
            [pn + fga, acc, tx, ttc, contrat[1], contrat[0]],
        )
    cursor.execute("CALL public.sp_lephare_ventiler_prime_imposee(%s)", [iddevis])
    return True
