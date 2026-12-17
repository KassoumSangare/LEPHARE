"""Carte d'identité du client (production/documents_client.py) : champs lus gardés, droits d'ajout et de retrait, règles de la garde
centrale, fusion des fiches. Sans base."""

from unittest import mock

from django.test import SimpleTestCase

from autorisations.garde import REGLES, _regle
from customer import fusion

from .documents_client import donnees_lues, peut_ajouter, peut_retirer


class ChampsLusCarteTests(SimpleTestCase):
    def test_cles_connues_et_textes_courts(self):
        donnees = donnees_lues('{"numero": " CI001234567 ", "nom": "KOFFI", "dateNaissance": "1948-02-14", "inconnu": "x",'
                               ' "prenoms": "", "sexe": true, "objet": {"a": 1}, "lieuNaissance": "' + "A" * 300 + '"}')
        self.assertEqual(donnees, {"numero": "CI001234567", "nom": "KOFFI", "dateNaissance": "1948-02-14", "lieuNaissance": "A" * 100})

    def test_valeurs_illisibles(self):
        for brut in (None, "", "pas du json", "[1, 2]", 42):
            self.assertEqual(donnees_lues(brut), {}, brut)
        self.assertEqual(donnees_lues({"dateExpiration": "2033-12-07", "source": "MRZ"}), {"dateExpiration": "2033-12-07", "source": "MRZ"})


class DroitsCarteTests(SimpleTestCase):
    def avec(self, droits, fonction, *args):
        with mock.patch("production.documents_client.a_le_droit", side_effect=lambda u, d: d in droits):
            return fonction(*args)

    def test_ajout(self):
        user = mock.Mock(id=7)
        # Droit de modifier les clients : toute fiche
        self.assertTrue(self.avec({"clients.update"}, peut_ajouter, user, {"idclient": 1, "idoperateur": None}))
        # Droit de créer : la fiche que l'utilisateur vient de créer seulement
        self.assertTrue(self.avec({"clients.create"}, peut_ajouter, user, {"idclient": 1, "idoperateur": 7}))
        self.assertFalse(self.avec({"clients.create"}, peut_ajouter, user, {"idclient": 1, "idoperateur": 8}))
        self.assertFalse(self.avec({"clients.create"}, peut_ajouter, user, {"idclient": 1, "idoperateur": None}))
        self.assertFalse(self.avec({"clients.view"}, peut_ajouter, user, {"idclient": 1, "idoperateur": 7}))

    def test_retrait(self):
        user = mock.Mock(id=7)
        self.assertTrue(self.avec({"clients.update"}, peut_retirer, user, mock.Mock(idoperateur=99)))
        self.assertTrue(self.avec({"clients.create"}, peut_retirer, user, mock.Mock(idoperateur=7)))
        self.assertFalse(self.avec({"clients.create"}, peut_retirer, user, mock.Mock(idoperateur=99)))
        self.assertFalse(self.avec(set(), peut_retirer, user, mock.Mock(idoperateur=7)))


class GardeCarteTests(SimpleTestCase):
    def droit(self, methode, chemin):
        regle, _ = _regle(REGLES, methode, chemin)
        self.assertIsNotNone(regle, f"{methode} {chemin}")
        return regle

    def test_consultation(self):
        self.assertEqual(self.droit("GET", "clients/12/pieces-identite/").droit, "clients.view")
        self.assertEqual(self.droit("GET", "clients/pieces-identite/5/fichier/").droit, "clients.view")

    def test_ajout_et_retrait(self):
        ajout = self.droit("POST", "clients/12/pieces-identite/")
        retrait = self.droit("DELETE", "clients/pieces-identite/5/")
        self.assertEqual((ajout.objet, retrait.objet), ("client", "document_client"))
        for regle in (ajout, retrait):
            with mock.patch("autorisations.garde.a_le_droit", side_effect=lambda u, d: d == "clients.create"):
                self.assertEqual(regle.droit(mock.Mock(), None), "clients.create")
            with mock.patch("autorisations.garde.a_le_droit", return_value=True):
                self.assertEqual(regle.droit(mock.Mock(), None), "clients.update")

    def test_routes_client_inchangees(self):
        # « client/... » (répertoire) reste soumis à ses propres règles
        self.assertEqual(self.droit("GET", "client/12/dossier/").droit, "clients.view")
        self.assertEqual(self.droit("POST", "client/").droit, "clients.create")


class FusionCarteTests(SimpleTestCase):
    def test_carte_suit_la_fiche_gardee(self):
        self.assertIn(("lephare_document_client", "idclient"), fusion.LIENS)
        self.assertEqual(fusion.LIBELLES_LIENS["lephare_document_client.idclient"], "Cartes d'identité")
