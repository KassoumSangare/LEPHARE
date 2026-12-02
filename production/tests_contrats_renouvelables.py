"""Contrats qui se renouvellent (règle du 2026-12-02 : ni Voyage non annuel ni Transport GUCE), sans base de données."""

from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase

from .contrats_renouvelables import (ID_PRODUIT_TRANSPORT, ID_PRODUIT_VOYAGE, message_non_renouvelable, se_renouvelle,
                                     sql_se_renouvelle)
from .management.commands.avis_echeance import contrats_qui_se_renouvellent
from .renouvellement import ErreurRenouvellement, _verifier_renouvelable


class CurseurReponse:
    """Renvoie la ligne prévue et note les requêtes."""

    def __init__(self, ligne=None, lignes=None):
        self.ligne, self.lignes, self.requetes = ligne, lignes or [], []

    def execute(self, sql, params=None):
        self.requetes.append((" ".join(sql.split()), params))

    def fetchone(self):
        return self.ligne

    def fetchall(self):
        return self.lignes

    def __enter__(self):
        return self

    def __exit__(self, *erreur):
        return False


class Regle(SimpleTestCase):
    def test_condition_sql(self):
        sql = " ".join(sql_se_renouvelle("x").split())
        # Voyage : un an jour pour jour ou durée annuelle ; Transport : police annuelle hors GUCE seulement ; autres : oui
        self.assertIn(f"CASE x.idproduit WHEN {ID_PRODUIT_VOYAGE} THEN (COALESCE(x.idduree, 0) = 4", sql)
        self.assertIn("(x.dateexpiration::date - x.dateeffet::date) BETWEEN 364 AND 365", sql)
        self.assertIn(f"WHEN {ID_PRODUIT_TRANSPORT} THEN EXISTS (", sql)
        self.assertIn("tc.numeropolice = x.numeropolice AND ta.typepolice = 'ANNUELLE'", sql)
        self.assertIn("ELSE TRUE END, FALSE)", sql)
        self.assertNotIn("%", sql)

    def test_lecture_d_un_contrat(self):
        self.assertTrue(se_renouvelle(CurseurReponse((True,)), 12))
        self.assertFalse(se_renouvelle(CurseurReponse((False,)), 12))
        self.assertFalse(se_renouvelle(CurseurReponse(None), 12))

    def test_messages(self):
        self.assertIn("voyage non annuel", message_non_renouvelable(ID_PRODUIT_VOYAGE))
        self.assertIn("Transport", message_non_renouvelable(ID_PRODUIT_TRANSPORT))
        self.assertEqual(message_non_renouvelable(1), "Ce contrat ne se renouvelle pas.")


class PageRenouvellement(SimpleTestCase):
    def test_voyage_non_annuel_refuse(self):
        curseur = CurseurReponse((False,))
        with self.assertRaisesMessage(ErreurRenouvellement, "voyage non annuel"):
            _verifier_renouvelable(curseur, {"idcontrat": 40, "idproduit": ID_PRODUIT_VOYAGE})
        # Règle lue sur le contrat de base de la période (affaire nouvelle ou dernier renouvellement)
        self.assertEqual(curseur.requetes[0][1], [40])

    def test_transport_refuse(self):
        with self.assertRaisesMessage(ErreurRenouvellement, "Transport"):
            _verifier_renouvelable(CurseurReponse((False,)), {"idcontrat": 41, "idproduit": ID_PRODUIT_TRANSPORT})

    def test_contrat_qui_se_renouvelle(self):
        _verifier_renouvelable(CurseurReponse((True,)), {"idcontrat": 42, "idproduit": ID_PRODUIT_VOYAGE})


class AvisEcheance(SimpleTestCase):
    def test_seuls_les_contrats_qui_se_renouvellent(self):
        contrats = [SimpleNamespace(id_contrat=i) for i in (1, 2, 3)]
        curseur = CurseurReponse(lignes=[(1,), (3,)])
        with mock.patch("production.management.commands.avis_echeance.connection") as connexion:
            connexion.cursor.return_value = curseur
            retenus = contrats_qui_se_renouvellent(contrats)
        self.assertEqual([c.id_contrat for c in retenus], [1, 3])
        self.assertEqual(curseur.requetes[0][1], [[1, 2, 3]])

    def test_liste_vide_sans_requete(self):
        with mock.patch("production.management.commands.avis_echeance.connection") as connexion:
            self.assertEqual(contrats_qui_se_renouvellent([]), [])
            connexion.cursor.assert_not_called()
