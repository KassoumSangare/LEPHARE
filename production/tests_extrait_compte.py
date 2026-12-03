"""Extrait de compte d'un client (fiche client, modèle OREOLE du 2026-12-03) : branche, acte et libellé des opérations."""
from django.test import SimpleTestCase

from production import releve_compte as r


class LibellesExtraitTests(SimpleTestCase):
    def test_branche_par_categorie_pour_mrp_rc_dommages(self):
        self.assertEqual(r._branche(7, "MULTIRISQUES PROFESSIONNELLE", "MULTIRISQUE PROFESSIONNELLE"), "Multirisque Professionnelle")
        self.assertEqual(r._branche(8, "RESPONSABILITE CIVILE", "RC PROFESSIONNELLE"), "RC Professionnelle")
        self.assertEqual(r._branche(9, "TOUS DOMMAGES", "ASSURANCE CAUTION"), "Caution")
        self.assertEqual(r._branche(8, "RESPONSABILITE CIVILE", "RC CHEF DE FAMILLE (MINENE)"), "RC Chef de Famille (MINENE)")

    def test_branche_par_produit(self):
        self.assertEqual(r._branche(1, "AUTOMOBILE", "PROMENADE ET AFFAIRES"), "Automobile")
        self.assertEqual(r._branche(5, "SANTE", "OREOLE SANTE"), "Santé")
        self.assertEqual(r._branche(7, "MULTIRISQUES PROFESSIONNELLE", None), "Multirisques Professionnelle")

    def test_actes(self):
        self.assertEqual(r._acte("REN", "RENOUVELLEMENT"), "Renouvellement")
        self.assertEqual(r._acte("INC", "INCORPORATION"), "Incorporation")
        self.assertEqual(r._acte("ECT", "EMISSION DE CERTIFICAT"), "Emission de certificat")
        self.assertEqual(r._acte(None, None), "Émission")

    def test_precision_auto(self):
        self.assertEqual(r._precision(1, "INC", True, "AB994LC", 1), "Imma AB994LC")
        self.assertEqual(r._precision(1, "INC", True, "A, B, C, D", 4), "4 véhicules")
        self.assertEqual(r._precision(1, "REN", True, None, 0), "flotte")
        self.assertEqual(r._precision(1, "REN", False, None, 0), "")
        self.assertEqual(r._precision(7, "INC", True, "X", 1), "")

    def test_operations_comme_le_modele(self):
        complete, courte = r._operations("Renouvellement", "", "Multirisque Professionnelle", "118631226D4598W")
        self.assertEqual(complete, "Renouvellement police Multirisque Professionnelle N°118631226D4598W")
        self.assertEqual(courte, "Renouvellement police N°118631226D4598W")
        complete, courte = r._operations("Incorporation", "Imma AB994LC", "Automobile", "118620018028")
        self.assertEqual(courte, "Incorporation Imma AB994LC police N°118620018028")
