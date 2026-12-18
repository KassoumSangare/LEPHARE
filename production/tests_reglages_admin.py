"""Règles rendues réglables dans l'administration (demande du 2026-12-17 : « augmente la possibilité d'action en tant qu'admin ») et
retrait des ayants droit IA « NAN » depuis le centre des corrections. Sans base de données : réglages simulés.

- les valeurs de départ de la migration production 0262 sont celles que le code appliquait : rien ne change à l'installation ;
- un réglage absent ou illisible laisse la valeur d'origine ; un réglage saisi remplace celle-ci ;
- un réglage se modifie avec le droit de son domaine (RAFAS, consommations santé, sinon paramétrage général) ;
- les réglages en tableau (« a | b | c ») sont contrôlés à l'enregistrement.
"""

import importlib
from contextlib import contextmanager
from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase

from autorisations import garde
from autorisations.catalogue import TOUS
from configuration_api import parametrage
from configuration_api.models import ParametreGeneral
from production import corrections, courrier_renouvellement, views_cockpit, views_suivi_commercial, views_tableau_de_bord
from production.views import ContratViewSet
from sante import consommations, consommations_analyse, consommations_pilotage, rafas_modeles

MIGRATION = importlib.import_module("production.migrations.0262_reglages_suivi_rafas_consommations")
REGLAGES = {p[1]: p for p in MIGRATION.PARAMETRES}
# valeurs de départ mises à jour depuis (0264 : appel de fonds de CLUB SAINT MICHEL repris des courriers d'OREOLE)
MISES_A_JOUR = importlib.import_module("production.migrations.0264_rafas_appel_club_saint_michel").NOUVELLES


def valeur(cle):
    return MISES_A_JOUR.get(cle, REGLAGES[cle][5])


@contextmanager
def reglages(valeurs):
    """valeur_parametre simulée : la valeur saisie pour la clé, sinon la valeur par défaut de l'appelant."""
    lire = mock.Mock(side_effect=lambda cle, defaut=None: valeurs.get(cle, defaut))
    with mock.patch.object(parametrage, "valeur_parametre", lire):
        yield lire


class ValeursDeDepart(SimpleTestCase):
    """Les réglages créés par la migration reprennent exactement les valeurs du code."""

    def test_alertes_et_delais(self):
        self.assertEqual(int(valeur("alertes.cockpit_echeance_jours")), views_cockpit.ECHEANCE_JOURS)
        self.assertEqual(int(valeur("alertes.cockpit_echeance_jours")), ContratViewSet.DELAI_RENOUVELLEMENT_JOURS)
        self.assertEqual(int(valeur("alertes.cockpit_echus_jours")), views_cockpit.ECHUS_DEPUIS_JOURS)
        self.assertEqual(int(valeur("alertes.crm_echeance_jours")), views_suivi_commercial.RENOUVELLEMENT_JOURS)
        self.assertEqual(int(valeur("alertes.crm_echues_jours")), views_suivi_commercial.ECHUES_DEPUIS_JOURS)
        self.assertEqual(int(valeur("alertes.delai_reversement_jours")), views_tableau_de_bord.DELAI_REVERSEMENT_JOURS)
        self.assertEqual(int(valeur("alertes.impaye_apres_jours")), views_tableau_de_bord.IMPAYE_APRES_JOURS)
        self.assertEqual(int(valeur("alertes.reclamation_ancienne_jours")), views_tableau_de_bord.RECLAMATION_ANCIENNE_JOURS)
        self.assertEqual(int(valeur("alertes.courrier_horizon_jours")), courrier_renouvellement.JOURS_APRES)

    def test_rafas(self):
        with reglages({}):
            sans_reglage = (rafas_modeles.defauts_exercice(), rafas_modeles.defauts_convention(), rafas_modeles.montants_entites(),
                            rafas_modeles.cotisations_convention())
        valeurs = {cle: valeur(cle) for cle in REGLAGES if cle.startswith("rafas.")}
        with reglages(valeurs):
            avec_reglages = (rafas_modeles.defauts_exercice(), rafas_modeles.defauts_convention(), rafas_modeles.montants_entites(),
                             rafas_modeles.cotisations_convention())
            self.assertEqual(rafas_modeles.plafond_famille("AM/O"), rafas_modeles.PLAFONDS_FAMILLE["AM/O"])
            self.assertEqual(rafas_modeles.plafond_famille("CADRES"), rafas_modeles.PLAFONDS_FAMILLE["CADRES"])
            self.assertEqual((rafas_modeles.alerte_bons(), rafas_modeles.alerte_pharmacie(), rafas_modeles.seuil_famille()),
                             (rafas_modeles.ALERTE_BONS, rafas_modeles.ALERTE_PHARMACIE, rafas_modeles.SEUIL_FAMILLE))
        self.assertEqual(sans_reglage, avec_reglages)
        self.assertEqual(sans_reglage[0], rafas_modeles.DEFAUTS_EXERCICE)
        self.assertEqual(sans_reglage[1], rafas_modeles.DEFAUTS_CONVENTION)
        self.assertEqual(sans_reglage[2], rafas_modeles.MONTANTS_ENTITES)
        self.assertEqual(sans_reglage[3], rafas_modeles.COTISATIONS_CONVENTION)

    def test_consommations(self):
        valeurs = {cle: valeur(cle) for cle in REGLAGES if cle.startswith("consommations.")}
        for actifs in ({}, valeurs):
            with reglages(actifs):
                self.assertEqual(consommations.seuil_bons(), consommations.SEUIL_BONS)
                self.assertEqual(consommations.seuil_pharmacie(), consommations.SEUIL_PHARMACIE)
                self.assertEqual(consommations.seuil_plafond(), consommations.SEUIL_PLAFOND)
                self.assertEqual(consommations.seuil_alerte_provision(), consommations.SEUIL_ALERTE_PROVISION)
        self.assertEqual(int(valeur("consommations.delai_tardif_jours")), consommations_analyse.DELAI_TARDIF)
        self.assertEqual(Decimal(valeur("consommations.actes_par_beneficiaire")), consommations_pilotage.SEUIL_ACTES)
        self.assertEqual(Decimal(valeur("consommations.cout_acte_coefficient")), consommations_pilotage.SEUIL_COUT_ACTE)

    def test_valeurs_acceptees_par_leur_propre_controle(self):
        for groupe, cle, libelle, _aide, type_, val, unite, minimum, maximum, _ordre in MIGRATION.PARAMETRES:
            p = ParametreGeneral(Cle=cle, Groupe=groupe, Libelle=libelle, Type=type_, Unite=unite,
                                 Minimum=None if minimum is None else Decimal(minimum), Maximum=None if maximum is None else Decimal(maximum))
            with self.subTest(cle=cle):
                self.assertTrue(parametrage._valider_parametre(p, val))
                self.assertLessEqual(len(cle), 80)
                self.assertLessEqual(len(libelle), 150)
                self.assertLessEqual(len(groupe), 40)


class ReglagesSaisis(SimpleTestCase):
    def test_reglage_saisi_remplace_la_valeur_du_code(self):
        with reglages({"rafas.seuil_alerte": Decimal("9000000"), "rafas.enfants_max": 5, "rafas.taux_honoraires": Decimal("7.25"),
                       "rafas.montants_entites": "CLUB SAINT MICHEL | 2 000 000 | 0\nAUTRE ENTREPRISE | 500000 | 250000",
                       "rafas.plafond_famille_cadres": Decimal("6000000"), "rafas.gestionnaire": "  "}):
            exercice = rafas_modeles.defauts_exercice()
            convention = rafas_modeles.defauts_convention()
            self.assertEqual(exercice["seuil_alerte_montant"], 9000000)
            self.assertEqual(exercice["taux_honoraires"], 7.25)
            self.assertEqual(convention["enfants_max"], 5)
            self.assertEqual(convention["composition_famille"], "Mr + Mme + 5 enfants")
            self.assertEqual(convention["gestionnaire"], "VITALIS SANTE")  # vide : valeur d'origine
            self.assertEqual(rafas_modeles.montants_entites(), {"CLUB SAINT MICHEL": {"seuil": 2000000, "appel": 0},
                                                                 "AUTRE ENTREPRISE": {"seuil": 500000, "appel": 250000}})
            self.assertEqual(rafas_modeles.college_type("CADRES")["plafond_famille"], 6000000)

    def test_tableau_illisible_garde_la_valeur_d_origine(self):
        with reglages({"rafas.cotisations_convention": "EXAT AGRICULTURE | CADRES"}):
            self.assertEqual(rafas_modeles.cotisations_convention(), rafas_modeles.COTISATIONS_CONVENTION)
        with reglages({"rafas.cotisations_convention": "EXAT AGRICULTURE | cadres | 800000"}):
            self.assertEqual(rafas_modeles.cotisation_convention("Exat Agriculture", "CADRES"), 800000)
            self.assertIsNone(rafas_modeles.cotisation_convention("Exat Agriculture", "AM/O"))

    def test_nombre_illisible_garde_la_valeur_d_origine(self):
        with reglages({"alertes.cockpit_echus_jours": "trente", "consommations.alerte_pharmacie": None}):
            self.assertEqual(views_cockpit.delais_echeances(), (30, 30))
            self.assertEqual(consommations.seuil_pharmacie(), Decimal("200000"))

    def test_delais_du_cockpit_et_du_portefeuille(self):
        with reglages({"alertes.cockpit_echeance_jours": 45, "alertes.cockpit_echus_jours": 15}):
            self.assertEqual(views_cockpit.delais_echeances(), (15, 45))
            self.assertEqual(ContratViewSet.delai_renouvellement(), 45)

    def test_seuils_des_consommations_en_pourcentage(self):
        with reglages({"consommations.seuil_plafond": Decimal("90"), "consommations.seuil_provision": Decimal("75")}):
            self.assertEqual(consommations.seuil_plafond(), Decimal("0.9"))
            self.assertEqual(consommations.seuil_alerte_provision(), Decimal("0.75"))
            self.assertEqual(consommations_analyse.situation_provision(100, 10, 76), "À surveiller")
            self.assertEqual(consommations_analyse.situation_provision(100, 10, 74), "Normale")

    def test_carences_du_programme(self):
        with reglages({"oreole.carence_maternite": 9, "oreole.carence_optique": 10, "oreole.carence_maladie": 3,
                       "sante.minene.carence_maternite": 10, "sante.minene.carence_optique": 10, "sante.minene.carence_soins_courants": 3}):
            self.assertEqual(consommations.carences(consommations.OREOLE), {"MATERNITE": 9, "OPTIQUE": 10, "DEFAUT": 3})
            self.assertEqual(consommations.carences(consommations.MINENE), {"MATERNITE": 10, "OPTIQUE": 10, "DEFAUT": 3})
        with reglages({}):
            self.assertEqual(consommations.carences(consommations.MINENE), {"MATERNITE": 9, "OPTIQUE": 10, "DEFAUT": 3})


class ReglagesEnTableau(SimpleTestCase):
    def _parametre(self, cle):
        return ParametreGeneral(Cle=cle, Libelle="Réglage", Type="texte_long")

    def test_lecture(self):
        self.assertEqual(parametrage.lire_tableau("A | 1 500 000 | 0\n\n B |2,5| 3 ", 3, (1, 2)),
                         [["A", Decimal("1500000"), Decimal("0")], ["B", Decimal("2.5"), Decimal("3")]])

    def test_saisie_refusee_en_nommant_la_ligne(self):
        for texte, attendu in (("A | 1", "ligne 1 : 3 valeurs"), ("A | 1 | 2\nB | x | 2", "ligne 2 : « x » n'est pas un nombre"),
                               ("A |  | 2", "ligne 1 : 3 valeurs"), ("A | -1 | 2", "ligne 1 : nombre négatif")):
            with self.subTest(texte=texte), self.assertRaises(parametrage.ErreurParametrage) as erreur:
                parametrage._valider_parametre(self._parametre("rafas.montants_entites"), texte)
            self.assertIn(attendu, str(erreur.exception))
            self.assertIn("exemple : CLUB SAINT MICHEL | 1500000 | 0", str(erreur.exception))

    def test_texte_libre_non_controle(self):
        self.assertEqual(parametrage._valider_parametre(self._parametre("documents.mentions_legales"), "A | 1"), "A | 1")


class DroitsDesReglages(SimpleTestCase):
    def test_droit_du_domaine(self):
        self.assertEqual(garde.droit_reglage("rafas.seuil_alerte"), "rafas.manage")
        self.assertEqual(garde.droit_reglage("consommations.seuil_plafond"), "consommations.fraude")
        self.assertEqual(garde.droit_reglage("alertes.cockpit_echeance_jours"), "parametrage.update")
        self.assertEqual(garde.droit_reglage(""), "parametrage.update")
        self.assertTrue({d for _p, d in garde.DROITS_REGLAGES} <= set(TOUS))

    def test_regle_de_la_route(self):
        requete = SimpleNamespace(method="PATCH", path="/api/parametrage/parametres/rafas.alerte_bons/", data={}, _request=None)
        vue = SimpleNamespace(kwargs={})
        with mock.patch.object(garde, "_donnees", return_value={}):
            regle = next(r for r in garde.REGLES if r.correspond("PATCH", "parametrage/parametres/rafas.alerte_bons/"))
            self.assertEqual(regle.droit(requete, vue), "rafas.manage")
            vue.kwargs = {"cle": "consommations.alerte_bons"}
            self.assertEqual(regle.droit(requete, vue), "consommations.fraude")
        # Les autres routes du paramétrage gardent le paramétrage général ou le droit des tarifs
        autre = next(r for r in garde.REGLES if r.correspond("PATCH", "parametrage/cabinet/"))
        self.assertEqual(autre.droit, "parametrage.update")
        tarifs = next(r for r in garde.REGLES if r.correspond("PATCH", "parametrage/sante/parametres/sante.minene.x/"))
        self.assertEqual(tarifs.droit, "tarifs.update")


class AyantsDroitNan(SimpleTestCase):
    def test_detection_declaree(self):
        code = next(d for d in corrections.DETECTIONS if d[0] == "ia_ayants_droit_nan")
        self.assertEqual(code[4:6], ("contrats.view", "contrats.admin_update"))
        self.assertIn("corrections.ayants_droit_nan", corrections.ACTIONS_CORRECTION)
        regle = next(r for r in garde.REGLES if r.correspond("POST", "corrections/ayants-droit-nan/"))
        self.assertEqual(regle.action, "corrections.ayants_droit_nan")

    def test_seuls_les_ayants_droit_vides_sont_retires(self):
        self.assertIn("= 'NAN'", corrections.SQL_AYANT_DROIT_NAN)
        self.assertIn("IN ('', 'NAN')", corrections.SQL_AYANT_DROIT_NAN)
        self.assertIn("COALESCE(a.part, 0) = 0", corrections.SQL_AYANT_DROIT_NAN)

    def _retirer(self, retires, id_client=None):
        curseur = mock.MagicMock()
        curseur.fetchall.return_value = retires
        connexion = mock.MagicMock()
        connexion.cursor.return_value.__enter__.return_value = curseur
        with mock.patch.object(corrections, "connection", connexion), mock.patch.object(corrections.transaction, "atomic"), \
                mock.patch.object(corrections, "completer_audit") as audit:
            resultat = corrections.retirer_ayants_droit_nan("requete", "Ancien import", id_client)
        return resultat, curseur, audit

    def test_retrait_d_un_client(self):
        resultat, curseur, audit = self._retirer([(11, 5)], id_client=5)
        suppression, params = curseur.execute.call_args_list[0][0]
        self.assertIn("DELETE FROM stdayantdroitia", suppression)
        self.assertIn("AND a.idassure = %s", suppression)
        self.assertEqual(params, [5])
        self.assertEqual(resultat["Message"], "1 ayant droit « NAN » retiré du client n° 5.")
        self.assertEqual(audit.call_args.kwargs["action"], "corrections.ayants_droit_nan")
        self.assertEqual(audit.call_args.kwargs["avant"], {"AyantsDroit": [{"IdAyantDroit": 11, "IdClient": 5, "Nom": "NAN"}]})

    def test_retrait_de_tous(self):
        resultat, curseur, _audit = self._retirer([(11, 5), (12, 6), (13, 6)])
        suppression, params = curseur.execute.call_args_list[0][0]
        self.assertNotIn("a.idassure = %s", suppression)
        self.assertEqual(params, [])
        self.assertEqual(curseur.execute.call_args_list[1][0][1], [[11, 12, 13]])
        self.assertEqual(resultat["Message"], "3 ayants droit « NAN » retirés (2 clients).")

    def test_rien_a_retirer(self):
        with self.assertRaises(corrections.ErreurCorrection):
            self._retirer([])
