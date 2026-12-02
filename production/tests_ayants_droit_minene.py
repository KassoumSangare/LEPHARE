"""Liste des ayants droit de l'IA MINENE (production/ayants_droit_minene.py) : rapprochement des adhérents, sans base."""

from django.test import SimpleTestCase

from .ayants_droit_minene import composer


def adherent(idadherent, nom, prenom):
    return {"idadherent": idadherent, "nom": nom, "prenom": prenom}


def client(idclient, nom, prenoms):
    return {"idclient": idclient, "nom": nom, "prenoms": prenoms}


def ayant(nom, qualite="CONJOINT"):
    return {"libelle_qualite": qualite, "nom_ayant_droit": nom, "prenoms_ayant_droit": "", "part": 0}


class ComposerAyantsDroitTests(SimpleTestCase):
    def test_assure_ia_retrouve_par_nom_et_prenoms(self):
        liste = composer([adherent(1, "Kone", " Awa  Marie")], [client(50, "KONE", "AWA MARIE")], {50: [ayant("KONE ISSA")]}, {})
        self.assertEqual(liste[0]["IdClient"], 50)
        self.assertEqual(liste[0]["Source"], "IA")
        self.assertEqual([a["nom_ayant_droit"] for a in liste[0]["AyantsDroit"]], ["KONE ISSA"])

    def test_assure_ia_sans_ayant_droit_reste_vide(self):
        # Les affiliés Santé ne remplacent pas une liste IA vide : l'impression mettra « Ayant droit »
        liste = composer([adherent(1, "KONE", "AWA")], [client(50, "KONE", "AWA")], {}, {1: [ayant("KONE ISSA")]})
        self.assertEqual((liste[0]["Source"], liste[0]["AyantsDroit"]), ("IA", []))

    def test_adherent_absent_de_l_ia_prend_ses_affilies(self):
        liste = composer([adherent(1, "KONE", "AWA"), adherent(2, "YAO", "PAUL")], [client(50, "KONE", "AWA")], {50: []},
                         {2: [ayant("YAO ADJO"), ayant("YAO JEAN", "ENFANTS MINEURS")]})
        self.assertEqual(liste[1]["Source"], "Sante")
        self.assertIsNone(liste[1]["IdClient"])
        self.assertEqual(len(liste[1]["AyantsDroit"]), 2)

    def test_par_le_seul_nom_s_il_est_unique(self):
        liste = composer([adherent(1, "TRAORE", "ALI B.")], [client(70, "TRAORE", "ALI")], {70: [ayant("TRAORE FATOU")]}, {})
        self.assertEqual(liste[0]["IdClient"], 70)
        homonymes = [client(70, "TRAORE", "ALI"), client(71, "TRAORE", "MOUSSA")]
        liste = composer([adherent(1, "TRAORE", "ADAMA")], homonymes, {}, {1: [ayant("TRAORE AWA")]})
        self.assertEqual(liste[0]["Source"], "Sante")

    def test_une_fiche_ne_sert_qu_une_fois(self):
        liste = composer([adherent(1, "KONE", "AWA"), adherent(2, "KONE", "AWA")], [client(50, "KONE", "AWA")], {50: [ayant("X")]}, {})
        self.assertEqual([a["Source"] for a in liste], ["IA", "Sante"])

    def test_ordre_des_adherents(self):
        liste = composer([adherent(2, "B", "B"), adherent(1, "A", "A")], [client(5, "A", "A"), client(6, "B", "B")], {}, {})
        self.assertEqual([a["IdAdherent"] for a in liste], [2, 1])
        self.assertEqual([a["IdClient"] for a in liste], [6, 5])
