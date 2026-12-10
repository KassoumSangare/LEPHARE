"""Suppression d'un contrat dont la quittance a été encaissée puis annulée (production/suppression.py), sans base."""

from decimal import Decimal

from django.test import SimpleTestCase

from production.suppression import encaissements_annules_seulement


def caisse(lignes, valides, net):
    return {"lignes": lignes, "valides": valides, "net": Decimal(net)}


class EncaissementsAnnules(SimpleTestCase):
    def test_pieces_annulees_et_contre_passees(self):
        self.assertTrue(encaissements_annules_seulement(Decimal("0"), caisse(2, 0, "0")))
        self.assertTrue(encaissements_annules_seulement(None, caisse(4, 0, "0.0000")))

    def test_sans_encaissement(self):
        self.assertFalse(encaissements_annules_seulement(Decimal("0"), caisse(0, 0, "0")))

    def test_encaissement_en_vigueur(self):
        self.assertFalse(encaissements_annules_seulement(Decimal("50000"), caisse(1, 1, "50000")))
        # Une pièce annulée puis un nouvel encaissement
        self.assertFalse(encaissements_annules_seulement(Decimal("50000"), caisse(3, 1, "50000")))

    def test_net_non_nul_ou_quittance_encore_encaissee(self):
        self.assertFalse(encaissements_annules_seulement(Decimal("0"), caisse(1, 0, "50000")))
        self.assertFalse(encaissements_annules_seulement(Decimal("10"), caisse(2, 0, "0")))
