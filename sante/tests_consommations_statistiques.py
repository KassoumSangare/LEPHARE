"""État détaillé des consommations Oreole Santé et fichier statistique (consommations_statistiques.py, demande du 2026-12-02). Sans base de données.
Les cas reprennent la feuille 2IST du classeur ENTREPRISES_STATISTIQUES AU 31-10-2026 et les feuilles des particuliers."""

import datetime as dt
import io
from collections import Counter
from decimal import Decimal

from django.test import SimpleTestCase
from openpyxl import Workbook, load_workbook

from .consommations_statistiques import (
    CGA, ENTREPRISE, PARTICULIER, _feuille_particulier, _feuille_societe, _nom_feuille, appliquer, construire, formule_bareme, mois_couverts,
    nature_souscripteur, option_famille, prime_famille, rapprocher, ressemblance, retenir, taux_bareme,
)
from .excel_resultats import Resultats


def relire_sans_recalcul(classeur, resultats):
    """Classeur enregistré puis relu comme Excel en mode protégé : formules, et résultats enregistrés sans recalcul."""
    flux = io.BytesIO()
    classeur.save(flux)
    contenu = resultats.inscrire(flux.getvalue())
    return load_workbook(io.BytesIO(contenu)), load_workbook(io.BytesIO(contenu), data_only=True)


def formules_sans_resultat(formules, valeurs):
    return [f"{ws.title}!{c.coordinate}" for ws in formules.worksheets for ligne in ws.iter_rows() for c in ligne
            if isinstance(c.value, str) and c.value.startswith("=") and valeurs[ws.title][c.coordinate].value is None]

ARRETE = dt.date(2026, 10, 31)
D = Decimal


def famille(idadherent, nom, matricule, partsante="423300", partia="0", partafa="0", offre_ia="6000", offre_afa="7500", iddevis=1, adhesion=None, **autres):
    f = {"iddevis": iddevis, "idadherent": idadherent, "assure": nom, "matricule": matricule, "adhesion": adhesion, "sortie": None, "code_offre": "E436",
         "offre": "Entreprises 436 800", "offre_ia": D(offre_ia), "offre_afa": D(offre_afa), "personnes": 1, "partsante": D(partsante), "partia": D(partia),
         "partafa": D(partafa), "surprimeage": D(0), "surprimeaffection": D(0), "montantcartes": D(0), "montantreduction": D(0), "sens": "R", "affilies": 1}
    f.update(autres)
    return f


def package(iddevis, client="2IST", idcontrat: "int | None" = 10, police="2900125261093D", acte="AFN", idclient=1, statut="ACTIVE", typepersonne=None, ia=None, afa=None):
    return {"iddevis": iddevis, "acte": acte, "iddevis_ia": ia, "iddevis_afa": afa, "numerodevis": f"D{iddevis}", "idclient": idclient, "statut": statut,
            "effet_devis": dt.date(2026, 1, 1), "echeance_devis": dt.date(2026, 12, 31), "idcontrat": idcontrat, "numeropolice": police if idcontrat else None,
            "effet_contrat": dt.date(2026, 1, 1) if idcontrat else None, "echeance_contrat": dt.date(2026, 12, 31) if idcontrat else None,
            "client": client, "typepersonne": typepersonne}


def prestation(matricule, montant, police="2IST", garant="OREOLE", college="OPTION 3", beneficiaire=None, cloture=dt.date(2026, 10, 31)):
    return {"matricule_assure": matricule, "matricule_beneficiaire": beneficiaire or matricule, "garant": garant, "police": police, "college": college,
            "mt_rembourse": D(montant), "date_cloture": cloture}


class Regles(SimpleTestCase):
    def test_bareme_des_classeurs(self):
        self.assertIsNone(taux_bareme(None))
        attendus = [("0.5409", "0"), ("0.7377", "0.30"), ("0.9273", "0.40"), ("1.20", "0.50"), ("1.2676", "0.80"), ("1.355", "0.80"), ("1.36", "1"), ("2.9255", "1")]
        for sp, taux in attendus:
            self.assertEqual(taux_bareme(D(sp)), D(taux), sp)

    def test_formule_bareme_identique_au_classeur(self):
        self.assertEqual(formule_bareme("K4"), '=IF(K4<71%,"0%",IF(K4<86%,"30%",IF(K4<101%,"40%",IF(K4<121%,"50%",IF(K4<136%,"80%","100%")))))')

    def test_mois_couverts(self):
        self.assertEqual(mois_couverts(dt.date(2026, 1, 1), ARRETE), D(10))
        self.assertEqual(mois_couverts(dt.date(2026, 2, 1), ARRETE), D(9))            # DRUIDE : =F7/12*9
        self.assertEqual(mois_couverts(dt.date(2026, 1, 1), dt.date(2026, 12, 31)), D(12))
        self.assertEqual(mois_couverts(dt.date(2026, 1, 15), ARRETE), D("9.53"))      # mois entamé au prorata
        self.assertEqual(mois_couverts(dt.date(2026, 11, 1), ARRETE), D(0))
        self.assertEqual(mois_couverts(None, ARRETE), D(0))

    def test_nature(self):
        self.assertEqual(nature_souscripteur("LES HIRONDELLES CGA", None, set(), [], ["SAMASSI YOUSSOUF", "AMAN OI AMAN"]), CGA)
        self.assertEqual(nature_souscripteur("GEFICI", None, {"OREOLE CGA"}, ["GEFICI"], ["X Y"]), CGA)
        self.assertEqual(nature_souscripteur("2IST", None, {"OREOLE"}, ["2IST"], ["A B", "C D"]), ENTREPRISE)
        self.assertEqual(nature_souscripteur("TEHUA BANH", None, {"OREOLE"}, ["OREOLE SANTE"], ["TEHUA BANH"]), PARTICULIER)
        self.assertEqual(nature_souscripteur("KONE ABDOUL", None, set(), ["OREOLE SANTE PLUS"], ["KONE ABDOUL"]), PARTICULIER)
        # Sans relevé : une seule famille au nom du souscripteur
        self.assertEqual(nature_souscripteur("MME KOFFI EPSE BOSSON MELANIE", None, set(), [], ["BOSSON MELANIE"]), PARTICULIER)
        self.assertEqual(nature_souscripteur("SOCIETE X", None, set(), [], ["KOUAME PAUL"]), ENTREPRISE)
        self.assertEqual(nature_souscripteur("DUPONT", 1, set(), [], ["A", "B"]), PARTICULIER)
        self.assertEqual(nature_souscripteur("SIC", 2, set(), [], ["SIC SIC"]), ENTREPRISE)

    def test_option(self):
        self.assertEqual(option_famille(Counter({"OPTION 3": 5, "PHARMACIE DEPLAFONNE": 1}), "E840", ""), "3")
        self.assertEqual(option_famille(Counter(), "E840", "Entreprises 840 000"), "1")
        self.assertEqual(option_famille(Counter(), "E264", "Entreprise 264 000"), "Entreprise 264 000")

    def test_prime_police_reprise_sans_volets(self):
        # 2IST 2026 : cotisation enregistrée = part Santé 423 300 ; PRIME 2026 = 436 800 (- 6 000 - 7 500 dans le classeur)
        p = prime_famille(famille(1, "A", "1"), sans_volets=True)
        self.assertEqual((p["prime"], p["ia"], p["afa"], p["sante"], p["base"], p["majoration"]), (D(436800), D(6000), D(7500), D(423300), D(436800), D(0)))
        # Package avec volets : parts enregistrées seules, cartes exclues de la prime
        p = prime_famille(famille(1, "A", "1", partsante="431500", partia="6000", partafa="0", montantcartes=D(8200)), sans_volets=False)
        self.assertEqual((p["prime"], p["ia"], p["afa"], p["sante"]), (D(429300), D(6000), D(0), D(423300)))
        # Surprime d'âge et majoration de la famille : colonne MAJORATION OU SURPRIME ; réduction : en moins
        p = prime_famille(famille(1, "A", "1", partsante="485000", surprimeage=D(40000), montantreduction=D(21700), sens="M"), sans_volets=True)
        self.assertEqual((p["prime"], p["majoration"], p["base"]), (D(498500), D(61700), D(436800)))
        p = prime_famille(famille(1, "A", "1", partsante="400000", montantreduction=D(23300)), sans_volets=True)
        self.assertEqual(p["majoration"], D(-23300))


class Etats(SimpleTestCase):
    def donnees_2ist(self):
        pkg = package(1)
        ren = {"idcontratbase": 10, "iddevis": 2, "iddevis_ia": 20, "iddevis_afa": 21, "numerodevis": "D2"}
        familles = {
            1: [famille(794, "LOUKOU KOUADIO FRANCIS", "2400367"), famille(798, "DJETTI LOU FRANCOISE", "2400398"),
                famille(795, "ZAMBLE LOU GONEZIE IRENE", "2400380"), famille(797, "AHONZO AHONZO SAMUEL", "2400396", partsante="634950")],
            2: [famille(1536, "DJETTI LOU FRANCOISE", "2400398", partsante="423300", partia="6000", partafa="7500", iddevis=2),
                famille(1535, "ZAMBLE LOU GONEZIE IRENE", "2400380", partsante="634950", partia="6000", partafa="7500", iddevis=2)],
        }
        etats = retenir([pkg])
        etats[0].update({"Renouvellement": ren, "Resiliation": None})
        prestations = [prestation(2400367, "190816", beneficiaire=1), prestation(2400367, "0", beneficiaire=2), prestation(2400398, "26480"),
                       prestation(2400380, "622969"), prestation(2508346, "0", college="OPTION 3"), prestation(2508346, "12000", cloture=dt.date(2026, 5, 31)),
                       prestation(1983630, "350264", police="OREOLE SANTE")]
        return etats, familles, prestations

    def test_etat_2ist(self):
        etats, familles, prestations = self.donnees_2ist()
        resultat, non_rattachees = construire(etats, familles, prestations, {2400398: 3}, ARRETE)
        self.assertEqual(len(resultat), 1)
        e = appliquer(resultat[0])
        self.assertEqual((e["Nature"], e["PoliceGestionnaire"], e["Cle"]), (ENTREPRISE, "2IST", "P2900125261093D"))
        lignes = {l["Assure"]: l for l in e["Lignes"]}
        loukou = lignes["LOUKOU KOUADIO FRANCIS"]
        # =G4-6000-7500, =H4/12*10, =J4/I4 : 423 300, 352 750, 54,09 %, barème 0 %
        self.assertEqual((loukou["Prime"], loukou["PrimeSante"], loukou["PrimeSantePeriode"], loukou["Depenses"]), (D(436800), D(423300), D(352750), D(190816)))
        self.assertEqual(round(loukou["SP"], 4), D("0.5409"))
        self.assertEqual((loukou["Beneficiaires"], loukou["Option"], loukou["Sortie"], loukou["PrimeSuivanteRetenue"]), (2, "3", True, D(0)))
        # Effectif du gestionnaire : nombre de bénéficiaires ; renouvellement à la même prime
        djetti = lignes["DJETTI LOU FRANCOISE"]
        self.assertEqual((djetti["Beneficiaires"], djetti["TauxCommercial"], djetti["PrimeSuivanteRetenue"]), (3, D(0), D(436800)))
        # Renouvellement majoré : taux commercial déduit, prime 2027 reprise au franc près
        zamble = lignes["ZAMBLE LOU GONEZIE IRENE"]
        self.assertEqual((zamble["PrimeSuivanteRetenue"], zamble["Montant"]), (D(648450), D(211650)))
        self.assertEqual(taux_bareme(zamble["SP"]), D(1))
        # Famille du gestionnaire absente du contrat : sans prime, ses dépenses comptent
        absente = lignes["MATRICULE 2508346"]
        self.assertTrue(absente["HorsContrat"])
        self.assertEqual((absente["Depenses"], absente["Prime"], absente["SP"]), (D(12000), None, None))
        t = e["Totaux"]
        self.assertEqual((t["Familles"], t["Sorties"], t["HorsContrat"], t["Depenses"]), (5, 2, 1, D(190816 + 26480 + 622969 + 12000)))
        self.assertEqual(t["PrimeSuivante"], D(436800 + 648450))
        # Particulier de la police OREOLE SANTE : sans contrat ici
        self.assertEqual(non_rattachees, [{"Garant": "OREOLE", "Police": "OREOLE SANTE", "Familles": 1, "Depenses": D(350264)}])

    def test_ressemblance_des_noms(self):
        self.assertEqual(ressemblance("DJETTI BI GBAE SEVERIN", "DJETI BI GBAE SEVERIN"), 1)
        self.assertEqual(ressemblance("KRA KONAN", "KRA KONAN"), 1)
        self.assertEqual(ressemblance("MME KOFFI EPSE BOSSON MELANIE", "BOSSON MELANIE"), 1)
        self.assertEqual(ressemblance("YAO KONAN MAXIME", "KRA KONAN"), 0)  # un seul mot commun

    def test_matricule_rapproche_par_l_effectif(self):
        # 2IST : DJETTI BI GBAE SEVERIN enregistré sous 2400390, inconnu du gestionnaire ; ses dépenses sont sous 2508346 (effectif : DJETI)
        etats, familles, prestations = self.donnees_2ist()
        familles[1].append(famille(799, "DJETTI BI GBAE SEVERIN", "2400390"))
        prestations.append(prestation(2508346, "1019957", cloture=dt.date(2026, 9, 30)))
        principaux = {2508346: "DJETI BI GBAE SEVERIN", 2400367: "LOUKOU KOUADIO FRANCIS", 2600001: "KOUAME PAUL"}
        connus = set(principaux) | {2400398, 2400380, 2400396}
        rapprochements = rapprocher(etats, familles, prestations, principaux, connus)
        self.assertEqual(rapprochements, {("P2900125261093D", 2400390): 2508346})
        e = appliquer(construire(etats, familles, prestations, {}, ARRETE, rapprochements, principaux)[0][0])
        lignes = {l["Assure"]: l for l in e["Lignes"]}
        djetti = lignes["DJETTI BI GBAE SEVERIN"]
        self.assertEqual((djetti["Depenses"], djetti["MatriculeGestionnaire"], djetti["Matricule"]), (D(1031957), "2508346", "2400390"))
        self.assertEqual(taux_bareme(djetti["SP"]), D(1))
        self.assertFalse(any(l["HorsContrat"] for l in e["Lignes"]))
        self.assertIsNone(lignes["LOUKOU KOUADIO FRANCIS"]["MatriculeGestionnaire"])
        # Sans rapprochement : la famille du gestionnaire reste absente du contrat, sous le nom de l'effectif
        e = appliquer(construire(etats, familles, prestations, {}, ARRETE, {}, principaux)[0][0])
        self.assertIn("DJETI BI GBAE SEVERIN", {l["Assure"] for l in e["Lignes"] if l["HorsContrat"]})

    def test_rapprochement_ambigu_ou_inutile(self):
        etats, familles, prestations = self.donnees_2ist()
        familles[1].append(famille(799, "DJETTI BI GBAE SEVERIN", "2400390"))
        # Deux assurés principaux de même nom dans l'effectif : aucun choix
        self.assertEqual(rapprocher(etats, familles, prestations, {2508346: "DJETI BI GBAE SEVERIN", 2508999: "DJETTI BI GBAE SEVERIN"}, set()), {})
        # Matricule enregistré connu du gestionnaire : rien à rapprocher ; sans effectif nominatif non plus
        self.assertEqual(rapprocher(etats, familles, prestations, {2508346: "DJETI BI GBAE SEVERIN"}, {2400390}), {})
        self.assertEqual(rapprocher(etats, familles, prestations, {}, set()), {})

    def test_taux_commercial_saisi(self):
        etats, familles, prestations = self.donnees_2ist()
        e = appliquer(construire(etats, familles, prestations, {}, ARRETE)[0][0], {"P2900125261093D-798": "0.10", "P2900125261093D-795": "abc"})
        lignes = {l["Assure"]: l for l in e["Lignes"]}
        self.assertEqual((lignes["DJETTI LOU FRANCOISE"]["Montant"], lignes["DJETTI LOU FRANCOISE"]["PrimeSuivanteRetenue"]), (D(43680), D(480480)))
        self.assertEqual(lignes["ZAMBLE LOU GONEZIE IRENE"]["PrimeSuivanteRetenue"], D(648450))     # saisie illisible : taux d'origine

    def test_sans_renouvellement_prime_suivante_egale(self):
        etats, familles, prestations = self.donnees_2ist()
        etats[0]["Renouvellement"] = None
        e = appliquer(construire(etats, familles, prestations, {}, ARRETE)[0][0])
        self.assertFalse(any(l["Sortie"] for l in e["Lignes"]))
        self.assertEqual(e["Totaux"]["PrimeSuivante"], e["Totaux"]["Prime"])

    def test_retenir_police_emise_avant_devis(self):
        paquets = [package(5, client="ATM", idcontrat=None, idclient=7), package(6, client="ATM", idcontrat=11, police="P2", idclient=7),
                   package(8, client="TEHUA", idcontrat=None, idclient=9), package(9, client="TEHUA", idcontrat=None, idclient=9),
                   package(12, client="VIEUX", idcontrat=None, idclient=3, statut="ARCHIVE")]
        etats = retenir(paquets)
        self.assertEqual(sorted((e["Cle"], e["Base"]["iddevis"]) for e in etats), [("D9", 9), ("PP2", 6)])

    def test_devis_en_double_d_une_police_emise_ecarte(self):
        paquets = [package(1, client="SPECIALISTE DU CHANGE", idcontrat=10, idclient=1), package(2, client="LES SPECIALISTES DU CHANGE", idcontrat=None, idclient=2)]
        etats = retenir(paquets)
        for e in etats:
            e.update({"Renouvellement": None, "Resiliation": None})
        familles = {1: [famille(1, "DABO", "11"), famille(2, "YAO", "12")], 2: [famille(3, "DABO", "11", iddevis=2), famille(4, "YAO", "12", iddevis=2)]}
        resultat, _ = construire(etats, familles, [prestation(11, "1000", police="LES SPECIALISTES DU CHANGE")], {}, ARRETE)
        self.assertEqual([e["Nom"] for e in resultat], ["SPECIALISTE DU CHANGE"])

    def test_option_par_defaut_de_l_etat(self):
        etats = retenir([package(1, client="LES HIRONDELLES CGA")])
        etats[0].update({"Renouvellement": None, "Resiliation": None})
        familles = {1: [famille(1, "AMAN", "1"), famille(2, "SAMASSI", "2", code_offre="E264", offre="Entreprise 264 000")]}
        resultat, _ = construire(etats, familles, [prestation(1, "1000", police="CGA LES HIRONDELLES", garant="OREOLE CGA")], {}, ARRETE)
        self.assertEqual([l["Option"] for l in resultat[0]["Lignes"]], ["3", "3"])
        self.assertEqual(resultat[0]["Nature"], CGA)


class Export(SimpleTestCase):
    def etat(self, nature, lignes):
        e = {"Nom": "2IST", "Nature": nature, "Debut": dt.date(2026, 1, 1), "Lignes": lignes}
        return appliquer(e)

    def ligne(self, cle, nom, prime, depenses, sortie=False, hors=False, option="3"):
        if hors:
            return {"Cle": cle, "Assure": nom, "Matricule": "9", "Beneficiaires": 2, "Option": option, "PrimeBase": None, "Majoration": None, "Prime": None,
                    "PartIA": None, "PartAFA": None, "PrimeSante": None, "Mois": None, "PrimeSantePeriode": None, "Depenses": D(depenses), "HorsContrat": True,
                    "Sortie": False, "PrimeSuivante": None, "TauxCommercial": None}
        sante = D(prime) - 13500
        return {"Cle": cle, "Assure": nom, "Matricule": "1", "Beneficiaires": 4, "Option": option, "PrimeBase": D(prime), "Majoration": D(0), "Prime": D(prime),
                "PartIA": D(6000), "PartAFA": D(7500), "PrimeSante": sante, "Mois": D(10), "PrimeSantePeriode": sante * 10 / 12, "Depenses": D(depenses),
                "HorsContrat": False, "Sortie": sortie, "PrimeSuivante": None, "TauxCommercial": D("0.5") if sortie else D(0)}

    def test_feuille_societe_au_modele(self):
        e = self.etat(ENTREPRISE, [self.ligne("a", "LOUKOU", 436800, 190816, sortie=True), self.ligne("b", "DJETTI", 436800, 26480),
                                   self.ligne("c", "MATRICULE 9", 0, 5000, hors=True)])
        ws = Workbook().worksheets[0]
        _feuille_societe(ws, e, ARRETE)
        self.assertEqual(ws["A1"].value, "ETAT DETAILLE DES CONSOMMATIONS AU 31/10/2026 P/C 2IST")
        self.assertEqual([ws.cell(3, c).value for c in (7, 9, 16, 19, 20)],
                         ["PRIME 2026", "PRIME SANTE AU 31/10/2026", "PRIME TOTALE DE LA PERIODE DU 01-01 AU 31/10/2026", "PRIME 2027", "OBSERVATIONS"])
        self.assertEqual((ws["G4"].value, ws["H4"].value, ws["I4"].value, ws["K4"].value), ("=E4+F4", "=G4-6000-7500", "=H4/12*10", "=IF(I4>0,J4/I4,0)"))
        self.assertEqual((ws["M4"].value, ws["N4"].value, ws["S4"].value, ws["T4"].value), (0.5, "=G4*M4", 0, "Sortie au renouvellement"))
        self.assertEqual((ws["S5"].value, ws["J6"].value, ws["H6"].value, ws["T6"].value), ("=G5+N5", 5000, None, "Absente du contrat"))
        self.assertEqual((ws["A7"].value, ws["H7"].value, ws["O4"].value, ws["R4"].value), ("TOTAL", "=SUM(H4:H6)", "=H7", "=IF(P4>0,Q4/P4,0)"))
        fusions = {str(r) for r in ws.merged_cells.ranges}
        self.assertTrue({"A1:T1", "D4:D6", "O4:O6", "P4:P6", "Q4:Q6", "R4:R6", "A7:B7"} <= fusions)

    def test_feuille_particulier_au_modele(self):
        e = self.etat(PARTICULIER, [self.ligne("a", "TEHUA APPOLINAIRE", 2920615, 838108)])
        e["Nom"] = "TEHUA"
        ws = Workbook().worksheets[0]
        _feuille_particulier(ws, e, ARRETE)
        self.assertEqual(ws["A1"].value, "ETAT DETAILLE DES CONSOMMATIONS AU 31/10/2026 / TEHUA")
        self.assertEqual(ws.max_column, 13)
        self.assertEqual([ws.cell(3, c).value for c in (5, 6, 13)], ["NOUVELLE PRIME 2026", "PRIME SANTE", "PRIME  2027"])
        self.assertEqual((ws["E4"].value, ws["F4"].value, ws["G4"].value, ws["L4"].value, ws["M4"].value),
                         (2920615, "=E4-6000-7500", "=F4/12*10", "=E4*K4", "=E4+L4"))
        self.assertEqual((ws["A5"].value, ws["E5"].value, ws["I5"].value), ("TOTAL", "=SUM(E4:E4)", "=IF(G5>0,H5/G5,0)"))

    def test_primes_lisibles_sans_recalcul(self):
        """Fichier téléchargé depuis le serveur, ouvert en mode protégé (aucun recalcul) : chaque formule porte son résultat."""
        e = self.etat(ENTREPRISE, [self.ligne("a", "LOUKOU", 436800, 190816, sortie=True), self.ligne("b", "DJETTI", 436800, 400000),
                                   self.ligne("c", "MATRICULE 9", 0, 5000, hors=True)])
        p = self.etat(PARTICULIER, [self.ligne("d", "TEHUA APPOLINAIRE", 2920615, 838108)])
        classeur, resultats = Workbook(), Resultats()
        classeur.remove(classeur.worksheets[0])
        _feuille_societe(classeur.create_sheet("2IST"), e, ARRETE, resultats)
        _feuille_particulier(classeur.create_sheet("TEHUA"), p, ARRETE, resultats)
        formules, valeurs = relire_sans_recalcul(classeur, resultats)
        self.assertEqual(formules_sans_resultat(formules, valeurs), [])
        self.assertEqual(formules["2IST"]["G4"].value, "=E4+F4")
        s = valeurs["2IST"]
        # Prime 436 800, part santé 423 300 (IA 6 000 et AFA 7 500), 10 mois : 352 750 ; famille sortante : majoration 50 %, prime 2027 à 0
        self.assertEqual([s[f"{c}4"].value for c in "GHINS"], [436800, 423300, 352750, 218400, 0])
        self.assertEqual([s[f"{c}5"].value for c in "GHINS"], [436800, 423300, 352750, 0, 436800])
        self.assertAlmostEqual(s["K4"].value, 190816 / 352750)
        self.assertEqual((s["L4"].value, s["L5"].value), ("0%", "50%"))
        self.assertEqual([s[f"{c}7"].value for c in "CEFGHIJNS"], [10, 873600, 0, 873600, 846600, 705500, 595816, 218400, 436800])
        self.assertEqual([s[f"{c}4"].value for c in "OPQ"], [846600, 705500, 595816])
        self.assertAlmostEqual(s["R4"].value, 595816 / 705500)
        self.assertAlmostEqual(s["K7"].value, 595816 / 705500)
        t = valeurs["TEHUA"]
        self.assertEqual([t[f"{c}4"].value for c in "EFHJLM"], [2920615, 2907115, 838108, "0%", 0, 2920615])
        self.assertAlmostEqual(t["G4"].value, 2907115 / 12 * 10, places=4)
        self.assertEqual([t[f"{c}5"].value for c in "EFHM"], [2920615, 2907115, 838108, 2920615])
        self.assertAlmostEqual(t["I5"].value, 838108 / (2907115 / 12 * 10))

    def test_nom_de_feuille(self):
        pris = set()
        self.assertEqual(_nom_feuille("PHARMACIE ET LABORATOIRE LONGCHAMP SARL", pris), "PHARMACIE ET LABORATOIRE LONGCH")
        self.assertEqual(_nom_feuille("PHARMACIE ET LABORATOIRE LONGCHAMP SA", pris), "PHARMACIE ET LABORATOIRE LO (2)")
        self.assertEqual(_nom_feuille("A/B:C", pris), "A B C")
