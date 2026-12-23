"""Reprise du tarif Automobile NSIA (manuel v4, production 0270) : recours express, tracteur routier, Assist'Car jusqu'à 3,5 tonnes
en catégorie 202, offre tierce collision de la catégorie 2, retour en arrière.

Le calcul est en PostgreSQL : ces essais chargent les fonctions livrées (fn_garantie_offre_cat1_nsia v8, cat2_nsia v9, cat3_nsia v9)
dans une base de test à eux, créée puis supprimée, avec les montants du tarif en vigueur."""

import importlib
from types import SimpleNamespace
from unittest import SkipTest

import psycopg
from django.test import SimpleTestCase

from uranus.utils.migrations import load_sql_version

from .tests_tarif_auto_nsia_revise import SOCLE, _connexion

BASE_ESSAI = "test_lephare_tarif_nsia_reprise"
NSIA, AMSA = 1, 21
migration = importlib.import_module("production.migrations.0270_tarif_auto_nsia_reprise")

COMPLEMENT = """
CREATE TABLE lephare_auto_tarif_moteur (idtarif int PRIMARY KEY, moteur varchar(4), rc_tracteur numeric(12, 0), surprime_remorque numeric(5, 2),
    commentaire varchar(200) DEFAULT '');
CREATE OR REPLACE FUNCTION fn_option_assistance_compatible_offre(integer, integer) RETURNS boolean LANGUAGE sql AS 'SELECT TRUE';
CREATE OR REPLACE FUNCTION fn_obtenir_garantie_assistance(integer) RETURNS integer LANGUAGE sql AS
    'SELECT CASE $1 WHEN 5 THEN 176 WHEN 6 THEN 177 WHEN 7 THEN 178 WHEN 8 THEN 179 ELSE 0 END';
"""
FONCTIONS = [("fn_lephare_auto_constante", 1), ("fn_lephare_regle_auto", 2), ("fn_garantie_offre_cat1_nsia", 8),
             ("fn_garantie_offre_cat2_nsia", 9), ("fn_garantie_offre_cat3_nsia", 9)]

TARIFS = {89: "201", 90: "202", 91: "203", 95: "207", 97: "209", 159: "208"}
MOTEURS = {95: ("cat2", 926797, None), 159: ("cat3", 978000, 20)}
GROUPES = {1: 1, 3: 1, 4: 2, 5: 2, 6: 2, 7: 3, 8: 3, 9: 3, 10: 4, 12: 5, 13: 5, 14: 5, 15: 5, 163: 6, 169: 6, 176: 7, 177: 7, 199: 7}
USAGES = {1: "001", 16: "017", 19: "020", 20: "021", 21: "022", 31: "032", 41: "042"}
TRACTEURS = (16, 19, 20, 21, 31)
# Tarif en vigueur : (tarif, garantie, taux ‰, prime, charge utile de, à)
DETAIL = [
    (89, 1, 0, 73415, 0, 30000), (89, 3, 0, 1000, 0, 30000), (89, 4, 0, 7950, 0, 30000), (89, 6, 10, 0, 0, 30000), (89, 7, 38, 0, 0, 30000),
    (90, 1, 0, 118965, 0, 1000), (90, 1, 0, 155190, 1001, 3000), (90, 1, 0, 189715, 3001, 5000), (90, 1, 0, 244617, 5001, 8000),
    (90, 3, 0, 1000, 0, 999999999), (90, 4, 0, 7950, 0, 999999999), (90, 6, 12.5, 0, 0, 999999999), (90, 7, 42, 0, 0, 999999999),
    (90, 8, 40, 0, 0, 999999999), (90, 9, 3, 0, 0, 999999999), (90, 10, 3.5, 0, 0, 999999999), (90, 12, 1.75, 0, 0, 999999999),
    (90, 13, 1.75, 0, 0, 999999999),
    (91, 1, 0, 133500, 1, 1000), (91, 1, 0, 171300, 1001, 3000), (91, 1, 0, 215000, 3001, 5000), (91, 3, 0, 1000, 0, 9999999),
    (91, 4, 100, 0, 0, 9999999), (91, 6, 12.5, 0, 0, 9999999), (91, 7, 42, 0, 0, 9999999),
    (95, 1, 0, 214137, 0, 1000), (95, 1, 0, 279342, 1001, 3000), (95, 1, 0, 341487, 3001, 5000), (95, 1, 0, 440311, 5001, 8000),
    (95, 3, 0, 1000, 0, 999999999), (95, 4, 0, 7950, 0, 999999999),
    (97, 1, 0, 78431, 0, 30000), (97, 3, 0, 1000, 0, 30000),
    (159, 1, 0, 267000, 0, 1000), (159, 1, 0, 342600, 1001, 3000), (159, 3, 0, 1000, 0, 9999999),
]
TOUS_RISQUES_CAT2 = (1, 3, 4, 5, 7, 9, 10, 12, 13, 163, 169)
# offre : (libellé, tarif, garanties NSIA, garanties AMSA)
OFFRES = {
    2: ("OFFRE AUTOMOBILE TOUS RISQUES", 89, (1, 3, 4, 6, 7), ()),
    4: ("OFFRE AUTOMOBILE TIERS SIMPLE", 89, (1, 3, 4), ()),
    46: ("OFFRE AUTOMOBILE TOUS RISQUES CATEGORIE 2", 90, TOUS_RISQUES_CAT2, (1, 3, 4, 7)),
    47: ("OFFRE AUTOMOBILE TIERS SIMPLE CATEGORIE 2", 90, (1, 3, 4), ()),
    52: ("OFFRE AUTOMOBILE TIERS SIMPLE CATEGORIE 3", 91, (1, 3, 4), ()),
    102: ("OFFRE AUTOMOBILE TIERCE COLLISION CATEGORIE 2", 90, (), (1, 3, 8)),
    105: ("OFFRE AUTOMOBILE TIERS SIMPLE+SR CATEGORIE 2", 90, (169,), (1, 169)),
    119: ("OFFRE TARIF TECK TPC", 90, (1, 3, 4, 176, 199), ()),
    147: ("OFFRE ENGINS MOBILES DE CHANTIER", 97, (1, 3), ()),
    217: ("OFFRE AUTO-ECOLE UTILITAIRE", 95, (1, 3, 4, 176), ()),
    225: ("OFFRE LOCATION SANS CHAUFFEUR CATEGORIE 3", 159, (1, 3), ()),
}
# Franchises de l'offre 46 : (taux, minimum, maximum)
FRANCHISES = {7: (0, 30000, 0), 9: (10, 25000, 0), 10: (10, 250000, 0), 12: (10, 250000, 0)}
REGLES = ((3, 4, "PRIME_SI", "7,8", "201,202,207,208,209,210,212", 4240, True), (4, 5, "OFFERTE_SI", "7,8", "", None, True),
          (5, 8, "OFFERTE_SI", "7", "", None, False), (6, 9, "OFFERTE_SI", "7", "", None, True))
REGLAGES = {"cat2.rc_tracteur_routier": "463925", "cat3.rc_tracteur_routier": "489000", "cat2.surprime_remorque": "20",
            "cat3.surprime_remorque": "10", "cat3.rc_engin_remorque": "86269", "cat2.defense_recours_offres_dommages": "4240"}


class TarifAutoNsiaReprise(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        try:
            with _connexion("postgres") as admin:
                admin.execute(f"DROP DATABASE IF EXISTS {BASE_ESSAI}")
                admin.execute(f"CREATE DATABASE {BASE_ESSAI} TEMPLATE template0 ENCODING 'UTF8'")
            cls.connexion = _connexion(BASE_ESSAI)
        except psycopg.Error as erreur:
            raise SkipTest(f"Base de test PostgreSQL indisponible : {erreur}") from erreur
        c = cls.connexion
        c.execute(SOCLE)
        c.execute(COMPLEMENT)
        c.execute("SET standard_conforming_strings = on")
        for nom, version in FONCTIONS:
            c.execute(load_sql_version(migration.__file__, f"functions/{nom}", version))
        cls._tarif(c)
        cls.avant = cls._empreinte()
        migration.appliquer(None, SimpleNamespace(connection=c))

    @classmethod
    def tearDownClass(cls):
        if getattr(cls, "connexion", None):
            cls.connexion.close()
            with _connexion("postgres") as admin:
                admin.execute(f"DROP DATABASE IF EXISTS {BASE_ESSAI}")
        super().tearDownClass()

    @staticmethod
    def _tarif(c):
        for tarif, code in TARIFS.items():
            c.execute("INSERT INTO stdtarif VALUES (%s, %s)", [tarif, code])
        for tarif, (moteur, rc, remorque) in MOTEURS.items():
            c.execute("INSERT INTO lephare_auto_tarif_moteur (idtarif, moteur, rc_tracteur, surprime_remorque) VALUES (%s, %s, %s, %s)",
                      [tarif, moteur, rc, remorque])
        for groupe in sorted(set(GROUPES.values())):
            c.execute("INSERT INTO stdgarantie VALUES (%s, %s)", [groupe, f"GROUPE {groupe}"])
        for garantie, groupe in GROUPES.items():
            c.execute("INSERT INTO stdsousgarantie VALUES (%s, %s, %s)", [garantie, f"GARANTIE {garantie}", groupe])
        for usage, code in USAGES.items():
            c.execute("INSERT INTO stdusage VALUES (%s, %s)", [usage, code])
        for tarif, garantie, taux, prime, de, a in DETAIL:
            c.execute("INSERT INTO stdtarifdetail (idtarif, idgarantie, taux, primegar, tonnagemin, tonnagemax) VALUES (%s, %s, %s, %s, %s, %s)",
                      [tarif, garantie, taux, prime, de, a])
        for offre, (libelle, tarif, nsia, amsa) in OFFRES.items():
            c.execute("INSERT INTO stdoffre (idoffre, libelleoffre, idtarif, actif) VALUES (%s, %s, %s, TRUE)", [offre, libelle, tarif])
            for compagnie, garanties in ((NSIA, nsia), (AMSA, amsa)):
                for garantie in garanties:
                    taux, minimum, maximum = FRANCHISES.get(garantie, (0, 0, 0)) if offre == 46 else (0, 0, 0)
                    c.execute("INSERT INTO stdoffregarantie (idoffre, idsousgarantie, idcompagnie, tauxfranchise, franchiseminimum, franchisemaximum,"
                              " ordreaffichage) VALUES (%s, %s, %s, %s, %s, %s, %s)", [offre, garantie, compagnie, taux, minimum, maximum, garantie])
        for regle in REGLES:
            c.execute("INSERT INTO lephare_auto_regle_interaction (id, idcompagnie, idsousgarantie, type, liees, categories, primeannuelle, appliqueebareme,"
                      " commentaire) VALUES (%s, 1, %s, %s, %s, %s, %s, %s, '')", list(regle))
        for cle, valeur in REGLAGES.items():
            c.execute("INSERT INTO lephare_parametre (cle, aide, valeur, valeurorigine) VALUES (%s, '', %s, %s)", [f"auto.moteur.1.{cle}", valeur, valeur])

    @classmethod
    def _empreinte(cls):
        empreinte = {table: cls.connexion.execute(f"SELECT {cle}::text, to_jsonb(t) FROM {table} t ORDER BY 1").fetchall()
                     for table, cle in migration.CLES.items()}
        empreinte["sauvegarde"] = cls.connexion.execute(
            "SELECT COUNT(*) FROM lephare_tarif_auto_sauvegarde WHERE migration = %s", [migration.MIGRATION]).fetchone()[0]
        return empreinte

    def _primes(self, categorie, offre, tarif, charge_utile=2_500, usage=1, remorque=False, option=0, vn=10_000_000, vv=6_000_000):
        lignes = self.connexion.execute(
            f"""SELECT idsousgarantie, primeannuelle, primenette, capital, franchisetexte
                FROM fn_garantie_offre_cat{categorie}_nsia(1, %s, %s, %s, %s, 0, 7, 3, %s, 0, 0, '2027-01-01', '2027-12-31', 0,
                     (CURRENT_DATE - interval '1 year')::date, %s, '', 3, %s, FALSE, FALSE, FALSE, FALSE, FALSE, %s)""",
            [offre, tarif, vn, vv, charge_utile, remorque, usage, option]).fetchall()
        self.lignes = {l[0]: l for l in lignes if l[0]}
        return {l[0]: int(l[2]) for l in lignes if l[0]}

    def _garanties(self, offre, compagnie=NSIA):
        return [g for (g,) in self.connexion.execute(
            "SELECT idsousgarantie FROM stdoffregarantie WHERE idoffre = %s AND idcompagnie = %s ORDER BY 1", [offre, compagnie])]

    def test_recours_express(self):
        # Manuel v4 : 1 % de la valeur vénale en catégorie 1, 1,25 % en catégories 2 et 3, sans capital affiché
        for categorie, tarif, prime in ((1, 89, 60_000), (2, 90, 75_000), (3, 91, 75_000)):
            with self.subTest(tarif=tarif):
                self.assertEqual(self._primes(categorie, 2, tarif)[6], prime)
                self.assertEqual((int(self.lignes[6][1]), int(self.lignes[6][3])), (prime, 0))
                self.assertEqual(self._primes(categorie, 2, tarif, vv=0)[6], 0)

    def test_tracteur_routier_categorie_2(self):
        for usage in TRACTEURS:
            with self.subTest(usage=USAGES[usage]):
                # RC du tracteur, sans surprime de remorque
                self.assertEqual(self._primes(2, 47, 90, usage=usage, remorque=True)[1], 463_925)
        self.assertEqual(self._primes(2, 47, 90)[1], 155_190)
        self.assertEqual(self._primes(2, 47, 90, remorque=True)[1], 186_228)
        # RC du tracteur propre au tarif (auto-école utilitaire)
        self.assertEqual(self._primes(2, 217, 95, usage=19)[1], 926_797)
        self.assertEqual(self._primes(2, 217, 95)[1], 279_342)

    def test_charge_utile_categorie_2(self):
        for charge_utile, prime in ((0, 118_965), (1_000, 118_965), (1_001, 155_190), (3_000, 155_190), (3_001, 189_715), (8_000, 244_617)):
            with self.subTest(charge_utile=charge_utile):
                self.assertEqual(self._primes(2, 47, 90, charge_utile=charge_utile)[1], prime)

    def test_tracteur_routier_categorie_3(self):
        for usage in TRACTEURS:
            with self.subTest(usage=USAGES[usage]):
                self.assertEqual(self._primes(3, 52, 91, usage=usage, remorque=True)[1], 489_000)
        self.assertEqual(self._primes(3, 52, 91, remorque=True)[1], 188_430)
        # location sans chauffeur de la catégorie 3 : RC du tracteur du tarif, surprime de remorque du tarif
        self.assertEqual(self._primes(3, 225, 159, usage=16, remorque=True)[1], 978_000)
        self.assertEqual(self._primes(3, 225, 159, remorque=True)[1], 411_120)

    def test_engin_de_chantier(self):
        # 209 : RC des engins quel que soit l'usage saisi, même un usage de tracteur routier
        for usage in (41, 20, 31):
            with self.subTest(usage=USAGES[usage]):
                self.assertEqual(self._primes(3, 147, 97, usage=usage)[1], 78_431)
                self.assertEqual(self._primes(3, 147, 97, usage=usage, remorque=True)[1], 86_269)

    def test_assist_car_charge_utile(self):
        # Garanties d'assistance de l'offre : jusqu'à 3,5 tonnes
        self.assertTrue({176, 199} <= set(self._primes(2, 119, 90, charge_utile=3_500)))
        primes = self._primes(2, 119, 90, charge_utile=3_501)
        self.assertFalse({176, 199} & set(primes))
        self.assertEqual(primes[1], 189_715)
        # Option d'assistance choisie : ajoutée, gratuite, jusqu'à 3,5 tonnes
        self.assertEqual(self._primes(2, 47, 90, charge_utile=3_500, option=5)[176], 0)
        self.assertNotIn(176, self._primes(2, 47, 90, charge_utile=3_501, option=5))
        self.assertNotIn(176, self._primes(2, 47, 90, charge_utile=3_500))
        # Autres catégories : inchangé
        self.assertIn(176, self._primes(2, 217, 95, charge_utile=8_000))
        self.assertEqual(self._primes(1, 4, 89, charge_utile=8_000, option=5)[176], 0)

    def test_assist_car_reglage(self):
        cle = migration.REGLAGE["cle"]
        ligne = self.connexion.execute("SELECT groupe, type, valeur, valeurorigine, unite FROM lephare_parametre WHERE cle = %s", [cle]).fetchone()
        self.assertEqual(ligne, ("auto_moteur", "entier", "3500", "3500", "kg"))
        with self.connexion.transaction(force_rollback=True):
            self.connexion.execute("UPDATE lephare_parametre SET valeur = '5000' WHERE cle = %s", [cle])
            self.assertIn(176, self._primes(2, 119, 90, charge_utile=4_000))
            self.assertNotIn(176, self._primes(2, 119, 90, charge_utile=5_001))

    def test_tierce_collision_categorie_2(self):
        attendu = sorted(set(TOUS_RISQUES_CAT2) - set(migration.NON_REPRISES) | {migration.COLLISION})
        self.assertEqual(self._garanties(102), attendu)
        self.assertEqual(self._garanties(102, AMSA), [1, 3, 8])
        franchises = dict(((g, (int(t), int(m))) for g, t, m in self.connexion.execute(
            "SELECT idsousgarantie, tauxfranchise, franchiseminimum FROM stdoffregarantie WHERE idoffre = 102 AND idcompagnie = %s", [NSIA])))
        self.assertEqual((franchises[8], franchises[9], franchises[12]), ((0, 0), (10, 25_000), (10, 250_000)))
        primes = self._primes(2, 102, 90, vn=15_000_000, vv=5_000_000)
        # collision 4 % de la valeur à neuf, bris de glaces facturé (offert seulement avec les dommages), recours de la règle PRIME_SI
        self.assertEqual(primes, {1: 155_190, 3: 1_000, 4: 4_240, 8: 600_000, 9: 45_000, 10: 17_500, 12: 8_750, 13: 8_750})
        self.assertEqual(self.lignes[8][4], "0/0/0")

    def test_tiers_securite_routiere_categorie_2(self):
        self.assertEqual(self._garanties(105), [])
        self.assertEqual(self._garanties(105, AMSA), [1, 169])

    def test_garde_fous(self):
        with self.connexion.transaction(force_rollback=True):
            c = self.connexion
            migration.retablir(None, SimpleNamespace(connection=c))
            # offre 105 avec une RC : pas l'offre cassée, gardée ; offre 102 renommée : non remplie
            c.execute("INSERT INTO stdoffregarantie (idoffre, idsousgarantie, idcompagnie) VALUES (105, 1, %s)", [NSIA])
            c.execute("UPDATE stdoffre SET libelleoffre = 'AUTRE OFFRE' WHERE idoffre = 102")
            migration.appliquer(None, SimpleNamespace(connection=c))
            self.assertEqual(self._garanties(105), [1, 169])
            self.assertEqual(self._garanties(102), [])

    def test_appliquee_deux_fois(self):
        with self.connexion.transaction(force_rollback=True):
            pose = self._empreinte()
            migration.appliquer(None, SimpleNamespace(connection=self.connexion))
            self.assertEqual(self._empreinte(), pose)

    def test_retour_en_arriere(self):
        with self.connexion.transaction(force_rollback=True):
            migration.retablir(None, SimpleNamespace(connection=self.connexion))
            self.assertEqual(self._empreinte(), self.avant)
        with self.connexion.transaction(force_rollback=True):
            # réglage modifié dans l'administration : gardé au retour
            self.connexion.execute("UPDATE lephare_parametre SET valeur = '4000' WHERE cle = %s", [migration.REGLAGE["cle"]])
            migration.retablir(None, SimpleNamespace(connection=self.connexion))
            self.assertEqual(self.connexion.execute("SELECT valeur FROM lephare_parametre WHERE cle = %s", [migration.REGLAGE["cle"]]).fetchone(),
                             ("4000",))

    def test_retour_des_fonctions(self):
        """Versions précédentes rechargées par le retour de la migration : ancien calcul, puis nouveau à la remontée."""
        with self.connexion.transaction(force_rollback=True):
            for operation in migration.Migration.operations[:3]:
                self.connexion.execute(operation.reverse_sql)
            self.assertEqual(self._primes(1, 2, 89)[6], 0)
            self.assertEqual(self._primes(3, 52, 91, usage=21, remorque=True)[1], 188_430)
            self.assertIn(176, self._primes(2, 119, 90, charge_utile=8_000))
            for operation in migration.Migration.operations[:3]:
                self.connexion.execute(operation.sql)
            self.assertEqual(self._primes(1, 2, 89)[6], 60_000)
            self.assertEqual(self._primes(3, 52, 91, usage=21, remorque=True)[1], 489_000)
