"""Branche RAFAS (demande du 2026-11-10) : lecture des fichiers du gestionnaire, analyse, contrôles et budget. Sans base de données.
Le moteur a été vérifié sur les fichiers réels contre l'étude « RAPPORT COMPLET EXAT FEVRIER-JUIN 2026 » (effectif 2 994, 1 228 consommants,
7 741 actes, 64 900 184 F, mouvements 2 762 / 2 890 / 232 / 128, comparatif 2025 : 43 242 265 F)."""

import datetime as dt
import io
from decimal import Decimal as D
from unittest import mock

from django.test import SimpleTestCase
from openpyxl import Workbook

from .rafas import (ENTIER_MAX, MOTIF_FACTURE, _bilan_suppression, _date_saisie, _entier, alertes_fonds, annoter_entites, appel_conseille, budget, budget_ajuste, code_college,
                    code_entite_facture, colleges_proposes, cotisations_existantes, entite_college, entite_connue, entite_de, familles_ajustees, fraction_restante, historique_fonds, liste_entites, montant_mouvement,
                    familles_couvertes, lire_montants_entites, montants_fonds, montants_par_entite, mois_entre, nom_police, numero_facture_appel, premier_numero_libre,
                    periode_proposee, regularisation_honoraires, repartition_effectif, selection_colleges)
from .rafas_analyse import Contexte, analyser, repartition_personnes, tranche
from .rafas_lecture import (ErreurRafas, categorie_depuis_college, categorie_lue, lire_classeur, mois_cloture, proposer_college, repartir_sinistres,
                            situation_depuis_nom, zone_depuis_college)
from .rafas_modeles import cotisation_convention


# Réglages de l'administration (lephare_parametre, demande du 2026-12-17) : valeurs d'origine du code, sans base de données
_REGLAGES = mock.patch("configuration_api.parametrage.valeur_parametre", side_effect=lambda cle, defaut=None: defaut)


def setUpModule():
    _REGLAGES.start()


def tearDownModule():
    _REGLAGES.stop()

ENTETE_SINISTRES = ["DateCloture", "Numero", "CodGar", "Garant", "Souscripteur", "idPolice", "Police", "codeCollege", "College", "MatriculeP", "Patient",
                    "Statut", "dateNaissance", "sexe", "MatriculeA", "Assure", "localitecentreExecutant", "centreExecutant", "LocalitecentrePrescripteur",
                    "centrePrescripteur", "libelle", "NPrestations", "codeActe", "Actes", "Medecin", "dateConsultation", "DatedeSoins", "TypeAffection",
                    "codeAffection", "TypePrestation", "Reclamé", "tm", "MontantExclus", "depassement", "Remboursé", "partPatient"]
COLLEGES = [{"code": "EXAT-CADRES", "libelle": "EXAT AGRICULTURE - CADRES", "categorie": "CADRES", "plafond_famille": 5000000, "bareme": []},
            {"code": "EXAT-AMO", "libelle": "EXAT AGRICULTURE - AM/O", "categorie": "AM/O", "plafond_famille": 100000,
             "bareme": [{"Controle": "OPTIQUE", "Plafond": 60000}]},
            {"code": "CSM-AMO", "libelle": "CLUB SAINT MICHEL - AM/O", "categorie": "AM/O", "plafond_famille": 2500000, "bareme": []}]


def classeur(lignes, titre="DEFINITIF JANVIER-SEPTEMBR 2026"):
    c = Workbook()
    f = c.active
    f.title = titre
    f.append(ENTETE_SINISTRES)
    for l in lignes:
        f.append(l)
    return c


def ligne(mois, numero, matricule=727000101, rembourse=8000, police=727, college=1436):
    return [mois, 98, "EXAT", "SOCIETE EXAT AGRICULTURE", "SOCIETE EXAT AGRICULTURE (COLLEGE AM/O)", police, "SOCIETE EXAT AGRICULTURE AM/O", college,
            "COLLEGE EXAT (AM/O-SAN PEDRO) - 80% CI FAMILL", matricule, "PATIENT", "A", dt.datetime(1980, 5, 1), "M", matricule // 100, "ASSURE",
            "SAN PEDRO", "PHARMACIE X", "SAN PEDRO", "CENTRE Y", "PHARMACIE", numero, "PH", "PHARMACIE USUELLE", "MEDECIN Z",
            dt.datetime(2026, 9, 3, 8, 15), dt.datetime(2026, 9, 3), "PARASITO", 22, "TP", 10000, 20, 0, 0, rembourse, 2000]


class LectureDesFichiers(SimpleTestCase):
    def test_cloture_et_ligne_total(self):
        self.assertEqual(mois_cloture("09/2026"), dt.date(2026, 9, 1))
        self.assertEqual(mois_cloture(dt.datetime(2026, 6, 1)), dt.date(2026, 6, 1))
        self.assertIsNone(mois_cloture("TOTAL"))

    def test_numero_au_format_date_et_total_ecarte(self):
        c = classeur([ligne("09/2026", 3318143), ligne("09/2026", 2979504, matricule=727000102), ["TOTAL"] + [None] * 33 + [16000, 4000]])
        f = c.active
        for rang in (2, 3):
            f.cell(rang, ENTETE_SINISTRES.index("NPrestations") + 1).number_format = "dd/mm/yyyy"  # comme dans les relevés d'EXAT
        tampon = io.BytesIO()
        c.save(tampon)
        lu = lire_classeur(tampon.getvalue(), "DETAIL SINISTRES.xlsx")
        feuille = lu["Sinistres"][0]
        self.assertEqual(feuille["Totaux"], 1)
        self.assertEqual([p["numero"] for p in feuille["Lignes"]], [3318143, 2979504])
        p = feuille["Lignes"][0]
        self.assertEqual((p["mois"], p["date_soins"], p["date_naissance"], p["rembourse"], p["matricule_adherent"]),
                         (dt.date(2026, 9, 1), dt.date(2026, 9, 3), dt.date(1980, 5, 1), 8000, 7270001))
        self.assertEqual(p["date_consultation"], dt.datetime(2026, 9, 3, 8, 15))

    def test_situation_depuis_le_nom(self):
        self.assertEqual(situation_depuis_nom("EFFECTIF AU 31-10-2026.xlsx"), dt.date(2026, 10, 31))
        self.assertEqual(situation_depuis_nom("EFFECTIF SEPTEMBRE 2026"), dt.date(2026, 9, 30))
        self.assertEqual(situation_depuis_nom("EFF JAN-AOUT 2025"), dt.date(2025, 8, 31))
        self.assertEqual(situation_depuis_nom("EFFECTI_EXAT", "BASES INDIVIDUELLES.xlsx"), None)

    def test_zone_categorie_et_college(self):
        self.assertEqual(zone_depuis_college("COLLEGE EXAT (AM/O-SAN PEDRO) - 80% CI FAMILL"), "SAN PEDRO")
        self.assertEqual(zone_depuis_college("COLLEGE EXAT (CADRES-KOT-TAABO) - 80% CI FAMI"), "KOT-TAABO")
        self.assertEqual(zone_depuis_college("COLLEGE EXAT (AM/O - ABIDJAN) - 80% CI FAMILL"), "ABIDJAN")
        self.assertEqual(zone_depuis_college("COLLEGE CLUB SAINT MICHEL - 80% FAMILLE"), "CLUB SAINT MICHEL")
        self.assertEqual(categorie_depuis_college("COLLEGE CLUB SAINT MICHEL - 80% CADRES FAMILL"), "CADRES")
        self.assertEqual(categorie_depuis_college("COLLEGE CLUB SAINT MICHEL - 80% FAMILLE", "CLUB SAINT MICHEL S/C EXAT AGRICULTURE"), "AM/O")
        self.assertEqual(proposer_college(COLLEGES, "CLUB SAINT MICHEL S/C EXAT AGRICULTURE", "COLLEGE CLUB SAINT MICHEL - 80% FAMILLE"), "CSM-AMO")
        self.assertEqual(proposer_college(COLLEGES, "SOCIETE EXAT AGRICULTURE CADRES", "COLLEGE EXAT (CADRES-ABIDJAN) - 80% CI FAMILL"), "EXAT-CADRES")
        self.assertEqual(proposer_college(COLLEGES, "SOCIETE EXAT AGRICULTURE AM/O", "EMPLOYES USINE MISSEHI SASSANDRA - AM-O 80% CI FAM"), "EXAT-AMO")
        # Cadres du CLUB sans collège CADRES du CLUB dans la convention : restent au CLUB, jamais chez EXAT AGRICULTURE
        self.assertEqual(proposer_college(COLLEGES, "CLUB SAINT MICHEL S/C EXAT AGRICULTURE", "COLLEGE CLUB SAINT MICHEL - 80% CADRES FAMILLE"), "CSM-AMO")
        self.assertEqual(proposer_college(COLLEGES + [{"code": "CSM-CADRES", "libelle": "CLUB SAINT MICHEL - CADRES", "categorie": "CADRES"}],
                                          "CLUB SAINT MICHEL S/C EXAT AGRICULTURE", "COLLEGE CLUB SAINT MICHEL - 80% CADRES FAMILLE"), "CSM-CADRES")
        # Collèges de la convention repris du fichier : le collège de même libellé
        repris = [{"code": "C1", "libelle": "COLLEGE EXAT (AM/O-SAN PEDRO) - 80% CI FAMILLE", "categorie": "AM/O"},
                  {"code": "C2", "libelle": "COLLEGE EXAT (AM/O-SASSANDRA) - 80% CI FAMILLE", "categorie": "AM/O"}]
        self.assertEqual(proposer_college(repris, "SOCIETE EXAT AGRICULTURE AM/O", "College Exat (AM/O-SASSANDRA) - 80% CI FAMILLE"), "C2")
        # Convention d'une seule société, collèges sans entité : la catégorie décide
        seule = [{"code": "AMO", "libelle": "AM/O", "categorie": "AM/O"}, {"code": "CAD", "libelle": "CADRES", "categorie": "CADRES"}]
        self.assertEqual(proposer_college(seule, "SOCIETE EXAT AGRICULTURE CADRES", "COLLEGE EXAT (CADRES-ABIDJAN) - 80% CI FAMILL"), "CAD")

    def test_feuilles_recopiees(self):
        """Relevé d'origine et feuille de travail qui le recopie : chaque mois et police n'est pris qu'une fois, dans la feuille la plus complète."""
        p = lambda m, police: {"mois": m, "idpolice": police, "police": ""}  # noqa: E731
        feuilles = [{"Feuille": "DEFINITIF", "Rang": 0, "Lignes": [p(dt.date(2026, 2, 1), 727)] * 3 + [p(dt.date(2026, 2, 1), 757)]},
                    {"Feuille": "DEPENSES_EXAT", "Rang": 1, "Lignes": [p(dt.date(2026, 2, 1), 727)] * 3},
                    {"Feuille": "BASE CONSOLIDEE", "Rang": 2, "Lignes": [p(dt.date(2025, 2, 1), 727)] * 2 + [p(dt.date(2026, 2, 1), 727)] * 2}]
        retenus = repartir_sinistres(feuilles)
        self.assertEqual(retenus["DEFINITIF"], {(dt.date(2026, 2, 1), 727), (dt.date(2026, 2, 1), 757)})
        self.assertEqual(retenus["BASE CONSOLIDEE"], {(dt.date(2025, 2, 1), 727)})
        self.assertNotIn("DEPENSES_EXAT", retenus)


def beneficiaire(matricule, lien="A", college=1436, naissance=dt.date(1985, 1, 1), sexe="M", nom=None, sortie=None):
    return {"matricule": matricule, "matricule_adherent": matricule // 100, "adherent": f"ADHERENT {matricule // 100}", "nom": nom or f"BENEF {matricule}",
            "date_naissance": naissance, "sexe": sexe, "lien": lien, "idpolice": 727, "police": "SOCIETE EXAT AGRICULTURE AM/O", "code_college": college,
            "college": "COLLEGE EXAT (AM/O-SAN PEDRO) - 80% CI FAMILL", "date_effet": dt.date(2026, 2, 1), "date_entree": dt.date(2024, 2, 1),
            "date_sortie": sortie, "motif_sortie": "", "etat": ""}


def prestation(matricule, mois, rembourse, famille="PHARMACIE", acte="PHARMACIE USUELLE", jour=None, statut="A", sexe="M", affection="PARASITO", reclame=None,
               medecin="DR A"):
    jour = jour or mois.replace(day=5)
    return {"mois": mois, "numero": None, "matricule": matricule, "matricule_adherent": matricule // 100, "patient": f"P{matricule}", "assure": "ASSURE",
            "statut": statut, "date_naissance": dt.date(1985, 1, 1), "sexe": sexe, "idpolice": 727, "police": "", "code_college": 1436, "college": "",
            "localite_executant": "SAN PEDRO", "centre_executant": "PHARMACIE X", "localite_prescripteur": "SAN PEDRO", "centre_prescripteur": "CENTRE Y",
            "famille": famille, "code_acte": "", "acte": acte, "medecin": medecin, "date_consultation": dt.datetime.combine(jour, dt.time(8)),
            "date_soins": jour, "affection": affection, "code_affection": 1, "type_prestation": "TP", "reclame": reclame if reclame is not None else rembourse,
            "tm": 20, "exclus": 0, "depassement": 0, "rembourse": rembourse, "part_patient": 0}


class Analyse(SimpleTestCase):
    def setUp(self):
        self.ctx = Contexte(COLLEGES, {1436: {"college": "EXAT-AMO", "zone": "SAN PEDRO"}}, 2026)
        self.convention = {"age_enfant": 21, "age_etudiant": 25, "age_adulte": 60, "enfants_max": 4, "composition_famille": "Mr + Mme + 4 enfants"}
        fev, mars = dt.date(2026, 2, 1), dt.date(2026, 3, 1)
        self.effectif = [beneficiaire(727000101), beneficiaire(727000102, "C", sexe="F", naissance=dt.date(2012, 1, 1)),
                         beneficiaire(727000103, "E", naissance=dt.date(1999, 1, 1)), beneficiaire(727000201), beneficiaire(727000301, sortie=dt.date(2026, 1, 15))]
        self.reference = [beneficiaire(727000101), beneficiaire(727000102, "C", sexe="F"), beneficiaire(727000401)]
        self.prestations = [prestation(727000101, fev, 60000), prestation(727000101, fev, 60000),  # doublon
                            prestation(727000102, mars, 30000, famille="OPTIQUE", acte="VERRES", statut="C", sexe="F"),
                            prestation(727000201, mars, 5000, famille="CONSULTATION", acte="CONSULTATION GENERALISTE", affection="GYNECO", reclame=4000)]
        self.reference_prestations = [prestation(727000101, dt.date(2025, 2, 1), 20000)]

    def analyse(self, **options):
        return analyser(self.ctx, self.convention, self.effectif, self.prestations, dt.date(2026, 2, 1), dt.date(2026, 3, 1), reference=self.reference,
                        prestations_ref=self.reference_prestations, tous_beneficiaires=self.effectif + self.reference,
                        prestations_exercice=self.prestations, colleges_exercice=COLLEGES, **options)

    def test_synthese_et_recours(self):
        a = self.analyse()
        s = a["Synthese"]
        # le bénéficiaire sorti avant le début de la période n'est pas compté
        self.assertEqual((s["Effectif"], s["Familles"], s["Consommants"], s["Actes"], s["Depenses"]), (4, 2, 3, 4, 155000))
        self.assertAlmostEqual(s["TauxRecours"], 0.75)
        assure = next(l for l in a["Depenses"]["ParStatut"] if l["Libelle"] == "Assuré")
        self.assertEqual((assure["Consommants"], assure["Depenses"], assure["Actes"]), (2, 125000, 3))

    def test_mouvements_et_comparatif(self):
        a = self.analyse()
        total = a["Effectifs"]["Mouvements"][-1]
        self.assertEqual((total["Presents"], total["TotalRef"], total["Nouveaux"], total["Sortis"], total["Total"]), (2, 3, 2, 1, 4))
        c = a["Comparatif"]["Global"]["Total"]
        self.assertEqual((c["DepensesRef"], c["Depenses"], c["Ecart"]), (20000, 155000, 135000))

    def test_controles(self):
        k = {c["Code"]: c for c in self.analyse()["Controles"]}
        self.assertEqual((k["C07"]["Nombre"], k["C07"]["Montant"]), (1, 60000))          # doublon dans les dépenses
        self.assertEqual(k["C02"]["Nombre"], 1)                                          # conjointe de 14 ans
        self.assertEqual(k["C03"]["Nombre"], 1)                                          # enfant de 27 ans
        self.assertEqual(k["C13"]["Nombre"], 1)                                          # gynécologie pour un homme
        self.assertEqual((k["C14"]["Nombre"], k["C14"]["Montant"]), (1, 1000))           # remboursé au-delà du réclamé
        self.assertEqual(k["C16"]["Nombre"], 1)                                          # famille 7270001 : 120 000 F pour 100 000 F
        self.assertEqual(k["C16"]["Lignes"][0][-1], "Plafond dépassé")
        self.assertEqual(k["C16"]["Gravite"], "critique")

    def test_selection_des_colleges(self):
        a = self.analyse(selection={"EXAT-CADRES"})
        self.assertEqual((a["Synthese"]["Effectif"], a["Synthese"]["Actes"]), (0, 0))

    def test_personnes_par_college_et_categorie(self):
        # Feuille « REPARTION » d'OREOLE (demande du 2026-12-10) : assurés, conjoints et enfants par collège et par zone, sous-total par catégorie
        ctx = Contexte(COLLEGES, {1436: {"college": "EXAT-AMO", "zone": "SAN PEDRO"}, 1418: {"college": "EXAT-CADRES", "zone": "ABIDJAN"}}, 2026)
        effectif = [ctx.enrichir(b) for b in (beneficiaire(727000101), beneficiaire(727000102, "C"), beneficiaire(727000103, "E"), beneficiaire(727000104, "E"),
                                             beneficiaire(727000201), beneficiaire(717000101, college=1418), beneficiaire(717000102, "C", college=1418))]
        r = repartition_personnes(ctx, effectif, ["AM/O", "CADRES"])
        lignes = {l["Libelle"]: (l["A"], l["C"], l["E"], l["Total"], l["Familles"]) for l in r["Colleges"]}
        self.assertEqual(lignes["EXAT AGRICULTURE - AM/O"], (2, 1, 2, 5, 2))
        self.assertEqual(lignes["Total CADRES"], (1, 1, 0, 2, 1))
        self.assertEqual(lignes["Total général"], (3, 2, 2, 7, 3))
        self.assertEqual([l["Niveau"] for l in r["Colleges"]], ["college", "categorie", "college", "categorie", "total"])
        san_pedro, abidjan, total = r["Zones"]
        self.assertEqual((san_pedro["Zone"], san_pedro["ParCategorie"]["AM/O"]["Total"], san_pedro["ParCategorie"]["CADRES"]["Total"]), ("SAN PEDRO", 5, 0))
        # part dans la catégorie (colonne % de la feuille), puis part de la zone dans l'effectif
        self.assertAlmostEqual(san_pedro["ParCategorie"]["AM/O"]["Part"], 1.0)
        self.assertAlmostEqual(abidjan["Part"], 2 / 7)
        self.assertEqual((total["Zone"], total["Total"], total["A"], total["C"], total["E"]), ("Total général", 7, 3, 2, 2))

    def test_tranches(self):
        self.assertEqual((tranche(0), tranche(7), tranche(8), tranche(25), tranche(56), tranche(None)), ("0-7 ans", "0-7 ans", "8-11 ans", "22-25 ans",
                                                                                                     "56 ans et plus", "Non renseigné"))


class Budget(SimpleTestCase):
    def test_avenant_1_exat(self):
        colleges = [{"code": "A", "cotisation": 701316, "familles": 38}, {"code": "B", "cotisation": 224400, "familles": 516},
                    {"code": "C", "cotisation": 701316, "familles": 1}, {"code": "D", "cotisation": 303600, "familles": 6}]
        self.assertEqual(budget(colleges, 8.5, 6.5), {"Cotisations": 144963324, "Honoraires": 12321883, "Commission": 9422616, "Enveloppe": 123218825})
        self.assertEqual(budget(colleges, 8.5, 6.5, familles={"B": 2})["Cotisations"], 448800)

    def test_code_de_college(self):
        self.assertEqual(code_college("EXAT AGRICULTURE - AM/O", set()), "EXAT-AGRICULTURE-AM-O")
        self.assertEqual(code_college("EXAT AGRICULTURE - AM/O", {"EXAT-AGRICULTURE-AM-O"}), "EXAT-AGRICULTURE-AM-O-2")


def mouvement(nature, code, familles, montant, annule=False):
    return {"nature": nature, "code_college": code, "familles": familles, "montant": D(montant), "annule": annule}


class IncorporationsEtRetraits(SimpleTestCase):
    """Familles entrées ou sorties d'un collège en cours d'exercice (demande du 2026-11-20)."""

    exercice = {"date_effet": dt.date(2026, 1, 1), "date_echeance": dt.date(2026, 12, 31), "taux_honoraires": D("8.5"), "taux_commission": D("6.5"),
                "budget": {"Cotisations": 144963324}}
    colleges = [{"code": "A", "cotisation": 701316, "familles": 38}, {"code": "B", "cotisation": 224400, "familles": 516}]

    def test_cotisation_entiere_ou_au_prorata(self):
        # Forfait par défaut : cotisation annuelle entière ; au prorata : jours restants (1er octobre -> 31 décembre = 92 jours sur 365)
        self.assertEqual(montant_mouvement("INCORPORATION", 224400, 3, D(1)), 673200)
        fraction = fraction_restante(self.exercice, dt.date(2026, 10, 1))
        self.assertEqual(fraction, D(92) / D(365))
        self.assertEqual(montant_mouvement("INCORPORATION", 224400, 3, fraction), 169683)
        self.assertEqual(montant_mouvement("RETRAIT", 701316, 2, D(1)), -1402632)
        self.assertEqual(fraction_restante(self.exercice, dt.date(2025, 6, 1)), D(1))

    def test_familles_et_budget_ajustes(self):
        mouvements = [mouvement("INCORPORATION", "B", 3, 673200), mouvement("RETRAIT", "A", 2, -1402632), mouvement("INCORPORATION", "B", 10, 2244000, annule=True)]
        self.assertEqual(familles_ajustees(self.colleges, mouvements), {"A": 36, "B": 519})
        b = budget_ajuste(self.exercice, mouvements)
        # 144 963 324 + 673 200 - 1 402 632 = 144 233 892 ; honoraires 8,5 % et commission 6,5 % recalculés
        self.assertEqual(b, {"Cotisations": 144233892, "Honoraires": 12259881, "Commission": 9375203, "Enveloppe": 122598808})
        self.assertIsNone(budget_ajuste(self.exercice, [mouvement("RETRAIT", "A", 1, -701316, annule=True)]))


class NouvelleConvention(SimpleTestCase):
    """Proposition d'une convention d'après le fichier du gestionnaire (demande du 2026-11-10 : seules les cotisations restent à saisir)."""

    def test_nom_de_l_entreprise_d_une_police(self):
        self.assertEqual(nom_police("SOCIETE EXAT AGRICULTURE AM/O"), "EXAT AGRICULTURE")
        self.assertEqual(nom_police("SOCIETE EXAT AGRICULTURE CADRES"), "EXAT AGRICULTURE")
        self.assertEqual(nom_police("CLUB SAINT MICHEL S/C EXAT AGRICULTURE"), "CLUB SAINT MICHEL")

    def test_periode_et_rang_de_l_avenant(self):
        b = [{"date_effet_police": None, "date_echeance": dt.date(2027, 1, 31), "date_entree": dt.date(2024, 2, 1)},
             {"date_effet_police": None, "date_echeance": dt.date(2027, 1, 31), "date_entree": dt.date(2025, 6, 3)}]
        self.assertEqual(periode_proposee(b), {"date_effet": dt.date(2026, 2, 1), "date_echeance": dt.date(2027, 1, 31), "rang": 2,
                                               "debut_convention": dt.date(2024, 2, 1)})
        self.assertIsNone(periode_proposee([{"date_entree": dt.date(2024, 2, 1)}]))

    def test_colleges_familles_et_rattachements(self):
        def b(matricule, code, college, police, sortie=None):
            return {"matricule": matricule, "matricule_adherent": matricule // 100, "code_college": code, "college": college, "police": police,
                    "idpolice": 1, "date_sortie": sortie, "zone": ""}
        amo = "SOCIETE EXAT AGRICULTURE AM/O"
        beneficiaires = [b(727000101, 1436, "COLLEGE EXAT (AM/O-SAN PEDRO) - 80% CI FAMILL", amo), b(727000102, 1436, "COLLEGE EXAT (AM/O-SAN PEDRO) - 80% CI FAMILL", amo),
                         b(727000201, 1437, "COLLEGE EXAT (AM/O-SASSANDRA) - 80% CI FAMILL", amo),
                         b(727000301, 1437, "COLLEGE EXAT (AM/O-SASSANDRA) - 80% CI FAMILL", amo, sortie=dt.date(2026, 7, 1)),
                         b(717000101, 1418, "COLLEGE EXAT (CADRES-ABIDJAN) - 80% CI FAMILL", "SOCIETE EXAT AGRICULTURE CADRES"),
                         b(757000101, 1459, "COLLEGE CLUB SAINT MICHEL - 80% FAMILLE", "CLUB SAINT MICHEL S/C EXAT AGRICULTURE")]
        colleges, liens = colleges_proposes(beneficiaires, [], dt.date(2026, 9, 30))
        # Un collège par entreprise et par collège AM/O ou CADRES (règle du 2026-12-10) ; les collèges du fichier, découpés par zone, y sont rattachés
        self.assertEqual([(c["libelle"], c["entite"], c["categorie"], c["familles"], c["beneficiaires"]) for c in colleges],
                         [("EXAT AGRICULTURE - CADRES", "EXAT AGRICULTURE", "CADRES", 1, 1),
                          ("EXAT AGRICULTURE - AM/O", "EXAT AGRICULTURE", "AM/O", 2, 3),
                          ("CLUB SAINT MICHEL - AM/O", "CLUB SAINT MICHEL", "AM/O", 1, 1)])
        self.assertEqual(colleges[1]["codes"], [1436, 1437])
        self.assertEqual({l["code_college"]: (l["college_libelle"], l["zone"]) for l in liens}[1437], ("EXAT AGRICULTURE - AM/O", "SASSANDRA"))
        # Collège AM/O ou CADRES écrit dans le fichier (colonne « Collège (aide) ») : il prime sur le libellé
        club_cadres = dict(b(757000201, 1460, "COLLEGE CLUB SAINT MICHEL - 80% FAMILLE", "CLUB SAINT MICHEL S/C EXAT AGRICULTURE"), categorie_fichier="CADRES")
        libelles = [c["libelle"] for c in colleges_proposes(beneficiaires + [club_cadres], [], dt.date(2026, 9, 30))[0]]
        self.assertEqual(libelles, ["EXAT AGRICULTURE - CADRES", "EXAT AGRICULTURE - AM/O", "CLUB SAINT MICHEL - CADRES", "CLUB SAINT MICHEL - AM/O"])

    def test_college_ecrit_dans_le_fichier(self):
        self.assertEqual([categorie_lue(v) for v in ("AM/O", "am-o", "AMO", "AM/0", "CADRES", "Cadre", "", None, "AUTRE")],
                         ["AM/O", "AM/O", "AM/O", "AM/O", "CADRES", "CADRES", None, None, None])
        wb = Workbook()
        ws = wb.active
        ws.title = "EFFECTIF AOUT 2026"
        ws.append(["codeGarant", "idPolice", "libellePolice", "idCollege", "libelleCollege", "numeroAdherent", "numeroBeneficiaire", "Beneficiaire",
                   "codeLienParente", "Zone Concentration", "Collège (aide)"])
        ws.append(["EXAT", 757, "CLUB SAINT MICHEL S/C EXAT AGRICULTURE", 1460, "COLLEGE CLUB SAINT MICHEL - 80% FAMILLE", 7570001, 757000101, "X", "A",
                   "CLUB SAINT MICHEL", "CADRES"])
        flux = io.BytesIO()
        wb.save(flux)
        ligne = lire_classeur(flux.getvalue(), "EFFECTIF AU 31-10-2026.xlsx")["Effectifs"][0]["Lignes"][0]
        self.assertEqual(ligne["categorie_fichier"], "CADRES")

    def test_repartition_par_entreprise_et_college(self):
        def b(matricule, police, college, lien, categorie="", sortie=None):
            return {"matricule": matricule, "matricule_adherent": matricule // 100, "police": police, "college": college, "lien": lien,
                    "categorie_fichier": categorie, "date_sortie": sortie}
        amo, cadres, club = "SOCIETE EXAT AGRICULTURE AM/O", "SOCIETE EXAT AGRICULTURE CADRES", "CLUB SAINT MICHEL S/C EXAT AGRICULTURE"
        lignes = [b(727000101, amo, "COLLEGE EXAT (AM/O-SAN PEDRO)", "A"), b(727000102, amo, "COLLEGE EXAT (AM/O-SAN PEDRO)", "C"),
                  b(727000103, amo, "COLLEGE EXAT (AM/O-SAN PEDRO)", "E"), b(727000201, amo, "COLLEGE EXAT (AM/O-SASSANDRA)", "A"),
                  b(717000101, cadres, "COLLEGE EXAT (CADRES-ABIDJAN)", "A"), b(757000101, club, "COLLEGE CLUB SAINT MICHEL - 80% FAMILLE", "A"),
                  b(757000201, club, "COLLEGE CLUB SAINT MICHEL - 80% FAMILLE", "A", categorie="CADRES"),
                  b(757000202, club, "COLLEGE CLUB SAINT MICHEL - 80% FAMILLE", "E", categorie="CADRES"),
                  b(727000201, amo, "COLLEGE EXAT (AM/O-SASSANDRA)", "A"),  # matricule en double : compté une fois
                  b(727000301, amo, "COLLEGE EXAT (AM/O-SAN PEDRO)", "A", sortie=dt.date(2026, 7, 1))]
        r = repartition_effectif(lignes, dt.date(2026, 9, 30))
        self.assertEqual([(x["Entreprise"], x["College"], x["Familles"], x["A"], x["C"], x["E"], x["Personnes"]) for x in r],
                         [("EXAT AGRICULTURE", "CADRES", 1, 1, 0, 0, 1), ("EXAT AGRICULTURE", "AM/O", 2, 2, 1, 1, 4),
                          ("CLUB SAINT MICHEL", "CADRES", 1, 1, 0, 1, 2), ("CLUB SAINT MICHEL", "AM/O", 1, 1, 0, 0, 1)])
        # sans date de situation, la personne sortie compte
        self.assertEqual(sum(x["Personnes"] for x in repartition_effectif(lignes)), 9)

    def test_filtre_entreprise_et_college(self):
        colleges = [{"code": "A", "entite": "EXAT AGRICULTURE", "categorie": "CADRES"}, {"code": "B", "entite": "EXAT AGRICULTURE", "categorie": "AM/O"},
                    {"code": "C", "entite": "CLUB SAINT MICHEL", "categorie": "AM/O"}, {"code": "D", "entite": "EXAT AGRICULTURE", "categorie": "AM/O"}]
        self.assertEqual(selection_colleges(colleges, {}), [])
        self.assertEqual(selection_colleges(colleges, {"entreprise": "exat agriculture"}), ["A", "B", "D"])
        self.assertEqual(selection_colleges(colleges, {"categorie": "AM/O"}), ["B", "C", "D"])
        self.assertEqual(selection_colleges(colleges, {"entreprise": "CLUB SAINT MICHEL", "categorie": "AM/O"}), ["C"])
        self.assertEqual(selection_colleges(colleges, {"entreprise": "CLUB SAINT MICHEL", "categorie": "CADRES"}), ["-"])
        # liste de codes donnée : elle prime
        self.assertEqual(selection_colleges(colleges, {"colleges": "A,C", "categorie": "AM/O"}), ["A", "C"])

    def test_entites_des_colleges_du_fichier(self):
        liens = {1436: {"college": "C-SANPEDRO", "police": "SOCIETE EXAT AGRICULTURE AM/O"},
                 2777: {"college": "C-MISSEHI", "police": "SOCIETE EXAT AGRICULTURE AM/O"},
                 1459: {"college": "C-CLUB", "police": "CLUB SAINT MICHEL S/C EXAT AGRICULTURE"}}
        colleges = annoter_entites([{"code": "C-SANPEDRO", "libelle": "COLLEGE EXAT (AM/O-SAN PEDRO) - 80% CI FAMILLE"},
                                    {"code": "C-MISSEHI", "libelle": "EMPLOYES USINE MISSEHI SASSANDRA - AM-O 80% CI FAM"},
                                    {"code": "C-CLUB", "libelle": "COLLEGE CLUB SAINT MICHEL - 80% FAMILLE"},
                                    {"code": "C-NOUVEAU", "libelle": "COLLEGE EXAT (AM/O-DABOU) - 80% CI FAMILLE"},
                                    {"code": "EXAT-CADRES", "libelle": "EXAT AGRICULTURE - CADRES"}], liens)
        self.assertEqual([entite_de(c, "EXAT AGRICULTURE") for c in colleges],
                         ["EXAT AGRICULTURE", "EXAT AGRICULTURE", "CLUB SAINT MICHEL", "EXAT AGRICULTURE", "EXAT AGRICULTURE"])
        self.assertEqual(liste_entites(colleges, "EXAT AGRICULTURE"), ["EXAT AGRICULTURE", "CLUB SAINT MICHEL"])
        # Collège du fichier sans police connue : le souscripteur, jamais un morceau de son libellé
        self.assertEqual(entite_de({"libelle": "COLLEGE EXAT (AM/O-DABOU) - 80% CI FAMILLE"}, "EXAT AGRICULTURE"), "EXAT AGRICULTURE")

    def test_cotisations_fixees_par_la_convention(self):
        # Tableau « Cotisation annuelle par collège » de la convention et de l'avenant n°1 (demande du 2026-12-10)
        self.assertEqual(cotisation_convention("EXAT AGRICULTURE", "CADRES"), 701316)
        self.assertEqual(cotisation_convention("Exat Agriculture", "AM/O"), 224400)
        self.assertEqual(cotisation_convention("CLUB SAINT MICHEL", "AM/O"), 303600)
        self.assertEqual(cotisation_convention("CLUB SAINT MICHEL", "CADRES"), 701316)
        self.assertIsNone(cotisation_convention("AUTRE SOCIETE", "AM/O"))
        self.assertIsNone(cotisation_convention("", "CADRES"))

    def test_cotisations_reprises_de_la_convention_existante(self):
        exercices = [{"colleges": [{"code": "A", "libelle": "EXAT AGRICULTURE - AM/O", "categorie": "AM/O", "cotisation": 150000},
                                   {"code": "B", "libelle": "EXAT AGRICULTURE - CADRES", "categorie": "CADRES", "cotisation": 600000},
                                   {"code": "C", "libelle": "CLUB SAINT MICHEL - AM/O", "categorie": "AM/O", "cotisation": 180000}]}]
        par_entite, par_categorie = cotisations_existantes(exercices, "EXAT AGRICULTURE")
        self.assertEqual(par_entite[("EXAT AGRICULTURE", "AM/O")], 150000)
        self.assertEqual(par_entite[("CLUB SAINT MICHEL", "AM/O")], 180000)
        self.assertEqual(par_categorie, {"CADRES": 600000})
        self.assertEqual(cotisations_existantes([], "X"), ({}, {}))


class EntitesEtHistoriqueDesAppels(SimpleTestCase):
    """Appels de fonds par entité et historique de la demande (demande du 2026-12-07). Dépenses mensuelles d'EXAT AGRICULTURE (cadres et
    AM/O) du relevé de compte d'OREOLE, février à septembre 2026 : 99 868 204 F ; 80 000 000 F encaissés ; provision -19 868 204 F."""

    DEPENSES = {2: 13950037, 3: 11360328, 4: 13862459, 5: 13104046, 6: 12623314, 7: 13077807, 8: 9690309, 9: 12199904}

    def test_entites_lues_dans_les_colleges(self):
        colleges = [{"libelle": "EXAT AGRICULTURE - CADRES"}, {"libelle": "EXAT AGRICULTURE - AM/O"}, {"libelle": "CLUB SAINT MICHEL - AM/O"},
                    {"libelle": "Exat Agriculture - Cadres expatriés"}]
        self.assertEqual(entite_college("EXAT AGRICULTURE - CADRES"), "EXAT AGRICULTURE")
        self.assertEqual(entite_college("SOCIETE A - SITE B - CADRES"), "SOCIETE A - SITE B")
        self.assertEqual(entite_college("CADRES", "EXAT AGRICULTURE"), "EXAT AGRICULTURE")
        self.assertEqual(entite_college("AM/O-SAN PEDRO", "EXAT"), "EXAT")  # tiret sans espaces : un seul libellé
        self.assertEqual(liste_entites(colleges), ["EXAT AGRICULTURE", "CLUB SAINT MICHEL"])
        self.assertEqual(entite_connue("club saint-michel", ["EXAT AGRICULTURE", "CLUB SAINT MICHEL"]), None)
        self.assertEqual(entite_connue("Club Saint Michel ", ["EXAT AGRICULTURE", "CLUB SAINT MICHEL"]), "CLUB SAINT MICHEL")
        self.assertIsNone(entite_connue("", ["EXAT AGRICULTURE"]))

    def test_historique_mois_par_mois(self):
        mois = mois_entre(dt.date(2026, 2, 1), dt.date(2027, 1, 31))
        par_mois = {dt.date(2026, m, 1): {"Depenses": d} for m, d in self.DEPENSES.items()}
        appels = [{"numero": "RAF-AF-2026-001", "date_appel": dt.date(2026, 1, 20), "montant": 40000000, "entite": "EXAT AGRICULTURE"},
                  {"numero": "RAF-AF-2026-002", "date_appel": dt.date(2026, 6, 2), "montant": 40000000, "entite": "EXAT AGRICULTURE"}]
        versements = [{"date_versement": dt.date(2026, 2, 10), "montant": 40000000}, {"date_versement": dt.date(2026, 6, 25), "montant": 40000000}]
        honoraires = [{"date_paiement": None, "montant": 5000000}]
        h = historique_fonds(mois, par_mois, appels, versements, honoraires, dt.date(2026, 10, 15))
        self.assertEqual(len(h), 12)
        fevrier, juin, septembre, octobre, novembre = h[0], h[4], h[7], h[8], h[9]
        # Un appel daté avant l'exercice compte au premier mois
        self.assertEqual((fevrier["Appele"], fevrier["Verse"], fevrier["Depenses"], fevrier["Provision"]), (40000000, 40000000, 13950037, 26049963))
        self.assertEqual([a["Numero"] for a in fevrier["Appels"]], ["RAF-AF-2026-001"])
        self.assertEqual((juin["Depenses"], juin["Appele"], juin["Verse"], [a["Numero"] for a in juin["Appels"]]), (64900184, 80000000, 80000000, ["RAF-AF-2026-002"]))
        self.assertEqual((septembre["Depenses"], septembre["Provision"]), (99868204, -19868204))
        # Mois en cours sans relevé du gestionnaire : dépenses inconnues, provision au dernier cumul ; mois à venir vides
        self.assertEqual((octobre["DepensesMois"], octobre["Depenses"], octobre["Provision"]), (None, None, -19868204))
        self.assertIsNone(novembre["Appele"])
        self.assertEqual(novembre["Appels"], [])

    def test_historique_avant_tout_mouvement(self):
        mois = mois_entre(dt.date(2027, 2, 1), dt.date(2028, 1, 31))
        h = historique_fonds(mois, {}, [], [], [], dt.date(2026, 12, 7))
        self.assertTrue(all(m["Appele"] is None for m in h))


class SaisiesDuFonds(SimpleTestCase):
    """Saisies des appels, versements et factures : une date illisible est refusée (jamais remplacée par la date du jour), un montant
    démesuré reçoit un message clair (avant : erreur brute de la base, colonne numeric(16, 0))."""

    def test_date_saisie(self):
        self.assertIsNone(_date_saisie("", "Date"))
        self.assertIsNone(_date_saisie(None, "Date"))
        self.assertEqual(_date_saisie("01/12/2026", "Date"), dt.date(2026, 12, 1))
        self.assertEqual(_date_saisie("2026-12-01", "Date"), dt.date(2026, 12, 1))
        for illisible in ("2026-13-45", "demain", "31/02/2026"):
            with self.assertRaisesMessage(ErreurRafas, "date invalide"):
                _date_saisie(illisible, "Date de l'appel")

    def test_montant_borne(self):
        self.assertEqual(_entier("40 000 000", "Montant"), 40000000)
        self.assertEqual(_entier(ENTIER_MAX, "Montant"), ENTIER_MAX)
        with self.assertRaisesMessage(ErreurRafas, "Montant : valeur hors limites (0 à 10000000000000)."):
            _entier("1" + "0" * 30, "Montant")
        with self.assertRaisesMessage(ErreurRafas, "Montant : valeur hors limites (1 à 10000000000000)."):
            _entier(-5, "Montant", mini=1)


class FacturesEtControlesDuFonds(SimpleTestCase):
    """Évolution des appels de fonds (demande du 2026-12-07, dossier OREOLE ASSURANCE\RAFAS) : numéro de facture au modèle d'OREOLE et contrôles
    du fonds sur la situation réelle d'EXAT AGRICULTURE au 3e appel : 99 868 204 F de dépenses (février à septembre 2026), 80 000 000 F encaissés,
    provision -19 868 204 F ; cotisations 259 997 892 F (37 cadres, 1 043 AM/O), honoraires 8,5 % et commission 6,5 %."""

    def test_numero_de_facture(self):
        self.assertEqual(numero_facture_appel(3, "REM-MUC", 2026), "03-REM-MUC/APPRORAFAS-026")
        self.assertEqual(numero_facture_appel(2, "raf-csm", 2025), "02-RAF-CSM/APPRORAFAS-025")
        self.assertEqual(MOTIF_FACTURE.match("03-REM-MUC/APPRORAFAS-026").group(1), "REM-MUC")
        self.assertEqual(MOTIF_FACTURE.match(" 12 - RAF-CSM / APPRORAFAS - 025").group(1), "RAF-CSM")
        self.assertIsNone(MOTIF_FACTURE.match("RAF-AF-2026-003"))
        self.assertEqual(code_entite_facture("CLUB SAINT MICHEL"), "RAF-CSM")
        self.assertEqual(code_entite_facture("Exat Agriculture"), "RAF-EXA")
        self.assertEqual(code_entite_facture(""), "RAF")
        # Attribué d'office : un numéro déjà porté par un appel en cours fait passer au rang suivant
        self.assertEqual(premier_numero_libre(3, "REM-MUC", 2026, set()), "03-REM-MUC/APPRORAFAS-026")
        self.assertEqual(premier_numero_libre(3, "REM-MUC", 2026, {"03-REM-MUC/APPRORAFAS-026", "04-REM-MUC/APPRORAFAS-026"}),
                         "05-REM-MUC/APPRORAFAS-026")
        self.assertEqual(premier_numero_libre(1, "RAF-CSM", 2026, {"01-RAF-CSM/APPRORAFAS-025"}), "01-RAF-CSM/APPRORAFAS-026")

    def situation(self, **valeurs):
        b = budget([{"code": "C", "cotisation": 701316, "familles": 37}, {"code": "A", "cotisation": 224400, "familles": 1043}], D("8.5"), D("6.5"))
        mensuel = [{"Libelle": f"mois {i}", "Depenses": d} for i, d in enumerate(EntitesEtHistoriqueDesAppels.DEPENSES.values())] + \
                  [{"Libelle": "", "Depenses": None}] * 4
        r = {"Solde": -19868204, "Depenses": 99868204, "Versements": 80000000, "HonorairesPreleves": {"GESTIONNAIRE": 0, "COURTIER": 0},
             "Seuil": 15000000, "Rythme": 99868204 / 8, "Budget": b, "Mensuel": mensuel,
             "Projection": 99868204 / 8 * 12, "Appels": []}
        r.update(valeurs)
        return r

    def test_depassement_signale(self):
        appel = {"numero": "RAF-AF-2026-003", "numero_facture": "03-REM-MUC/APPRORAFAS-026", "reste": 40000000, "date_limite": dt.date(2026, 12, 15)}
        alertes = alertes_fonds(self.situation(Appels=[appel]), dt.date(2026, 12, 20), "EXAT AGRICULTURE")
        self.assertEqual([a["Code"] for a in alertes], ["DEPASSEMENT", "APPEL_EN_RETARD"])
        self.assertEqual(alertes[0]["Niveau"], "critique")
        self.assertIn("dépassent de 19 868 204 F la provision reçue (80 000 000 F)", alertes[0]["Texte"])
        self.assertTrue(alertes[1]["Texte"].startswith("EXAT AGRICULTURE : 03-REM-MUC/APPRORAFAS-026 : 40 000 000 F restent à verser"))
        # Avant la date limite, l'appel n'est pas en retard ; budget mensuel des sinistres (220 998 208 F / 12) non dépassé en septembre
        self.assertEqual([a["Code"] for a in alertes_fonds(self.situation(Appels=[appel]), dt.date(2026, 12, 1))], ["DEPASSEMENT"])

    def test_seuil_et_consommation_elevee(self):
        petit = budget([{"code": "A", "cotisation": 100000, "familles": 1000}], D("8.5"), D("6.5"))  # enveloppe 85 000 000, 7 083 333 par mois
        alertes = alertes_fonds(self.situation(Solde=14999999, Budget=petit), dt.date(2026, 10, 15))
        self.assertEqual([(a["Code"], a["Niveau"]) for a in alertes], [("SEUIL", "attention"), ("MOIS_ELEVE", "attention"), ("PROJECTION", "attention")])
        self.assertEqual(alertes[0]["Texte"], "14 999 999 F disponibles, sous le seuil d'alerte de 15 000 000 F.")
        self.assertEqual(alertes_fonds(self.situation(Solde=15000000), dt.date(2026, 10, 15)), [])


class SeuilEtAppelDeFonds(SimpleTestCase):
    """Règle de l'utilisateur du 2026-12-09 : « le fonds d'alerte pour un appel de fonds est de 15 000 000 F et l'appel de fonds est de
    40 000 000 F » (migration production 0250)."""

    def test_montants_de_l_exercice(self):
        self.assertEqual(montants_fonds({}), (15000000, 40000000))  # avant la migration 0250
        self.assertEqual(montants_fonds({"seuil_alerte_montant": D("15000000"), "montant_appel": D("40000000")}), (15000000, 40000000))
        self.assertEqual(montants_fonds({"seuil_alerte_montant": D("20000000"), "montant_appel": D("50000000")}), (20000000, 50000000))
        self.assertEqual(montants_fonds({"seuil_alerte_montant": 0, "montant_appel": 0}), (0, 0))

    def test_appel_conseille(self):
        self.assertEqual(appel_conseille(0, 0, 15000000, 40000000), 40000000)            # fonds vide : provision initiale
        self.assertEqual(appel_conseille(15000000, 0, 15000000, 40000000), 0)            # au seuil : pas d'appel
        self.assertEqual(appel_conseille(14999999, 0, 15000000, 40000000), 40000000)     # sous le seuil
        self.assertEqual(appel_conseille(-19868204, 0, 15000000, 40000000), 40000000)    # 3e appel d'EXAT : -19,9 M + 40 M = 20,1 M
        self.assertEqual(appel_conseille(-19868204, 40000000, 15000000, 40000000), 0)    # appel émis, pas encore versé
        self.assertEqual(appel_conseille(-30000000, 0, 15000000, 40000000), 80000000)    # un appel ne suffit pas à repasser le seuil
        self.assertEqual(appel_conseille(D("-19868204"), 0, 15000000, 40000000), 40000000)
        self.assertEqual(appel_conseille(-250000, 0, 0, 0), 300000)                      # sans montant fixé : le manque arrondi
        self.assertEqual(appel_conseille(10, 0, 0, 40000000), 0)

    def test_seuil_et_appel_par_entreprise(self):
        # CLUB SAINT MICHEL : seuil 1 500 000 F (réponse du 2026-12-14), appel de 1 200 000 F des courriers d'OREOLE (2026-12-18) ; les autres
        # entreprises gardent ceux de l'exercice (EXAT AGRICULTURE : 40 000 000 F, comme ses courriers)
        e = {"seuil_alerte_montant": D("15000000"), "montant_appel": D("40000000")}
        self.assertEqual(montants_fonds(e, "EXAT AGRICULTURE"), (15000000, 40000000))
        self.assertEqual(montants_fonds(e, "Club Saint-Michel"), (15000000, 40000000))  # autre nom : pas la même entreprise
        self.assertEqual(montants_fonds(e, "club saint michel"), (1500000, 1200000))
        self.assertEqual(montants_fonds(e), (15000000, 40000000))
        # Valeurs enregistrées sur l'exercice (migration 0255) : prioritaires, jsonb lu en texte compris
        propre = {**e, "montants_entites": '{"CLUB SAINT MICHEL": {"seuil": 2000000, "appel": 3000000}, "EXAT AGRICULTURE": {"seuil": 10000000, "appel": 0}}'}
        self.assertEqual(montants_fonds(propre, "CLUB SAINT MICHEL"), (2000000, 3000000))
        self.assertEqual(montants_fonds(propre, "EXAT AGRICULTURE"), (10000000, 0))
        self.assertEqual(montants_fonds({**e, "montants_entites": "{}"}, "CLUB SAINT MICHEL"), (1500000, 1200000))
        lignes = montants_par_entite(e, ["EXAT AGRICULTURE", "CLUB SAINT MICHEL"])
        self.assertEqual([(x["Seuil"], x["Appel"], x["AppelSaisi"]) for x in lignes], [(15000000, 40000000, False), (1500000, 1200000, False)])
        # 31/07/2025 : 1 063 308 F disponibles sous le seuil de 1 500 000 F, un appel de 1 200 000 F conseillé
        self.assertEqual(appel_conseille(1063308, 0, 1500000, 1200000), 1200000)
        self.assertEqual(montants_par_entite(e, ["EXAT AGRICULTURE"]), [])
        # Appel saisi : l'appel conseillé est le manque pour repasser le seuil, arrondi à la centaine de mille
        self.assertEqual(appel_conseille(1200000, 0, 1500000, 0), 300000)
        self.assertEqual(appel_conseille(1600000, 0, 1500000, 0), 0)

    def test_montants_par_entreprise_saisis(self):
        self.assertEqual(lire_montants_entites([{"Entite": "CLUB SAINT MICHEL", "Seuil": "1 500 000", "Appel": 40000000, "AppelSaisi": True},
                                                {"Entite": "EXAT AGRICULTURE", "Seuil": 15000000, "Appel": "40000000"}]),
                         {"CLUB SAINT MICHEL": {"seuil": 1500000, "appel": 0}, "EXAT AGRICULTURE": {"seuil": 15000000, "appel": 40000000}})
        self.assertEqual(lire_montants_entites({"CLUB SAINT MICHEL": {"seuil": 1500000, "appel": 0}}), {"CLUB SAINT MICHEL": {"seuil": 1500000, "appel": 0}})
        with self.assertRaises(ErreurRafas):
            lire_montants_entites([{"Entite": "CLUB SAINT MICHEL", "Seuil": "", "Appel": 0}])
        with self.assertRaises(ErreurRafas):
            lire_montants_entites([{"Entite": "CLUB SAINT MICHEL", "Seuil": -1, "Appel": 0}])


class RegularisationDesHonoraires(SimpleTestCase):
    """Réponse du 2026-12-14 : honoraires recalculés en fin d'exercice sur les familles réellement couvertes (EXAT AM/O : 1 034 familles dans
    l'effectif du 31-10-2026 contre 516 dans l'avenant n°1)."""

    def test_familles_couvertes_pendant_l_exercice(self):
        liens = {"G1": {"college": "EXAT-AMO"}, "G2": {"college": "CSM-AMO"}}
        debut, fin = dt.date(2026, 2, 1), dt.date(2027, 1, 31)
        lignes = [
            {"matricule": 1, "matricule_adherent": 1, "code_college": "G1", "date_entree": dt.date(2020, 1, 1), "date_sortie": None},
            {"matricule": 2, "matricule_adherent": 1, "code_college": "G1", "date_entree": dt.date(2020, 1, 1), "date_sortie": None},  # même famille
            {"matricule": 3, "matricule_adherent": 3, "code_college": "G1", "date_entree": dt.date(2026, 6, 1), "date_sortie": None},  # entrée en cours
            {"matricule": 4, "matricule_adherent": 4, "code_college": "G1", "date_entree": None, "date_sortie": dt.date(2026, 3, 31)},  # sortie en cours
            {"matricule": 5, "matricule_adherent": 5, "code_college": "G1", "date_entree": None, "date_sortie": dt.date(2026, 1, 31)},  # sortie avant
            {"matricule": 6, "matricule_adherent": 6, "code_college": "G1", "date_entree": dt.date(2027, 2, 1), "date_sortie": None},  # entrée après
            {"matricule": 7, "matricule_adherent": None, "code_college": "G2", "date_entree": None, "date_sortie": None},
            {"matricule": 8, "matricule_adherent": 8, "code_college": "INCONNU", "date_entree": None, "date_sortie": None},
        ]
        self.assertEqual(familles_couvertes(lignes, liens, debut, fin), {"EXAT-AMO": 3, "CSM-AMO": 1, "": 1})

    def test_ecart_avec_les_factures(self):
        colleges = [{"code": "EXAT-AMO", "cotisation": 224400, "familles": 516}, {"code": "CSM-AMO", "cotisation": 303600, "familles": 6}]
        familles = {"EXAT-AMO": 1034, "CSM-AMO": 6, "": 4}
        honoraires = [{"beneficiaire": "GESTIONNAIRE", "montant": D("10109700")}, {"beneficiaire": "COURTIER", "montant": D("7700000")}]
        g = regularisation_honoraires(colleges, D("8.5"), D("6.5"), familles, honoraires)
        cotisations = 224400 * 1034 + 303600 * 6
        self.assertEqual((g["Familles"], g["FamillesConvention"], g["Cotisations"]), (1040, 522, cotisations))
        gestionnaire, courtier = g["Lignes"]
        self.assertEqual(gestionnaire["Du"], round(cotisations * 0.085))
        self.assertEqual(gestionnaire["Ecart"], gestionnaire["Du"] - 10109700)
        self.assertEqual(courtier["Du"], round(cotisations * 0.065))
        self.assertEqual(courtier["Ecart"], courtier["Du"] - 7700000)
        # Trop facturé : écart négatif, sans avoir
        trop = regularisation_honoraires(colleges, D("8.5"), D("6.5"), {"EXAT-AMO": 10}, honoraires)
        self.assertLess(trop["Lignes"][0]["Ecart"], 0)


class RapportWordAuModele(SimpleTestCase):
    """Rapport Word au modèle OREOLE « RAPPORT COMPLET EXAT » : page de garde, sommaire en champ TOC, titres au plan, graphiques."""

    def test_page_de_garde_sommaire_et_plan(self):
        import zipfile
        from unittest import mock

        from .rafas_rapport import RapportRafas
        with mock.patch("sante.rafas_rapport.valeur_parametre", side_effect=lambda cle, defaut=None: defaut):
            r = RapportRafas()
            r.couverture(["SOCIÉTÉ ESSAI", "RAPPORT D'ANALYSE DES", "DÉPENSES SANTÉ 2026"], "Février 2026 - Juin 2026", "GESTIONNAIRE")
            r.titre("I. ANALYSE DES EFFECTIFS", 1)
            r.titre("I.1. Description de la population", 2)
            r.para("Texte.")
            x = zipfile.ZipFile(io.BytesIO(r.octets())).read("word/document.xml").decode("utf-8")
        self.assertIn("Pour OREOLE ASSURANCES", x)
        self.assertIn("Yvette DA", x)
        self.assertIn("SOMMAIRE", x)
        self.assertIn(r'TOC \o "1-2"', x)
        self.assertEqual(x.count("w:outlineLvl"), 2)
        self.assertLess(x.index("SOMMAIRE"), x.index("TOC"))
        self.assertLess(x.index("TOC"), x.index("Texte."))
        self.assertEqual(x.count('w:fldCharType="begin"'), 1)
        self.assertEqual(x.count('w:fldCharType="end"'), 1)

    def test_couverture_pour_le_compte_d_une_entreprise(self):
        # Réponse du 2026-12-14 : le rapport de CLUB SAINT MICHEL est destiné à EXAT (couverture au nom du souscripteur, « P/C » l'entreprise)
        import zipfile
        from unittest import mock

        from .rafas_rapport import RapportRafas
        with mock.patch("sante.rafas_rapport.valeur_parametre", side_effect=lambda cle, defaut=None: defaut):
            r = RapportRafas()
            r.couverture(["SOCIÉTÉ EXAT AGRICULTURE", "RAPPORT D'ANALYSE DES", "DÉPENSES SANTÉ 2026"], "Février 2026 - Juin 2026", "GESTIONNAIRE",
                         "Club Saint Michel")
            x = zipfile.ZipFile(io.BytesIO(r.octets())).read("word/document.xml").decode("utf-8")
        self.assertLess(x.index("SOCIÉTÉ EXAT AGRICULTURE"), x.index("P/C CLUB SAINT MICHEL"))
        self.assertLess(x.index("P/C CLUB SAINT MICHEL"), x.index("Période : Février 2026"))

    def test_colonnes_groupees(self):
        from .consommations_graphiques import groupees
        image = groupees(["Assuré", "Conjoint(e)", "Enfant"], [("2025", [1051, 560, 1307]), ("2026", [1087, 595, 1380])])
        self.assertEqual(image[1:4], b"PNG")
        self.assertIsNone(groupees([], [("2025", [])]))
        self.assertIsNone(groupees(["Assuré"], [("2025", [0])]))



class ListeEffectifOreole(SimpleTestCase):
    """Liste de l'effectif tenue par OREOLE (modèle « EFFECTIF AU 31-10-2026.xlsx », feuille TABLEAU, retenu le 2026-12-18) : importée après
    le fichier des sinistres, rapprochée des personnes du gestionnaire, statistiques par entreprise (EXAT AGRICULTURE et CLUB SAINT MICHEL
    sont deux entreprises distinctes)."""

    ENTETE = ["Zone de concentration", "Nom Adherent", "Noms et prenoms béneficiaires", "date Naissance", "Statut", "date Entree", "Collège (aide)", "libelleCollege"]

    def liste(self):
        c = Workbook()
        f = c.active
        f.title = "TABLEAU"
        f.append(self.ENTETE)
        entree = dt.datetime(2024, 2, 1)
        lignes = [
            # premier bloc sans zone : CLUB SAINT MICHEL
            [None, "KOUAME JEAN", "KOUAME JEAN", dt.datetime(1980, 1, 1), "A", entree, "ABSENT", "ABSENT"],
            [None, None, "KOUAME AYA", dt.datetime(2010, 3, 4), "E", entree, "ABSENT", "ABSENT"],
            [None] * 8,
            ["ABIDJAN", "YAO PAUL", "YAO PAUL", dt.datetime(1975, 6, 7), "A", entree, "ABSENT", "ABSENT"],
            [None, None, "YAO MARIE", dt.datetime(1979, 8, 9), "C", entree, "ABSENT", "ABSENT"],
            [None, None, None, None, None, dt.datetime(2025, 1, 1), None, None],
            [None, None, "YAO ADJOUA", dt.datetime(2012, 2, 2), "D", entree, "ABSENT", "ABSENT"],
            [None, "BAMBA ALI", "BAMBA ALI", dt.datetime(1990, 1, 1), "A", dt.datetime(2025, 8, 8), "ABSENT", "ABSENT"],
            [None] * 8,
            ["SAN PEDRO", "KONE ISSA", "KONE ISSA", dt.datetime(1985, 5, 5), "A", entree, "AM/O", "ABSENT"],
            [None, None, "KONE ISSA", dt.datetime(1985, 5, 5), "A", entree, "AM/O", "ABSENT"],
        ]
        for l in lignes:
            f.append(l)
        sortie = io.BytesIO()
        c.save(sortie)
        return lire_classeur(sortie.getvalue(), "EFFECTIF AU 31-10-2026.xlsx")

    def contexte(self):
        colleges = [dict(c) for c in COLLEGES]
        for c in colleges:
            c["entite"] = entite_de(c, "EXAT AGRICULTURE")
        liens = {1436: {"college": "EXAT-AMO", "categorie": "AM/O", "zone": "SAN PEDRO", "police": "SOCIETE EXAT AGRICULTURE AM/O"},
                 1459: {"college": "CSM-AMO", "categorie": "AM/O", "zone": "CLUB SAINT MICHEL", "police": "CLUB SAINT MICHEL S/C EXAT AGRICULTURE"}}
        return Contexte(colleges, liens, 2026)

    def sources(self):
        def p(matricule, nom, naissance, sexe, lien, police, college, adherent):
            return {"matricule": matricule, "matricule_adherent": matricule // 100, "adherent": adherent, "nom": nom, "date_naissance": naissance,
                    "sexe": sexe, "lien": lien, "idpolice": 1, "police": police, "code_college": college, "college": ""}
        exat, csm = "SOCIETE EXAT AGRICULTURE AM/O", "CLUB SAINT MICHEL S/C EXAT AGRICULTURE"
        return [p(15900101, "KOUAME JEAN", dt.date(1980, 1, 1), "M", "A", csm, 1459, "KOUAME JEAN"),
                p(15900102, "KOUAME AYA", dt.date(2010, 3, 4), "F", "E", csm, 1459, "KOUAME JEAN"),
                p(72700101, "YAO PAUL", dt.date(1975, 6, 7), "M", "A", exat, 1436, "YAO PAUL"),
                p(72700102, "YAO MARIE", dt.date(1978, 8, 9), "F", "C", exat, 1436, "YAO PAUL"),  # autre date de naissance : nom seul
                p(72700201, "KONE ISSA", dt.date(1985, 5, 5), "M", "A", exat, 1436, "KONE ISSA")]

    def test_lecture_du_modele(self):
        lu = self.liste()
        self.assertEqual((lu["Sinistres"], lu["Effectifs"]), ([], []))
        f = lu["Listes"][0]
        self.assertEqual(f["Situation"], dt.date(2026, 10, 31))
        p = {x["nom"]: x for x in f["Lignes"]}
        self.assertEqual(len(f["Lignes"]), 8)  # la ligne sans nom est écartée
        self.assertEqual(p["KOUAME AYA"]["zone"], "")  # bloc sans zone
        self.assertEqual(p["YAO MARIE"]["zone"], "ABIDJAN")  # zone reportée dans le bloc
        self.assertEqual(p["YAO MARIE"]["adherent"], "YAO PAUL")  # adhérent reporté dans la famille
        self.assertEqual(p["BAMBA ALI"]["famille"], p["BAMBA ALI"]["famille"])
        self.assertNotEqual(p["BAMBA ALI"]["famille"], p["YAO PAUL"]["famille"])
        self.assertEqual(p["KOUAME JEAN"]["categorie_fichier"], "")  # « ABSENT » : formule sans source
        self.assertEqual(p["KONE ISSA"]["categorie_fichier"], "AM/O")
        motifs = [a["Motif"] for a in f["Anomalies"]]
        self.assertEqual(len(motifs), 2)
        self.assertIn("sans nom", motifs[0])
        self.assertIn("« D »", motifs[1])
        self.assertEqual(f["Anomalies"][0]["Ligne"], 7)

    def test_effectif_du_gestionnaire_reste_un_effectif(self):
        c = Workbook()
        f = c.active
        f.title = "EFFECTIF AOUT 2026"
        f.append(["numeroBeneficiaire", "nomBeneficiaire", "prenomsBeneficiaire", "codeLienParente", "Nom Adherent", "Zone de concentration", "dateNaissance"])
        f.append([72700101, "YAO", "PAUL", "A", "YAO PAUL", "ABIDJAN", dt.datetime(1975, 6, 7)])
        sortie = io.BytesIO()
        c.save(sortie)
        lu = lire_classeur(sortie.getvalue(), "x.xlsx")
        self.assertEqual((len(lu["Effectifs"]), lu["Listes"]), (1, []))

    def test_rapprochement(self):
        from .rafas_effectif import rapprocher
        ctx = self.contexte()
        personnes = self.liste()["Listes"][0]["Lignes"]
        b, r = rapprocher(personnes, self.sources(), ctx, ["EXAT AGRICULTURE", "CLUB SAINT MICHEL"], "EXAT AGRICULTURE")
        p = {x["nom"]: x for x in b}
        self.assertEqual(len(b), 7)  # KONE ISSA écrit deux fois : compté une fois
        self.assertEqual(r["NombreDoublons"], 1)
        self.assertEqual((p["KOUAME AYA"]["matricule"], p["KOUAME AYA"]["sexe"], p["KOUAME AYA"]["entreprise"]), (15900102, "F", "CLUB SAINT MICHEL"))
        self.assertEqual(p["KOUAME AYA"]["zone"], "")
        self.assertEqual(p["YAO MARIE"]["rapprochement"], "NOM")
        self.assertEqual(p["YAO PAUL"]["rapprochement"], "NOM_NAISSANCE")
        self.assertEqual(p["YAO PAUL"]["matricule_adherent"], 727001)
        # absent du gestionnaire : matricule provisoire négatif et stable, sexe non renseigné, entreprise et collège de son bloc
        absent = p["BAMBA ALI"]
        self.assertLess(absent["matricule"], 0)
        self.assertEqual((absent["rapprochement"], absent["sexe"], absent["entreprise"], absent["categorie"], absent["code_college"]),
                         ("ABSENT", "", "EXAT AGRICULTURE", "AM/O", 1436))
        b2, _r2 = rapprocher(personnes, self.sources(), ctx, ["EXAT AGRICULTURE", "CLUB SAINT MICHEL"], "EXAT AGRICULTURE")
        self.assertEqual({x["nom"]: x["matricule"] for x in b2}["BAMBA ALI"], absent["matricule"])
        self.assertEqual({x["Mode"]: x["Personnes"] for x in r["Rapprochement"]}, {"NOM_NAISSANCE": 4, "NOM": 1, "ABSENT": 2})
        self.assertEqual([(x["Entreprise"], x["Personnes"]) for x in r["Repartition"]], [("EXAT AGRICULTURE", 5), ("CLUB SAINT MICHEL", 2)])

    def test_famille_inscrite_deux_fois_par_le_gestionnaire(self):
        """Famille réinscrite par le gestionnaire sous un autre numéro (même nom, même date de naissance, même adhérent) : retrouvée, pas
        absente ; l'inscription sans sortie d'abord."""
        from .rafas_effectif import rapprocher
        personnes = [{"ligne": 2, "bloc": 0, "famille": 1, "zone": "SAN PEDRO", "adherent": "KONE ISSA", "nom": "KONE AWA",
                      "date_naissance": dt.date(1988, 4, 4), "lien": "C", "sexe": "", "date_entree": None, "date_sortie": None, "categorie_fichier": "",
                      "college": "", "matricule": None}]
        exat = "SOCIETE EXAT AGRICULTURE AM/O"
        def p(matricule, sortie):
            return {"matricule": matricule, "matricule_adherent": matricule // 100, "adherent": "KONE ISSA", "nom": "KONE AWA",
                    "date_naissance": dt.date(1988, 4, 4), "sexe": "F", "lien": "C", "idpolice": 1, "police": exat, "code_college": 1436, "college": "",
                    "date_sortie": sortie}
        b, r = rapprocher(personnes, [p(72700202, dt.date(2026, 3, 31)), p(72705502, None)], self.contexte(), ["EXAT AGRICULTURE"], "EXAT AGRICULTURE")
        self.assertEqual((b[0]["matricule"], b[0]["rapprochement"], b[0]["sexe"]), (72705502, "NOM_NAISSANCE", "F"))
        # deux homonymes de familles différentes, aucun au nom de l'adhérent de la liste : personne n'est choisi au hasard
        autres = [{**p(72700202, None), "adherent": "BAMBA ALI"}, {**p(72705502, None), "adherent": "YAO PAUL"}]
        b, _r = rapprocher(personnes, autres, self.contexte(), ["EXAT AGRICULTURE"], "EXAT AGRICULTURE")
        self.assertEqual(b[0]["rapprochement"], "ABSENT")

    def test_zone_au_nom_d_une_entreprise(self):
        from .rafas_effectif import rapprocher
        personnes = [{"ligne": 2, "bloc": 0, "famille": 1, "zone": "CLUB SAINT MICHEL", "adherent": "KOUAME JEAN", "nom": "KOUAME JEAN",
                      "date_naissance": dt.date(1980, 1, 1), "lien": "A", "sexe": "", "date_entree": None, "date_sortie": None, "categorie_fichier": "",
                      "college": "", "matricule": None}]
        b, _r = rapprocher(personnes, [], self.contexte(), ["EXAT AGRICULTURE", "CLUB SAINT MICHEL"], "EXAT AGRICULTURE")
        self.assertEqual((b[0]["zone"], b[0]["entreprise"]), ("", "CLUB SAINT MICHEL"))

    def test_statistiques_par_entreprise(self):
        from .rafas_effectif import classeur_statistiques, rapprocher, statistiques
        ctx = self.contexte()
        b, _r = rapprocher(self.liste()["Listes"][0]["Lignes"], self.sources(), ctx, ["EXAT AGRICULTURE", "CLUB SAINT MICHEL"], "EXAT AGRICULTURE")
        enrichis = [ctx.enrichir(x) for x in b]
        self.assertEqual({x["nom"]: x["_college"] for x in enrichis}["KOUAME AYA"], "CSM-AMO")
        self.assertEqual({x["nom"]: x["_zone"] for x in enrichis}["KOUAME AYA"], "Sans zone")
        reference = [ctx.enrichir(x) for x in self.sources()]
        s = statistiques(ctx, enrichis, dt.date(2026, 10, 31), reference=reference, reference_info={"Date": dt.date(2026, 9, 30)})
        e = {x["Entreprise"]: x for x in s["Entreprises"]}
        self.assertEqual(list(e), ["EXAT AGRICULTURE", "CLUB SAINT MICHEL"])
        exat, csm = e["EXAT AGRICULTURE"], e["CLUB SAINT MICHEL"]
        self.assertEqual((csm["Zones"], csm["Synthese"]["Personnes"], csm["Synthese"]["Familles"]), ([], 2, 1))
        self.assertEqual(exat["Zones"], ["ABIDJAN", "SAN PEDRO"])
        abidjan = exat["ZonesSexe"][0]
        self.assertEqual((abidjan["Zone"], abidjan["F"], abidjan["M"], abidjan["NR"], abidjan["Total"]), ("ABIDJAN", 1, 1, 2, 4))
        self.assertEqual(exat["ZonesSexe"][-1]["Niveau"], "total")
        self.assertEqual(exat["ZonesStatut"][0]["ParCategorie"]["AM/O"]["A"], 2)
        self.assertEqual(exat["Synthese"]["Absents"], 2)
        # comparaison avec l'effectif du gestionnaire : YAO ADJOUA et BAMBA ALI nouveaux, YAO MARIE retrouvée par son matricule, aucun sorti
        comparaison = exat["Comparaison"]["Total"]
        self.assertEqual((comparaison["Avant"], comparaison["Nouveaux"], comparaison["Sortis"], comparaison["Apres"]), (3, 2, 0, 5))
        organisation = exat["Organisation"][0]
        self.assertEqual((organisation["College"], [z["Zone"] for z in organisation["Zones"]]), ("AM/O", ["ABIDJAN", "SAN PEDRO"]))
        contenu = classeur_statistiques({"souscripteur": "EXAT AGRICULTURE"}, dt.date(2026, 10, 31), exat, {"Date": dt.date(2026, 9, 30)})
        self.assertEqual(contenu[:2], b"PK")
        contenu = classeur_statistiques({"souscripteur": "EXAT AGRICULTURE"}, dt.date(2026, 10, 31), csm)
        self.assertEqual(contenu[:2], b"PK")


class CurseurSuppression:
    """Convention fictive : compteurs de ce qu'elle contient, migration 0249 appliquée."""

    def __init__(self, **compteurs):
        self.compteurs = {"exercices": 2, "imports": 3, "beneficiaires": 120, "prestations": 900, "appels": 2, "versements": 1,
                          "versements_actifs": 0, "montant_verse": 0, "factures": 2, "factures_reglees": 0, "mouvements": 1, **compteurs}

    def execute(self, sql, params=None):
        if "information_schema.columns" in sql:
            self.description, self.lignes = [("n",)], [(4,)]
        elif "FROM lephare_rafas_convention WHERE" in sql:
            colonnes = ("idconvention", "souscripteur", "polices", "gestionnaire", "idclient")
            self.description, self.lignes = [(c,) for c in colonnes], [(7, "AGRO FICTIVE", "P-1", "GESTIONNAIRE FICTIF", 5)]
        else:
            self.description, self.lignes = [(c,) for c in self.compteurs], [tuple(self.compteurs.values())]

    def fetchall(self):
        return self.lignes

    def fetchone(self):
        return self.lignes[0]


class SuppressionDUneConvention(SimpleTestCase):
    """Demande du 2026-12-18 : suppression d'une convention RAFAS, refusée tant que de l'argent y reste enregistré."""

    def test_sans_argent_supprimable_avec_le_detail(self):
        convention, effets, blocages = _bilan_suppression(CurseurSuppression(), 7)
        self.assertEqual(convention["souscripteur"], "AGRO FICTIVE")
        self.assertEqual(blocages, [])
        texte = " ".join(effets)
        for attendu in ("ses 2 exercices", "3 fichiers du gestionnaire : 120 lignes d'effectif, 900 prestations", "2 appels de fonds",
                        "1 versement annulé", "chiffre d'affaires du cabinet", "1 incorporation ou retrait", "fiche du client reste"):
            self.assertIn(attendu, texte)

    def test_versement_recu_ou_facture_reglee_bloquent(self):
        _, _, blocages = _bilan_suppression(CurseurSuppression(versements_actifs=2, montant_verse=40000000, factures_reglees=1), 7)
        self.assertEqual(len(blocages), 2)
        self.assertIn("40 000 000 F reçus du souscripteur (2 versements)", blocages[0])
        self.assertIn("1 facture réglée", blocages[1])

    def test_droit_dedie_et_motif_obligatoire(self):
        from autorisations.catalogue import DROITS
        from autorisations.garde import REGLES, _regle

        for methode in ("GET", "DELETE"):
            regle, _ = _regle(REGLES, methode, "rafas/conventions/7/suppression/")
            self.assertEqual(regle.droit, "rafas.delete")
        self.assertEqual(_regle(REGLES, "DELETE", "rafas/conventions/7/imports/3/")[0].droit, "rafas.import")
        droit = next(d for d in DROITS if d[0] == "rafas.delete")
        self.assertTrue(droit[3] and droit[4])  # sensible, motif obligatoire

    def test_motif_exige_par_la_vue_meme_avant_l_inscription_du_droit(self):
        from rest_framework.test import APIRequestFactory, force_authenticate

        from . import rafas

        def appeler(**entetes):
            requete = APIRequestFactory().delete("/api/rafas/conventions/7/suppression/", **entetes)
            force_authenticate(requete, user=mock.Mock(is_authenticated=True))
            return rafas.vue_suppression_convention(requete, idconvention=7)

        with mock.patch("autorisations.garde.controler"), mock.patch("autorisations.garde.apres_reponse"), \
                mock.patch.object(rafas, "resume_convention", return_value=None), \
                mock.patch.object(rafas, "supprimer_convention", return_value={"IdConvention": 7}) as supprimer:
            self.assertEqual(appeler().status_code, 428)
            self.assertEqual(appeler(HTTP_X_MOTIF="abc").status_code, 428)
            supprimer.assert_not_called()
            self.assertEqual(appeler(HTTP_X_MOTIF="convention saisie en double").status_code, 200)
            supprimer.assert_called_once_with(7)
