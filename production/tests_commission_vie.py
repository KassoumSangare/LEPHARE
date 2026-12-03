"""Taux de commission de la branche Vie par offre commerciale (demande du 2026-12-03 : AFA 30 %, Retraite complémentaire 2 %) :
saisie dans Réglages Vie, lecture des offres, taux d'un devis (offre, sinon compagnie, sans la migration 0238 : compagnie)."""
from decimal import Decimal
from unittest import mock

from django.test import SimpleTestCase

from configuration_api import parametrage_vie
from configuration_api.parametrage import ErreurParametrage
from production import afa, vie_offres


class SaisieTauxTests(SimpleTestCase):
    def test_vide_taux_de_la_compagnie(self):
        for valeur in (None, "", "  "):
            self.assertIsNone(parametrage_vie._taux(valeur))

    def test_pourcentages_acceptes(self):
        self.assertEqual(parametrage_vie._taux("30"), Decimal("30.00"))
        self.assertEqual(parametrage_vie._taux(2), Decimal("2.00"))
        self.assertEqual(parametrage_vie._taux("2,5 %"), Decimal("2.50"))
        self.assertEqual(parametrage_vie._taux("0"), Decimal("0.00"))

    def test_hors_bornes_ou_texte_refuses(self):
        for valeur in ("101", "-1", "abc", "NaN"):
            with self.subTest(valeur=valeur), self.assertRaises(ErreurParametrage):
                parametrage_vie._taux(valeur)


class LectureOffreTests(SimpleTestCase):
    LIGNE = (2, "RETRAITE", "Retraite complémentaire", "COTISATION", "MENSUELLE", 192, "RENTE À TERME", "", True, 2)

    def test_sans_colonne_du_taux(self):
        self.assertIsNone(vie_offres._offre(self.LIGNE)["TauxCommission"])

    def test_avec_taux(self):
        offre = vie_offres._offre(self.LIGNE + (Decimal("2.00"),))
        self.assertEqual(offre["TauxCommission"], 2.0)
        self.assertEqual(offre["Code"], "RETRAITE")
        self.assertIsNone(vie_offres._offre(self.LIGNE + (None,))["TauxCommission"])

    def test_offre_afa_par_defaut_sans_taux(self):
        self.assertIn("TauxCommission", vie_offres.OFFRE_AFA)


class TauxDuDevisTests(SimpleTestCase):
    def _curseur(self, fonction_presente, taux):
        curseur = mock.MagicMock()
        curseur.fetchone.side_effect = [(fonction_presente,), (taux,)]
        return curseur

    def test_taux_de_l_offre_puis_compagnie(self):
        curseur = self._curseur(True, Decimal("2.00"))
        self.assertEqual(afa.taux_commission_devis(curseur, 27185, 31, "2026-12-03"), Decimal("2.00"))
        requete, parametres = curseur.execute.call_args_list[1].args
        self.assertIn("fn_lephare_taux_commission_vie", requete)
        self.assertIn("fn_get_taux_commission", requete)
        self.assertEqual(parametres, [27185, afa.ID_PRODUIT_VIE, 31, "2026-12-03"])

    def test_sans_migration_taux_de_la_compagnie(self):
        curseur = self._curseur(False, Decimal("30.00"))
        self.assertEqual(afa.taux_commission_devis(curseur, 27185, 31, "2026-12-03"), Decimal("30.00"))
        requete, parametres = curseur.execute.call_args_list[1].args
        self.assertNotIn("fn_lephare_taux_commission_vie", requete)
        self.assertEqual(parametres, [afa.ID_PRODUIT_VIE, 31, "2026-12-03"])

    def test_aucun_taux(self):
        self.assertEqual(afa.taux_commission_devis(self._curseur(True, None), 1, 31, "2026-12-03"), Decimal("0"))
