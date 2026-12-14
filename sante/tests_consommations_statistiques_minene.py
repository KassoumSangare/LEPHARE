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
    CLAUSE_DEFAUT, ENTREPRISE, PARTICULIER, REGLES_DEFAUT, _feuille, appliquer, arrete_par_defaut, construire, entree_famille, lire_clause,
    formule_clause, identites_famille, meme_personne, mois_suivant, nom_fichier, non_rattachees, releves_apres, repartir, repartir_emissions,
    seuil_majoration, taux_de,
    taux_provisoire, tranche_clause,
)
from .excel_resultats import Resultats
from .tests_consommations_statistiques import formules_sans_resultat, relire_sans_recalcul

ARRETE = dt.date(2026, 9, 30)
D = Decimal
# Clause par défaut (clause_en_vigueur sans réglage)
TRANCHES = lire_clause(CLAUSE_DEFAUT)
# Clause d'origine de la CP, avant le 2026-12-11 (« à 50 % » et réduction de 51 % à 65 %) : un réglage resté ainsi se lit toujours
CLAUSE_2026_10 = "\n".join(["à 50 % | Perte du bénéfice du tiers payant", "de 51% à 65% | Réduction de 10%", *CLAUSE_DEFAUT.splitlines()[1:]])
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

    def test_tranches_de_la_clause(self):
        # Clause du 2026-12-11 : réduction de 10 % de 0 % à 65 %, aucune perte du tiers payant à un seuil de S/P
        self.assertEqual([(t["Min"], t["Max"]) for t in TRANCHES],
                         [(0, 65), (66, 70), (71, 80), (81, 90), (91, 100), (101, 110), (111, 115), (116, None)])
        self.assertEqual(tranche_clause(D("0.5462"), TRANCHES)["Taux"], D("-0.1"))
        self.assertEqual(tranche_clause(D("0.5095"), TRANCHES)["Taux"], D("-0.1"))
        self.assertEqual(tranche_clause(D("0.504"), TRANCHES)["Taux"], D("-0.1"))
        self.assertEqual(tranche_clause(D("0.30"), TRANCHES)["Taux"], D("-0.1"))
        self.assertEqual(tranche_clause(D("0"), TRANCHES)["Taux"], D("-0.1"))
        # Ancien réglage : la ligne « à 50 % » (perte du tiers payant, règle retirée) n'est pas une tranche ; rien sous 51 %
        ancienne = lire_clause(CLAUSE_2026_10)
        self.assertEqual([(t["Min"], t["Max"]) for t in ancienne[:2]], [(51, 65), (66, 70)])
        self.assertIsNone(tranche_clause(D("0.504"), ancienne))
        self.assertEqual(tranche_clause(D("0.656"), TRANCHES)["Taux"], D(0))
        self.assertEqual(tranche_clause(D("0.7049"), TRANCHES)["Taux"], D(0))
        self.assertEqual(tranche_clause(D("0.705"), TRANCHES)["Taux"], D("0.15"))
        self.assertEqual(tranche_clause(D("1.15"), TRANCHES)["Taux"], D("0.45"))
        self.assertTrue(tranche_clause(D("1.156"), TRANCHES)["Libelle"].startswith("Résiliation"))
        self.assertIsNone(tranche_clause(None, TRANCHES))
        self.assertEqual(lire_clause("moins de 40 % | Réduction de 20%\njusqu'à 60 % | Aucune modification")[0:2],
                         [{"Min": None, "Max": 39, "Taux": D("-0.2"), "Libelle": "Réduction de 20%"},
                          {"Min": None, "Max": 60, "Taux": D(0), "Libelle": "Aucune modification"}])

    def test_seuil_de_majoration(self):
        # « À surveiller » du suivi des consommations : S/P dès lequel la clause majore la prime (de 71 à 80 % : 15 %)
        self.assertEqual(seuil_majoration(TRANCHES), D("0.71"))
        self.assertEqual(seuil_majoration(lire_clause("de 0 % à 100 % | Aucune modification")), D(1))

    def test_formule_excel_de_la_clause(self):
        # Colonne L du classeur retenu (Société de Pétrole) : formule de la clause en vigueur, résultat en fraction (format 0 %)
        r = "ROUND(K4*100,0)"
        self.assertEqual(formule_clause("K4", TRANCHES),
                         f'=IF({r}<=65,-0.1,IF({r}<=70,0,IF({r}<=80,0.15,IF({r}<=90,0.2,IF({r}<=100,0.3,IF({r}<=110,0.35,'
                         f'IF({r}<=115,0.45,"RESILIATION")))))))')
        # Ancienne clause (de 51 % à 65 %) : rien en dessous ; tranches discontinues : aucun ajustement entre deux tranches
        self.assertTrue(formule_clause("K4", lire_clause(CLAUSE_2026_10)).startswith(f"=IF({r}<51,0,IF({r}<=65,-0.1,"))
        trous = lire_clause("de 60 % à 70 % | 10% de majoration\nde 80 % à 90 % | 20% de majoration")
        self.assertEqual(formule_clause("A1", trous),
                         "=IF(ROUND(A1*100,0)<60,0,IF(ROUND(A1*100,0)<=70,0.1,IF(ROUND(A1*100,0)<80,0,IF(ROUND(A1*100,0)<=90,0.2,0))))")

    def test_taux_provisoire_du_classeur(self):
        # Résultat de la formule de la colonne L : taux de la tranche, RESILIATION pour la mesure sans taux
        self.assertEqual([taux_provisoire(tranche_clause(D(sp), TRANCHES)) for sp in ("0.2", "0.55", "0.68", "0.75", "1.2")],
                         [D("-0.1"), D("-0.1"), D(0), D("0.15"), "RESILIATION"])
        # Sous la première tranche (ancienne clause, de 51 % à 65 %) ou entre deux tranches : aucun ajustement
        self.assertEqual(taux_provisoire(tranche_clause(D("0.3"), lire_clause(CLAUSE_2026_10))), D(0))
        trous = lire_clause("de 60 % à 70 % | 10% de majoration\nde 80 % à 90 % | 20% de majoration")
        self.assertEqual([taux_provisoire(tranche_clause(D(sp), trous)) for sp in ("0.65", "0.75", "0.85", "0.95")], [D("0.1"), D(0), D("0.2"), D(0)])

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
        # Famille incorporée le 01/07/2026 : prime de l'exercice sans prorata, neuf mois comme les autres (classeurs finals d'OREOLE) ; ses
        # soins d'avant son entrée restent hors S/P
        self.assertEqual((marc["Debut"], marc["Mois"], marc["Depenses"], marc["Anterieures"]), (dt.date(2026, 1, 1), D(9), D(30000), D(80000)))
        # S/P de chaque famille : 810 000 / 450 000 = 180 % (résiliation) et 30 000 / 450 000 = 6,7 % (réduction de 10 %)
        self.assertEqual((alain["Prime"], marc["Prime"]), (D(600000), D(600000)))
        self.assertEqual([round(l["SP"], 4) for l in (alain, marc)], [D("1.8000"), D("0.0667")])
        self.assertEqual([taux_provisoire(l["Tranche"]) for l in (alain, marc)], ["RESILIATION", D("-0.1")])
        # S/P du contrat : 840 000 / 900 000 = 93 %
        self.assertEqual(round(e["Totaux"]["SP"], 4), D("0.9333"))
        self.assertIsNone(e["Totaux"]["Mesure"])


class PrimeDesFamilles(SimpleTestCase):
    """Une prime ne s'écarte de la base de la formule que par les surprimes de la CP et par la clause d'ajustement (réduction de 10 % jusqu'à
    65 % de S/P, majoration à partir de 71 %)."""

    def test_affaire_nouvelle_au_bareme_malgre_la_prime_emise(self):
        # Prime émise de 8 067 088 F pour 2 087 630 F au barème : aucune majoration reportée sur les familles à faible S/P, réduction de
        # 10 % de la clause (S/P jusqu'à 65 %)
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
                         (D("-0.1"), D(-72874), D(655867), D(721296)))
        self.assertEqual(e["Polices"][0]["PrimeNette"], D(8067088))
        # L'écart entre la prime émise et les familles est signalé avec la police : surprime ou tarif absent du contrat
        self.assertEqual((e["Polices"][0]["PrimeFamilles"], e["Polices"][0]["EcartEmission"]), (D(1806630), D(6260458)))

    def test_renouvellement_garde_l_ajustement_de_l_annee_precedente(self):
        etats, _sans_etat = societe_de_petrole()
        e = appliquer(etats[0], TRANCHES)
        self.assertEqual([l["Prime"] for l in e["Lignes"][:4]], [D(491393), D(658808), D(491393), D(491393)])


class PrimesDesAvenants(SimpleTestCase):
    """Société de Pétrole et Dérivés (2026-12-14) : renouvellement de quatre familles FAMILLE à -10 % (4 x 489 200,40 F), puis avenant de
    176 185 F pour la seule famille passée en FAMILLE PLUS. Comme le classeur d'OREOLE, les trois autres restent à 489 200 F."""

    def familles(self, *formules):
        return [{"IdAdherent": i, "PrimeBase": PRIMES[f], "Pathologie": D(0), "SurprimeAge": D(0), "PrimeCalculee": PRIMES[f],
                 "_identites": {(f"PERSONNE {i}", dt.date(1980, 1, i))}} for i, f in enumerate(formules, 1)]

    def emission(self, prime, *formules, debut=1):
        return {"PrimeNette": D(str(prime)), "Familles": [{"Identites": {(f"PERSONNE {i}", dt.date(1980, 1, i))}, "PrimeBase": PRIMES[f]}
                                                          for i, f in enumerate(formules, debut)]}

    def test_changement_de_formule(self):
        familles = self.familles("FAMILLE", "FAMILLE", "FAMILLE", "FAMILLE PLUS")
        self.assertTrue(repartir_emissions(familles, [self.emission("1956801.6", *["FAMILLE"] * 4),
                                                      self.emission(176185, "FAMILLE", "FAMILLE", "FAMILLE", "FAMILLE PLUS")]))
        self.assertEqual([f["Prime"] for f in familles], [D(489200), D(489200), D(489200), D(665387)])
        # Rien ne se perd : la somme reste la prime nette émise, 2 132 986,60 F
        self.assertEqual(sum(f["Prime"] for f in familles), D(2132987))

    def test_famille_incorporee_par_un_avenant_qui_ne_porte_qu_elle(self):
        familles = self.familles("FAMILLE", "FAMILLE", "SOLO")
        self.assertTrue(repartir_emissions(familles, [self.emission(1087112, "FAMILLE", "FAMILLE"), self.emission(349148, "SOLO", debut=3)]))
        self.assertEqual([f["Prime"] for f in familles], [D(543556), D(543556), D(349148)])

    def test_repartition_d_ensemble_sinon(self):
        # Sans avenant, ou famille renouvelée qui n'est plus au contrat : répartition d'ensemble de la prime émise (repartir)
        familles = self.familles("FAMILLE", "FAMILLE")
        self.assertFalse(repartir_emissions(familles, [self.emission(1087112, "FAMILLE", "FAMILLE")]))
        self.assertFalse(repartir_emissions(familles, [self.emission(1630668, *["FAMILLE"] * 3), self.emission(-543556, "FAMILLE", "FAMILLE")]))
        self.assertFalse(any("Prime" in f for f in familles))

    def test_meme_famille_d_un_devis_a_l_autre(self):
        # L'identifiant de l'adhérent change à chaque devis : le nom et la date de naissance retrouvent la famille
        avant, apres = personne(1, 637, 1, "A", "KONÉ", "Ali"), personne(2, 1290, 9, "A", "KONE", "ALI")
        self.assertEqual(identites_famille([avant]), identites_famille([apres]))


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
        # Affaire nouvelle du 03/02/2026 : neuf mois de l'exercice à l'arrêté du 30/09, comme le classeur final SOAC (« =G/12*10 » au 31/10)
        self.assertEqual(e["Lignes"][0]["Mois"], D(9))
        appliquer(e, TRANCHES)
        self.assertEqual(e["Lignes"][3]["Observations"], ["Absente du contrat"])
        self.assertEqual(e["Totaux"]["Depenses"], D(559039))

    def test_famille_reconnue_avant_le_matricule_du_contrat(self):
        # Matricule de la famille 1 posé par erreur sur la famille 2, et nom du relevé sans rapport : la reconnaissance des assurés l'emporte
        souscripteur = "ENTREPRISE ESSAI"
        polices = [police("P9", "AFN", dt.date(2026, 1, 1), 1087112, 1200000, 60000, client=souscripteur, idclient=6000)]
        familles = {60000: [personne(60000, 71, 1, "A", "KONE", "ALI"), personne(60000, 72, 2, "A", "TRAORE", "ISSA", matricule="6000000101")]}
        prestations = [prestation(60000001, 100000, souscripteur=souscripteur, assure="FOFANA AWA"),
                       prestation(60000002, 40000, souscripteur=souscripteur, assure="TRAORE ISSA")]
        etats, sans_etat = construire(polices, familles, {}, prestations, ARRETE, {60000001: 71})
        self.assertEqual(sans_etat, [])
        self.assertEqual([(l["Nom"], l["Code"], l["Depenses"]) for l in etats[0]["Lignes"]], [("KONE", 60000001, D(100000)), ("TRAORE", 60000002, D(40000))])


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
        # 248V, affaire nouvelle du 21/04 : neuf mois de l'exercice comme les autres (classeur final d'OREOLE : « =G/12*10 » au 31/10)
        self.assertEqual([l["Mois"] for l in e["Lignes"]], [D(9), D(9), D(9), D(9), D(9)])
        self.assertEqual([l["PrimeSantePeriode"] for l in e["Lignes"]], [D("368544.75"), D(494106), D("368544.75"), D("368544.75"), D(407667)])
        self.assertEqual(e["Totaux"]["Depenses"], D(1123212))
        # S/P du contrat 56 % (-10 %), mais chaque famille est ajustée selon son propre S/P (demande du 2026-12-11)
        self.assertEqual(round(e["Totaux"]["SP"], 4), D("0.5595"))
        self.assertEqual((e["Totaux"]["TauxClause"], e["Totaux"]["Mesure"]), (D("-0.1"), None))
        self.assertEqual([round(l["SP"], 3) for l in e["Lignes"]], [D("0.073"), D("1.090"), D("0.104"), D("0.721"), D("0.621")])
        self.assertEqual([l["TauxClause"] for l in e["Lignes"]], [D("-0.1"), D("0.35"), D("-0.1"), D("0.15"), D("-0.1")])
        self.assertEqual([l["TauxCommercial"] for l in e["Lignes"]], [l["TauxClause"] for l in e["Lignes"]])
        self.assertEqual({l["TauxSaisi"] for l in e["Lignes"]}, {None})
        # Famille à 109 % de S/P : +35 % sur sa prime HT de 658 808
        yeboua = e["Lignes"][1]
        self.assertEqual(round(yeboua["SP"], 4), D("1.0904"))
        self.assertEqual((yeboua["Montant"], yeboua["PrimeSuivante"], yeboua["PrimeSanteSuivante"], yeboua["TotalSuivant"]),
                         (D(230583), D(889391), D(973502), D(1023502)))
        self.assertEqual([l["Observations"] for l in e["Lignes"]],
                         [[], [], [], [], ["Soins antérieurs à l'entrée dans la police : 99 999 F, hors S/P"]])
        self.assertEqual((e["Totaux"]["IA"], e["Totaux"]["RC"], e["Totaux"]["Alertes"], e["Totaux"]["Anterieures"]), (D(125000), D(125000), 0, D(99999)))
        # Ancien réglage avec la ligne « à 50 % » : aucune perte du tiers payant signalée
        etats, _sans_etat = societe_de_petrole()
        ancien = appliquer(etats[0], lire_clause(CLAUSE_2026_10))
        self.assertFalse(any("TIERS PAYANT" in n.upper() for l in ancien["Lignes"] for n in l["Observations"]))
        self.assertEqual(non_rattachees(sans_etat), [{"Souscripteur": "INCONNUE SA", "Police": "1571", "Familles": 1, "Prestations": 1, "Depenses": D(5000)}])

    def test_taux_saisi_et_produits_decoches(self):
        etats, _sans_etat = societe_de_petrole()
        cle = etats[0]["Lignes"][1]["Cle"]
        e = appliquer(etats[0], TRANCHES, {cle: "0.15", etats[0]["Lignes"][0]["Cle"]: "x"})
        self.assertEqual((e["Lignes"][1]["TauxSaisi"], e["Lignes"][1]["TauxCommercial"], e["Lignes"][1]["PrimeSanteSuivante"]),
                         (D("0.15"), D("0.15"), D(831199)))
        # Taux illisible : celui de la tranche de la famille
        self.assertEqual((e["Lignes"][0]["TauxSaisi"], e["Lignes"][0]["TauxCommercial"]), (None, D("-0.1")))
        polices = [police("P1", "AFN", dt.date(2026, 1, 1), 543556, 600000, 1, ia=False)]
        etats, _sans_etat = construire(polices, {1: [personne(1, 1, 1, "A", "KONE", "ALI")]}, {}, [], ARRETE)
        e = appliquer(etats[0], TRANCHES)
        l = e["Lignes"][0]
        # S/P nul : réduction de 10 % (clause de 0 % à 65 %)
        self.assertEqual((l["SP"], l["TauxCommercial"], l["IA"], l["RC"], l["TotalSuivant"]), (D(0), D("-0.1"), D(0), D(25000), D(566296)))

    def test_particulier_aux_conditions_particulieres(self):
        etats, sans_etat = particulier()
        e = appliquer(etats[0], TRANCHES, regles=REGLES_DEFAUT)
        l = e["Lignes"][0]
        self.assertEqual((sans_etat, e["Nature"], len(e["Lignes"]), l["Code"], l["Beneficiaires"]), ([], PARTICULIER, 1, 31000001, 3))
        # Exercice civil (CP) : neuf mois du 1er janvier au 30 septembre, soins de février compris, aucun soin antérieur
        self.assertEqual((l["Prime"], l["Mois"], l["PrimeSantePeriode"], l["Depenses"], l["Anterieures"]),
                         (D(1408897), D(9), D("1056672.75"), D(1530000), D(0)))
        # Au-delà de 115 % : résiliation pour ordre (aucun taux), plafond et quotas d'alerte du barème
        self.assertEqual(round(l["SP"], 4), D("1.4479"))
        self.assertEqual((l["TauxClause"], l["TauxCommercial"], e["Totaux"]["Mesure"][:11]), (D(0), D(0), "Résiliation"))
        self.assertEqual(l["Observations"], ["Plafond annuel de 1 000 000 F atteint",
                                             "Quota d'alerte : 15 bons de prise en charge, YAO AMENAN",
                                             "Quota d'alerte : 210 000 F de pharmacie, KOUASSI JUNIOR"])
        self.assertEqual((l["PrimeSanteSuivante"], l["TotalSuivant"]), (D(1534569), D(1584569)))


class Export(SimpleTestCase):
    """Modèle de sortie retenu (2026-12-11) : classeur d'OREOLE « STATISTIQUES MINENE SANTE AU 31-10-2026 SOCIETE DE PETROLE ET
    DERIVES »."""
    ENTETES = ["N°", "ASSURES", "NBRE BENE", "OPTION", "PRIME DE BASE", "AJUSTEMENT OU SURPRIME", "PRIME HT SANTE 2026", "PRIME TTC SANTE 2026",
               "PRIME SANTE AU 30/09/2026", "DEPENSES AU 30/09/2026", "S/P AU 30/09/2026", "TAUX D'AJUSTEMENT PROVISOIRE A APPLIQUER",
               "TAUX D'AJUSTEMENT PROVISOIRE APPLIQUER A TITRE COMMERCIAL", "MONTANT DE LA MAJORATION / REDUCTION", "PRIME HT SANTE 2027",
               "PRIME SANTE TTC 2027"]

    def test_feuille_societe_au_modele_retenu(self):
        etats, _sans_etat = societe_de_petrole()
        e = appliquer(etats[0], TRANCHES)
        ws = Workbook().worksheets[0]
        _feuille(ws, e, ARRETE, TRANCHES)
        self.assertEqual(ws["A1"].value, "ETAT DETAILLE DES CONSOMMATIONS AU 30/09/2026 P/C SOCIETE DE PETROLE ET DERIVES")
        self.assertEqual([ws.cell(3, c).value for c in range(1, 17)], self.ENTETES)
        self.assertEqual(ws.max_column, 16)
        # Formule de la clause sur le S/P de la famille (L), taux commercial à 0 % sans saisie (M), majoration sur la prime HT au taux de L
        self.assertEqual([ws[f"{c}5"].value for c in "BCDEFGHIJKMNOP"],
                         ["YEBOUA IBRAGO AMAN ELODIE", 2, "FAMILLE PLUS", 728741, -69933, "=E5+F5", "=ROUND((ROUND(G5,0)+12000)*1.08,0)", "=G5/12*9",
                          538752, "=IF(I5>0,J5/I5,0)", 0, "=ROUND(G5*L5,0)", "=G5+N5", "=ROUND((ROUND(O5,0)+12000)*1.08,0)"])
        self.assertEqual([ws[f"L{r}"].value for r in range(4, 9)], [formule_clause(f"K{r}", TRANCHES) for r in range(4, 9)])
        self.assertEqual((ws["L5"].number_format, ws["M5"].number_format, ws["N5"].number_format), ("0%", "0%", "#,##0"))
        self.assertEqual(ws["I8"].value, "=G8/12*9")
        self.assertEqual([ws[f"{c}9"].value for c in "ACEGKLMNP"],
                         ["TOTAL", "=SUM(C4:C8)", "=SUM(E4:E8)", "=SUM(G4:G8)", "=IF(I9>0,J9/I9,0)", None, None, "=SUM(N4:N8)", "=SUM(P4:P8)"])
        self.assertEqual({str(m) for m in ws.merged_cells.ranges}, {"A1:P1", "A9:B9"})
        self.assertEqual([ws.row_dimensions[r].height for r in (1, 3, 4, 9)], [30, 107.25, 51, 55.5])
        self.assertEqual([ws.column_dimensions[c].width for c in "ABEFGHIJKLMNOP"], [6, 36, 14, 13, 13, 13, 15, 13, 11, 15, 17, 15, 14, 15])
        self.assertEqual([ws.cell(3, c).fill.fgColor.rgb[-6:] for c in (1, 10, 11, 12, 13, 14, 15, 16)],
                         ["F2F2F2", "F8CBAD", "C5E0B4", "FFFF00", "DDEBF7", "F2F2F2", "E2EFDA", "E2EFDA"])

    def test_taux_commercial_saisi(self):
        etats, _sans_etat = societe_de_petrole()
        e = appliquer(etats[0], TRANCHES, {etats[0]["Lignes"][1]["Cle"]: "0.15"})
        ws = Workbook().worksheets[0]
        _feuille(ws, e, ARRETE, TRANCHES)
        self.assertEqual([ws[f"{c}5"].value for c in "MN"], [0.15, "=ROUND(G5*M5,0)"])
        self.assertEqual([ws[f"{c}4"].value for c in "MN"], [0, "=ROUND(G4*L4,0)"])

    def test_feuille_particulier(self):
        etats, _sans_etat = particulier()
        e = appliquer(etats[0], TRANCHES)
        ws = Workbook().worksheets[0]
        _feuille(ws, e, ARRETE, TRANCHES)
        self.assertEqual(ws["A1"].value, "ETAT DETAILLE DES CONSOMMATIONS AU 30/09/2026 / KOUASSI ALAIN")
        self.assertEqual([ws.cell(3, c).value for c in range(1, 17)], self.ENTETES)
        # Au-delà de 115 % : RESILIATION, aucune majoration (taux commercial à 0 %)
        self.assertEqual([ws[f"{c}4"].value for c in "BCDEFGHIJKLMNOP"],
                         ["KOUASSI ALAIN", 3, "FAMILLE", 543556, 865341, "=E4+F4", "=ROUND((ROUND(G4,0)+12000)*1.08,0)", "=G4/12*9", 1530000,
                          "=IF(I4>0,J4/I4,0)", formule_clause("K4", TRANCHES), 0, "=ROUND(G4*M4,0)", "=G4+N4", "=ROUND((ROUND(O4,0)+12000)*1.08,0)"])
        self.assertEqual([ws[f"{c}5"].value for c in "AGP"], ["TOTAL", "=SUM(G4:G4)", "=SUM(P4:P4)"])

    def test_primes_lisibles_sans_recalcul(self):
        """Fichier téléchargé depuis le serveur, ouvert en mode protégé (aucun recalcul) : chaque formule porte son résultat."""
        classeur, resultats = Workbook(), Resultats()
        classeur.remove(classeur.worksheets[0])
        etats, _sans_etat = societe_de_petrole()
        e = appliquer(etats[0], TRANCHES)
        _feuille(classeur.create_sheet("SPD"), e, ARRETE, TRANCHES, resultats)
        etats, _sans_etat = particulier()
        p = appliquer(etats[0], TRANCHES)
        _feuille(classeur.create_sheet("KA"), p, ARRETE, TRANCHES, resultats)
        formules, valeurs = relire_sans_recalcul(classeur, resultats)
        self.assertEqual(formules_sans_resultat(formules, valeurs), [])
        v = valeurs["SPD"]
        # H : prime TTC santé de l'année, (658 808 + 12 000) x 1,08 ; N = 658 808 x 35 %
        self.assertEqual([v[f"{c}5"].value for c in "GHINOP"], [658808, 724473, 494106, 230583, 889391, 973502])
        # Résultats de la formule de la clause : taux de la tranche de chaque famille
        self.assertEqual([v[f"L{r}"].value for r in range(4, 9)], [-0.1, 0.35, -0.1, 0.15, -0.1])
        self.assertAlmostEqual(v["K5"].value, float(e["Lignes"][1]["SP"]))
        self.assertEqual([v[f"{c}9"].value for c in "GP"], [2676543, e["Totaux"]["PrimeSanteSuivante"]])
        self.assertAlmostEqual(v["N9"].value, float(e["Totaux"]["Montant"]), places=1)
        self.assertAlmostEqual(v["K9"].value, float(e["Totaux"]["SP"]))
        k = valeurs["KA"]
        self.assertEqual([k[f"{c}4"].value for c in "GHLNOP"], [1408897, 1534569, "RESILIATION", 0, 1408897, 1534569])

    def test_nom_du_fichier(self):
        etats, _sans_etat = societe_de_petrole()
        particuliers, _sans_etat = particulier()
        self.assertEqual(nom_fichier(ARRETE, etats), "STATISTIQUES MINENE SANTE AU 30-09-2026 SOCIETE DE PETROLE ET DERIVES.xlsx")
        self.assertEqual(nom_fichier(ARRETE, etats * 2), "STATISTIQUES MINENE SANTE AU 30-09-2026 ENTREPRISES.xlsx")
        self.assertEqual(nom_fichier(ARRETE, etats + particuliers), "STATISTIQUES MINENE SANTE AU 30-09-2026.xlsx")
