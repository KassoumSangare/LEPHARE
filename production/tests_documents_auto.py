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


class FlottePiecesAutoTests(SimpleTestCase):
    """Pièces des véhicules d'une flotte (demande du 2026-12-09) : rattachées au véhicule par son immatriculation."""

    def test_cle_du_vehicule(self):
        from .documents_auto import cle_vehicule

        self.assertEqual(cle_vehicule(" aa-831 jj-01 "), "AA831JJ01")
        self.assertEqual(cle_vehicule("1234 FH 01"), "1234FH01")
        self.assertEqual(cle_vehicule(None), "")
        self.assertEqual(len(cle_vehicule("X" * 50)), 30)

    def requete(self, donnees):
        fichier = SimpleUploadedFile("cg.pdf", PDF)
        return mock.Mock(data=donnees, FILES={"fichier": fichier}, user=mock.Mock(id=7))

    def test_ajout_sans_vehicule_refuse_en_flotte(self):
        from .documents_auto import _ajouter

        with mock.patch("production.documents_auto.DocumentAuto") as modele:
            reponse = _ajouter(self.requete({"type": "CARTE_GRISE"}), {"iddevis": 5, "idproduit": 1, "flotte": True})
        self.assertEqual(reponse.status_code, 400)
        self.assertIn("immatriculation du véhicule", reponse.data["detail"])
        modele.objects.create.assert_not_called()

    def ajout(self, vehicule, flotte, vehicules=("AA831JJ01",)):
        from .documents_auto import _ajouter

        with mock.patch("production.documents_auto.DocumentAuto") as modele, \
                mock.patch("production.documents_auto.PieceJointe"), \
                mock.patch("production.documents_auto.transaction"), \
                mock.patch("production.documents_auto._vehicules", return_value=[{"Vehicule": v} for v in vehicules]), \
                mock.patch("production.documents_auto._ligne", return_value={}):
            modele.objects.filter.return_value.count.return_value = 0
            reponse = _ajouter(self.requete({"type": "CARTE_GRISE", "vehicule": vehicule}), {"iddevis": 5, "idproduit": 1, "flotte": flotte})
        return reponse, modele

    def test_ajout_rattache_au_vehicule_en_flotte_et_libre_en_mono(self):
        for flotte, attendu in ((True, "AA831JJ01"), (False, "")):
            reponse, modele = self.ajout("aa-831-jj-01", flotte)
            self.assertEqual(reponse.status_code, 201, flotte)
            self.assertEqual(modele.objects.filter.call_args.kwargs["matricule"], attendu)
            self.assertEqual(modele.objects.create.call_args.kwargs["matricule"], attendu)

    def test_ajout_refuse_pour_un_vehicule_absent_du_devis(self):
        # Une immatriculation inventée ne contourne pas le plafond de fichiers par type
        reponse, modele = self.ajout("ZZ 999 ZZ 01", True)
        self.assertEqual(reponse.status_code, 400)
        self.assertIn("pas dans la flotte", reponse.data["detail"])
        modele.objects.create.assert_not_called()

    def test_liste_par_vehicule_avec_les_vehicules_du_devis(self):
        from .documents_auto import _liste

        vehicules = [{"Vehicule": "AA831JJ01", "Immatriculation": "AA-831-JJ-01"}]
        with mock.patch("production.documents_auto.DocumentAuto") as modele, \
                mock.patch("production.documents_auto._vehicules", return_value=vehicules):
            requete = modele.objects.filter.return_value.select_related.return_value
            requete.filter.return_value = []
            flotte = _liste({"iddevis": 5, "confirme": False, "flotte": True}, "aa 831 jj 01")
            mono = _liste({"iddevis": 6, "confirme": False, "flotte": False})
        requete.filter.assert_called_once_with(matricule="AA831JJ01")
        self.assertEqual(flotte["Vehicules"], vehicules)
        self.assertTrue(flotte["Flotte"])
        self.assertNotIn("Vehicules", mono)

    DEVIS = {"iddevis": 5, "idproduit": 1, "flotte": True, "confirme": False, "contrat": False}

    def renommer(self, devis, corps, droits=("devis.update",), vehicules=("AA832JJ01",)):
        from rest_framework.test import APIRequestFactory, force_authenticate

        from .documents_auto import renommer_vehicule

        requete = APIRequestFactory().post("/api/auto/documents/devis/5/vehicule/", corps, format="json")
        force_authenticate(requete, user=mock.Mock(id=7, is_authenticated=True))
        # Garde centrale (droits, compte) hors sujet ici : ses règles sont vérifiées par test_garde_du_renommage
        with mock.patch("autorisations.garde.controler"), \
                mock.patch("production.documents_auto._devis", return_value=devis), \
                mock.patch("production.documents_auto._vehicules", return_value=[{"Vehicule": v} for v in vehicules]), \
                mock.patch("production.documents_auto.a_le_droit", side_effect=lambda u, d: d in droits), \
                mock.patch("production.documents_auto.DocumentAuto") as modele, \
                mock.patch("production.documents_auto.transaction"):
            selection = modele.objects.filter.return_value
            selection.update.return_value = 2
            selection.filter.return_value.update.return_value = 1
            return renommer_vehicule(requete, iddevis=5), modele

    def test_immatriculation_corrigee_emporte_les_pieces(self):
        reponse, modele = self.renommer(self.DEVIS, {"Ancien": "AA-831-JJ-01", "Nouveau": "AA 832 JJ 01"})
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(reponse.data["Deplaces"], 2)
        modele.objects.filter.assert_called_once_with(iddevis=5, matricule="AA831JJ01")
        modele.objects.filter.return_value.update.assert_called_once_with(matricule="AA832JJ01")

    def test_sans_droit_de_modifier_les_devis_seules_ses_pieces_suivent(self):
        reponse, modele = self.renommer(self.DEVIS, {"Ancien": "AA831JJ01", "Nouveau": "AA832JJ01"}, droits=("devis.create",))
        self.assertEqual(reponse.data["Deplaces"], 1)
        modele.objects.filter.return_value.filter.assert_called_once_with(idoperateur=7)
        modele.objects.filter.return_value.update.assert_not_called()

    def test_renommage_refuse(self):
        cas = (
            ({**self.DEVIS, "flotte": False}, ("AA832JJ01",)),
            ({**self.DEVIS, "confirme": True}, ("AA832JJ01",)),
            ({**self.DEVIS, "contrat": True}, ("AA832JJ01",)),
            ({**self.DEVIS, "idproduit": 8}, ("AA832JJ01",)),
            (self.DEVIS, ("BB111BB01",)),  # nouvelle immatriculation absente du devis
        )
        for devis, vehicules in cas:
            reponse, modele = self.renommer(devis, {"Ancien": "AA831JJ01", "Nouveau": "AA832JJ01"}, vehicules=vehicules)
            self.assertEqual(reponse.status_code, 400, devis)
            modele.objects.filter.assert_not_called()

    def test_garde_du_renommage(self):
        regle, _ = _regle(REGLES, "POST", "auto/documents/devis/12/vehicule/")
        self.assertIsNotNone(regle)
        self.assertTrue(callable(regle.droit))
        self.assertEqual(regle.objet, "document_auto")
