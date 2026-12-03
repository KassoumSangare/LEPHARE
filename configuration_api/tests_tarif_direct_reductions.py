"""Tarif Auto à lecture directe : réduction commerciale et BNS déduits comme au barème (2026-11-23), jamais sur la RC,
et RC pleine du barème à la place de la RC réduite de 35 % des grilles NSIA (2026-12-03). Tests sans base."""
from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase

from configuration_api import parametrage_auto as pa


def ligne(id_sous_garantie, prime_nette, acquise=True, prime_annuelle=None):
    return {"idsousgarantie": id_sous_garantie, "primenette": Decimal(prime_nette), "acquise": acquise,
            "primeannuelle": Decimal(prime_annuelle if prime_annuelle is not None else prime_nette)}


# Barème d'un véhicule NSIA (RC, CEDEAO, recours, incendie) et ligne cumul (idsousgarantie 0)
SANS_TAUX = [ligne(0, 99999), ligne(1, 60000), ligne(3, 1000), ligne(4, 4000), ligne(10, 6000)]
# BNS 25 % et réduction commerciale 35 % sur tout sauf la RC et la CEDEAO (aucune réduction sur la RC depuis le 2026-12-03)
AVEC_TAUX = [ligne(0, 99999), ligne(1, 60000), ligne(3, 1000), ligne(4, 1950), ligne(10, 2925)]

# Ligne NSIA « VP essence 1 à 2 CV », 12 mois : RC du barème 58 675 publiée à 65 % (FGA 763 = 2 % de 38 150)
GRILLE_VP_2CV = SimpleNamespace(PrimeNette=Decimal(53993), Accessoire=Decimal(6000), Fga=Decimal(763), Cedeao=Decimal(1000))


class PrimesNettesDuBareme(SimpleTestCase):
    def test_hors_cedeao_fga_et_cumul(self):
        self.assertEqual(pa._primes_nettes_bareme(SANS_TAUX + [ligne(2, 1200)]),
                         {"HorsCedeao": Decimal(70000), "Rc": Decimal(60000), "RcAnnuelle": Decimal(60000)})

    def test_garanties_non_acquises_ecartees(self):
        self.assertEqual(pa._primes_nettes_bareme([ligne(1, 31098, prime_annuelle=58675), ligne(10, 6000, acquise=False)]),
                         {"HorsCedeao": Decimal(31098), "Rc": Decimal(31098), "RcAnnuelle": Decimal(58675)})


class PrimesDuBaremeDuVehicule(SimpleTestCase):
    def test_sans_taux_un_seul_appel_au_bareme(self):
        with mock.patch.object(pa, "_lignes_bareme", return_value=SANS_TAUX) as bareme:
            self.assertEqual(pa.primes_bareme_vehicule({"TauxReduction": "0", "Bns": ""}),
                             {"Rc": Decimal(60000), "RcAnnuelle": Decimal(60000), "CoefficientAutres": 1})
        bareme.assert_called_once()

    def test_reductions_sur_les_autres_garanties_seulement(self):
        appels = []

        def bareme(donnees, reduction, bns):
            appels.append((Decimal(reduction), Decimal(bns)))
            return AVEC_TAUX if bns else SANS_TAUX

        with mock.patch.object(pa, "_lignes_bareme", side_effect=bareme):
            resultat = pa.primes_bareme_vehicule({"TauxReduction": "35", "Bns": "25"})
        self.assertEqual(appels, [(Decimal(0), Decimal(0)), (Decimal(35), Decimal(25))])
        self.assertEqual(resultat["Rc"], Decimal(60000))
        # Recours et incendie : 4 875 au lieu de 10 000
        self.assertEqual(resultat["CoefficientAutres"], Decimal(4875) / Decimal(10000))

    def test_rc_seule_au_bareme_bns_seul(self):
        with mock.patch.object(pa, "_lignes_bareme", return_value=[ligne(1, 60000), ligne(3, 1000)]):
            self.assertEqual(pa.primes_bareme_vehicule({"TauxReduction": "10", "Bns": "20"})["CoefficientAutres"], Decimal("0.8"))


class GrilleRcPleine(SimpleTestCase):
    def test_rc_pleine_sans_reduction(self):
        bareme = {"Rc": Decimal(58675), "RcAnnuelle": Decimal(58675), "CoefficientAutres": Decimal(1)}
        montants = pa.montants_grille_rc_pleine(GRILLE_VP_2CV, bareme)
        # 53 993 + 35 % de 58 675 ; FGA = 2 % de 58 675
        self.assertEqual(montants, {"PrimeNette": Decimal(74529), "Accessoire": Decimal(6000), "Fga": Decimal(1174), "Cedeao": Decimal(1000)})
        self.assertEqual(pa._taxe_et_ttc(montants), {"Taxe": Decimal(11677), "PrimeTtc": Decimal(94380)})
        self.assertEqual(pa.prime_annuelle_rc_pleine(GRILLE_VP_2CV, bareme), Decimal(74529))

    def test_reductions_hors_rc(self):
        bareme = {"Rc": Decimal(58675), "RcAnnuelle": Decimal(58675), "CoefficientAutres": Decimal("0.5")}
        montants = pa.montants_grille_rc_pleine(GRILLE_VP_2CV, bareme)
        # RC entière + moitié des autres garanties (53 993 - 38 139)
        self.assertEqual(montants["PrimeNette"], Decimal(58675) + ((Decimal(53993) - Decimal(58675) * Decimal("0.65")) / 2).quantize(Decimal(1)))
        self.assertEqual(montants["Fga"], Decimal(1174))
        # Prime annuelle avant réductions
        self.assertEqual(pa.prime_annuelle_rc_pleine(GRILLE_VP_2CV, bareme), Decimal(74529))

    def test_prorata_rc_de_la_periode(self):
        grille_6_mois = SimpleNamespace(PrimeNette=Decimal(28616), Accessoire=Decimal(6000), Fga=Decimal(404), Cedeao=Decimal(1000))
        montants = pa.montants_grille_rc_pleine(grille_6_mois, {"Rc": Decimal(31098), "RcAnnuelle": Decimal(58675), "CoefficientAutres": Decimal(1)})
        self.assertEqual(montants["PrimeNette"], Decimal(28616) + (Decimal(31098) * Decimal("0.35")).quantize(Decimal(1)))
        self.assertEqual(montants["Fga"], Decimal(622))

    def test_grille_deja_a_rc_pleine_inchangee(self):
        grille = SimpleNamespace(PrimeNette=Decimal(74529), Accessoire=Decimal(6000), Fga=Decimal(1174), Cedeao=Decimal(1000))
        montants = pa.montants_grille_rc_pleine(grille, {"Rc": Decimal(58675), "RcAnnuelle": Decimal(58675), "CoefficientAutres": Decimal(1)})
        self.assertEqual((montants["PrimeNette"], montants["Fga"]), (Decimal(74529), Decimal(1174)))

    def test_sans_rc_au_bareme_ligne_gardee(self):
        montants = pa.montants_grille_rc_pleine(GRILLE_VP_2CV, {"Rc": Decimal(0), "RcAnnuelle": Decimal(0), "CoefficientAutres": Decimal(1)})
        self.assertEqual((montants["PrimeNette"], montants["Fga"]), (Decimal(53993), Decimal(763)))


class LibelleDesReductions(SimpleTestCase):
    def test_libelles(self):
        self.assertEqual(pa._reductions_texte(Decimal(25), Decimal(35)), "BNS 25 % et réduction commerciale 35 % déduits")
        self.assertEqual(pa._reductions_texte(Decimal(25), Decimal(0)), "BNS 25 % déduit")
        self.assertEqual(pa._reductions_texte(Decimal(0), Decimal("12.50")), "réduction commerciale 12,5 % déduite")
        self.assertEqual(pa._reductions_texte(Decimal(0), Decimal(0)), "")
