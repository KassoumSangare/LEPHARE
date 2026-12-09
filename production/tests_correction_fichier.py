"""Correction d'un contrat par fichier (production/correction_fichier.py) : règles d'ouverture, sans base (curseur simulé)."""

from datetime import date, datetime

from django.test import SimpleTestCase

from .correction_fichier import ENTETE, _branche, _ecarts_entete, _route, blocages


class CurseurVide:
    """Aucune ligne liée : ni reprise, ni package, ni mouvement récent, ni commission, ni reversement, ni sinistre."""

    description = []

    def execute(self, *args, **kwargs):
        return None

    def fetchone(self):
        return None

    def fetchall(self):
        return []


def contrat(**valeurs):
    base = {"idcontrat": 1, "iddevis": 10, "idquittance": 100, "idproduit": 2, "flotte": True, "numeropolice": "P1",
            "numeropolicecompagnie": "", "annule": 0, "codeavenant": "AFN", "mouvement": "AFFAIRE NOUVELLE",
            "numeroquittance": "Q1", "devis_confirme": True}
    base.update(valeurs)
    return base


class OuvertureCorrectionFichierTests(SimpleTestCase):
    def test_branche_sans_ecran_de_devis(self):
        # Transport (produit 6) : corrigé champ par champ
        refus = blocages(CurseurVide(), contrat(idproduit=6))
        self.assertEqual(len(refus), 1)
        self.assertIn("pas d'écran de devis", refus[0])

    def test_contrat_sans_devis(self):
        self.assertIn("pas d'écran de devis", blocages(CurseurVide(), contrat(iddevis=None))[0])

    def test_automobile_mono_et_flotte_recevables(self):
        self.assertEqual(blocages(CurseurVide(), contrat(idproduit=1, flotte=False)), [])
        self.assertEqual(blocages(CurseurVide(), contrat(idproduit=1, flotte=True)), [])

    def test_toutes_les_branches_a_ecran_recevables(self):
        # Demande du 2026-12-09 : un contrat émis se rouvre en modification comme un devis, quelle que soit sa branche
        for produit in (2, 3, 4, 5, 7, 8, 9, 10):
            self.assertEqual(blocages(CurseurVide(), contrat(idproduit=produit)), [], produit)

    def test_libelle_et_ecran_de_la_branche(self):
        self.assertEqual(_branche(contrat(idproduit=1, flotte=False, produit="AUTOMOBILE")), "Automobile")
        self.assertEqual(_branche(contrat(idproduit=1, flotte=True, produit="AUTOMOBILE")), "flotte Automobile")
        self.assertEqual(_branche(contrat(idproduit=9, produit="")), "Tous Dommages")
        self.assertEqual(_route(contrat(idproduit=3, iddevis=77)), "/user/quotes/voyage?edit=77")
        self.assertEqual(_route(contrat(idproduit=8, iddevis=78)), "/user/quotes/rc?edit=78")

    def test_renouvellement_recevable_avenant_refuse(self):
        self.assertEqual(blocages(CurseurVide(), contrat(codeavenant="REN", mouvement="RENOUVELLEMENT")), [])
        refus = blocages(CurseurVide(), contrat(codeavenant="INC", mouvement="INCORPORATION"))
        self.assertTrue(any("affaire nouvelle ou un renouvellement" in r for r in refus))

    def test_contrat_annule(self):
        self.assertTrue(any("annulé" in r for r in blocages(CurseurVide(), contrat(annule=5))))

    def test_devis_deja_rouvert(self):
        self.assertTrue(any("pas confirmé" in r for r in blocages(CurseurVide(), contrat(devis_confirme=False))))
        # À la confirmation, le devis rouvert n'est pas un refus
        self.assertEqual(blocages(CurseurVide(), contrat(devis_confirme=False), a_l_ouverture=False), [])

    def test_commission_apporteur_payee(self):
        class Curseur(CurseurVide):
            def execute(self, sql, params=None):
                self.dernier = sql

            def fetchone(self):
                if "to_regclass" in self.dernier:
                    return (True,)
                return (1,) if "lephare_commission_apporteur" in self.dernier and "PAYEE" in self.dernier else None

        self.assertTrue(any("apporteur" in r for r in blocages(Curseur(), contrat())))


class CurseurEntete(CurseurVide):
    """En-tête du contrat puis du devis, dans l'ordre des lectures de _ecarts_entete."""

    def __init__(self, contrat, devis):
        self.lignes = [tuple(contrat[c] for c in ENTETE), tuple(devis[c] for c in ENTETE)]

    def fetchone(self):
        return self.lignes.pop(0)


def entete(**valeurs):
    base = {"idclient": 5, "idassure": 5, "idcompagnie": 1, "idaperiteur": 1, "coassurance": False, "dateeffet": datetime(2026, 1, 1),
            "heuredebut": "00:00", "dateexpiration": datetime(2026, 12, 31), "idduree": 4, "idterme": 1, "periode": 12, "echeance": "",
            "bonus_malus": 0, "numeropolicecompagnie": "NSIA-1"}
    base.update(valeurs)
    return base


class EnteteCorrectionFichierTests(SimpleTestCase):
    def test_entete_identique(self):
        self.assertEqual(_ecarts_entete(CurseurEntete(entete(), entete()), 1, 10), {})

    def test_date_sans_heure_et_texte_complete_ne_comptent_pas(self):
        devis = entete(dateeffet=date(2026, 1, 1), numeropolicecompagnie="NSIA-1   ")
        self.assertEqual(_ecarts_entete(CurseurEntete(entete(), devis), 1, 10), {})

    def test_souscripteur_et_echeance_changes_suivent(self):
        devis = entete(idclient=9, dateexpiration=datetime(2027, 1, 31))
        self.assertEqual(_ecarts_entete(CurseurEntete(entete(), devis), 1, 10), {"idclient": 9, "dateexpiration": datetime(2027, 1, 31)})

    def test_valeur_absente_du_devis_ne_vide_pas_le_contrat(self):
        self.assertEqual(_ecarts_entete(CurseurEntete(entete(), entete(idterme=None, numeropolicecompagnie=None)), 1, 10), {})

    def test_ouverture_le_devis_reprend_le_contrat(self):
        # Échéance corrigée sur le contrat par l'onglet Contrat, restée ancienne sur le devis
        contrat_corrige = entete(dateexpiration=datetime(2027, 3, 31))
        self.assertEqual(_ecarts_entete(CurseurEntete(contrat_corrige, entete()), 1, 10, vers_contrat=False),
                         {"dateexpiration": datetime(2027, 3, 31)})
