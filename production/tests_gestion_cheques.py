"""Gestion des chèques utilisés (production/gestion_cheques.py) : cas d'erreur proposés selon le statut, les droits et ce que le
chèque a réglé. Règles seules, sans base : python manage.py test production.tests_gestion_cheques"""

from decimal import Decimal

from django.test import SimpleTestCase

from .gestion_cheques import DROIT_ANNULER, DROIT_ENCAISSER, cas_du_cheque, normaliser_numero


def faits(statut, **valeurs):
    base = {"statut": statut, "pieces_actives": 0, "reverse": False, "bordereaux": [], "reencaissements": [], "reports": 0,
            "reste": Decimal("0")}
    base.update(valeurs)
    return base


def cas(f, encaisser=True, annuler=True):
    return {c["Code"]: (c["Action"], c["Raison"]) for c in cas_du_cheque(f, encaisser, annuler)}


class CasDuChequeTests(SimpleTestCase):
    def test_cheque_en_service(self):
        resultat = cas(faits("ENCAISSE", pieces_actives=2))
        self.assertEqual(list(resultat), ["REJETE", "ERREUR_AFFECTATION", "ERREUR_REFERENCE", "RENDU", "INEXISTANT"])
        self.assertEqual(resultat["REJETE"], ("ANNULER_A_REENCAISSER", ""))
        self.assertEqual(resultat["ERREUR_AFFECTATION"], ("ANNULER_PUIS_REUTILISER", ""))
        self.assertEqual(resultat["INEXISTANT"], ("SUPPRIMER", ""))

    def test_prime_reversee_bloque_annulation_et_suppression(self):
        resultat = cas(faits("ENCAISSE", pieces_actives=1, reverse=True, bordereaux=["BR-12"]))
        for code in ("REJETE", "ERREUR_AFFECTATION", "RENDU", "INEXISTANT"):
            self.assertIn("BR-12", resultat[code][1])
        # La référence se corrige toujours : le bordereau remis le signale dans le message de la correction
        self.assertEqual(resultat["ERREUR_REFERENCE"][1], "")

    def test_cheque_annule_a_reencaisser(self):
        resultat = cas(faits("IMPAYE", reste=Decimal("50000")))
        self.assertEqual(list(resultat), ["REGULARISATION", "ERREUR_AFFECTATION", "ERREUR_REFERENCE", "ANNULATION_ERRONEE", "RENDU",
                                          "INEXISTANT"])
        self.assertEqual(resultat["REGULARISATION"], ("REENCAISSER", ""))
        self.assertEqual(resultat["ERREUR_AFFECTATION"], ("REUTILISER", ""))
        self.assertEqual(resultat["ANNULATION_ERRONEE"], ("REENCAISSER_MEME_CHEQUE", ""))
        self.assertNotIn("REJETE", resultat)

    def test_cheque_reencaisse_n_est_pas_supprimable(self):
        resultat = cas(faits("REENCAISSE", reencaissements=["E-0042"]))
        self.assertNotIn("REGULARISATION", resultat)
        self.assertIn("E-0042", resultat["INEXISTANT"][1])
        self.assertIn("Rendu au client", resultat["INEXISTANT"][1])
        self.assertEqual(resultat["RENDU"], ("ANNULER_DEFINITIVEMENT", ""))

    def test_annulation_reportee_garde_le_cheque(self):
        resultat = cas(faits("IMPAYE", reste=Decimal("1000"), reports=1))
        self.assertIn("reportée", resultat["INEXISTANT"][1])

    def test_cheque_annule_definitivement(self):
        resultat = cas(faits("ANNULE"))
        self.assertEqual(list(resultat), ["ERREUR_REFERENCE", "ANNULATION_ERRONEE", "INEXISTANT"])
        self.assertEqual(resultat["ANNULATION_ERRONEE"], ("RETABLIR", ""))
        self.assertNotIn("RENDU", resultat)

    def test_cheque_de_l_echeancier(self):
        resultat = cas(faits("A_DEPOSER"))
        self.assertEqual(list(resultat), ["ERREUR_REFERENCE", "RENDU", "INEXISTANT"])
        self.assertTrue(all(raison == "" for _, raison in resultat.values()))

    def test_droits(self):
        # Caisse seule : réencaisser et réutiliser un chèque annulé, rien de ce qui annule, corrige ou supprime
        resultat = cas(faits("IMPAYE", reste=Decimal("1000")), encaisser=True, annuler=False)
        self.assertEqual(resultat["REGULARISATION"][1], "")
        self.assertEqual(resultat["ERREUR_AFFECTATION"][1], "")
        for code in ("ERREUR_REFERENCE", "RENDU", "INEXISTANT"):
            self.assertEqual(resultat[code][1], DROIT_ANNULER)
        resultat = cas(faits("IMPAYE", reste=Decimal("1000")), encaisser=False, annuler=True)
        self.assertEqual(resultat["REGULARISATION"][1], DROIT_ENCAISSER)
        resultat = cas(faits("ENCAISSE", pieces_actives=1), encaisser=True, annuler=False)
        self.assertEqual(resultat["REJETE"][1], DROIT_ANNULER)

    def test_quittances_deja_reencaissees(self):
        resultat = cas(faits("IMPAYE", reste=Decimal("0")))
        self.assertIn("déjà réencaissées", resultat["REGULARISATION"][1])


class NumeroTests(SimpleTestCase):
    def test_numero_compare_sans_espaces_ni_casse(self):
        self.assertEqual(normaliser_numero(" ba 1974-814 "), "BA1974814")
        self.assertEqual(normaliser_numero("BA1974814"), normaliser_numero("ba 1974814"))
        self.assertEqual(normaliser_numero(None), "")
