"""État détaillé des consommations MINENE Santé et son classeur (consommations_statistiques_minene.py, demandes du 2026-12-02 et du
2026-12-08 : fichier au modèle des statistiques Oreole Santé, règles des conditions particulières MINENE). Sans base de données.
Le cas société reprend les polices du classeur d'OREOLE « ETAT DES CONSOMMATIONS 2026 - SOCIETE DE PETROLE ET DERIVES » : 206P
(renouvellement et modification) et 248V ; le cas particulier est fictif (une famille, police renouvelée en avril)."""

import datetime as dt
from decimal import Decimal
from unittest import mock

from django.test import SimpleTestCase
from openpyxl import Workbook

from .consommations_statistiques_minene import (
    CLAUSE_DEFAUT, ENTREPRISE, PARTICULIER, REGLES_DEFAUT, TIERS_PAYANT, _feuille_particulier, _feuille_societe, appliquer, arrete_par_defaut,
    construire, entree_famille, formule_clause, lire_clause, meme_personne, mois_suivant, nom_fichier, non_rattachees, releves_apres, repartir,
    seuils_atteints, taux_de, texte_taux, tranche_clause,
)
from .excel_resultats import Resultats
from .tests_consommations_statistiques import formules_sans_resultat, relire_sans_recalcul

ARRETE = dt.date(2026, 9, 30)
D = Decimal
TRANCHES = lire_clause(CLAUSE_DEFAUT)
PRIMES = {"FAMILLE": D(543556), "FAMILLE PLUS": D(728741), "SOLO": D(349148)}


def police(numero, acte, effet, prime_nette, prime_ttc, composition, client="SOCIETE DE PETROLE ET DERIVES", idclient=2015, mouvements=(), ia=True, rc=True,
           echeance=dt.date(2026, 12, 31), typepersonne=None):
    return {"idcontrat": composition, "iddevis": composition, "police": numero, "codeavenant": acte, "effet": effet, "echeance": echeance,
            "idclient": idclient, "idcompagnie": 1, "primenette": D(prime_nette), "primettc": D(prime_ttc), "client": client, "idoffre": 21,
            "typepersonne": typepersonne,
            "periode": {"Totaux": {"PrimeNette": float(prime_nette), "PrimeTtc": float(prime_ttc)}, "Mouvements": [{"Avenant": m} for m in mouvements]},
            "composition": composition, "choix": {"IA": ia, "RC": rc}, "taux_taxe": D(8), "unitaire_ia": D(25000), "unitaire_rc": D(25000)}


def personne(iddevis, idadherent, idaffilie, lien, nom, prenoms, matricule="N/A", option="FAMILLE", sexe="M", naissance=dt.date(1980, 1, 1), plafond=None):
    return {"iddevis": iddevis, "idadherent": idadherent, "idaffilie": idaffilie, "lien": lien, "nom": nom, "prenoms": prenoms, "sexe": sexe,
            "naissance": naissance, "adhesion": None, "matricule": matricule, "idoffre": 21, "option": option, "primebase": PRIMES[option],
            "plafond": plafond, "accessoire": D(9000) if option == "SOLO" else D(12000)}


def prestation(famille, montant, statut="A", beneficiaire=None, soins=dt.date(2026, 6, 10), cloture=dt.date(2026, 6, 30),
               souscripteur="SOCIETE DE PETROLE ET DERIVES", assure="", patient="", poste="CONSULTATION"):
    return {"numero_prest": None, "date_cloture": cloture, "date_soins_retenue": soins, "mt_rembourse": D(montant),
            "matricule_beneficiaire": beneficiaire or famille * 100 + 1, "matricule_assure": famille, "npol": 1571, "souscripteur": souscripteur,
            "police": souscripteur, "statut": statut, "assure": assure, "beneficiaire": patient, "famille": poste}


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
                   # Soins antérieurs à l'effet de la police 248V : hors S/P, rendus dans les observations
                   prestation(15710006, 99999, soins=dt.date(2026, 3, 15), cloture=dt.date(2026, 4, 30)),
                   prestation(99990001, 5000, souscripteur="INCONNUE SA")]
    return construire(polices, familles, {}, prestations, ARRETE)


def particulier():
    """Police renouvelée le 16/04/2026 (prime nette 1 408 897), une famille de trois personnes à 145 % de sa prime de l'exercice civil :
    les soins de février, avant le renouvellement, comptent dans le S/P (CP : du 1er janvier au 30 septembre)."""
    nom = "KOUASSI ALAIN"
    polices = [police("1186123263999C", "REN", dt.date(2026, 4, 16), 1408897, 1547530, 30001, client=nom, idclient=3001,
                      echeance=dt.date(2027, 4, 15))]
    familles = {30001: [personne(30001, 900, 1, "A", "KOUASSI", "ALAIN", plafond=D(1000000)), personne(30001, 900, 2, "C", "YAO", "AMENAN"),
                        personne(30001, 900, 3, "E", "KOUASSI", "JUNIOR")]}
    prestations = ([prestation(31000001, 60000, "C", 3100000102, souscripteur=nom, assure=nom, patient="YAO AMENAN") for _ in range(15)]
                   + [prestation(31000001, 210000, "E", 3100000103, souscripteur=nom, assure=nom, patient="KOUASSI JUNIOR", poste="PHARMACIE"),
                      prestation(31000001, 20000, souscripteur=nom, assure=nom, patient="KOUASSI ALAIN"),
                      prestation(31000001, 400000, souscripteur=nom, assure=nom, patient="KOUASSI ALAIN", soins=dt.date(2026, 2, 10),
                                 cloture=dt.date(2026, 3, 31))])
    return construire(polices, familles, {}, prestations, ARRETE)


class Clause(SimpleTestCase):
    def test_taux_des_lignes(self):
        self.assertEqual(taux_de("Réduction de 10%"), D("-0.1"))
        self.assertEqual(taux_de("15% de majoration"), D("0.15"))
        self.assertEqual(taux_de("Aucune modification"), D(0))
        self.assertIsNone(taux_de("Perte du bénéfice du tiers payant"))
        self.assertIsNone(taux_de("Résiliation pour ordre de la police"))

    def test_tranches_et_seuil_de_la_clause(self):
        # « à 50 % » : seuil de la perte du tiers payant (conditions particulières), pas une tranche de prime
        self.assertEqual([(t["Min"], t["Max"], t["Seuil"]) for t in TRANCHES],
                         [(50, None, True), (51, 65, False), (66, 70, False), (71, 80, False), (81, 90, False), (91, 100, False), (101, 110, False),
                          (111, 115, False), (116, None, False)])
        self.assertEqual(tranche_clause(D("0.5462"), TRANCHES)["Taux"], D("-0.1"))
        self.assertEqual(tranche_clause(D("0.5095"), TRANCHES)["Taux"], D("-0.1"))
        self.assertIsNone(tranche_clause(D("0.504"), TRANCHES))
        self.assertIsNone(tranche_clause(D("0.30"), TRANCHES))
        self.assertEqual(tranche_clause(D("0.656"), TRANCHES)["Taux"], D(0))
        self.assertEqual(tranche_clause(D("0.7049"), TRANCHES)["Taux"], D(0))
        self.assertEqual(tranche_clause(D("0.705"), TRANCHES)["Taux"], D("0.15"))
        self.assertEqual(tranche_clause(D("1.15"), TRANCHES)["Taux"], D("0.45"))
        self.assertTrue(tranche_clause(D("1.156"), TRANCHES)["Libelle"].startswith("Résiliation"))
        self.assertIsNone(tranche_clause(None, TRANCHES))
        self.assertEqual(lire_clause("moins de 40 % | Réduction de 20%\njusqu'à 60 % | Aucune modification")[0:2],
                         [{"Min": None, "Max": 39, "Taux": D("-0.2"), "Libelle": "Réduction de 20%", "Seuil": False},
                          {"Min": None, "Max": 60, "Taux": D(0), "Libelle": "Aucune modification", "Seuil": False}])

    def test_seuil_du_tiers_payant(self):
        self.assertEqual([t["Libelle"] for t in seuils_atteints(D("0.50"), TRANCHES)], [TIERS_PAYANT])
        self.assertEqual(seuils_atteints(D("0.4999"), TRANCHES), [])
        self.assertEqual(seuils_atteints(None, TRANCHES), [])

    def test_formule_excel_de_la_clause(self):
        r = "ROUND(K4*100,0)"
        self.assertEqual(formule_clause("K4", TRANCHES),
                         f'=IF({r}<51,"0%",IF({r}<=65,"-10%",IF({r}<=70,"0%",IF({r}<=80,"15%",IF({r}<=90,"20%",IF({r}<=100,"30%",'
                         f'IF({r}<=110,"35%",IF({r}<=115,"45%","RESILIATION"))))))))')
        self.assertEqual([texte_taux(tranche_clause(D(sp), TRANCHES)) for sp in ("0.2", "0.55", "0.68", "0.75", "1.2")],
                         ["0%", "-10%", "0%", "15%", "RESILIATION"])
        # Tranches discontinues : un S/P entre deux tranches n'a pas d'ajustement, comme tranche_clause
        trous = lire_clause("de 60 % à 70 % | 10% de majoration\nde 80 % à 90 % | 20% de majoration")
        self.assertEqual(formule_clause("A1", trous),
                         '=IF(ROUND(A1*100,0)<60,"0%",IF(ROUND(A1*100,0)<=70,"10%",IF(ROUND(A1*100,0)<80,"0%",IF(ROUND(A1*100,0)<=90,"20%","0%"))))')

    def test_arrete_par_defaut(self):
        self.assertEqual(arrete_par_defaut(dt.date(2026, 10, 31)), dt.date(2026, 9, 30))
        self.assertEqual(arrete_par_defaut(dt.date(2026, 8, 31)), dt.date(2026, 8, 31))
        self.assertEqual(arrete_par_defaut(None, dt.date(2026, 12, 2)), dt.date(2026, 9, 30))
        self.assertEqual(arrete_par_defaut(None, dt.date(2027, 3, 10)), dt.date(2027, 2, 28))

    def test_releves_importes_apres_l_arrete(self):
        # Demande du 2026-12-10 : le relevé d'octobre, importé, figure dans la liste « Relevés MINENE » de l'arrêté au 30 septembre
        self.assertEqual([mois_suivant(dt.date(2026, 9, 30)), mois_suivant(dt.date(2026, 12, 15)), mois_suivant(dt.date(2026, 1, 31))],
                         [dt.date(2026, 10, 1), dt.date(2027, 1, 1), dt.date(2026, 2, 1)])
        lignes = [{"date_cloture": dt.date(2026, 10, 31), "mt_rembourse": D(12000)}, {"date_cloture": dt.date(2026, 10, 31), "mt_rembourse": D(3000)},
                  {"date_cloture": dt.date(2026, 11, 30), "mt_rembourse": D(500)}]
        with mock.patch("sante.consommations_statistiques_minene.connection") as connexion, \
                mock.patch("sante.consommations_statistiques_minene._lignes", return_value=lignes) as lire:
            releves = releves_apres(ARRETE)
        curseur = connexion.cursor.return_value.__enter__.return_value
        self.assertEqual(lire.call_args.args[0], curseur)
        self.assertEqual(lire.call_args.args[2][1], dt.date(2026, 10, 1))
        self.assertEqual(releves, [{"Mois": "2026-10", "Prestations": 2, "Depenses": D(15000)}, {"Mois": "2026-11", "Prestations": 1, "Depenses": D(500)}])


class ExerciceCivil(SimpleTestCase):
    """CP 1186123263154C, clause d'ajustement : S de l'exercice N (1er janvier - 30 septembre, prolongé au 31 décembre), P émises en N."""

    def test_entree_de_la_famille(self):
        affaire = police("P1", "AFN", dt.date(2026, 2, 3), 1, 1, 1)
        renouvellement = police("P2", "REN", dt.date(2026, 4, 16), 1, 1, 2)
        self.assertEqual(entree_famille(affaire, dt.date(2026, 1, 1)), dt.date(2026, 2, 3))
        self.assertEqual(entree_famille(affaire, dt.date(2026, 6, 1)), dt.date(2026, 6, 1))
        self.assertEqual(entree_famille(affaire, None), dt.date(2026, 2, 3))
        self.assertEqual(entree_famille(renouvellement, dt.date(2024, 4, 16)), dt.date(2024, 4, 16))
        self.assertEqual(entree_famille(renouvellement, dt.date(2026, 7, 1)), dt.date(2026, 7, 1))
        self.assertIsNone(entree_famille(renouvellement, None))

    def test_police_renouvelee_en_cours_d_annee(self):
        # Renouvellement au 16/04/2026, famille adhérente depuis 2024 : neuf mois de prime, soins de janvier à avril dans S
        nom = "KOUASSI ALAIN"
        polices = [police("1186123263999C", "REN", dt.date(2026, 4, 16), 1200000, 1300000, 40001, client=nom, idclient=4001,
                          echeance=dt.date(2027, 4, 15))]
        principal = personne(40001, 950, 1, "A", "KOUASSI", "ALAIN")
        principal["adhesion"] = dt.date(2024, 4, 16)
        incorpore = personne(40001, 951, 2, "A", "KOUASSI", "MARC")
        incorpore["adhesion"] = dt.date(2026, 7, 1)
        prestations = [prestation(41000001, 450000, souscripteur=nom, assure="KOUASSI ALAIN", soins=dt.date(2026, 1, 20), cloture=dt.date(2026, 2, 28)),
                       prestation(41000001, 360000, souscripteur=nom, assure="KOUASSI ALAIN"),
                       prestation(41000002, 80000, souscripteur=nom, assure="KOUASSI MARC", soins=dt.date(2026, 5, 2), cloture=dt.date(2026, 7, 31)),
                       prestation(41000002, 30000, souscripteur=nom, assure="KOUASSI MARC", soins=dt.date(2026, 8, 2), cloture=dt.date(2026, 8, 31))]
        etats, _sans_etat = construire(polices, {40001: [principal, incorpore]}, {}, prestations, ARRETE)
        e = appliquer(etats[0], TRANCHES)
        alain, marc = e["Lignes"]
        self.assertEqual(e["Debut"], dt.date(2026, 1, 1))
        self.assertEqual((alain["Debut"], alain["Mois"], alain["Depenses"], alain["Anterieures"]), (dt.date(2026, 1, 1), D(9), D(810000), D(0)))
        # Famille incorporée le 01/07/2026 : trois mois, soins d'avant son entrée hors S/P
        self.assertEqual((marc["Debut"], marc["Mois"], marc["Depenses"], marc["Anterieures"]), (dt.date(2026, 7, 1), D(3), D(30000), D(80000)))
        # S/P du contrat : 840 000 / (600 000 x 9/12 + 600 000 x 3/12) = 140 % : résiliation pour ordre
        self.assertEqual((alain["Prime"], marc["Prime"]), (D(600000), D(600000)))
        self.assertEqual(round(e["Totaux"]["SP"], 4), D("1.4000"))
        self.assertEqual(e["Totaux"]["Mesure"][:11], "Résiliation")


class PrimeDesFamilles(SimpleTestCase):
    """Une prime ne s'écarte de la base de la formule que par les surprimes de la CP et par la clause d'ajustement (S/P de 71 % et plus)."""

    def test_affaire_nouvelle_au_bareme_malgre_la_prime_emise(self):
        # Prime émise de 8 067 088 F pour 2 087 630 F au barème : aucune majoration reportée sur les familles à faible S/P
        souscripteur = "ENTREPRISE ESSAI"
        polices = [police("1186123263001X", "AFN", dt.date(2026, 2, 3), 8067088, 8893897, 50000, client=souscripteur, idclient=5000)]
        familles = {50000: [personne(50000, 60, 1, "A", "KONE", "ALI", option="FAMILLE PLUS"), personne(50000, 60, 2, "C", "KONE", "AWA"),
                            personne(50000, 61, 3, "A", "TRAORE", "ISSA", option="FAMILLE PLUS"),
                            personne(50000, 62, 4, "A", "BAMBA", "SALIF", option="SOLO")]}
        prestations = [prestation(50000060, 80416, souscripteur=souscripteur, assure="KONE ALI")]
        etats, _sans_etat = construire(polices, familles, {}, prestations, ARRETE)
        e = appliquer(etats[0], TRANCHES)
        kone = e["Lignes"][0]
        self.assertEqual([(l["Prime"], l["Majoration"]) for l in e["Lignes"]], [(D(728741), D(0)), (D(349148), D(0)), (D(728741), D(0))])
        self.assertLess(kone["SP"], D("0.71"))
        self.assertEqual((kone["TauxCommercial"], kone["Montant"], kone["PrimeSuivante"], kone["PrimeSanteSuivante"]),
                         (D(0), D(0), D(728741), D(800000)))
        self.assertEqual(e["Polices"][0]["PrimeNette"], D(8067088))

    def test_renouvellement_garde_l_ajustement_de_l_annee_precedente(self):
        etats, _sans_etat = societe_de_petrole()
        e = appliquer(etats[0], TRANCHES)
        self.assertEqual([l["Prime"] for l in e["Lignes"][:4]], [D(491393), D(658808), D(491393), D(491393)])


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
                       prestation(24690007, 10129, souscripteur=souscripteur, assure="KONAN  YAO CESAR"),
                       # Famille du gestionnaire au nom du souscripteur, absente du contrat
                       prestation(24690009, 7000, souscripteur=souscripteur, assure="KOFFI ERIC")]
        etats, sans_etat = construire(polices, familles, {}, prestations, ARRETE)
        e = etats[0]
        self.assertEqual((sans_etat, e["Nature"]), ([], ENTREPRISE))
        self.assertEqual([(l["Nom"], l["Code"], l["Matricule"], l["Depenses"], l["HorsContrat"]) for l in e["Lignes"]],
                         [("DIOP", 24690002, 2469000201, D(438202), False), ("KASSI", 24690004, 2469000401, D(103708), False),
                          ("YAO", 24690007, 2469000701, D(10129), False), ("KOFFI ERIC", 24690009, 2469000901, D(7000), True)])
        self.assertEqual(e["Lignes"][0]["Mois"], D("7.93"))
        appliquer(e, TRANCHES)
        self.assertEqual(e["Lignes"][3]["Observations"], ["Absente du contrat"])
        self.assertEqual(e["Totaux"]["Depenses"], D(559039))


class Etat(SimpleTestCase):
    def test_primes_nettes_emises_reparties_sur_les_familles(self):
        familles = [{"IdAdherent": 1, "PrimeCalculee": D(543556)}, {"IdAdherent": 2, "PrimeCalculee": D(543556)},
                    {"IdAdherent": 3, "PrimeCalculee": D(543556)}, {"IdAdherent": 4, "PrimeCalculee": D(728741)}]
        repartir(familles, D("2132986.6"))
        self.assertEqual([f["Prime"] for f in familles], [D(491393), D(491393), D(491393), D(658808)])
        repartir(familles, D(0))
        self.assertEqual([f["Prime"] for f in familles], [D(543556), D(543556), D(543556), D(728741)])

    def test_societe_une_ligne_par_famille(self):
        etats, sans_etat = societe_de_petrole()
        self.assertEqual(len(etats), 1)
        e = appliquer(etats[0], TRANCHES)
        self.assertEqual(e["Nature"], ENTREPRISE)
        self.assertEqual([(l["Code"], l["Matricule"], l["Nom"], l["Beneficiaires"], l["Option"]) for l in e["Lignes"]],
                         [(15710001, 1571000101, "DIOKOURI", 1, "FAMILLE"), (15710002, 1571000201, "YEBOUA", 2, "FAMILLE PLUS"),
                          (15710003, 1571000301, "AKA", 1, "FAMILLE"), (15710004, 1571000401, "ASSIRI", 2, "FAMILLE"),
                          (15710006, 1571000601, "BENGALY", 1, "FAMILLE")])
        # P de la clause : primes nettes émises (contrat et avenants), sans taxes ni frais
        self.assertEqual([l["Prime"] for l in e["Lignes"]], [D(491393), D(658808), D(491393), D(491393), D(543556)])
        self.assertEqual((e["Totaux"]["Prime"], e["Totaux"]["PrimeBase"] + e["Totaux"]["Majoration"]), (D(2676543), D(2676543)))
        self.assertEqual([l["Mois"] for l in e["Lignes"]], [D(9), D(9), D(9), D(9), D("5.33")])
        self.assertEqual([l["PrimeSantePeriode"] for l in e["Lignes"]], [D("368544.75"), D(494106), D("368544.75"), D("368544.75"), D("241429.46")])
        self.assertEqual(e["Totaux"]["Depenses"], D(1123212))
        # S/P du contrat 61 % : réduction de 10 %, taux à titre commercial de chaque famille
        self.assertEqual(round(e["Totaux"]["SP"], 4), D("0.6101"))
        self.assertEqual((e["Totaux"]["TauxClause"], e["Totaux"]["Mesure"]), (D("-0.1"), None))
        self.assertEqual([l["TauxClause"] for l in e["Lignes"]], [D(0), D("0.35"), D(0), D("0.15"), D("0.35")])
        self.assertEqual({l["TauxCommercial"] for l in e["Lignes"]}, {D("-0.1")})
        yeboua = e["Lignes"][1]
        self.assertEqual((yeboua["Montant"], yeboua["PrimeSuivante"], yeboua["PrimeSanteSuivante"], yeboua["TotalSuivant"]),
                         (D("-65880.80"), D("592927.20"), D(653321), D(703321)))
        self.assertEqual([l["Observations"] for l in e["Lignes"]],
                         [[], [TIERS_PAYANT], [], [TIERS_PAYANT], [TIERS_PAYANT, "Soins antérieurs à l'entrée dans la police : 99 999 F, hors S/P"]])
        self.assertEqual((e["Totaux"]["IA"], e["Totaux"]["RC"], e["Totaux"]["Alertes"], e["Totaux"]["Anterieures"]), (D(125000), D(125000), 3, D(99999)))
        self.assertEqual(non_rattachees(sans_etat), [{"Souscripteur": "INCONNUE SA", "Police": "1571", "Familles": 1, "Prestations": 1, "Depenses": D(5000)}])

    def test_taux_saisi_et_produits_decoches(self):
        etats, _sans_etat = societe_de_petrole()
        cle = etats[0]["Lignes"][1]["Cle"]
        e = appliquer(etats[0], TRANCHES, {cle: "0.15", etats[0]["Lignes"][0]["Cle"]: "x"})
        self.assertEqual((e["Lignes"][1]["TauxCommercial"], e["Lignes"][1]["PrimeSanteSuivante"]), (D("0.15"), D(831199)))
        self.assertEqual(e["Lignes"][0]["TauxCommercial"], D("-0.1"))
        polices = [police("P1", "AFN", dt.date(2026, 1, 1), 543556, 600000, 1, ia=False)]
        etats, _sans_etat = construire(polices, {1: [personne(1, 1, 1, "A", "KONE", "ALI")]}, {}, [], ARRETE)
        e = appliquer(etats[0], TRANCHES)
        l = e["Lignes"][0]
        self.assertEqual((l["SP"], l["TauxCommercial"], l["IA"], l["RC"], l["TotalSuivant"]), (D(0), D(0), D(0), D(25000), D(625000)))

    def test_particulier_aux_conditions_particulieres(self):
        etats, sans_etat = particulier()
        e = appliquer(etats[0], TRANCHES, regles=REGLES_DEFAUT)
        l = e["Lignes"][0]
        self.assertEqual((sans_etat, e["Nature"], len(e["Lignes"]), l["Code"], l["Beneficiaires"]), ([], PARTICULIER, 1, 31000001, 3))
        # Exercice civil (CP) : neuf mois du 1er janvier au 30 septembre, soins de février compris, aucun soin antérieur
        self.assertEqual((l["Prime"], l["Mois"], l["PrimeSantePeriode"], l["Depenses"], l["Anterieures"]),
                         (D(1408897), D(9), D("1056672.75"), D(1530000), D(0)))
        # Au-delà de 115 % : résiliation pour ordre (aucun taux), perte du tiers payant, plafond et quotas d'alerte du barème
        self.assertEqual(round(l["SP"], 4), D("1.4479"))
        self.assertEqual((l["TauxClause"], l["TauxCommercial"], e["Totaux"]["Mesure"][:11]), (D(0), D(0), "Résiliation"))
        self.assertEqual(l["Observations"], [TIERS_PAYANT, "Plafond annuel de 1 000 000 F atteint",
                                             "Quota d'alerte : 15 bons de prise en charge, YAO AMENAN",
                                             "Quota d'alerte : 210 000 F de pharmacie, KOUASSI JUNIOR"])
        self.assertEqual((l["PrimeSanteSuivante"], l["TotalSuivant"]), (D(1534569), D(1584569)))


class Export(SimpleTestCase):
    def test_feuille_societe_au_modele_oreole(self):
        etats, _sans_etat = societe_de_petrole()
        e = appliquer(etats[0], TRANCHES)
        ws = Workbook().worksheets[0]
        _feuille_societe(ws, e, ARRETE, TRANCHES)
        self.assertEqual(ws["A1"].value, "ETAT DETAILLE DES CONSOMMATIONS AU 30/09/2026 P/C SOCIETE DE PETROLE ET DERIVES")
        self.assertEqual([ws.cell(3, c).value for c in range(1, 25)],
                         ["N°", "ASSURES", "NBRE BENE", "OPTION", "PRIME DE BASE", "MAJORATION OU SURPRIME", "PRIME 2026", "PRIME SANTE",
                          "PRIME SANTE AU 30/09/2026", "DEPENSES AU 30/09/2026", "S/P AU 30/09/2026", "TAUX D'AJUSTEMENT PROVISOIRE A APPLIQUER",
                          "TAUX D'AJUSTEMENT PROVISOIRE APPLIQUER A TITRE COMMERCIAL", "MONTANT DE LA MAJORATION", "PRIME TOTALE SANTE",
                          "PRIME TOTALE DE LA PERIODE DU 01-01 AU 30/09/2026", "DEPENSES TOTALES DE LA PERIODE DU 01-01 AU 30/09/2026", "S/P",
                          "PRIME 2027", "PRIME MINENE SANTE TTC 2027", "PRIME INDIVIDUELLE ACCIDENTS", "PRIME RC CHEF DE FAMILLE", "PRIME MINENE 2027",
                          "OBSERVATIONS"])
        self.assertEqual([ws[f"{c}5"].value for c in ("B", "C", "D", "E", "G", "H", "I", "J", "K", "M", "N", "S", "T", "U", "V", "W", "X")],
                         ["YEBOUA IBRAGO AMAN ELODIE", 2, "FAMILLE PLUS", 728741, "=E5+F5", "=G5", "=H5/12*9", 538752, "=IF(I5>0,J5/I5,0)", -0.1,
                          "=G5*M5", "=G5+N5", "=ROUND((ROUND(S5,0)+12000)*1.08,0)", 25000, 25000, "=SUM(T5:V5)", TIERS_PAYANT])
        self.assertEqual(ws["L5"].value, formule_clause("K5", TRANCHES))
        self.assertEqual(ws["I8"].value, "=H8/12*5.33")
        self.assertEqual([ws[f"{c}9"].value for c in ("A", "C", "G", "K", "S", "W")],
                         ["TOTAL", "=SUM(C4:C8)", "=SUM(G4:G8)", "=IF(I9>0,J9/I9,0)", "=SUM(S4:S8)", "=SUM(W4:W8)"])
        self.assertEqual(ws["L9"].value, formule_clause("K9", TRANCHES))
        fusions = {str(m) for m in ws.merged_cells.ranges}
        self.assertTrue({"A1:X1", "O4:O8", "P4:P8", "Q4:Q8", "R4:R8", "A9:B9"} <= fusions)

    def test_feuille_particulier(self):
        etats, _sans_etat = particulier()
        e = appliquer(etats[0], TRANCHES)
        ws = Workbook().worksheets[0]
        _feuille_particulier(ws, e, ARRETE, TRANCHES)
        self.assertEqual(ws["A1"].value, "ETAT DETAILLE DES CONSOMMATIONS AU 30/09/2026 / KOUASSI ALAIN")
        self.assertEqual([ws.cell(3, c).value for c in range(1, 19)],
                         ["N°", "ASSURES", "NBRE BENE", "OPTION", "PRIME 2026", "PRIME SANTE", "PRIME SANTE AU 30/09/2026", "DEPENSES AU 30/09/2026",
                          "S/P AU 30/09/2026", "TAUX D'AJUSTEMENT PROVISOIRE A APPLIQUER", "TAUX D'AJUSTEMENT PROVISOIRE APPLIQUER A TITRE COMMERCIAL",
                          "MONTANT DE LA MAJORATION", "PRIME  2027", "PRIME MINENE SANTE TTC 2027", "PRIME INDIVIDUELLE ACCIDENTS",
                          "PRIME RC CHEF DE FAMILLE", "PRIME MINENE 2027", "OBSERVATIONS"])
        self.assertEqual([ws[f"{c}4"].value for c in "BCDEFGHIJKLMNQ"],
                         ["KOUASSI ALAIN", 3, "FAMILLE", 1408897, "=E4", "=F4/12*9", 1530000, "=IF(G4>0,H4/G4,0)", formule_clause("I4", TRANCHES), 0,
                          "=E4*K4", "=E4+L4", "=ROUND((ROUND(M4,0)+12000)*1.08,0)", "=SUM(N4:P4)"])
        self.assertEqual(ws["R4"].value.split("\n")[:2], [TIERS_PAYANT, "Plafond annuel de 1 000 000 F atteint"])
        self.assertTrue(ws["R5"].value.startswith("Résiliation pour ordre"))

    def test_primes_lisibles_sans_recalcul(self):
        """Fichier téléchargé depuis le serveur, ouvert en mode protégé (aucun recalcul) : chaque formule porte son résultat."""
        classeur, resultats = Workbook(), Resultats()
        classeur.remove(classeur.worksheets[0])
        etats, _sans_etat = societe_de_petrole()
        e = appliquer(etats[0], TRANCHES)
        _feuille_societe(classeur.create_sheet("SPD"), e, ARRETE, TRANCHES, resultats)
        etats, _sans_etat = particulier()
        p = appliquer(etats[0], TRANCHES)
        _feuille_particulier(classeur.create_sheet("KA"), p, ARRETE, TRANCHES, resultats)
        formules, valeurs = relire_sans_recalcul(classeur, resultats)
        self.assertEqual(formules_sans_resultat(formules, valeurs), [])
        v = valeurs["SPD"]
        self.assertEqual([v[f"{c}5"].value for c in "GILSTW"], [658808, 494106, "35%", 592927.2, 653321, 703321])
        self.assertEqual([v[f"{c}9"].value for c in "GLW"], [2676543, "-10%", e["Totaux"]["TotalSuivant"]])
        self.assertAlmostEqual(v["K9"].value, float(e["Totaux"]["SP"]))
        k = valeurs["KA"]
        self.assertEqual([k[f"{c}4"].value for c in "FJNQ"], [1408897, "RESILIATION", 1534569, 1584569])

    def test_nom_du_fichier(self):
        etats, _sans_etat = societe_de_petrole()
        particuliers, _sans_etat = particulier()
        self.assertEqual(nom_fichier(ARRETE, etats), "STATISTIQUES MINENE SANTE AU 30-09-2026 SOCIETE DE PETROLE ET DERIVES.xlsx")
        self.assertEqual(nom_fichier(ARRETE, etats * 2), "STATISTIQUES MINENE SANTE AU 30-09-2026 ENTREPRISES.xlsx")
        self.assertEqual(nom_fichier(ARRETE, etats + particuliers), "STATISTIQUES MINENE SANTE AU 30-09-2026.xlsx")
