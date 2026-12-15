import re
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.test import SimpleTestCase

from . import avenants

BASE = {"idproduit": 8, "numeropolice": "P1", "dateeffet": date(2026, 1, 1), "dateexpiration": date(2026, 12, 31)}


def contrat(prime, accessoire=0, taxe=0, fga=0, cedeao=0):
    return {"idcontrat": 1, "effet": date(2026, 1, 1), "expiration": date(2026, 12, 31), "primenette": Decimal(prime),
            "accessoire": Decimal(accessoire), "taxe": Decimal(taxe), "fga": Decimal(fga), "cedeao": Decimal(cedeao),
            "primettc": Decimal(prime) + accessoire + taxe}


def ligne(matricule, prime, taxe=0, fga=0, garanties=()):
    return {"idcontratdetail": 1, "matricule": matricule, "primenette": Decimal(prime), "taxe": Decimal(taxe),
            "fga": Decimal(fga), "garanties": list(garanties)}


class RistourneTests(SimpleTestCase):
    """Ristourne d'un avenant (2026-12-15) : une part de la prime facturée, même si les lignes n'en font pas le total."""

    def ristourne(self, entete, lignes, produit=8, jour=date(2026, 1, 1)):
        with mock.patch.object(avenants, "_alias_immatriculation", return_value={}), \
                mock.patch.object(avenants, "_lignes", side_effect=[[entete], lignes]):
            return avenants._ristournes(mock.MagicMock(), {**BASE, "idproduit": produit}, jour, [l["matricule"] for l in lignes])

    def test_prime_sur_l_en_tete_seul(self):
        r = self.ristourne(contrat(1500000, 50000, 224750), [ligne("", 0, garanties=[[12, 0], [65, 0]])])
        self.assertEqual(r[""]["Ht"], 1500000)
        self.assertEqual(r[""]["Taxe"].quantize(Decimal("1")), 217500)

    def test_lignes_au_dessus_de_la_prime_facturee(self):
        r = self.ristourne(contrat(900, 100, 145), [ligne("1", 600, 87), ligne("2", 1200, 174)], produit=2)
        self.assertEqual((r["1"]["Ht"], r["2"]["Ht"]), (300, 600))
        self.assertEqual((r["1"]["Taxe"], r["2"]["Taxe"]), (Decimal("43.5"), 87))

    def test_lignes_egales_a_la_prime_inchangees(self):
        r = self.ristourne(contrat(1800, 100, 275), [ligne("1", 600, 87), ligne("2", 1201, 174)], produit=2)
        self.assertEqual((r["1"]["Ht"], r["2"]["Ht"], r["2"]["Taxe"]), (600, 1201, 174))

    def test_auto_hors_cedeao(self):
        # En-tête : prime nette FGA compris ; ligne : CEDEAO comprise, FGA à part
        r = self.ristourne(contrat(102000, 9000, 15950, 1000, 1000),
                           [ligne("AA1", 101000, 14500, 1000, [[1, 100000], [3, 1000]])], produit=1)
        self.assertEqual((r["AA1"]["Ht"], r["AA1"]["Fga"]), (100000, 1000))

    def test_part_restant_a_courir(self):
        r = self.ristourne(contrat(36500), [ligne("", 0)], jour=date(2026, 12, 31))
        self.assertEqual(r[""]["Ht"], 100)


class PostgreSQL11Tests(SimpleTestCase):
    """Les serveurs sont en PostgreSQL 11, les postes en version plus récente : l'émission des avenants échouait sur
    pg_attribute.attgenerated, absent de la version 11."""

    INTERDITS = re.compile(
        r"\battgenerated\b\s*(=|<|IS)|\bregexp_(like|count|substr|instr)\s*\(|\bjsonb_path_\w+\s*\(|\bstring_to_table\s*\("
        r"|\bdate_bin\s*\(|\bany_value\s*\(|\btrim_scale\s*\(|\bWITH TIES\b|\bAS (NOT )?MATERIALIZED\b|\bMERGE INTO\b")

    def test_aucune_syntaxe_posterieure_a_la_version_11(self):
        racine = Path(settings.BASE_DIR)
        trouves = []
        for application in ("production", "sante", "customer", "finance", "commissions", "autorisations", "institutionnel",
                            "configuration_api", "core"):
            for fichier in (racine / application).rglob("*"):
                if fichier.suffix in (".py", ".sql") and not fichier.name.startswith("tests"):
                    texte = fichier.read_text(encoding="utf-8", errors="replace")
                    trouves += [f"{fichier.relative_to(racine)} : {m.group(0)}" for m in self.INTERDITS.finditer(texte)]
        self.assertEqual(trouves, [])
