"""Doublons chez NSIA (recette du 2026-12-25 : NSIA ne dédoublonne ni une cotation au même requestId, ni une souscription
Voyage au même devis) : demande « peut-être faite » repérée par la passerelle, verrou et état « à vérifier » de
l'émission, police Voyage cherchée chez NSIA avant toute nouvelle souscription, police incomplète relue ; environnement
et adresse de la passerelle concordants. Aucun appel réel à NSIA et aucune base : passerelle et enregistrements simulés."""

from contextlib import nullcontext
from datetime import date, datetime, timezone as tz
from unittest import mock

import requests
from django.test import SimpleTestCase, override_settings
from urllib3.exceptions import MaxRetryError, NewConnectionError

from . import emission, passerelle, voyage
from .config import discordance
from .tests import OUVERTE, FausseReponse, Session, enveloppe

ECRITURES = dict(OUVERTE, NSIA_ECRITURES="1", NSIA_EMISSIONS="1")
ROUTE_COTATION = "/api/produit/cotation"


# ------------------------------------------------------------------ passerelle : demande peut-être faite
@override_settings(**ECRITURES)
@mock.patch("nsia.config.reglage_enregistre", return_value=None)
@mock.patch("nsia.passerelle._journaliser", return_value=7)
@mock.patch("nsia.passerelle.connection", mock.Mock(in_atomic_block=False))
class DemandeIncertaineTests(SimpleTestCase):
    def _ecrire(self, session):
        with self.assertRaises(passerelle.ErreurNsia) as erreur:
            passerelle.appeler("auto.cotation", "POST", ROUTE_COTATION, corps={"police": ""}, session=session)
        return erreur.exception

    def test_delai_depasse_apres_l_envoi(self, *_):
        erreur = self._ecrire(Session(exception=requests.ReadTimeout()))
        self.assertTrue(erreur.incertaine)
        self.assertIn("délai", erreur.message)

    def test_connexion_impossible_rien_n_est_parti(self, *_):
        for exception in (requests.ConnectTimeout(),
                          requests.ConnectionError(MaxRetryError(None, "/", NewConnectionError(None, "refusée")))):
            self.assertFalse(self._ecrire(Session(exception=exception)).incertaine, exception)

    def test_connexion_coupee_apres_l_envoi(self, *_):
        erreur = self._ecrire(Session(exception=requests.ConnectionError("Connection aborted.")))
        self.assertTrue(erreur.incertaine)
        self.assertIn("coupée", erreur.message)

    def test_erreur_du_serveur_de_nsia(self, *_):
        for reponse in (FausseReponse(statut=502, contenu={"message": "partenaire"}),
                        FausseReponse(statut=200, contenu=enveloppe(None, erreur=True, http=503, message="evo.indisponible")),
                        FausseReponse(statut=200, texte=True)):
            self.assertTrue(self._ecrire(Session(reponse)).incertaine)

    def test_refus_et_trop_de_demandes_ne_sont_pas_incertains(self, *_):
        for reponse in (FausseReponse(statut=400, contenu=enveloppe([{"champ": "x", "message": "invalide"}], erreur=True,
                                                                     http=400, message="cotation.invalide")),
                        FausseReponse(statut=429, contenu={"message": "trop"}),
                        FausseReponse(statut=400, contenu={"timestamp": "t", "status": 400, "error": "Bad Request",
                                                           "path": "/iard"})):
            self.assertFalse(self._ecrire(Session(reponse)).incertaine)

    def test_une_lecture_n_est_jamais_incertaine(self, *_):
        with self.assertRaises(passerelle.NsiaIndisponible) as erreur:
            passerelle.lire("produit.produits", "/api/produit/getProduits", session=Session(exception=requests.ReadTimeout()))
        self.assertFalse(erreur.exception.incertaine)

    def test_recherche_des_polices_voyage_est_une_lecture(self, *_):
        self.assertEqual(passerelle.route_permise("/voyage/polices/recherche"), "/voyage/polices/recherche")
        self.assertIs(passerelle.ROUTES_PERMISES["/voyage/polices/recherche"], False)


# ------------------------------------------------------------------ environnement et adresse
@mock.patch("nsia.config.reglage_enregistre", return_value=None)
class ConcordanceTests(SimpleTestCase):
    def test_adresse_de_l_autre_environnement(self, _):
        self.assertIn("production de NSIA", discordance("recette", "https://apiprod.nsiaholdingassurances.com"))
        self.assertIn("recette de NSIA", discordance("production", "https://apitest.nsiaholdingassurances.com"))
        self.assertEqual(discordance("recette", "https://apitest.nsiaholdingassurances.com"), "")
        self.assertEqual(discordance("production", "https://apiprod.nsiaholdingassurances.com"), "")
        self.assertEqual(discordance("recette", "https://passerelle.exemple"), "")

    @override_settings(**dict(ECRITURES, NSIA_URL="https://apiprod.nsiaholdingassurances.com",
                              NSIA_DOMAINES="nsiaholdingassurances.com"))
    @mock.patch("nsia.passerelle._journaliser", return_value=7)
    @mock.patch("nsia.passerelle.connection", mock.Mock(in_atomic_block=False))
    def test_rien_n_est_envoye_si_l_adresse_ne_concorde_pas(self, journal, _):
        session = Session(FausseReponse(contenu=enveloppe([])))
        with self.assertRaises(passerelle.NsiaBloque) as erreur:
            passerelle.lire("produit.produits", "/api/produit/getProduits", session=session)
        self.assertEqual(session.appels, [])
        self.assertIn("production de NSIA", erreur.exception.message)


# ------------------------------------------------------------------ émission : verrou et état « à vérifier »
def cotation_auto(emission_etat=None):
    choix = {"corps": {"police": "CI-1", "produit": "CIAUTO", "client": {}, "periode": {}, "risques": []}}
    if emission_etat is not None:
        choix["emission"] = emission_etat
    return mock.Mock(pk=4, iddevis=55, police="CI-1", produit="CIAUTO", choix=choix)


@override_settings(**ECRITURES)
@mock.patch("nsia.config.reglage_enregistre", return_value=None)
@mock.patch("nsia.emission.verrou_emission", return_value=nullcontext())
class EmissionAVerifierTests(SimpleTestCase):
    def test_reponse_incertaine_police_a_verifier(self, *_):
        cotation = cotation_auto()
        with mock.patch("nsia.emission.corps_auto", return_value={"police": "CI-1"}), \
                mock.patch("nsia.emission.passerelle.appeler",
                           side_effect=passerelle.NsiaIndisponible("NSIA n'a pas répondu dans le délai de 30 secondes.",
                                                                   incertaine=True)):
            with self.assertRaises(passerelle.NsiaIndisponible):
                emission.emettre_auto(cotation)
        etat = cotation.choix["emission"]
        self.assertEqual(etat["etat"], emission.A_VERIFIER)
        self.assertIn("a pu être émise", etat["message"])
        self.assertTrue(etat["envoi"])

    def test_refus_etat_d_avant_remis(self, *_):
        avant = {"etat": emission.EN_ATTENTE, "message": "NSIA injoignable"}
        cotation = cotation_auto(dict(avant))
        with mock.patch("nsia.emission.corps_auto", return_value={"police": "CI-1"}), \
                mock.patch("nsia.emission.passerelle.appeler", side_effect=passerelle.NsiaRefus("Châssis invalide")):
            with self.assertRaises(passerelle.NsiaRefus):
                emission.emettre_auto(cotation)
        self.assertEqual(cotation.choix["emission"], avant)

    def test_reponse_sans_numero_de_police_a_verifier(self, *_):
        cotation = cotation_auto()
        with mock.patch("nsia.emission.corps_auto", return_value={"police": "CI-1"}), \
                mock.patch("nsia.emission.passerelle.appeler", return_value=passerelle.ReponseNsia(data={}, echange=3)):
            with self.assertRaises(passerelle.NsiaIndisponible) as erreur:
                emission.emettre_auto(cotation)
        self.assertTrue(erreur.exception.incertaine)
        self.assertEqual(cotation.choix["emission"]["etat"], emission.A_VERIFIER)

    def test_police_a_verifier_jamais_renvoyee_sans_verification(self, *_):
        for etat in (emission.A_VERIFIER, emission.ENVOI):  # ENVOI : serveur arrêté pendant l'envoi
            cotation = cotation_auto({"etat": etat, "envoi": "2026-12-25T10:00:00+00:00"})
            with mock.patch("nsia.emission.cotation_du_devis", return_value=cotation), \
                    mock.patch("nsia.emission.passerelle.appeler") as appel:
                with self.assertRaises(emission.EmissionAVerifier) as erreur:
                    emission.emettre(55)
            appel.assert_not_called()
            self.assertIn("Vérifiez auprès de NSIA", erreur.exception.message)
            self.assertIn("25/12/2026", erreur.exception.message)

    def test_renvoi_apres_verification(self, *_):
        cotation = cotation_auto({"etat": emission.A_VERIFIER, "envoi": "2026-12-25T10:00:00+00:00"})
        with mock.patch("nsia.emission.cotation_du_devis", return_value=cotation), \
                mock.patch("nsia.emission.emettre_auto", return_value=cotation) as emettre_auto:
            emission.emettre(55, verifiee=True, apres_confirmation=True)
        emettre_auto.assert_called_once()

    def test_confirmation_police_a_verifier_garde_son_etat(self, *_):
        a_verifier = {"etat": emission.A_VERIFIER, "envoi": "2026-12-25T10:00:00+00:00", "message": "à vérifier"}
        for exception in (passerelle.NsiaIndisponible("NSIA n'a pas répondu", incertaine=True),
                          emission.EmissionAVerifier("Police NSIA à vérifier")):
            cotation = cotation_auto(dict(a_verifier))
            with mock.patch("nsia.emission.cotation_du_devis", return_value=cotation), \
                    mock.patch("nsia.emission.emettre", side_effect=exception):
                self.assertIsNone(emission.avant_confirmation(55))  # contrat OREOLE créé
            self.assertEqual(cotation.choix["emission"]["etat"], emission.A_VERIFIER)

    def test_etat_pour_l_ecran(self, *_):
        cotation = cotation_auto({"etat": emission.A_VERIFIER, "message": "à vérifier"})
        with mock.patch("nsia.emission.cotation_du_devis", return_value=cotation), \
                mock.patch("nsia.emission.champs_auto", return_value={"client": [], "risques": [], "manques": []}):
            etat = emission.etat(55)
        self.assertTrue(etat["a_verifier"])
        self.assertEqual(etat["emission"]["etat"], emission.A_VERIFIER)


class VerrouTests(SimpleTestCase):
    def test_deuxieme_emission_simultanee_refusee(self):
        curseur = mock.MagicMock()
        curseur.fetchone.return_value = (False,)
        connexion = mock.Mock(vendor="postgresql")
        connexion.cursor.return_value.__enter__ = mock.Mock(return_value=curseur)
        connexion.cursor.return_value.__exit__ = mock.Mock(return_value=False)
        with mock.patch("nsia.emission.connection", connexion):
            with self.assertRaisesMessage(emission.ErreurCotation, "déjà en cours"):
                with emission.verrou_emission(mock.Mock(pk=4)):
                    self.fail("émission faite sans le verrou")
        self.assertEqual(curseur.execute.call_count, 1)  # pas de déverrouillage d'un verrou non pris

    def test_verrou_rendu_meme_en_cas_d_erreur(self):
        curseur = mock.MagicMock()
        curseur.fetchone.return_value = (True,)
        connexion = mock.Mock(vendor="postgresql")
        connexion.cursor.return_value.__enter__ = mock.Mock(return_value=curseur)
        connexion.cursor.return_value.__exit__ = mock.Mock(return_value=False)
        with mock.patch("nsia.emission.connection", connexion):
            with self.assertRaises(ValueError):
                with emission.verrou_emission(mock.Mock(pk=4)):
                    raise ValueError("panne")
        self.assertIn("pg_advisory_unlock", curseur.execute.call_args.args[0])


# ------------------------------------------------------------------ Voyage : police retrouvée chez NSIA
def cotation_voyage(emission_etat=None):
    choix = {"emission": emission_etat} if emission_etat is not None else {}
    return mock.Mock(pk=9, iddevis=77, police="V1851-a", produit="VOYAGE", choix=choix, date_effet=date(2027, 2, 10),
                     date_expiration=date(2027, 2, 20), date_cotation=datetime.now(tz.utc))


CORPS = {"quote_code": "Q", "beneficiaries": [{"passport_number": "ci0000002"}], "policy_holder": {}}


def police_trouvee(policy_id, numero, statut="active", passeport="CI0000002", depart="2027-02-10", cree="2026-12-25"):
    return {"policy_id": policy_id, "policy_number": numero, "start_date": depart, "end_date": "2027-02-20",
            "policy_status": statut, "created_at": cree, "beneficiaries": {"31": {"passport_number": passeport}},
            "policy_holder": {"passport_number": None}}


@override_settings(**ECRITURES)
@mock.patch("nsia.config.reglage_enregistre", return_value=None)
@mock.patch("nsia.voyage.corps_souscription", return_value=CORPS)
@mock.patch("nsia.voyage.noter_police_compagnie")
class PoliceVoyageRetrouveeTests(SimpleTestCase):
    A_VERIFIER = {"etat": emission.A_VERIFIER, "envoi": "2026-12-25T12:00:00+00:00", "message": "à vérifier"}

    def test_souscription_sans_reponse_police_retrouvee_sans_nouvel_envoi(self, noter, _corps, _):
        cotation = cotation_voyage(dict(self.A_VERIFIER))
        recherche = passerelle.ReponseNsia(data=[police_trouvee(2454651, "NSIACIVO00003301", statut="disabled"),
                                                 police_trouvee(2454652, "NSIACIVO00003302", passeport="AUTRE"),
                                                 police_trouvee(2454653, "NSIACIVO00003303", depart="2027-03-01"),
                                                 police_trouvee(2454650, "NSIACIVO00003300")], echange=5)
        certificat = passerelle.ReponseNsia(data={"attachments": [{"content_url": "https://lien/c.pdf"}]}, echange=6)
        with mock.patch("nsia.voyage.passerelle.appeler", return_value=recherche) as appel, \
                mock.patch("nsia.voyage.passerelle.lire", return_value=certificat):
            voyage.emettre(77, cotation=cotation)
        self.assertEqual([c.args[2] for c in appel.call_args_list], ["/voyage/polices/recherche"])  # aucune souscription
        self.assertIs(appel.call_args.kwargs["ecriture"], False)
        etat = cotation.choix["emission"]
        self.assertEqual((etat["policy_id"], etat["policy_number"], etat["certificats"]),
                         ("2454650", "NSIACIVO00003300", ["https://lien/c.pdf"]))
        self.assertNotIn("etat", etat)
        noter.assert_called_with(77, "NSIACIVO00003300")

    def test_police_absente_chez_nsia_la_souscription_repart(self, noter, _corps, _):
        cotation = cotation_voyage(dict(self.A_VERIFIER))
        reponses = [passerelle.ReponseNsia(data=[], echange=5),
                    passerelle.ReponseNsia(data={"policy_id": 2454660, "policy_number": "NSIACIVO00003310"}, echange=6)]
        certificat = passerelle.ReponseNsia(data={"attachments": [{"content_url": "https://lien/c.pdf"}]}, echange=7)
        with mock.patch("nsia.voyage.passerelle.appeler", side_effect=reponses) as appel, \
                mock.patch("nsia.voyage.passerelle.lire", return_value=certificat), \
                mock.patch("nsia.voyage.expiree", return_value=False):
            voyage.emettre(77, cotation=cotation)
        self.assertEqual([c.args[2] for c in appel.call_args_list], ["/voyage/polices/recherche", "/voyage/souscription"])
        self.assertEqual(cotation.choix["emission"]["policy_number"], "NSIACIVO00003310")

    def test_plusieurs_polices_chez_nsia_doublons_signales(self, noter, _corps, _):
        cotation = cotation_voyage(dict(self.A_VERIFIER))
        recherche = passerelle.ReponseNsia(data=[police_trouvee(2454651, "NSIACIVO00003301", cree="2026-12-26"),
                                                 police_trouvee(2454650, "NSIACIVO00003300", cree="2026-12-25")], echange=5)
        certificat = passerelle.ReponseNsia(data={"attachments": [{"content_url": "https://lien/c.pdf"}]}, echange=6)
        with mock.patch("nsia.voyage.passerelle.appeler", return_value=recherche), \
                mock.patch("nsia.voyage.passerelle.lire", return_value=certificat):
            voyage.emettre(77, cotation=cotation)
        etat = cotation.choix["emission"]
        self.assertEqual((etat["policy_number"], etat["etat"]), ("NSIACIVO00003300", emission.A_SIGNALER))
        self.assertIn("NSIACIVO00003301 en trop", etat["message"])

    def test_recherche_impossible_rien_n_est_renvoye(self, noter, _corps, _):
        cotation = cotation_voyage(dict(self.A_VERIFIER))
        with mock.patch("nsia.voyage.passerelle.appeler", side_effect=passerelle.NsiaIndisponible("NSIA injoignable")) as appel:
            with self.assertRaises(passerelle.NsiaIndisponible):
                voyage.emettre(77, cotation=cotation)
        self.assertEqual([c.args[2] for c in appel.call_args_list], ["/voyage/polices/recherche"])
        self.assertEqual(cotation.choix["emission"]["etat"], emission.A_VERIFIER)

    def test_souscription_sans_reponse_sure(self, noter, _corps, _):
        cotation = cotation_voyage()
        with mock.patch("nsia.voyage.passerelle.appeler",
                        side_effect=passerelle.NsiaIndisponible("La connexion avec NSIA a été coupée avant sa réponse.",
                                                                incertaine=True)), \
                mock.patch("nsia.voyage.expiree", return_value=False):
            with self.assertRaises(passerelle.NsiaIndisponible):
                voyage.emettre(77, cotation=cotation)
        self.assertEqual(cotation.choix["emission"]["etat"], emission.A_VERIFIER)

    def test_numero_et_certificat_relus_plus_tard(self, noter, _corps, _):
        cotation = cotation_voyage()
        with mock.patch("nsia.voyage.passerelle.appeler",
                        return_value=passerelle.ReponseNsia(data={"policy_id": 2454660}, echange=6)), \
                mock.patch("nsia.voyage.passerelle.lire", side_effect=passerelle.NsiaIndisponible("NSIA injoignable")), \
                mock.patch("nsia.voyage.expiree", return_value=False):
            voyage.emettre(77, cotation=cotation)
        etat = cotation.choix["emission"]
        self.assertEqual((etat["policy_id"], etat["etat"]), ("2454660", emission.A_COMPLETER))
        self.assertIn("son numéro et son certificat à relire", etat["message"])
        # Prochain essai depuis la fiche : seulement relus, jamais souscrits de nouveau
        lectures = [passerelle.ReponseNsia(data={"policy_number": "NSIACIVO00003310"}, echange=7),
                    passerelle.ReponseNsia(data={"attachments": [{"content_url": "https://lien/c.pdf"}]}, echange=8)]
        with mock.patch("nsia.voyage.passerelle.appeler") as appel, mock.patch("nsia.voyage.passerelle.lire", side_effect=lectures):
            voyage.emettre(77, cotation=cotation)
        appel.assert_not_called()
        etat = cotation.choix["emission"]
        self.assertEqual(etat["policy_number"], "NSIACIVO00003310")
        self.assertNotIn("etat", etat)
        noter.assert_called_with(77, "NSIACIVO00003310")


class VueEmissionTests(SimpleTestCase):
    def test_police_a_verifier_code_lu_par_l_ecran(self):
        from . import views

        reponse = views._erreur_cotation(emission.EmissionAVerifier("Police NSIA à vérifier"))
        self.assertEqual((reponse.status_code, reponse.data["code"]), (409, "a_verifier"))


class EtatEmissionTests(SimpleTestCase):
    """Fiche d'un devis Auto : données d'émission NSIA montrées avant la confirmation, seulement si l'émission est ouverte."""

    def test_emission_fermee_formulaires_non_relus(self):
        with mock.patch("nsia.emission.cotation_du_devis", return_value=cotation_auto()), \
                mock.patch("nsia.emission.ouverte", return_value=False), \
                mock.patch("nsia.emission.champs_auto") as champs:
            etat = emission.etat(55)
        champs.assert_not_called()
        self.assertFalse(etat["ouverte"])
        self.assertNotIn("manques", etat)

    def test_emission_ouverte_manques_rendus(self):
        with mock.patch("nsia.emission.cotation_du_devis", return_value=cotation_auto()), \
                mock.patch("nsia.emission.ouverte", return_value=True), \
                mock.patch("nsia.emission.champs_auto", return_value={"client": [], "risques": [], "manques": ["« Couleur »"]}):
            etat = emission.etat(55)
        self.assertEqual(etat["manques"], ["« Couleur »"])
