"""Consommations MINENE Santé : lecture des états personnalisés du gestionnaire et analyse (sante/consommations_minene.py)."""

import datetime as dt
import io
from decimal import Decimal as D

from django.test import SimpleTestCase
from openpyxl import Workbook

from .consommations import ErreurConsommation, _lire, lire_date
from .consommations_minene import _situation, analyser, etats_rattaches, polices_par_nom
from .consommations_statistiques_minene import appliquer, construire, rapprochement, seuil_majoration
from .tests_consommations_statistiques_minene import TRANCHES, personne as stat_personne, police as stat_police
from .rafas_lecture import mois_cloture

ENTETE = ["DateCloture", "Numero", "CodGar", "Garant", "Souscripteur", "idPolice", "Police", "codeCollege", "College", "MatriculeP", "Matric",
          "SouscP", "Patient", "Statut", "dateNaissance", "sexe", "MatriculeA", "Assure", "localitecentreExecutant", "centreExecutant",
          "LocalitecentrePrescripteur", "centrePrescripteur", "libelle", "NPrestations", "codeActe", "Actes", "Medecin", "dateConsultation",
          "DatedeSoins", "CodeTypeAffection", "TypeAffection", "codeAffection", "TypePrestation", "Reclamé", "tm", "MontantExclus",
          "depassement", "Remboursé", "partPatient"]


def ligne(numero, matricule, famille, reclame, rembourse, exclus=0, affection="CARDIO", type_="TP"):
    return ["01/2026", "104", "OREOLEMINENE", "NSIA ASSURANCES", "FAMILLE A", "907", "FAMILLE A", "1648", "COLLEGE A", matricule, "", "",
            "PATIENT", "C", "1971-01-06", "F", "09070001", "ASSURE A", "COCODY", "CENTRE X", "COCODY", "CENTRE X", famille, numero,
            "AC1", "ACTE", "MEDECIN", "2025-12-31", "2025-12-31", "02", affection, "22", type_, reclame, 30, exclus, 0, rembourse,
            reclame - rembourse - exclus]


def classeur(*lignes):
    wb = Workbook()
    ws = wb.active
    ws.title = "ETATS PERSONNALISES"
    ws.append(ENTETE)
    for l in lignes:
        ws.append(l)
    tampon = io.BytesIO()
    wb.save(tampon)
    return tampon.getvalue()


class LectureEtatsPersonnalisesTests(SimpleTestCase):
    def test_cloture_au_mois(self):
        self.assertEqual(lire_date("01/2026"), dt.date(2026, 1, 31))
        self.assertEqual(lire_date("12/2025"), dt.date(2025, 12, 31))
        self.assertEqual(lire_date("02/2024"), dt.date(2024, 2, 29))
        self.assertIsNone(lire_date("13/2026"))

    def test_cloture_avec_zero_en_tete(self):
        # Relevé MINENE d'octobre 2026 : DateCloture « 010/2026 »
        self.assertEqual(lire_date("010/2026"), dt.date(2026, 10, 31))
        self.assertEqual(lire_date("009/2026"), dt.date(2026, 9, 30))
        self.assertEqual(mois_cloture("010/2026"), dt.date(2026, 10, 1))
        octobre = ligne(3406808, 907000102, "PHARMACIE", 18675, 13073)
        octobre[0] = "010/2026"
        prestations, *_reste = _lire(classeur(octobre))
        self.assertEqual(prestations[3406808]["date_cloture"], dt.date(2026, 10, 31))

    def test_cloture_convertie_en_date_par_excel(self):
        fevrier = ligne(1, 907000102, "BIOLOGIE", 1000, 700)
        fevrier[0] = dt.datetime(2026, 2, 1)
        prestations, *_reste = _lire(classeur(fevrier))
        self.assertEqual(prestations[1]["date_cloture"], dt.date(2026, 2, 28))

    def test_cloture_illisible_refusee(self):
        illisible = ligne(1, 907000102, "BIOLOGIE", 1000, 700)
        illisible[0] = "1O/2026"
        total = [None] * len(ENTETE)
        total[0] = "TOTAL"
        with self.assertRaisesMessage(ErreurConsommation, "date de clôture illisible sur 1 prestation(s) (« 1O/2026 »)"):
            _lire(classeur(ligne(2, 907000102, "BIOLOGIE", 1000, 700), illisible, total))
        # Ligne TOTAL du relevé : écartée sans refus
        prestations, *_reste = _lire(classeur(ligne(2, 907000102, "BIOLOGIE", 1000, 700), total))
        self.assertEqual(list(prestations), [2])

    def test_prestations_lues_sous_les_noms_du_releve(self):
        prestations, effectif, feuilles, manquantes, _c, _p = _lire(classeur(
            ligne(2418653, "0907000102", "BIOLOGIE", 12425, 8697),
            ligne(2418654, "0907000102", "AUXILIAIRES MÉDICAUX", 10000, 6000, exclus=1000, affection="infectieux"),
        ))
        self.assertEqual(manquantes, [])
        self.assertEqual(feuilles[0]["Nature"], "PRESTATIONS")
        p = prestations[2418653]
        self.assertEqual(p["date_cloture"], dt.date(2026, 1, 31))
        self.assertEqual(p["garant"], "OREOLEMINENE")
        self.assertEqual((p["matricule_beneficiaire"], p["matricule_assure"], p["npol"]), (907000102, 9070001, 907))
        self.assertEqual((p["type"], p["type_affection"], p["sexe"], p["localite_centre"]), ("TP", "CARDIO", "F", "COCODY"))
        self.assertEqual((p["mt_reclame"], p["mt_rembourse"], p["ticket_moderateur"]), (D(12425), D(8697), D(30)))
        self.assertEqual(p["date_soins_retenue"], dt.date(2025, 12, 31))
        autre = prestations[2418654]
        self.assertEqual(autre["famille"], "AUXILIAIRES MEDICAUX")
        self.assertEqual(autre["type_affection"], "INFECTIEUX")
        self.assertEqual(autre["base_decomptee"], D(9000))


def prestation(numero, beneficiaire, assure, rembourse, mois=1, famille="BIOLOGIE", type_="TP", affection="CARDIO", statut="C", sexe="F",
               souscripteur=""):
    jour = dt.date(2026, mois, 10)
    return {"numero_prest": numero, "matricule_beneficiaire": beneficiaire, "matricule_assure": assure, "mt_reclame": D(rembourse) * D("1.4"),
            "mt_rembourse": D(rembourse), "exclusion": D(0), "depassement": D(0), "date_soins_retenue": jour, "date_cloture": jour + dt.timedelta(days=15),
            "famille": famille, "type": type_, "type_affection": affection, "statut": statut, "sexe": sexe, "date_naissance": dt.date(1980, 5, 1),
            "assure": f"ASSURE {assure}", "beneficiaire": "", "police": "POLICE MCI", "souscripteur": souscripteur, "npol": None,
            "centre_executant": "CENTRE", "localite_centre": "COCODY", "medecin": "MEDECIN", "acte": "ACTE", "code_acte": "AC1"}


ARRETE = dt.date(2026, 2, 28)


def contrats(prestations, effet_p3=dt.date(2026, 1, 1), matricule_p3="N/A", client_p3="AUTRE", seules=None):
    """États de la statistique MINENE à l'arrêté (construire puis appliquer, comme sinistralite) : P1 (SOAC, famille 10 de quatre
    personnes, FAMILLE, 600 000), P2 (SPD, famille 20, SOLO, 300 000), P3 (une famille SOLO, 300 000), en vigueur depuis le 1er janvier ;
    seules : polices retenues."""
    polices = [stat_police("P1", "AFN", dt.date(2026, 1, 1), 600000, 660000, 1, client="SOAC", idclient=1),
               stat_police("P2", "AFN", dt.date(2026, 1, 1), 300000, 330000, 2, client="SPD", idclient=2),
               stat_police("P3", "AFN", effet_p3, 300000, 330000, 3, client=client_p3, idclient=3)]
    polices = [p for p in polices if not seules or p["police"] in seules]
    familles = {1: [stat_personne(1, 1, i, lien, "ASSURE", "DIX", f"100{i}") for i, lien in ((1, "A"), (2, "C"), (3, "E"), (4, "E"))],
                2: [stat_personne(2, 2, 5, "A", "ASSURE", "VINGT", "2001", option="SOLO")],
                3: [stat_personne(3, 3, 6, "A", "ASSURE", "TRENTE", matricule_p3, option="SOLO")]}
    # Affaires nouvelles : prime de chaque famille à l'état des cotisations (barème), ici égal à la prime émise de sa police
    for iddevis, base in ((1, D(600000)), (2, D(300000)), (3, D(300000))):
        for personne in familles[iddevis]:
            personne["primebase"] = base
    etats, _sans_etat = construire(polices, familles, {}, prestations, ARRETE)
    for e in etats:
        appliquer(e, TRANCHES)
    return etats


class AnalyseMineneTests(SimpleTestCase):
    """Taux de l'analyse = S/P de la statistique (demande du 2026-12-09 : « revoir la cohérence du mode de calcul ») : prime nette émise
    de la police, mois couverts depuis l'entrée de la famille, dépenses de la période du contrat, seuil de la clause."""

    def setUp(self):
        self.prestations = [
            prestation(1, 101, 10, 300000, mois=1),
            prestation(2, 102, 10, 100000, mois=2, famille="CONSULTATION", affection="INFECTIEUX", statut="E", sexe="M"),
            prestation(3, 201, 20, 50000, mois=2, type_="RD"),
            prestation(4, 301, 30, 10000, mois=2),
        ]
        self.etats = contrats(self.prestations)

    def test_indicateurs_et_repartitions(self):
        r = analyser(self.prestations, self.etats)
        i = r["Indicateurs"]
        self.assertEqual((i["Prestations"], i["Beneficiaires"], i["Familles"]), (4, 4, 3))
        self.assertEqual(i["Rembourse"], 460000)
        self.assertEqual(r["Periode"]["NombreMois"], 2)
        # Primes nettes émises au prorata des deux mois couverts : (600 000 + 300 000 + 300 000) x 2 / 12 = 200 000 ; dépenses des
        # contrats 450 000 (la famille 30 n'a pas de contrat)
        self.assertEqual((i["FamillesPortefeuille"], i["PersonnesPortefeuille"], i["PrimesAnnuelles"]), (3, 6, 1200000))
        self.assertEqual((i["PrimesAcquises"], i["RembourseRattache"]), (200000, 450000))
        self.assertAlmostEqual(i["TauxConsommation"], 2.25)
        self.assertEqual({t["Code"]: t["Prestations"] for t in r["ParType"]}, {"TP": 3, "RD": 1})
        self.assertEqual(r["ParAffection"][0]["Libelle"], "CARDIO")
        self.assertEqual([m["Code"] for m in r["ParMois"]], ["2026-01", "2026-02"])

    def test_familles_au_taux_de_la_statistique(self):
        r = analyser(self.prestations, self.etats)
        familles = {f["Code"]: f for f in r["Familles"]}
        lignes = {l["Code"]: l for e in self.etats for l in e["Lignes"]}
        # Famille 10 : 400 000 dépensés pour 600 000 x 2 / 12 = 100 000 acquis, le S/P de sa ligne dans la statistique
        self.assertEqual((familles[10]["Formule"], familles[10]["PoliceLePhare"], familles[10]["PrimeAcquise"]), ("FAMILLE", "P1", 100000))
        self.assertAlmostEqual(familles[10]["Taux"], 4.0)
        self.assertAlmostEqual(familles[10]["Taux"], float(lignes[10]["SP"]))
        self.assertEqual((familles[10]["Situation"], familles[20]["Situation"], familles[30]["Situation"]), ("DEPASSEE", "DEPASSEE", "SANS_CONTRAT"))
        formules = {f["Formule"]: f for f in r["Formules"]}
        self.assertEqual((formules["SOLO"]["Familles"], formules["SOLO"]["Consommatrices"], formules["SOLO"]["PrimesAcquises"]), (2, 1, 100000))

    def test_membre_sans_matricule_rattache_par_sa_famille(self):
        # Le relevé désigne le membre 3002 de la famille 30 ; LE PHARE ne connaît que le membre 3001 de cette famille
        etats = contrats(self.prestations, matricule_p3="3001")
        r = analyser(self.prestations, etats)
        famille = next(f for f in r["Familles"] if f["Code"] == 30)
        self.assertEqual((famille["PoliceLePhare"], famille["Formule"], famille["DepensesContrat"]), ("P3", "SOLO", 10000))
        self.assertEqual(next(f for f in r["Formules"] if f["Formule"] == "SOLO")["Consommatrices"], 2)

    def test_soins_anterieurs_a_l_entree_hors_du_taux(self):
        # Famille 30 entrée le 1er février (P3) : ses soins de janvier relèvent de la période précédente, hors S/P, et sont rendus à part
        prestations = [*self.prestations, prestation(5, 3002, 30, 20000, mois=1)]
        etats = contrats(prestations, effet_p3=dt.date(2026, 2, 1), matricule_p3="3001")
        famille = next(f for f in analyser(prestations, etats)["Familles"] if f["Code"] == 30)
        # Deux mois de l'exercice (prime MINENE sans prorata, comptée depuis le 1er janvier) : 300 000 x 2/12 = 50 000 acquis, 10 000
        # dépensés depuis l'entrée
        self.assertEqual((famille["Rembourse"], famille["DepensesContrat"], famille["PrimeAcquise"]), (30000, 10000, 50000))
        self.assertAlmostEqual(famille["Taux"], 0.2)
        self.assertEqual(famille["Situation"], "NORMALE")
        p3 = next(e for e in etats if e["Polices"][0]["Police"] == "P3")
        self.assertEqual((p3["Totaux"]["Anterieures"], p3["Totaux"]["Alertes"]), (D(20000), 0))
        self.assertEqual(p3["Lignes"][0]["Observations"], ["Soins antérieurs à l'entrée dans la police : 20 000 F, hors S/P"])

    def test_seuil_de_la_clause(self):
        # « À surveiller » dès que la clause majore la prime (71 %, S/P arrondi à l'unité comme ses tranches), plus à 50 % (perte du tiers
        # payant, règle retirée le 2026-12-11)
        self.assertEqual([_situation(D(x)) for x in ("0.5", "0.7049", "0.705", "0.99", "1")],
                         ["NORMALE", "NORMALE", "A_SURVEILLER", "A_SURVEILLER", "DEPASSEE"])
        self.assertEqual(_situation(D("0.6"), D("0.8")), "NORMALE")
        self.assertEqual((_situation(None), _situation(None, contrat={"Code": 1})), ("SANS_CONTRAT", "NORMALE"))
        self.assertEqual(seuil_majoration(TRANCHES), D("0.71"))
        r = analyser(self.prestations, self.etats)
        self.assertTrue(any(c == "2 famille(s) à au moins 71 % de leur prime acquise : majoration de la clause d'ajustement." for c in r["Constats"]))

    def test_periode_affichee(self):
        r = analyser(self.prestations, self.etats, mois_couverts=12)
        self.assertEqual((r["Periode"]["NombreMois"], r["Indicateurs"]["PrimesAcquises"]), (12, 200000))

    def test_relevé_vide(self):
        r = analyser([], self.etats)
        self.assertEqual(r["Indicateurs"]["Prestations"], 0)
        self.assertEqual(r["Familles"], [])
        self.assertEqual(r["Entreprises"], [])

    def test_par_entreprise(self):
        # Familles 10 et 30 chez SOAC, famille 20 chez SPD (demande du 2026-11-20 : affichage par entreprise)
        prestations = [dict(p, souscripteur="SOAC", npol=2469) for p in self.prestations if p["matricule_assure"] != 20]
        prestations += [dict(p, souscripteur="SPD", npol=1571) for p in self.prestations if p["matricule_assure"] == 20]
        r = analyser(prestations, contrats(prestations))
        entreprises = {e["Libelle"]: e for e in r["Entreprises"]}
        self.assertEqual([e["Libelle"] for e in r["Entreprises"]], ["SOAC", "SPD"])
        soac, spd = entreprises["SOAC"], entreprises["SPD"]
        self.assertEqual((soac["Prestations"], soac["Familles"], soac["Rembourse"]), (3, 2, 410000))
        self.assertAlmostEqual(soac["Part"], 410000 / 460000)
        self.assertEqual((soac["PolicesGestionnaire"], soac["PolicesLePhare"]), (["2469"], ["P1"]))
        # S/P du souscripteur SOAC dans la statistique : 100 000 acquis (P1), 410 000 dépensés (famille 30 du gestionnaire, absente du
        # contrat, comprise)
        self.assertEqual((soac["PrimesAcquises"], soac["RembourseRattache"], soac["FamillesPortefeuille"]), (100000, 410000, 1))
        self.assertAlmostEqual(soac["Taux"], 4.1)
        self.assertEqual((soac["Situation"], soac["FamillesSurveillees"]), ("DEPASSEE", 1))
        self.assertEqual(soac["Serie"], [300000, 110000])
        self.assertEqual((soac["TiersPayant"], soac["RemboursementDirect"], soac["PremierPoste"]), (410000, 0, "BIOLOGIE"))
        self.assertEqual((spd["RemboursementDirect"], spd["PolicesLePhare"]), (50000, ["P2"]))
        self.assertEqual({f["Code"]: f["Entreprise"] for f in r["Familles"]}, {10: "SOAC", 20: "SPD", 30: "SOAC"})
        self.assertTrue(any(c.startswith("Première entreprise consommatrice : SOAC") for c in r["Constats"]))

    def test_entreprise_rattachee_par_le_nom_du_souscripteur(self):
        # Familles sans matricule du gestionnaire dans LE PHARE : l'entreprise se rattache au contrat souscrit à son nom
        nom = "SOAC ( SYSTEM OUEST AFRICAIN D'ACCREDITATION )"
        prestations = [dict(p, souscripteur=nom) for p in self.prestations]
        etats = contrats(prestations, client_p3="SOAC", seules=("P3",))
        r = analyser(prestations, etats)
        soac = r["Entreprises"][0]
        self.assertEqual((soac["PolicesLePhare"], soac["FamillesPortefeuille"], soac["PrimesAcquises"]), (["P3"], 1, 50000))
        self.assertAlmostEqual(soac["Taux"], 460000 / 50000)
        # Fiche de l'entreprise : ses contrats, retrouvés par le nom
        self.assertEqual([e["Nom"] for e in etats_rattaches([], etats, nom)], ["SOAC"])
        self.assertEqual(polices_par_nom("Société de Pétrole et Dérivés", {"X": "SOCIETE DE PETROLE ET DERIVES"}), {"X"})
        self.assertEqual(polices_par_nom("SOAC", {"X": "SOACI"}), set())

    def test_entreprise_par_defaut_nom_de_police(self):
        r = analyser(self.prestations, self.etats)
        self.assertEqual([e["Libelle"] for e in r["Entreprises"]], ["POLICE MCI"])


class RapprochementMineneTests(SimpleTestCase):
    def test_relevés_rapprochés_de_la_statistique(self):
        releves = [{"Mois": "2026-01", "Prestations": 2, "Depenses": D(320000)}, {"Mois": "2026-02", "Prestations": 3, "Depenses": D(160000)}]
        prestations = [prestation(1, 101, 10, 300000, mois=1), prestation(2, 102, 10, 100000, mois=2), prestation(3, 201, 20, 50000, mois=2),
                       prestation(5, 3002, 30, 20000, mois=1), prestation(6, 3002, 30, 10000, mois=2)]
        etats = contrats(prestations, effet_p3=dt.date(2026, 2, 1), matricule_p3="3001")
        r = rapprochement(releves, etats, [])
        self.assertEqual((r["Depenses"], r["Etats"], r["Anterieures"], r["SansContrat"], r["Ecart"]), (D(480000), D(460000), D(20000), D(0), D(0)))


class SeparationProgrammesTests(SimpleTestCase):
    """Oreole Santé et MINENE Santé : deux espaces séparés (demande du 2026-11-19)."""

    def test_conditions_sql(self):
        from .consommations import MINENE, OREOLE, programme_demande, sql_programme, sql_releve_programme

        self.assertEqual(sql_programme(MINENE), "p.garant = 'OREOLEMINENE'")
        self.assertEqual(sql_programme(OREOLE, "e.garant"), "COALESCE(e.garant, '') <> 'OREOLEMINENE'")
        self.assertIn("NOT", sql_releve_programme(OREOLE))
        self.assertEqual(programme_demande({"programme": "MINENE"}), MINENE)
        self.assertEqual(programme_demande({}), OREOLE)

    def test_fichier_refuse_hors_de_son_espace(self):
        from .consommations import MINENE, OREOLE, ErreurConsommation, verifier_programme

        minene = {1: {"garant": "OREOLEMINENE"}}
        oreole = {2: {"garant": "OREOLE CGA"}}
        verifier_programme(MINENE, minene, {}, {}, [])
        verifier_programme(OREOLE, oreole, {}, {}, [])
        verifier_programme(None, {**minene, **oreole}, {}, {}, [])
        with self.assertRaises(ErreurConsommation):
            verifier_programme(OREOLE, minene, {}, {}, [])
        with self.assertRaises(ErreurConsommation):
            verifier_programme(MINENE, oreole, {}, {}, [])
        with self.assertRaises(ErreurConsommation):
            verifier_programme(MINENE, minene, {}, {}, [{"entreprise": "X"}])
        with self.assertRaises(ErreurConsommation):
            verifier_programme(MINENE, {**minene, **oreole}, {}, {}, [])


class DroitAnomaliesMineneTests(SimpleTestCase):
    """Les anomalies MINENE (bénéficiaires, scores, niveaux) suivent le droit consommations.fraude, comme la fiche famille."""

    def _appel(self, droit):
        from unittest import mock

        from rest_framework.test import APIRequestFactory, force_authenticate

        from . import consommations_minene

        requete = APIRequestFactory().get("/api/consommations/minene/")
        force_authenticate(requete, user=mock.Mock(is_authenticated=True))
        resultat = {"Indicateurs": {"Prestations": 1}, "Anomalies": {"Signales": 1, "Beneficiaires": [{"Score": 20}]}}
        # Le garde central (droit consommations.view) est éprouvé ailleurs : seul le masquage propre à la vue est contrôlé ici
        with mock.patch("autorisations.garde.controler"), mock.patch.object(consommations_minene, "analyse", return_value=resultat), \
                mock.patch.object(consommations_minene, "a_le_droit", return_value=droit) as controle:
            reponse = consommations_minene.vue_minene(requete)
        controle.assert_called_once()
        self.assertEqual(controle.call_args.args[1], "consommations.fraude")
        return reponse.data

    def test_anomalies_masquees_sans_le_droit(self):
        donnees = self._appel(False)
        self.assertIsNone(donnees["Anomalies"])
        self.assertEqual(donnees["Indicateurs"]["Prestations"], 1)

    def test_anomalies_lues_avec_le_droit(self):
        self.assertEqual(self._appel(True)["Anomalies"]["Beneficiaires"], [{"Score": 20}])
