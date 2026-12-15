"""Export Excel des véhicules Automobile au fichier d'import NSIA (production/export_risques_auto.py) : valeurs des listes du
modèle, cellules vides, classeur rempli sans perdre ses listes. Sans base, véhicules fictifs."""

import io
import re
import warnings
import zipfile
from datetime import date
from unittest import mock

from django.test import SimpleTestCase
from openpyxl import load_workbook

from autorisations.garde import REGLES, _regle

from . import export_risques_auto as risques_auto
from .export_risques_auto import COLONNES, FEUILLE, _modele, classeur_risques, valeurs_vehicule

RANGS = {cle: rang for rang, (cle, _) in enumerate(COLONNES)}


def vehicule(**champs):
    base = {
        "id": 1, "iddevis": 10, "flotte": False, "matricule": "AA-001 BB", "categorie": "201",
        "offre": "OFFRE AUTOMOBILE TIERS COMPLET", "genre": "Voiture (4 Roues)", "carrosserie": "CONDUITE INTERIEUR 4 PORTES",
        "energie": "Diésel", "puissancefiscale": 9, "nombreplace": 5, "valeurneuve": 12000000, "valeurvenale": 8500000,
        "valeuraccessoire": 0, "numchassis": "", "datemec": date(2019, 11, 20), "marque": "TOYOTA", "modele": "PRADO TXL",
        "remorque": False, "chargeutile": 0, "codealarme": 1, "usage": "VEHICULE DE TOURISME", "idcomplement": 4,
        "carburantautrematiere": False, "transporteleves": False, "transportemployes": False,
        "transportpassagersupplementaire": False, "idoptionassistance": 8, "capitaldeces": 1000000, "placesformule": 5,
        "nom": "SOCIETE", "prenoms": "FICTIVE", "adresse1": "ABIDJAN", "garanties": {1: 0, 3: 0, 4: 0, 9: 0, 10: 0, 12: 0, 169: 0},
    }
    return {**base, **champs}


def relire(lignes):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return load_workbook(io.BytesIO(classeur_risques(lignes)))


class ValeursVehiculeTests(SimpleTestCase):
    def test_libelles_du_fichier_nsia(self):
        ligne = valeurs_vehicule(vehicule(), 1)
        attendu = {
            "ordre": 1, "categorie": "PROMENADE & AFFAIRES PERSONNES PHYSIQUES", "offre": "TIERS COMPLET", "genre": "VOITURE",
            "carrosserie": "CONDUITE INTERIEURE 4 PORTES", "energie": "DIESEL", "puissance": 9, "places": 5,
            "valeur_neuve": 12000000, "valeur_declaree": 8500000, "mise_en_circulation": date(2019, 11, 20), "marque": "TOYOTA",
            "modele": "PRADO", "remorque": "NON", "type_engin": "NEANT", "type_transport": "NEANT", "personnes_transportees": 5,
            "option_securite_routiere": "OPTION 1-->(Décès/IPT:1.000.000;FM:100.000)", "option_assistance": "PREMIUM +",
            "usage": "PRIVE", "alarme": "OUI", "gps": "NON", "nom_carte_grise": "SOCIETE FICTIVE",
            "g_rc_corporel": "OUI", "g_rc_materiel": "OUI", "g_bris_glaces": "OUI", "g_dommages": "NON", "g_assistance": "OUI",
            "g_securite_routiere": "OUI", "choix_recours_anticipe": "NON", "option_individuelle_chauffeur": "NEANT",
        }
        self.assertEqual({cle: ligne[cle] for cle in attendu}, attendu)

    def test_donnee_indisponible_cellule_vide(self):
        """« si il y'a des donnée indisponible laisse la cellule vide » (2026-12-15)."""
        ligne = valeurs_vehicule(vehicule(
            genre="GENRE POUR PARAMETRAGE", carrosserie=None, marque="MARQUE POUR PARAMETRAGE", modele="", energie="NON SPECIFIEE",
            puissancefiscale=0, valeurneuve=0, valeurvenale=0, datemec=date(2090, 1, 1), adresse1="RAS", usage="", categorie="204",
            offre="OFFRE AUTOMOBILE TIERS AMÉLIORÉ", idcomplement=None, codealarme=None, remorque=None), 1)
        for cle in ("couleur", "puissance_moteur", "ptac", "cylindree", "nombre_cartes", "piece_vehicule", "piece_identite", "chassis",
                    "genre", "carrosserie", "marque", "modele", "energie", "puissance", "valeur_neuve", "valeur_declaree",
                    "mise_en_circulation", "adresse", "double_commande", "categorie", "offre", "type_transport", "alarme", "gps",
                    "remorque", "avec_remorque", "charge_utile", "valeur_accessoires"):
            self.assertIsNone(ligne.get(cle), cle)

    def test_sans_garantie_enregistree(self):
        """Devis repris en en-tête seul : les garanties ne sont pas annoncées « NON »."""
        ligne = valeurs_vehicule(vehicule(garanties={}, idoptionassistance=0), 1)
        for cle, _ in COLONNES:
            if cle.startswith(("g_", "choix_", "option_")):
                self.assertIsNone(ligne.get(cle), cle)

    def test_tous_risques_avec_dommages_seulement(self):
        offre = "OFFRE AUTOMOBILE TOUS RISQUES (CAT 212)"
        self.assertIsNone(valeurs_vehicule(vehicule(offre=offre), 1)["offre"])
        self.assertEqual(valeurs_vehicule(vehicule(offre=offre, garanties={1: 0, 7: 0}), 1)["offre"], "TOUS DOMMAGES")
        self.assertEqual(valeurs_vehicule(vehicule(offre="EBENE PREMIUM TPC (202)"), 1)["offre"], "EBENE PREMIUM")
        self.assertEqual(valeurs_vehicule(vehicule(offre="ACCACIA P & AFFAIRE"), 1)["offre"], "ACCACIA")

    def test_securite_routiere(self):
        def lu(**champs):
            ligne = valeurs_vehicule(vehicule(**champs), 1)
            return ligne["option_securite_routiere"], ligne["personnes_transportees"]

        self.assertEqual(lu(capitaldeces=3000000)[0], "OPTION 5-->(Décès/IPT:3.000.000;FM:300.000)")
        # Capital de la garantie d'abord ; formule d'office d'URANUS (3 places pour 5) écartée
        self.assertEqual(lu(garanties={169: 2500000})[0], "OPTION 4-->(Décès/IPT:2.500.000;FM:250.000)")
        self.assertEqual(lu(garanties={1: 0, 163: 0}, placesformule=3), (None, None))
        self.assertEqual(lu(garanties={1: 0}), ("NEANT", None))
        self.assertEqual(lu(nombreplace=2, placesformule=3)[1], 2)

    def test_remorque_engin_et_double_commande(self):
        semi = valeurs_vehicule(vehicule(genre="Semi-remorque", carrosserie="SEMIE-REMORQUE"), 1)
        self.assertEqual((semi["genre"], semi["carrosserie"], semi["remorque"], semi["avec_remorque"]),
                         ("SEMI-REMORQUE", "SEMI-REMORQUE", "OUI", "NON"))
        engin = valeurs_vehicule(vehicule(categorie="209", usage="AUTRES ENGINS MOBILES DE CHANTIER - AVEC REMORQUE"), 1)
        self.assertEqual((engin["type_engin"], engin["avec_remorque"], engin["usage"]), ("ENGIN DE CHANTIER", "OUI", None))
        ecole = "VEHICULE DE TOURISME-AUTO ECOLE "
        self.assertEqual(valeurs_vehicule(vehicule(usage=ecole + "DOUBLE COMMANDE"), 1)["double_commande"], "OUI")
        self.assertEqual(valeurs_vehicule(vehicule(usage=ecole + "SANS DOUBLE COMMANDE"), 1)["double_commande"], "NON")

    def test_champs_lus_sur_la_carte_grise(self):
        ligne = valeurs_vehicule(vehicule(modele=""), 1, {"chassis": "JTEBH3FJ0K0000001", "cylindree": "2982", "modele": "Prado"})
        self.assertEqual((ligne["chassis"], ligne["cylindree"], ligne["modele"], ligne["piece_vehicule"]),
                         ("JTEBH3FJ0K0000001", 2982, "PRADO", "CARTE GRISE"))

    def test_correspondances_presentes_dans_les_listes(self):
        listes = _modele()["listes"]
        for liste, valeurs in (("categories", risques_auto.CATEGORIES.values()), ("Usageveh", risques_auto.USAGES.values()),
                               ("offres", [o for _, o, _ in risques_auto.OFFRES]), ("genre", risques_auto.GENRES.values()),
                               ("carrosserie", risques_auto.CARROSSERIES.values()), ("Assistance", risques_auto.ASSISTANCES.values())):
            for valeur in valeurs:
                self.assertIn(valeur, listes[liste].valeurs)
        self.assertEqual(set(risques_auto.GARANTIES), {cle for cle, _ in COLONNES if cle.startswith("g_")})


class ClasseurTests(SimpleTestCase):
    def test_lignes_relues_dans_le_modele(self):
        feuille = relire([valeurs_vehicule(vehicule(), 1), valeurs_vehicule(vehicule(matricule="<B&2> é"), 2)])["VÉHICULES"]
        self.assertEqual((feuille.max_row, feuille.max_column), (3, 63))
        self.assertEqual(feuille["D3"].value, "<B&2> é")
        self.assertEqual(feuille["L2"].value, 12000000)
        self.assertEqual(feuille["O2"].value.date(), date(2019, 11, 20))
        self.assertEqual(feuille["O2"].number_format, "dd/mm/yyyy")
        self.assertGreater(feuille.column_dimensions["A"].width, 20)
        self.assertIsNone(feuille["G2"].value)
        self.assertEqual(feuille["AQ2"].value, "OUI")

    def test_colonnes_dans_l_ordre_de_l_en_tete(self):
        feuille = relire([])["VÉHICULES"]
        entetes = [c.value.strip() for c in feuille[1]]
        self.assertEqual(len(entetes), len(COLONNES))
        for cle, entete in (("ordre", "Ordre"), ("immatriculation", "IMMATRICULATION *"), ("couleur", "COULEUR *"),
                            ("valeur_declaree", "VALEUR DÉCLARÉE *"), ("mise_en_circulation", "MISE EN CIRCULATION *"),
                            ("nom_carte_grise", "NOM SUR CARTE GRISE *"), ("gps", "GPS INTEGRE"), ("g_incendie", "INCENDIE"),
                            ("g_vol_main_armee", "VOL A MAIN ARMEE"), ("g_dommages", "DOMMAGES"),
                            ("g_assistance_psychologique", "ASSISTANCE PSYCHOLOGIQUE")):
            self.assertEqual(entetes[RANGS[cle]], entete)

    def test_listes_et_controles_de_saisie_gardes(self):
        avant, apres = zipfile.ZipFile(risques_auto.MODELE), zipfile.ZipFile(io.BytesIO(classeur_risques([valeurs_vehicule(vehicule(), 1)])))
        self.assertEqual(avant.namelist(), apres.namelist())
        modifies = {n for n in avant.namelist() if avant.read(n) != apres.read(n)}
        self.assertEqual(modifies, {FEUILLE, "xl/sharedStrings.xml", "xl/styles.xml"})
        fin = re.compile(rb"</sheetData>.*", re.S)
        self.assertEqual(fin.search(avant.read(FEUILLE)).group(), fin.search(apres.read(FEUILLE)).group())

    def test_modele_sans_dossier_ni_auteur(self):
        """Le fichier reçu portait le chemin du dossier d'un client et l'auteur du poste."""
        archive = zipfile.ZipFile(risques_auto.MODELE)
        self.assertNotIn(b"absPath", archive.read("xl/workbook.xml"))
        self.assertRegex(archive.read("docProps/core.xml").decode(), r"<dc:creator></dc:creator>")


class PerimetreTests(SimpleTestCase):
    def _risques(self, periode, pk):
        with mock.patch.object(risques_auto, "periode_contrat", return_value=periode), \
                mock.patch.object(risques_auto, "_objets_a_jour", return_value=[7, 9]), \
                mock.patch.object(risques_auto, "_vehicules", side_effect=lambda cursor, contrat, ids=None, cle=None: (ids, cle)):
            return risques_auto.risques(None, True, pk)

    def test_contrat_de_base_a_jour_des_avenants(self):
        self.assertEqual(self._risques({"EstBase": True, "Contrats": [100, 101]}, 100), (0, ([7, 9], None)))

    def test_avenant_et_contrat_sans_avenant(self):
        self.assertEqual(self._risques({"EstBase": False, "Contrats": [100, 101, 102]}, 102), (2, (None, 102)))
        self.assertEqual(self._risques({"EstBase": True, "Contrats": [100]}, 100), (0, (None, 100)))
        self.assertEqual(self._risques(None, 100), (0, (None, 100)))


class DroitsTests(SimpleTestCase):
    def test_lecture_du_devis_ou_du_contrat(self):
        for chemin, droit in (("auto/risques/devis/12/", "devis.view"), ("auto/risques/contrat/12/", "contrats.view")):
            self.assertEqual(_regle(REGLES, "GET", chemin)[0].droit, droit)
