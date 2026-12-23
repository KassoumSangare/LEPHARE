"""Image des chèques (production/images_cheques.py) : clé d'un même chèque, droits de chaque circuit, retrait, règles de la garde
centrale. Sans base."""

from unittest import mock

from django.test import SimpleTestCase

from autorisations.garde import REGLES, _regle

from .images_cheques import ORIGINES, cle_cheque, droits_origine, peut_retirer


class CleChequeTests(SimpleTestCase):
    def test_meme_cheque_ecrit_autrement(self):
        self.assertEqual(cle_cheque(12, "BA-197 4814"), cle_cheque("12", "ba1974814"))
        self.assertEqual(cle_cheque(12, "0001234"), "12:1234")
        # Banque d'un versement RAFAS : son nom, sans espaces ni ponctuation
        self.assertEqual(cle_cheque("Société Générale", "77"), cle_cheque("SOCIT GNRALE", "77"))

    def test_autre_banque_autre_cheque(self):
        self.assertNotEqual(cle_cheque(12, "1234"), cle_cheque(13, "1234"))

    def test_sans_numero(self):
        for numero in (None, "", " - ", "  "):
            self.assertEqual(cle_cheque(12, numero), "", numero)
        # Un n° fait de zéros reste un n°
        self.assertEqual(cle_cheque(12, "000"), "12:000")


class DroitsCircuitTests(SimpleTestCase):
    def test_droits_par_circuit(self):
        self.assertEqual(droits_origine("prime"), {"lecture": "encaissements.view", "ajout": "encaissements.create"})
        self.assertEqual(droits_origine("ristourne")["ajout"], "encaissements.create")
        self.assertEqual(droits_origine("commission")["ajout"], "commissions.validate")
        self.assertEqual(droits_origine("reglement-commission")["lecture"], "commissions.view")
        self.assertEqual(droits_origine("reversement")["ajout"], "reversements.create")
        self.assertEqual(droits_origine("apporteur")["ajout"], "apporteurs.payer")
        self.assertEqual(droits_origine("rafas"), {"lecture": "rafas.view", "ajout": "rafas.manage"})
        self.assertIsNone(droits_origine("inconnu"))
        self.assertIsNone(droits_origine(""))

    def test_familles(self):
        # Un chèque de commission préenregistré et le même chèque saisi directement partagent leurs images
        self.assertEqual(ORIGINES["commission"].famille, ORIGINES["reglement-commission"].famille)
        familles = [o.famille for nom, o in ORIGINES.items() if nom not in ("commission", "reglement-commission")]
        self.assertEqual(len(familles), len(set(familles)))

    def avec(self, droits, *args):
        with mock.patch("production.images_cheques.a_le_droit", side_effect=lambda u, d: d in droits):
            return peut_retirer(*args)

    def test_retrait(self):
        user = mock.Mock(id=7)
        sienne, autre = mock.Mock(idoperateur=7), mock.Mock(idoperateur=99)
        # Responsable du circuit : toute image
        self.assertTrue(self.avec({"encaissements.cancel"}, user, "prime", autre))
        # Droit de la saisie : ses propres images seulement
        self.assertTrue(self.avec({"encaissements.create"}, user, "prime", sienne))
        self.assertFalse(self.avec({"encaissements.create"}, user, "prime", autre))
        self.assertFalse(self.avec({"encaissements.create"}, user, "prime", mock.Mock(idoperateur=None)))
        # Le droit d'un autre circuit ne vaut pas ici
        self.assertFalse(self.avec({"commissions.cancel", "commissions.validate"}, user, "prime", sienne))
        self.assertTrue(self.avec({"commissions.validate"}, user, "reglement-commission", sienne))
        self.assertFalse(self.avec({"encaissements.view"}, user, "prime", sienne))


class GardeImagesTests(SimpleTestCase):
    def regle(self, methode, chemin):
        regle, _ = _regle(REGLES, methode, chemin)
        self.assertIsNotNone(regle, f"{methode} {chemin}")
        return regle

    def droit(self, methode, chemin):
        regle = self.regle(methode, chemin)
        requete = mock.Mock(method=methode, path=f"/api/{chemin}")
        return regle.droit(requete, None) if callable(regle.droit) else regle.droit

    def test_droit_du_circuit_de_la_route(self):
        self.assertEqual(self.droit("GET", "images-cheques/prime/12/"), "encaissements.view")
        self.assertEqual(self.droit("GET", "images-cheques/prime/comptes/"), "encaissements.view")
        self.assertEqual(self.droit("GET", "images-cheques/commission/fichiers/5/contenu/"), "commissions.view")
        self.assertEqual(self.droit("POST", "images-cheques/prime/12/"), "encaissements.create")
        self.assertEqual(self.droit("POST", "images-cheques/reversement/3/"), "reversements.create")
        self.assertEqual(self.droit("POST", "images-cheques/rafas/3/"), "rafas.manage")
        self.assertEqual(self.droit("DELETE", "images-cheques/apporteur/fichiers/9/"), "apporteurs.payer")
        self.assertEqual(self.droit("DELETE", "images-cheques/reglement-commission/fichiers/9/"), "commissions.validate")

    def test_circuit_inconnu(self):
        self.assertIsNone(self.droit("GET", "images-cheques/inconnu/12/"))
        self.assertEqual(self.droit("POST", "images-cheques/inconnu/12/"), "parametrage.technique")

    def test_journal(self):
        self.assertEqual(self.regle("POST", "images-cheques/prime/12/").objet, "image_cheque")
        self.assertEqual(self.regle("DELETE", "images-cheques/prime/fichiers/9/").objet, "image_cheque")

    def test_routes_cheques_inchangees(self):
        # Le portefeuille des chèques garde ses propres règles
        self.assertEqual(self.droit("GET", "cheques/12/gestion/"), "encaissements.view")
        self.assertEqual(self.droit("POST", "cheques/12/suppression/"), "encaissements.cancel")


class RemplacementTests(SimpleTestCase):
    """Une seule image par chèque (le chèque n'a pas de verso) : une nouvelle image remplace l'ancienne, avec le droit de la retirer."""

    def envoyer(self, droits, anciennes, data=None):
        from . import images_cheques as module
        fichier = mock.Mock(size=1000)
        fichier.name = "photo.png"
        request = mock.Mock(user=mock.Mock(id=7), FILES={"fichier": fichier}, data=data or {})
        with mock.patch.object(module, "a_le_droit", side_effect=lambda user, code: code in droits), \
                mock.patch.object(module, "_verifier_fichier", return_value=(("image/png", "png"), None)), \
                mock.patch.object(module, "connection"), mock.patch.object(module, "transaction"), \
                mock.patch.object(module, "ImageCheque") as images, mock.patch.object(module, "PieceJointe"), \
                mock.patch.object(module, "_operateur", return_value="Essai"), mock.patch.object(module, "_ligne", return_value={}), \
                mock.patch.object(module, "_retirer_anciennes") as retirer:
            images.objects.select_related.return_value.filter.return_value = anciennes
            reponse = module._ajouter(request, "prime", 5, "12:1234")
        return reponse.status_code, retirer

    def test_une_seule_image(self):
        from .images_cheques import IMAGES_MAX
        self.assertEqual(IMAGES_MAX, 1)

    def test_premiere_image(self):
        statut, retirer = self.envoyer({"encaissements.create"}, [])
        self.assertEqual(statut, 201)
        retirer.assert_not_called()

    def test_deja_jointe_sans_remplacement(self):
        statut, retirer = self.envoyer({"encaissements.create"}, [mock.Mock(idoperateur=7)])
        self.assertEqual(statut, 400)
        retirer.assert_not_called()

    def test_remplacement_de_sa_propre_image(self):
        ancienne = mock.Mock(idoperateur=7)
        statut, retirer = self.envoyer({"encaissements.create"}, [ancienne], {"remplacer": "1"})
        self.assertEqual(statut, 201)
        retirer.assert_called_once_with([ancienne])

    def test_remplacement_refuse_pour_l_image_d_un_autre(self):
        statut, retirer = self.envoyer({"encaissements.create"}, [mock.Mock(idoperateur=99)], {"remplacer": "1"})
        self.assertEqual(statut, 403)
        retirer.assert_not_called()

    def test_remplacement_par_le_responsable(self):
        statut, retirer = self.envoyer({"encaissements.create", "encaissements.cancel"}, [mock.Mock(idoperateur=99)], {"remplacer": "1"})
        self.assertEqual(statut, 201)
        retirer.assert_called_once()

    def test_fichier_efface_apres_validation(self):
        from . import images_cheques as module
        piece = mock.Mock(pk=3)
        piece.fichier.name = "pieces_jointes/2026/12/23/cheque_x.png"
        piece.images_cheque.exists.return_value = False
        ancienne = mock.Mock(pk=11, piece_id=3, piece=piece)
        with mock.patch.object(module, "ImageCheque") as images, mock.patch.object(module, "PieceJointe") as pieces, \
                mock.patch.object(module, "transaction") as transaction:
            module._retirer_anciennes([ancienne])
            images.objects.filter.assert_called_once_with(pk__in=[11])
            pieces.objects.filter.assert_called_once_with(pk=3)
            # Fichier effacé seulement à la validation de l'envoi
            piece.fichier.storage.delete.assert_not_called()
            (rappel,), _ = transaction.on_commit.call_args
            rappel()
            piece.fichier.storage.delete.assert_called_once_with("pieces_jointes/2026/12/23/cheque_x.png")
