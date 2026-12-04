"""Formule MINENE suivant la taille de la famille (formules_minene.py) : au-delà de la tranche, formule suivante ; en deçà, formule
précédente. Sans base de données : curseur simulé qui répond selon la requête et garde trace des écritures."""

import re
from datetime import date

from django.test import SimpleTestCase

from decimal import Decimal

from .formules_minene import ErreurFormule, _montant_ou_rien, garder_choix, prime_nette_pour_ttc, prime_visee, ranger_familles, texte
from .utils import _facteur_famille, _repartir_surprime


class CurseurSimule:
    def __init__(self, regles):
        self.regles, self.requetes, self.reponse = regles, [], []

    def execute(self, sql, params=None):
        sql = " ".join(sql.split())
        self.requetes.append((sql, params))
        self.reponse = []
        for motif, reponse in self.regles:
            if re.search(motif, sql):
                self.reponse = reponse
                break

    def fetchone(self):
        if isinstance(self.reponse, list):
            return self.reponse[0] if self.reponse else None
        return self.reponse

    def fetchall(self):
        return self.reponse if isinstance(self.reponse, list) else [self.reponse]

    def ecritures(self, debut):
        return [params for sql, params in self.requetes if sql.startswith(debut)]


EFFET, ECHEANCE = date(2026, 1, 1), date(2026, 12, 31)


def famille(option, mini, maxi, taille, offre=19):
    # adhérent, couverture, offre, offre commerciale (idtarif), collège, zone, effet, échéance, option, min, max, taille, nom
    return (5, 10, offre, 87, 1, 2, EFFET, ECHEANCE, option, mini, maxi, taille, "KOUASSI JEAN")


def regles(familles, adaptee=(18, "FAMILLE"), couverture=(11,), confirme=False, creee=(77, 900, "")):
    return [
        (r"^SELECT COALESCE\(confirme", (confirme,)),
        (r"^SELECT a\.idadherent", familles),
        (r"^SELECT f\.idoffre, f\.option", adaptee),
        (r"^SELECT idfiliale FROM stdfiliale", couverture),
        (r"^CALL sp_saisie_filiale_sante", creee),
    ]


class FormuleSuivantLaTaille(SimpleTestCase):
    def test_famille_plus_de_trois_personnes_passe_en_famille(self):
        curseur = CurseurSimule(regles([famille("FAMILLE PLUS", 4, 6, 3)]))
        passages = ranger_familles(curseur, 12, 900)
        self.assertEqual(passages, [{"IdAdherent": 5, "Famille": "KOUASSI JEAN", "Taille": 3, "Avant": "FAMILLE PLUS", "Apres": "FAMILLE"}])
        self.assertEqual(curseur.ecritures("UPDATE stdadherent"), [[11, 5, 900]])
        # Formule cherchée dans la même offre commerciale, pour la taille de la famille
        self.assertEqual(curseur.ecritures("SELECT f.idoffre, f.option"), [[87, 3]])
        # Couverture vidée retirée
        self.assertEqual(curseur.ecritures("DELETE FROM stdfiliale"), [[[10], 900]])
        self.assertEqual(texte(passages[0]), "Famille KOUASSI JEAN (3 personnes) : elle passe de FAMILLE PLUS à FAMILLE.")

    def test_famille_de_quatre_passe_en_famille_plus(self):
        curseur = CurseurSimule(regles([famille("FAMILLE", 2, 3, 4, offre=18)], adaptee=(19, "FAMILLE PLUS"), couverture=(12,)))
        self.assertEqual(ranger_familles(curseur, 12, 900)[0]["Apres"], "FAMILLE PLUS")
        self.assertEqual(curseur.ecritures("UPDATE stdadherent"), [[12, 5, 900]])

    def test_famille_d_une_personne_passe_en_solo(self):
        curseur = CurseurSimule(regles([famille("FAMILLE", 2, 3, 1, offre=18)], adaptee=(17, "SOLO")))
        self.assertEqual(ranger_familles(curseur, 12, 900)[0]["Apres"], "SOLO")

    def test_famille_dans_sa_tranche_inchangee(self):
        for option, mini, maxi, taille in (("FAMILLE", 2, 3, 2), ("FAMILLE", 2, 3, 3), ("FAMILLE PLUS", 4, 6, 6), ("SOLO", 1, 1, 1)):
            curseur = CurseurSimule(regles([famille(option, mini, maxi, taille)]))
            self.assertEqual(ranger_familles(curseur, 12, 900), [])
            self.assertFalse(curseur.ecritures("UPDATE"))

    def test_couverture_creee_si_le_devis_n_en_a_pas(self):
        curseur = CurseurSimule(regles([famille("FAMILLE PLUS", 4, 6, 2)], couverture=[]))
        ranger_familles(curseur, 12, 900)
        appel = curseur.ecritures("CALL sp_saisie_filiale_sante")[0]
        # Collège, formule, zone, dates de la couverture d'origine, source, opérateur, nouvelle couverture, devis
        self.assertEqual(appel[:9], [1, 18, 2, EFFET, ECHEANCE, "S", 12, 0, 900])
        self.assertEqual(curseur.ecritures("UPDATE stdadherent"), [[77, 5, 900]])

    def test_famille_trop_grande_sans_formule_refusee(self):
        curseur = CurseurSimule(regles([famille("FAMILLE PLUS", 4, 6, 7)], adaptee=[]))
        with self.assertRaisesRegex(ErreurFormule, "aucune formule de l'offre n'accueille une famille de 7 personnes"):
            ranger_familles(curseur, 12, 900)

    def test_devis_confirme_non_touche(self):
        curseur = CurseurSimule(regles([famille("FAMILLE PLUS", 4, 6, 2)], confirme=True))
        self.assertEqual(ranger_familles(curseur, 12, 900), [])
        self.assertEqual(len(curseur.requetes), 1)

    def test_apercu_garde_les_couvertures(self):
        curseur = CurseurSimule(regles([famille("FAMILLE PLUS", 4, 6, 3)]))
        ranger_familles(curseur, 12, 900, retirer_vides=False)
        self.assertFalse(curseur.ecritures("DELETE"))

    def test_retrait_d_une_personne_vise_sa_famille(self):
        curseur = CurseurSimule(regles([famille("FAMILLE PLUS", 4, 6, 3)]))
        ranger_familles(curseur, 12, 900, id_adherent=5)
        sql, params = next((s, p) for s, p in curseur.requetes if s.startswith("SELECT a.idadherent"))
        self.assertIn("AND a.idadherent = %s", sql)
        self.assertEqual(params, [900, 12, 5])


def famille_choisie(option, mini, maxi, taille, taille_choisie, option_choisie=None, offre=19):
    # Famille dont la formule a été choisie à la main (lephare_sante_formule de la formule choisie : son option)
    return famille(option, mini, maxi, taille, offre) + (offre, taille_choisie, option_choisie or option)


def regles_choix(familles, **kw):
    return [(r"^SELECT to_regclass", (True,))] + regles(familles, **kw)


class FormuleChoisieEtPrimeImposee(SimpleTestCase):
    """Demande du 2026-12-04 : formule choisie à la main pour une famille d'un groupe, gardée tant que la famille ne franchit pas une
    borne de cette formule dans le sens de son changement ; prime imposée saisie en TTC."""

    def test_garder_choix(self):
        # FAMILLE PLUS (4 à 6) choisie pour 2 personnes
        self.assertTrue(garder_choix(2, 2, 4, 6))
        self.assertTrue(garder_choix(3, 2, 4, 6))   # une personne de plus : toujours dans la formule
        self.assertFalse(garder_choix(1, 2, 4, 6))  # une de moins, sous le minimum : formule de la taille
        self.assertFalse(garder_choix(7, 6, 4, 6))  # au-delà du maximum
        self.assertTrue(garder_choix(5, 6, 4, 6))   # une de moins, au-dessus du minimum
        self.assertTrue(garder_choix(1, None, 2, 3))  # taille du choix inconnue : choix gardé

    def test_famille_plus_choisie_pour_deux_personnes_gardee(self):
        curseur = CurseurSimule(regles_choix([famille_choisie("FAMILLE PLUS", 4, 6, 2, 2)]))
        self.assertEqual(ranger_familles(curseur, 12, 900), [])
        self.assertFalse(curseur.ecritures("UPDATE"))

    def test_choix_garde_et_taille_mise_a_jour_quand_la_famille_grandit(self):
        curseur = CurseurSimule(regles_choix([famille_choisie("FAMILLE PLUS", 4, 6, 3, 2)]))
        self.assertEqual(ranger_familles(curseur, 12, 900), [])
        self.assertEqual(curseur.ecritures("UPDATE lephare_minene_famille SET taillechoisie"), [[3, 5]])
        self.assertFalse(curseur.ecritures("UPDATE stdadherent"))

    def test_choix_oublie_quand_la_famille_passe_sous_le_minimum(self):
        curseur = CurseurSimule(regles_choix([famille_choisie("FAMILLE PLUS", 4, 6, 1, 2)], adaptee=(17, "SOLO")))
        self.assertEqual(ranger_familles(curseur, 12, 900)[0]["Apres"], "SOLO")
        self.assertEqual(curseur.ecritures("UPDATE lephare_minene_famille SET idoffrechoisie = NULL"), [[5]])
        self.assertEqual(curseur.ecritures("UPDATE stdadherent"), [[11, 5, 900]])

    def test_choix_d_une_autre_option_oublie(self):
        # Famille passée depuis dans une autre formule (montée par la base à l'ajout d'un membre) : la règle de la taille reprend
        curseur = CurseurSimule(regles_choix([famille_choisie("FAMILLE PLUS", 4, 6, 3, 2, option_choisie="FAMILLE")]))
        self.assertEqual(ranger_familles(curseur, 12, 900)[0]["Apres"], "FAMILLE")
        self.assertTrue(curseur.ecritures("UPDATE lephare_minene_famille SET idoffrechoisie = NULL"))

    def test_sans_migration_rien_ne_change(self):
        curseur = CurseurSimule(regles([famille("FAMILLE PLUS", 4, 6, 2)]))
        self.assertEqual(ranger_familles(curseur, 12, 900)[0]["Apres"], "FAMILLE")
        sql = next(s for s, _ in curseur.requetes if s.startswith("SELECT a.idadherent"))
        self.assertNotIn("lephare_minene_famille", sql)

    def test_prime_nette_pour_une_ttc_imposee(self):
        # FAMILLE (accessoire 12 000 F, taxe 8 %) imposée à 500 000 F TTC
        prime = prime_nette_pour_ttc(500000, 12000, 960, 8)
        self.assertEqual(prime, Decimal("450962.9630"))
        self.assertEqual(round(prime * Decimal("1.08") + 12000 + 960), 500000)
        # Barème FAMILLE : 543 556 F de prime nette pour 600 000 F TTC
        self.assertEqual(round(prime_nette_pour_ttc(600000, 12000, 960, 8)), 543556)


class ImpositionParMontant(SimpleTestCase):
    """Demande du 2026-12-04 : imposition d'une famille MINENE sur chaque montant du tableau des primes (prime de base, surprimes,
    réduction, prime Santé, accessoire, prime TTC), sp_creation_devis_sante v16."""

    AVANT = Decimal(565000)  # prime de base 500 000 + surprime d'âge 40 000 + surprime d'affection 25 000

    def test_prime_visee_dans_l_ordre(self):
        tout = {"PrimeTtc": Decimal(520000), "PrimeSante": Decimal(450000), "Ajustement": Decimal(-30000)}
        self.assertEqual(prime_visee(self.AVANT, tout, 10, ttc_en_prime=Decimal(466481)), Decimal(466481))
        self.assertEqual(prime_visee(self.AVANT, {**tout, "PrimeTtc": None}, 10), Decimal(450000))
        self.assertEqual(prime_visee(self.AVANT, {"Ajustement": Decimal(-30000)}, 10), Decimal(535000))
        self.assertEqual(prime_visee(self.AVANT, {"Ajustement": Decimal(15000)}, 10), Decimal(580000))
        # Sans prime visée : taux de l'année (positif = réduction, négatif = majoration)
        self.assertEqual(prime_visee(self.AVANT, {}, 10), Decimal("508500.0"))
        self.assertEqual(prime_visee(self.AVANT, {"PrimeBase": Decimal(1)}, -10), Decimal("621500.0"))

    def test_montant_saisi(self):
        self.assertIsNone(_montant_ou_rien(None))
        self.assertIsNone(_montant_ou_rien("  "))
        self.assertEqual(_montant_ou_rien("500 000"), Decimal(500000))
        self.assertEqual(_montant_ou_rien("-30 000,5"), Decimal("-30000.5"))
        self.assertEqual(_montant_ou_rien(0), Decimal(0))
        with self.assertRaises(ErreurFormule):
            _montant_ou_rien("abc")

    def test_surprime_imposee_repartie_sur_les_personnes(self):
        personnes = [{"Lien": "A", "_age": Decimal(30000)}, {"Lien": "C", "_age": Decimal(10000)}, {"Lien": "E", "_age": Decimal(0)}]
        _repartir_surprime(personnes, "_age", Decimal(60000))
        self.assertEqual([p["_age"] for p in personnes], [Decimal(45000), Decimal(15000), Decimal(0)])
        # Aucune surprime calculée : sur l'assuré principal
        personnes = [{"Lien": "C", "_age": Decimal(0)}, {"Lien": "A", "_age": Decimal(0)}]
        _repartir_surprime(personnes, "_age", Decimal(25000))
        self.assertEqual([p["_age"] for p in personnes], [Decimal(0), Decimal(25000)])

    def test_facteur_d_ajustement_du_bordereau(self):
        # Famille imposée : son propre ajustement ; autres familles : taux du devis
        self.assertEqual(_facteur_famille({"Imposee": True, "Ajustement": -50000, "PrimeSanteAvant": 500000}, Decimal("0.9")), Decimal("0.9"))
        self.assertEqual(_facteur_famille({"Imposee": True, "Ajustement": -30000, "PrimeSanteAvant": 600000}, Decimal(1)), Decimal("0.95"))
        self.assertEqual(_facteur_famille({"Imposee": False, "Ajustement": -30000, "PrimeSanteAvant": 600000}, Decimal(1)), Decimal(1))
        self.assertEqual(_facteur_famille(None, Decimal("0.9")), Decimal("0.9"))
