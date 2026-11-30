"""Correction d'un contrat par fichier (production/correction_fichier.py) : règles d'ouverture, sans base (curseur simulé)."""

from django.test import SimpleTestCase

from .correction_fichier import blocages


class CurseurVide:
    """Aucune ligne liée : ni reprise, ni package, ni mouvement récent, ni commission, ni reversement, ni sinistre."""

    description = []

    def execute(self, *args, **kwargs):
        return None

    def fetchone(self):
        return None

    def fetchall(self):
        return []


def contrat(**valeurs):
    base = {"idcontrat": 1, "iddevis": 10, "idquittance": 100, "idproduit": 2, "flotte": True, "numeropolice": "P1",
            "numeropolicecompagnie": "", "annule": 0, "codeavenant": "AFN", "mouvement": "AFFAIRE NOUVELLE",
            "numeroquittance": "Q1", "devis_confirme": True}
    base.update(valeurs)
    return base


class OuvertureCorrectionFichierTests(SimpleTestCase):
    def test_branche_sans_import(self):
        refus = blocages(CurseurVide(), contrat(idproduit=3))
        self.assertEqual(len(refus), 1)
        self.assertIn("ne s'importe pas", refus[0])

    def test_automobile_hors_flotte(self):
        self.assertIn("ne s'importe pas", blocages(CurseurVide(), contrat(idproduit=1, flotte=False))[0])

    def test_flotte_automobile_recevable(self):
        self.assertEqual(blocages(CurseurVide(), contrat(idproduit=1, flotte=True)), [])

    def test_branches_importees_recevables(self):
        for produit in (2, 4, 5, 10):
            self.assertEqual(blocages(CurseurVide(), contrat(idproduit=produit)), [], produit)

    def test_renouvellement_recevable_avenant_refuse(self):
        self.assertEqual(blocages(CurseurVide(), contrat(codeavenant="REN", mouvement="RENOUVELLEMENT")), [])
        refus = blocages(CurseurVide(), contrat(codeavenant="INC", mouvement="INCORPORATION"))
        self.assertTrue(any("affaire nouvelle ou un renouvellement" in r for r in refus))

    def test_contrat_annule(self):
        self.assertTrue(any("annulé" in r for r in blocages(CurseurVide(), contrat(annule=5))))

    def test_devis_deja_rouvert(self):
        self.assertTrue(any("pas confirmé" in r for r in blocages(CurseurVide(), contrat(devis_confirme=False))))
        # À la confirmation, le devis rouvert n'est pas un refus
        self.assertEqual(blocages(CurseurVide(), contrat(devis_confirme=False), a_l_ouverture=False), [])
