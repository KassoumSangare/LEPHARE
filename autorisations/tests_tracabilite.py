"""Traçabilité (demande du 2026-12-18 : « les actions attribuées à un utilisateur sont effectivement les siennes »). Sans base."""
import re
from pathlib import Path
from types import SimpleNamespace

from django.test import SimpleTestCase

from autorisations.journal import LIBELLE_DEMONSTRATION, auteur_reel
from customer.serializers import ClientSerializer
from institutionnel.serializers import CrmInteractionSerializer, CrmLeadSerializer, DocumentGEDSerializer
from institutionnel.views import nom_connecte

RACINE = Path(__file__).resolve().parent.parent


def entree(auteur, utilisateur_id=None, action=""):
    return SimpleNamespace(auteur=auteur, utilisateur_id=utilisateur_id, action=action)


class JournalAuteurReel(SimpleTestCase):
    def test_operation_d_un_compte(self):
        self.assertEqual(auteur_reel(entree("awa@example.com", 7, "devis.create")), ("awa@example.com", 7))

    def test_exemple_de_demonstration_sans_nom_invente(self):
        for nom in ("Koffi Serge", "Amina Diallo", "Direction Financière LE PHARE", "Démonstration"):
            self.assertEqual(auteur_reel(entree(nom)), (LIBELLE_DEMONSTRATION, None))

    def test_un_vrai_nom_sans_compte_reste_affiche(self):
        # Opération réelle sans compte (avant la connexion obligatoire, script) : rien n'est inventé ni effacé
        self.assertEqual(auteur_reel(entree("anonyme")), ("anonyme", None))
        self.assertEqual(auteur_reel(entree("Koffi Serge", None, "clients.update")), ("Koffi Serge", None))

    def test_console_jamais_rattachee_au_compte_traite(self):
        self.assertEqual(auteur_reel(entree("console serveur (admin)", 213, "users.create")), ("console serveur (admin)", None))


class AuteurJamaisFourniParLEcran(SimpleTestCase):
    def test_champs_d_auteur_en_lecture_seule(self):
        self.assertTrue(ClientSerializer().fields["IdOperateur"].read_only)
        self.assertTrue(CrmLeadSerializer().fields["historique_echanges"].read_only)
        self.assertTrue(CrmInteractionSerializer().fields["auteur"].read_only)
        self.assertTrue(DocumentGEDSerializer().fields["auteur"].read_only)

    def test_nom_du_compte_connecte(self):
        requete = SimpleNamespace(user=SimpleNamespace(name=" Awa Essai ", email="awa@example.com"))
        self.assertEqual(nom_connecte(requete), "Awa Essai")
        requete = SimpleNamespace(user=SimpleNamespace(name="", email="awa@example.com"))
        self.assertEqual(nom_connecte(requete), "awa@example.com")


class AuteurDuDevisGarde(SimpleTestCase):
    """Aucune modification de devis ne remplace son auteur : SET idoperateur seulement s'il est vide."""

    REMPLACE = re.compile(r"UPDATE\s+stddevis\s+SET\b[^;]*?\bidoperateur\s*=\s*%s", re.I | re.S)

    def test_aucune_mise_a_jour_ne_remplace_l_auteur(self):
        fautifs = []
        for dossier in ("production", "sante"):
            for fichier in (RACINE / dossier).glob("*.py"):
                if fichier.name.startswith("tests"):
                    continue
                texte = fichier.read_text(encoding="utf-8")
                for m in self.REMPLACE.finditer(texte):
                    requete = texte[m.start():texte.find('"""', m.end()) if '"""' in texte[m.end():] else m.end() + 400]
                    if "COALESCE(idoperateur, 0) = 0" not in requete:
                        fautifs.append(f"{dossier}/{fichier.name}")
        self.assertEqual(fautifs, [])
