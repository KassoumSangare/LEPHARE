# Automobile : sommes de la Sécurité routière et franchises des devis et contrats déjà enregistrés (demande du 2026-12-21 : « la somme de
# la Sécurité routière n'apparaît pas sur la CP », cause dans production/sommes_garanties.py).
#
# 1. Sécurité routière (garantie 169) sans aucun capital : ceux de la formule du véhicule, si elle est de la compagnie et couvre ses places ;
#    sans formule enregistrée, ceux de la seule formule de la compagnie qui a, pour ces places, exactement la prime annuelle du véhicule.
#    Les autres restent sans somme : rien n'est supposé.
# 2. Franchise enregistrée en chiffres accolés (« 10%, minimum: 250 000 » devenu 10250000, imprimé « Franchise 0 ») : taux, minimum et
#    maximum relus du texte gardé sur la ligne, ou sur les autres lignes de la même garantie quand la ligne a perdu le sien.
#
# Aucune prime, aucun total, aucune date n'est modifié. Appliquée deux fois : sans effet. Retour : sans objet (valeurs perdues à l'origine).

import re
from decimal import Decimal

from django.db import migrations

TABLES = (
    {"piece": "stddevis", "id": "iddevis", "detail": "stddevisdetail", "pk": "iddevisdetail", "garantie": "stddevisdetgarantie",
     "fk": "iddevisdet", "complement": "stdcomplementdevisdetailauto"},
    {"piece": "stdcontrat", "id": "idcontrat", "detail": "stdcontratdetail", "pk": "idcontratdetail", "garantie": "stdcontratdetgarantie",
     "fk": "idcontratdetail", "complement": "stdcomplementcontratdetailauto"},
)
# Garantie sans somme, sauf si les personnes transportées (163) du même véhicule portent déjà celles de la formule (AMSA, SUNU)
SANS_SOMME = (
    "COALESCE(g.deces, 0) = 0 AND COALESCE(g.ipp, 0) = 0 AND COALESCE(g.fraismed, 0) = 0"
    " AND NOT EXISTS (SELECT 1 FROM {garantie} AS a WHERE a.{fk} = g.{fk} AND a.idgarantie = 163 AND a.deces > 0)"
)
FRANCHISE_ACCOLEE = "e.idproduit = 1 AND g.franchise > 100 AND g.minfranchise = 0 AND g.maxfranchise = 0"


def _chiffres(texte):
    return re.sub(r"\D", "", str(texte or ""))


def _decomposer(texte):
    """(taux, minimum, maximum) de « Franchise: 10%, minimum: 250 000, maximum: 500 000 » ou « Franchise 30 000 »."""
    taux = re.search(r"(\d+(?:[.,]\d+)?)\s*%", texte)
    reste = texte.replace(taux.group(0), " ") if taux else texte
    maximum = re.search(r"max\w*\s*:?\s*(\d[\d\s]*)", reste, re.I)
    reste = reste.replace(maximum.group(0), " ") if maximum else reste
    minimum = re.search(r"(\d[\d\s]*)", reste)
    return (Decimal(taux.group(1).replace(",", ".")) if taux else Decimal(0), Decimal(_chiffres(minimum and minimum.group(1)) or 0),
            Decimal(_chiffres(maximum and maximum.group(1)) or 0))


def _sommes(cursor, t):
    sans_somme = SANS_SOMME.format(**t)
    cursor.execute(f"""
        UPDATE {t['garantie']} AS g SET deces = f.capitaldeces, ipp = f.capitalipp, fraismed = f.capitalft
        FROM {t['detail']} AS d, {t['piece']} AS e, {t['complement']} AS x, stdformulesecuriteroutiere AS f
        WHERE d.{t['pk']} = g.{t['fk']} AND e.{t['id']} = d.{t['id']} AND x.{t['pk']} = d.{t['pk']}
          AND f.idformule = x.idformulesecuriteroutiere AND f.idformule > 0 AND f.idcompagnie = e.idcompagnie
          AND (f.nombreplace = 0 OR f.nombreplace >= d.nombreplace)
          AND e.idproduit = 1 AND g.idgarantie = 169 AND {sans_somme}""")
    cursor.execute(f"""
        UPDATE {t['garantie']} AS g SET deces = f.capitaldeces, ipp = f.capitalipp, fraismed = f.capitalft
        FROM {t['detail']} AS d JOIN {t['piece']} AS e ON e.{t['id']} = d.{t['id']}
        LEFT JOIN {t['complement']} AS x ON x.{t['pk']} = d.{t['pk']}, stdformulesecuriteroutiere AS f
        WHERE d.{t['pk']} = g.{t['fk']} AND COALESCE(x.idformulesecuriteroutiere, 0) = 0
          AND f.idformule > 0 AND f.idcompagnie = e.idcompagnie AND f.nombreplace = GREATEST(d.nombreplace, 3)
          AND f.primenette > 0 AND f.primenette = g.primeannuelle
          AND (SELECT COUNT(*) FROM stdformulesecuriteroutiere AS a WHERE a.idformule > 0 AND a.idcompagnie = f.idcompagnie
               AND a.nombreplace = f.nombreplace AND a.primenette = f.primenette) = 1
          AND e.idproduit = 1 AND g.idgarantie = 169 AND {sans_somme}""")


def _franchises(cursor):
    lignes = []
    for t in TABLES:
        cursor.execute(f"""
            SELECT DISTINCT g.idgarantie, g.franchise, COALESCE(g.textefranchise, '') FROM {t['garantie']} AS g
            JOIN {t['detail']} AS d ON d.{t['pk']} = g.{t['fk']} JOIN {t['piece']} AS e ON e.{t['id']} = d.{t['id']}
            WHERE {FRANCHISE_ACCOLEE}""")
        lignes += [(t, *ligne) for ligne in cursor.fetchall()]
    textes = {(garantie, franchise): texte for _, garantie, franchise, texte in lignes if _chiffres(texte) == str(int(franchise))}
    for t, garantie, franchise, texte in lignes:
        lu = textes.get((garantie, franchise))
        if not lu or (texte != lu and texte.strip().upper() not in ("", "NEANT")):
            continue
        cursor.execute(f"""
            UPDATE {t['garantie']} AS g SET franchise = %s, minfranchise = %s, maxfranchise = %s, textefranchise = %s
            FROM {t['detail']} AS d, {t['piece']} AS e
            WHERE d.{t['pk']} = g.{t['fk']} AND e.{t['id']} = d.{t['id']} AND {FRANCHISE_ACCOLEE}
              AND g.idgarantie = %s AND g.franchise = %s AND COALESCE(g.textefranchise, '') = %s""",
                       [*_decomposer(lu), lu, garantie, franchise, texte])


def appliquer(apps, schema_editor):
    with schema_editor.connection.cursor() as cursor:
        for t in TABLES:
            _sommes(cursor, t)
        _franchises(cursor)


class Migration(migrations.Migration):

    dependencies = [("production", "0266_auto_reduction_totale")]

    operations = [migrations.RunPython(appliquer, migrations.RunPython.noop)]
