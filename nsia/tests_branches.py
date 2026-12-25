"""Parcours NSIA des branches de production (demande du 2026-12-25) : socle (routes à paramètre, en-têtes, émission
fermée), devis et police Voyage, flotte Auto, émission Auto. Aucun appel réel à NSIA et aucune base : passerelle,
requêtes et enregistrements simulés."""

from datetime import date, datetime, timedelta, timezone as tz
from decimal import Decimal
from unittest import mock

from django.test import SimpleTestCase, override_settings

from autorisations.garde import REGLES, _regle

from . import emission, imposition, passerelle, voyage
from .auto import ErreurCotation
from .models import EchangeNsia
from .tests import FORMULAIRE_201, OFFRES_201, CLIENT, LIBELLES, OUVERTE, FausseReponse, Session, donnees_devis, enveloppe

ECRITURES = dict(OUVERTE, NSIA_ECRITURES="1", NSIA_EMISSIONS="0")


# ------------------------------------------------------------------ socle
@mock.patch("nsia.config.reglage_enregistre", return_value=None)
@mock.patch("nsia.passerelle._journaliser", return_value=7)
@mock.patch("nsia.passerelle.connection", mock.Mock(in_atomic_block=False))
class SocleTests(SimpleTestCase):
    @override_settings(**ECRITURES)
    def test_emission_fermee_meme_avec_les_ecritures(self, journal, _):
        session = Session(FausseReponse(contenu=enveloppe({"police": "P1"})))
        for route in ("/api/produit/contrat", "/voyage/souscription"):
            with self.assertRaises(passerelle.NsiaBloque) as erreur:
                passerelle.appeler("essai", "POST", route, corps={}, session=session)
            self.assertIn("NSIA_EMISSIONS", erreur.exception.message)
        self.assertEqual(session.appels, [])
        self.assertEqual(journal.call_args.kwargs["resultat"], EchangeNsia.BLOQUE)

    @override_settings(**dict(ECRITURES, NSIA_EMISSIONS="1"))
    def test_emission_ouverte_par_le_serveur(self, journal, _):
        session = Session(FausseReponse(contenu=enveloppe({"police": "P1"})))
        passerelle.appeler("essai", "POST", "/api/produit/contrat", corps={}, session=session)
        self.assertEqual(len(session.appels), 1)

    @override_settings(**dict(OUVERTE, NSIA_EMISSIONS="1"))
    def test_emission_ouverte_mais_ecritures_fermees(self, journal, _):
        with self.assertRaises(passerelle.NsiaBloque):
            passerelle.appeler("essai", "POST", "/voyage/souscription", corps={}, session=Session())

    @override_settings(**OUVERTE)
    def test_entetes_du_service_sans_remplacer_ceux_de_la_passerelle(self, journal, _):
        session = Session(FausseReponse(contenu=[{"code": "CI"}]))
        passerelle.lire("voyage.filiales", "/voyage/filiales", session=session,
                        entetes={"x-country": "CI", "x-quote-mode": "LIVE", "Authorization": "Basic pirate", "filiale": "SN"})
        entetes = session.appels[0][2]["headers"]
        self.assertEqual((entetes["x-country"], entetes["x-quote-mode"], entetes["filiale"]), ("CI", "LIVE", "CI"))
        self.assertNotIn("Authorization", entetes)
        self.assertEqual(session.appels[0][2]["auth"], ("compte-essai", "secret-essai"))

    @override_settings(**OUVERTE)
    def test_compte_technique_de_la_filiale_masque_au_journal(self, journal, _):
        contenu = [{"code": "CI", "username": "compte-partenaire", "baseUrl": "https://partenaire", "currency": "FCFA"}]
        passerelle.lire("voyage.filiales", "/voyage/filiales", session=Session(FausseReponse(contenu=contenu)))
        garde = journal.call_args.kwargs["reponse"]
        self.assertEqual((garde[0]["username"], garde[0]["baseUrl"], garde[0]["currency"]), ("***", "***", "FCFA"))


# ------------------------------------------------------------------ Voyage
FILIALE = {"code": "CI", "devise": "FCFA", "destination_defaut": "AFRIQUE",
           "destinations": ["SCHENGEN", "AFRIQUE", "MONDE", "MONDE_ENTIER", "WORLDWIDE"]}
PLANS = [
    {"categorie": "STANDARD", "destination": "AFRIQUE", "age_min": 0, "age_max": 81, "jours_min": 1, "jours_max": 365},
    {"categorie": "STANDARD", "destination": "SCHENGEN", "age_min": 0, "age_max": 90, "jours_min": 1, "jours_max": 365},
    {"categorie": "ETUDIANT", "destination": "Worldwide excluding contry of residence", "age_min": 0, "age_max": 31,
     "jours_min": 1, "jours_max": 365},
    {"categorie": "Pèlerinage", "destination": "Worldwide excluding contry of residence", "age_min": 0, "age_max": 81,
     "jours_min": 1, "jours_max": 45},
]
DEVIS_VOYAGE = {"products": [
    {"quote_code": "Q-BASIC", "product_code": "SCH-BASIC", "product_name": "SCHENGEN BASIC", "price": {"amount": 33480, "currency": "XOF"}},
    {"quote_code": "Q-PLUS", "product_code": "SCH-PLUS", "product_name": "SCHENGEN PLUS", "total_premium": "45 000",
     "net_premium": 37000, "taxes": 3000, "fees": 5000},
    {"quote_code": "Q-SANS", "product_name": "SANS PRIX"},
]}


def saisie_voyage(**autres):
    donnees = {"categorie": "STANDARD", "destination": "SCHENGEN", "date_depart": "2027-01-10", "date_retour": "2027-01-24",
               "date_naissance": "1990-03-01", "bareme": {"prime_nette": 26000, "accessoire": 5000, "taxe": 2480, "prime_ttc": 33480},
               "offre_oreole": "SCHENGEN PLUS"}
    donnees.update(autres)
    return donnees


@override_settings(**ECRITURES)
@mock.patch("nsia.config.reglage_enregistre", return_value=None)
@mock.patch("nsia.voyage._referentiels", return_value=(FILIALE, PLANS))
@mock.patch("nsia.voyage._aujourdhui", return_value=date(2026, 12, 25))
class DevisVoyageTests(SimpleTestCase):
    def coter(self, donnees, data=DEVIS_VOYAGE, precedente=None):
        gardee = mock.Mock(choix={})
        with mock.patch("nsia.voyage.passerelle.appeler", return_value=passerelle.ReponseNsia(data=data, echange=4)) as appel, \
                mock.patch("nsia.voyage.derniere", return_value=precedente), \
                mock.patch("nsia.voyage.CotationNsia") as modele:
            modele.objects.filter.return_value.first.return_value = None
            modele.return_value = gardee
            voyage.coter(donnees, utilisateur=mock.Mock(pk=1))
        gardee.police = modele.call_args.kwargs["police"] if modele.called else None
        return appel, gardee

    def test_corps_et_entetes_du_devis(self, *_):
        appel, gardee = self.coter(saisie_voyage())
        args, options = appel.call_args
        self.assertEqual(args[:3], ("voyage.devis", "POST", "/voyage/devis"))
        self.assertTrue(options["ecriture"])
        self.assertEqual(options["corps"], {"country": "CI", "category": "STANDARD", "destination": "SCHENGEN",
                                            "start_date": "2027-01-10", "end_date": "2027-01-24", "oldest_traveler_age": 36,
                                            "adults_count": 1, "children_count": 0, "seniors_count": 0})
        self.assertEqual(options["entetes"], {"x-country": "CI", "x-quote-mode": "LIVE", "accept-language": "fr"})
        self.assertEqual(options["params"], {"country": "CI"})

    def test_produit_de_l_offre_oreole_retenu_et_son_detail(self, *_):
        _, gardee = self.coter(saisie_voyage())
        self.assertEqual(gardee.police, "Q-PLUS")
        self.assertEqual((gardee.prime_nette, gardee.accessoires_compagnie, gardee.taxes, gardee.prime_ttc),
                         (Decimal(37000), Decimal(5000), Decimal(3000), Decimal(45000)))
        self.assertEqual(gardee.choix["decomposition"], "nsia")
        self.assertEqual(gardee.choix["bareme_oreole"], 33480)
        self.assertIsNone(next(p for p in gardee.choix["produits"] if p["quote_code"] == "Q-SANS")["prime_ttc"])

    def test_prix_sans_detail_decompose_avec_la_grille_oreole(self, *_):
        _, gardee = self.coter(saisie_voyage(offre_oreole="SCHENGEN BASIC"))
        self.assertEqual(gardee.police, "Q-BASIC")
        # 33 480 TTC, taxe 8 % sur prime nette + accessoire : base 31 000, accessoire OREOLE 5 000
        self.assertEqual((gardee.prime_nette, gardee.accessoires_compagnie, gardee.taxes), (Decimal(26000), Decimal(5000), Decimal(2480)))
        self.assertEqual(gardee.choix["decomposition"], "oreole")

    def test_tranches_d_age(self, *_):
        for naissance, attendu in (("2010-01-01", (0, 1, 0)), ("1961-01-01", (1, 0, 0)), ("1960-06-01", (0, 0, 1))):
            appel, _ = self.coter(saisie_voyage(date_naissance=naissance))
            corps = appel.call_args.kwargs["corps"]
            self.assertEqual((corps["adults_count"], corps["children_count"], corps["seniors_count"]), attendu, naissance)

    def test_rien_envoye_hors_des_plans_ou_date_passee(self, *_):
        cas = (saisie_voyage(categorie="ETUDIANT", destination="MONDE"),  # 36 ans, Étudiant jusqu'à 31 ans
               saisie_voyage(categorie="Pèlerinage", destination="MONDE", date_retour="2027-03-30"),  # 45 jours au plus
               saisie_voyage(date_depart="2026-12-24"), saisie_voyage(destination="LUNE"), saisie_voyage(categorie="AUTRE"))
        for donnees in cas:
            with mock.patch("nsia.voyage.passerelle.appeler") as appel:
                with self.assertRaises(ErreurCotation):
                    voyage.coter(donnees)
            appel.assert_not_called()

    def test_aucun_produit_rendu(self, *_):
        with self.assertRaises(passerelle.NsiaRefus):
            self.coter(saisie_voyage(), data={"products": []})

    def test_produits_sous_l_enveloppe(self, *_):
        self.assertEqual([p["quote_code"] for p in voyage._liste_produits({"data": {"quote": DEVIS_VOYAGE}})],
                         ["Q-BASIC", "Q-PLUS", "Q-SANS"])

    def test_devis_d_un_autre_operateur_refuse(self, *_):
        autre = mock.Mock(iddevis=None, idoperateur=9, choix={})
        with mock.patch("nsia.voyage.passerelle.appeler") as appel, mock.patch("nsia.voyage.CotationNsia") as modele:
            modele.objects.filter.return_value.first.return_value = autre
            with self.assertRaises(ErreurCotation):
                voyage.coter(saisie_voyage(police="Q-X"), utilisateur=mock.Mock(pk=1))
        appel.assert_not_called()

    def test_date_du_devis_notee_pour_sa_validite(self, *_):
        _, gardee = self.coter(saisie_voyage())
        self.assertTrue(gardee.choix["date_devis"])
        ancienne = mock.Mock(choix={"date_devis": (datetime.now(tz.utc) - timedelta(days=3)).isoformat()},
                             date_cotation=datetime.now(tz.utc))
        self.assertTrue(voyage.expiree(ancienne))  # ligne resauvegardée (produit changé, rattachement) : devis NSIA expiré


class PrixVoyageTests(SimpleTestCase):
    def test_lecture_des_prix(self):
        self.assertEqual(voyage.lire_produit({"quote_code": "Q", "premium": {"total": "12 500,00"}})["prime_ttc"], 12500)
        self.assertEqual(voyage.lire_produit({"quote_code": "Q", "pricing": {"total_premium": 9000}})["prime_ttc"], 9000)
        self.assertIsNone(voyage.lire_produit({"quote_code": "Q", "price": 0})["prime_ttc"])

    def test_detail_faux_remplace_par_la_grille(self):
        produit = {"prime_ttc": 45000, "prime_nette": 30000, "taxes": 3000, "accessoires": 5000}  # 38 000 au lieu de 45 000
        self.assertEqual(voyage.decomposer(produit, Decimal(5000), Decimal(8))["decomposition"], "oreole")


@override_settings(**ECRITURES)
@mock.patch("nsia.config.reglage_enregistre", return_value=None)
class RattachementVoyageTests(SimpleTestCase):
    def cotation(self, **autres):
        valeurs = {"pk": 5, "police": "Q-BASIC", "iddevis": None, "idoperateur": 1, "produit": "VOYAGE",
                   "prime_nette": Decimal(26000), "accessoires_compagnie": Decimal(5000), "taxes": Decimal(2480),
                   "prime_ttc": Decimal(33480),
                   "choix": {"decomposition": "oreole", "produit": "SCH-BASIC",
                             "produits": [{"code": "SCH-BASIC", "quote_code": "Q-BASIC", "prime_ttc": 33480}]}}
        valeurs.update(autres)
        return mock.Mock(**valeurs)

    def test_prix_nsia_impose_avec_la_grille_du_devis(self, _):
        cotation = self.cotation()
        curseur = mock.MagicMock()
        # Grille enregistrée par sp_creation_devis_voyage : accessoire 2 500, taxe 8 %
        curseur.fetchone.return_value = (3, False, Decimal(20000), Decimal(2500), Decimal(1800), Decimal(24300), False)
        connexion = mock.Mock()
        connexion.cursor.return_value.__enter__ = mock.Mock(return_value=curseur)
        connexion.cursor.return_value.__exit__ = mock.Mock(return_value=False)
        with mock.patch("nsia.voyage.CotationNsia.objects.filter", return_value=mock.Mock(first=mock.Mock(return_value=cotation))), \
                mock.patch("nsia.voyage.connection", connexion), mock.patch("nsia.voyage.transaction"), \
                mock.patch("nsia.voyage.imposer_primes") as imposer:
            voyage.rattacher(5, 77, utilisateur=mock.Mock(pk=1), bareme_oreole=24300)
        imposer.assert_called_once_with(curseur, 77, Decimal(28500), Decimal(28500), Decimal(2500), Decimal(2480), 0, 0, Decimal(33480))
        self.assertEqual((cotation.iddevis, cotation.choix["bareme_oreole"]), (77, 24300))

    def test_devis_confirme_ou_autre_branche_refuse(self, _):
        for ligne in ((3, True, 0, 0, 0, 0, False), (1, False, 0, 0, 0, 0, False)):
            curseur = mock.MagicMock()
            curseur.fetchone.return_value = ligne
            connexion = mock.Mock()
            connexion.cursor.return_value.__enter__ = mock.Mock(return_value=curseur)
            connexion.cursor.return_value.__exit__ = mock.Mock(return_value=False)
            with mock.patch("nsia.voyage.CotationNsia.objects.filter",
                            return_value=mock.Mock(first=mock.Mock(return_value=self.cotation()))), \
                    mock.patch("nsia.voyage.connection", connexion), mock.patch("nsia.voyage.transaction"), \
                    mock.patch("nsia.voyage.imposer_primes") as imposer:
                with self.assertRaises(ErreurCotation):
                    voyage.rattacher(5, 77, utilisateur=mock.Mock(pk=1))
            imposer.assert_not_called()


class ProduitVoyageTests(SimpleTestCase):
    """Autre produit retenu (revue de sécurité du 2026-12-25) : une cotation rattachée ne change que depuis son devis,
    jamais devis confirmé, et son nouveau prix est aussitôt imposé au devis."""

    PRODUITS = [{"code": "SCH-BASIC", "quote_code": "Q-BASIC", "prime_ttc": 33480},
                {"code": "SCH-PLUS", "quote_code": "Q-PLUS", "prime_ttc": 41000, "libelle": "SCHENGEN PLUS"}]

    def cotation(self, iddevis):
        return mock.Mock(pk=5, police="Q-BASIC", iddevis=iddevis, idoperateur=1, produit="VOYAGE", environnement="recette",
                         choix={"produit": "SCH-BASIC", "produits": self.PRODUITS, "bareme": {"accessoire": "5000", "taux": "8"}})

    def choisir(self, cotation, iddevis, confirme=False):
        connexion, _ = curseur_lignes((3, confirme, 0, 0, 0, 0, True))
        objets = mock.Mock()
        objets.filter.return_value = mock.Mock(first=mock.Mock(return_value=cotation),
                                               exclude=mock.Mock(return_value=mock.Mock(exists=mock.Mock(return_value=False))))
        with mock.patch("nsia.voyage.CotationNsia.objects", objets), mock.patch("nsia.voyage.connection", connexion), \
                mock.patch("nsia.voyage.transaction"), mock.patch("nsia.voyage.rattacher", return_value="impose") as rattacher:
            return voyage.choisir_produit(5, "SCH-PLUS", utilisateur=mock.Mock(pk=1), iddevis=iddevis), rattacher

    def test_cotation_rattachee_refusee_hors_de_son_devis(self):
        for demande in (None, 78):
            cotation = self.cotation(77)
            with self.assertRaisesMessage(ErreurCotation, "autre devis"):
                self.choisir(cotation, demande)
            cotation.save.assert_not_called()

    def test_devis_confirme_refuse(self):
        cotation = self.cotation(77)
        with self.assertRaisesMessage(ErreurCotation, "confirmé"):
            self.choisir(cotation, 77, confirme=True)
        cotation.save.assert_not_called()

    def test_prix_impose_au_devis_rattache(self):
        cotation = self.cotation(77)
        resultat, rattacher = self.choisir(cotation, 77)
        self.assertEqual((resultat, cotation.police, cotation.choix["produit"]), ("impose", "Q-PLUS", "SCH-PLUS"))
        rattacher.assert_called_once_with(5, 77, utilisateur=mock.ANY)

    def test_cotation_libre_de_son_operateur_sans_imposition(self):
        cotation = self.cotation(None)
        resultat, rattacher = self.choisir(cotation, None)
        self.assertIs(resultat, cotation)
        cotation.save.assert_called_once_with()
        rattacher.assert_not_called()


def curseur_lignes(*resultats):
    curseur = mock.MagicMock()
    curseur.fetchone.side_effect = list(resultats)
    connexion = mock.Mock()
    connexion.cursor.return_value.__enter__ = mock.Mock(return_value=curseur)
    connexion.cursor.return_value.__exit__ = mock.Mock(return_value=False)
    return connexion, curseur


@override_settings(**dict(ECRITURES, NSIA_EMISSIONS="1"))
@mock.patch("nsia.config.reglage_enregistre", return_value=None)
class SouscriptionVoyageTests(SimpleTestCase):
    DEVIS = (10, 10, date(1990, 3, 1), "17AB12345", "Côte d'Ivoire")
    PERSONNE = ("SANGARE", "KASSOUM", None, "essai@exemple.ci", "+225 07 00 00 00 00", "", "Monsieur")

    def test_corps_de_la_souscription(self, _):
        connexion, _ = curseur_lignes(self.DEVIS, self.PERSONNE)
        with mock.patch("nsia.voyage.connection", connexion):
            corps = voyage.corps_souscription(77, mock.Mock(police="Q-PLUS"))
        attendu = {"title": "M", "first_name": "KASSOUM", "last_name": "SANGARE", "birth_date": "1990-03-01",
                   "email": "essai@exemple.ci", "passport_number": "17AB12345", "phone_number": "2250700000000",
                   "residence_country": "Côte d'Ivoire"}
        self.assertEqual(corps["quote_code"], "Q-PLUS")
        self.assertEqual(corps["policy_holder"], attendu)
        self.assertEqual(corps["beneficiaries"], [attendu])

    def test_donnees_manquantes_rien_n_est_envoye(self, _):
        connexion, _ = curseur_lignes((10, 10, date(1990, 3, 1), "", None), ("SANGARE", "KASSOUM", None, "", "07", "", ""))
        with mock.patch("nsia.voyage.connection", connexion):
            with self.assertRaises(ErreurCotation) as erreur:
                voyage.corps_souscription(77, mock.Mock(police="Q"))
        for mot in ("passeport", "e-mail", "téléphone"):
            self.assertIn(mot, erreur.exception.message)

    def test_police_emise_numero_et_certificat(self, _):
        cotation = mock.Mock(police="Q-PLUS", choix={}, date_cotation=datetime.now(tz.utc))
        reponses = [passerelle.ReponseNsia(data={"policy_id": "POL-1"}, echange=1)]
        lectures = [passerelle.ReponseNsia(data={"policy_number": "CI-VOY-0001"}, echange=2),
                    passerelle.ReponseNsia(data={"attachments": [{"content_url": "https://lien/certificat.pdf"}]}, echange=3)]
        with mock.patch("nsia.voyage.derniere", return_value=cotation), \
                mock.patch("nsia.voyage.corps_souscription", return_value={"quote_code": "Q-PLUS"}), \
                mock.patch("nsia.voyage.passerelle.appeler", side_effect=reponses) as appel, \
                mock.patch("nsia.voyage.passerelle.lire", side_effect=lectures) as lire, \
                mock.patch("nsia.voyage.noter_police_compagnie") as noter:
            voyage.emettre(77)
        self.assertEqual(appel.call_args.args[2], "/voyage/souscription")
        self.assertEqual([c.args[1] for c in lire.call_args_list], ["/voyage/polices/POL-1", "/voyage/polices/POL-1/certificat"])
        noter.assert_called_once_with(77, "CI-VOY-0001")
        self.assertEqual(cotation.choix["emission"]["certificats"], ["https://lien/certificat.pdf"])

    def test_devis_expire_rien_n_est_envoye(self, _):
        cotation = mock.Mock(police="Q", choix={}, date_cotation=datetime.now(tz.utc) - timedelta(days=3))
        with mock.patch("nsia.voyage.derniere", return_value=cotation), mock.patch("nsia.voyage.passerelle.appeler") as appel:
            with self.assertRaises(ErreurCotation):
                voyage.emettre(77)
        appel.assert_not_called()


# ------------------------------------------------------------------ flotte Auto
REPONSE_FLOTTE = {"police": "CI-FLOTTE-1", "avenant": "AV1", "client": "CIPP1", "dateEffet": "2026-12-26",
                  "dateExpiration": "2027-12-25", "primeNette": 500000, "accessoiresCompagnie": 0, "accessoiresCourtier": 0,
                  "taxes": 72500, "fga": 2500, "primeTtc": 577000,
                  "risques": [{"identifiant": "r-b", "cle": "2222BB01", "primeNette": 200000, "primeTtc": 231000},
                              {"identifiant": "r-a", "cle": "1111AA01", "primeNette": 300000, "primeTtc": 346000}]}


def flotte(*immatriculations, categorie="201"):
    vehicules = []
    for immat in immatriculations:
        d = donnees_devis()
        vehicules.append({"categorie": categorie, "vehicule": {**d["vehicule"], "immatriculation": immat}, "offre": d["offre"],
                          "garanties": [], "choix": d["choix"]})
    base = donnees_devis()
    return {"idclient": base["idclient"], "periode": base["periode"], "vehicules": vehicules}


@override_settings(**ECRITURES)
@mock.patch("nsia.config.reglage_enregistre", return_value=None)
@mock.patch("nsia.auto._formulaire_et_offres", return_value=(FORMULAIRE_201, OFFRES_201))
@mock.patch("nsia.auto._client_oreole", return_value=CLIENT)
@mock.patch("nsia.auto._libelle_table", side_effect=lambda table, *a, **k: LIBELLES.get(table, ("", "")))
@mock.patch("nsia.auto.correspondances.code_nsia", return_value=None)
@mock.patch("nsia.auto._aujourdhui", return_value=date(2026, 12, 24))
class FlotteAutoTests(SimpleTestCase):
    def coter(self, donnees, precedente=None):
        from . import auto

        with mock.patch("nsia.auto.passerelle.appeler", return_value=passerelle.ReponseNsia(data=REPONSE_FLOTTE, echange=9)) as appel, \
                mock.patch("nsia.auto.derniere", return_value=precedente), \
                mock.patch("nsia.auto._enregistrer", return_value=mock.Mock()) as garde:
            auto.coter(donnees)
        return appel, garde

    def test_une_cotation_pour_toute_la_flotte(self, *_):
        appel, garde = self.coter(flotte("1111aa01", "2222bb01"))
        risques = appel.call_args.kwargs["corps"]["risques"]
        self.assertEqual([r["champs"]["immatriculation"] for r in risques], ["1111AA01", "2222BB01"])
        valeurs = garde.call_args.args[2]
        self.assertTrue(valeurs["choix"]["flotte"])
        # Primes rendues par véhicule, rapprochées par immatriculation (NSIA les rend dans un autre ordre)
        self.assertEqual([(r["cle"], r["identifiant"], r["prime_nette"]) for r in valeurs["choix"]["risques"]],
                         [("1111AA01", "r-a", 300000.0), ("2222BB01", "r-b", 200000.0)])
        self.assertEqual(valeurs["libelle_offre"], "Flotte de 2 véhicules")
        self.assertEqual([r["identifiant"] for r in valeurs["choix"]["corps"]["risques"]], ["r-a", "r-b"])

    def test_recalcul_sur_les_memes_risques(self, *_):
        precedente = mock.Mock(police="CI-FLOTTE-1", identifiant_risque="", choix={"flotte": True, "risques": [
            {"cle": "1111AA01", "identifiant": "r-a"}, {"cle": "2222BB01", "identifiant": "r-b"}]})
        appel, _ = self.coter(dict(flotte("2222BB01", "3333CC01", "1111AA01"), iddevis=55), precedente=precedente)
        corps = appel.call_args.kwargs["corps"]
        self.assertEqual(corps["police"], "CI-FLOTTE-1")
        self.assertEqual([r["identifiant"] for r in corps["risques"]], ["r-b", "", "r-a"])

    def test_flotte_refusee_avant_tout_envoi(self, *_):
        from . import auto

        cas = (flotte("1111AA01", "1111 aa 01"),  # même véhicule deux fois
               {**flotte("1111AA01"), "vehicules": flotte("1111AA01")["vehicules"] + flotte("2222BB01", categorie="205")["vehicules"]},
               flotte("1111AA01", categorie="204"))  # Pool TPV
        for donnees in cas:
            with mock.patch("nsia.auto.passerelle.appeler") as appel:
                with self.assertRaises(auto.ErreurCotation):
                    auto.coter(donnees)
            appel.assert_not_called()

    def test_police_emise_ne_se_recote_plus(self, *_):
        from . import auto

        precedente = mock.Mock(police="CI-1", identifiant_risque="r", choix={"emission": {"police": "CI-POL-1"}})
        with mock.patch("nsia.auto.passerelle.appeler") as appel, mock.patch("nsia.auto.derniere", return_value=precedente):
            with self.assertRaises(auto.ErreurCotation):
                auto.coter(donnees_devis(iddevis=55))
        appel.assert_not_called()


class FauxCurseur:
    """Curseur qui rend les garanties d'un véhicule et garde les mises à jour."""

    def __init__(self, garanties, taux=None):
        self.garanties = garanties
        self.taux = taux or {}
        self.maj = []
        self._resultat = None

    def execute(self, sql, params=None):
        if "FROM stddevisdetgarantie g" in sql and sql.lstrip().startswith("SELECT"):
            self._resultat = self.garanties
        elif "stdtauxtaxegarantieproduit" in sql:
            taux = self.taux.get(params[0])
            self._resultat = [(taux,)] if taux is not None else []
        else:
            self.maj.append((sql.split()[1], params))
            self._resultat = []

    def fetchall(self):
        return self._resultat

    def fetchone(self):
        return self._resultat[0] if self._resultat else None


class ImpositionFlotteTests(SimpleTestCase):
    def test_ventilation_d_un_vehicule_rc_gardee(self):
        # RC 100 000 gardée, 150 000 répartis sur deux garanties de 50 000 et 100 000 (prorata exact)
        curseur = FauxCurseur([(1, 10, 100000, 100000, 14500, True), (2, 20, 50000, 50000, 7250, False),
                               (3, 30, 100000, 100000, 14500, False)], taux={20: Decimal("14.5"), 30: Decimal("14.5")})
        ecart = imposition.ventiler_vehicule(curseur, 8, Decimal(250000), date(2026, 12, 26))
        self.assertEqual((ecart, curseur.maj), (0, []))  # prime NSIA = primes calculées : rien à changer
        curseur = FauxCurseur([(1, 10, 100000, 100000, 14500, True), (2, 20, 50000, 50000, 7250, False),
                               (3, 30, 100001, 100001, 14500, False)], taux={20: Decimal("14.5"), 30: Decimal("14.5")})
        ecart = imposition.ventiler_vehicule(curseur, 8, Decimal(220000), date(2026, 12, 26))
        garanties = [p for nom, p in curseur.maj if nom == "stddevisdetgarantie"]
        self.assertEqual(sum(p[0] for p in garanties), 120000)  # 220 000 - RC 100 000
        self.assertEqual([p[3] for p in garanties], [2, 3])
        self.assertEqual(ecart, Decimal(120000 - 150001))
        self.assertEqual(garanties[0][2], (garanties[0][0] * Decimal("14.5") / 100).quantize(Decimal(1)))

    def test_flotte_differente_de_la_cotation_refusee(self):
        curseur = mock.MagicMock()
        curseur.fetchone.return_value = (False, True, date(2026, 12, 26), Decimal(0), 1)
        curseur.fetchall.return_value = [(1, "1111AA01"), (2, "9999ZZ01")]
        cotation = mock.Mock(choix={"risques": [{"cle": "1111AA01"}, {"cle": "2222BB01"}]})
        with mock.patch("nsia.imposition.imposer_primes") as imposer:
            with self.assertRaises(ErreurCotation) as erreur:
                imposition.imposer_flotte(curseur, 55, cotation)
        imposer.assert_not_called()
        self.assertIn("9999ZZ01", erreur.exception.message)
        self.assertIn("2222BB01", erreur.exception.message)

    def test_totaux_nsia_imposes_et_vehicules_un_a_un(self):
        curseur = mock.MagicMock()
        curseur.fetchone.return_value = (False, True, date(2026, 12, 26), Decimal(480000), 1)
        curseur.fetchall.return_value = [(1, "1111 AA 01"), (2, "2222BB01")]
        cotation = mock.Mock(choix={"risques": [{"cle": "1111AA01", "prime_nette": 300000}, {"cle": "2222BB01", "prime_nette": 200000}]},
                             prime_nette=Decimal(500000), accessoires_compagnie=Decimal(0), accessoires_courtier=Decimal(0),
                             taxes=Decimal(72500), fga=Decimal(2500), cedeao=Decimal(2000), prime_ttc=Decimal(577000),
                             date_effet=date(2026, 12, 26), date_expiration=date(2027, 12, 25))
        with mock.patch("nsia.imposition.imposer_primes") as imposer, mock.patch("nsia.imposition.ventiler_vehicule") as ventiler:
            self.assertEqual(imposition.imposer_flotte(curseur, 55, cotation), 2)
        self.assertEqual(sorted(c.args[1:3] for c in ventiler.call_args_list), [(1, Decimal(300000)), (2, Decimal(200000))])
        imposer.assert_called_once_with(curseur, 55, Decimal(500000), Decimal(500000), Decimal(0), Decimal(72500), Decimal(2500),
                                        Decimal(2000), Decimal(577000))


# ------------------------------------------------------------------ émission Auto
FORMULAIRE_CONTRAT = {
    "client": FORMULAIRE_201["client"] + [
        {"champ": "dateNaissance", "libelle": "Date de naissance", "obligatoire": True},
        {"champ": "email", "libelle": "Email", "obligatoire": True},
        {"champ": "ville", "libelle": "Ville", "obligatoire": True, "options": [{"code": "ABJ", "libelle": "ABIDJAN"}]},
    ],
    "risque": FORMULAIRE_201["risque"] + [
        {"variable": "couleur", "libelle": "COULEUR", "type": "select", "obligatoire": True,
         "options": [{"code": "NOIR", "libelle": "NOIR"}]},
        {"variable": "NomCarteGrises", "libelle": "NOM SUR CARTE GRISE", "type": "text", "obligatoire": True},
        {"variable": "Preuvegps", "libelle": "PREUVE INSTALLATION GPS", "type": "file", "obligatoire": True,
         "conditions": [{"champ": "Gps", "valeur": "OUI", "operateur": "egal"}]},
        {"variable": "pieceIdentite", "libelle": "PIÈCE D'IDENTITÉ", "type": "file", "obligatoire": True,
         "conditions": [{"champ": "typeClient", "valeur": "PARTICULIER", "operateur": "egal"}]},
    ],
}


def formulaires(produit, categorie, type_client, mode):
    return FORMULAIRE_CONTRAT if mode == "contrat" else FORMULAIRE_201


def cotation_auto(**choix):
    corps = {"police": "CI-1", "produit": "CIAUTO", "client": {"typeClient": "PARTICULIER", "nom": "SANGARE"},
             "periode": {}, "risques": [{"identifiant": "r-1", "categorie": "201", "offre": "o",
                                         "champs": {"immatriculation": "1111AA01", "Gps": "NON"}, "garanties": []}]}
    return mock.Mock(iddevis=55, police="CI-1", produit="CIAUTO", prime_ttc=Decimal(392472), choix={"corps": corps, **choix})


FICHE = {"nom": "SANGARE", "prenoms": "KASSOUM", "datenaissance": date(1985, 5, 20), "email": "", "adresse1": "Cocody",
         "adresse2": "", "telephone": "", "idville": 4, "idprofession": None}


@mock.patch("nsia.emission.referentiels.formulaire", side_effect=formulaires)
@mock.patch("nsia.emission._client_fiche", return_value=FICHE)
@mock.patch("nsia.emission._idclient", return_value=10)
@mock.patch("nsia.emission._vehicules_devis", return_value={"1111AA01": {"numchassis": "", "idcarrosserie": None}})
@mock.patch("nsia.emission.correspondances.code_nsia", side_effect=lambda liste, valeur: "ABJ" if liste == "ville" else None)
class EmissionAutoTests(SimpleTestCase):
    def test_champs_pris_de_la_fiche_et_ce_qui_manque(self, *_):
        with mock.patch("nsia.emission._pieces_devis", return_value=({}, [])):
            etat = emission.champs_auto(cotation_auto())
        client = {c["cle"]: c for c in etat["client"]}
        self.assertEqual((client["dateNaissance"]["valeur"], client["ville"]["valeur"]), ("1985-05-20", "ABJ"))
        risque = {c["cle"]: c for c in etat["risques"][0]["champs"]}
        self.assertEqual(risque["NomCarteGrises"]["valeur"], "SANGARE KASSOUM")
        self.assertNotIn("Preuvegps", risque)  # GPS non déclaré
        self.assertEqual(etat["manques"], ["« Email » du client", "« COULEUR »", "« PIÈCE D'IDENTITÉ »"])

    def test_preuve_gps_exigee_si_gps(self, *_):
        cotation = cotation_auto()
        cotation.choix["corps"]["risques"][0]["champs"]["Gps"] = "OUI"
        with mock.patch("nsia.emission._pieces_devis", return_value=({}, [])):
            etat = emission.champs_auto(cotation)
        self.assertIn("« PREUVE INSTALLATION GPS »", etat["manques"])

    def test_corps_de_l_emission(self, *_):
        cotation = cotation_auto(emission_saisie={"client": {"email": "essai@exemple.ci"}, "risques": {"1111AA01": {"couleur": "NOIR"}}})
        with mock.patch("nsia.emission._pieces_devis", return_value=({}, [mock.Mock(pk=31)])), \
                mock.patch("nsia.emission._donnee_fichier", return_value="data:image/png;base64,QUJD"):
            corps = emission.corps_auto(cotation)
        self.assertEqual(corps["police"], "CI-1")
        self.assertEqual((corps["client"]["email"], corps["client"]["dateNaissance"], corps["client"]["ville"]),
                         ("essai@exemple.ci", "1985-05-20", "ABJ"))
        champs = corps["risques"][0]["champs"]
        self.assertEqual((champs["couleur"], champs["pieceIdentite"], champs["immatriculation"]),
                         ("NOIR", "data:image/png;base64,QUJD", "1111AA01"))
        self.assertEqual(corps["risques"][0]["identifiant"], "r-1")
        self.assertNotIn("email", cotation.choix["corps"]["client"])  # la cotation gardée n'est pas modifiée


@override_settings(**dict(ECRITURES, NSIA_EMISSIONS="1"))
@mock.patch("nsia.config.reglage_enregistre", return_value=None)
class ConfirmationTests(SimpleTestCase):
    def test_sans_cotation_nsia_rien_ne_change(self, _):
        with mock.patch("nsia.emission.cotation_du_devis", return_value=None):
            self.assertIsNone(emission.avant_confirmation(55))

    @override_settings(NSIA_EMISSIONS="0")
    def test_emission_fermee_contrat_oreole_seul(self, _):
        cotation = mock.Mock(choix={})
        with mock.patch("nsia.emission.cotation_du_devis", return_value=cotation), mock.patch("nsia.emission.emettre") as emettre:
            self.assertIsNone(emission.avant_confirmation(55))
        emettre.assert_not_called()
        self.assertEqual(cotation.choix["emission"]["etat"], emission.FERMEE)

    def test_donnees_manquantes_ou_refus_arretent_la_confirmation(self, _):
        for exception, code in ((ErreurCotation("À compléter", champs=["x"]), "nsia_emission"),
                                (passerelle.NsiaRefus("Châssis invalide"), "nsia_refus")):
            with mock.patch("nsia.emission.cotation_du_devis", return_value=mock.Mock(choix={})), \
                    mock.patch("nsia.emission.emettre", side_effect=exception):
                statut, corps = emission.avant_confirmation(55)
            self.assertEqual((statut, corps["code"]), (400, code))

    def test_panne_contrat_oreole_et_police_a_emettre(self, _):
        cotation = mock.Mock(choix={})
        with mock.patch("nsia.emission.cotation_du_devis", return_value=cotation), \
                mock.patch("nsia.emission.emettre", side_effect=passerelle.NsiaIndisponible("NSIA injoignable")):
            self.assertIsNone(emission.avant_confirmation(55))
        self.assertEqual((cotation.choix["emission"]["etat"], cotation.choix["emission"]["message"]),
                         (emission.EN_ATTENTE, "NSIA injoignable"))

    def test_police_auto_emise_numero_garde(self, _):
        cotation = cotation_auto()
        with mock.patch("nsia.emission.corps_auto", return_value={"police": "CI-1"}), \
                mock.patch("nsia.emission.transaction"), mock.patch("nsia.emission.connection"), \
                mock.patch("nsia.emission.passerelle.appeler",
                           return_value=passerelle.ReponseNsia(data={"police": "CI-POL-9", "avenant": "AV-1", "client": "CIPP1",
                                                                     "primeTtc": 392472}, echange=3)) as appel, \
                mock.patch("nsia.emission.voyage.noter_police_compagnie") as noter:
            emission.emettre_auto(cotation)
        self.assertEqual(appel.call_args.args[2], "/api/produit/contrat")
        noter.assert_called_once_with(55, "CI-POL-9")
        self.assertEqual(cotation.choix["emission"]["police"], "CI-POL-9")


class DroitsBranchesTests(SimpleTestCase):
    def test_routes(self):
        for methode, route, droit in (("GET", "nsia/voyage/preparation/", "devis.view"), ("GET", "nsia/voyage/cotation/", "devis.view"),
                                      ("GET", "nsia/emission/55/", "devis.view"),
                                      ("POST", "nsia/emission/55/saisie/", "devis.update"),
                                      ("POST", "nsia/emission/55/emettre/", "contrats.update")):
            regle, _ = _regle(REGLES, methode, route)
            self.assertEqual(regle.droit, droit, route)
        for route in ("nsia/voyage/cotation/", "nsia/voyage/cotation/4/produit/", "nsia/voyage/cotation/4/rattacher/"):
            regle, _ = _regle(REGLES, "POST", route)
            self.assertTrue(callable(regle.droit), route)


@override_settings(**ECRITURES)
@mock.patch("nsia.config.reglage_enregistre", return_value=None)
class RetouchesTests(SimpleTestCase):
    def test_bareme_de_la_flotte_lu_au_devis_avant_imposition(self, _):
        from . import auto

        cotation = mock.Mock(produit="CIAUTO", iddevis=None, idoperateur=1, choix={"flotte": True, "risques": []})
        connexion, curseur = curseur_lignes((Decimal(560000), False))
        with mock.patch("nsia.auto.CotationNsia.objects.filter", return_value=mock.Mock(first=mock.Mock(return_value=cotation))), \
                mock.patch("nsia.auto.connection", connexion), mock.patch("django.db.transaction.atomic"), \
                mock.patch("nsia.imposition.imposer_flotte") as imposer:
            auto.rattacher(4, 55, utilisateur=mock.Mock(pk=1))
        self.assertEqual((cotation.iddevis, cotation.choix["bareme_oreole"]), (55, 560000))
        imposer.assert_called_once_with(curseur, 55, cotation)

    def test_emission_voyage_sans_identifiant_technique(self, _):
        vue = voyage._emission_publique({"policy_id": "POL-1", "policy_number": "CI-VOY-1", "echange": 3,
                                         "certificats": ["https://lien/c.pdf"], "date": "2026-12-25T10:00:00"})
        self.assertEqual(vue, {"policy_number": "CI-VOY-1", "date": "2026-12-25T10:00:00", "emise": True,
                               "certificats": ["https://lien/c.pdf"]})

    def test_fiche_d_un_devis_voyage(self, _):
        from . import views

        with mock.patch("nsia.views.voyage.vue", return_value={"produit": "VOYAGE"}) as vue_voyage, \
                mock.patch("nsia.views.auto.vue", return_value={"produit": "CIAUTO"}) as vue_auto:
            self.assertEqual(views.vue_cotation(mock.Mock(produit="VOYAGE")), {"produit": "VOYAGE"})
            self.assertEqual(views.vue_cotation(mock.Mock(produit="CIAUTO")), {"produit": "CIAUTO"})
            views.vue_cotation(None)
        self.assertEqual((vue_voyage.call_count, vue_auto.call_count), (1, 2))
