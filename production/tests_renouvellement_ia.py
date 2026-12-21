"""Individuelle Accidents renouvelée et confirmée seule (règle de l'utilisateur du 2026-12-09 : un renouvellement IA n'a pas à coupler
les trois polices d'un package Oreole Santé ou MINENE ; un devis IA doit devenir un contrat sans détour), sans base de données."""

from datetime import date
from unittest import mock

from django.test import SimpleTestCase

from . import minene_package
from .database import verifier_ia_tarifee
from .renouvellement import _periode


class CurseurSuite:
    """Renvoie les lignes prévues dans l'ordre des fetchone et note les requêtes."""

    def __init__(self, *lignes):
        self.lignes, self.requetes = list(lignes), []

    def execute(self, sql, params=None):
        self.requetes.append((" ".join(sql.split()), params))

    def fetchone(self):
        return self.lignes.pop(0) if self.lignes else None

    def __enter__(self):
        return self

    def __exit__(self, *erreur):
        return False


class SansRequete:
    def execute(self, *args):
        raise AssertionError("aucune requête attendue")


def devis_ia(ttc=0, primes_lignes=0, lignes=1, acte="REN", produit=2):
    """Ligne lue par verifier_ia_tarifee."""
    return (produit, ttc, "118611826D0001A ", 10, 10, False, primes_lignes, lignes, acte)


def contrat(effet, expiration, produit=1, duree=5, connexe=""):
    return {"idduree": duree, "idproduit": produit, "policeconnexe": connexe,
            "dateeffet": date.fromisoformat(effet), "dateexpiration": date.fromisoformat(expiration)}


class DureeReconduite(SimpleTestCase):
    """Demande du 2026-12-21 : un contrat de 6 mois se renouvelle pour 6 mois, la proposition reconduit la durée du contrat."""

    def verifier(self, base, effet, expiration, **dates):
        self.assertEqual(_periode(SansRequete(), base, **dates), (date.fromisoformat(effet), date.fromisoformat(expiration)))

    def test_durees_en_mois(self):
        for effet, expiration, nouvel_effet, nouvelle_expiration in (
            ("2026-01-08", "2026-07-07", "2026-07-08", "2027-01-07"),  # 6 mois
            ("2026-01-01", "2026-06-30", "2026-07-01", "2026-12-31"),  # avant : 30/12
            ("2026-07-01", "2026-12-31", "2027-01-01", "2027-06-30"),  # avant : l'année civile avec une durée libre
            ("2026-07-02", "2026-12-31", "2027-01-01", "2027-06-30"),
            ("2026-07-01", "2026-09-30", "2026-10-01", "2026-12-31"),  # 3 mois
            ("2026-11-01", "2026-11-30", "2026-12-01", "2026-12-31"),  # 1 mois
            ("2026-08-31", "2026-09-30", "2026-10-01", "2026-10-31"),
            ("2025-12-23", "2026-12-22", "2026-12-23", "2027-12-22"),  # 1 an
            ("2027-03-01", "2028-02-29", "2028-03-01", "2029-02-28"),
        ):
            for duree in (1, 3, 4, 5):
                with self.subTest(effet=effet, expiration=expiration, duree=duree):
                    self.verifier(contrat(effet, expiration, duree=duree), nouvel_effet, nouvelle_expiration)

    def test_duree_libre_en_mois_et_jours(self):
        self.verifier(contrat("2026-06-03", "2027-01-11"), "2027-01-12", "2027-08-20")
        self.verifier(contrat("2025-10-23", "2025-12-31"), "2026-01-01", "2026-03-09")

    def test_voyage_annuel_code_mensuel(self):
        self.verifier(contrat("2026-07-07", "2027-07-06", produit=3, duree=1), "2027-07-07", "2028-07-06")

    def test_date_d_effet_modifiee_meme_duree(self):
        self.verifier(contrat("2026-07-30", "2026-10-29"), "2026-11-03", "2027-02-02", date_effet="2026-11-03")
        self.verifier(contrat("2026-01-08", "2026-07-07"), "2026-08-01", "2027-01-31", date_effet="2026-08-01")

    def test_dates_choisies_gardees(self):
        self.verifier(contrat("2026-02-03", "2026-12-31"), "2027-01-01", "2027-09-30", date_effet="2027-01-01", date_expiration="2027-09-30")

    def test_polices_de_groupe_au_31_decembre_sur_l_annee_civile(self):
        for produit, connexe in ((2, ""), (5, ""), (10, ""), (8, "FICTIVE")):
            with self.subTest(produit=produit):
                self.verifier(contrat("2026-02-03", "2026-12-31", produit, connexe=connexe), "2027-01-01", "2027-12-31")
                self.verifier(contrat("2026-02-01", "2026-12-31", produit, connexe=connexe), "2027-01-01", "2027-12-31")
                self.verifier(contrat("2026-07-01", "2026-12-31", produit, connexe=connexe), "2027-01-01", "2027-06-30")
        self.verifier(contrat("2026-02-03", "2026-12-31", 8), "2027-01-01", "2027-11-29")


class DevisIaAZeroFranc(SimpleTestCase):
    def test_autre_produit_ou_devis_tarife_non_touche(self):
        curseur = CurseurSuite(devis_ia(produit=1))
        verifier_ia_tarifee(curseur, 5)
        curseur = CurseurSuite(devis_ia(ttc=30000))
        verifier_ia_tarifee(curseur, 5)
        self.assertEqual(len(curseur.requetes), 1)

    def test_ia_minene_au_tarif_du_package(self):
        curseur = CurseurSuite(devis_ia(primes_lignes=116192), (200000,))
        with mock.patch.object(minene_package, "tarifer_ia_seule", return_value=True) as tarif:
            verifier_ia_tarifee(curseur, 5)
        tarif.assert_called_once_with(curseur, 5)
        # La finalisation, qui multiplierait une seconde fois par les adhérents, n'est pas appelée
        self.assertFalse(any("sp_finalisation_devis" in sql for sql, _p in curseur.requetes))

    def test_entete_a_zero_tarife_depuis_ses_lignes(self):
        curseur = CurseurSuite(devis_ia(primes_lignes=4240), (None,), (6000,))
        with mock.patch.object(minene_package, "tarifer_ia_seule", return_value=False):
            verifier_ia_tarifee(curseur, 5)
        self.assertTrue(curseur.requetes[1][0].startswith("CALL sp_finalisation_devis"))
        self.assertEqual(curseur.requetes[1][1][:3], [5, 10, 10])

    def test_devis_sans_prime_refuse(self):
        curseur = CurseurSuite(devis_ia(acte="AFN"))
        with mock.patch.object(minene_package, "tarifer_ia_seule", return_value=False):
            with self.assertRaisesMessage(ValueError, "Le devis IA 118611826D0001A est à 0 F"):
                verifier_ia_tarifee(curseur, 5)

    def test_incorporation_vide_laissee_a_son_propre_controle(self):
        verifier_ia_tarifee(CurseurSuite(devis_ia(lignes=0, acte="INC")), 5)


class ConfirmationHorsPackageMinene(SimpleTestCase):
    def _confirmer(self, seule):
        curseur = CurseurSuite()
        with mock.patch.object(minene_package, "connection") as connexion, \
                mock.patch.object(minene_package, "_sante", side_effect=[None, {"iddevis": 7, "codeavenant": "REN", "confirme": False}]), \
                mock.patch.object(minene_package, "_ia_confirmee_seule", return_value=seule), \
                mock.patch.object(minene_package, "_sante_du_lie", return_value=7), \
                mock.patch.object(minene_package, "emettre", return_value={"Emis": ["Santé", "IA", "RC"], "Produits": {
                    "Sante": {"IdDevis": 7, "IdContrat": 70}, "IA": {"IdDevis": 9, "IdContrat": 90}}}) as emettre:
            connexion.cursor.return_value = curseur
            return minene_package.confirmation_depuis_registre(9, 1), emettre

    def test_ia_liee_a_la_police_confirmee_seule(self):
        resultat, emettre = self._confirmer(True)
        self.assertIsNone(resultat)  # confirmation habituelle (save_contract) : l'IA seule
        emettre.assert_not_called()

    def test_ia_creee_avec_le_devis_sante_reste_au_package(self):
        resultat, emettre = self._confirmer(False)
        emettre.assert_called_once_with(7, 1)
        self.assertEqual(resultat[0], 90)

    def test_lien_par_numero_de_devis_sante_seulement(self):
        curseur = CurseurSuite((1,))
        self.assertTrue(minene_package._ia_confirmee_seule(curseur, 9))
        sql, params = curseur.requetes[0]
        self.assertIn("NOT EXISTS (SELECT 1 FROM stddevis s WHERE s.idproduit = 5 AND NOT COALESCE(s.confirme, FALSE)", sql)
        self.assertIn("TRIM(s.numerodevis) = TRIM(x.numeropoliceconnexe)", sql)
        self.assertEqual(params, [9])


class TarifIaMinene(SimpleTestCase):
    def test_hors_ia_minene_rien_n_est_ecrit(self):
        curseur = CurseurSuite(None)
        self.assertFalse(minene_package.tarifer_ia_seule(curseur, 9))
        curseur = CurseurSuite((date(2027, 1, 1), ""))
        self.assertFalse(minene_package.tarifer_ia_seule(curseur, 9))

    def test_tarif_des_adherents_de_la_police(self):
        curseur = CurseurSuite((date(2027, 1, 1), "1186123263069Y"))
        with mock.patch.object(minene_package, "_adherents_police", return_value=8) as adherents, \
                mock.patch.object(minene_package, "_ecrire_primes_annoncees") as ecrire:
            self.assertTrue(minene_package.tarifer_ia_seule(curseur, 9))
        adherents.assert_called_once_with(curseur, "1186123263069Y", 0)
        ecrire.assert_called_once_with(curseur, "IA", 9, date(2027, 1, 1), 8)
        # La prime imposée l'an dernier n'est pas reconduite : pas de filtre sur primeimposee
        self.assertNotIn("primeimposee", curseur.requetes[0][0])


class ConfirmationRcMinene(SimpleTestCase):
    """RC chef de famille MINENE (règle de l'utilisateur du 2026-12-09 : « en RC, pour un devis ou un renouvellement, le système essaie
    de générer 3 polices, ce qui n'est pas normal ») : une RC ne déclenche jamais le package Santé + IA + RC."""

    def _confirmer(self, rc):
        curseur = CurseurSuite()
        with mock.patch.object(minene_package, "connection") as connexion, mock.patch.object(minene_package, "transaction"), \
                mock.patch.object(minene_package, "_sante", side_effect=[None, {"iddevis": 7, "codeavenant": "REN", "confirme": False}]), \
                mock.patch.object(minene_package, "_ia_confirmee_seule", return_value=False), \
                mock.patch.object(minene_package, "_rc_du_devis", return_value=rc), \
                mock.patch.object(minene_package, "_sante_du_lie", return_value=7), \
                mock.patch.object(minene_package, "tarifer_rc_seule") as tarifer, \
                mock.patch.object(minene_package, "emettre") as emettre:
            connexion.cursor.return_value = curseur
            try:
                return minene_package.confirmation_depuis_registre(9, 1), emettre, tarifer, None
            except minene_package.ErreurMinene as erreur:
                return None, emettre, tarifer, erreur

    def test_rc_liee_a_la_police_tarifee_et_confirmee_seule(self):
        # Devis RC de renouvellement (ou créé depuis la police Santé) alors que la Santé est elle-même en renouvellement : avant, le
        # package Santé + IA + RC était émis
        resultat, emettre, tarifer, erreur = self._confirmer({"SanteEnDevis": None})
        self.assertIsNone(resultat)  # confirmation habituelle (save_contract) : la RC seule
        self.assertIsNone(erreur)
        emettre.assert_not_called()
        tarifer.assert_called_once()
        self.assertEqual(tarifer.call_args.args[1:], (9, 1))

    def test_rc_creee_avec_un_devis_sante_attend_la_sante(self):
        resultat, emettre, tarifer, erreur = self._confirmer({"SanteEnDevis": "D2026-0042"})
        self.assertIsNone(resultat)
        self.assertIn("devis Santé MINENE n° D2026-0042", str(erreur))
        emettre.assert_not_called()
        tarifer.assert_not_called()

    def test_devis_rc_reconnu_par_son_produit(self):
        self.assertIsNone(minene_package._rc_du_devis(CurseurSuite(None), 9))
        curseur = CurseurSuite((None,))
        self.assertEqual(minene_package._rc_du_devis(curseur, 9), {"SanteEnDevis": None})
        sql, params = curseur.requetes[0]
        self.assertIn("x.idproduit = 8", sql)
        self.assertIn("TRIM(s.numerodevis) = TRIM(x.numeropoliceconnexe)", sql)
        self.assertEqual(params, [9])
        self.assertEqual(minene_package._rc_du_devis(CurseurSuite(("D1",)), 9), {"SanteEnDevis": "D1"})

    def test_tarif_rc_seule(self):
        with mock.patch.object(minene_package, "_lignes", return_value=[]), mock.patch.object(minene_package, "_creer_rc") as creer:
            self.assertFalse(minene_package.tarifer_rc_seule(None, 9, 1))
        creer.assert_not_called()
        devis = {"idclient": 5, "dateeffet": date(2027, 4, 16), "dateexpiration": date(2028, 4, 15), "numeropolice": "1186123263154C",
                 "idduree": 4, "idterme": 1, "idavenant": 2}
        with mock.patch.object(minene_package, "_lignes", return_value=[devis]) as lignes, \
                mock.patch.object(minene_package, "_creer_rc") as creer, mock.patch.object(minene_package, "_controler_tarif") as controle:
            self.assertTrue(minene_package.tarifer_rc_seule("curseur", 9, 1))
        # Procédure de la base sur la police Santé (adhérents de la police), avenant du devis gardé, puis contrôle au tarif MINENE
        creer.assert_called_once_with(devis, 1, id_devis=9, id_avenant=2)
        controle.assert_called_once_with("curseur", "RC", 9, devis)
        self.assertIn("d.idproduit = 8", lignes.call_args.args[1])
        self.assertEqual(lignes.call_args.args[2], [9, minene_package.OFFRE_RC])


class IaDuPackageOreole(SimpleTestCase):
    """Renouvellement d'un package Oreole Santé : l'IA émise l'an dernier reste un renouvellement de sa police."""

    ENTETE = {"DateEffet": date(2027, 1, 1), "DateExpiration": date(2027, 12, 31)}
    IA_2026 = {"iddevis": 40, "idcontrat": 4, "dateexpiration": date(2026, 12, 31)}

    def _patchs(self, contrat_ia):
        from sante import oreole

        return oreole, mock.patch.object(oreole, "_base_sante", return_value=({}, {"iddevis_ia": 40})), \
            mock.patch.object(oreole, "_base_lie", return_value=contrat_ia)

    def test_ia_renouvelee_seule_reprise_par_le_package(self):
        from sante import oreole

        contrat_2027 = {"iddevis": 50, "idcontrat": 5, "dateexpiration": date(2027, 12, 31)}
        self.assertEqual(oreole._ia_renouvelee_seule(SansRequete(), contrat_2027, {"iddevis_ia": 40}, self.ENTETE), 50)

    def test_sans_ia_emise_l_an_dernier(self):
        oreole, base, lie = self._patchs(None)
        with base, lie:
            self.assertEqual(oreole._ia_du_renouvellement(SansRequete(), 1, self.ENTETE, 61, 1), 61)

    def test_devis_ren_garde(self):
        oreole, base, lie = self._patchs(self.IA_2026)
        with base, lie:
            self.assertEqual(oreole._ia_du_renouvellement(CurseurSuite(("REN", False)), 1, self.ENTETE, 61, 1), 61)

    def test_affaire_nouvelle_remplacee_par_le_renouvellement_archive(self):
        # IA décochée puis recochée : le devis REN avait été archivé et une affaire nouvelle créée (nouvelle police)
        oreole, base, lie = self._patchs(self.IA_2026)
        curseur = CurseurSuite(("AFN", False))
        with base, lie, mock.patch.object(oreole, "_retirer_devis") as retirer, \
                mock.patch.object(oreole, "_ia_renouvelee_seule", return_value=None), \
                mock.patch.object(oreole, "_lignes", return_value=[{"iddevis": 62}]), \
                mock.patch.object(oreole, "_renouveler_contrat") as renouveler:
            self.assertEqual(oreole._ia_du_renouvellement(curseur, 1, self.ENTETE, 61, 1), 62)
        retirer.assert_called_once_with(curseur, 61)
        renouveler.assert_not_called()
        self.assertIn(("UPDATE stddevis SET archive = FALSE, datearchivage = NULL WHERE iddevis = %s", [62]), curseur.requetes)

    def test_affaire_nouvelle_emise_gardee(self):
        oreole, base, lie = self._patchs(self.IA_2026)
        with base, lie, mock.patch.object(oreole, "_retirer_devis") as retirer:
            self.assertEqual(oreole._ia_du_renouvellement(CurseurSuite(("AFN", True)), 1, self.ENTETE, 61, 1), 61)
        retirer.assert_not_called()

    def test_emission_refusee_tant_que_l_ia_reste_en_affaire_nouvelle(self):
        oreole, base, lie = self._patchs({**self.IA_2026, "numeropolice": "1186119263284L "})
        package = {"acte": "REN", "iddevis_ia": 61, "idcontratbase": 3}
        with base, lie:
            with self.assertRaisesMessage(Exception, "la police IA 1186119263284L existe"):
                oreole._controler_ia_renouvelee(CurseurSuite(("AFN", False)), package)
            # Devis REN, ou affaire nouvelle déjà émise : rien à refuser
            oreole._controler_ia_renouvelee(CurseurSuite(("REN", False)), package)
            oreole._controler_ia_renouvelee(CurseurSuite(("AFN", True)), package)
        oreole._controler_ia_renouvelee(SansRequete(), {**package, "acte": "AFN"})
