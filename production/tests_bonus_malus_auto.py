"""Réduction socioprofessionnelle et bonus-malus Automobile NSIA (manuel tarifaire v4, production/bonus_malus_auto.py)."""

from datetime import date
from decimal import Decimal
from unittest import mock

from django.test import SimpleTestCase

from . import bonus_malus_auto as bm


class CurseurCategorie:
    def __init__(self, categorie="201"):
        self.categorie = categorie

    def execute(self, sql, params=None):
        pass

    def fetchone(self):
        return (self.categorie,)


@mock.patch.object(bm, "_parametre", side_effect=lambda cle, defaut: Decimal(defaut))
class FormulesTests(SimpleTestCase):
    def test_combinaison(self, _):
        self.assertEqual(bm.combiner(10, 5), Decimal("14.50"))
        self.assertEqual(bm.combiner(0, 10), Decimal("10.00"))

    def test_classes(self, _):
        self.assertEqual([bm.taux_classe(c) for c in "abcdef"], [5, 5, 5, 10, 10, 0])
        self.assertEqual(bm.taux_classe(""), 0)

    def test_malus_mono(self, _):
        self.assertEqual(bm.taux_du_coefficient(bm.coefficient_malus(1, 0)), Decimal("-15.00"))
        self.assertEqual(bm.taux_du_coefficient(bm.coefficient_malus(1, 1)), Decimal("-23.63"))
        # Plafond 1,52 ; bonus antérieur non repris
        self.assertEqual(bm.coefficient_malus(5, 0), Decimal("1.52"))
        self.assertEqual(bm.coefficient_malus(1, 0, Decimal("0.81")), Decimal("1.15"))
        self.assertEqual(bm.taux_du_coefficient(bm.coefficient_malus(1, 0, Decimal("1.15"))), Decimal("-32.25"))

    def test_flotte_jusqu_a_dix(self, _):
        self.assertEqual(bm.taux_flotte(8, 0), Decimal("20.00"))
        self.assertEqual(bm.taux_flotte(8, 2), Decimal("10.00"))
        self.assertEqual(bm.taux_flotte(8, 4), Decimal("0.00"))
        self.assertEqual(bm.taux_flotte(8, 6), Decimal("-22.50"))
        with self.assertRaises(bm.ErreurBonusMalus):
            bm.taux_flotte(8)

    def test_flotte_plus_de_dix(self, _):
        self.assertEqual(bm.taux_flotte(20, sp=30), 20)
        self.assertEqual(bm.taux_flotte(20, sp=50), 0)
        self.assertEqual([bm.taux_flotte(20, sp=s) for s in (70, 80, 95, 130, 160)], [-5, -5, -15, -30, -45])
        with self.assertRaises(bm.ErreurBonusMalus):
            bm.taux_flotte(20, sp=161)

    def test_taux_a_appliquer(self, _):
        donnees = {"TauxReductionCommerciale": "10", "ClasseSocioprofessionnelle": "d", "SinistresResponsables": "1"}
        r = bm.taux_a_appliquer(CurseurCategorie(), {**donnees, "CoefficientPrecedent": "1"}, 1, 89, 7, date(2027, 1, 1), False, 0)
        self.assertEqual((r["TauxReduction"], r["Bns"]), (Decimal("19.00"), Decimal("-15.00")))
        # Sans sinistre ni coefficient : BNS selon l'ancienneté
        r = bm.taux_a_appliquer(CurseurCategorie(), {"ClasseSocioprofessionnelle": "a"}, 1, 89, 7, date(2027, 1, 1), False, 10)
        self.assertEqual((r["TauxReduction"], r["Bns"]), (Decimal("14.50"), None))
        # Flotte : taux de la flotte
        r = bm.taux_a_appliquer(CurseurCategorie(), {"FlotteVehiculesMoyen": "5", "FlotteSinistres": "1"}, 1, 89, 7, date(2027, 1, 1), True, 0)
        self.assertEqual(r["Bns"], Decimal("12.00"))
        # Autres compagnies et Pool TPV : rien ne change
        self.assertIsNone(bm.taux_a_appliquer(CurseurCategorie(), donnees, 21, 89, 7, date(2027, 1, 1), False, 0))
        self.assertIsNone(bm.taux_a_appliquer(CurseurCategorie("204"), donnees, 1, 92, 7, date(2027, 1, 1), False, 0))
        with self.assertRaises(bm.ErreurBonusMalus):
            bm.taux_a_appliquer(CurseurCategorie(), {"ClasseSocioprofessionnelle": "z"}, 1, 89, 7, date(2027, 1, 1), False, 0)
