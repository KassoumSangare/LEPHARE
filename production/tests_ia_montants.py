"""IA : montants exacts du fichier (décomposition HT / accessoire / taxe / TTC) et répartition au franc près. Sans base de données."""

from decimal import Decimal as D

from django.test import SimpleTestCase

from .ia_montants_imposes import decomposer, realigner, repartir


class DecompositionDesPrimesDuFichier(SimpleTestCase):
    def test_cga_2_millions(self):
        # 4 240 HT, 6 000 TTC à 14,5 % : accessoire 1 000, taxe 760
        pn, acc, ttc = decomposer(4240, 6000, 14.5)
        self.assertEqual((pn, acc, ttc), (D("4240.00"), D("1000"), D("6000.00")))
        self.assertEqual(ttc - pn - acc, D("760.00"))

    def test_primes_propres_a_chaque_assure(self):
        pn, acc, ttc = decomposer(151058, 184410, 14.5)
        self.assertEqual(acc, D("9999"))
        self.assertEqual(ttc - pn - acc, D("23353.00"))

    def test_centimes_du_fichier_gardes(self):
        pn, _acc, ttc = decomposer("309301.033", "363691.35", 14.5)
        self.assertEqual((pn, ttc), (D("309301.03"), D("363691.35")))

    def test_une_seule_prime_ne_suffit_pas(self):
        self.assertIsNone(decomposer(4240, 0, 14.5))
        self.assertIsNone(decomposer(0, 6000, 14.5))
        self.assertIsNone(decomposer(None, "", 14.5))

    def test_ttc_inferieure_a_la_taxe_sans_accessoire_negatif(self):
        pn, acc, ttc = decomposer(5000, 5100, 14.5)
        self.assertEqual(acc, D("0"))
        self.assertEqual(ttc - pn - acc, D("100.00"))


class Repartition(SimpleTestCase):
    def test_somme_juste_au_franc(self):
        parts = repartir(4240, [2120, 2120, 0])
        self.assertEqual(parts, [D(2120), D(2120), D(0)])
        self.assertEqual(sum(repartir(1000, [1, 1, 1])), D(1000))

    def test_parts_egales_sans_poids(self):
        self.assertEqual(repartir(10, [0, 0]), [D(5), D(5)])

    def test_centimes(self):
        parts = repartir(D("309301.03"), [1, 1], D("0.01"))
        self.assertEqual(sum(parts), D("309301.03"))


class RealignerTests(SimpleTestCase):
    """Prime du devis imposée après l'import ou le renouvellement (2026-12-14) : les montants gardés suivent la prime actuelle."""

    def montants(self, source="RENOUVELLEMENT", ttc="6000"):
        return {m: {"PrimeNette": D("4240"), "Accessoire": D("1000"), "PrimeTtc": D(ttc), "CapitalDeces": D("2000000"),
                    "CapitalInfirmite": D("2000000"), "IdOffre": 154, "Source": source} for m in ("A", "B", "C")}

    def test_sans_ecart_montants_inchanges(self):
        gardes = self.montants()
        self.assertIs(realigner(gardes, [("A", 4240), ("B", 4240), ("C", 4240)], (12720, 3000, 18000)), gardes)

    def test_fichier_en_centimes_garde_malgre_l_arrondi_a_5_francs(self):
        gardes = self.montants("FICHIER", "6000.50")
        self.assertIs(realigner(gardes, [("A", 4240), ("B", 4240), ("C", 4240)], (12720, 3000, 18005)), gardes)

    def test_prime_imposee_ensuite_repartie_sur_les_assures(self):
        refaits = realigner(self.montants(), [("A", 4000), ("B", 4000), ("C", 2000)], (10000, 2000, 13741))
        self.assertEqual([refaits[m]["PrimeNette"] for m in "ABC"], [4000, 4000, 2000])
        self.assertEqual(sum(refaits[m]["Accessoire"] for m in "ABC"), 2000)
        self.assertEqual(sum(refaits[m]["PrimeTtc"] for m in "ABC"), 13741)
        self.assertEqual(refaits["A"]["IdOffre"], 154)

    def test_assure_sans_montant_garde_ou_lignes_incoherentes(self):
        gardes = self.montants()
        self.assertIs(realigner(gardes, [("A", 4240), ("Z", 4240)], (8480, 2000, 9000)), gardes)
        self.assertIs(realigner(gardes, [("A", 4240), ("B", 4240), ("C", 4240)], (20000, 3000, 26000)), gardes)
