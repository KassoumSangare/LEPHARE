"""Pièces du véhicule Automobile mono (production/documents_auto.py) : contrôle des fichiers, champs lus gardés, règles de la
garde centrale. Sans base."""

from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase

from autorisations.garde import REGLES, _regle

from .documents_auto import TAILLE_MAX, _donnees, _verifier_fichier, peut_consulter, peut_retirer

PDF = b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n1 0 obj\n<<>>\nendobj\n"
JPEG = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00" + b"\x00" * 32
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


class FichierPieceAutoTests(SimpleTestCase):
    def test_formats_reconnus_au_contenu(self):
        self.assertEqual(_verifier_fichier(SimpleUploadedFile("cg.pdf", PDF))[0], ("application/pdf", "pdf"))
        self.assertEqual(_verifier_fichier(SimpleUploadedFile("cg.JPG", JPEG))[0], ("image/jpeg", "jpg"))
        self.assertEqual(_verifier_fichier(SimpleUploadedFile("cg.jpeg", JPEG))[0], ("image/jpeg", "jpeg"))
        self.assertEqual(_verifier_fichier(SimpleUploadedFile("vt.png", PNG))[0], ("image/png", "png"))

    def test_extension_trompeuse_corrigee_par_le_contenu(self):
        # Photo envoyée sous un nom en .pdf : gardée en image
        self.assertEqual(_verifier_fichier(SimpleUploadedFile("scan.pdf", JPEG))[0], ("image/jpeg", "jpg"))

    def test_contenu_refuse(self):
        for nom, contenu in (("page.html", b"<html><script>alert(1)</script>"), ("cg.pdf", b"MZ\x90\x00"),
                             ("photo.heic", b"\x00\x00\x00\x18ftypheic")):
            reconnu, erreur = _verifier_fichier(SimpleUploadedFile(nom, contenu))
            self.assertIsNone(reconnu, nom)
            self.assertIn("Format non reconnu", erreur)

    def test_fichier_vide_ou_trop_lourd(self):
        self.assertEqual(_verifier_fichier(SimpleUploadedFile("vide.pdf", b""))[1], "Fichier vide.")
        lourd = SimpleUploadedFile("lourd.pdf", PDF + b"0" * TAILLE_MAX)
        self.assertIn("10 Mo", _verifier_fichier(lourd)[1])

    def test_lecture_remise_au_debut(self):
        fichier = SimpleUploadedFile("cg.png", PNG)
        _verifier_fichier(fichier)
        self.assertEqual(fichier.read(8), PNG[:8])


class ChampsLusTests(SimpleTestCase):
    def test_cles_connues_et_textes_courts(self):
        donnees = _donnees('{"immatriculation": " AA-831-JJ-01 ", "puissance": 8, "inconnu": "x", "marque": "",'
                           ' "dateValidite": "2027-01-31", "objet": {"a": 1}, "places": true, "montant": "' + "9" * 300 + '"}')
        self.assertEqual(donnees, {"immatriculation": "AA-831-JJ-01", "puissance": "8", "dateValidite": "2027-01-31",
                                   "montant": "9" * 100})

    def test_valeurs_illisibles(self):
        for brut in (None, "", "pas du json", "[1, 2]", 42):
            self.assertEqual(_donnees(brut), {}, brut)
        self.assertEqual(_donnees({"chassis": "MBHKWDA3SSG426283"}), {"chassis": "MBHKWDA3SSG426283"})


class GardePiecesAutoTests(SimpleTestCase):
    def droit(self, methode, chemin):
        regle, _ = _regle(REGLES, methode, chemin)
        self.assertIsNotNone(regle, f"{methode} {chemin}")
        return regle

    def test_devis(self):
        self.assertEqual(self.droit("GET", "auto/documents/devis/12/").droit, "devis.view")
        ajout = self.droit("POST", "auto/documents/devis/12/")
        self.assertTrue(callable(ajout.droit))
        self.assertEqual((ajout.objet, ajout.lecture), ("document_auto", False))
        with mock.patch("autorisations.garde.a_le_droit", side_effect=lambda u, d: d == "devis.create"):
            self.assertEqual(ajout.droit(mock.Mock(), None), "devis.create")
        with mock.patch("autorisations.garde.a_le_droit", return_value=True):
            self.assertEqual(ajout.droit(mock.Mock(), None), "devis.update")

    def test_contrat(self):
        self.assertEqual(self.droit("GET", "auto/documents/contrat/5/").droit, "contrats.view")
        self.assertEqual(self.droit("POST", "auto/documents/contrat/5/").droit, "contrats.update")

    def test_fichier_et_retrait(self):
        self.assertTrue(callable(self.droit("GET", "auto/documents/7/fichier/").droit))
        retrait = self.droit("DELETE", "auto/documents/7/")
        self.assertTrue(callable(retrait.droit))
        self.assertEqual(retrait.objet, "document_auto")


class RetraitPieceAutoTests(SimpleTestCase):
    def retrait(self, droits, confirme, auteur=7):
        user = mock.Mock(id=7)
        doc = mock.Mock(idoperateur=auteur)
        with mock.patch("production.documents_auto.a_le_droit", side_effect=lambda u, d: d in droits):
            return peut_retirer(user, {"confirme": confirme}, doc)

    def test_contrat_emis(self):
        self.assertTrue(self.retrait({"contrats.update"}, True))
        self.assertFalse(self.retrait({"devis.update", "devis.create"}, True))

    def test_devis_en_cours(self):
        self.assertTrue(self.retrait({"devis.update"}, False, auteur=99))
        self.assertTrue(self.retrait({"devis.create"}, False, auteur=7))
        self.assertFalse(self.retrait({"devis.create"}, False, auteur=99))
        self.assertFalse(self.retrait({"contrats.update"}, False))


class ConsultationPieceAutoTests(SimpleTestCase):
    def consulte(self, droits, contrat):
        with mock.patch("production.documents_auto.a_le_droit", side_effect=lambda u, d: d in droits):
            return peut_consulter(mock.Mock(), {"contrat": contrat})

    def test_devis_sans_contrat(self):
        self.assertTrue(self.consulte({"devis.view"}, False))
        self.assertFalse(self.consulte({"contrats.view"}, False))

    def test_devis_devenu_contrat(self):
        self.assertTrue(self.consulte({"contrats.view"}, True))
        self.assertTrue(self.consulte({"devis.view"}, True))
        self.assertFalse(self.consulte(set(), True))
