"""Prime imposée d'un devis désigné par son identifiant (production/imposition_devis.py, correctif du 2026-12-24) : le numéro est
partagé par l'affaire nouvelle et ses renouvellements, seul le devis demandé est écrit, avec les mêmes écritures que
sp_maj_manuelle_primes v2 ; l'écran « Imposer les primes » vise le devis transmis et non un autre devis du même numéro.

Les écritures sont essayées dans une base de test à elles, créée puis supprimée ; la ventilation sur les garanties y est
remplacée par un relevé des appels."""

from decimal import Decimal
from types import SimpleNamespace
from unittest import SkipTest, mock

import psycopg
from django.conf import settings
from django.test import SimpleTestCase
from rest_framework.test import APIRequestFactory, force_authenticate

from uranus.utils.migrations import load_sql_version

from . import views
from .imposition_devis import devis_du_numero, imposer_primes

BASE_ESSAI = "test_lephare_imposition_devis"
NUMERO = "118620125D0469A"
MONTANTS = ("primeimposee", "primeannuelle", "primenette", "accessoire", "taxe", "fga", "cedeao", "primettc")

SOCLE = """
CREATE TABLE stddevis (iddevis int PRIMARY KEY, numerodevis varchar(30), idproduit int, confirme boolean, archive boolean,
    primeimposee boolean, primeannuelle numeric, primenette numeric, accessoire numeric, taxe numeric, fga numeric, cedeao numeric,
    primettc numeric);
CREATE TABLE stdcontrat (idcontrat int PRIMARY KEY, iddevis int, numeropolice varchar(30), idquittance int, primeimposee boolean,
    primeannuelle numeric, primenette numeric, accessoire numeric, taxe numeric, fga numeric, cedeao numeric, primettc numeric);
CREATE TABLE stdquittance (idquittance int PRIMARY KEY, numeropolice varchar(30), primenette numeric, accessoire numeric,
    taxe numeric, primettc numeric);
CREATE TABLE ventilations (iddevis int);
CREATE PROCEDURE sp_lephare_ventiler_prime_imposee(integer) LANGUAGE sql AS 'INSERT INTO ventilations VALUES ($1)';
"""


def _connexion(base):
    d = settings.DATABASES["default"]
    return psycopg.connect(dbname=base, user=d["USER"], password=d["PASSWORD"], host=d["HOST"] or None, port=d["PORT"] or None,
                           autocommit=True, connect_timeout=5)


class EcrituresSurLeSeulDevis(SimpleTestCase):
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
        cls.cursor = cls.connexion.cursor()
        cls.cursor.execute(SOCLE)
        cls.cursor.execute(load_sql_version(__file__.replace("tests_imposition_devis.py", "migrations/x.py"),
                                            "procedures/sp_maj_manuelle_primes", 2))

    @classmethod
    def supprimer_base(cls):
        cls.connexion.close()
        with _connexion("postgres") as admin:
            admin.execute(f"DROP DATABASE IF EXISTS {BASE_ESSAI}")

    def setUp(self):
        self.cursor.execute("TRUNCATE stddevis, stdcontrat, stdquittance, ventilations")

    def devis(self, iddevis, numero=NUMERO, produit=1, confirme=False, archive=False, police=None):
        """Devis à 100 000 de prime nette (FGA 2 000, CEDEAO 1 000 en Auto) ; confirmé avec police : contrat et quittance."""
        self.cursor.execute("INSERT INTO stddevis VALUES (%s, %s, %s, %s, %s, FALSE, 100000, 102000, 5000, 15225, 2000, 1000, 122225)",
                            [iddevis, numero, produit, confirme, archive])
        if police:
            self.cursor.execute("INSERT INTO stdcontrat VALUES (%s, %s, %s, %s, FALSE, 100000, 102000, 5000, 15225, 2000, 1000, 122225)",
                                [iddevis, iddevis, police, iddevis])
            self.cursor.execute("INSERT INTO stdquittance VALUES (%s, %s, 102000, 5000, 15225, 122225)", [iddevis, police])

    def ligne(self, table, cle, valeur, colonnes=MONTANTS):
        self.cursor.execute(f"SELECT {', '.join(colonnes)} FROM {table} WHERE {cle} = %s", [valeur])
        return self.cursor.fetchone()

    def tout(self):
        lignes = []
        for table, cle in (("stddevis", "iddevis"), ("stdcontrat", "idcontrat"), ("stdquittance", "idquittance")):
            self.cursor.execute(f"SELECT * FROM {table} ORDER BY {cle}")
            lignes.append(self.cursor.fetchall())
        return lignes

    def test_renouvellement_seul_ecrit_sous_un_numero_partage(self):
        # Affaire nouvelle et renouvellement confirmés (police et quittance), renouvellement suivant non confirmé
        self.devis(1629, confirme=True, police="P1")
        self.devis(1645, confirme=True, police="P2")
        self.devis(1646)
        avant = self.tout()
        self.assertTrue(imposer_primes(self.cursor, 1646, 300000, 280000, 6000, 41470, 3000, 1000, 331470))
        self.assertEqual(self.ligne("stddevis", "iddevis", 1646),
                         (True, 300000, 283000, 6000, 41470, 3000, 1000, 331470))
        apres = self.tout()
        self.assertEqual([r for r in apres[0] if r[0] != 1646], [r for r in avant[0] if r[0] != 1646])
        self.assertEqual(apres[1:], avant[1:])
        self.cursor.execute("SELECT iddevis FROM ventilations")
        self.assertEqual(self.cursor.fetchall(), [(1646,)])

    def test_procedure_par_numero_ecrivait_un_autre_devis(self):
        # Ce que le correctif évite : sp_maj_manuelle_primes prend le premier devis lu sous le numéro
        self.devis(1629, confirme=True, police="P1")
        self.devis(1646)
        self.cursor.execute("CALL sp_maj_manuelle_primes(%s, 300000, 280000, 6000, 41470, 3000, 1000, 331470)", [NUMERO])
        self.assertEqual(self.ligne("stddevis", "iddevis", 1646)[0], False)
        self.assertEqual(self.ligne("stdcontrat", "idcontrat", 1629)[0], True)

    def test_memes_ecritures_que_la_procedure(self):
        # Numéro propre à chaque devis : la procédure et imposer_primes écrivent la même chose, police et quittance comprises
        for produit, (a, b) in ((1, (1, 2)), (5, (3, 4))):
            self.devis(a, numero=f"N{a}", produit=produit, confirme=True, police=f"P{a}")
            self.devis(b, numero=f"N{b}", produit=produit, confirme=True, police=f"P{b}")
            self.cursor.execute("CALL sp_maj_manuelle_primes(%s, 300000, 280000, 6000, 41470, 3000, 1000, 331470)", [f"N{a}"])
            imposer_primes(self.cursor, b, 300000, 280000, 6000, 41470, 3000, 1000, 331470)
            for table, cle, colonnes in (("stddevis", "iddevis", MONTANTS), ("stdcontrat", "idcontrat", MONTANTS),
                                         ("stdquittance", "idquittance", ("primenette", "accessoire", "taxe", "primettc"))):
                self.assertEqual(self.ligne(table, cle, a, colonnes), self.ligne(table, cle, b, colonnes), f"{table}, produit {produit}")
        # Hors Automobile : ni FGA ni CEDEAO
        self.assertEqual(self.ligne("stddevis", "iddevis", 4), (True, 300000, 280000, 6000, 41470, 0, 0, 331470))
        self.cursor.execute("SELECT iddevis FROM ventilations ORDER BY 1")
        self.assertEqual(self.cursor.fetchall(), [(1,), (2,), (3,), (4,)])

    def test_devis_absent(self):
        self.assertFalse(imposer_primes(self.cursor, 99, 1, 1, 0, 0, 0, 0, 1))
        self.cursor.execute("SELECT count(*) FROM ventilations")
        self.assertEqual(self.cursor.fetchone()[0], 0)

    def test_devis_vise_par_un_numero_seul(self):
        self.assertEqual(devis_du_numero(self.cursor, NUMERO), [])
        self.devis(1629, confirme=True)
        self.devis(1640, confirme=True)
        self.devis(1641, archive=True)
        # Tous confirmés : le dernier, dont l'imposition sera refusée
        self.assertEqual(devis_du_numero(self.cursor, NUMERO), [1640])
        self.devis(1646)
        self.assertEqual(devis_du_numero(self.cursor, f" {NUMERO} "), [1646])
        # Deux devis non confirmés : le numéro ne suffit pas
        self.devis(1650)
        self.assertEqual(devis_du_numero(self.cursor, NUMERO), [1646, 1650])


class EcranImposerLesPrimes(SimpleTestCase):
    """POST /api/majrecapprimes/ : devis désigné par son identifiant, numéro seul accepté s'il ne laisse pas de doute."""

    saisie = {"numero_devis": NUMERO, "prime_annuelle": 300000, "prime_nette": 280000, "accessoire": 6000, "taxe": 41470,
              "fga": 0, "cedeao": 0, "prime_ttc": 327470}

    def poster(self, devis, vises=(), **donnees):
        requete = APIRequestFactory().post("/api/majrecapprimes/", {**self.saisie, **donnees}, format="json")
        force_authenticate(requete, user=SimpleNamespace(is_authenticated=True, is_active=True))
        connus = {d.iddevis: d for d in devis}
        filtre = mock.Mock(side_effect=lambda pk, archive: mock.Mock(first=lambda: connus.get(pk)))
        # Garde centrale (droits, journal) hors sujet ici
        with mock.patch("autorisations.garde.controler"), mock.patch("autorisations.garde.apres_reponse"), \
             mock.patch.object(views.Devis.objects, "filter", filtre), \
             mock.patch.object(views, "devis_du_numero", return_value=list(vises)), \
             mock.patch.object(views, "imposer_primes") as imposer, \
             mock.patch.object(views, "connection"), mock.patch.object(views, "transaction"):
            reponse = views.PrimeUpdateAPIView.as_view()(requete)
        return reponse, imposer

    @staticmethod
    def un_devis(iddevis, confirme=False):
        return SimpleNamespace(iddevis=iddevis, numerodevis=NUMERO, confirme=confirme, produit_id=5, dateeffet=None)

    def test_devis_transmis_impose_meme_si_le_numero_porte_un_devis_confirme(self):
        reponse, imposer = self.poster([self.un_devis(1629, confirme=True), self.un_devis(1646)], vises=[1629], iddevis=1646)
        self.assertEqual(reponse.status_code, 200, reponse.data)
        self.assertEqual(imposer.call_args.args[1], 1646)

    def test_devis_confirme_refuse(self):
        reponse, imposer = self.poster([self.un_devis(1629, confirme=True)], iddevis=1629)
        self.assertEqual(reponse.status_code, 400)
        self.assertIn("déjà confirmé", reponse.data["message"])
        imposer.assert_not_called()

    def test_numero_d_un_autre_devis_refuse(self):
        reponse, imposer = self.poster([self.un_devis(1646)], iddevis=1646, numero_devis="118620126D4837U")
        self.assertEqual(reponse.status_code, 404)
        imposer.assert_not_called()

    def test_numero_seul(self):
        # Écran sans identifiant : le seul devis non confirmé du numéro
        reponse, imposer = self.poster([self.un_devis(1629, confirme=True), self.un_devis(1646)], vises=[1646])
        self.assertEqual(reponse.status_code, 200, reponse.data)
        self.assertEqual(imposer.call_args.args[1], 1646)
        # Deux devis non confirmés : refus expliqué, rien n'est écrit
        reponse, imposer = self.poster([self.un_devis(1646), self.un_devis(1650)], vises=[1646, 1650])
        self.assertEqual(reponse.status_code, 400)
        self.assertIn("Plusieurs devis non confirmés", reponse.data["message"])
        imposer.assert_not_called()
        reponse, imposer = self.poster([], vises=[])
        self.assertEqual(reponse.status_code, 404)

    def test_montants_transmis(self):
        reponse, imposer = self.poster([self.un_devis(1646)], iddevis=1646)
        self.assertEqual(reponse.status_code, 200, reponse.data)
        self.assertEqual([Decimal(v) for v in imposer.call_args.args[2:]],
                         [Decimal(v) for v in (300000, 280000, 6000, 41470, 0, 0, 327470)])
