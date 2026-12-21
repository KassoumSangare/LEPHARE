"""Automobile : sommes de la Sécurité routière et franchises gardées par la correction d'un devis (production/sommes_garanties.py), et
réparation des devis et contrats enregistrés (migration 0267), dans une base de test à part créée puis supprimée."""

import importlib
from contextlib import contextmanager
from decimal import Decimal
from types import SimpleNamespace
from unittest import SkipTest

import psycopg
from django.conf import settings
from django.test import SimpleTestCase

from . import sommes_garanties as sg

BASE_ESSAI = "test_lephare_sommes_garanties"
migration = importlib.import_module("production.migrations.0267_auto_sommes_securite_routiere")

SOCLE = """
CREATE TABLE stdformulesecuriteroutiere (idformule int PRIMARY KEY, libelleformule varchar(30), capitaldeces numeric(19,4), capitalipp numeric(19,4),
    capitalft numeric(19,4), nombreplace int, primenette numeric(19,4), idcompagnie int);
CREATE TABLE stddevis (iddevis int PRIMARY KEY, idcompagnie int, idproduit int);
CREATE TABLE stddevisdetail (iddevisdetail int PRIMARY KEY, iddevis int, nombreplace int);
CREATE TABLE stdcomplementdevisdetailauto (iddevisdetail int, idformulesecuriteroutiere int);
CREATE TABLE stddevisdetgarantie (iddevisdet int, idgarantie int, deces numeric(19,4), ipp numeric(19,4), fraismed numeric(19,4), franchise numeric(19,4),
    minfranchise numeric(19,4), maxfranchise numeric(19,4), textefranchise varchar(200), primeannuelle numeric(19,4), primenette numeric(19,4));
CREATE TABLE stdcontrat (idcontrat int PRIMARY KEY, idcompagnie int, idproduit int);
CREATE TABLE stdcontratdetail (idcontratdetail int PRIMARY KEY, idcontrat int, nombreplace int);
CREATE TABLE stdcomplementcontratdetailauto (idcontratdetail int, idformulesecuriteroutiere int);
CREATE TABLE stdcontratdetgarantie (idcontratdetail int, idgarantie int, deces numeric(19,4), ipp numeric(19,4), fraismed numeric(19,4), franchise numeric(19,4),
    minfranchise numeric(19,4), maxfranchise numeric(19,4), textefranchise varchar(200), primeannuelle numeric(19,4), primenette numeric(19,4));
INSERT INTO stdformulesecuriteroutiere VALUES (0, 'NON SPECIFIEE', 0, 0, 0, 0, 0, 0), (14, 'FORMULE I', 1000000, 1000000, 100000, 5, 7650, 1),
    (9, 'FORMULE II', 1500000, 1500000, 150000, 5, 9700, 1), (64, 'OPTION A', 1000000, 1000000, 100000, 0, 7320, 21);
"""
NSIA, AMSA = 1, 21
TEXTE = "Franchise: 10%, minimum: 250 000"


def _connexion(base):
    d = settings.DATABASES["default"]
    return psycopg.connect(dbname=base, user=d["USER"], password=d["PASSWORD"], host=d["HOST"] or None, port=d["PORT"] or None,
                           autocommit=True, connect_timeout=5)


class DecomposerFranchiseTests(SimpleTestCase):
    def test_textes_de_la_base(self):
        for texte, attendu in {
            TEXTE: (10, 250000, 0),
            "Franchise: 10%, minimum: 250 000, maximum: 1 500 000": (10, 250000, 1500000),
            "Franchise: 2,5%, minimum: 50\u202f000": (Decimal("2.5"), 50000, 0),
            "Franchise minimum: 20 000, maximum: 60 000": (0, 20000, 60000),
            "Franchise 30 000": (0, 30000, 0),
            "NEANT": (0, 0, 0), "": (0, 0, 0), None: (0, 0, 0),
        }.items():
            with self.subTest(texte=texte):
                self.assertEqual(sg.decomposer_franchise(texte), tuple(Decimal(x) for x in attendu))

    def test_la_migration_lit_comme_le_module(self):
        for texte in (TEXTE, "Franchise 30 000", "Franchise: 10%, minimum: 250 000, maximum: 500 000"):
            self.assertEqual(migration._decomposer(texte), sg.decomposer_franchise(texte))


class SommesGarantiesTests(SimpleTestCase):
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
        cls.connexion.execute(SOCLE)

    @classmethod
    def tearDownClass(cls):
        if getattr(cls, "connexion", None):
            cls.connexion.close()
            with _connexion("postgres") as admin:
                admin.execute(f"DROP DATABASE IF EXISTS {BASE_ESSAI}")
        super().tearDownClass()

    @contextmanager
    def essai(self):
        """Curseur dont les écritures sont annulées à la fin."""
        with self.connexion.transaction(force_rollback=True), self.connexion.cursor() as cursor:
            yield cursor

    def vehicule(self, cursor, numero, formule=0, garanties=(), compagnie=NSIA, places=5, produit=1, tables=("devis", "contrat")):
        """Devis et contrat à un véhicule ; garanties : (id, décès, franchise, texte, prime annuelle)."""
        for t in tables:
            cursor.execute(f"INSERT INTO std{t} VALUES (%s, %s, %s) ON CONFLICT DO NOTHING", [numero, compagnie, produit])
            cursor.execute(f"INSERT INTO std{t}detail VALUES (%s, %s, %s)", [numero, numero, places])
            cursor.execute(f"INSERT INTO stdcomplement{t}detailauto VALUES (%s, %s)", [numero, formule])
            for (garantie, deces, franchise, texte, prime) in garanties:
                cursor.execute(f"INSERT INTO std{t}detgarantie VALUES (%s, %s, %s, 0, 0, %s, 0, 0, %s, %s, %s)",
                               [numero, garantie, deces, franchise, texte, prime, prime])

    def lignes(self, cursor, numero, table="contrat"):
        colonne = "iddevisdet" if table == "devis" else "idcontratdetail"
        cursor.execute(f"SELECT idgarantie, deces::int, ipp::int, fraismed::int, franchise::int, minfranchise::int, maxfranchise::int, textefranchise"
                       f" FROM std{table}detgarantie WHERE {colonne} = %s ORDER BY 1", [numero])
        return {ligne[0]: ligne[1:] for ligne in cursor.fetchall()}

    # Correction d'un devis

    def test_correction_garde_ce_qu_elle_n_indique_pas(self):
        with self.essai() as c:
            self.vehicule(c, 1, 14, [(169, 1000000, 0, "NEANT", 7650), (12, 0, 10, TEXTE, 5000)], tables=("devis",))
            c.execute("UPDATE stddevisdetgarantie SET ipp = 1000000, fraismed = 100000 WHERE idgarantie = 169")
            recues = [
                {"id_garantie": 169, "capital_deces": 0, "capital_ipp": 0, "capital_ft": 0, "montant_franchise": 0},
                {"id_garantie": 12, "capital_deces": 0, "montant_franchise": 10250000, "franchise_minimum": 0, "franchise_maximum": 0},
                {"id_garantie": 9, "capital_deces": 0, "montant_franchise": 0},
            ]
            sg.completer(c, 1, recues)
            self.assertEqual([recues[0][x] for x in sg.CAPITAUX], [1000000, 1000000, 100000])
            self.assertEqual((recues[1]["montant_franchise"], recues[1]["franchise_minimum"], recues[1]["franchise_maximum"]), (10, 250000, 0))
            self.assertEqual(recues[2], {"id_garantie": 9, "capital_deces": 0, "montant_franchise": 0})

    def test_correction_garde_ce_qui_est_saisi(self):
        with self.essai() as c:
            self.vehicule(c, 1, 14, [(16, 1000000, 0, "NEANT", 0), (12, 0, 10, TEXTE, 5000)], tables=("devis",))
            recues = [{"id_garantie": 16, "capital_deces": 2000000, "capital_ipp": 0, "capital_ft": 0},
                      {"id_garantie": 12, "montant_franchise": 5, "franchise_minimum": 100000, "franchise_maximum": 0}]
            sg.completer(c, 1, recues)
            self.assertEqual((recues[0]["capital_deces"], recues[0]["capital_ipp"]), (2000000, 0))
            self.assertEqual((recues[1]["montant_franchise"], recues[1]["franchise_minimum"]), (5, 100000))

    def test_correction_d_une_flotte_non_completee(self):
        with self.essai() as c:
            self.vehicule(c, 1, 14, [(169, 1000000, 0, "NEANT", 7650)], tables=("devis",))
            c.execute("INSERT INTO stddevisdetail VALUES (2, 1, 5)")
            recues = [{"id_garantie": 169, "capital_deces": 0}]
            sg.completer(c, 1, recues)
            self.assertEqual(recues, [{"id_garantie": 169, "capital_deces": 0}])

    def test_garantie_ajoutee_aux_sommes_de_la_formule(self):
        with self.essai() as c:
            self.vehicule(c, 1, 9, [(1, 0, 0, "NEANT", 70000), (169, 0, 0, "NEANT", 9700)], tables=("devis",))
            sg.appliquer_formule(c, 1)
            self.assertEqual(self.lignes(c, 1, "devis")[169][:3], (1500000, 1500000, 150000))
            self.assertEqual(self.lignes(c, 1, "devis")[1][:3], (0, 0, 0))

    def test_formule_absente_ou_trop_petite_rien_n_est_invente(self):
        with self.essai() as c:
            self.vehicule(c, 1, 0, [(169, 0, 0, "NEANT", 9700)], tables=("devis",))
            self.vehicule(c, 2, 9, [(169, 0, 0, "NEANT", 9700)], places=7, tables=("devis",))
            for numero in (1, 2):
                sg.appliquer_formule(c, numero)
                self.assertEqual(self.lignes(c, numero, "devis")[169][:3], (0, 0, 0))

    def test_amsa_une_seule_garantie_porte_les_sommes(self):
        with self.essai() as c:
            self.vehicule(c, 1, 64, [(163, 1000000, 0, "NEANT", 7320), (169, 0, 0, "NEANT", 0)], compagnie=AMSA, tables=("devis",))
            sg.appliquer_formule(c, 1)
            self.assertEqual(self.lignes(c, 1, "devis")[169][:3], (0, 0, 0))

    # Migration 0267

    def test_migration_sommes_et_franchises(self):
        with self.essai() as c:
            self.vehicule(c, 1, 14, [(169, 0, 0, "NEANT", 13000), (12, 0, 10250000, TEXTE, 5000)])       # formule du véhicule
            self.vehicule(c, 2, 0, [(169, 0, 0, "NEANT", 9700), (12, 0, 10250000, "NEANT", 5000)])        # prime exacte de la formule II
            self.vehicule(c, 3, 0, [(169, 0, 0, "NEANT", 9822)])                                          # prime d'aucune formule
            self.vehicule(c, 4, 14, [(169, 2000000, 0, "NEANT", 7650), (9, 0, 5, "Franchise: 5%, minimum: 10 000", 1)])  # déjà renseignée
            self.vehicule(c, 5, 14, [(169, 0, 0, "NEANT", 7650), (12, 0, 10250000, TEXTE, 5000)], produit=2)  # autre branche
            self.vehicule(c, 6, 64, [(163, 1000000, 0, "NEANT", 7320), (169, 0, 0, "NEANT", 0)], compagnie=AMSA)
            c.execute("SELECT SUM(primeannuelle), SUM(primenette) FROM stdcontratdetgarantie")
            primes = c.fetchone()
            editeur = SimpleNamespace(connection=SimpleNamespace(cursor=lambda: self.connexion.cursor()))
            migration.appliquer(None, editeur)
            etats = []
            for table in ("devis", "contrat"):
                lus = {n: self.lignes(c, n, table) for n in range(1, 7)}
                self.assertEqual(lus[1][169][:3], (1000000, 1000000, 100000))
                self.assertEqual(lus[1][12][3:], (10, 250000, 0, TEXTE))
                self.assertEqual(lus[2][169][:3], (1500000, 1500000, 150000))
                self.assertEqual(lus[2][12][3:], (10, 250000, 0, TEXTE))
                self.assertEqual(lus[3][169][:3], (0, 0, 0))
                self.assertEqual(lus[4][169][:3], (2000000, 0, 0))
                self.assertEqual(lus[4][9][3], 5)
                self.assertEqual((lus[5][169][0], lus[5][12][3]), (0, 10250000))
                self.assertEqual(lus[6][169][0], 0)
                etats.append(lus)
            c.execute("SELECT SUM(primeannuelle), SUM(primenette) FROM stdcontratdetgarantie")
            self.assertEqual(c.fetchone(), primes)
            # Appliquée deux fois : sans effet
            migration.appliquer(None, editeur)
            self.assertEqual([{n: self.lignes(c, n, t) for n in range(1, 7)} for t in ("devis", "contrat")], etats)
