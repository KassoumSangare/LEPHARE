"""État détaillé des consommations MINENE Santé et son classeur (consommations_statistiques_minene.py, demande du 2026-12-02). Sans base de
données. Le cas principal reprend le classeur d'OREOLE « ETAT DES CONSOMMATIONS 2026 - SOCIETE DE PETROLE ET DERIVES » : polices 206P
(renouvellement et modification) et 248V, dépenses des relevés de janvier, avril à septembre 2026."""

import datetime as dt
from decimal import Decimal

from django.test import SimpleTestCase
from openpyxl import Workbook

from .consommations_statistiques_minene import (
    CLAUSE_DEFAUT, appliquer, arrete_par_defaut, construire, feuille_etat, lire_clause, meme_personne, nom_fichier, non_rattachees, option_etat,
    taux_de, tranche_clause,
)
from .excel_resultats import Resultats
from .tests_consommations_statistiques import formules_sans_resultat, relire_sans_recalcul

ARRETE = dt.date(2026, 9, 30)
D = Decimal
TRANCHES = lire_clause(CLAUSE_DEFAUT)
PRIMES = {"FAMILLE": D(543556), "FAMILLE PLUS": D(728741), "SOLO": D(349148)}


def police(numero, acte, effet, prime_nette, prime_ttc, composition, client="SOCIETE DE PETROLE ET DERIVES", idclient=2015, mouvements=(), ia=True, rc=True):
    return {"idcontrat": composition, "iddevis": composition, "police": numero, "codeavenant": acte, "effet": effet, "echeance": dt.date(2026, 12, 31),
            "idclient": idclient, "idcompagnie": 1, "primenette": D(prime_nette), "primettc": D(prime_ttc), "client": client, "idoffre": 21,
            "periode": {"Totaux": {"PrimeNette": float(prime_nette), "PrimeTtc": float(prime_ttc)}, "Mouvements": [{"Avenant": m} for m in mouvements]},
            "composition": composition, "choix": {"IA": ia, "RC": rc}, "taux_taxe": D(8), "unitaire_ia": D(25000), "unitaire_rc": D(25000)}


def personne(iddevis, idadherent, idaffilie, lien, nom, prenoms, matricule="N/A", option="FAMILLE", sexe="M", naissance=dt.date(1980, 1, 1)):
    return {"iddevis": iddevis, "idadherent": idadherent, "idaffilie": idaffilie, "lien": lien, "nom": nom, "prenoms": prenoms, "sexe": sexe,
            "naissance": naissance, "matricule": matricule, "idoffre": 21, "option": option, "primebase": PRIMES[option],
            "accessoire": D(9000) if option == "SOLO" else D(12000)}


def prestation(famille, montant, statut="A", beneficiaire=None, soins=dt.date(2026, 6, 10), cloture=dt.date(2026, 6, 30),
               souscripteur="SOCIETE DE PETROLE ET DERIVES", assure=""):
    return {"numero_prest": None, "date_cloture": cloture, "date_soins_retenue": soins, "mt_rembourse": D(montant),
            "matricule_beneficiaire": beneficiaire or famille * 100 + 1, "matricule_assure": famille, "npol": 1571, "souscripteur": souscripteur,
            "police": souscripteur, "statut": statut, "assure": assure}


def societe_de_petrole():
    polices = [police("1186123263206P", "REN", dt.date(2026, 1, 1), "2132986.6", 2339265, 27216, mouvements=("MOD",)),
               police("1186123263248V", "AFN", dt.date(2026, 4, 21), 543556, 600000, 26791)]
    familles = {
        27216: [personne(27216, 1290, 1, "A", "ASSIRI", "MOULO THOMAS", "1571000401"), personne(27216, 1290, 2, "C", "N'GUESSAN", "LOVELANCH CHAPARA"),
                personne(27216, 1291, 3, "A", "AKA", "ABOU STEPHANE", "1571000301"),
                personne(27216, 1292, 4, "A", "DIOKOURI", "AUPLI ANGE EMMANUEL", "1571000101", sexe="F"),
                personne(27216, 1293, 5, "E", "KOUMAN", "KOUAME ADOM", option="FAMILLE PLUS"),
                personne(27216, 1293, 6, "A", "YEBOUA", "IBRAGO AMAN ELODIE", "1571000201", option="FAMILLE PLUS", sexe="F")],
        26791: [personne(26791, 641, 7, "A", "BENGALY", "ISSA", "1571000603")],
    }
    prestations = [prestation(15710001, 26813), prestation(15710002, 538752, "C", 1571000202), prestation(15710003, 38480),
                   prestation(15710004, 265877, "E", 1571000403), prestation(15710006, 253290, beneficiaire=1571000601),
                   # Soins antérieurs à l'effet de la police 248V : écartés
                   prestation(15710006, 99999, soins=dt.date(2026, 3, 15), cloture=dt.date(2026, 4, 30)),
                   prestation(99990001, 5000, souscripteur="INCONNUE SA")]
    return construire(polices, familles, {}, prestations, ARRETE)


class Clause(SimpleTestCase):
    def test_taux_des_lignes(self):
        self.assertEqual(taux_de("Réduction de 10%"), D("-0.1"))
        self.assertEqual(taux_de("15% de majoration"), D("0.15"))
        self.assertEqual(taux_de("Aucune modification"), D(0))
        self.assertIsNone(taux_de("Perte du bénéfice du tiers payant"))
        self.assertIsNone(taux_de("Résiliation pour ordre de la police"))

    def test_tranches_de_la_clause(self):
        self.assertEqual([(t["Min"], t["Max"]) for t in TRANCHES],
                         [(None, 50), (51, 65), (66, 70), (71, 80), (81, 90), (91, 100), (101, 110), (111, 115), (116, None)])
        self.assertEqual(tranche_clause(D("0.5462"), TRANCHES)["Taux"], D("-0.1"))
        self.assertEqual(tranche_clause(D("0.5095"), TRANCHES)["Taux"], D("-0.1"))
        self.assertIsNone(tranche_clause(D("0.504"), TRANCHES)["Taux"])
        self.assertEqual(tranche_clause(D("0.656"), TRANCHES)["Taux"], D(0))
        self.assertEqual(tranche_clause(D("0.7049"), TRANCHES)["Taux"], D(0))
        self.assertEqual(tranche_clause(D("0.705"), TRANCHES)["Taux"], D("0.15"))
        self.assertEqual(tranche_clause(D("1.15"), TRANCHES)["Taux"], D("0.45"))
        self.assertTrue(tranche_clause(D("1.156"), TRANCHES)["Libelle"].startswith("Résiliation"))
        self.assertIsNone(tranche_clause(None, TRANCHES))

    def test_arrete_par_defaut(self):
        self.assertEqual(arrete_par_defaut(dt.date(2026, 10, 31)), dt.date(2026, 9, 30))
        self.assertEqual(arrete_par_defaut(dt.date(2026, 8, 31)), dt.date(2026, 8, 31))
        self.assertEqual(arrete_par_defaut(None, dt.date(2026, 12, 2)), dt.date(2026, 9, 30))
        self.assertEqual(arrete_par_defaut(None, dt.date(2027, 3, 10)), dt.date(2027, 2, 28))


class Rattachement(SimpleTestCase):
    def test_noms_a_l_orthographe_pres(self):
        self.assertTrue(meme_personne("GORI  JEAN PHILIPPE F.", "GORI JEAN PILIPE FABRICE"))
        self.assertTrue(meme_personne("DIOP MAMADOU", "DIOP AMADOU"))
        self.assertTrue(meme_personne("KONAN  YAO CESAR", "YAO KONAN CESAR"))
        self.assertTrue(meme_personne("YAO KOUADIO K. PHILIPPE", "YAO KOUADIO KOUAKOU PHILIPE"))
        self.assertTrue(meme_personne("DIOKOURI AUPLI ANGE EMMANUEL U.", "DIOKOURI AUPLI ANGE EMMANUEL"))
        self.assertFalse(meme_personne("YAO KONAN CESAR", "YAO KOUADIO KOUAKOU PHILIPE"))
        self.assertFalse(meme_personne("DIOP AMADOU", "SANGARE MOHAMED"))
        self.assertFalse(meme_personne("YAO", "YAO KONAN"))

    def test_familles_sans_matricule_retrouvees_par_le_nom(self):
        souscripteur = "SOAC ( SYSTEM OUEST AFRICAIN D'ACCREDITATION )"
        polices = [police("1186123263069Y", "AFN", dt.date(2026, 2, 3), 8067088, 8893897, 24700, client="SOAC", idclient=2300)]
        familles = {24700: [personne(24700, 14, 1, "A", "DIOP", "AMADOU", option="FAMILLE PLUS"), personne(24700, 14, 2, "C", "DEMBELE", "MARIAM MOHAMED"),
                            personne(24700, 16, 3, "A", "KASSI", "KONAN HERMAN", option="FAMILLE PLUS"),
                            personne(24700, 20, 4, "A", "YAO", "KONAN CESAR", option="SOLO")]}
        prestations = [prestation(24690002, 400000, souscripteur=souscripteur, assure="DIOP MAMADOU"),
                       prestation(24690002, 38202, "C", 2469000202, souscripteur=souscripteur, assure="DIOP MAMADOU"),
                       prestation(24690004, 103708, "C", 2469000402, souscripteur=souscripteur, assure="KASSI KONAN HERMANN"),
                       prestation(24690007, 10129, souscripteur=souscripteur, assure="KONAN  YAO CESAR")]
        etats, sans_etat = construire(polices, familles, {}, prestations, ARRETE)
        e = etats[0]
        self.assertEqual(sans_etat, [])
        self.assertEqual(e["Option"], "2 FAMILLE PLUS, 1 SOLO")
        self.assertEqual([(f["Nom"], f["Code"], f["Matricule"], f["Depenses"]) for f in e["Familles"]],
                         [("DIOP", 24690002, 2469000201, D(438202)), ("KASSI", 24690004, 2469000401, D(103708)), ("YAO", 24690007, 2469000701, D(10129))])
        self.assertEqual((e["Depenses"], e["NonAttribuees"]), (D(552039), D(0)))
        self.assertEqual(e["Mois"], D("7.93"))


class Etat(SimpleTestCase):
    def test_classeur_de_la_societe_de_petrole(self):
        etats, sans_etat = societe_de_petrole()
        self.assertEqual(len(etats), 1)
        e = appliquer(etats[0], TRANCHES)
        self.assertEqual((e["Nombre"], e["Option"]), (5, "4 FAMILLE, 1 FAMILLE PLUS"))
        self.assertEqual((e["PrimeBase"], e["PrimeHT"], e["PrimeTTC"], e["Mois"]), (D(2902965), D(2676543), D(2939265), D(9)))
        self.assertEqual(e["PrimePeriode"], D("2204448.75"))
        self.assertEqual(e["Depenses"], D(1123212))
        self.assertEqual(round(e["SP"], 4), D("0.5095"))
        self.assertEqual((e["Taux"], e["Accessoire"], e["PrimeSanteSuivante"]), (D("-0.1"), D(60000), D(2666400)))
        self.assertEqual((e["PrimeIA"], e["PrimeRC"], e["TotalSuivant"]), (D(125000), D(125000), D(2916400)))
        self.assertEqual([(f["Code"], f["Matricule"], f["Nom"]) for f in e["Familles"]],
                         [(15710001, 1571000101, "DIOKOURI"), (15710002, 1571000201, "YEBOUA"), (15710003, 1571000301, "AKA"),
                          (15710004, 1571000401, "ASSIRI"), (15710006, 1571000601, "BENGALY")])
        self.assertEqual([f["Personnes"] for f in e["Familles"]], [1, 2, 1, 2, 1])
        self.assertEqual(non_rattachees(sans_etat), [{"Souscripteur": "INCONNUE SA", "Police": "1571", "Familles": 1, "Prestations": 1, "Depenses": D(5000)}])

    def test_taux_saisi_et_produits_decoches(self):
        etats, _sans_etat = societe_de_petrole()
        e = appliquer(etats[0], TRANCHES, "0.15")
        self.assertEqual((e["TauxClause"], e["Taux"], e["PrimeSanteSuivante"]), (D("-0.1"), D("0.15"), D(3389066)))
        e = appliquer(etats[0], TRANCHES, "x")
        self.assertEqual(e["Taux"], D("-0.1"))
        polices = [police("P1", "AFN", dt.date(2026, 1, 1), 543556, 600000, 1, ia=False)]
        etats, _sans_etat = construire(polices, {1: [personne(1, 1, 1, "A", "KONE", "ALI")]}, {}, [], ARRETE)
        e = appliquer(etats[0], TRANCHES)
        self.assertEqual((e["SP"], e["Taux"], e["PrimeIA"], e["PrimeRC"]), (D(0), D(0), D(0), D(25000)))

    def test_option_de_l_etat(self):
        self.assertEqual(option_etat([{"Option": "FAMILLE"}, {"Option": "FAMILLE"}]), "FAMILLE")
        self.assertEqual(option_etat([{"Option": "SOLO"}, {"Option": "FAMILLE PLUS"}, {"Option": "FAMILLE PLUS"}]), "2 FAMILLE PLUS, 1 SOLO")


class Export(SimpleTestCase):
    def test_feuille_au_modele_oreole(self):
        etats, _sans_etat = societe_de_petrole()
        e = appliquer(etats[0], TRANCHES)
        ws = Workbook().worksheets[0]
        feuille_etat(ws, e, ARRETE)
        self.assertEqual(ws["A1"].value, "ETAT DETAILLE DES CONSOMMATIONS AU 30/09/2026 P/C SOCIETE DE PETROLE ET DERIVES")
        self.assertEqual([ws[f"{c}5"].value for c in "GHIJKMNQ"],
                         [" PRIME HT  SANTE 2026", "PRIME SANTE TTC 2026", "PRIME SANTE  Au 30/09/2026", "DEPENSES  Au 30/09/2026", "S/P Au 30/09/2026",
                          "TAUX D'AJUSTEMENT A APPLIQUER", "PRIME MINENE SANTE 2027", "PRIME MINENE SANTE 2027"])
        self.assertEqual([ws[f"{c}6"].value for c in "ABCDEFGHIJ"],
                         ["SOCIETE DE PETROLE ET DERIVES", 5, "4 FAMILLE, 1 FAMILLE PLUS", 2902965, 0, 0, 2676543, 2939265, "=H6/12*9", 1123212])
        self.assertEqual([ws[f"{c}6"].value for c in "KMNOPQ"],
                         ["=IF(I6>0,J6/I6,0)", -0.1, "=ROUND((ROUND(G6*(1+M6),0)+60000)*1.08,0)", 25000 * 5, 25000 * 5, "=SUM(N6:P6)"])
        self.assertEqual(ws["E10"].value, "LISTE DES ASSURES - Police SANTE P/C SOCIETE DE PETROLE ET DERIVES")
        self.assertEqual([ws[f"{c}19"].value for c in "EFGHJK"], [15710006, 1571000601, "BENGALY", "ISSA", "M", "A"])
        self.assertEqual(ws["L19"].value.date() if hasattr(ws["L19"].value, "date") else ws["L19"].value, dt.date(1980, 1, 1))
        fusions = {str(m) for m in ws.merged_cells.ranges}
        self.assertTrue({"A1:Q1", "K5:L5", "K6:L6", "E10:L10", "H14:I14", "H15:I15", "H19:I19"} <= fusions)
        self.assertTrue(ws.print_area.endswith("$A$1:$Q$19"))

    def test_primes_lisibles_sans_recalcul(self):
        """Fichier téléchargé depuis le serveur, ouvert en mode protégé (aucun recalcul) : chaque formule porte son résultat."""
        etats, _sans_etat = societe_de_petrole()
        e = appliquer(etats[0], TRANCHES)
        classeur, resultats = Workbook(), Resultats()
        classeur.remove(classeur.worksheets[0])
        feuille_etat(classeur.create_sheet("SPD"), e, ARRETE, resultats)
        formules, valeurs = relire_sans_recalcul(classeur, resultats)
        self.assertEqual(formules_sans_resultat(formules, valeurs), [])
        v = valeurs["SPD"]
        # Mêmes montants que l'écran et le classeur d'OREOLE : prime de la période 2 204 448,75, prime 2027 2 666 400, total 2 916 400
        self.assertEqual([v[f"{c}6"].value for c in "INQ"], [2204448.75, 2666400, 2916400])
        self.assertAlmostEqual(v["K6"].value, float(e["SP"]))

    def test_nom_du_fichier(self):
        etats, _sans_etat = societe_de_petrole()
        self.assertEqual(nom_fichier(ARRETE, etats), "ETAT DES CONSOMMATIONS 2026 - SOCIETE DE PETROLE ET DERIVES.xlsx")
        self.assertEqual(nom_fichier(ARRETE, etats * 2), "ETAT DES CONSOMMATIONS 2026 - MINENE SANTE.xlsx")
