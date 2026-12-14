"""Préencaissement des chèques de commission (demande du 2026-12-14) : chèque enregistré une seule fois, débité au fur et à
mesure sans dépasser son solde (production/cheques_commission.py)."""
from datetime import date
from decimal import Decimal

from django.test import SimpleTestCase

from autorisations.garde import REGLES
from production.cheques_commission import controler_correction, controler_debit, message_preenregistre, statut_cheque
from production.views_finance import AConfirmer, ErreurFinance, _erreur, cle_reglement, message_deja_saisi

D = Decimal


class StatutEtDebitTests(SimpleTestCase):
    def test_statut_selon_les_debits(self):
        self.assertEqual(statut_cheque(D("500000"), D("0")), "DISPONIBLE")
        self.assertEqual(statut_cheque(D("500000"), D("499999.50")), "ENTAME")
        self.assertEqual(statut_cheque(D("500000"), D("500000")), "SOLDE")
        self.assertEqual(statut_cheque(D("500000"), D("0"), annule=True), "ANNULE")

    def test_debit_au_plus_le_solde(self):
        controler_debit("1974814", D("300000"), D("300000"))
        with self.assertRaisesMessage(ErreurFinance, "Les affaires cochées (300 001 F) dépassent le solde du chèque 1974814 (300 000 F)."):
            controler_debit("1974814", D("300000"), D("300001"))
        with self.assertRaisesMessage(ErreurFinance, "Le chèque 1974814 est soldé"):
            controler_debit("1974814", D("0"), D("1"))


class CorrectionTests(SimpleTestCase):
    def setUp(self):
        self.ancien = {"numero": "1974814", "banque_id": 12, "compagnie_id": 3, "montant": D("500000"),
                       "date_reception": date(2026, 12, 1)}

    def test_tout_se_corrige_avant_le_premier_debit(self):
        controler_correction(self.ancien, {**self.ancien, "numero": "1974815", "banque_id": 4, "compagnie_id": 7, "montant": D("10")}, D("0"))

    def test_numero_banque_et_compagnie_figes_ensuite(self):
        for champ, valeur, libelle in (("numero", "1974815", "Le n°"), ("banque_id", 4, "La banque"), ("compagnie_id", 7, "La compagnie")):
            with self.assertRaisesMessage(ErreurFinance, f"{libelle} du chèque ne se modifie plus : il est déjà débité de 200 000 F."):
                controler_correction(self.ancien, {**self.ancien, champ: valeur}, D("200000"))

    def test_montant_au_moins_egal_aux_debits(self):
        controler_correction(self.ancien, {**self.ancien, "montant": D("200000")}, D("200000"))
        with self.assertRaisesMessage(ErreurFinance, "inférieur à ce qui est déjà débité (200 000 F)"):
            controler_correction(self.ancien, {**self.ancien, "montant": D("199999")}, D("200000"))

    def test_reception_avant_le_premier_debit(self):
        with self.assertRaisesMessage(ErreurFinance, "premier débit du 05/12/2026"):
            controler_correction(self.ancien, {**self.ancien, "date_reception": date(2026, 12, 6)}, D("1"), date(2026, 12, 5))


class DoublonTests(SimpleTestCase):
    def test_zeros_de_tete_ignores_pour_un_cheque(self):
        self.assertEqual(cle_reglement("CHQ", "0001974814", 12), cle_reglement("CHQ", "197 4814", 12))
        self.assertNotEqual(cle_reglement("VIR", "00118"), cle_reglement("VIR", "118"))
        self.assertEqual(cle_reglement("CHQ", "000", 12), ("CHQ", "000", 12))

    def test_messages(self):
        base = "Le chèque 1974814 (SGBCI) est déjà préenregistré : NSIA, reçu le 01/12/2026, "
        self.assertEqual(message_preenregistre("1974814", "SGBCI", "NSIA", date(2026, 12, 1), D("300000")), base + "solde 300 000 F.")
        self.assertEqual(message_preenregistre("1974814", "SGBCI", "NSIA", date(2026, 12, 1), D("300000"), reglement=True),
                         base + "solde 300 000 F. Choisissez-le dans la liste des chèques.")
        self.assertEqual(message_preenregistre("1974814", "SGBCI", "NSIA", date(2026, 12, 1), D("0"), reglement=True), base + "débité en entier.")
        self.assertTrue(message_deja_saisi({"mode_paiement": "CHQ", "reference_paiement": "1", "banque": "SGBCI", "reference": "B3",
                                            "date_paiement": date(2026, 12, 3), "reclamation": "RC-1"}, conseil=False).endswith("bordereau RC-1."))

    def test_doublon_probable_a_confirmer(self):
        self.assertEqual(_erreur(AConfirmer("même n°")).data, {"error": "même n°", "AConfirmer": True})
        self.assertEqual(_erreur(ErreurFinance("refus")).data, {"error": "refus"})


class DroitsTests(SimpleTestCase):
    """Garde : consulter, encaisser (préenregistrer, corriger, débiter) et annuler (chèque ou débit) sont trois droits."""

    def droit(self, methode, chemin):
        return next(r.droit for r in REGLES if r.correspond(methode, chemin))

    def test_droit_de_chaque_route(self):
        base = "finance/commissions/cheques/"
        self.assertEqual(self.droit("GET", base), "commissions.view")
        self.assertEqual(self.droit("GET", f"{base}4/"), "commissions.view")
        for methode, chemin in (("POST", base), ("PATCH", f"{base}4/"), ("POST", f"{base}4/debits/")):
            self.assertEqual(self.droit(methode, chemin), "commissions.validate", chemin)
        for chemin in (f"{base}4/annuler/", f"{base}4/debits/9/annuler/"):
            self.assertEqual(self.droit("POST", chemin), "commissions.cancel", chemin)
