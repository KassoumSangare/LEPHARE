from datetime import date
from decimal import Decimal
from unittest import mock

from django.test import SimpleTestCase

from . import bns_auto


class CurseurFactice:
    """Contrats Automobile de la personne, puis date du dernier sinistre."""

    def __init__(self, contrats, sinistre=None):
        self.reponses = [contrats, [(sinistre,)]]
        self.requetes = []
        self.courante = None

    def execute(self, sql, params=None):
        self.requetes.append((" ".join(sql.split()), params))
        self.courante = self.reponses.pop(0) if self.reponses else []

    def fetchone(self):
        return self.courante[0] if self.courante else None

    def fetchall(self):
        return self.courante


def contrat(effet, expiration, acte="REN", bns=Decimal(0), police="P1"):
    # BNS le plus fort et le plus faible des véhicules du contrat
    return (1, police, "", effet, expiration, acte, bns, bns)


@mock.patch.object(bns_auto, "_parametre", side_effect=lambda cle, defaut: Decimal(defaut))
class AncienneteTests(SimpleTestCase):
    def annee(self, contrats, effet, sinistre=None):
        return bns_auto.anciennete(CurseurFactice(contrats, sinistre), 7, effet)["Annee"]

    def test_nouveau_client_premiere_annee(self, _):
        self.assertEqual(self.annee([], date(2026, 12, 7)), 1)
        self.assertEqual(bns_auto.anciennete(CurseurFactice([]), 0, date(2026, 12, 7))["Annee"], 1)

    def test_annees_pleines_de_couverture_continue(self, _):
        contrats = [
            contrat(date(2023, 1, 1), date(2023, 12, 31), "AFN"),
            contrat(date(2024, 1, 1), date(2024, 12, 31)),
            contrat(date(2025, 1, 1), date(2025, 12, 31)),
        ]
        self.assertEqual(self.annee(contrats[:1], date(2024, 1, 1)), 2)
        self.assertEqual(self.annee(contrats, date(2026, 1, 1)), 4)
        # Avant la date anniversaire : année en cours
        self.assertEqual(self.annee(contrats, date(2025, 12, 31)), 3)

    def test_interruption_de_plus_d_un_an(self, _):
        contrats = [contrat(date(2020, 1, 1), date(2020, 12, 31), "AFN"), contrat(date(2023, 1, 1), date(2023, 12, 31), "AFN")]
        self.assertEqual(self.annee(contrats, date(2024, 1, 1)), 2)
        # Plus d'un an sans contrat avant la date d'effet
        self.assertEqual(self.annee([contrat(date(2020, 1, 1), date(2020, 12, 31), "AFN")], date(2023, 6, 1)), 1)

    def test_sinistre_remet_l_anciennete_a_sa_date(self, _):
        contrats = [contrat(date(2020 + i, 1, 1), date(2020 + i, 12, 31)) for i in range(6)]
        self.assertEqual(self.annee(contrats, date(2026, 1, 1)), 7)
        self.assertEqual(self.annee(contrats, date(2026, 1, 1), sinistre=date(2024, 6, 1)), 2)

    def test_resiliation_arrete_la_couverture(self, _):
        contrats = [contrat(date(2024, 1, 1), date(2024, 12, 31), "AFN"), contrat(date(2024, 3, 1), date(2024, 12, 31), "RES")]
        self.assertEqual(self.annee(contrats, date(2025, 6, 1)), 1)
        self.assertEqual(self.annee(contrats[:1], date(2025, 6, 1)), 2)

    def test_taux_accorde_poursuivi(self, _):
        # 25 % choisi l'an dernier (4e année d'après le relevé d'un autre assureur) : 5e année cette année
        contrats = [contrat(date(2025, 1, 1), date(2025, 12, 31), "AFN", Decimal(25))]
        self.assertEqual(self.annee(contrats, date(2026, 1, 1)), 5)
        # Taux d'URANUS hors barème (34 %) : 5e année, puis la suivante
        contrats = [contrat(date(2025, 1, 1), date(2025, 12, 31), "AFN", Decimal(34))]
        self.assertEqual(self.annee(contrats, date(2026, 1, 1)), 6)
        # Taux accordé avant le dernier sinistre : non poursuivi
        self.assertEqual(self.annee(contrats, date(2026, 1, 1), sinistre=date(2025, 8, 1)), 1)

    def test_malus_garde_puis_retour_a_un(self, _):
        # Malus de 15 % en 2025, gardé tant que 2 années sans accident ne sont pas passées
        contrats = [contrat(date(2024, 1, 1), date(2024, 12, 31), "AFN", Decimal(10)),
                    contrat(date(2025, 1, 1), date(2025, 12, 31), "REN", Decimal(-15))]
        calcul = bns_auto.anciennete(CurseurFactice(contrats), 7, date(2026, 1, 1))
        self.assertEqual((calcul["Annee"], calcul["Malus"]), (1, Decimal(-15)))
        contrats.append(contrat(date(2026, 1, 1), date(2026, 12, 31), "REN", Decimal(-15)))
        self.assertEqual(bns_auto.anciennete(CurseurFactice(contrats), 7, date(2026, 6, 1))["Malus"], Decimal(-15))
        # 2 années sans accident depuis le malus : coefficient ramené à 1, ancienneté repartie du retour
        calcul = bns_auto.anciennete(CurseurFactice(contrats), 7, date(2027, 1, 1))
        self.assertEqual((calcul["Annee"], calcul["Malus"]), (1, None))
        contrats.append(contrat(date(2027, 1, 1), date(2027, 12, 31), "REN", Decimal(0)))
        self.assertEqual(bns_auto.anciennete(CurseurFactice(contrats), 7, date(2028, 1, 1))["Annee"], 2)

    def test_malus_aggrave_repart_de_son_contrat(self, _):
        contrats = [contrat(date(2024, 1, 1), date(2024, 12, 31), "AFN", Decimal(-15)),
                    contrat(date(2025, 1, 1), date(2025, 12, 31), "REN", Decimal("-32.25"))]
        self.assertEqual(bns_auto.anciennete(CurseurFactice(contrats), 7, date(2026, 1, 1))["Malus"], Decimal("-32.25"))


@mock.patch.object(bns_auto, "_parametre", side_effect=lambda cle, defaut: Decimal(defaut))
class BaremeTests(SimpleTestCase):
    def test_bareme_de_la_demande(self, _):
        self.assertEqual([t for _, t in bns_auto.bareme()], [0, 10, 19, 25, 30, 35])
        self.assertEqual(bns_auto.taux_de_l_annee(9), 35)
        self.assertEqual(bns_auto.annee_du_taux(19), 3)
        self.assertEqual(bns_auto.annee_du_taux(40), 6)

    def test_liste_proposee_sans_parentheses(self, _):
        resultat = bns_auto.bns(CurseurFactice([]), 7, date(2026, 12, 7))
        libelles = [l["Libelle"] for l in resultat["Bareme"]]
        self.assertEqual(libelles[0], "1re année : 0 %")
        self.assertEqual(libelles[-1], "6e année et plus : 35 %")
        self.assertFalse(any("(" in l for l in libelles))
        self.assertTrue(resultat["AuChoix"])

    def _bns(self, annee_contrats, bns_saisi):
        contrats = [contrat(date(2026 - n, 1, 1), date(2026 - n, 12, 31)) for n in range(1, annee_contrats)]
        return bns_auto.bns_a_appliquer(CurseurFactice(contrats), 7, date(2026, 1, 1), bns_saisi)

    def test_premieres_annees_au_choix_dans_le_bareme(self, _):
        self.assertEqual(self._bns(1, 0), 0)
        self.assertEqual(self._bns(1, 25), 25)
        self.assertEqual(self._bns(2, "10"), 10)
        with self.assertRaises(bns_auto.ErreurBns):
            self._bns(2, 12)

    def test_annees_suivantes_imposees(self, _):
        self.assertEqual(self._bns(3, 0), 19)
        self.assertEqual(self._bns(4, 35), 25)
        self.assertEqual(self._bns(8, 0), 35)
