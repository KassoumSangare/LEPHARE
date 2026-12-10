"""Branche RAFAS (demande du 2026-11-10) : lecture des fichiers du gestionnaire, analyse, contrôles et budget. Sans base de données.
Le moteur a été vérifié sur les fichiers réels contre l'étude « RAPPORT COMPLET EXAT FEVRIER-JUIN 2026 » (effectif 2 994, 1 228 consommants,
7 741 actes, 64 900 184 F, mouvements 2 762 / 2 890 / 232 / 128, comparatif 2025 : 43 242 265 F)."""

import datetime as dt
import io
from decimal import Decimal as D

from django.test import SimpleTestCase
from openpyxl import Workbook

from .rafas import (ENTIER_MAX, MOTIF_FACTURE, _date_saisie, _entier, alertes_fonds, annoter_entites, appel_conseille, budget, budget_ajuste, code_college,
                    code_entite_facture, colleges_proposes, cotisations_existantes, entite_college, entite_connue, entite_de, familles_ajustees, fraction_restante, historique_fonds, liste_entites, montant_mouvement,
                    montants_fonds, mois_entre, nom_police, numero_facture_appel, periode_proposee)
from .rafas_analyse import Contexte, analyser, tranche
from .rafas_lecture import (ErreurRafas, categorie_depuis_college, lire_classeur, mois_cloture, proposer_college, repartir_sinistres,
                            situation_depuis_nom, zone_depuis_college)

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
        # Collèges du fichier, tels qu'il les liste (demande du 2026-12-10), avec l'entité de leur police
        self.assertEqual([(c["libelle"], c["entite"], c["familles"], c["beneficiaires"]) for c in colleges],
                         [("COLLEGE EXAT (CADRES-ABIDJAN) - 80% CI FAMILL", "EXAT AGRICULTURE", 1, 1),
                          ("COLLEGE EXAT (AM/O-SAN PEDRO) - 80% CI FAMILL", "EXAT AGRICULTURE", 1, 2),
                          ("COLLEGE EXAT (AM/O-SASSANDRA) - 80% CI FAMILL", "EXAT AGRICULTURE", 1, 1),
                          ("COLLEGE CLUB SAINT MICHEL - 80% FAMILLE", "CLUB SAINT MICHEL", 1, 1)])
        self.assertEqual({l["code_college"]: (l["college_libelle"], l["zone"]) for l in liens}[1437], ("COLLEGE EXAT (AM/O-SASSANDRA) - 80% CI FAMILL", "SASSANDRA"))
        # Même libellé sous deux codes du gestionnaire : un seul collège
        double = colleges_proposes(beneficiaires + [b(727000401, 1499, "COLLEGE EXAT (AM/O-SAN PEDRO)  - 80% CI FAMILL", amo)], [], dt.date(2026, 9, 30))[0]
        self.assertEqual(len(double), 4)
        self.assertEqual(double[1]["codes"], [1436, 1499])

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

    def test_colonnes_groupees(self):
        from .consommations_graphiques import groupees
        image = groupees(["Assuré", "Conjoint(e)", "Enfant"], [("2025", [1051, 560, 1307]), ("2026", [1087, 595, 1380])])
        self.assertEqual(image[1:4], b"PNG")
        self.assertIsNone(groupees([], [("2025", [])]))
        self.assertIsNone(groupees(["Assuré"], [("2025", [0])]))

