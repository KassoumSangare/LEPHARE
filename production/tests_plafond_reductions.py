"""Automobile : BNS + réduction commerciale, 40 % au plus (production/plafond_reductions.py)."""

from datetime import date
from decimal import Decimal
from unittest import mock

from django.test import SimpleTestCase

from . import bonus_malus_auto as bm, database, plafond_reductions as pr


class CurseurDevis:
    """Premier véhicule rendu par la requête de contrôle, ou aucun."""

    def __init__(self, ligne):
        self.ligne = ligne

    def execute(self, sql, params=None):
        self.params = params

    def fetchone(self):
        return self.ligne


@mock.patch("configuration_api.parametrage.valeur_parametre", side_effect=lambda cle, defaut=None: defaut)
class PlafondTests(SimpleTestCase):
    def test_somme_au_plus_40(self, _):
        for bns, commercial in ((0, 35), (0, 40), (10, 30), (19, 21), (25, 15), (35, 5), (35, 0), (40, 0)):
            with self.subTest(bns=bns, commercial=commercial):
                self.assertEqual(pr.controler(bns, commercial), 0)
        for bns, commercial in ((0, "40.01"), (10, 31), (19, 30), (35, 6), (35, 35)):
            with self.subTest(bns=bns, commercial=commercial), self.assertRaises(pr.ErreurPlafondReductions):
                pr.controler(bns, commercial)

    def test_message(self, _):
        with self.assertRaisesMessage(pr.ErreurPlafondReductions, "BNS 35 % + réduction commerciale 30 % = 65 % : le total des réductions ne peut pas "
                                                                  "dépasser 40 %. Réduction commerciale : 5 % au plus."):
            pr.controler(Decimal("35.0000"), Decimal("30.0000"))

    def test_malus_sans_effet_sur_le_maximum(self, _):
        self.assertEqual(pr.controler(-15, 40), 0)
        with self.assertRaises(pr.ErreurPlafondReductions):
            pr.controler(-15, 50)

    def test_reduction_socioprofessionnelle_comprise(self, _):
        self.assertEqual(pr.controler(25, 10, 5), 5)
        with self.assertRaises(pr.ErreurPlafondReductions):
            pr.controler(25, 11, 5)
        # arrêtée au maximum, réduction commerciale nulle
        self.assertEqual(pr.controler(35, 0, 10), 5)

    def test_reglage_de_l_administration(self, valeur):
        valeur.side_effect = lambda cle, defaut=None: Decimal(50) if cle == pr.PARAMETRE else defaut
        self.assertEqual(pr.controler(35, 15), 0)
        with self.assertRaises(pr.ErreurPlafondReductions):
            pr.controler(35, 16)

    def test_limiter_cumul(self, _):
        self.assertEqual(bm.limiter_cumul(None, 19, Decimal(21)), 21)
        with self.assertRaises(pr.ErreurPlafondReductions):
            bm.limiter_cumul(None, 19, Decimal(30))
        r = {"TauxReduction": bm.combiner(0, 10), "Bns": None, "detail": {"commercial": Decimal(0), "socio": Decimal(10)}}
        self.assertEqual(bm.limiter_cumul(r, 35, 0), Decimal("5.00"))
        self.assertEqual(r["detail"]["socio"], 5)
        r = {"TauxReduction": bm.combiner(10, 5), "Bns": None, "detail": {"commercial": Decimal(10), "socio": Decimal(5)}}
        self.assertEqual(bm.limiter_cumul(r, 25, 0), Decimal("14.50"))

    def test_confirmation(self, _):
        pr.verifier_confirmation(CurseurDevis(None), 7)
        pr.verifier_confirmation(CurseurDevis(("AA001BB", Decimal(35), Decimal(5))), 7)
        curseur = CurseurDevis(("AA001BB", Decimal(19), Decimal(30)))
        with self.assertRaisesMessage(pr.ErreurPlafondReductions, "Véhicule AA001BB : BNS 19 % + réduction commerciale 30 % = 49 %"):
            pr.verifier_confirmation(curseur, 7)
        self.assertEqual(curseur.params, [7, ["AFN", "REN"]])


class CurseurEnregistrement:
    """Curseur factice de save_quotation : acte du devis rouvert, paramètres de sp_creation_devis gardés."""

    def __init__(self, acte, appels):
        self.acte, self.appels, self.sql = acte, appels, ""

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def close(self):
        pass

    def execute(self, sql, params=None):
        self.sql = sql
        if "sp_creation_devis(" in sql:
            self.appels.append(params)

    def fetchone(self):
        if "a.codeavenant, b.dateeffet" in self.sql:
            return (self.acte, None, date(2027, 12, 31))
        if "sp_creation_devis(" in self.sql:
            return (7, 0, "")
        return (None,)


DEMANDE = {
    "IdIntermediaire": 1, "IdCompagnie": 21, "IdProduit": 1, "IdOffre": 2, "IdAvenant": 1, "IdClient": 5, "IdAssure": 5, "Flotte": False,
    "Coassurance": False, "DateEffet": "01-01-2027", "DateExpiration": "31-12-2027", "IdTarif": 89, "CodeUsage": 1, "IdCarrosserie": 1,
    "CodeCarburant": 1, "Puissance": 7, "NombrePlace": 5, "Charge": 0, "ValeurNeuve": "10000000", "ValeurVenale": "8000000",
    "ValeurAccessoire": "0", "TauxReduction": "30", "CodeAlarme": 0, "Bns": "10", "DateMec": "01-03-2026", "NumMoteur": "", "NumChassis": "",
    "IdTypeVehicule": 1, "IdMarque": 1, "Matricule": "AA001BB", "NumPermisConduire": "", "IdGenreVehicule": 1, "IdDuree": 4, "IdTerme": 1,
    "IdDevis": 0, "IdDevisDetail": 0,
}


@mock.patch("configuration_api.parametrage.valeur_parametre", side_effect=lambda cle, defaut=None: defaut)
class EnregistrementTests(SimpleTestCase):
    def _enregistrer(self, bns, acte="AFN", **demande):
        appels = []
        connexion = mock.MagicMock()
        connexion.cursor.side_effect = lambda: CurseurEnregistrement(acte, appels)
        with mock.patch.object(database, "connection", connexion), mock.patch.object(database, "etat_devis", return_value="OUVERT"), \
                mock.patch.object(database, "_verifier_periode_devis"), mock.patch.object(database, "mode_incorporation", return_value=None), \
                mock.patch.object(database, "signer_devis"), mock.patch.object(database, "tarification_incorporation"), \
                mock.patch("production.bns_auto.bns_a_appliquer", return_value=Decimal(bns)), \
                mock.patch("production.offres_vtc.refus_vtc", return_value=None):
            erreur, resultat = database.save_quotation({**DEMANDE, **demande})
        return erreur, resultat[-1].OutputMessage, appels

    def test_accepte_jusqu_a_40(self, _):
        erreur, _message, appels = self._enregistrer(10)
        self.assertFalse(erreur)
        self.assertEqual((appels[0][22], appels[0][24]), (30, 10))

    def test_refuse_au_dela_sans_rien_enregistrer(self, _):
        # Le BNS du serveur (ancienneté) fait foi, pas celui envoyé
        erreur, message, appels = self._enregistrer(35)
        self.assertTrue(erreur)
        self.assertIn("BNS 35 % + réduction commerciale 30 % = 65 %", message)
        self.assertEqual(appels, [])

    def test_actes_concernes(self, _):
        for acte, refuse in (("REN", True), ("INC", True), ("MOD", False)):
            with self.subTest(acte=acte):
                erreur, _message, appels = self._enregistrer(35, acte=acte, IdDevis=7)
                self.assertEqual((erreur, len(appels)), (refuse, 0 if refuse else 1))
