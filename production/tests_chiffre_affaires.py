"""Chiffre d'affaires du cabinet (courtier : commissions et accessoires, demande du 2026-11-12) : assemblage des lectures,
sans base de données."""
from datetime import date

from django.test import SimpleTestCase

from . import views_finance
from .chiffre_affaires import assembler, periode, rafas_exercice, ventiler_reste

EN_COURS = {"debut": date(2026, 1, 1), "au": date(2026, 11, 12), "debut_n1": date(2025, 1, 1), "au_n1": date(2025, 11, 12)}
CLOS = {"debut": date(2025, 1, 1), "au": date(2025, 12, 31), "debut_n1": date(2024, 1, 1), "au_n1": date(2024, 12, 31)}
SANS_RAFAS = {"Lignes": [], "NonReglee": 0.0}
SANS_APPORTEUR = {"Payees": 0.0, "APayer": 0.0}


def acte(annee, mois, commission, accessoires=0, pn=0, nombre=1, comparable=True, ttc=0):
    """Ligne de chiffre_affaires.lire_acquis : actes rangés à l'année et au mois de leur date d'effet."""
    return {"annee": annee, "mois": mois, "comparable": comparable, "nombre": nombre, "commission": commission,
            "accessoires": accessoires, "pn": pn, "ttc": ttc}


def percu(source, jour, montant, produit=1, compagnie=1, effet=None):
    """Somme reçue le « jour » sur un acte qui prend effet le « effet » (le jour même à défaut)."""
    return {"source": source, "jour": jour, "effet": effet or jour, "montant": montant, "idproduit": produit,
            "idcompagnie": compagnie}


def facture_rafas(effet, montant, emission=None, paiement=None, base=0):
    """Ligne de chiffre_affaires.lire_rafas : facture de commission COURTIER, période commençant le « effet »."""
    return {"effet": effet, "emission": emission or effet, "paiement": paiement, "montant": montant, "base": base}


class ChiffreAffairesAcquis(SimpleTestCase):
    def test_commissions_et_accessoires_du_cabinet(self):
        ca = assembler(EN_COURS, [acte(2026, 3, 100_000, 5_000, 400_000, ttc=480_000),
                                  acte(2026, 11, 20_000, 1_000, 100_000, ttc=120_000)], [], SANS_RAFAS, SANS_APPORTEUR)
        self.assertEqual((ca["Total"], ca["Commissions"], ca["Accessoires"]), (126_000, 120_000, 6_000))
        self.assertEqual(ca["TauxMoyen"], 25.2)  # 126 000 sur 500 000 de prime nette
        self.assertEqual(ca["PrimeTtc"], 600_000)
        self.assertEqual(ca["ParMois"][2]["ChiffreAffaires"], 105_000)

    def test_comparaison_a_la_meme_date_de_l_an_dernier(self):
        # Acte de 2025 émis après le 12/11/2025 : pas encore connu à la même date de l'an dernier, mais dans le graphique
        lignes = [acte(2026, 1, 50_000), acte(2025, 1, 30_000), acte(2025, 12, 70_000, comparable=False)]
        ca = assembler(EN_COURS, lignes, [], SANS_RAFAS, SANS_APPORTEUR)
        self.assertEqual(ca["Precedent"], 30_000)
        self.assertEqual(ca["ParMois"][11]["ChiffreAffairesPrecedent"], 70_000)

    def test_mois_a_venir_sans_chiffre(self):
        ca = assembler(EN_COURS, [acte(2026, 1, 10_000)], [], SANS_RAFAS, SANS_APPORTEUR)
        self.assertIsNone(ca["ParMois"][11]["ChiffreAffaires"])
        self.assertIsNone(ca["ParMois"][11]["Percu"])
        self.assertEqual(ca["ParMois"][10]["ChiffreAffaires"], 0)
        clos = assembler(CLOS, [acte(2025, 12, 10_000)], [], SANS_RAFAS, SANS_APPORTEUR)
        self.assertEqual(clos["ParMois"][11]["ChiffreAffaires"], 10_000)

    def test_renouvellement_emis_d_avance(self):
        # Contrat qui prend effet en décembre 2026, déjà émis au 12/11/2026 : chiffre d'affaires 2026, au mois de décembre
        ca = assembler(EN_COURS, [acte(2026, 1, 10_000), acte(2026, 12, 40_000)], [], SANS_RAFAS, SANS_APPORTEUR)
        self.assertEqual(ca["Total"], 50_000)
        self.assertEqual((ca["ParMois"][11]["ChiffreAffaires"], ca["ParMois"][11]["Percu"]), (40_000, 0))
        self.assertEqual(sum(m["ChiffreAffaires"] or 0 for m in ca["ParMois"]), ca["Total"])

    def test_montant_invalide_compte_pour_zero(self):
        ca = assembler(EN_COURS, [acte(2026, 2, float("nan"), 2_000)], [], SANS_RAFAS, SANS_APPORTEUR)
        self.assertEqual(ca["Total"], 2_000)

    def test_rafas_dans_le_chiffre_d_affaires(self):
        rafas = {"Lignes": [facture_rafas(date(2026, 6, 1), 650_000, emission=date(2026, 6, 30), paiement=date(2026, 7, 15),
                                          base=10_000_000),
                            facture_rafas(date(2025, 6, 1), 500_000, emission=date(2025, 6, 30), base=8_000_000)],
                 "NonReglee": 100_000}
        ca = assembler(EN_COURS, [acte(2026, 6, 50_000, pn=200_000)], [], rafas, SANS_APPORTEUR)
        self.assertEqual((ca["Total"], ca["Rafas"], ca["Precedent"]), (700_000, 650_000, 500_000))
        self.assertEqual((ca["RafasFactures"], ca["RafasBase"]), (1, 10_000_000))
        self.assertEqual(ca["TauxMoyen"], 25.0)  # RAFAS à part : pas de prime d'assurance
        self.assertEqual((ca["Percu"]["Rafas"], ca["EnAttente"]["Rafas"]), (650_000, 100_000))
        self.assertEqual(ca["ParMois"][5]["ChiffreAffaires"], 700_000)
        self.assertEqual(ca["ParMois"][5]["Percu"], 650_000)  # au mois de la période facturée, non du règlement

    def test_rafas_de_l_exercice_au_debut_de_la_periode_facturee(self):
        # Période d'octobre à décembre 2025 facturée et réglée en 2026 : chiffre d'affaires et perçu de 2025
        lignes = [facture_rafas(date(2025, 10, 1), 300_000, emission=date(2026, 1, 10), paiement=date(2026, 2, 5))]
        en_2026 = assembler(EN_COURS, [], [], {"Lignes": lignes, "NonReglee": 0.0}, SANS_APPORTEUR)
        self.assertEqual((en_2026["Rafas"], en_2026["Percu"]["Rafas"]), (0, 0))
        clos = {**CLOS, "jour": date(2026, 11, 12), "jour_n1": date(2026, 11, 12)}
        en_2025 = assembler(clos, [], [], {"Lignes": lignes, "NonReglee": 0.0}, SANS_APPORTEUR)
        self.assertEqual((en_2025["Rafas"], en_2025["Percu"]["Rafas"]), (300_000, 300_000))
        self.assertEqual(rafas_exercice(lignes, clos), {"NombreNonReglee": 0, "NonReglee": 0.0, "Reglee": 300_000.0})
        self.assertEqual(rafas_exercice(lignes, {**clos, "jour": date(2026, 1, 31)}),
                         {"NombreNonReglee": 1, "NonReglee": 300_000.0, "Reglee": 0.0})


class ChiffreAffairesPercu(SimpleTestCase):
    def test_sources_et_repartition(self):
        lignes = [percu("Compagnies", date(2026, 4, 2), 80_000, produit=1, compagnie=7),
                  percu("FraisCourtiers", date(2026, 11, 3), 12_500, produit=5, compagnie=29),
                  percu("Reprises", date(2026, 2, 1), 9_000, produit=1, compagnie=7),
                  percu("Compagnies", date(2025, 4, 2), 40_000),
                  # Commission d'un acte de 2025 reçue après le 12/11/2025 : hors de la même date de l'an dernier
                  percu("Compagnies", date(2025, 12, 2), 99_000, effet=date(2025, 3, 1))]
        ca = assembler(EN_COURS, [], lignes, SANS_RAFAS, SANS_APPORTEUR, en_attente={"AReclamer": 15_000, "Reclamees": 5_000})
        self.assertEqual(ca["Percu"], {"Total": 101_500, "Compagnies": 80_000, "FraisCourtiers": 12_500, "Reprises": 9_000, "Rafas": 0})
        self.assertEqual(ca["PercuPrecedent"], 40_000)
        self.assertEqual(ca["PercuParProduit"], {1: 89_000, 5: 12_500})
        self.assertEqual(ca["PercuParCompagnie"], {7: 89_000, 29: 12_500})
        self.assertEqual(ca["ParMois"][3]["Percu"], 80_000)
        self.assertEqual(ca["EnAttente"]["Total"], 20_000)

    def test_commission_rattachee_a_l_exercice_du_contrat(self):
        """Consigne du 2026-12-02 : le chiffre d'affaires suit l'exercice de validité du contrat, et non la date d'encaissement
        de la commission. Contrat du 1er juillet 2025, commission réglée par la compagnie le 10 mars 2026."""
        reglement = [percu("Compagnies", date(2026, 3, 10), 60_000, produit=1, compagnie=7, effet=date(2025, 7, 1))]
        en_2026 = assembler(EN_COURS, [acte(2026, 2, 20_000)], reglement, SANS_RAFAS, SANS_APPORTEUR)
        self.assertEqual((en_2026["Total"], en_2026["Percu"]["Total"]), (20_000, 0))
        self.assertEqual(en_2026["PercuParCompagnie"], {})
        clos = {**CLOS, "jour": date(2026, 11, 12), "jour_n1": date(2026, 11, 12)}
        en_2025 = assembler(clos, [acte(2025, 7, 60_000)], reglement, SANS_RAFAS, SANS_APPORTEUR)
        self.assertEqual((en_2025["Total"], en_2025["Percu"]["Total"]), (60_000, 60_000))
        self.assertEqual(en_2025["ParMois"][6]["Percu"], 60_000)  # au mois de l'effet du contrat
        self.assertEqual(en_2025["PercuParCompagnie"], {7: 60_000})

    def test_reglement_apres_le_jour_ignore(self):
        # Situation au 12/11/2026 : un règlement daté après ce jour n'est pas encore perçu
        ca = assembler(EN_COURS, [], [percu("Compagnies", date(2026, 12, 20), 5_000, effet=date(2026, 3, 1))],
                       SANS_RAFAS, SANS_APPORTEUR)
        self.assertEqual(ca["Percu"]["Total"], 0)

    def test_net_des_apporteurs(self):
        ca = assembler(EN_COURS, [acte(2026, 5, 300_000)], [], SANS_RAFAS, {"Payees": 25_000, "APayer": 50_000})
        self.assertEqual((ca["Apporteurs"]["Total"], ca["Net"]), (75_000, 225_000))

    def test_periode_completee(self):
        p = periode(EN_COURS)
        self.assertEqual((p["fin"], p["fin_n1"], p["jour"], p["jour_n1"]),
                         (date(2026, 12, 31), date(2025, 12, 31), date(2026, 11, 12), date(2025, 11, 12)))
        self.assertEqual(periode({**CLOS, "jour": date(2026, 11, 12)})["jour"], date(2026, 11, 12))


def quittance(ca, exercice=True, encaisse=0, lephare=None, reverse=0, paye=0, payee=0, reclamations=(), oreole=False,
              reprise=False, ttc=0, direct=0):
    """Ligne de chiffre_affaires.lire_reste : commission de la quittance et où en est sa prime, situation au jour."""
    return {"ca": ca, "exercice": exercice, "oreole": oreole, "reprise_percue": reprise, "primettc": ttc, "encaisse": encaisse,
            "encaisse_lephare": encaisse if lephare is None else lephare, "encaisse_direct": direct, "reverse": reverse, "reverse_paye": paye,
            "payee": payee, "reclamations": list(reclamations)}


class ResteAPercevoir(SimpleTestCase):
    """Demande du 2026-11-24 : le cadre reprend l'écran Reversements aux compagnies, la commission rangée à l'étape où attend sa
    prime ; chiffre d'affaires de l'exercice = déjà perçu sur ses actes + reste à percevoir (exercice : date d'effet de
    l'acte, consigne du 2026-12-02)."""

    LIGNES = [
        quittance(10_000),                                                              # prime à encaisser
        quittance(20_000, encaisse=100_000),                                            # encaissée, à reverser
        quittance(15_000, encaisse=100_000, direct=100_000),                            # payée à la compagnie : réclamation directe
        quittance(12_000, encaisse=100_000, direct=40_000),                             # en partie au cabinet : à reverser
        quittance(30_000, encaisse=100_000, reverse=100_000),                           # bordereau émis, paiement à saisir
        quittance(40_000, encaisse=100_000, reverse=40_000, paye=40_000),               # acompte reversé : commission due
        quittance(50_000, encaisse=100_000, reverse=100_000, paye=100_000, payee=20_000, reclamations=[7]),
        quittance(60_000, encaisse=200_000, reverse=200_000, paye=200_000, payee=60_000, reclamations=[8]),  # payée
        quittance(70_000, encaisse=300_000, lephare=0),                                 # encaissée sous URANUS
        quittance(80_000, oreole=True, ttc=1_000_000, encaisse=250_000),                # Oreole Santé : 1/4 gardé
        quittance(5_000, reprise=True),                                                 # reprise, commission perçue
        quittance(9_000, exercice=False, encaisse=50_000),                              # antérieur à reverser
        quittance(4_000, exercice=False, encaisse=50_000, reverse=50_000, paye=50_000),  # antérieur à réclamer
        quittance(3_000, exercice=False, encaisse=50_000, lephare=0),                   # antérieur sous URANUS : à part
    ]
    RAFAS = {"Lignes": [], "NonReglee": 9_999, "Periode": {"NombreNonReglee": 1, "NonReglee": 6_500, "Reglee": 1_000}}

    def test_etapes_de_la_prime(self):
        r = ventiler_reste(self.LIGNES, self.RAFAS)
        self.assertEqual(r["AEncaisser"], {"Nombre": 2, "Montant": 70_000})  # 10 000 + 3/4 des 80 000 d'Oreole Santé
        self.assertEqual(r["AReverser"], {"Nombre": 2, "Montant": 32_000})
        self.assertEqual(r["ADirect"], {"Nombre": 1, "Montant": 15_000})
        self.assertEqual(r["BordereauxAPayer"], {"Nombre": 1, "Montant": 30_000})
        self.assertEqual(r["AReclamer"], {"Nombre": 1, "Montant": 40_000})
        self.assertEqual(r["Reclamees"], {"Nombre": 1, "Montant": 30_000, "Bordereaux": 1})  # bordereau 8 payé en entier
        self.assertEqual(r["EncaisseesUranus"], {"Nombre": 1, "Montant": 70_000})
        self.assertEqual(r["Rafas"], {"Nombre": 1, "Montant": 6_500})
        self.assertEqual(r["Total"], 293_500)
        self.assertEqual(r["DejaPercu"], 106_000)  # 20 000 + 60 000 payés, 20 000 Oreole Santé, 5 000 reprise, 1 000 RAFAS

    def test_chiffre_d_affaires_egal_au_percu_plus_le_reste(self):
        actes = [acte(2026, 3, sum(l["ca"] for l in self.LIGNES if l["exercice"]))]
        rafas = {**self.RAFAS, "Lignes": [facture_rafas(date(2026, 5, 2), 6_500),
                                          facture_rafas(date(2026, 5, 2), 1_000, paiement=date(2026, 6, 1))]}
        ca = assembler(EN_COURS, actes, [], rafas, SANS_APPORTEUR, en_attente={}, reste=self.LIGNES)
        self.assertEqual(ca["ResteAPercevoir"]["DejaPercu"] + ca["ResteAPercevoir"]["Total"], ca["Total"])

    def test_anterieurs_hors_total(self):
        r = ventiler_reste(self.LIGNES)
        self.assertEqual(r["Anterieurs"]["Nombre"], 2)
        self.assertEqual(r["Anterieurs"]["Montant"], 13_000)
        self.assertEqual((r["Anterieurs"]["AReverser"]["Montant"], r["Anterieurs"]["AReclamer"]["Montant"]), (9_000, 4_000))
        self.assertEqual(r["Rafas"], {"Nombre": 0, "Montant": 0})

    def test_sans_lecture_du_reste(self):
        ca = assembler(EN_COURS, [acte(2026, 3, 10_000)], [], SANS_RAFAS, SANS_APPORTEUR)
        self.assertNotIn("ResteAPercevoir", ca)


def ligne_commission(id_reclamation, date_reclamation, due, payee=0):
    return {"IdReclamation": id_reclamation, "DateReclamation": date_reclamation, "CommissionDue": due,
            "CommissionPayee": payee, "Reste": max(due - payee, 0)}


class CumulReclamations(SimpleTestCase):
    """Cadre « Reste à percevoir » (demande du 2026-11-20) : réclamations de commission cumulées de l'exercice, payées comprises."""

    LIGNES = [
        ligne_commission(7, "2026-03-10", 100_000, payee=100_000),   # réclamation de mars, payée
        ligne_commission(9, "2026-10-02", 40_000, payee=15_000),     # réclamation d'octobre, deux quittances
        ligne_commission(9, "2026-10-02", 60_000),
        ligne_commission(4, "2025-12-15", 80_000),                   # exercice précédent
        ligne_commission(None, None, 25_000),                        # pas encore réclamée
    ]

    def test_cumul_de_l_exercice(self):
        cumul = views_finance.cumul_reclamations(self.LIGNES, date(2026, 1, 1), date(2026, 11, 20))
        self.assertEqual(cumul, {"Montant": 200_000, "Payees": 115_000, "Reste": 85_000, "Nombre": 2})

    def test_exercice_clos(self):
        cumul = views_finance.cumul_reclamations(self.LIGNES, date(2025, 1, 1), date(2025, 12, 31))
        self.assertEqual(cumul, {"Montant": 80_000, "Payees": 0, "Reste": 80_000, "Nombre": 1})

    def test_borne_au_jour(self):
        cumul = views_finance.cumul_reclamations(self.LIGNES, date(2026, 1, 1), date(2026, 9, 30))
        self.assertEqual((cumul["Montant"], cumul["Nombre"]), (100_000, 1))
