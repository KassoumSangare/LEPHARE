"""
Automobile : sommes garanties et franchises d'un véhicule (demande du 2026-12-21 : « la somme de la Sécurité routière n'apparaît pas
sur la CP »).

Constat : sp_correction_devis (tarif à lecture directe, primes imposées, garantie ajoutée ou retirée) remplace les capitaux décès / IPT /
frais de traitement et la franchise de chaque garantie par ceux qu'elle reçoit. L'écran envoyait des capitaux à 0 et les chiffres accolés
du texte de la franchise (« 10%, minimum: 250 000 » : 10250000) : les Conditions Particulières sortaient sans les sommes de la Sécurité
routière et avec « Franchise 0 ».

Règle : ce que la correction n'indique pas reste ce que le moteur vient d'écrire (sp_enregistrement_vehicule) ; la Sécurité routière
ajoutée hors de l'offre prend les sommes de la formule du véhicule. Devis et contrats déjà enregistrés : migration production 0267.
"""

import re
from decimal import Decimal

# Sécurité routière, et sa forme au barème des catégories 3 et 4 (personnes transportées)
SECURITE_ROUTIERE = (169, 163)
CAPITAUX = ("capital_deces", "capital_ipp", "capital_ft")


def _chiffres(texte):
    return re.sub(r"\D", "", str(texte or ""))


def _montant(trouve):
    return Decimal(_chiffres(trouve.group(1)) or 0) if trouve else Decimal(0)


def decomposer_franchise(texte):
    """(taux, minimum, maximum) d'un texte de fn_franchise_texte : « Franchise: 10%, minimum: 250 000 », « Franchise 30 000 », « NEANT »."""
    reste = str(texte or "")
    taux = re.search(r"(\d+(?:[.,]\d+)?)\s*%", reste)
    if taux:
        reste = reste.replace(taux.group(0), " ")
    maximum = re.search(r"max\w*\s*:?\s*(\d[\d\s]*)", reste, re.I)
    if maximum:
        reste = reste.replace(maximum.group(0), " ")
    return (Decimal(taux.group(1).replace(",", ".")) if taux else Decimal(0),
            _montant(re.search(r"(\d[\d\s]*)", reste)), _montant(maximum))


def completer(cursor, id_devis, garanties):
    """Complète la liste reçue par la correction d'un devis à un véhicule : capitaux et franchise non indiqués repris du véhicule enregistré."""
    cursor.execute(
        "SELECT g.idgarantie, COALESCE(g.deces, 0), COALESCE(g.ipp, 0), COALESCE(g.fraismed, 0), g.textefranchise"
        " FROM stddevisdetgarantie AS g JOIN stddevisdetail AS d ON d.iddevisdetail = g.iddevisdet"
        " WHERE d.iddevis = %s AND (SELECT COUNT(*) FROM stddevisdetail AS x WHERE x.iddevis = d.iddevis) = 1",
        [id_devis],
    )
    enregistrees = {ligne[0]: ligne[1:] for ligne in cursor.fetchall()}
    for g in garanties or []:
        enregistree = enregistrees.get(int(g["id_garantie"]))
        if enregistree is None:
            continue
        if not any(g.get(champ) for champ in CAPITAUX):
            g.update(zip(CAPITAUX, enregistree[:3]))
        # Franchise non modifiée à l'écran, reçue en chiffres accolés
        recue = Decimal(str(g.get("montant_franchise") or 0))
        if recue > 100 and not g.get("franchise_minimum") and not g.get("franchise_maximum") and _chiffres(enregistree[3]) == str(int(recue)):
            taux, minimum, maximum = decomposer_franchise(enregistree[3])
            g.update(montant_franchise=taux, taux_franchise=taux, franchise_minimum=minimum, franchise_maximum=maximum)


def appliquer_formule(cursor, id_devis):
    """Sommes de la formule du véhicule pour une Sécurité routière qui n'en a aucune (garantie ajoutée hors de l'offre).

    Une seule ligne porte les sommes : AMSA et SUNU les ont sur les personnes transportées, la ligne 169 y reste sans somme."""
    cursor.execute(
        "UPDATE stddevisdetgarantie AS g SET deces = f.capitaldeces, ipp = f.capitalipp, fraismed = f.capitalft"
        " FROM stddevisdetail AS d, stddevis AS e, stdcomplementdevisdetailauto AS x, stdformulesecuriteroutiere AS f"
        " WHERE d.iddevisdetail = g.iddevisdet AND e.iddevis = d.iddevis AND x.iddevisdetail = d.iddevisdetail"
        " AND f.idformule = x.idformulesecuriteroutiere AND f.idformule > 0 AND f.idcompagnie = e.idcompagnie"
        " AND (f.nombreplace = 0 OR f.nombreplace >= d.nombreplace)"
        " AND e.iddevis = %s AND g.idgarantie = ANY(%s)"
        " AND COALESCE(g.deces, 0) = 0 AND COALESCE(g.ipp, 0) = 0 AND COALESCE(g.fraismed, 0) = 0"
        " AND NOT EXISTS (SELECT 1 FROM stddevisdetgarantie AS a WHERE a.iddevisdet = g.iddevisdet AND a.idgarantie = ANY(%s) AND a.deces > 0)",
        [id_devis, list(SECURITE_ROUTIERE), list(SECURITE_ROUTIERE)],
    )
