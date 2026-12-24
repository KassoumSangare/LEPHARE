"""Accessoires au barème daté (production/accessoires.py, production 0258) : nouveau barème NSIA à chaque tranche, borne et
borne + 1 F, cas de référence, autres compagnies et affaires antérieures inchangées.

Le calcul est en PostgreSQL : ces essais installent les tables et les fonctions livrées dans une base de test à eux, créée puis
supprimée. Les anciens barèmes y sont remplacés par un montant repère (ANCIEN) : une affaire qui doit les garder le rend."""

import importlib
from datetime import date
from decimal import Decimal
from unittest import SkipTest, mock

import psycopg
from django.conf import settings
from django.test import SimpleTestCase

from uranus.utils.migrations import load_sql_version

from . import accessoires

BASE_ESSAI = "test_lephare_accessoires"
NSIA, SUNU, AMSA = 1, 2, 3
EFFET, VEILLE = date(2027, 1, 1), date(2026, 12, 31)
ANCIEN = 800

SOCLE = """
CREATE TABLE lephare_accessoire_bareme (id bigserial PRIMARY KEY, idcompagnie int, libelle varchar(120), source varchar(250), dateeffet date,
    actif boolean, offresexclues varchar(250));
CREATE TABLE lephare_accessoire_regle (id bigserial PRIMARY KEY, idbareme bigint, cas varchar(30), dureemin smallint, dureemax smallint,
    primemax numeric(15,2), montant numeric(15,2), taux numeric(8,4), montantunite numeric(15,2), unitescomprises smallint,
    minimum numeric(15,2));
CREATE TABLE lephare_ia_accessoire_offre (idoffre int, montant numeric, actif boolean);
CREATE FUNCTION fn_lephare_part_accessoires_cabinet(integer) RETURNS numeric LANGUAGE sql AS 'SELECT 50::numeric';
CREATE FUNCTION fn_get_accessoire_ia_nsia(numeric) RETURNS numeric LANGUAGE sql AS 'SELECT 800::numeric';
CREATE FUNCTION fn_get_accessoire_compagnie(numeric, integer, integer) RETURNS numeric LANGUAGE sql AS 'SELECT 800::numeric';
CREATE FUNCTION fn_get_accessoire_intermediaire(numeric, integer) RETURNS numeric LANGUAGE sql AS 'SELECT 0::numeric';
CREATE FUNCTION fn_get_taux_taxe(integer, integer, integer, date) RETURNS numeric LANGUAGE sql AS 'SELECT 14.5::numeric';
CREATE TABLE stdtarif (idtarif int PRIMARY KEY, codecategorie varchar(3));
CREATE TABLE stdoffre (idoffre int PRIMARY KEY, idtarif int);
CREATE TABLE lephare_parametre (cle varchar(100) PRIMARY KEY, valeur text);
INSERT INTO stdtarif VALUES (89, '201'), (93, '205');
INSERT INTO stdoffre VALUES (3, 89), (64, 93);
"""
FONCTIONS = [("fn_lephare_duree_mois", 1), ("fn_lephare_accessoire_cas", 1), ("fn_lephare_accessoire_bareme", 1),
             ("fn_lephare_accessoire_regle", 1), ("fn_get_accessoire_police", 1), ("fn_get_accessoire", 5),
             ("fn_lephare_parametre_nombre", 1), ("fn_lephare_auto_constante", 1), ("fn_get_accessoire_moto", 2)]
ENGINS = 64


def _connexion(base):
    d = settings.DATABASES["default"]
    return psycopg.connect(dbname=base, user=d["USER"], password=d["PASSWORD"], host=d["HOST"] or None, port=d["PORT"] or None,
                           autocommit=True, connect_timeout=5)


class BaremeNsia(SimpleTestCase):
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
        cls.addClassCleanup(cls.supprimer_base)
        c = cls.cursor = cls.connexion.cursor()
        c.execute(SOCLE)
        for fonction, version in FONCTIONS:
            c.execute(load_sql_version(__file__.replace("tests_accessoires.py", "migrations/x.py"), f"functions/{fonction}", version))
        c.execute("INSERT INTO lephare_accessoire_bareme (idcompagnie, libelle, source, dateeffet, actif, offresexclues) "
                  "VALUES (%s, 'Barème NSIA', '', %s, TRUE, '66,67') RETURNING id", [NSIA, EFFET])
        cls.id_bareme = c.fetchone()[0]
        for r in importlib.import_module("configuration_api.migrations.0118_baremes_accessoires")._regles():
            c.execute(f"INSERT INTO lephare_accessoire_regle (idbareme, {', '.join(r)}) VALUES (%s{', %s' * len(r)})", [cls.id_bareme, *r.values()])

    @classmethod
    def supprimer_base(cls):
        cls.connexion.close()
        with _connexion("postgres") as admin:
            admin.execute(f"DROP DATABASE IF EXISTS {BASE_ESSAI}")

    def police(self, prime, produit=1, vehicules=1, effet=EFFET, expiration=date(2027, 12, 31), compagnie=NSIA, offre=3):
        return accessoires.accessoire_police(self.cursor, compagnie, produit, offre, prime, effet, expiration, vehicules)

    def total(self, *args, **options):
        return int(self.police(*args, **options)["Total"])

    def tranches(self, bornes, **options):
        """bornes : [(plafond, montant)], montant attendu à la borne ; à borne + 1 F, celui de la tranche suivante."""
        for (plafond, montant), (_, suivant) in zip(bornes, bornes[1:]):
            self.assertEqual(self.total(plafond, **options), montant, f"à {plafond}")
            self.assertEqual(self.total(plafond + 1, **options), suivant, f"à {plafond + 1}")

    def cas(self, cas, prime=0, unites=1):
        return accessoires.calculer_cas(self.cursor, NSIA, cas, prime, EFFET, unites=unites)

    # ------------------------------------------------------------ Automobile
    def test_auto_mono(self):
        self.tranches([(100000, 6000), (250000, 9000), (500000, 12000), (1000000, 24000), (2500000, 36000), (5000000, 50000), (None, 60000)])
        self.assertEqual((self.total(1), self.total(300000), self.total(50000000)), (6000, 12000, 60000))

    def test_prime_avec_centimes(self):
        self.assertEqual(self.total(Decimal("100000.50")), 9000)

    def test_auto_flotte(self):
        self.assertEqual([self.total(900000, vehicules=n) for n in (1, 2, 3, 10)], [24000, 8000, 10000, 24000])
        self.assertEqual(self.police(900000, vehicules=10)["Detail"]["Formule"], "8 000 F + 2 000 F x 8 véhicules au-delà de 2")

    def test_courtes_periodes(self):
        fins = {1: date(2027, 1, 31), 2: date(2027, 2, 28), 3: date(2027, 3, 31), 4: date(2027, 4, 30), 6: date(2027, 6, 30),
                7: date(2027, 7, 31), 12: date(2027, 12, 31)}
        self.assertEqual({m: self.total(100000, expiration=f) for m, f in fins.items()},
                         {1: 1000, 2: 2500, 3: 2500, 4: 5000, 6: 5000, 7: 6000, 12: 6000})
        # Au-delà de 100 000 F : 1 et 3 mois inchangés, 6 mois au barème annuel sur la prime de la période
        self.assertEqual({m: self.total(100001, expiration=fins[m]) for m in (1, 3, 6)}, {1: 1000, 3: 2500, 6: 9000})

    def test_engins_deux_ou_trois_roues(self):
        # Manuel NSIA, catégorie 5 : 1 000 F par engin, comme à l'enregistrement du devis, jamais le barème des voitures
        r = self.police(28951, offre=ENGINS)
        self.assertEqual((int(r["Total"]), int(r["Compagnie"]), int(r["Cabinet"]), r["Detail"]), (1000, 500, 500, None))
        self.assertEqual([self.total(28951, offre=ENGINS, vehicules=n) for n in (1, 3)], [1000, 3000])
        self.assertEqual(self.total(28951, offre=ENGINS, expiration=date(2027, 1, 31)), 1000)
        self.assertEqual(self.total(28951, offre=ENGINS, effet=VEILLE), 1000)
        self.assertEqual(self.total(28951, offre=ENGINS, compagnie=AMSA), 1000)
        self.assertEqual(self.total(28951), 6000)
        # Montant réglé dans « Montants du moteur »
        self.cursor.execute("INSERT INTO lephare_parametre VALUES ('auto.moteur.1.cat5.accessoire_par_engin', '1500')")
        self.addCleanup(self.cursor.execute, "DELETE FROM lephare_parametre")
        self.assertEqual(self.total(28951, offre=ENGINS), 1500)

    # ------------------------------------------------------------ risques divers
    def test_risques_divers(self):
        bornes = [(100000, 10000), (250000, 15000), (500000, 20000), (1000000, 35000), (2500000, 50000), (5000000, 100000), (None, 100000)]
        for produit in (4, 7, 8, 9):
            self.tranches(bornes, produit=produit)
        self.assertEqual(self.total(750000, produit=9), 35000)
        # Au-delà de 5 000 000 F : 0,5 % + 50 000 F, 100 000 F au moins
        self.assertEqual([self.total(p, produit=9) for p in (10000000, 12000000, 100000000)], [100000, 110000, 550000])

    # ------------------------------------------------------------ transport
    def test_transport(self):
        self.assertEqual([int(self.cas(c)["Total"]) for c in ("AVENANT_CHI", "AVENANT_CHN", "AVENANT_ANA")], [2000, 2000, 2000])
        self.assertEqual(int(self.cas("TRANSPORT_AERIEN", 50000)["Total"]), 2500)
        self.assertEqual(int(self.cas("TRANSPORT_MARITIME", 9000000)["Total"]), 2500)
        self.assertEqual([int(self.cas("TRANSPORT_TERRESTRE", 50000, n)["Total"]) for n in (1, 3)], [6000, 18000])
        self.assertEqual([int(self.cas("TRANSPORT_CORPS_RC", p)["Total"]) for p in (300000, 500000, 500050, 1500000)], [10000, 10000, 10001, 30000])

    # ------------------------------------------------------------ santé
    def test_sante_hors_bareme(self):
        # Décision du 2026-12-16 : la Santé garde ses accessoires, leur partage et leurs procédures
        migration = importlib.import_module("configuration_api.migrations.0118_baremes_accessoires")
        self.assertNotIn("SANTE", {r["Cas"] for r in migration._regles()})
        self.assertIsNone(accessoires.cas_du_produit(5))
        r = self.police(300000, produit=5, offre=85)
        self.assertEqual((r["Total"], r["Detail"]), (ANCIEN, None))
        etapes = open(importlib.import_module("production.migrations.0258_accessoires_baremes_dates").__file__, encoding="utf-8").read()
        for fonction in ("accessoire_sante", "creation_devis_sante", "commission_courtier"):
            self.assertNotIn(fonction, etapes)

    # ------------------------------------------------------------ avenants
    def test_avenants(self):
        self.assertEqual([int(self.cas("AVENANT_INC", 40000, n)["Total"]) for n in (1, 5)], [2000, 10000])
        self.assertEqual(int(self.cas("AVENANT_RES", 120000)["Total"]), 6000)

    # ------------------------------------------------------------ non-régression
    def test_ancien_bareme_garde(self):
        # Autres compagnies, contrat antérieur à la date d'effet, offres MINENE, branches hors barème
        for options in ({"compagnie": SUNU}, {"compagnie": AMSA}, {"effet": VEILLE}, {"offre": 66, "produit": 2}, {"offre": 67, "produit": 8},
                        {"produit": 2}, {"produit": 3}):
            r = self.police(300000, **options)
            self.assertEqual(r["Total"], ANCIEN, options)
            self.assertIsNone(r["Detail"], options)
        self.assertEqual(self.total(300000, effet=EFFET), 12000)

    def test_date_d_effet_livree(self):
        # 16/12/2026, date donnée par OREOLE : la veille garde l'ancien barème
        livree = importlib.import_module("configuration_api.migrations.0118_baremes_accessoires").DATE_EFFET
        self.assertEqual(livree, date(2026, 12, 16))
        self.cursor.execute("UPDATE lephare_accessoire_bareme SET dateeffet = %s", [livree])
        self.addCleanup(self.cursor.execute, "UPDATE lephare_accessoire_bareme SET dateeffet = %s", [EFFET])
        self.assertEqual(self.total(300000, effet=livree, expiration=date(2027, 12, 15)), 12000)
        self.assertEqual(self.total(300000, effet=date(2026, 12, 15), expiration=date(2027, 12, 14)), ANCIEN)

    def test_sans_date_d_effet_rien_ne_change(self):
        self.cursor.execute("UPDATE lephare_accessoire_bareme SET dateeffet = NULL")
        self.addCleanup(self.cursor.execute, "UPDATE lephare_accessoire_bareme SET dateeffet = %s", [EFFET])
        self.assertIsNone(self.police(300000)["Detail"])

    def test_bareme_suivant(self):
        self.cursor.execute("INSERT INTO lephare_accessoire_bareme (idcompagnie, libelle, dateeffet, actif, offresexclues) "
                            "VALUES (%s, 'Barème suivant', %s, TRUE, '') RETURNING id", [NSIA, date(2028, 1, 1)])
        suivant = self.cursor.fetchone()[0]
        self.addCleanup(self.cursor.execute, "DELETE FROM lephare_accessoire_bareme WHERE id = %s", [suivant])
        self.cursor.execute("INSERT INTO lephare_accessoire_regle (idbareme, cas, montant, taux, montantunite, unitescomprises, minimum) "
                            "VALUES (%s, 'AUTO_MONO', 15000, 0, 0, 0, 0)", [suivant])
        self.addCleanup(self.cursor.execute, "DELETE FROM lephare_accessoire_regle WHERE idbareme = %s", [suivant])
        self.assertEqual(self.total(300000, effet=date(2027, 12, 31), expiration=date(2028, 12, 30)), 12000)
        self.assertEqual(self.total(300000, effet=date(2028, 1, 1), expiration=date(2028, 12, 31)), 15000)


class SansMigration(SimpleTestCase):
    """Serveur dont la base n'a pas encore les barèmes datés : ancien calcul seul."""

    def test_repli(self):
        curseur = mock.MagicMock()
        curseur.fetchone.side_effect = [(False,), (False,), (4500, 4500, 1305), (False,), (False,)]
        r = accessoires.accessoire_police(curseur, NSIA, 1, 3, 300000, EFFET, date(2027, 12, 31), 1)
        self.assertEqual((r["Total"], r["Cabinet"], r["Detail"]), (9000, 4500, None))
        self.assertIn("fn_get_accessoire(", curseur.execute.call_args_list[2].args[0])
