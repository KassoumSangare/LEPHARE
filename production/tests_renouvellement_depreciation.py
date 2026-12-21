"""Renouvellement Automobile : le tableau de dépréciation s'applique d'office aux valeurs vénales (demande du 2026-12-21)."""

from django.test import SimpleTestCase

from autorisations import garde

from .renouvellement import ErreurRenouvellement, valeurs_venales


def _vehicule(tableau, contrat=8000000.0):
    return {"ValeurVenaleTableau": tableau, "ValeurVenaleContrat": contrat}


class ValeursVenalesDuRenouvellementTests(SimpleTestCase):
    def test_tableau_applique_meme_si_une_autre_valeur_est_envoyee(self):
        objets = {"FICTIF1": _vehicule(5160000.0), "FICTIF2 ": _vehicule(1000000.0)}
        self.assertEqual(valeurs_venales(objets, {"FICTIF1": 6400000}), {"FICTIF1": 5160000, "FICTIF2": 1000000})

    def test_vehicule_hors_du_tableau_valeur_saisie_sinon_celle_du_contrat(self):
        objets = {"FICTIF1": _vehicule(None), "FICTIF2": _vehicule(None)}
        self.assertEqual(valeurs_venales(objets, {"FICTIF1": "4 500 000", "INCONNU": 1}), {"FICTIF1": 4500000})

    def test_saisies_refusees(self):
        for saisie, message in (("abc", "Valeur vénale illisible pour FICTIF1."), (-1, "Valeur vénale négative pour FICTIF1.")):
            with self.subTest(saisie=saisie), self.assertRaisesMessage(ErreurRenouvellement, message):
                valeurs_venales({"FICTIF1": _vehicule(None)}, {"FICTIF1": saisie})


class DroitsDesCalculsAutoTests(SimpleTestCase):
    def test_calculs_des_ecrans_de_devis_ouverts_aux_gestionnaires(self):
        """prime-garantie n'avait pas de règle : le droit « Paramétrage général » était exigé, la formule choisie n'était pas tarifée."""
        for route in ("valeur-venale", "tarif-direct", "prime-garantie"):
            with self.subTest(route=route):
                regle, _ = garde._regle(garde.REGLES, "POST", f"auto/{route}/")
                self.assertEqual((regle.droit, regle.lecture), ("devis.view", True))
