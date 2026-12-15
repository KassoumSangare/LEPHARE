"""
Filtres communs des écrans de finance (demande du 2026-12-15) : produit (Automobile, Individuelle Accidents, Santé…) et
recherche libre, en plus de la compagnie et de la période. Commissions du cabinet, reversements aux compagnies, état des
encaissements et apporteurs d'affaires.

?produit= : un n° de produit, ou plusieurs séparés par des virgules (un onglet de la Gestion des devis peut en réunir plusieurs).
?q= : mots cherchés sans tenir compte des accents, des majuscules ni de la ponctuation.
"""

from customer.personnes import normaliser

LONGUEUR_RECHERCHE = 100
CHAMPS_COMMISSION = ("Client", "NumeroPolice", "PoliceCompagnie", "NumeroQuittance", "NumeroBordereau", "NumeroReversement",
                     "Reclamation", "Compagnie", "Assurance")
CHAMPS_ENCAISSEMENT = ("Client", "NumeroPolice", "NumeroQuittance", "NumeroPiece", "Reference", "Banque", "Compagnie", "Branche")


def produits_demandes(valeur):
    """Nos des produits demandés, sans doublon (vide : tous les produits). ValueError si la valeur n'est pas une liste de nos."""
    ids = []
    for morceau in str(valeur or "").split(","):
        morceau = morceau.strip()
        if not morceau:
            continue
        if not morceau.isascii() or not morceau.isdigit() or len(morceau) > 6:
            raise ValueError("Produit : valeur invalide.")
        if int(morceau) not in ids:
            ids.append(int(morceau))
    return ids


def recherche_demandee(valeur):
    return " ".join(str(valeur or "").split())[:LONGUEUR_RECHERCHE]


def correspond(recherche, valeurs):
    """Chaque mot cherché figure dans l'une des valeurs ; un n° saisi sans ses espaces ni ses barres est reconnu aussi."""
    mots = normaliser(recherche).split()
    if not mots:
        return True
    textes = [normaliser(v) for v in valeurs if v not in (None, "")]
    if all(any(mot in texte for texte in textes) for mot in mots):
        return True
    serre = "".join(mots)
    return any(serre in texte.replace(" ", "") for texte in textes)


def retenir(lignes, recherche, champs):
    if not normaliser(recherche):
        return lignes
    return [l for l in lignes if correspond(recherche, [l.get(champ) for champ in champs])]


def libelle_produits(ids):
    """Produits du filtre en toutes lettres, pour les titres des états imprimés et des classeurs (« Automobile »)."""
    if not ids:
        return ""
    from django.db import connection

    from .views_bordereaux import _branche

    with connection.cursor() as cursor:
        cursor.execute("SELECT idproduit, libelleproduit FROM stdproduit WHERE idproduit = ANY(%s)", [list(ids)])
        libelles = dict(cursor.fetchall())
    return ", ".join(_branche(i, libelles[i]) for i in ids if i in libelles)


def texte_filtres(produits="", recherche=""):
    """Filtres rappelés sous le titre d'un état : « Produit : Automobile - Recherche : … » (vide sans filtre)."""
    return " - ".join(x for x in (f"Produit : {produits}" if produits else "", f"Recherche : {recherche}" if recherche else "") if x)
