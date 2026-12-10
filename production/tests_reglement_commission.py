"""Règlement d'une commission par l'assureur (demande du 2026-12-10) : un même chèque ne s'encaisse qu'une fois ; quand il règle
plusieurs affaires, leur somme est égale au montant du chèque (production/views_finance.py)."""
from datetime import date
from decimal import Decimal

from django.test import SimpleTestCase

from production.views_finance import ErreurFinance, cle_reglement, francs_texte, imputer_reglement, message_deja_saisi


def ligne(ident, reste, quittance=None, reclamation=1):
    return {"IdDetailReversement": ident, "Reste": reste, "NumeroQuittance": quittance or f"Q{ident}", "IdReclamation": reclamation}


class CleReglementTests(SimpleTestCase):
    def test_cheque_par_numero_et_banque(self):
        self.assertEqual(cle_reglement("CHQ", "BA-197 4814", 12), cle_reglement("CHQ", "ba1974814", "12"))
        self.assertNotEqual(cle_reglement("CHQ", "1974814", 12), cle_reglement("CHQ", "1974814", 13))

    def test_virement_et_paiement_mobile_par_reference_seule(self):
        self.assertEqual(cle_reglement("VIR", "VIR 2026/118", 4), cle_reglement("VIR", "vir2026118", None))
        self.assertNotEqual(cle_reglement("VIR", "118", 0), cle_reglement("PYM", "118", 0))

    def test_especes_sans_recu_non_controlees(self):
        self.assertIsNone(cle_reglement("ESP", ""))
        self.assertIsNone(cle_reglement("ESP", " - "))


class ImputationTests(SimpleTestCase):
    def setUp(self):
        self.lignes = [ligne(1, 100000), ligne(2, 50000), ligne(3, 25000, reclamation=2)]

    def test_plusieurs_affaires_egales_au_cheque(self):
        parts = imputer_reglement(Decimal("175000"), self.lignes, [
            {"IdDetailReversement": 1, "Montant": 100000}, {"IdDetailReversement": 2, "Montant": "50 000"},
            {"IdDetailReversement": 3, "Montant": 25000}])
        self.assertEqual([(l["IdDetailReversement"], p) for l, p in parts], [(1, 100000), (2, 50000), (3, 25000)])

    def test_somme_differente_du_cheque_refusee(self):
        with self.assertRaisesMessage(ErreurFinance, "La somme des affaires (150 000 F) doit être égale au montant du chèque "
                                                     "(175 000 F) : écart de 25 000 F."):
            imputer_reglement(Decimal("175000"), self.lignes, [
                {"IdDetailReversement": 1, "Montant": 100000}, {"IdDetailReversement": 2, "Montant": 50000}])
        with self.assertRaisesMessage(ErreurFinance, "montant du virement (100 000 F)"):
            imputer_reglement(Decimal("100000"), self.lignes, [{"IdDetailReversement": 2, "Montant": 50000}], mode="VIR")

    def test_part_au_plus_la_commission_restante(self):
        with self.assertRaisesMessage(ErreurFinance, "Quittance Q2 : 60 000 F dépasse la commission restante (50 000 F)."):
            imputer_reglement(Decimal("60000"), self.lignes, [{"IdDetailReversement": 2, "Montant": 60000}])

    def test_affaire_inconnue_en_double_ou_vide(self):
        with self.assertRaisesMessage(ErreurFinance, "n'est plus en attente de règlement"):
            imputer_reglement(Decimal("10"), self.lignes, [{"IdDetailReversement": 9, "Montant": 10}])
        with self.assertRaisesMessage(ErreurFinance, "cochée deux fois"):
            imputer_reglement(Decimal("20"), self.lignes, [{"IdDetailReversement": 1, "Montant": 10}, {"IdDetailReversement": 1, "Montant": 10}])
        with self.assertRaisesMessage(ErreurFinance, "Cochez les affaires réglées."):
            imputer_reglement(Decimal("20"), self.lignes, [])
        with self.assertRaisesMessage(ErreurFinance, "doit être positif"):
            imputer_reglement(Decimal("20"), self.lignes, [{"IdDetailReversement": 1, "Montant": 0}])

    def test_centimes_comptes(self):
        lignes = [ligne(1, 1000.5), ligne(2, 999.5)]
        parts = imputer_reglement(Decimal("2000"), lignes, [{"IdDetailReversement": 1, "Montant": "1000,5"},
                                                            {"IdDetailReversement": 2, "Montant": 999.5}])
        self.assertEqual(sum(p for _, p in parts), Decimal("2000"))

    def test_sans_affaires_imputation_dans_l_ordre(self):
        parts = imputer_reglement(Decimal("120000"), self.lignes[:2])
        self.assertEqual([p for _, p in parts], [100000, 20000])
        with self.assertRaisesMessage(ErreurFinance, "dépasse la commission restant due sur ce bordereau (150 000 F)"):
            imputer_reglement(Decimal("150001"), self.lignes[:2])


class MessagesTests(SimpleTestCase):
    def test_montants_et_cheque_deja_encaisse(self):
        self.assertEqual(francs_texte(Decimal("1250000")), "1 250 000")
        self.assertEqual(francs_texte(Decimal("1250000.5")), "1 250 000,50")
        message = message_deja_saisi({"mode_paiement": "CHQ", "reference_paiement": "1974814", "banque": "SGBCI",
                                      "reference": "1186-12-2026-B3", "date_paiement": date(2026, 12, 3), "reclamation": "RC-1"})
        self.assertEqual(message, "Le chèque 1974814 (SGBCI) est déjà encaissé : règlement 1186-12-2026-B3 du 03/12/2026, "
                                  "bordereau RC-1. S'il règle plusieurs affaires, cochez-les toutes dans un seul encaissement.")
