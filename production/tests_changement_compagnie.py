"""Renouvellement chez une autre compagnie (demande du 2026-12-10) : production/changement_compagnie.py."""
from datetime import date

from django.test import SimpleTestCase

from production import changement_compagnie as cc
from production.contrats_renouvelables import sql_se_renouvelle


class Curseur:
    """Curseur simulé : chaque SELECT rend le jeu de lignes suivant (dictionnaires), les autres requêtes sont notées."""

    def __init__(self, *resultats):
        self.resultats = list(resultats)
        self.requetes = []
        self.description = None
        self._courant = []

    def execute(self, sql, params=None):
        self.requetes.append((" ".join(sql.split()), params))
        if sql.lstrip().upper().startswith("SELECT"):
            lignes = self.resultats.pop(0) if self.resultats else []
            colonnes = list(lignes[0].keys()) if lignes else ["x"]
            self.description = [(c,) for c in colonnes]
            self._courant = [tuple(l[c] for c in colonnes) for l in lignes]

    def fetchall(self):
        return self._courant

    def ecritures(self):
        return [r for r in self.requetes if not r[0].upper().startswith("SELECT")]


DEVIS_REN = {"codeavenant": "REN", "idcompagnie": 1, "idcontrat": 500, "numeropolice": "2000101250001A", "ancienne": 21,
             "effet": date(2025, 12, 1)}


class ConfirmationTests(SimpleTestCase):
    def test_autre_compagnie_devient_affaire_nouvelle(self):
        curseur = Curseur([DEVIS_REN], [], [])
        self.assertEqual(cc.preparer_confirmation(curseur, 77), 500)
        self.assertEqual(curseur.ecritures(), [("UPDATE stddevis SET idavenant = %s WHERE iddevis = %s", [cc.ID_AVENANT_AFN, 77])])

    def test_meme_compagnie_inchangee(self):
        curseur = Curseur([{**DEVIS_REN, "idcompagnie": 21}], [])
        self.assertIsNone(cc.preparer_confirmation(curseur, 77))
        self.assertEqual(curseur.ecritures(), [])

    def test_autre_acte_ignore(self):
        self.assertIsNone(cc.preparer_confirmation(Curseur([{**DEVIS_REN, "codeavenant": "INC"}]), 77))
        self.assertIsNone(cc.preparer_confirmation(Curseur([]), 77))

    def test_police_deja_renouvelee_ailleurs(self):
        ailleurs = {"police": "1186101260007B", "compagnie": "NSIA ASSURANCES", "effet": date(2026, 12, 1)}
        with self.assertRaisesMessage(cc.ErreurChangementCompagnie, "La police 2000101250001A a déjà été renouvelée chez NSIA "
                                      "ASSURANCES sous la police 1186101260007B (effet du 01/12/2026). Ce devis de renouvellement "
                                      "ne peut plus être confirmé."):
            cc.preparer_confirmation(Curseur([{**DEVIS_REN, "idcompagnie": 21}], [ailleurs]), 77)

    def test_police_deja_renouvelee_chez_la_meme_compagnie(self):
        with self.assertRaisesMessage(cc.ErreurChangementCompagnie, "est déjà renouvelée"):
            cc.preparer_confirmation(Curseur([DEVIS_REN], [], [{"numeropolice": "2000101250001A"}]), 77)

    def test_marquage_de_l_ancienne_police(self):
        curseur = Curseur()
        cc.marquer_ancienne_police(curseur, 500)
        self.assertEqual(curseur.ecritures(), [("UPDATE stdcontrat SET transfere = TRUE WHERE idcontrat = %s", [500])])


class ReglesTests(SimpleTestCase):
    def test_police_renouvelee_ailleurs_ne_se_renouvelle_plus(self):
        regle = " ".join(sql_se_renouvelle("c").split())
        self.assertTrue(regle.startswith("NOT EXISTS (SELECT 1 FROM stdcontrat o_cc"))
        self.assertIn("o_cc.numeropolice = c.numeropolice AND COALESCE(o_cc.transfere, FALSE)", regle)
        self.assertIn("x_cc.dateeffet > c.dateeffet", regle)

    def test_passage_a_la_compagnie(self):
        curseur = Curseur()
        cc.passer_a_la_compagnie(curseur, 77, 1)
        self.assertEqual([r[0] for r in curseur.ecritures()], [
            "UPDATE stddevis SET idcompagnie = %s, numeropolicecompagnie = NULL WHERE iddevis = %s",
            "CALL sp_aligner_numero_devis(%s)"])
