import re
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.test import SimpleTestCase

from . import avenants

BASE = {"idproduit": 8, "numeropolice": "P1", "dateeffet": date(2026, 1, 1), "dateexpiration": date(2026, 12, 31),
        "limite": date(2026, 12, 31), "suivant": None}


def contrat(prime, accessoire=0, taxe=0, fga=0, cedeao=0):
    return {"idcontrat": 1, "effet": date(2026, 1, 1), "expiration": date(2026, 12, 31), "primenette": Decimal(prime),
            "accessoire": Decimal(accessoire), "taxe": Decimal(taxe), "fga": Decimal(fga), "cedeao": Decimal(cedeao),
            "primettc": Decimal(prime) + accessoire + taxe}


def ligne(matricule, prime, taxe=0, fga=0, garanties=()):
    return {"idcontratdetail": 1, "matricule": matricule, "primenette": Decimal(prime), "taxe": Decimal(taxe),
            "fga": Decimal(fga), "garanties": list(garanties)}


class RistourneTests(SimpleTestCase):
    """Ristourne d'un avenant (2026-12-15) : une part de la prime facturée, même si les lignes n'en font pas le total."""

    # Avenant de la veille de l'effet : toute la période reste à courir
    def ristourne(self, entete, lignes, produit=8, jour=date(2025, 12, 31)):
        with mock.patch.object(avenants, "_alias_immatriculation", return_value={}), \
                mock.patch.object(avenants, "_lignes", side_effect=[[entete], lignes]):
            return avenants._ristournes(mock.MagicMock(), {**BASE, "idproduit": produit}, jour, [l["matricule"] for l in lignes])

    def test_prime_sur_l_en_tete_seul(self):
        r = self.ristourne(contrat(1500000, 50000, 224750), [ligne("", 0, garanties=[[12, 0], [65, 0]])])
        self.assertEqual(r[""]["Ht"], 1500000)
        self.assertEqual(r[""]["Taxe"].quantize(Decimal("1")), 217500)

    def test_lignes_au_dessus_de_la_prime_facturee(self):
        r = self.ristourne(contrat(900, 100, 145), [ligne("1", 600, 87), ligne("2", 1200, 174)], produit=2)
        self.assertEqual((r["1"]["Ht"], r["2"]["Ht"]), (300, 600))
        self.assertEqual((r["1"]["Taxe"], r["2"]["Taxe"]), (Decimal("43.5"), 87))

    def test_lignes_egales_a_la_prime_inchangees(self):
        r = self.ristourne(contrat(1800, 100, 275), [ligne("1", 600, 87), ligne("2", 1201, 174)], produit=2)
        self.assertEqual((r["1"]["Ht"], r["2"]["Ht"], r["2"]["Taxe"]), (600, 1201, 174))

    def test_auto_hors_cedeao(self):
        # En-tête : prime nette FGA compris ; ligne : CEDEAO comprise, FGA à part
        r = self.ristourne(contrat(102000, 9000, 15950, 1000, 1000),
                           [ligne("AA1", 101000, 14500, 1000, [[1, 100000], [3, 1000]])], produit=1)
        self.assertEqual((r["AA1"]["Ht"], r["AA1"]["Fga"]), (100000, 1000))

    def test_jour_de_l_avenant_du(self):
        self.assertEqual(self.ristourne(contrat(36500), [ligne("", 0)], jour=date(2026, 12, 30))[""]["Ht"], 100)
        self.assertEqual(self.ristourne(contrat(36500), [ligne("", 0)], jour=date(2026, 12, 31))[""]["Ht"], 0)


class ModeleNsiaTests(SimpleTestCase):
    """Avenant de résiliation NSIA remis par l'utilisateur le 2026-12-15 : effet 23/07/2026, échéance 31/12/2026."""

    GARANTIES = {1: 51391, 3: 1000, 4: 3618, 5: 6825, 9: 12968, 10: 1593, 12: 797, 13: 797, 14: 4550, 15: 4550, 169: 7650}
    COMPTANT = {1: -22668, 4: -1596, 5: -3010, 9: -5720, 14: -2007, 15: -2007, 169: -3374}

    def calculer(self, accessoire=None, bareme=6000, date_=None):
        entete = contrat(95767, 8500, 14969, 1028, 1000)
        entete["primettc"] = Decimal(120236)
        detail = ligne("V1", 95739, 13882, 1028, [[i, p] for i, p in self.GARANTIES.items()])
        objet = {"Matricule": "V1", "Vehicule": "", "IdContratDetail": 1, "IdContrat": 1}
        base = {**BASE, "idproduit": 1, "flotte": False, "iddevis": 1, "idoffre": 3, "idcompagnie": 1, "taux_commission": 20}
        curseur = mock.MagicMock()
        saisie = avenants._donnees({"Type": "RES", "DateEffet": "2026-07-23", "Ristourne": True, "Accessoire": accessoire})
        with mock.patch.object(avenants, "_objets", return_value=[objet]), \
                mock.patch.object(avenants, "_actes", return_value={"RES": {"Possible": True}}), \
                mock.patch.object(avenants, "_alias_immatriculation", return_value={}), \
                mock.patch.object(avenants, "taux_taxe_auto", return_value=Decimal("14.5")), \
                mock.patch.object(avenants, "calculer_cas", return_value=date_), \
                mock.patch.object(avenants, "accessoire_police", return_value={"Total": Decimal(bareme), "Detail": None}), \
                mock.patch.object(avenants, "_lignes", side_effect=[[entete], [detail]]):
            return avenants.calculer(curseur, base, saisie)

    def test_montants_du_modele(self):
        r = self.calculer()
        self.assertEqual((r["JoursRestants"], r["JoursPeriode"]), (161, 365))
        self.assertEqual((r["Accessoire"], r["Taxe"], r["Fga"]), (6000, -5189, -453))
        garanties = r["Lignes"][0]["Garanties"]
        self.assertEqual({i: garanties[i] for i in self.COMPTANT}, self.COMPTANT)
        self.assertNotIn(3, garanties)
        # 41 430 F chez NSIA, qui calcule sur des primes non arrondies
        self.assertAlmostEqual(r["PrimeTtc"], -41430, delta=1)

    def test_accessoire_saisi_garde(self):
        self.assertEqual(self.calculer(accessoire=0)["Accessoire"], 0)
        self.assertEqual(self.calculer(accessoire="2500")["Accessoire"], 2500)

    def test_bareme_superieur_a_la_ristourne(self):
        self.assertEqual(self.calculer(bareme=60000)["Accessoire"], 0)

    def test_bareme_date(self):
        """Barème daté (2026-12-16) : 6 000 F, jamais plus que la ristourne hors FGA ; TTC jamais à payer."""
        self.assertEqual(self.calculer(date_={"Total": Decimal(6000)}, bareme=9000)["Accessoire"], 6000)
        r = self.calculer(date_={"Total": Decimal(60000)})
        self.assertEqual((r["Accessoire"], r["Taxe"], r["PrimeTtc"]), (r["Fga"] - r["PrimeNette"], 0, r["Fga"]))

    def test_garanties_imprimees(self):
        avenant = [{"idsousgarantie": 1, "primeannuelle": "0", "primenette": "-22668", "reductionbns": "0", "reductioncommerciale": "0"}]
        origine = [{"idsousgarantie": 1, "primeannuelle": "73415", "primenette": "51391", "reductionbns": "30", "reductioncommerciale": "0"}]
        self.assertEqual(avenants.garanties_au_modele(avenant, origine), [
            {"idsousgarantie": 1, "primeannuelle": "73415", "primenette": "-22668", "reductionbns": "30", "reductioncommerciale": "0"}])


class PoliceRenouveleeTests(SimpleTestCase):
    """Avenant sur la période en cours d'une police déjà renouvelée (demande du 2026-12-15) : borné à cette période, le
    renouvellement émis n'est pas touché."""

    SUIVANT = {"idcontrat": 20, "dateeffet": date(2027, 1, 1), "dateexpiration": date(2027, 12, 31)}
    CONTRAT = {"idcontrat": 10, "iddevis": 100, "numeropolice": "P1", "idproduit": 1, "dateeffet": date(2026, 1, 1),
               "dateexpiration": date(2026, 12, 31)}

    def base(self, suivant):
        reponses = [[{"annule": 0}], [{"taux_commission": 20, "idintermediaire": 1, "idoffre": 3}], [suivant] if suivant else []]
        with mock.patch.object(avenants, "contrat_base_periode", return_value=dict(self.CONTRAT)) as periode, \
                mock.patch.object(avenants, "au_nom_actuel"), mock.patch.object(avenants, "_lignes", side_effect=reponses):
            resultat = avenants._base(mock.Mock(), 10)
        self.assertEqual(periode.call_args.args[1], 10)
        return resultat

    def test_periode_du_contrat_ouvert(self):
        base = self.base(self.SUIVANT)
        self.assertEqual((base["idcontrat"], base["suivant"]["idcontrat"], base["limite"]), (10, 20, date(2026, 12, 31)))
        base = self.base(None)
        self.assertEqual((base["suivant"], base["limite"]), (None, date(2026, 12, 31)))

    def test_contrat_suivant_commence_avant_l_echeance(self):
        self.assertEqual(self.base({**self.SUIVANT, "dateeffet": date(2026, 12, 1)})["limite"], date(2026, 11, 30))

    def test_objets_de_la_periode_seulement(self):
        for migration, fonction, parametres in (
                (True, "fn_liste_objets_assures_periode(%s, %s, %s)", ["P1", date(2026, 1, 1), date(2026, 12, 31)]),
                (False, "fn_liste_objets_assures(%s)", ["P1"])):
            with mock.patch.object(avenants, "avenants_par_periode", return_value=migration), \
                    mock.patch.object(avenants, "_lignes", return_value=[]) as lignes:
                avenants._objets(mock.Mock(), BASE)
            self.assertIn(fonction, lignes.call_args.args[1])
            self.assertIn("{0,17}", lignes.call_args.args[1])
            self.assertEqual(lignes.call_args.args[2], parametres)

    def refus(self, jour, suivant, acte="RES"):
        base = {**BASE, "suivant": suivant}
        saisie = avenants._donnees({"Type": acte, "DateEffet": jour, "Objets": ["V1"]})
        with mock.patch.object(avenants, "_objets", return_value=[{"Matricule": "V1"}]), \
                mock.patch.object(avenants, "_actes", return_value={acte: {"Possible": True}}), \
                self.assertRaises(avenants.ErreurAvenant) as refus:
            avenants.calculer(mock.Mock(), base, saisie)
        return str(refus.exception)

    def test_dates_hors_de_la_periode(self):
        # Résiliation au lendemain de l'échéance : possible sans renouvellement, sinon elle porterait sur l'année suivante
        self.assertIn("déjà renouvelée au 01/01/2027", self.refus("2027-01-01", self.SUIVANT))
        self.assertIn("déjà renouvelée au 01/01/2027", self.refus("2027-02-01", self.SUIVANT, "RET"))
        self.assertIn("entre le 01/01/2026 et le 01/01/2027 (lendemain de l'échéance", self.refus("2027-01-02", None))
        self.assertIn("entre le 01/01/2026 et le 31/12/2026.", self.refus("2025-12-31", self.SUIVANT))


class PostgreSQL11Tests(SimpleTestCase):
    """Les serveurs sont en PostgreSQL 11, les postes en version plus récente : l'émission des avenants échouait sur
    pg_attribute.attgenerated, absent de la version 11."""

    INTERDITS = re.compile(
        r"\battgenerated\b\s*(=|<|IS)|\bregexp_(like|count|substr|instr)\s*\(|\bjsonb_path_\w+\s*\(|\bstring_to_table\s*\("
        r"|\bdate_bin\s*\(|\bany_value\s*\(|\btrim_scale\s*\(|\bWITH TIES\b|\bAS (NOT )?MATERIALIZED\b|\bMERGE INTO\b")

    def test_aucune_syntaxe_posterieure_a_la_version_11(self):
        racine = Path(settings.BASE_DIR)
        trouves = []
        for application in ("production", "sante", "customer", "finance", "commissions", "autorisations", "institutionnel",
                            "configuration_api", "core"):
            for fichier in (racine / application).rglob("*"):
                if fichier.suffix in (".py", ".sql") and not fichier.name.startswith("tests"):
                    texte = fichier.read_text(encoding="utf-8", errors="replace")
                    trouves += [f"{fichier.relative_to(racine)} : {m.group(0)}" for m in self.INTERDITS.finditer(texte)]
        self.assertEqual(trouves, [])
