"""Annulation définitive d'un chèque, cas de correction d'un encaissement et date imprimée au bas du bordereau (2026-12-16),
sans base de données."""

from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase
from rest_framework.exceptions import ValidationError

from . import corrections_encaissement as correction
from . import views_bordereaux, views_finance
from .database import STATUTS_CHEQUE_ANNULE, date_cheque_retenue, refus_cheque_annule
from .models import Cheque, Encaissement

JOUR = date(2026, 12, 10)
COMPAGNIE, CABINET = Encaissement.ORDRE_COMPAGNIE, "CABINET"


class DateDuCheque(SimpleTestCase):
    def test_date_connue_reprise_et_gardee(self):
        connue = {"date": JOUR, "piece": "P1", "en_cours": True}
        self.assertEqual(date_cheque_retenue(None, connue, CABINET), JOUR)
        self.assertEqual(date_cheque_retenue(JOUR, connue, COMPAGNIE), JOUR)
        with self.assertRaisesMessage(ValidationError, "10/12/2026"):
            date_cheque_retenue(JOUR + timedelta(days=1), connue, CABINET)
        # Plus aucune pièce en cours ne la porte : elle se corrige
        self.assertEqual(date_cheque_retenue(JOUR + timedelta(days=1), {**connue, "en_cours": False}, CABINET), JOUR + timedelta(days=1))

    def test_obligatoire_a_l_ordre_de_la_compagnie(self):
        self.assertIsNone(date_cheque_retenue(None, None, CABINET))
        with self.assertRaises(ValidationError):
            date_cheque_retenue(None, None, COMPAGNIE)

    def test_bordereau_la_date_d_encaissement_ne_remplace_pas_celle_du_cheque(self):
        r = {"abrege": "CHQ", "idmodepaiement": 3, "datecheque": None, "dateencaissement": JOUR, "datesducheque": 0, "banque": "BANQUE",
             "numerocheque": "123", "montantinitial": None, "montantencaissement": Decimal("1000")}
        self.assertIsNone(views_bordereaux._date_instrument(r))
        self.assertNotIn(" du ", views_bordereaux._instrument(r))
        self.assertEqual(views_bordereaux._date_a_verifier(r), "Date du chèque à renseigner")
        r.update(datecheque=JOUR - timedelta(days=3), datesducheque=2)
        self.assertIn("du 07/12/2026", views_bordereaux._instrument(r))
        self.assertEqual(views_bordereaux._date_a_verifier(r), views_bordereaux.PLUSIEURS_DATES)
        # Virement : date du règlement
        self.assertEqual(views_bordereaux._date_instrument({**r, "abrege": "VIR", "idmodepaiement": 4, "datecheque": None}), JOUR)


class DateDuPaiementDuCabinet(SimpleTestCase):
    def lire(self, valeur, abrege="CHQ", autres=(), numero=""):
        with mock.patch.object(views_finance, "_lignes", side_effect=[[{"abrege": abrege}], list(autres)]):
            return views_finance.date_paiement_cabinet(valeur, 3, 5, numero)

    def test_jamais_supposee_ni_a_venir(self):
        hier, demain = date.today() - timedelta(days=1), date.today() + timedelta(days=1)
        self.assertEqual(self.lire(hier.isoformat()), hier)
        self.assertEqual(self.lire(None, "ESP"), date.today())
        for valeur, abrege in ((None, "CHQ"), (None, "VIR"), (demain.isoformat(), "CHQ"), (demain.isoformat(), "ESP")):
            with self.subTest(valeur=valeur, abrege=abrege), self.assertRaises(views_finance.ErreurFinance):
                self.lire(valeur, abrege)

    def test_un_cheque_une_date(self):
        hier = date.today() - timedelta(days=1)
        self.assertEqual(self.lire(hier.isoformat(), numero="77"), hier)
        with self.assertRaisesMessage(views_finance.ErreurFinance, "B 12"):
            self.lire(hier.isoformat(), autres=[{"datereversement": JOUR, "bordereau": "B 12"}], numero="77")


class AnnulationDuCheque(SimpleTestCase):
    def piece(self, **valeurs):
        return {"idencaissement": 1, "numeropiece": "P1", "idutilisateur": 7, "dateencaissement": JOUR, "reverse": False, **valeurs}

    def fiche(self, pieces, **valeurs):
        return {**self.piece(), "annule": False, "montant": Decimal("1000"), "code_mode": "CHQ", "commission_reclamee": False, "referencetransaction": None,
                "cheque": {"statut": "ENCAISSE", "pieces": pieces}, **valeurs}

    def droits(self, f, *accordes):
        with mock.patch.object(correction, "a_le_droit", side_effect=lambda _u, droit: droit in accordes), \
                mock.patch.object(correction, "date_emission_du_jour", return_value=JOUR):
            return correction.droits(SimpleNamespace(id=7), f)

    def test_annule_definitivement_n_est_pas_reutilisable(self):
        self.assertNotIn(Cheque.Statut.ANNULE, STATUTS_CHEQUE_ANNULE)
        self.assertIn("10/12/2026", refus_cheque_annule(SimpleNamespace(numero_cheque="123", date_decaissement=JOUR)))

    def test_l_auteur_annule_le_cheque_dont_il_a_saisi_toutes_les_pieces_du_jour(self):
        siennes = [self.piece(), self.piece(idencaissement=2)]
        self.assertFalse(any(self.droits(self.fiche(siennes), "encaissements.create").values()))
        autres = [self.piece(), self.piece(idencaissement=2, idutilisateur=8)]
        refus = self.droits(self.fiche(autres), "encaissements.create")
        self.assertTrue(refus["Cheque"])
        self.assertFalse(refus["Annulation"] or refus["Remplacement"] or refus["Reaffectation"])
        self.assertFalse(self.droits(self.fiche(autres), "encaissements.cancel")["Cheque"])

    def test_une_prime_du_cheque_deja_remise_a_la_compagnie_bloque_tout_le_cheque(self):
        refus = self.droits(self.fiche([self.piece(), self.piece(idencaissement=2, numeropiece="P2", reverse=True)]), "encaissements.cancel")
        self.assertIn("P2", refus["Cheque"])
        self.assertFalse(refus["Annulation"])

    def test_sans_cheque_seul_le_cheque_entier_est_refuse(self):
        refus = self.droits(self.fiche([], cheque=None, code_mode="ESP"), "encaissements.cancel")
        self.assertEqual([c for c, raison in refus.items() if raison], ["Cheque"])

    def test_cheque_deja_annule_rien_ne_se_corrige(self):
        for statut in ("IMPAYE", "REENCAISSE", "ANNULE"):
            with self.subTest(statut=statut):
                self.assertTrue(all(self.droits(self.fiche([], cheque={"statut": statut, "pieces": []}), "encaissements.cancel").values()))

    def test_quittances_a_encaisser(self):
        liste = correction._liste_a_encaisser([{"numero_quittance": "Q1", "montant_encaissement": 100}, {"numero_quittance": "Q2", "montant_encaissement": 0}])
        self.assertEqual([q["numero_quittance"] for q in liste], ["Q1"])
        for lignes in ([], [{"numero_quittance": "Q1", "montant_encaissement": 1}, {"numero_quittance": "Q1", "montant_encaissement": 2}]):
            with self.subTest(lignes=lignes), self.assertRaises(correction.ErreurCorrection):
                correction._liste_a_encaisser(lignes)
