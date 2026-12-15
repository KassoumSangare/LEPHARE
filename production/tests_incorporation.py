from datetime import date
from unittest import mock

from django.test import SimpleTestCase

from . import views
from .incorporation import ErreurRenouvellement, _cle_immatriculation, _verifier_periode, _verifier_periode_devis


class IncorporationPeriodeTests(SimpleTestCase):
    def setUp(self):
        self.jour = date(2026, 10, 31)
        self.debut = date(2026, 1, 1)
        self.echeance = date(2026, 12, 31)

    def test_accepte_une_date_future_dans_la_periode(self):
        _verifier_periode(date(2026, 11, 15), self.debut, self.echeance)

    def test_accepte_une_date_passee_dans_la_periode(self):
        _verifier_periode(date(2026, 4, 1), self.debut, self.echeance)
        _verifier_periode(self.debut, self.debut, self.echeance)
        _verifier_periode(self.echeance, self.debut, self.echeance)

    def test_refuse_une_date_apres_echeance(self):
        with self.assertRaises(ErreurRenouvellement):
            _verifier_periode(date(2027, 1, 1), self.debut, self.echeance)

    def test_refuse_une_date_avant_effet_du_contrat(self):
        with self.assertRaises(ErreurRenouvellement):
            _verifier_periode(date(2025, 12, 31), self.debut, self.echeance)

    def test_refuse_une_date_absente(self):
        with self.assertRaises(ErreurRenouvellement):
            _verifier_periode(None, self.debut, self.echeance)

    def test_devis_incorporation_seule_echeance_figee(self):
        _verifier_periode_devis("INC", self.debut, self.echeance, self.jour, self.echeance)
        _verifier_periode_devis("INC", self.debut, self.echeance, date(2026, 4, 1), self.echeance)
        with self.assertRaises(ValueError):
            _verifier_periode_devis("INC", self.debut, self.echeance, self.jour, self.jour)
        with self.assertRaises(ValueError):
            _verifier_periode_devis("INC", self.debut, self.echeance, date(2025, 12, 31), self.echeance)

    def test_periode_des_autres_mouvements_inchangee(self):
        _verifier_periode_devis("REN", self.debut, self.echeance, self.debut, self.debut)

    def test_immatriculation_comparee_sans_espaces_ni_tirets(self):
        self.assertEqual(_cle_immatriculation(" 5267 ja-01 "), _cle_immatriculation("5267JA01"))
        self.assertNotEqual(_cle_immatriculation("5267JA01"), _cle_immatriculation("5267JA02"))


class VehiculesAssuresFlotteTests(SimpleTestCase):
    """Fiche d'un contrat flotte (demande du 2026-12-03) : le véhicule incorporé figure dans la liste de la flotte."""

    def lire(self, vehicules, mouvements, en_cours):
        periode = {"NumeroPolice": "P1", "DateEffet": "2026-01-01", "DateExpiration": "2026-12-31", "IdDevisBase": 10,
                   "Mouvements": mouvements}
        curseur = mock.MagicMock()
        curseur.fetchall.return_value = en_cours
        connexion = mock.MagicMock()
        connexion.cursor.return_value.__enter__.return_value = curseur
        with mock.patch.object(views, "connection", connexion),                 mock.patch.object(views, "periode_contrat", return_value=periode),                 mock.patch.object(views, "objets_periode", return_value=[v["id"] for v in vehicules]),                 mock.patch.object(views, "_vehicules_flotte", return_value=vehicules):
            return views.vehicules_assures_flotte(1)

    @staticmethod
    def vehicule(identifiant, piece, matricule):
        return {"id": identifiant, "immatriculation": matricule, "piece": piece, "code_categorie": "201", "id_tarif": 1,
                "garanties": [{"id_garantie": 1}]}

    def test_vehicule_incorpore_ajoute_en_fin_de_liste(self):
        incorporation = {"IdContrat": 2, "Avenant": "INC", "LibelleAvenant": "INCORPORATION", "NumeroAvenant": "1",
                         "DateEffet": "2026-06-01"}
        r = self.lire([self.vehicule(11, 1, "AA1"), self.vehicule(5, 2, "BB2"), self.vehicule(12, 1, "CC3")],
                      [incorporation], [])
        self.assertEqual([v["immatriculation"] for v in r["Vehicules"]], ["AA1", "CC3", "BB2"])
        self.assertEqual([v["rang"] for v in r["Vehicules"]], [1, 2, 3])
        self.assertEqual([v["incorpore"] for v in r["Vehicules"]], [False, False, True])
        self.assertIsNone(r["Vehicules"][0]["mouvement"])
        self.assertEqual(r["Vehicules"][2]["mouvement"]["DateEffet"], "2026-06-01")
        self.assertNotIn("garanties", r["Vehicules"][0])
        self.assertEqual(r["IncorporationsEnCours"], [])

    def test_incorporation_en_devis_donnee_a_part(self):
        r = self.lire([self.vehicule(11, 1, "AA1")], [], [(30, "D30", date(2026, 9, 1), ["DD4", ""])])
        self.assertEqual(len(r["Vehicules"]), 1)
        self.assertEqual(r["IncorporationsEnCours"],
                         [{"IdDevis": 30, "NumeroDevis": "D30", "DateEffet": "2026-09-01", "Vehicules": ["DD4"]}])

    def test_autre_avenant_garde_son_libelle(self):
        changement = {"IdContrat": 3, "Avenant": "CHI", "LibelleAvenant": "CHANGEMENT D'IMMATRICULATION",
                      "NumeroAvenant": "2", "DateEffet": "2026-03-01"}
        r = self.lire([self.vehicule(11, 3, "AA9")], [changement], [])
        self.assertFalse(r["Vehicules"][0]["incorpore"])
        self.assertEqual(r["Vehicules"][0]["mouvement"]["Avenant"], "CHI")


class PeriodeRenouveleeTests(SimpleTestCase):
    """Incorporation sur un contrat déjà renouvelé (demande du 2026-12-11) : la période du contrat reste ouverte jusqu'à son échéance,
    sans toucher au contrat de l'année suivante (production.renouvellement.contrat_base_periode)."""

    CONTRAT = {"numeropolice": "P1", "dateeffet": date(2026, 1, 1), "annule": 0}
    BASE_N = {"idcontrat": 10, "iddevis": 100, "numeropolice": "P1", "dateeffet": date(2026, 1, 1), "dateexpiration": date(2026, 12, 31)}
    BASE_N1 = {"idcontrat": 20, "iddevis": 200, "numeropolice": "P1", "dateeffet": date(2027, 1, 1), "dateexpiration": date(2027, 12, 31)}

    def appeler(self, jour, suivante=True, resiliee=False, migration=True, ailleurs=None):
        from . import renouvellement as r
        reponses = [[self.CONTRAT], [self.BASE_N], [self.BASE_N1] if suivante else [], [{"x": 1}] if resiliee else []]
        with mock.patch.object(r, "_lignes", side_effect=reponses) as lignes, \
                mock.patch.object(r, "renouvelee_ailleurs", return_value=ailleurs), \
                mock.patch.object(r, "avenants_par_periode", return_value=migration), \
                mock.patch.object(r, "_contrat_base", return_value=self.BASE_N1) as derniere:
            resultat = r.contrat_base_periode(mock.Mock(), 10, jour=jour)
        return resultat, derniere, lignes

    def test_contrat_renouvele_ouvert_jusqu_a_son_echeance(self):
        for jour in (date(2026, 12, 11), date(2026, 12, 31)):
            resultat, derniere, _ = self.appeler(jour)
            self.assertEqual(resultat["idcontrat"], 10)
            derniere.assert_not_called()

    def test_periode_de_la_date_d_effet_du_contrat(self):
        _, _, lignes = self.appeler(date(2026, 12, 11))
        sql, params = lignes.call_args_list[1].args[1], lignes.call_args_list[1].args[2]
        self.assertIn("c.dateeffet::date <= %s", sql)
        self.assertEqual(params, ["P1", date(2026, 1, 1), 10])

    def test_derniere_periode_inchangee(self):
        resultat, derniere, _ = self.appeler(date(2026, 12, 11), suivante=False)
        self.assertEqual(resultat["idcontrat"], 20)
        derniere.assert_called_once()

    def test_periode_echue_sur_le_contrat_en_cours(self):
        resultat, derniere, _ = self.appeler(date(2027, 1, 1))
        self.assertEqual(resultat["idcontrat"], 20)
        derniere.assert_called_once()

    def test_periode_echue_sur_le_contrat_en_cours_deja_renouvele(self):
        from . import renouvellement as r
        # Fiche de 2025 ouverte fin 2026, 2027 déjà émis : la période de 2026, pas celle de 2027
        ancienne = {**self.BASE_N, "idcontrat": 5, "dateeffet": date(2025, 1, 1), "dateexpiration": date(2025, 12, 31)}
        reponses = [[{**self.CONTRAT, "dateeffet": date(2025, 1, 1)}], [ancienne], [self.BASE_N1], [{"idcontrat": 10}],
                    [self.CONTRAT], [self.BASE_N], [self.BASE_N1], []]
        with mock.patch.object(r, "_lignes", side_effect=reponses), mock.patch.object(r, "renouvelee_ailleurs", return_value=None), \
                mock.patch.object(r, "avenants_par_periode", return_value=True), mock.patch.object(r, "_contrat_base") as derniere:
            self.assertEqual(r.contrat_base_periode(mock.Mock(), 5, jour=date(2026, 12, 15))["idcontrat"], 10)
        derniere.assert_not_called()

    def test_renouvelee_chez_une_autre_compagnie_ouverte_jusqu_a_l_echeance(self):
        resultat, derniere, _ = self.appeler(date(2026, 12, 11), suivante=False, ailleurs={"police": "Q1"})
        self.assertEqual(resultat["idcontrat"], 10)
        derniere.assert_not_called()

    def test_police_resiliee_dans_la_periode_refusee(self):
        with self.assertRaisesRegex(ErreurRenouvellement, "résiliée"):
            self.appeler(date(2026, 12, 11), resiliee=True)

    def test_sans_la_migration_0254_refuse(self):
        with self.assertRaisesRegex(ErreurRenouvellement, "0254"):
            self.appeler(date(2026, 12, 11), migration=False)

    def test_objets_de_la_periode(self):
        from . import renouvellement as r
        curseur = mock.Mock()
        curseur.fetchall.return_value = [("AB 1",), ("AB 2",)]
        with mock.patch.object(r, "avenants_par_periode", return_value=True):
            self.assertEqual(r.objets_de_la_periode(curseur, "P1", date(2026, 1, 1), date(2026, 12, 31)), ["AB 1", "AB 2"])
        self.assertIn("fn_liste_objets_assures_periode", curseur.execute.call_args.args[0])
        with mock.patch.object(r, "avenants_par_periode", return_value=False):
            r.objets_de_la_periode(curseur, "P1", date(2026, 1, 1), date(2026, 12, 31))
        self.assertIn("fn_liste_objets_assures(%s)", curseur.execute.call_args.args[0])
