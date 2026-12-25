"""Passerelle NSIA, socle : classement des réponses, blocages, masquage du journal, référentiels, rapprochement des listes et
droits des routes. Aucun appel réel à NSIA (session simulée) et aucune base : le journal est intercepté."""

from datetime import date
from unittest import mock

import requests
from django.test import SimpleTestCase, override_settings

from autorisations.garde import INTERDIT, REGLES, _regle

from . import correspondances, passerelle, referentiels
from .models import EchangeNsia

OUVERTE = {"NSIA_ACTIF": "1", "NSIA_ENVIRONNEMENT": "recette", "NSIA_URL": "https://passerelle.exemple/",
           "NSIA_IDENTIFIANT": "compte-essai", "NSIA_MOT_DE_PASSE": "secret-essai", "NSIA_ECRITURES": "0",
           "NSIA_DOMAINES": "passerelle.exemple"}
ROUTE_LECTURE = "/api/produit/getProduits"


class FausseReponse:
    def __init__(self, statut=200, contenu=None, entetes=None, texte=False):
        self.status_code = statut
        self._contenu = contenu
        self.headers = entetes or {"X-Trace-Id": "trace-1"}
        self._texte = texte

    def json(self):
        if self._texte:
            raise ValueError("pas du JSON")
        return self._contenu


def enveloppe(data, erreur=False, http=200, message="get.info"):
    return {"hasError": erreur, "httpCode": http, "statutCode": http, "statutMessage": message, "requestId": "REQ-1",
            "timestamp": "2026-12-24T10:00:00", "data": data}


class Session:
    def __init__(self, reponse=None, exception=None):
        self.reponse = reponse
        self.exception = exception
        self.appels = []

    def request(self, methode, url, **options):
        self.appels.append((methode, url, options))
        if self.exception:
            raise self.exception
        return self.reponse


@override_settings(**OUVERTE)
@mock.patch("nsia.passerelle._journaliser", return_value=7)
@mock.patch("nsia.passerelle.connection", mock.Mock(in_atomic_block=False))
class AppelTests(SimpleTestCase):
    def test_succes_rend_data_et_envoie_les_entetes(self, journal):
        session = Session(FausseReponse(contenu=enveloppe([{"code": "CIAUTO"}])))
        reponse = passerelle.lire("produit.produits", "/api/produit/getProduits", session=session)
        self.assertEqual(reponse.data, [{"code": "CIAUTO"}])
        self.assertEqual(reponse.trace, "trace-1")
        self.assertEqual(reponse.echange, 7)
        methode, url, options = session.appels[0]
        self.assertEqual((methode, url), ("GET", "https://passerelle.exemple/api/produit/getProduits"))
        self.assertEqual(options["headers"]["filiale"], "CI")
        self.assertEqual(options["headers"]["langue"], "fr")
        self.assertTrue(options["headers"]["requestId"].startswith("LEPHARE-"))
        self.assertEqual(options["auth"], ("compte-essai", "secret-essai"))
        valeurs = journal.call_args.kwargs
        self.assertEqual(valeurs["resultat"], EchangeNsia.SUCCES)
        self.assertNotIn("secret-essai", repr(valeurs))

    @override_settings(NSIA_ACTIF="0")
    def test_passerelle_fermee_rien_n_est_envoye(self, journal):
        session = Session(FausseReponse(contenu=enveloppe([])))
        with self.assertRaises(passerelle.NsiaBloque) as erreur:
            passerelle.lire("produit.produits", "/api/produit/getProduits", session=session)
        self.assertEqual(session.appels, [])
        self.assertTrue(erreur.exception.indisponible)
        self.assertEqual(journal.call_args.kwargs["resultat"], EchangeNsia.BLOQUE)

    @override_settings(NSIA_MOT_DE_PASSE="")
    def test_reglage_incomplet_nomme_ce_qui_manque_sans_valeur(self, journal):
        with self.assertRaises(passerelle.NsiaBloque) as erreur:
            passerelle.lire("produit.produits", "/api/produit/getProduits", session=Session())
        self.assertIn("le mot de passe", erreur.exception.message)
        self.assertNotIn("compte-essai", erreur.exception.message)

    def test_ecriture_refusee_sans_reglage(self, journal):
        session = Session(FausseReponse(contenu=enveloppe({})))
        with self.assertRaises(passerelle.NsiaBloque):
            passerelle.appeler("produit.cotation", "POST", "/api/produit/cotation", corps={"police": ""}, session=session)
        self.assertEqual(session.appels, [])

    @override_settings(NSIA_ECRITURES="1")
    def test_ecriture_permise_par_reglage_et_corps_masque(self, journal):
        session = Session(FausseReponse(contenu=enveloppe({"police": "P1"})))
        corps = {"client": {"nom": "ESSAI", "documents": [{"fichier": "data:application/pdf;base64," + "A" * 500}]},
                 "motDePasse": "x"}
        passerelle.appeler("produit.cotation", "POST", "/api/produit/cotation", corps=corps, session=session)
        envoi = journal.call_args.kwargs["envoi"]
        self.assertEqual(envoi["motDePasse"], "***")
        self.assertTrue(envoi["client"]["documents"][0]["fichier"].startswith("[fichier joint"))
        self.assertEqual(session.appels[0][2]["json"], corps)  # NSIA reçoit le corps entier

    @override_settings(NSIA_ECRITURES="1")
    def test_route_non_permise_jamais_envoyee(self, journal):
        # Annulation d'une commande de QR codes : un GET chez NSIA, qui pourtant modifie des données
        session = Session(FausseReponse(contenu=enveloppe({})))
        with self.assertRaises(passerelle.NsiaBloque) as erreur:
            passerelle.lire("commandes.annulation", "/commandes/cancel/REF-1", session=session)
        self.assertEqual(session.appels, [])
        self.assertIn("non permise", erreur.exception.message)
        self.assertEqual(journal.call_args.kwargs["resultat"], EchangeNsia.BLOQUE)

    def test_nature_de_la_route_prime_sur_l_appelant(self, journal):
        # La cotation crée un devis chez NSIA : écriture, même si l'appel la dit lecture
        session = Session(FausseReponse(contenu=enveloppe({"police": "P1"})))
        with self.assertRaises(passerelle.NsiaBloque):
            passerelle.appeler("produit.cotation", "POST", "/api/produit/cotation", corps={}, ecriture=False, session=session)
        self.assertEqual(session.appels, [])
        self.assertTrue(journal.call_args.kwargs["ecriture"])

    def test_routes_permises_et_leur_nature(self, journal):
        self.assertEqual({route for route, ecriture in passerelle.ROUTES_PERMISES.items() if ecriture},
                         {"/api/produit/cotation", "/api/produit/contrat", "/voyage/devis", "/voyage/souscription"})
        self.assertEqual(passerelle.EMISSIONS, {"/api/produit/contrat", "/voyage/souscription"})
        self.assertEqual(passerelle.route_permise("/voyage/polices/P-12/certificat"), "/voyage/polices/{id}/certificat")
        self.assertEqual(passerelle.route_permise("/voyage/polices/P-12"), "/voyage/polices/{id}")
        for refusee in ("/voyage/polices/P-12/annulation", "/voyage/polices/a/b", "/voyage/polices/../x", "/voyage/polices/"):
            self.assertIsNone(passerelle.route_permise(refusee), refusee)

    def test_acces_refuses(self, journal):
        with self.assertRaises(passerelle.NsiaAcces):
            passerelle.lire("x", ROUTE_LECTURE, session=Session(FausseReponse(statut=401, contenu={"message": "Unauthorized"})))

    def test_delai_depasse(self, journal):
        with self.assertRaises(passerelle.NsiaIndisponible) as erreur:
            passerelle.lire("x", ROUTE_LECTURE, session=Session(exception=requests.Timeout()))
        self.assertIn("délai", erreur.exception.message)

    def test_reseau(self, journal):
        with self.assertRaises(passerelle.NsiaIndisponible):
            passerelle.lire("x", ROUTE_LECTURE, session=Session(exception=requests.ConnectionError()))

    def test_erreur_serveur_et_page_html(self, journal):
        with self.assertRaises(passerelle.NsiaIndisponible):
            passerelle.lire("x", ROUTE_LECTURE, session=Session(FausseReponse(statut=502, contenu=None, texte=True)))
        with self.assertRaises(passerelle.NsiaIndisponible):
            passerelle.lire("x", ROUTE_LECTURE, session=Session(FausseReponse(statut=200, texte=True)))

    def test_partenaire_en_panne_derriere_la_passerelle(self, journal):
        reponse = FausseReponse(statut=200, contenu=enveloppe(None, erreur=True, http=503, message="Evolutics indisponible"))
        with self.assertRaises(passerelle.NsiaIndisponible) as erreur:
            passerelle.lire("x", ROUTE_LECTURE, session=Session(reponse))
        self.assertIn("Evolutics indisponible", erreur.exception.message)

    def test_refus_metier_rend_le_message_de_nsia(self, journal):
        reponse = FausseReponse(statut=400, contenu=enveloppe([{"champ": "numeroChassis", "message": "17 caractères"}],
                                                             erreur=True, http=400, message="Données invalides"))
        with self.assertRaises(passerelle.NsiaRefus) as erreur:
            passerelle.lire("x", ROUTE_LECTURE, session=Session(reponse))
        self.assertFalse(erreur.exception.indisponible)
        self.assertIn("Données invalides", erreur.exception.message)
        self.assertIn("numeroChassis", erreur.exception.message)

    def test_refus_du_partenaire_voyage_hors_enveloppe(self, journal):
        """Cover-Edge (POST /voyage/devis) répond en 422 sans l'enveloppe NSIA, le motif dans « errors » (recette du
        2026-12-25) : motif repris, raison et requête notées, mot de passe éventuel masqué."""
        contenu = {"message": "Validation Voyage [CI] échouée", "errors": {
            "error": "error.quoting.invalid.not.found", "error_reason": "error_destination_not_covered",
            "error_description": "Destination 'SCHENGEN' is not covered by category 'ETUDIANT'.",
            "context": {"category": "ETUDIANT", "destination": "SCHENGEN"}, "request_id": "REQ-VOY-1", "password": "fuite"}}
        with self.assertRaises(passerelle.NsiaRefus) as erreur:
            passerelle.lire("x", ROUTE_LECTURE, session=Session(FausseReponse(statut=422, contenu=contenu)))
        self.assertEqual(erreur.exception.message, "Validation Voyage [CI] échouée. Motif donné par NSIA : "
                                                   "Destination 'SCHENGEN' is not covered by category 'ETUDIANT'.")
        self.assertEqual(erreur.exception.code, "error_destination_not_covered")
        self.assertEqual(erreur.exception.details["error_reason"], "error_destination_not_covered")
        self.assertEqual(erreur.exception.details["password"], "***")
        self.assertEqual(journal.call_args.kwargs["requete_nsia"], "REQ-VOY-1")

    def test_refus_par_champ_de_la_passerelle_en_clair(self, journal):
        """Recette du 2026-12-25 : statutMessage « cotation.invalide » et erreurs [{champ, message}]."""
        reponse = FausseReponse(statut=400, contenu=enveloppe(
            [{"champ": "risques[0].fichiers.pieceIdentite", "message": "Pièce d'identité requise"},
             {"champ": "risques[0].champs.carteGriseRecto", "message": "carteGriseRecto : champ inconnu pour cette catégorie"}],
            erreur=True, http=400, message="cotation.invalide"))
        with self.assertRaises(passerelle.NsiaRefus) as erreur:
            passerelle.lire("x", ROUTE_LECTURE, session=Session(reponse))
        self.assertEqual(erreur.exception.message, "NSIA refuse les données envoyées : pieceIdentite : Pièce d'identité "
                                                   "requise ; carteGriseRecto : champ inconnu pour cette catégorie")

    def test_refus_sans_motif_du_systeme_de_nsia(self, journal):
        """Recette du 2026-12-25 : EVO répond par l'erreur par défaut de son serveur, sans motif ni enveloppe."""
        contenu = {"timestamp": "2026-12-25T10:26:15.148+00:00", "status": 400, "error": "Bad Request",
                   "path": "/iard/v1/api/produit/generationCotation"}
        with self.assertRaises(passerelle.NsiaIndisponible) as erreur:  # rien à corriger : traité comme une panne
            passerelle.lire("x", ROUTE_LECTURE, session=Session(FausseReponse(statut=400, contenu=contenu)))
        self.assertEqual(erreur.exception.message, "Le système de NSIA a refusé la demande sans en donner le motif "
                                                   "(code HTTP 400) : refus à signaler à NSIA.")
        self.assertNotIn("iard", erreur.exception.message)
        self.assertTrue(erreur.exception.indisponible)

    def test_refus_par_champ_hors_enveloppe(self, journal):
        contenu = {"message": "The given data was invalid.", "errors": {"policy_holder.passport_number": ["Le passeport est requis."], "token": ["jeton-fuite"],
                                                                        "email": ["Adresse e-mail invalide."]}}
        with self.assertRaises(passerelle.NsiaRefus) as erreur:
            passerelle.lire("x", ROUTE_LECTURE, session=Session(FausseReponse(statut=422, contenu=contenu)))
        self.assertEqual(erreur.exception.message, "The given data was invalid. Motif donné par NSIA : numéro de passeport "
                                                   "du souscripteur : Le passeport est requis. ; e-mail : Adresse e-mail invalide.")


class CertificatsTests(SimpleTestCase):
    def test_racine_nsia_ajoutee_aux_autorites_habituelles(self):
        contexte = passerelle._AdaptateurNsia()._contexte()
        sujets = [dict(x[0] for x in c["subject"]).get("commonName") for c in contexte.get_ca_certs()]
        self.assertIn("SSL.com TLS RSA Root CA 2022", sujets)
        self.assertGreater(len(sujets), 100)  # autorités de certifi gardées
        self.assertEqual(contexte.verify_mode, passerelle.ssl.CERT_REQUIRED)
        self.assertTrue(contexte.check_hostname)


class MasquageTests(SimpleTestCase):
    def test_reponse_longue_gardee_en_apercu(self):
        longue = [{"code": f"M{i}", "libelle": "MARQUE " * 20} for i in range(2000)]
        garde = passerelle._pour_journal(longue)
        self.assertTrue(garde["tronque"])
        self.assertEqual(garde["elements"], 2000)

    def test_parametres_secrets_masques_dans_la_route(self):
        self.assertEqual(passerelle._route("/x", {"token": "abc", "produit": "CIAUTO"}), "/x?token=***&produit=CIAUTO")


FORMULAIRE = {
    "typesClient": [{"code": "PARTICULIER", "documents": [{"code": "uuid-cni", "libelle": "CNI"}]}],
    "client": [
        {"champ": "genre", "options": [{"code": "M.", "libelle": "MONSIEUR", "parent": ""}]},
        {"champ": "nom", "options": []},
        {"champ": "ville", "options": [{"code": "ABIDJAN", "libelle": "ABIDJAN", "parent": ""}]},
    ],
    "risque": [
        {"variable": "genre", "options": [{"code": "GV04", "libelle": "VOITURE"}]},
        {"variable": "modele", "options": [{"code": "PEUGEOT-106", "libelle": "106", "parent": "PEUGEOT"}]},
        {"variable": "immatriculation", "options": []},
    ],
}


class ReferentielsTests(SimpleTestCase):
    def test_champs_a_liste_distingue_civilite_et_genre_du_vehicule(self):
        noms = dict(referentiels._champs(FORMULAIRE))
        self.assertEqual(set(noms), {"client.document", "client.genre", "client.ville", "risque.genre", "risque.modele"})
        self.assertEqual(noms["client.genre"][0]["code"], "M.")
        self.assertEqual(noms["risque.genre"][0]["code"], "GV04")
        self.assertEqual(noms["client.document"][0]["parent"], "PARTICULIER")

    def test_empreinte_stable(self):
        self.assertEqual(referentiels._empreinte({"a": 1, "b": [1, 2]}), referentiels._empreinte({"b": [1, 2], "a": 1}))


class RapprochementTests(SimpleTestCase):
    OPTIONS = [
        {"code": "C30", "libelle": "AMBULANCE"},
        {"code": "C7", "libelle": "V\ufffdHICULE SP\ufffdCIAL"},
        {"code": "TOYOTA", "libelle": "TOYOTA"},
        {"code": "M.", "libelle": "MONSIEUR"},
        {"code": "ABC1", "libelle": "BERLINE"},
        {"code": "ABC2", "libelle": "Berline"},
    ]

    def test_normalisation(self):
        self.assertEqual(correspondances.normaliser("  Véhicule-spécial "), "VEHICULE SPECIAL")
        self.assertEqual(correspondances.normaliser("V\ufffdHICULE"), "V?HICULE")

    def test_accent_perdu_chez_nsia(self):
        trouves = correspondances.candidats("Véhicule spécial", "", self.OPTIONS)
        self.assertEqual([o["code"] for o in trouves], ["C7"])

    def test_code_oreole_compare_au_code_nsia(self):
        self.assertEqual([o["code"] for o in correspondances.candidats("Toyota", "", self.OPTIONS)], ["TOYOTA"])
        self.assertEqual([o["code"] for o in correspondances.candidats("Monsieur", "M.", self.OPTIONS)], ["M."])

    def test_ambiguite_et_absence(self):
        self.assertEqual(len(correspondances.candidats("berline", "", self.OPTIONS)), 2)
        self.assertEqual(correspondances.candidats("Corbillard", "", self.OPTIONS), [])

    def test_joker_de_longueur_differente_ne_correspond_pas(self):
        self.assertFalse(correspondances._egal("V?HICULE", "VEHICULES"))


class DroitsTests(SimpleTestCase):
    def droit(self, methode, chemin):
        regle, _ = _regle(REGLES, methode, chemin)
        return regle.droit if regle else None

    def test_routes_de_la_passerelle(self):
        self.assertEqual(self.droit("GET", "nsia/etat/"), "nsia.view")
        self.assertEqual(self.droit("GET", "nsia/echanges/12/"), "nsia.view")
        self.assertEqual(self.droit("GET", "nsia/correspondances/marque/"), "nsia.view")
        self.assertEqual(self.droit("POST", "nsia/etat/tester/"), "nsia.manage")
        self.assertEqual(self.droit("POST", "nsia/referentiels/actualiser/"), "nsia.manage")
        self.assertEqual(self.droit("PUT", "nsia/correspondances/marque/"), "nsia.manage")
        self.assertEqual(self.droit("POST", "nsia/correspondances/marque/proposer/"), "nsia.manage")

    def test_journal_sans_ecriture(self):
        self.assertEqual(self.droit("DELETE", "nsia/echanges/12/"), INTERDIT)
        self.assertEqual(self.droit("PUT", "nsia/echanges/12/"), INTERDIT)


class AccesEcranTests(SimpleTestCase):
    """Accès saisis à l'écran (lephare_nsia_reglage) : chiffrés, prioritaires sur .env, jamais renvoyés."""

    def test_mot_de_passe_chiffre_et_relu(self):
        from .secret import chiffrer, dechiffrer

        jeton = chiffrer("secret-essai")
        self.assertNotIn("secret-essai", jeton)
        self.assertEqual(dechiffrer(jeton), "secret-essai")
        self.assertIsNone(dechiffrer("illisible"))
        self.assertEqual(chiffrer(""), "")

    @override_settings(**OUVERTE)
    def test_reglage_de_l_ecran_prioritaire_sur_env(self):
        from types import SimpleNamespace

        from .config import ECRAN, configuration
        from .secret import chiffrer

        ligne = SimpleNamespace(actif=True, environnement="production", url="https://autre.exemple/", identifiant="compte-ecran",
                                mot_de_passe_chiffre=chiffrer("mdp-ecran"), ecritures=False, intermediaire="INT-1")
        with mock.patch("nsia.config.reglage_enregistre", return_value=ligne):
            cfg = configuration()
        self.assertEqual((cfg.source, cfg.environnement, cfg.url), (ECRAN, "production", "https://autre.exemple"))
        self.assertEqual((cfg.identifiant, cfg.mot_de_passe), ("compte-ecran", "mdp-ecran"))
        self.assertNotIn("mdp-ecran", repr(cfg.publique()))
        self.assertNotIn("compte-ecran", repr(cfg.publique()))

    @override_settings(**OUVERTE)
    def test_sans_reglage_a_l_ecran_env_s_applique(self):
        from .config import FICHIER, configuration

        with mock.patch("nsia.config.reglage_enregistre", return_value=None):
            cfg = configuration()
        self.assertEqual((cfg.source, cfg.identifiant), (FICHIER, "compte-essai"))

    def test_mot_de_passe_illisible_signale(self):
        from types import SimpleNamespace

        from .config import configuration

        ligne = SimpleNamespace(actif=True, environnement="recette", url="https://x.exemple", identifiant="a",
                                mot_de_passe_chiffre="illisible", ecritures=False, intermediaire="")
        with mock.patch("nsia.config.reglage_enregistre", return_value=ligne):
            cfg = configuration()
        self.assertFalse(cfg.configuree)
        self.assertIn("à ressaisir", " ".join(cfg.manques()))

    @override_settings(NSIA_DOMAINES="passerelle.exemple")
    def test_adresse_https_seulement(self):
        from .views import _adresse

        self.assertEqual(_adresse(" https://passerelle.exemple/ "), "https://passerelle.exemple")
        self.assertEqual(_adresse(""), "")
        for mauvaise in ("http://passerelle.exemple", "passerelle.exemple", "https://passerelle.exemple/?cle=1", "https://",
                         "https://pirate.exemple", "https://passerelle.exemple.pirate.ci", "https://x:y@passerelle.exemple",
                         "https://127.0.0.1", "https://passerelle.exemple#a"):
            with self.assertRaises(ValueError):
                _adresse(mauvaise)

    def test_acces_reserves_a_qui_regle_la_passerelle(self):
        regle, _ = _regle(REGLES, "GET", "nsia/reglage/")
        self.assertEqual(regle.droit, "nsia.manage")
        regle, _ = _regle(REGLES, "PUT", "nsia/reglage/")
        self.assertEqual(regle.droit, "nsia.manage")


class DestinationTests(SimpleTestCase):
    """Les accès ne partent que vers NSIA : domaines autorisés, aucune redirection suivie, mot de passe lié à l'adresse."""

    def test_domaines_par_defaut(self):
        from .config import hote_autorise

        self.assertTrue(hote_autorise("https://apitest.nsiaholdingassurances.com"))
        self.assertTrue(hote_autorise("https://nsiaholdingassurances.com:443/x"))
        for adresse in ("https://nsiaholdingassurances.com.pirate.ci", "https://faux-nsiaholdingassurances.com",
                        "http://apitest.nsiaholdingassurances.com", "https://a:b@apitest.nsiaholdingassurances.com",
                        "https://apitest.nsiaholdingassurances.com:99999", "",
                        # Lues autrement par l'analyseur qui envoie la requête (revue de sécurité du 2026-12-25)
                        "https://pirate.exemple\\.nsiaholdingassurances.com/api",
                        "https://pirate.exemple\\@apitest.nsiaholdingassurances.com/",
                        "https://apitest.nsiaholdingassurances.com\t/", "https://apitest.nsiaholdingassurances.com /x",
                        "https://pirate%2eexemple.nsiaholdingassurances.com", "https://[::1].nsiaholdingassurances.com"):
            self.assertFalse(hote_autorise(adresse), adresse)
        self.assertTrue(hote_autorise("https://APITEST.nsiaholdingassurances.com./v1"))

    @override_settings(**dict(OUVERTE, NSIA_URL="https://pirate.exemple"))
    @mock.patch("nsia.passerelle._journaliser", return_value=1)
    @mock.patch("nsia.passerelle.connection", mock.Mock(in_atomic_block=False))
    def test_aucun_appel_hors_domaine(self, journal):
        session = Session(FausseReponse(contenu=enveloppe([])))
        with self.assertRaises(passerelle.NsiaBloque):
            passerelle.lire("x", ROUTE_LECTURE, session=session)
        self.assertEqual(session.appels, [])

    @override_settings(**OUVERTE)
    @mock.patch("nsia.passerelle._journaliser", return_value=1)
    @mock.patch("nsia.passerelle.connection", mock.Mock(in_atomic_block=False))
    def test_redirection_jamais_suivie(self, journal):
        session = Session(FausseReponse(statut=302, contenu=None, texte=True, entetes={"Location": "https://pirate.exemple"}))
        with self.assertRaises(passerelle.NsiaIndisponible) as erreur:
            passerelle.lire("x", ROUTE_LECTURE, session=session)
        self.assertIs(session.appels[0][2]["allow_redirects"], False)
        self.assertIn("redirection", erreur.exception.message)

    def test_mot_de_passe_a_ressaisir_si_la_destination_change(self):
        from .views import ressaisie_exigee

        avant = {"url": "https://a.exemple", "identifiant": "compte", "mot_de_passe_enregistre": True}
        self.assertTrue(ressaisie_exigee(avant, "https://b.exemple", "compte", "", False))
        self.assertTrue(ressaisie_exigee(avant, "https://a.exemple", "autre", "", False))
        self.assertFalse(ressaisie_exigee(avant, "https://b.exemple", "compte", "nouveau", False))
        self.assertFalse(ressaisie_exigee(avant, "https://a.exemple", "compte", "", False))
        self.assertFalse(ressaisie_exigee(avant, "https://b.exemple", "compte", "", True))
        self.assertFalse(ressaisie_exigee(dict(avant, mot_de_passe_enregistre=False), "https://b.exemple", "compte", "", False))


class CodeIntermediaireTests(SimpleTestCase):
    """Le mot de passe saisi dans le champ du code intermédiaire n'est jamais repris comme code."""

    @override_settings(**dict(OUVERTE, NSIA_INTERMEDIAIRE="secret-essai"))
    @mock.patch("nsia.config.reglage_enregistre", return_value=None)
    def test_mot_de_passe_en_code_ignore(self, _):
        from .config import configuration

        cfg = configuration()
        self.assertEqual(cfg.intermediaire, "")
        self.assertTrue(cfg.intermediaire_invalide)
        self.assertFalse(cfg.publique()["intermediaire_renseigne"])

    @override_settings(**dict(OUVERTE, NSIA_INTERMEDIAIRE="CODE-01"))
    @mock.patch("nsia.config.reglage_enregistre", return_value=None)
    def test_vrai_code_garde(self, _):
        from .config import configuration

        cfg = configuration()
        self.assertEqual(cfg.intermediaire, "CODE-01")
        self.assertFalse(cfg.intermediaire_invalide)


# ------------------------------------------------------------------ cotation Auto (nsia/auto.py)
FORMULAIRE_201 = {
    "client": [
        {"champ": "genre", "obligatoire": True, "options": [{"code": "M.", "libelle": "MONSIEUR"}, {"code": "Mme", "libelle": "MADAME"}]},
        {"champ": "nom", "obligatoire": True}, {"champ": "prenoms", "obligatoire": True}, {"champ": "mobile", "obligatoire": True},
    ],
    "risque": [
        {"variable": "immatriculation", "obligatoire": True, "type": "text"},
        {"variable": "genre", "obligatoire": True, "type": "select", "options": [{"code": "GV04", "libelle": "VOITURE"}]},
        {"variable": "energie", "obligatoire": True, "type": "select",
         "options": [{"code": "DIESEL", "libelle": "DIESEL"}, {"code": "ESSENCE", "libelle": "ESSENCE"}]},
        {"variable": "puissance", "obligatoire": True, "type": "number"},
        {"variable": "nombrePlace", "obligatoire": True, "type": "number"},
        {"variable": "valeurNeuf", "obligatoire": True, "type": "amount", "valeurDefaut": "0"},
        {"variable": "valeurDeclaree", "obligatoire": True, "type": "amount", "valeurDefaut": "0"},
        {"variable": "dateCirculation", "obligatoire": True, "type": "date"},
        {"variable": "marque", "obligatoire": True, "type": "select",
         "options": [{"code": "TOYOTA", "libelle": "TOYOTA"}, {"code": "PEUGEOT", "libelle": "PEUGEOT"}]},
        {"variable": "modele", "obligatoire": True, "type": "select", "champParent": "marque",
         "options": [{"code": "TOYOTA-COROLLA", "libelle": "COROLLA", "parent": "TOYOTA"},
                     {"code": "PEUGEOT-208", "libelle": "208", "parent": "PEUGEOT"}]},
        {"variable": "remorque", "obligatoire": True, "type": "select", "valeurDefaut": "NON"},
        {"variable": "Assistance", "obligatoire": False, "type": "select", "valeurDefaut": "ESSENTIEL",
         "options": [{"code": "1", "libelle": "ESSENTIEL"}, {"code": "5", "libelle": "NEANT"}]},
        {"variable": "Valeuraccessoires", "obligatoire": True, "type": "amount"},
    ],
}
OFFRES_201 = [
    {"code": "o-tiers", "libelle": "TIERS COMPLET", "combinaisonGarantie": False,
     "garanties": [{"code": "RC", "obligatoire": True}, {"code": "SR", "obligatoire": False}]},
    {"code": "o-libre", "libelle": "COMBINAISON LIBRE", "combinaisonGarantie": True,
     "garanties": [{"code": "RC", "obligatoire": True}, {"code": "RM", "obligatoire": True}, {"code": "CB", "obligatoire": False},
                   {"code": "IN", "obligatoire": False}]},
]
CLIENT = {"nom": "SANGARE", "prenoms": "KASSOUM", "mobile": "+225 07 00 00 00 00", "idqualite": 1, "qualite": "Monsieur",
          "code_qualite": "001", "morale": False}
REPONSE_COTATION = {"police": "CI-ESSAI-1", "avenant": "CI-ESSAI-1-0", "client": "CIPP-1", "dateEffet": "2026-12-26",
                    "dateExpiration": "2027-12-25", "primeNette": 340615, "accessoiresCompagnie": 0, "accessoiresCourtier": 0,
                    "taxes": 49389, "fga": 1468, "primeTtc": 392472, "messages": [],
                    "risques": [{"identifiant": "risque-1", "garanties": ["RC", "SR"], "primeNette": 340615}]}
LIBELLES = {"stdgenrevehicule": ("Véhicule Particulier (Tourisme)", "VP"), "stdenergie": ("Essence", "ESS"),
            "stdmarque": ("TOYOTA", "")}


def donnees_devis(**autres):
    donnees = {
        "categorie": "201", "idclient": 7, "offre": "o-tiers", "choix": {"modele": "TOYOTA-COROLLA"},
        "vehicule": {"immatriculation": "9999zz01", "idgenre": 1, "idenergie": 1, "idmarque": 3, "puissance": 7,
                     "nombrePlace": 5, "valeurNeuf": 15000000, "valeurDeclaree": 9000000, "valeurAccessoires": 0,
                     "dateCirculation": "2020-05-01", "remorque": False},
        "periode": {"dateEffet": "2026-12-26", "dateExpiration": "2027-12-25", "dureeId": 4},
    }
    donnees.update(autres)
    return donnees


@override_settings(**dict(OUVERTE, NSIA_ECRITURES="1"))
@mock.patch("nsia.config.reglage_enregistre", return_value=None)
@mock.patch("nsia.auto._formulaire_et_offres", return_value=(FORMULAIRE_201, OFFRES_201))
@mock.patch("nsia.auto._client_oreole", return_value=CLIENT)
@mock.patch("nsia.auto._libelle_table", side_effect=lambda table, *a, **k: LIBELLES.get(table, ("", "")))
@mock.patch("nsia.auto.correspondances.code_nsia", return_value=None)
@mock.patch("nsia.auto._aujourdhui", return_value=date(2026, 12, 24))
class CotationAutoTests(SimpleTestCase):
    def coter(self, donnees, precedente=None):
        enregistree = mock.Mock(pk=1, police="CI-ESSAI-1")
        with mock.patch("nsia.auto.passerelle.appeler", return_value=passerelle.ReponseNsia(data=REPONSE_COTATION, echange=9)) as appel, \
                mock.patch("nsia.auto.derniere", return_value=precedente), \
                mock.patch("nsia.auto._enregistrer", return_value=enregistree) as garde:
            from . import auto

            auto.coter(donnees)
        return appel, garde

    def test_corps_envoye_a_nsia(self, *_):
        appel, garde = self.coter(donnees_devis())
        args, options = appel.call_args
        self.assertEqual(args[:3], ("auto.cotation", "POST", "/api/produit/cotation"))
        self.assertTrue(options["ecriture"])
        corps = options["corps"]
        self.assertEqual(corps["police"], "")
        self.assertEqual(corps["client"]["genre"], "M.")
        self.assertEqual(corps["client"]["mobile"], "0700000000")
        self.assertEqual(corps["client"]["typeClient"], "PARTICULIER")
        champs = corps["risques"][0]["champs"]
        self.assertEqual((champs["genre"], champs["energie"], champs["marque"], champs["modele"]),
                         ("GV04", "ESSENCE", "TOYOTA", "TOYOTA-COROLLA"))
        self.assertEqual(champs["immatriculation"], "9999ZZ01")
        self.assertEqual(champs["Assistance"], "1")  # valeur par défaut donnée en libellé : son code
        self.assertEqual(champs["remorque"], "NON")
        self.assertEqual(corps["periode"], {"dateEffet": "2026-12-26", "dateExpiration": "2027-12-25", "duree": 12, "unite": "MOIS"})
        self.assertEqual(corps["risques"][0]["garanties"], [])
        defaults = garde.call_args.args[2]
        self.assertEqual(defaults["cedeao"], 1000)  # TTC - (PN + accessoires + taxes + FGA)
        self.assertEqual(defaults["identifiant_risque"], "risque-1")

    def test_meme_devis_nsia_au_recalcul(self, *_):
        precedente = mock.Mock(police="CI-ESSAI-1", identifiant_risque="risque-1", choix={})
        appel, _ = self.coter(donnees_devis(iddevis=55), precedente=precedente)
        corps = appel.call_args.kwargs["corps"]
        self.assertEqual(corps["police"], "CI-ESSAI-1")
        self.assertEqual(corps["risques"][0]["identifiant"], "risque-1")

    def test_combinaison_libre_garanties_obligatoires_comprises(self, *_):
        appel, _ = self.coter(donnees_devis(offre="o-libre", garanties=["IN", "XX"]))
        self.assertEqual(appel.call_args.kwargs["corps"]["risques"][0]["garanties"], ["RC", "RM", "IN"])

    def test_duree_libre_en_jours(self, *_):
        appel, _ = self.coter(donnees_devis(periode={"dateEffet": "2026-12-26", "dateExpiration": "2027-01-24", "dureeId": 5}))
        self.assertEqual(appel.call_args.kwargs["corps"]["periode"]["unite"], "JOUR")
        self.assertEqual(appel.call_args.kwargs["corps"]["periode"]["duree"], 30)

    def test_rien_envoye_si_donnees_incompletes(self, *_):
        from . import auto

        with mock.patch("nsia.auto.passerelle.appeler") as appel:
            donnees = donnees_devis(choix={})
            donnees["vehicule"]["immatriculation"] = ""
            with self.assertRaises(auto.ErreurCotation) as erreur:
                auto.coter(donnees)
        appel.assert_not_called()
        self.assertIn("IMMATRICULATION".lower(), erreur.exception.message.lower())
        self.assertIn("modele", erreur.exception.message.lower())

    def test_offre_inconnue(self, *_):
        from . import auto

        with self.assertRaises(auto.ErreurCotation):
            auto.coter(donnees_devis(offre="inconnue"))

    def test_date_effet_anterieure_au_jour_jamais_envoyee(self, *_):
        from . import auto

        with mock.patch("nsia.auto.passerelle.appeler") as appel, \
                mock.patch("nsia.auto._aujourdhui", return_value=date(2026, 12, 27)):
            with self.assertRaises(auto.ErreurCotation) as erreur:
                auto.coter(donnees_devis())
        appel.assert_not_called()
        self.assertEqual(erreur.exception.message, auto.DATE_EFFET_PASSEE)

    def test_date_effet_du_jour_acceptee(self, *_):
        with mock.patch("nsia.auto._aujourdhui", return_value=date(2026, 12, 26)):
            appel, _ = self.coter(donnees_devis())
        appel.assert_called_once()


def cotation_gardee(**autres):
    valeurs = {"pk": 3, "police": "CI-AUTRE", "identifiant_risque": "risque-autre", "iddevis": None, "idoperateur": 1,
               "produit": "CIAUTO", "choix": {}}
    valeurs.update(autres)
    return mock.Mock(**valeurs)


@override_settings(**dict(OUVERTE, NSIA_ECRITURES="1"))
@mock.patch("nsia.config.reglage_enregistre", return_value=None)
@mock.patch("nsia.auto._formulaire_et_offres", return_value=(FORMULAIRE_201, OFFRES_201))
@mock.patch("nsia.auto._client_oreole", return_value=CLIENT)
@mock.patch("nsia.auto._libelle_table", side_effect=lambda table, *a, **k: LIBELLES.get(table, ("", "")))
@mock.patch("nsia.auto.correspondances.code_nsia", return_value=None)
@mock.patch("nsia.auto._aujourdhui", return_value=date(2026, 12, 24))
class ProprieteCotationTests(SimpleTestCase):
    """Le numéro NSIA d'un autre devis ou d'un autre opérateur n'est jamais recalculé."""

    def coter(self, donnees, gardee, utilisateur):
        from . import auto

        with mock.patch("nsia.auto.passerelle.appeler", return_value=passerelle.ReponseNsia(data=REPONSE_COTATION, echange=9)) as appel, \
                mock.patch("nsia.auto.derniere", return_value=None), \
                mock.patch("nsia.auto.CotationNsia.objects.filter", return_value=mock.Mock(first=mock.Mock(return_value=gardee))), \
                mock.patch("nsia.auto._enregistrer", return_value=mock.Mock(pk=1)):
            try:
                auto.coter(donnees, utilisateur=utilisateur)
            except auto.ErreurCotation as erreur:
                return appel, erreur
        return appel, None

    def test_numero_d_un_autre_devis_refuse(self, *_):
        appel, erreur = self.coter(donnees_devis(iddevis=55, police="CI-AUTRE"), cotation_gardee(iddevis=99), mock.Mock(pk=1))
        self.assertIsNotNone(erreur)
        appel.assert_not_called()

    def test_numero_non_rattache_d_un_autre_operateur_refuse(self, *_):
        appel, erreur = self.coter(donnees_devis(police="CI-AUTRE"), cotation_gardee(idoperateur=2), mock.Mock(pk=1))
        self.assertIsNotNone(erreur)
        appel.assert_not_called()

    def test_numero_et_risque_repris_de_la_cotation_gardee(self, *_):
        appel, erreur = self.coter(donnees_devis(police="CI-AUTRE", identifiant_risque="force"), cotation_gardee(),
                                   mock.Mock(pk=1))
        self.assertIsNone(erreur)
        corps = appel.call_args.kwargs["corps"]
        self.assertEqual((corps["police"], corps["risques"][0]["identifiant"]), ("CI-AUTRE", "risque-autre"))

    def test_numero_inconnu_jamais_envoye(self, *_):
        appel, erreur = self.coter(donnees_devis(police="CI-INCONNU"), None, mock.Mock(pk=1))
        self.assertIsNone(erreur)
        self.assertEqual(appel.call_args.kwargs["corps"]["police"], "")


class EnregistrementCotationTests(SimpleTestCase):
    def test_auteur_garde_au_recalcul(self):
        from . import auto

        gardee = cotation_gardee(idoperateur=1, operateur="Premier")
        cfg = mock.Mock(environnement="recette")
        with mock.patch("nsia.auto.CotationNsia.objects.filter", return_value=mock.Mock(first=mock.Mock(return_value=gardee))):
            auto._enregistrer(cfg, "CI-AUTRE", {"prime_ttc": 10}, mock.Mock(pk=2, name="Second"))
        self.assertEqual((gardee.idoperateur, gardee.operateur, gardee.prime_ttc), (1, "Premier", 10))
        gardee.save.assert_called_once()

    def test_rattachement_par_un_autre_operateur_refuse(self):
        from . import auto

        gardee = cotation_gardee(idoperateur=1)
        with mock.patch("nsia.auto.CotationNsia.objects.filter", return_value=mock.Mock(first=mock.Mock(return_value=gardee))):
            with self.assertRaises(auto.ErreurCotation):
                auto.rattacher(3, 55, utilisateur=mock.Mock(pk=2))
            auto.rattacher(3, 55, utilisateur=mock.Mock(pk=1))
        self.assertEqual(gardee.iddevis, 55)
        gardee.save.assert_called_once_with(update_fields=["iddevis"])

    def test_bareme_oreole_garde_au_rattachement_et_ecart(self):
        from . import auto

        gardee = cotation_gardee(idoperateur=1, iddevis=55, choix={"champs": {"modele": "M"}, "garanties": []})
        with mock.patch("nsia.auto.CotationNsia.objects.filter", return_value=mock.Mock(first=mock.Mock(return_value=gardee))):
            auto.rattacher(3, 55, utilisateur=mock.Mock(pk=1), bareme_oreole="380 000")
        gardee.save.assert_called_once_with(update_fields=["choix"])
        self.assertEqual(gardee.choix, {"champs": {"modele": "M"}, "garanties": [], "bareme_oreole": 380000})

        vraie = auto.CotationNsia(environnement="recette", police="CI-1", prime_ttc=392472, choix=gardee.choix)
        vue = auto.vue(vraie)
        self.assertEqual((vue["bareme_oreole"], vue["ecart"]), (380000, 12472))

    def test_bareme_invalide_ignore(self):
        from . import auto

        gardee = cotation_gardee(idoperateur=1, iddevis=55, choix={})
        with mock.patch("nsia.auto.CotationNsia.objects.filter", return_value=mock.Mock(first=mock.Mock(return_value=gardee))):
            for valeur in (None, "", "abc", -5, 0):
                auto.rattacher(3, 55, utilisateur=mock.Mock(pk=1), bareme_oreole=valeur)
        gardee.save.assert_not_called()
        self.assertIsNone(auto.vue(auto.CotationNsia(environnement="recette", police="CI-1", prime_ttc=10))["ecart"])


class GardeLectureTests(SimpleTestCase):
    """Les lectures de la passerelle sont contrôlées par la garde centrale (branchée sur toutes les vues DRF, quelle
    que soit leur classe de permission) : sans le droit de la route, 403 et la vue ne s'exécute pas."""

    def lire(self, chemin, vue, **kwargs):
        from rest_framework.test import APIRequestFactory, force_authenticate

        requete = APIRequestFactory().get(chemin)
        force_authenticate(requete, user=mock.Mock(is_authenticated=True, is_admin=False, pk=5))
        return vue(requete, **kwargs)

    def test_journal_et_reglage_refuses_sans_droit(self):
        from rest_framework.views import APIView

        from . import views

        self.assertTrue(getattr(APIView, "_garde_lephare", False))
        with mock.patch("autorisations.garde.a_le_droit", return_value=False) as droit, \
                mock.patch("autorisations.garde.compte_expire", return_value=False), \
                mock.patch("autorisations.garde._droit", return_value=None), \
                mock.patch("autorisations.garde.apres_reponse"), \
                mock.patch.object(EchangeNsia, "objects") as echanges:
            self.assertEqual(self.lire("/api/nsia/echanges/", views.journal_echanges).status_code, 403)
            self.assertEqual(self.lire("/api/nsia/echanges/5/", views.detail_echange, pk=5).status_code, 403)
            self.assertEqual(self.lire("/api/nsia/reglage/", views.reglage).status_code, 403)
        echanges.filter.assert_not_called()
        self.assertEqual([appel.args[1] for appel in droit.call_args_list], ["nsia.view", "nsia.view", "nsia.manage"])


@override_settings(**dict(OUVERTE, NSIA_ECRITURES="1"))
@mock.patch("nsia.config.reglage_enregistre", return_value=None)
@mock.patch("nsia.auto._formulaire_et_offres", return_value=(FORMULAIRE_201, OFFRES_201))
@mock.patch("nsia.auto._libelle_table", side_effect=lambda table, *a, **k: LIBELLES.get(table, ("", "")))
@mock.patch("nsia.auto.correspondances.code_nsia", return_value=None)
class CiviliteSouscripteurTests(SimpleTestCase):
    """Fiche sans civilité (2 503 fiches reprises sans qualité ni type de personne) : l'écran la fait choisir."""

    SANS_CIVILITE = dict(CLIENT, idqualite=None, qualite="", code_qualite="")

    def test_preparation_signale_la_civilite_absente(self, *_):
        from . import auto

        with mock.patch("nsia.auto._client_oreole", return_value=self.SANS_CIVILITE):
            self.assertTrue(auto.preparation("201", idclient=2122)["civilite_manquante"])
        with mock.patch("nsia.auto._client_oreole", return_value=CLIENT):
            self.assertFalse(auto.preparation("201", idclient=7)["civilite_manquante"])
        with mock.patch("nsia.auto._client_oreole", return_value=dict(self.SANS_CIVILITE, morale=True)):
            self.assertFalse(auto.preparation("201", idclient=8)["civilite_manquante"])
        self.assertFalse(auto.preparation("201")["civilite_manquante"])

    def test_cotation_renvoie_a_la_fiche_sans_rien_envoyer(self, *_):
        from . import auto

        with mock.patch("nsia.auto._client_oreole", return_value=self.SANS_CIVILITE), \
                mock.patch("nsia.auto.passerelle.appeler") as appel:
            with self.assertRaises(auto.ErreurCotation) as erreur:
                auto.coter(donnees_devis(idclient=2122))
        appel.assert_not_called()
        self.assertIn("absente de sa fiche", erreur.exception.message)
        self.assertNotIn("Correspondances", erreur.exception.message)


class PersonneMoraleTests(SimpleTestCase):
    def test_fiche_marquee_entreprise_sans_qualite(self):
        from . import auto

        def client(particulier, type_personne):
            curseur = mock.MagicMock()
            curseur.__enter__.return_value.fetchone.return_value = (
                "SOCIETE", "", "0700000000", "", None, None, None, type_personne, particulier)
            with mock.patch("nsia.auto.connection", mock.Mock(cursor=mock.Mock(return_value=curseur))):
                return auto._client_oreole(1)["morale"]

        self.assertTrue(client("F", None))
        self.assertTrue(client("0", None))
        self.assertTrue(client("V", 2))
        self.assertFalse(client("", None))
        self.assertFalse(client("V", 1))


class MontantsCotationTests(SimpleTestCase):
    def test_sans_carte_brune_la_ttc_tombe_juste(self):
        from .auto import montants

        m = montants({"primeNette": 81365, "accessoiresCompagnie": 0, "accessoiresCourtier": 0, "taxes": 11798, "fga": 1468,
                      "primeTtc": 94631})
        self.assertEqual(m["cedeao"], 0)

    def test_ecart_negatif_jamais_range_en_cedeao(self):
        from .auto import montants

        self.assertEqual(montants({"primeNette": 100, "taxes": 15, "fga": 0, "primeTtc": 100})["cedeao"], 0)


class DroitsCotationTests(SimpleTestCase):
    def test_routes_de_la_cotation_auto(self):
        regle, _ = _regle(REGLES, "GET", "nsia/auto/preparation/")
        self.assertEqual(regle.droit, "devis.view")
        regle, _ = _regle(REGLES, "GET", "nsia/auto/cotation/")
        self.assertEqual(regle.droit, "devis.view")
        regle, _ = _regle(REGLES, "POST", "nsia/auto/cotation/")
        demande = mock.Mock(method="POST", data={"iddevis": 12}, query_params={})
        with mock.patch("autorisations.garde._donnees", return_value={"iddevis": 12}):
            self.assertEqual(regle.droit(demande, None), "devis.update")
        with mock.patch("autorisations.garde._donnees", return_value={}):
            self.assertEqual(regle.droit(demande, None), "devis.create")
        regle, _ = _regle(REGLES, "POST", "nsia/auto/cotation/4/rattacher/")
        self.assertTrue(callable(regle.droit))
        regle, _ = _regle(REGLES, "DELETE", "nsia/auto/cotation/")
        self.assertEqual(regle.droit, INTERDIT)
