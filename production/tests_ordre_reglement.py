"""Ordre du règlement et suite donnée à la prime (2026-12-16), sans base de données : à l'ordre du cabinet, reversement de prime ;
à l'ordre de la compagnie ou en espèces, réclamation de commission. Un chèque n'a qu'un bénéficiaire."""

from datetime import date
from decimal import Decimal
from unittest import mock

from django.test import SimpleTestCase
from rest_framework.exceptions import ValidationError

from . import views_bordereaux, views_finance
from .database import controler_ordre_cheque

ZERO = Decimal("0")


def ligne(**valeurs):
    return {
        "iddetailencaissement": 1, "idencaissement": 1, "numeropiece": "P1", "dateencaissement": date(2026, 11, 2), "annulee": False,
        "motifannulation": None, "idmode": 1, "mode": "Chèque", "abrege": "CHQ", "reference": "123", "banque": "BANQUE", "statutcheque": None,
        "montant_encaissement": Decimal("100000"), "montantreverse": ZERO, "idquittance": 1, "numeroquittance": "Q1", "numeropolice": "POL",
        "dateemission": None, "dateeffet": None, "dateexpiration": None, "primenette": ZERO, "accessoire": ZERO, "taxe": ZERO,
        "primettc": Decimal("100000"), "numeroavenant": "", "commission": ZERO, "acccourtier": ZERO, "idcompagnie": 1, "compagnie": "CIE",
        "branche": "AUTO", "client": "CLIENT", "datecheque": None, "datereceptioncheque": None, "partcompagnie": None,
        "sansreversement": False, "ordre": "CABINET", **valeurs,
    }


class SuiteDeLEncaissement(SimpleTestCase):
    def setUp(self):
        patch = mock.patch.object(views_finance, "debut_reversements", return_value=date(2025, 12, 1))
        patch.start()
        self.addCleanup(patch.stop)

    def lire(self, **valeurs):
        l = ligne(**valeurs)
        return views_finance._ligne_encaissement(l, {1: l["montant_encaissement"] - l["montantreverse"]})

    def test_a_l_ordre_du_cabinet_a_reverser_puis_reverse(self):
        l = self.lire()
        self.assertEqual((l["Statut"], l["ResteAReverser"], l["DirectATransmettre"]), ("A_REVERSER", 100000, 0))
        self.assertEqual(self.lire(montantreverse=Decimal("100000"))["Statut"], "REVERSE")

    def test_a_l_ordre_de_la_compagnie_commission_a_reclamer_puis_transmis(self):
        l = self.lire(ordre="COMPAGNIE")
        # Le cabinet ne détient pas la prime : elle ne compte pas dans ce qu'il doit reverser
        self.assertEqual((l["Statut"], l["ResteAReverser"], l["DirectATransmettre"]), ("A_RECLAMER", 0, 100000))
        self.assertEqual(self.lire(ordre="COMPAGNIE", montantreverse=Decimal("100000"))["Statut"], "TRANSMIS")

    def test_annule_et_reprise_inchanges(self):
        self.assertEqual(self.lire(ordre="COMPAGNIE", annulee=True)["Statut"], "ANNULE")
        self.assertEqual(self.lire(ordre="COMPAGNIE", dateencaissement=date(2025, 6, 1))["Statut"], "REPRIS")

    def test_primes_a_reverser_sans_les_primes_directes(self):
        lignes = [ligne(), ligne(iddetailencaissement=2, ordre="COMPAGNIE", numeroquittance="Q2")]
        with mock.patch.object(views_finance, "_lignes", return_value=lignes), \
                mock.patch.object(views_finance, "_restes_nets", return_value={1: Decimal("100000"), 2: Decimal("100000")}):
            self.assertEqual([l["IdDetailEncaissement"] for l in views_finance.encaissements_a_reverser()], [1])

    def test_une_seule_regle_pour_tous_les_ecrans(self):
        for sql in (views_finance.SQL_LIGNES_ENCAISSEMENT, views_bordereaux.SQL_REGLEMENTS):
            self.assertIn(views_finance.SQL_ORDRE, sql)
        self.assertNotIn("%", views_finance.SQL_ORDRE)  # aucun paramètre à fournir


class UnChequeUnBeneficiaire(SimpleTestCase):
    def usage(self, ordre="COMPAGNIE", compagnies=(1,)):
        return {"ordre": ordre, "piece": "1186 1226 B 0001", "compagnies": list(compagnies)}

    def test_premier_usage_libre(self):
        controler_ordre_cheque(None, "COMPAGNIE", [1])

    def test_meme_ordre_accepte(self):
        controler_ordre_cheque(self.usage(), "COMPAGNIE", [1])
        controler_ordre_cheque(self.usage("CABINET", (1, 21)), "CABINET", [])  # à l'ordre du cabinet : toutes compagnies

    def test_autre_ordre_refuse(self):
        with self.assertRaisesMessage(ValidationError, "à l'ordre de la compagnie"):
            controler_ordre_cheque(self.usage(), "CABINET", [])
        with self.assertRaisesMessage(ValidationError, "à l'ordre du cabinet"):
            controler_ordre_cheque(self.usage("CABINET"), "COMPAGNIE", [1])

    def test_autre_compagnie_refusee(self):
        with self.assertRaisesMessage(ValidationError, "autre compagnie"):
            controler_ordre_cheque(self.usage(), "COMPAGNIE", [21])
