"""Import des assurés IA : avenant du devis (REN, INC) gardé, personnes reconnues au lieu d'être recréées (renouvellement avec la liste
Excel, 2026-12-15). Sans base de données."""

from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

from django.http import QueryDict
from django.test import SimpleTestCase

from .anti_doublons import ConfigurationImport, importateur
from .anti_doublons.appariement import (
    DATE_DIFFERENTE, DATE_INCONNUE, MEME_PERSONNE, MEME_PIECE, NIVEAUX_SOUSCRIPTEUR, NOM_PROCHE, apparier, cle_matricule, doublons_du_fichier,
    motif_a_verifier, personne,
)
from .anti_doublons.detection_collision import detecter_collision
from .anti_doublons.importateur import donnees_avec_avenant
from .anti_doublons.rapport import ModeImport, RapportImport
from .import_assures import nettoyer_chaine, traiter_ayants_droit, valider_date
from .renouvellement_ia import comparer, import_possible, marquer_doublons, message_refus

ID_AFN, ID_REN = 1, 5


class AvenantDuDevisGarde(SimpleTestCase):
    def test_renouvellement_garde_son_avenant(self):
        # L'écran envoyait l'avenant 1 : le devis de renouvellement devenait une affaire nouvelle
        donnees = donnees_avec_avenant({"IdDevis": "26768", "IdAvenant": "1"}, ID_REN)
        self.assertEqual(donnees["IdAvenant"], str(ID_REN))
        self.assertEqual(donnees["IdDevis"], "26768")

    def test_donnees_de_l_ecran_intactes(self):
        envoyees = {"IdDevis": "26768", "IdAvenant": "1"}
        donnees_avec_avenant(envoyees, ID_REN)
        self.assertEqual(envoyees["IdAvenant"], "1")

    def test_formulaire_multipart(self):
        envoyees = QueryDict("IdDevis=26768&IdAvenant=1&IdOffre=7")
        donnees = donnees_avec_avenant(envoyees, ID_REN)
        self.assertEqual(int(donnees.get("IdAvenant")), ID_REN)
        self.assertEqual(donnees.get("IdOffre"), "7")
        self.assertEqual(envoyees.get("IdAvenant"), "1")

    def test_police_connexe_du_devis_si_saisie_vide(self):
        # IA MINENE : l'écran envoyait une police connexe vide, refusée par sp_creation_devis_ia
        donnees = donnees_avec_avenant({"IdDevis": "26758", "IdAvenant": "5", "NumeroPoliceConnexe": ""}, ID_REN, " 1005 ")
        self.assertEqual(donnees["NumeroPoliceConnexe"], "1005")
        self.assertEqual(donnees["IdAvenant"], "5")

    def test_police_connexe_saisie_gardee(self):
        donnees = donnees_avec_avenant({"IdDevis": "26758", "IdAvenant": "5", "NumeroPoliceConnexe": "2002"}, ID_REN, "1005")
        self.assertEqual(donnees["NumeroPoliceConnexe"], "2002")

    def test_affaire_nouvelle_inchangee(self):
        envoyees = {"IdDevis": "0", "IdAvenant": "1"}
        self.assertIs(donnees_avec_avenant(envoyees, None), envoyees)
        self.assertIs(donnees_avec_avenant(envoyees, ID_AFN), envoyees)


NE_80, NE_85, NE_90 = date(1980, 3, 12), date(1985, 7, 1), date(1990, 1, 5)


def du_contrat(numero, nom, prenoms="", naissance=None, cni="", **autres):
    return personne(nom, prenoms, [naissance], cni, IdClient=numero, Matricule=str(numero).zfill(20), IdOffre=154, CapitalDeces=2000000,
                    CapitalInfirmite=2000000, CapitalTraitement=0, **autres)


def du_fichier(nom, prenoms="", naissance=None, cni="", ttc=6000, ht=4240, capital=2000000):
    return {"Nom": nom, "Prenoms": prenoms, "DateNaissance": naissance, "NumeroCNI": cni, "PrimeTTC": Decimal(ttc), "PrimeHT": Decimal(ht),
            "CapitalDeces": Decimal(capital), "CapitalInfirmite": Decimal(capital), "CapitalTraitement": Decimal(0), "Offre": 0, "Beneficiaires": []}


class PersonneReconnue(SimpleTestCase):
    def niveau(self, fichier, contrat, niveaux=None):
        trouvees = apparier([fichier], [contrat], *([niveaux] if niveaux else []))
        return trouvees[0][1] if trouvees else None

    def test_nom_et_prenoms_decoupes_autrement(self):
        self.assertEqual(self.niveau(personne("KOUASSI", "YAO JEAN", [NE_80]), du_contrat(1, "KOUASSI YAO", "Jean", NE_80)), MEME_PERSONNE)
        self.assertEqual(self.niveau(personne("JEAN", "KOUASSI", [NE_80]), du_contrat(1, "KOUASSI", "JEAN", NE_80)), MEME_PERSONNE)

    def test_accents_apostrophes_civilite(self):
        contrat = du_contrat(1, "N'GUESSAN", "Aïcha", NE_80)
        for nom in ("NGUESSAN AICHA", "N GUESSAN AICHA", "Mme N’Guessan Aicha"):
            self.assertEqual(self.niveau(personne(nom, "", [NE_80]), contrat), MEME_PERSONNE, nom)

    def test_initiale_apres_un_trait_d_union(self):
        contrat = du_contrat(1, "KONE", "Adama JEAN-N.", NE_80)
        self.assertEqual(self.niveau(personne("JEAN-N. ADAMA KONE", "", [NE_80]), contrat), MEME_PERSONNE)

    def test_date_absente_d_un_cote(self):
        self.assertEqual(self.niveau(personne("KONE", "ADAMA", [NE_80]), du_contrat(1, "KONE", "ADAMA")), DATE_INCONNUE)

    def test_date_differente_reconnue_et_signalee(self):
        fichier, contrat = personne("KONE", "ADAMA", [NE_85]), du_contrat(1, "KONE", "ADAMA", NE_80)
        self.assertEqual(self.niveau(fichier, contrat), DATE_DIFFERENTE)
        self.assertEqual(motif_a_verifier(fichier, contrat, DATE_DIFFERENTE),
                         "date de naissance différente : 12/03/1980 au contrat, 01/07/1985 dans le fichier")
        # Hors de la police, deux dates différentes sont deux personnes
        self.assertIsNone(self.niveau(fichier, contrat, NIVEAUX_SOUSCRIPTEUR))

    def test_orthographe_proche_meme_date(self):
        self.assertEqual(self.niveau(personne("KOUADIO", "FRANCKE", [NE_80]), du_contrat(1, "KOUADIO", "FRANCK", NE_80)), NOM_PROCHE)
        self.assertEqual(self.niveau(personne("YAO", "AYA MARIE", [NE_80]), du_contrat(1, "YAO", "AYA", NE_80)), NOM_PROCHE)
        self.assertIsNone(self.niveau(personne("KONE", "AWA", [NE_80]), du_contrat(1, "KONE", "ADAMA", NE_80)))

    def test_piece_d_identite(self):
        self.assertEqual(self.niveau(personne("KONE", "ADAMA", [NE_85], "C 0012 3456"), du_contrat(1, "KONE", "ADAMAN", NE_80, "C00123456")), MEME_PIECE)
        # « NEANT » n'est pas une pièce ; deux pièces différentes sont deux personnes malgré un nom voisin
        self.assertIsNone(self.niveau(personne("KONE", "AWA", [NE_85], "NEANT"), du_contrat(1, "YAO", "PAUL", NE_80, "NEANT")))
        self.assertIsNone(self.niveau(personne("KONE", "ADAMA", [NE_85], "C00999999"), du_contrat(1, "KONE", "ADAMA", NE_80, "C00123456")))

    def test_homonymes_du_contrat_chacun_sa_ligne(self):
        # Père et fils : la date décide, quel que soit l'ordre du fichier
        contrat = [du_contrat(1, "KONE", "ADAMA", NE_80), du_contrat(2, "KONE", "ADAMA", NE_90)]
        fichier = [personne("KONE", "ADAMA", [NE_90]), personne("KONE", "ADAMA", [NE_80])]
        self.assertEqual({i: r for i, (r, _n) in apparier(fichier, contrat).items()}, {0: 1, 1: 0})

    def test_doublon_dans_le_fichier(self):
        fichier = [personne("KONE", "ADAMA", [NE_80]), personne("YAO", "AYA", [NE_85]), personne("ADAMA", "KONE", [NE_80]), personne("KONE", "ADAMA", [NE_90])]
        self.assertEqual(doublons_du_fichier(fichier), {2: 0})

    def test_matricule_sans_zeros(self):
        self.assertEqual(cle_matricule(" 3146 "), "00000000000000003146")
        self.assertEqual(cle_matricule("00000000000000003146"), "00000000000000003146")


class ApercuDuFichier(SimpleTestCase):
    def test_reconduits_nouveaux_doublons_et_absents(self):
        contrat = [du_contrat(1, "KONE", "ADAMA", NE_80), du_contrat(2, "YAO", "AYA", NE_85), du_contrat(3, "TRA BI", "IRIE", NE_90)]
        resultat = comparer([du_fichier("KONE", "ADAMA", NE_80), du_fichier("BAMBA", "ISSA", NE_90), du_fichier("ADAMA", "KONE", NE_80),
                             du_fichier("YAO", "AYA", NE_90)], contrat)
        self.assertEqual([p["Statut"] for p in resultat["Personnes"]], ["RECONDUIT", "NOUVEAU", "DOUBLON", "RECONDUIT"])
        self.assertIn("date de naissance différente", resultat["Personnes"][3]["Motif"])
        self.assertEqual(resultat["Absents"], [contrat[2]["Matricule"]])
        self.assertEqual(resultat["TotalTtc"], 18000)  # le doublon ne compte pas
        self.assertEqual(resultat["Erreurs"], [])

    def test_date_de_naissance_manquante(self):
        contrat = [du_contrat(1, "KONE", "ADAMA", NE_80)]
        resultat = comparer([du_fichier("KONE", "ADAMA"), du_fichier("BAMBA", "ISSA")], contrat)
        self.assertEqual(resultat["Personnes"][0]["DateNaissance"], NE_80.isoformat())  # celle du contrat
        self.assertEqual(resultat["Erreurs"], ["BAMBA ISSA : date de naissance manquante."])

    def test_police_sans_liste(self):
        groupe = {"idproduit": 2, "flotte": True}
        self.assertTrue(import_possible(groupe, [du_contrat(1, "KONE", "ADAMA")]))
        self.assertFalse(import_possible({"idproduit": 2, "flotte": False}, [du_contrat(1, "KONE", "ADAMA")]))  # individuelle
        self.assertFalse(import_possible(groupe, [{**du_contrat(1, "KONE", "ADAMA"), "IdOffre": 66}]))  # MINENE : assurés de la police Santé
        self.assertFalse(import_possible({"idproduit": 1, "flotte": True}, []))

    def test_personne_deux_fois_sur_la_police(self):
        contrat = [du_contrat(1, "KONE", "ADAMA", NE_80), du_contrat(2, "ADAMA", "KONE", NE_80), du_contrat(3, "YAO", "AYA", NE_85)]
        objets = [{"Matricule": p["Matricule"]} for p in contrat]
        marquer_doublons(contrat, objets)
        self.assertEqual([o.get("EnDouble", False) for o in objets], [False, True, False])
        # Avec la liste Excel : une seule ligne reconduite, l'autre en double et non absente, même si la seconde est retrouvée d'abord
        resultat = comparer([du_fichier("KONE", "ADAMA", NE_80)], contrat)
        self.assertEqual((resultat["Absents"], len(resultat["EnDouble"])), ([contrat[2]["Matricule"]], 1))
        self.assertEqual({resultat["Personnes"][0]["Matricule"], *resultat["EnDouble"]}, {contrat[0]["Matricule"], contrat[1]["Matricule"]})
        # Absent du fichier : une seule des deux lignes peut être gardée
        resultat = comparer([du_fichier("YAO", "AYA", NE_85)], contrat)
        self.assertEqual((resultat["Absents"], resultat["EnDouble"]), ([contrat[0]["Matricule"]], [contrat[1]["Matricule"]]))

    def test_motif_du_refus(self):
        prefixe = "Erreur lors de l'enregistrement de l'assuré: Erreur lors de la création du devis: "
        rapport = RapportImport(total_lignes=3, erreurs=[f"Ligne {i} (KONE ADAMA): {prefixe}Compagnie non réglée !\nCONTEXT: PL/pgSQL" for i in (1, 2, 3)])
        self.assertEqual(message_refus(rapport), "Compagnie non réglée !")
        rapport.total_lignes = 10
        self.assertEqual(message_refus(rapport), "Ligne 1 (KONE ADAMA) : Compagnie non réglée ! (2 autre(s) ligne(s) refusée(s))")
        self.assertEqual(message_refus(RapportImport(details_erreur="Date de naissance manquante.")), "Date de naissance manquante.")

    def test_cellules_vides(self):
        # pandas rend NaN : l'ayant droit « NAN » remplaçait les bénéficiaires désignés
        vide = float("nan")
        self.assertEqual((nettoyer_chaine(vide), traiter_ayants_droit(vide), valider_date(vide)), ("", [], None))
        self.assertEqual(nettoyer_chaine("Nan Blaise"), "NAN BLAISE")  # le nom existe


class ImportSansDoublon(SimpleTestCase):
    """traiter_assures, base simulée : fiches créées et lignes écrites relevées."""

    def importer(self, assures, au_devis=(), au_souscripteur=(), en_base=(), **config):
        crees, lignes = [], []
        self.rapport = RapportImport()

        def creer(assure):
            crees.append(f"{assure['Nom']} {assure['Prenoms']}")
            return SimpleNamespace(IdClient=900 + len(crees))

        def inscrire(_entete, assure, id_client, existantes=None):
            matricule = str(id_client).zfill(20)
            lignes.append((id_client, (existantes or {}).pop(matricule, 0), assure["Offre"]))
            return 50

        curseur = mock.MagicMock()
        curseur.__enter__.return_value.fetchall.return_value = [(str(p["IdClient"]), 100 + p["IdClient"]) for p in au_devis]
        client = mock.Mock()
        client.objects.get.side_effect = lambda pk: SimpleNamespace(IdClient=pk, Fonction="", Adresse2="Cocody", Telephone="0707070707", cle_unique="NA-1")
        with mock.patch.object(importateur, "connection", mock.Mock(cursor=lambda: curseur)), \
                mock.patch.object(importateur, "transaction", mock.MagicMock()), \
                mock.patch.object(importateur, "personnes_du_devis", return_value=list(au_devis)), \
                mock.patch.object(importateur, "personnes_du_souscripteur", return_value=list(au_souscripteur)), \
                mock.patch.object(importateur, "personnes_nees_le", return_value=list(en_base)), \
                mock.patch.object(importateur, "assure_existe_deja", return_value=None), \
                mock.patch.object(importateur, "_reprendre_assure_existant"), \
                mock.patch.object(importateur, "_garder_montants_fichier", return_value=set()), \
                mock.patch.object(importateur, "_controler_primes", return_value={}), \
                mock.patch.object(importateur, "_controler_entete"), \
                mock.patch("customer.models.Client", client), \
                mock.patch("production.import_assures.insert_new_assure", side_effect=creer), \
                mock.patch("production.import_assures.enregistrer_devis_ia", side_effect=inscrire):
            importateur.traiter_assures(assures, {"IdDevis": 50 if au_devis else 0, "IdClient": 7, "IdOffre": 154},
                                        ConfigurationImport(mode_import=ModeImport.METTRE_A_JOUR, **config), self.rapport)
        return crees, lignes

    def test_assures_du_contrat_gardent_fiche_et_ligne(self):
        # Fiches sans clé ou à numéro généré : la clé ne les retrouvait pas, elles étaient recréées et inscrites une seconde fois
        contrat = [du_contrat(1, "KONE ADAMA", "", NE_80), du_contrat(2, "YAO", "AYA", NE_85)]
        crees, lignes = self.importer([du_fichier("AYA", "YAO", NE_85), du_fichier("KONE", "ADAMA", NE_80), du_fichier("BAMBA", "ISSA", NE_90)], contrat)
        self.assertEqual(crees, ["BAMBA ISSA"])
        self.assertEqual(lignes, [(2, 102, 154), (1, 101, 154), (901, 0, 0)])
        self.assertEqual((len(self.rapport.assures_mis_a_jour), len(self.rapport.assures_nouveaux), self.rapport.erreurs), (2, 1, []))

    def test_personne_ecrite_deux_fois(self):
        crees, lignes = self.importer([du_fichier("BAMBA", "ISSA", NE_90), du_fichier("ISSA", "BAMBA", NE_90)])
        self.assertEqual((crees, len(lignes), len(self.rapport.assures_ignores)), (["BAMBA ISSA"], 1, 1))
        self.assertIn("figure deux fois", self.rapport.avertissements[0])

    def test_ancien_assure_du_souscripteur_ou_fiche_de_la_base(self):
        crees, lignes = self.importer([du_fichier("BAMBA", "ISSA", NE_90), du_fichier("SORO", "NINA", NE_85)],
                                      au_souscripteur=[du_contrat(30, "BAMBA ISSA", "", NE_90)], en_base=[du_contrat(40, "NINA", "SORO", NE_85)])
        self.assertEqual((crees, [l[0] for l in lignes]), ([], [30, 40]))

    def test_absents_signales_sauf_au_renouvellement(self):
        contrat = [du_contrat(1, "KONE", "ADAMA", NE_80), du_contrat(2, "YAO", "AYA", NE_85)]
        self.importer([du_fichier("KONE", "ADAMA", NE_80)], contrat)
        self.assertIn("1 assuré(s) du devis absent(s) du fichier, gardé(s) : YAO AYA", self.rapport.avertissements[0])
        self.importer([du_fichier("KONE", "ADAMA", NE_80)], contrat, renouvellement=True)
        self.assertEqual(self.rapport.avertissements, [])

    def test_liste_de_noms_sans_capital_ni_date(self):
        ligne = du_fichier("KONE", "ADAMA", None, ttc=0, ht=0, capital=0)
        self.importer([ligne], [du_contrat(1, "KONE", "ADAMA", NE_80)])
        self.assertEqual((ligne["CapitalDeces"], ligne["Offre"], ligne["DateNaissance"]), (2000000, 154, NE_80))

    def test_nouvelle_personne_sans_date_refusee(self):
        with self.assertRaisesMessage(importateur.ErreurPrimesImport, "Date de naissance manquante : ligne 2 (BAMBA ISSA)"):
            self.importer([du_fichier("KONE", "ADAMA", NE_80), du_fichier("BAMBA", "ISSA")], [du_contrat(1, "KONE", "ADAMA", NE_80)])

    def test_capitaux_changes_au_renouvellement(self):
        # Forfait CGA 2 M l'an dernier, 3 M cette année : offre spécifique, primes du fichier
        _crees, lignes = self.importer([du_fichier("KONE", "ADAMA", NE_80, ttc=9000, ht=6500, capital=3000000)],
                                       [du_contrat(1, "KONE", "ADAMA", NE_80)], renouvellement=True)
        self.assertEqual(lignes, [(1, 101, 155)])


class FicheConnueAvecTelephone(SimpleTestCase):
    def test_telephone_absent_du_fichier_n_est_pas_un_ecart(self):
        # Compté pour moitié, il faisait de la personne un homonyme, recréé à chaque import
        fiche = SimpleNamespace(LieuNaissance="", IdQualite=1, Telephone="0707070707", Mobile="", Email="", CniPat="")
        self.assertTrue(detecter_collision(du_fichier("KONE", "ADAMA", NE_80), fiche)[0])

    def test_telephones_differents(self):
        fiche = SimpleNamespace(LieuNaissance="", IdQualite=None, Telephone="0707070707", Mobile="", Email="", CniPat="")
        self.assertFalse(detecter_collision({**du_fichier("KONE", "ADAMA", NE_80), "NumeroTelephone": "0505050505"}, fiche)[0])
