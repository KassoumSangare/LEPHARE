"""Auteur de la saisie d'un devis ou d'un contrat (production/auteurs_saisie.py). Sans base."""
from types import SimpleNamespace
from unittest import mock

from django.db import DatabaseError
from django.test import SimpleTestCase

from production import auteurs_saisie as au

NOMS = {7: "Awa Essai", 8: "Koffi Essai", 9: "Validateur Essai"}


class CurseurFactice:
    """Journal : premier devis créé, premières saisies, confirmations ; comptes : leurs noms."""

    def __init__(self, premier=100, saisies=None, confirmations=None):
        self.premier, self.saisies, self.confirmations = premier, saisies or {}, confirmations or {}
        self.requetes = []

    def __enter__(self):
        return self

    def __exit__(self, *erreur):
        return False

    def execute(self, sql, params=None):
        self.requetes.append((sql, params))
        if "MIN(CASE" in sql:
            self.lignes = [(self.premier,)]
        elif "'devis.validate'" in sql:
            self.lignes = [(str(d), self.confirmations[d]) for d in map(int, params[0]) if d in self.confirmations]
        elif "account_uranususer" in sql:
            self.lignes = [(i, NOMS[i]) for i in params[0] if i in NOMS]
        else:
            self.lignes = [(str(d), self.saisies[d]) for d in map(int, params[0]) if d in self.saisies]

    def fetchone(self):
        return self.lignes[0]

    def fetchall(self):
        return self.lignes


def devis(pk, operateur=None):
    return SimpleNamespace(pk=pk, idoperateur=operateur)


def contrat(pk, iddevis, operateur=None):
    return SimpleNamespace(pk=pk, iddevis_id=iddevis, idoperateur=operateur)


class Auteurs(SimpleTestCase):
    def _lire(self, fonction, objets, **journal):
        curseur = CurseurFactice(**journal)
        with mock.patch.object(au, "connection", SimpleNamespace(cursor=lambda: curseur)):
            return fonction(objets), curseur.requetes

    def test_auteur_enregistre_sur_le_devis(self):
        noms, requetes = self._lire(au.auteurs_devis, [devis(150, 7)], saisies={150: 8})
        self.assertEqual(noms[150]["saisi_par"], "Awa Essai")
        self.assertEqual(len(requetes), 1)  # le journal n'est pas lu quand l'auteur est connu

    def test_auteur_retrouve_dans_le_journal(self):
        noms, _ = self._lire(au.auteurs_devis, [devis(150)], saisies={150: 8})
        self.assertEqual(noms[150]["saisi_par"], "Koffi Essai")

    def test_devis_anterieur_au_journal_jamais_attribue(self):
        # Un collègue a modifié après coup un devis plus ancien que le journal : son nom n'est pas donné pour l'auteur
        noms, _ = self._lire(au.auteurs_devis, [devis(50)], saisies={50: 8})
        self.assertEqual(noms[50]["saisi_par"], "")

    def test_seule_la_creation_journalisee_designe_l_auteur(self):
        # Une modification par un collègue n'en fait jamais l'auteur (traçabilité, 2026-12-18)
        _, requetes = self._lire(au.auteurs_devis, [devis(150)], saisies={150: 8})
        recherche = next(sql for sql, _ in requetes if "DISTINCT ON" in sql)
        self.assertIn("action = 'devis.create'", recherche)
        self.assertNotIn("devis.update", recherche)

    def test_journal_vide(self):
        noms, _ = self._lire(au.auteurs_devis, [devis(150)], premier=None, saisies={150: 8})
        self.assertEqual(noms[150]["saisi_par"], "")

    def test_contrat_saisi_et_confirme(self):
        noms, _ = self._lire(au.auteurs_contrats, [contrat(1, 150, 7), contrat(2, 151), contrat(3, None)],
                             saisies={151: 8}, confirmations={150: 9})
        self.assertEqual(noms[1], {"saisi_par": "Awa Essai", "confirme_par": "Validateur Essai"})
        self.assertEqual(noms[2], {"saisi_par": "Koffi Essai", "confirme_par": ""})
        self.assertEqual(noms[3], {"saisi_par": "", "confirme_par": ""})

    def test_aucun_objet_aucune_requete(self):
        noms, requetes = self._lire(au.auteurs_devis, [])
        self.assertEqual((noms, requetes), ({}, []))


class Signature(SimpleTestCase):
    def _signer(self, *arguments, erreur=None):
        curseur = mock.MagicMock()
        curseur.__enter__.return_value = curseur
        curseur.execute.side_effect = erreur
        with mock.patch.object(au, "connection", SimpleNamespace(cursor=lambda: curseur)), \
                mock.patch.object(au.transaction, "atomic", return_value=mock.MagicMock(__exit__=mock.Mock(return_value=False))):
            au.signer_devis(*arguments)
        return curseur

    def test_auteur_pose_sans_remplacer_un_auteur_existant(self):
        sql, parametres = self._signer(150, 7).execute.call_args[0]
        self.assertIn("COALESCE(idoperateur, 0) = 0", sql)
        self.assertEqual(parametres, [7, 150])

    def test_rien_sans_devis_ou_sans_compte(self):
        self._signer(0, 7).execute.assert_not_called()
        self._signer(150, None).execute.assert_not_called()

    def test_echec_sans_perdre_le_devis(self):
        with self.assertLogs(au.logger, "ERROR"):
            self._signer(150, 7, erreur=DatabaseError("refus"))
