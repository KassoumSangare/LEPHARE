"""Doublons possibles avant qu'un devis devienne contrat (production/doublons_contrat.py) : sans base, lectures simulées."""
from datetime import date
from decimal import Decimal
from unittest import mock

from django.test import SimpleTestCase
from django.urls import resolve

from autorisations.garde import REGLES, _regle
from production import doublons_contrat as dc

EFFET, ECHEANCE = date(2026, 1, 1), date(2026, 12, 31)


def devis(**autres):
    base = {"iddevis": 10, "numerodevis": "D-10", "idclient": 7, "idproduit": 1, "idassure": 7, "effet": EFFET,
            "echeance": ECHEANCE, "confirme": False, "codeavenant": "AFN", "produit": "AUTOMOBILE", "categorie": None,
            "immatriculations": ["AB123CD"]}
    return {**base, **autres}


def contrat(**autres):
    base = {"idcontrat": 99, "numeropolice": "1050101260012", "acte": "AFFAIRE NOUVELLE", "idassure": 7, "assure": "KOUADIO JEAN",
            "emission": date(2026, 1, 2), "ttc": Decimal("125000"), "encaisse": Decimal("0"), "compagnie": "NSIA ASSURANCES",
            "categorie": None, "immatriculations": ["AB123CD"]}
    return {**base, **autres}


def controle(liste_devis, contrats, correction=None):
    with mock.patch.object(dc, "_devis_du_controle", return_value=[d["iddevis"] for d in liste_devis]), \
         mock.patch.object(dc, "_devis", return_value=liste_devis), \
         mock.patch.object(dc, "_contrats", side_effect=lambda cursor, d: contrats), \
         mock.patch("production.correction_fichier.correction_ouverte", return_value=correction):
        return dc.doublons(mock.Mock(), 10)


class Situations(SimpleTestCase):
    def test_validee_sans_encaissement(self):
        self.assertEqual(dc.situation(125000, 0), "validee")
        self.assertIn("déjà validée en contrat le 02/01/2026", dc.constat("validee", date(2026, 1, 2), 125000, 0))
        self.assertIn("125 000 F non encaissée", dc.constat("validee", date(2026, 1, 2), 125000, 0))

    def test_encaissee_au_reliquat_pres(self):
        self.assertEqual(dc.situation(125000, 124998), "encaissee")
        self.assertEqual(dc.constat("encaissee", None, 125000, 125000), "Contrat déjà encaissé : 125 000 F sur 125 000 F.")

    def test_encaissee_en_partie(self):
        self.assertEqual(dc.situation(125000, 50000), "partielle")
        self.assertIn("en partie : 50 000 F sur 125 000 F", dc.constat("partielle", None, 125000, 50000))


class Doublons(SimpleTestCase):
    def test_meme_client_meme_branche_memes_dates(self):
        liste = controle([devis()], [contrat(encaisse=Decimal("125000"))])
        self.assertEqual(len(liste), 1)
        d = liste[0]
        self.assertEqual((d["NumeroPolice"], d["Branche"], d["Situation"]), ("1050101260012", "Automobile", "encaissee"))
        self.assertEqual((d["DateEffet"], d["DateExpiration"]), ("2026-01-01", "2026-12-31"))
        self.assertEqual(d["MemeObjet"], "Même véhicule : AB123CD.")
        self.assertEqual(d["Acte"], "Affaire nouvelle")

    def test_autre_vehicule_signale_sans_meme_objet(self):
        d = controle([devis()], [contrat(immatriculations=["XY987ZT"])])[0]
        self.assertEqual((d["MemeObjet"], d["Objet"]), ("", "XY987ZT"))

    def test_meme_assure_hors_auto(self):
        d = controle([devis(idproduit=3, produit="ASSURANCE VOYAGE", immatriculations=[])], [contrat(immatriculations=[])])[0]
        self.assertEqual((d["Branche"], d["MemeObjet"], d["Objet"]), ("Assurance Voyage", "Même assuré.", "KOUADIO JEAN"))

    def test_avenant_et_devis_confirme_non_controles(self):
        self.assertEqual(controle([devis(codeavenant="INC"), devis(iddevis=11, confirme=True)], [contrat()]), [])

    def test_renouvellement_controle(self):
        self.assertEqual(len(controle([devis(codeavenant="REN")], [contrat()])), 1)

    def test_categorie_differente_pas_meme_branche(self):
        d = devis(idproduit=9, produit="TOUS DOMMAGES", categorie="CAUTION DE SOUMISSION", immatriculations=[])
        self.assertEqual(controle([d], [contrat(categorie="TOUS RISQUES CHANTIER", immatriculations=[])]), [])
        self.assertEqual(len(controle([d], [contrat(categorie="CAUTION DE SOUMISSION", immatriculations=[])])), 1)

    def test_correction_par_fichier_pas_un_doublon(self):
        self.assertEqual(controle([devis()], [contrat()], correction={"idcontrat": 99}), [])

    def test_package_chaque_devis_controle(self):
        liste = controle([devis(idproduit=5, produit="SANTE"), devis(iddevis=11, idproduit=2, produit="INDIVIDUELLE ACCIDENTS")],
                         [contrat(immatriculations=[])])
        self.assertEqual([d["IdDevis"] for d in liste], [10, 11])

    def test_flotte_resumee(self):
        d = controle([devis(immatriculations=[])], [contrat(immatriculations=["A1", "A2", "A3", "A4"])])[0]
        self.assertEqual(d["Objet"], "4 véhicules")


class Route(SimpleTestCase):
    def test_lecture_avec_le_droit_de_consulter_les_devis(self):
        regle, _ = _regle(REGLES, "GET", "devis/5/doublons-contrat/")
        self.assertEqual(regle.droit, "devis.view")

    def test_adresse(self):
        self.assertEqual(resolve("/api/devis/5/doublons-contrat/").url_name, "doublons_contrat")
