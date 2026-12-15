"""Recherche d'une personne nommée sur un contrat, un devis ou un certificat, cliente ou non (customer/personnes.py) :
règles pures, sans base de données, personnes fictives."""
from datetime import date
from unittest import mock

from django.test import SimpleTestCase

from autorisations import garde

from . import personnes
from .personnes import _contient, _mention, _statut, cle_nom, mots_cherches, normaliser, regrouper

JOUR = date(2026, 12, 15)


def contrat(numero, id_souscripteur=900, souscripteur="SOCIETE FICTIVE", effet=date(2026, 1, 1), expiration=date(2026, 12, 31), ordre=1, **plus):
    return {"Type": "contrat", "Id": ordre, "Numero": numero, "Branche": "SANTE", "IdSouscripteur": id_souscripteur,
            "Souscripteur": souscripteur, "DateEffet": effet, "DateExpiration": expiration, "Statut": "En cours", "Ordre": ordre,
            "Retrait": None, **plus}


def fiche(nom, naissance=None, archivee=False):
    return {"Nom": nom, "Naissance": naissance, "Archivee": archivee}


class SaisieTests(SimpleTestCase):
    def test_accents_apostrophes_et_ponctuation_indifferents(self):
        for texte in ("N'GUESSAN Aké Béatrice", "n’guessan  ake-beatrice", "NGUESSAN AKE BEATRICE"):
            self.assertEqual(normaliser(texte), "NGUESSAN AKE BEATRICE")

    def test_moins_de_trois_lettres_ou_un_numero_ne_lance_rien(self):
        for texte in ("", None, "ab", "07 07 07 07 07", "12/2026", "%%%", "''"):
            self.assertEqual(mots_cherches(texte), [])
        self.assertEqual(mots_cherches("de so"), ["DE", "SO"])
        with mock.patch.object(personnes, "connection") as base:
            self.assertEqual(personnes.rechercher("07 07"), {"Total": 0, "Personnes": []})
        base.cursor.assert_not_called()

    def test_la_meme_table_sert_en_base_et_en_python(self):
        self.assertEqual(len(personnes._ACCENTS), len(personnes._SIMPLES))
        condition, parametres = _contient("x.nom", ["KOFFI", "AWA"])
        self.assertEqual(condition.count("LIKE %s"), 2)
        self.assertEqual(parametres, ["%KOFFI%", "%AWA%"])
        # Seuls les deux paramètres sont des emplacements, l'apostrophe de la table est doublée
        self.assertEqual(condition.count("%"), 2)
        self.assertIn("''", condition)

    def test_un_caractere_special_tape_ne_passe_pas_dans_la_condition(self):
        self.assertEqual(mots_cherches("kof_fi% ; awa"), ["KOF", "FI", "AWA"])

    def test_meme_personne_quel_que_soit_l_ordre_et_la_civilite(self):
        self.assertEqual(cle_nom("Mme AWA KOFFI"), cle_nom("KOFFI Awa"))
        self.assertEqual(cle_nom("M."), "M")


class RegroupementTests(SimpleTestCase):
    def chercher(self, mots, mentions, fiches=None, contrats=None, devis=None):
        return regrouper(mots, mentions, fiches or {}, contrats or {}, devis or {})

    def test_une_personne_sans_fiche_est_trouvee_par_son_contrat(self):
        r = self.chercher(["KOFFI"], [_mention("KOFFI Awa", "Conjoint", date(1990, 5, 2), precision="ayant droit de KOFFI Jean", id_devis=7)],
                          devis={7: contrat("P-1")})
        self.assertEqual(r["Total"], 1)
        p = r["Personnes"][0]
        self.assertEqual((p["IdClient"], p["Archivee"], p["DateNaissance"], p["Nombre"]), (None, False, "1990-05-02", 1))
        c = p["Citations"][0]
        self.assertEqual((c["Role"], c["Precision"], c["Numero"], c["IdSouscripteur"]), ("Conjoint", "ayant droit de KOFFI Jean", "P-1", 900))
        self.assertEqual((c["DateEffet"], c["DateExpiration"]), ("2026-01-01", "2026-12-31"))
        self.assertNotIn("Ordre", c)
        self.assertNotIn("Retrait", c)

    def test_les_contrats_souscrits_par_la_personne_ne_sont_pas_repris(self):
        mentions = [_mention("KOFFI Awa", "Assuré", id_client=5, id_contrat=1), _mention("AWA KOFFI", "Conducteur", id_contrat=2)]
        contrats = {1: contrat("P-1", 5, "KOFFI Awa"), 2: contrat("P-2", 5, "KOFFI Awa", ordre=2)}
        self.assertEqual(self.chercher(["KOFFI"], mentions, {5: fiche("KOFFI Awa")}, contrats)["Total"], 0)

    def test_une_fiche_archivee_est_montree_meme_sans_document(self):
        r = self.chercher(["KOFFI"], [], {5: fiche("KOFFI Awa", archivee=True), 6: fiche("KOFFI Jean")})
        self.assertEqual([(p["IdClient"], p["Archivee"], p["Nombre"]) for p in r["Personnes"]], [(5, True, 0)])

    def test_le_devis_d_une_fiche_archivee_est_repris(self):
        mentions = [_mention("KOFFI Awa", "Souscripteur", id_client=5, id_devis=3)]
        r = self.chercher(["KOFFI"], mentions, {5: fiche("KOFFI Awa", archivee=True)}, devis={3: contrat("D-3", 5, "KOFFI Awa", Type="devis")})
        self.assertEqual(r["Personnes"][0]["Citations"][0]["Numero"], "D-3")

    def test_une_ligne_par_police_la_periode_la_plus_recente(self):
        mentions = [_mention("KOFFI Awa", "Assuré", id_client=5, id_contrat=i) for i in (1, 2, 3)]
        contrats = {1: contrat("P-1", effet=date(2025, 1, 1), ordre=1), 2: contrat("P-1", effet=date(2026, 1, 1), ordre=2),
                    3: contrat("P-9", effet=date(2024, 1, 1), expiration=date(2024, 12, 31), ordre=3)}
        citations = self.chercher(["KOFFI"], mentions, {5: fiche("KOFFI Awa")}, contrats)["Personnes"][0]["Citations"]
        self.assertEqual([(c["Numero"], c["Id"]) for c in citations], [("P-1", 2), ("P-9", 3)])

    def test_la_personne_retiree_porte_la_date_du_retrait(self):
        contrats = {1: contrat("P-1"), 2: contrat("P-1", effet=date(2026, 6, 1), ordre=2, Retrait=date(2026, 6, 1))}
        mentions = [_mention("KOFFI Awa", "Assuré", id_client=5, id_contrat=i) for i in (1, 2)]
        c = self.chercher(["KOFFI"], mentions, {5: fiche("KOFFI Awa")}, contrats)["Personnes"][0]["Citations"]
        self.assertEqual([x["Precision"] for x in c], ["retiré le 01/06/2026"])

    def test_deux_homonymes_nes_a_des_dates_differentes_restent_distincts(self):
        mentions = [_mention("KOFFI Awa", "Conjoint", date(1990, 5, 2), id_contrat=1), _mention("KOFFI Awa", "Enfant", date(2015, 1, 1), id_contrat=2),
                    _mention("KOFFI Awa", "Cotisant", id_contrat=3)]
        contrats = {i: contrat(f"P-{i}", ordre=i) for i in (1, 2, 3)}
        r = self.chercher(["KOFFI"], mentions, contrats=contrats)
        self.assertEqual(sorted((p["DateNaissance"] or "", p["Nombre"]) for p in r["Personnes"]), [("", 1), ("1990-05-02", 1), ("2015-01-01", 1)])

    def test_une_mention_sans_date_rejoint_l_unique_personne_de_ce_nom(self):
        mentions = [_mention("AWA KOFFI", "Cotisant", id_contrat=2), _mention("KOFFI Awa", "Conjoint", date(1990, 5, 2), id_contrat=1)]
        r = self.chercher(["KOFFI"], mentions, contrats={1: contrat("P-1"), 2: contrat("P-2", ordre=2)})
        self.assertEqual([(p["DateNaissance"], p["Nombre"]) for p in r["Personnes"]], [("1990-05-02", 2)])

    def test_deux_fiches_homonymes_ne_recoivent_pas_la_mention_d_un_autre(self):
        fiches = {5: fiche("KOFFI Awa", archivee=True), 6: fiche("KOFFI Awa", archivee=True)}
        mentions = [_mention("KOFFI Awa", "Cotisant", id_contrat=1), _mention("KOFFI Awa", "Cotisant", id_contrat=2)]
        r = self.chercher(["KOFFI"], mentions, fiches, {1: contrat("P-1"), 2: contrat("P-2", ordre=2)})
        self.assertEqual(sorted((p["IdClient"] or 0, p["Nombre"]) for p in r["Personnes"]), [(0, 2), (5, 0), (6, 0)])

    def test_un_devis_archive_ne_fait_pas_apparaitre_la_personne(self):
        self.assertEqual(self.chercher(["KOFFI"], [_mention("KOFFI Awa", "Enfant", id_devis=7)])["Total"], 0)

    def test_les_noms_qui_commencent_par_la_saisie_viennent_d_abord(self):
        mentions = [_mention(n, "Cotisant", id_contrat=1) for n in ("AKA KOFFI", "KOFFI ZOE", "KOFFI ABEL")]
        r = self.chercher(["KOFFI"], mentions, contrats={1: contrat("P-1")})
        self.assertEqual([p["Nom"] for p in r["Personnes"]], ["KOFFI ABEL", "KOFFI ZOE", "AKA KOFFI"])

    def test_le_total_reste_exact_au_dela_de_la_limite(self):
        mentions = [_mention(f"KOFFI {chr(65 + i // 26)}{chr(65 + i % 26)}{chr(65 + i % 26)}", "Cotisant", id_contrat=1) for i in range(45)]
        r = self.chercher(["KOFFI"], mentions, contrats={1: contrat("P-1")})
        self.assertEqual((r["Total"], len(r["Personnes"])), (45, personnes.NOMBRE_PERSONNES))

    def test_statut_du_contrat(self):
        jan, dec = date(2026, 1, 1), date(2026, 12, 31)
        self.assertEqual(_statut(JOUR, jan, dec, False, False), "En cours")
        self.assertEqual(_statut(JOUR, jan, date(2026, 12, 14), False, False), "Échu")
        self.assertEqual(_statut(JOUR, date(2027, 1, 1), date(2027, 12, 31), False, False), "À venir")
        self.assertEqual(_statut(JOUR, jan, dec, False, True), "Résilié")
        self.assertEqual(_statut(JOUR, jan, dec, True, True), "Annulé")


class DroitTests(SimpleTestCase):
    def test_la_recherche_demande_le_droit_de_voir_les_clients(self):
        regle, _ = garde._regle(garde.REGLES, "GET", "client/personnes/")
        self.assertEqual(regle.droit, "clients.view")
