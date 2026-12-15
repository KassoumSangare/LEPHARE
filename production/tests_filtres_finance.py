"""Filtres par compagnie, produit et recherche des écrans de finance (demande du 2026-12-15), sans base de données."""

from datetime import date
from decimal import Decimal as D
from unittest.mock import patch

from django.test import SimpleTestCase

from . import apporteurs, views_bordereaux, views_finance
from .filtres_finance import correspond, produits_demandes, recherche_demandee, retenir, texte_filtres


class Requete:
    """Requête réduite à ses paramètres : les droits sont contrôlés ailleurs (autorisations/garde.py)."""

    def __init__(self, **filtres):
        self.query_params = filtres


def ligne_commission(ident=1, produit=1, branche="AUTOMOBILE", compagnie=3, client="KOUASSI Amélie", due=10000, payee=0, reclamation=None, **autres):
    return {
        "iddetailreversement": ident, "idreversement": 5, "numeroreversement": "R5", "datereversement": date(2026, 11, 3), "idcompagnie": compagnie,
        "compagnie": "COMPAGNIE ESSAI", "montantreverse": D(100000), "idquittance": ident, "numeroquittance": f"0154110000{ident}", "numeropolice": f"0154 1 2026 {ident}",
        "primenette": D(80000), "primettc": D(100000), "dateeffet": date(2026, 11, 1), "dateexpiration": date(2027, 10, 31), "idproduit": produit, "branche": branche,
        "client": client, "numeroavenant": "0", "policecompagnie": None, "taux": D(10), "commissionht": D(due), "acccourtier": D(0), "partcompagnie": None, "primeht": D(80000),
        "numerobordereau": f"0154 1126 B 00{ident}", "datebordereau": date(2026, 11, 3), "commissiondue": D(due), "commissionpayee": D(payee), "idreclamation": reclamation,
        "reclamation": None, "datereclamation": None, **autres,
    }


class ProduitsDemandes(SimpleTestCase):
    def test_un_ou_plusieurs_produits_sans_doublon(self):
        self.assertEqual(produits_demandes("1"), [1])
        self.assertEqual(produits_demandes(" 4, 7,4 "), [4, 7])
        self.assertEqual(produits_demandes(""), [])
        self.assertEqual(produits_demandes(None), [])

    def test_valeur_invalide_refusee_au_lieu_de_tout_afficher(self):
        for valeur in ("auto", "1;2", "1 OR 1=1", "-1", "²", "12345678"):
            with self.assertRaises(ValueError, msg=valeur):
                produits_demandes(valeur)


class Recherche(SimpleTestCase):
    valeurs = ["KOUASSI N'Guessan Amélie", "0154 1 2026 000123", None, ""]

    def test_mots_dans_n_importe_quel_ordre_sans_accent_ni_apostrophe(self):
        self.assertTrue(correspond("amelie kouassi", self.valeurs))
        self.assertTrue(correspond("n guessan", self.valeurs))
        self.assertFalse(correspond("amelie konan", self.valeurs))

    def test_numero_avec_ou_sans_espaces(self):
        self.assertTrue(correspond("0154 1 2026", self.valeurs))
        self.assertTrue(correspond("015412026000123", self.valeurs))
        self.assertTrue(correspond("0154/1/2026", self.valeurs))
        self.assertFalse(correspond("0155", self.valeurs))

    def test_recherche_vide_garde_tout(self):
        lignes = [{"Client": "A"}, {"Client": "B"}]
        self.assertIs(retenir(lignes, "  ", ("Client",)), lignes)
        self.assertEqual(retenir(lignes, "b", ("Client",)), [{"Client": "B"}])
        self.assertEqual(len(recherche_demandee("x" * 500)), 100)

    def test_rappel_des_filtres(self):
        self.assertEqual(texte_filtres("Automobile", "kouassi"), "Produit : Automobile - Recherche : kouassi")
        self.assertEqual(texte_filtres("", ""), "")


class Commissions(SimpleTestCase):
    def lire(self, **filtres):
        requetes = []

        def lignes(sql, params=None):
            requetes.append((sql, params))
            return self.base if sql.startswith(views_finance.SQL_COMMISSIONS) else []

        self.base = [ligne_commission(1), ligne_commission(2, client="TRAORÉ Issa", payee=10000, reclamation=9, datereclamation=date(2026, 11, 20))]
        with patch.object(views_finance, "_lignes", lignes), patch.object(views_finance, "libelle_produits", lambda ids: "Automobile" if ids else ""):
            reponse = views_finance.etat_commissions.cls.get(None, Requete(**filtres))
        return reponse, requetes

    def test_le_produit_est_filtre_par_la_base(self):
        reponse, requetes = self.lire(produit="4,7", compagnie="3")
        self.assertEqual(reponse.status_code, 200)
        sql, params = requetes[0]
        self.assertIn("r.idcompagnie = %s", sql)
        self.assertIn("q.idproduit = ANY(%s)", sql)
        self.assertEqual(params, [3, [4, 7]])

    def test_la_recherche_vaut_aussi_pour_les_indicateurs(self):
        reponse, _ = self.lire(q="traore")
        self.assertEqual([l["Client"] for l in reponse.data["Lignes"]], ["TRAORÉ Issa"])
        self.assertEqual(reponse.data["Synthese"]["Nombre"], 1)
        self.assertEqual(reponse.data["Synthese"]["CommissionDue"], 10000)

    def test_sans_filtre_rien_ne_change(self):
        reponse, requetes = self.lire()
        self.assertEqual(len(reponse.data["Lignes"]), 2)
        self.assertNotIn("q.idproduit = ANY", requetes[0][0])

    def test_produit_invalide_explique(self):
        reponse, requetes = self.lire(produit="auto")
        self.assertEqual(reponse.status_code, 400)
        self.assertEqual(reponse.data["error"], "Produit : valeur invalide.")
        self.assertEqual(requetes, [])

    def test_recapitulatif_rappelle_les_filtres(self):
        self.base = [ligne_commission(1)]
        with patch.object(views_finance, "_lignes", lambda sql, params=None: self.base if sql.startswith(views_finance.SQL_COMMISSIONS) else []), \
                patch.object(views_finance, "libelle_produits", lambda ids: "Automobile" if ids else ""):
            avec = views_finance.recapitulatif_commissions(produits=[1], recherche="kouassi")
            sans = views_finance.recapitulatif_commissions(jour=date(2026, 12, 15))
        self.assertEqual(avec["Filtres"], "Produit : Automobile - Recherche : kouassi")
        self.assertEqual(avec["Total"]["Nombre"], 1)
        self.assertEqual(sans["Filtres"], "")

    def test_classeur_rappelle_le_produit(self):
        import io

        from openpyxl import load_workbook

        self.base = [ligne_commission(1)]
        with patch.object(views_finance, "_lignes", lambda sql, params=None: self.base if sql.startswith(views_finance.SQL_COMMISSIONS) else []), \
                patch.object(views_finance, "libelle_produits", lambda ids: "Automobile" if ids else ""):
            r = views_finance.recapitulatif_commissions(produits=[1], jour=date(2026, 12, 15))
        classeur = load_workbook(io.BytesIO(views_bordereaux._classeur_recapitulatif_commissions(r, "")))
        self.assertTrue(all("Situation au 15/12/2026 - Produit : Automobile" == ws.cell(4, 1).value for ws in classeur.worksheets))


class BordereauxDeReclamation(SimpleTestCase):
    lignes = [
        {"id": 1, "reference": "0154 1126 B 001", "compagnie": "COMPAGNIE ESSAI", "numeroquittance": "Q1", "numeropolice": "P1", "client": "KOUASSI Amélie", "reglements": None},
        {"id": 1, "reference": "0154 1126 B 001", "compagnie": "COMPAGNIE ESSAI", "numeroquittance": "Q2", "numeropolice": "P2", "client": "TRAORÉ Issa", "reglements": "CHQ 778899"},
        {"id": 2, "reference": "0154 1226 B 004", "compagnie": "AUTRE", "numeroquittance": "Q3", "numeropolice": "P3", "client": "KONAN Paul", "reglements": None},
    ]

    def chercher(self, produits=(), recherche=""):
        with patch.object(views_finance, "_lignes", lambda sql, params=None: self.lignes):
            return views_finance._reclamations_des_affaires(list(produits), recherche)

    def test_bordereau_retrouve_par_l_une_de_ses_quittances(self):
        self.assertEqual(self.chercher(recherche="traore"), {1})
        self.assertEqual(self.chercher(recherche="778899"), {1})
        self.assertEqual(self.chercher(recherche="1226 b 004"), {2})
        self.assertEqual(self.chercher(recherche="inconnu"), set())
        self.assertEqual(self.chercher([1]), {1, 2})


class TableauDeReversement(SimpleTestCase):
    def test_lignes_du_produit(self):
        lignes = [{"IdProduit": 1}, {"IdProduit": 2}, {"IdProduit": None}]
        with patch.object(views_bordereaux, "tableau_reversement", lambda *a: lignes), patch.object(views_bordereaux, "libelle_produits", lambda ids: "Individuelle Accidents" if ids else ""):
            retenues, libelle = views_bordereaux._tableau_filtre(Requete(produit="2"), 3, date(2026, 1, 1), date(2026, 12, 31))
            toutes, vide = views_bordereaux._tableau_filtre(Requete(), 3, date(2026, 1, 1), date(2026, 12, 31))
        self.assertEqual((retenues, libelle), ([{"IdProduit": 2}], "Individuelle Accidents"))
        self.assertEqual((len(toutes), vide), (3, ""))


class Apporteurs(SimpleTestCase):
    def test_commission_filtree_par_le_contrat(self):
        condition, valeurs = apporteurs._filtres_commissions({"produit": "1,2", "compagnie": "3", "apporteur": "7"})
        self.assertEqual(valeurs, [[1, 2], 3, 7])
        self.assertEqual(condition.count("EXISTS (SELECT 1 FROM stdcontrat k WHERE k.idcontrat = c.idcontrat"), 2)
        self.assertEqual(condition.count("%s"), len(valeurs))

    def test_sans_filtre(self):
        self.assertEqual(apporteurs._filtres_commissions({}), ("TRUE", []))

    def test_produit_invalide_explique(self):
        with self.assertRaisesMessage(apporteurs.ErreurApporteur, "Produit : valeur invalide."):
            apporteurs._filtres_commissions({"produit": "auto"})
