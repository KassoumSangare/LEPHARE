"""Police d'un devis à confirmer (production/contrat_precedent.py, correctif du 2026-12-24) : un devis repris d'URANUS sans
IdOldHist est rattaché au dernier contrat de base de son affaire (même numéro de devis), sinon refusé avec un message au lieu de
l'erreur « une valeur NULL viole la contrainte NOT NULL de la colonne numeropolice » ; une police neuve demande le code du
cabinet chez la compagnie.

Essayé dans une base de test à elle, créée puis supprimée."""

from datetime import date
from unittest import SkipTest

import psycopg
from django.conf import settings
from django.test import SimpleTestCase

from .contrat_precedent import relier_contrat_precedent, verifier_code_intermediaire

BASE_ESSAI = "test_lephare_contrat_precedent"
NUMERO = "118620125D0469A"
AVENANTS = {"AFN": 1, "REN": 2, "MOD": 3, "RES": 4}

SOCLE = """
CREATE TABLE stdavenant (idavenant int PRIMARY KEY, codeavenant varchar(5), libelleavenant varchar(50));
INSERT INTO stdavenant VALUES (1, 'AFN', 'Affaire nouvelle'), (2, 'REN', 'Renouvellement'), (3, 'MOD', 'Modification'),
    (4, 'RES', 'Résiliation');
CREATE TABLE stddevis (iddevis int PRIMARY KEY, idavenant int, idoldhist int, numerodevis varchar(30), dateeffet timestamptz,
    confirme boolean, idintermediaire int, idcompagnie int);
CREATE TABLE stdcontrat (idcontrat int PRIMARY KEY, iddevis int, idavenant int, numeropolice varchar(30), dateeffet timestamptz);
CREATE TABLE stdintermediairecompagnie (idintermediaire int, idcompagnie int, codeintermediaire varchar(10));
CREATE TABLE stdcompagnie (idcompagnie int PRIMARY KEY, raisonsociale varchar(50));
INSERT INTO stdcompagnie VALUES (1, 'NSIA ASSURANCES'), (2, 'AMSA ASSURANCES');
"""


def _connexion(base):
    d = settings.DATABASES["default"]
    return psycopg.connect(dbname=base, user=d["USER"], password=d["PASSWORD"], host=d["HOST"] or None, port=d["PORT"] or None,
                           autocommit=True, connect_timeout=5)


class PoliceDuDevisAConfirmer(SimpleTestCase):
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

    @classmethod
    def supprimer_base(cls):
        cls.connexion.close()
        with _connexion("postgres") as admin:
            admin.execute(f"DROP DATABASE IF EXISTS {BASE_ESSAI}")

    def setUp(self):
        self.cursor.execute("TRUNCATE stddevis, stdcontrat, stdintermediairecompagnie")

    def devis(self, iddevis, acte, effet, police=None, numero=NUMERO, idoldhist=0, compagnie=1):
        """Devis de l'affaire ; avec une police : confirmé, et son contrat (même identifiant que le devis)."""
        self.cursor.execute("INSERT INTO stddevis VALUES (%s, %s, %s, %s, %s, %s, 1, %s)",
                            [iddevis, AVENANTS[acte], idoldhist, numero, effet, bool(police), compagnie])
        if police:
            self.cursor.execute("INSERT INTO stdcontrat VALUES (%s, %s, %s, %s, %s)", [iddevis, iddevis, AVENANTS[acte], police, effet])

    def idoldhist(self, iddevis):
        self.cursor.execute("SELECT idoldhist FROM stddevis WHERE iddevis = %s", [iddevis])
        return self.cursor.fetchone()[0]

    def affaire_uranus(self):
        """Affaire nouvelle 2009, modification du même jour, renouvellements 2023 et 2024 : tous sans IdOldHist."""
        self.devis(1629, "AFN", date(2009, 11, 30), police="1186201250291B")
        self.devis(1630, "MOD", date(2009, 11, 30), police="1186201250291B")
        self.devis(1644, "REN", date(2023, 1, 1), police="1186201250291B")
        self.devis(1645, "REN", date(2024, 1, 1), police="1186201250291B")

    def test_renouvellement_uranus_rattache_a_la_derniere_periode(self):
        self.affaire_uranus()
        self.devis(1646, "REN", date(2027, 1, 1))
        self.assertEqual(relier_contrat_precedent(self.cursor, 1646), 1645)
        self.assertEqual(self.idoldhist(1646), 1645)

    def test_renouvellement_prefere_la_periode_precedente_a_un_contrat_du_meme_jour(self):
        self.affaire_uranus()
        self.devis(1647, "REN", date(2025, 1, 1), police="1186201250291B")
        self.devis(1648, "REN", date(2025, 1, 1))
        self.assertEqual(relier_contrat_precedent(self.cursor, 1648), 1645)

    def test_avenant_du_meme_jour_que_l_affaire_nouvelle(self):
        self.devis(1629, "AFN", date(2009, 11, 30), police="1186201250291B")
        self.devis(1700, "MOD", date(2009, 11, 30))
        self.assertEqual(relier_contrat_precedent(self.cursor, 1700), 1629)

    def test_contrat_posterieur_ou_d_une_autre_affaire_ignore(self):
        self.affaire_uranus()
        self.devis(1800, "REN", date(2026, 1, 1), police="9999201250001A", numero="AUTRE")
        self.devis(1649, "REN", date(2023, 6, 1))
        self.assertEqual(relier_contrat_precedent(self.cursor, 1649), 1644)

    def test_lien_existant_garde(self):
        self.affaire_uranus()
        self.devis(1900, "REN", date(2025, 1, 1), numero="11862013D0001B", idoldhist=1644)
        self.assertIsNone(relier_contrat_precedent(self.cursor, 1900))
        self.assertEqual(self.idoldhist(1900), 1644)

    def test_lien_vers_un_contrat_disparu_refait_par_l_affaire(self):
        self.affaire_uranus()
        self.devis(1646, "REN", date(2027, 1, 1), idoldhist=555)
        self.assertEqual(relier_contrat_precedent(self.cursor, 1646), 1645)

    def test_sans_contrat_de_l_affaire_refuse_avec_un_message(self):
        self.devis(1629, "AFN", date(2009, 11, 30))  # affaire nouvelle jamais confirmée
        self.devis(1646, "REN", date(2027, 1, 1))
        with self.assertRaisesRegex(ValueError, f"Le devis {NUMERO} \\(renouvellement\\) ne retrouve pas le contrat"):
            relier_contrat_precedent(self.cursor, 1646)
        self.assertEqual(self.idoldhist(1646), 0)

    def test_affaire_nouvelle_non_concernee(self):
        self.devis(2000, "AFN", date(2027, 1, 1))
        self.assertIsNone(relier_contrat_precedent(self.cursor, 2000))

    def test_police_neuve_sans_code_du_cabinet_refusee(self):
        self.devis(2000, "AFN", date(2027, 1, 1), compagnie=2)
        self.cursor.execute("INSERT INTO stdintermediairecompagnie VALUES (1, 1, '1186')")
        with self.assertRaisesRegex(ValueError, "pas de code intermédiaire chez AMSA ASSURANCES"):
            verifier_code_intermediaire(self.cursor, 2000)
        self.cursor.execute("INSERT INTO stdintermediairecompagnie VALUES (1, 2, '2050')")
        verifier_code_intermediaire(self.cursor, 2000)

    def test_code_du_cabinet_sans_objet_pour_un_renouvellement(self):
        self.affaire_uranus()
        self.devis(1646, "REN", date(2027, 1, 1), compagnie=2)
        verifier_code_intermediaire(self.cursor, 1646)
