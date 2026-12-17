from decimal import Decimal
from unittest import mock

from django.test import SimpleTestCase

from . import reduction_flotte as rf
from .serializers import GarantieVehiculeFlotteSerializer


class CurseurFactice:
    """Curseur qui répond aux requêtes dans l'ordre et garde chaque requête exécutée."""

    def __init__(self, reponses):
        self.reponses = list(reponses)
        self.requetes = []
        self.courante = None

    def execute(self, sql, params=None):
        self.requetes.append((" ".join(sql.split()), params))
        self.courante = self.reponses.pop(0) if self.reponses else []

    def fetchone(self):
        return self.courante[0] if self.courante else None

    def fetchall(self):
        return self.courante


class CalculTests(SimpleTestCase):
    def test_taux_de_la_tranche_arrondi_au_franc(self):
        self.assertEqual(rf.reduire(100000, 10, 0), Decimal(90000))
        # 12 345 x 0,90 = 11 110,5 : arrondi au franc supérieur, comme ROUND de PostgreSQL
        self.assertEqual(rf.reduire(12345, 10, 0), Decimal(11111))
        self.assertEqual(rf.reduire(0, 30, 0), Decimal(0))

    def test_reduction_commerciale_apres_le_taux_de_la_tranche(self):
        # 100 000 x 0,80 = 80 000, puis x 0,95
        self.assertEqual(rf.reduire(100000, 20, 5), Decimal(76000))
        self.assertEqual(rf.taux_global(20, 5), Decimal("24.00"))
        self.assertEqual(rf.taux_global(15, 0), Decimal("15.00"))

    def test_sans_tranche_prime_inchangee(self):
        self.assertEqual(rf.reduire(54321, 0, 0), Decimal(54321))


class SansMigrationTests(SimpleTestCase):
    def test_rien_sans_les_tables(self):
        curseur = CurseurFactice([[(False,)]])
        self.assertIsNone(rf.appliquer(curseur, 12))
        self.assertEqual(len(curseur.requetes), 1)

    def test_taux_affiche_nul_sans_les_tables(self):
        self.assertEqual(rf.taux_applique(CurseurFactice([[(False,)]]), 12), (0, 0))

    def test_marquage_ignore_sans_les_tables(self):
        curseur = CurseurFactice([[(False,)]])
        rf.marquer_bareme(curseur, 12, 34)
        self.assertEqual(len(curseur.requetes), 1)


class HorsChampTests(SimpleTestCase):
    def _appliquer(self, devis):
        curseur = CurseurFactice([[(True,)], [devis]])
        return rf.appliquer(curseur, 12), curseur

    def test_devis_mono_ou_autre_branche_ou_confirme(self):
        from datetime import date

        for devis in (
            (1, 1, date(2026, 12, 7), False, False, "AFN"),  # véhicule seul
            (1, 2, date(2026, 12, 7), True, False, "AFN"),  # autre branche
            (1, 1, date(2026, 12, 7), True, True, "AFN"),  # devis confirmé
        ):
            resultat, curseur = self._appliquer(devis)
            self.assertIsNone(resultat)
            self.assertEqual(len(curseur.requetes), 2)

    def test_flotte_sans_vehicule_au_bareme(self):
        from datetime import date

        curseur = CurseurFactice([[(True,)], [(1, 1, date(2026, 12, 7), True, False, "REN")], []])
        self.assertIsNone(rf.appliquer(curseur, 12))


class GarantiesSaisiesTests(SimpleTestCase):
    def test_prime_imposee_fixe_et_prime_rechargee_nouvelle_base(self):
        # Garantie 5 imposée ; 6 renvoyée réduite (gardée) ; 7 rechargée au barème (nouvelle base) ; 8 jamais suivie
        lignes = [
            (501, 5, Decimal(12345), Decimal(9000)),
            (601, 6, Decimal(9000), Decimal(9000)),
            (701, 7, Decimal(10000), Decimal(9000)),
            (801, 8, Decimal(4000), None),
        ]
        curseur = CurseurFactice([[(True,)], [(1,)], lignes])
        garanties = [{"id_garantie": i, "imposee": i == 5} for i in (5, 6, 7, 8)]
        rf.noter_garanties_saisies(curseur, 34, garanties)
        suite = curseur.requetes[3:]
        self.assertEqual(len(suite), 2)
        self.assertIn("INSERT INTO lephare_auto_flotte_garantie", suite[0][0])
        self.assertEqual(suite[0][1], [501, 34, Decimal(12345), Decimal(12345), True])
        self.assertIn("DELETE FROM lephare_auto_flotte_garantie", suite[1][0])
        self.assertEqual(suite[1][1], [701])

    def test_vehicule_hors_reduction_inchange(self):
        curseur = CurseurFactice([[(True,)], []])
        rf.noter_garanties_saisies(curseur, 34, [{"id_garantie": 5, "imposee": True}])
        self.assertEqual(len(curseur.requetes), 2)

    def test_indicateur_imposee_facultatif(self):
        donnees = {"id_garantie": 5, "prime_annuelle": "1000", "prime_nette": "900"}
        serializer = GarantieVehiculeFlotteSerializer(data=donnees)
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertFalse(serializer.validated_data["imposee"])
        serializer = GarantieVehiculeFlotteSerializer(data={**donnees, "imposee": True})
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertTrue(serializer.validated_data["imposee"])


class TrancheTests(SimpleTestCase):
    def test_taux_le_plus_fort_et_commercial(self):
        curseur = CurseurFactice([[(Decimal("15.00"), Decimal("2.00"))]])
        self.assertEqual(rf.tranche(curseur, 1, 6, "2026-12-07"), (Decimal("15.00"), Decimal("2.00")))
        self.assertIn("GREATEST", curseur.requetes[0][0])
        self.assertEqual(curseur.requetes[0][1], [1, 1, 6, "2026-12-07"])

    def test_sans_tranche(self):
        self.assertEqual(rf.tranche(CurseurFactice([[]]), 1, 1, "2026-12-07"), (0, 0))

    @mock.patch.object(rf, "_devis_incorporation", return_value={"police": "P1", "forfaitaire": False})
    def test_incorporation_compte_les_vehicules_de_la_police(self, _):
        curseur = CurseurFactice([[("AB 123 CD", True)], [("ab-123-cd",), ("XY 1",), ("XY 2",)], []])
        self.assertEqual(rf._effectif(curseur, 12, "INC"), 3)
        self.assertEqual(rf._effectif(CurseurFactice([[("A", True), ("B", True)]]), 12, "AFN"), 2)

    @mock.patch.object(rf, "_devis_incorporation", return_value={"police": "P1", "forfaitaire": False})
    def test_categories_hors_flotte_non_comptees(self, _):
        # Manuel NSIA v4 : catégories 204, 206, 207, 208 et offres VTC jamais comptées
        self.assertEqual(rf._effectif(CurseurFactice([[("A", True), ("B", False), ("C", True)]]), 12, "AFN"), 2)
        curseur = CurseurFactice([[("A", True)], [("XY 1",), ("XY 2",)], [("XY 2",)]])
        self.assertEqual(rf._effectif(curseur, 12, "INC"), 2)
        self.assertEqual(curseur.requetes[0][1][0], rf.CATEGORIES_FLOTTE)
