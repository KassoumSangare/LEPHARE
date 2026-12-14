"""Reconnaissance des assurés des relevés MINENE dans les contrats (consommations_identification.py, demande du 2026-12-14). Personnes
fictives, sans base de données."""

import datetime as dt
from decimal import Decimal
from unittest import mock

from django.test import SimpleTestCase

from . import consommations_identification as identification
from .consommations import ErreurConsommation
from .consommations_identification import (
    A_VERIFIER, ABSENTE, FAMILLE, MATRICULE, NAISSANCE, NON_RECONNUE, RECONNUE, VERIFIE, bilan, college_du_releve, identifier, montant_attendu,
    personnes_du_releve, refuser_si_a_verifier,
)

D = Decimal
SOUSCRIPTEUR = "ENTREPRISE ESSAI"


def membre(idaffilie, nom, naissance, lien="A", adherent=1, matricule=None, formule="FAMILLE", externe=70, souscripteur=SOUSCRIPTEUR, police="P1", sexe="M",
           en_vigueur=True, effet=dt.date(2026, 1, 1), entree=None, sortie=None, principal="KONE ALI"):
    return {"IdAffilie": idaffilie, "IdAdherent": adherent, "IdContrat": 10, "Police": police, "Souscripteur": souscripteur, "Principal": principal, "Nom": nom,
            "Naissance": naissance, "Sexe": sexe, "Lien": lien, "Matricule": matricule, "Formule": formule, "TauxExterne": D(externe),
            "TauxHospitalisation": D(80), "Plafond": D(1000000), "Effet": effet, "Echeance": dt.date(2026, 12, 31), "Entree": entree, "Sortie": sortie,
            "EnVigueur": en_vigueur}


def soin(matricule, nom, naissance, lien="A", sexe="M", reclame=10000, rembourse=7000, exclusion=0, souscripteur=f"{SOUSCRIPTEUR} ( E.E )",
         college="COLLEGE ESSAI 70% FAMILLE - CI", soins=dt.date(2026, 6, 10), poste="CONSULTATION", numero=1):
    return {"numero_prest": numero, "matricule_beneficiaire": matricule, "matricule_assure": matricule // 100, "beneficiaire": nom, "assure": "KONE ALI",
            "date_naissance": naissance, "sexe": sexe, "statut": lien, "souscripteur": souscripteur, "police": souscripteur, "college": college,
            "date_soins_retenue": soins, "date_cloture": dt.date(2026, 6, 30), "mt_reclame": D(reclame), "mt_rembourse": D(rembourse),
            "exclusion": D(exclusion), "depassement": D(0), "famille": poste}


NE_ALI, NE_AWA, NE_JUNIOR = dt.date(1980, 5, 2), dt.date(1985, 8, 12), dt.date(2015, 3, 9)
CONTRAT = [membre(1, "KONE ALI", NE_ALI), membre(2, "TRAORE AWA", NE_AWA, "C", sexe="F"), membre(3, "KONE JUNIOR", NE_JUNIOR, "E")]


def reconnaitre(prestations, membres=CONTRAT, liens=None):
    resultats, familles = identifier(personnes_du_releve(prestations), membres, liens)
    return {m: (r["Statut"], r["Mode"], r["Membre"] and r["Membre"]["IdAffilie"]) for m, r in resultats.items()}, familles


class Reconnaissance(SimpleTestCase):
    def test_matricule_confirme_par_la_naissance_ou_le_nom(self):
        membres = [membre(1, "KONE ALI", NE_ALI, matricule=7000000101), *CONTRAT[1:]]
        self.assertEqual(reconnaitre([soin(7000000101, "KONE ALI", NE_ALI)], membres), ({7000000101: (RECONNUE, MATRICULE, 1)}, {70000001: 1}))
        # Date de naissance mal saisie au contrat : le matricule et le nom suffisent
        self.assertEqual(reconnaitre([soin(7000000101, "KONE ALI", dt.date(1981, 1, 1))], membres)[0], {7000000101: (RECONNUE, MATRICULE, 1)})

    def test_matricule_pose_sur_une_autre_personne(self):
        # Matricule de l'enfant saisi sur l'assuré principal : l'enfant est reconnu par sa naissance et son nom, l'écart est signalé
        membres = [membre(1, "KONE ALI", NE_ALI, matricule=7000000103), *CONTRAT[1:]]
        prestations = [soin(7000000103, "KONE JUNIOR", NE_JUNIOR, "E")]
        self.assertEqual(reconnaitre(prestations, membres)[0], {7000000103: (RECONNUE, NAISSANCE, 3)})
        ecarts = bilan(prestations, membres)["Familles"][0]["Personnes"][0]["Ecarts"]
        self.assertEqual(ecarts, [{"Libelle": "Matricule", "Fichier": 7000000103, "Contrat": "porté par KONE ALI"}])

    def test_naissance_et_nom_a_l_orthographe_pres(self):
        self.assertEqual(reconnaitre([soin(7000000102, "TRAORÉ  AWA M.", NE_AWA, "C", "F")], [CONTRAT[0], membre(2, "TRAORE AWA MARIAM", NE_AWA, "C")])[0],
                         {7000000102: (RECONNUE, NAISSANCE, 2)})

    def test_homonymes_departages_par_la_naissance(self):
        # Deux KONE ALI chez le même souscripteur : jamais confondus
        autre = membre(9, "KONE ALI", dt.date(1992, 2, 2), adherent=4)
        self.assertEqual(reconnaitre([soin(7000000101, "KONE ALI", NE_ALI), soin(7000000401, "KONE ALI", dt.date(1992, 2, 2))], [*CONTRAT, autre]),
                         ({7000000101: (RECONNUE, NAISSANCE, 1), 7000000401: (RECONNUE, NAISSANCE, 9)}, {70000001: 1, 70000004: 4}))

    def test_le_nom_seul_ne_suffit_jamais(self):
        prestations = [soin(7000000101, "KONE ALI", dt.date(1979, 5, 2))]
        self.assertEqual(reconnaitre(prestations)[0], {7000000101: (A_VERIFIER, None, None)})
        a_verifier = bilan(prestations, CONTRAT)["AVerifier"]
        self.assertEqual([(p["Nom"], [x["IdAffilie"] for x in p["Propositions"]]) for p in a_verifier], [("KONE ALI", [1])])

    def test_meme_naissance_dans_la_famille_reconnue(self):
        # Épouse sous son nom de jeune fille : la famille, reconnue par l'assuré principal, et la date de naissance suffisent
        prestations = [soin(7000000101, "KONE ALI", NE_ALI), soin(7000000102, "SANOGO FATOU", NE_AWA, "C", "F")]
        self.assertEqual(reconnaitre(prestations)[0][7000000102], (RECONNUE, FAMILLE, 2))
        # Sans la famille, la même date de naissance n'est qu'une proposition
        self.assertEqual(reconnaitre(prestations[1:])[0][7000000102], (A_VERIFIER, None, None))
        # Jumeaux : la date de naissance ne départage pas
        jumeau = membre(4, "KONE AWA", NE_AWA, "E")
        self.assertEqual(reconnaitre(prestations, [*CONTRAT, jumeau])[0][7000000102][0], A_VERIFIER)

    def test_famille_connue_des_mois_precedents(self):
        # Le fichier du mois ne contient que l'épouse, sous son nom de jeune fille : sa famille est connue depuis un mois précédent
        personnes = personnes_du_releve([soin(7000000102, "SANOGO FATOU", NE_AWA, "C", "F")])
        resultats, _familles = identifier(personnes, CONTRAT, connues={70000001: 1})
        self.assertEqual((resultats[7000000102]["Statut"], resultats[7000000102]["Mode"], resultats[7000000102]["Membre"]["IdAffilie"]), (RECONNUE, FAMILLE, 2))

    def test_personne_absente_du_contrat(self):
        prestations = [soin(7000000101, "KONE ALI", NE_ALI), soin(7000000104, "BAMBA SALIF", dt.date(2010, 7, 16), "E")]
        resultat = bilan(prestations, CONTRAT)
        p = resultat["AVerifier"][0]
        self.assertEqual((p["Nom"], p["Statut"], p["Propositions"], p["FamilleReconnue"]["Principal"]), ("BAMBA SALIF", NON_RECONNUE, [], "KONE ALI"))
        self.assertEqual((resultat["Resume"]["Reconnues"], resultat["Resume"]["AVerifier"], resultat["Resume"]["FamillesReconnues"]), (1, 1, 1))
        self.assertEqual(p["Entreprise"], SOUSCRIPTEUR)
        # Famille inconnue : rangée avec l'entreprise de son contrat, pas sous le nom écrit dans le fichier
        inconnue = bilan([prestations[0], soin(7000000501, "DIALLO MOUSSA", dt.date(1970, 1, 1))], CONTRAT)
        self.assertEqual((inconnue["Resume"]["Entreprises"], [f["Reconnue"] for f in inconnue["Familles"]]), (1, [True, False]))
        # Assurés à désigner : ceux du contrat que le fichier n'a pas déjà
        self.assertEqual([a["IdAffilie"] for a in resultat["Assures"]], [2, 3])
        # Retrouvée dans un contrat Santé d'une autre offre
        autres = [{"Nom": "BAMBA SALIF", "Naissance": dt.date(2010, 7, 16), "Police": "P7", "Programme": "Santé classique"}]
        self.assertEqual(bilan(prestations, CONTRAT, autres=autres)["AVerifier"][0]["AutreContrat"]["Programme"], "Santé classique")

    def test_police_renouvelee(self):
        # La même personne dans deux polices : celle en vigueur
        ancienne = membre(20, "KONE ALI", NE_ALI, adherent=8, police="P0", en_vigueur=False, effet=dt.date(2025, 1, 1))
        self.assertEqual(reconnaitre([soin(7000000101, "KONE ALI", NE_ALI)], [ancienne, *CONTRAT])[0], {7000000101: (RECONNUE, NAISSANCE, 1)})


class RattachementVerifie(SimpleTestCase):
    def lien(self, decision="PERSONNE", idaffilie=1, **autres):
        return {7000000109: {"decision": decision, "idaffilie": idaffilie, "police": "P1", "nom": "KONE ALI", "date_naissance": NE_ALI, **autres}}

    def test_personne_designee(self):
        prestations = [soin(7000000109, "K. A.", dt.date(1979, 1, 1))]
        self.assertEqual(reconnaitre(prestations, liens=self.lien())[0], {7000000109: (RECONNUE, VERIFIE, 1)})
        # Après un avenant, l'affiliation a changé : la police, le nom et la date de naissance retrouvent la même personne
        self.assertEqual(reconnaitre(prestations, [membre(501, "KONE ALI", NE_ALI)], self.lien())[0], {7000000109: (RECONNUE, VERIFIE, 501)})

    def test_absence_confirmee(self):
        prestations = [soin(7000000109, "BAMBA SALIF", dt.date(2010, 7, 16))]
        resultat = bilan(prestations, CONTRAT, self.lien(ABSENTE, None))
        self.assertEqual((resultat["AVerifier"], resultat["Resume"]["Absentes"]), ([], 1))

    def test_import_refuse_tant_qu_une_personne_est_a_verifier(self):
        a_verifier = [soin(7000000104, "BAMBA SALIF", dt.date(2010, 7, 16), "E")]
        with mock.patch.object(identification, "membres_minene", return_value=CONTRAT), mock.patch.object(identification, "_liens", return_value={}), \
                mock.patch.object(identification, "_lignes", return_value=[]), mock.patch.object(identification, "_memorisable", return_value=True) as table:
            with self.assertRaisesMessage(ErreurConsommation, "1 personne à vérifier avant l'import : BAMBA SALIF."):
                refuser_si_a_verifier(None, a_verifier)
            refuser_si_a_verifier(None, [soin(7000000101, "KONE ALI", NE_ALI)])
            # Migration 0256 absente : rien ne pourrait être confirmé, l'import n'est pas bloqué
            table.return_value = False
            refuser_si_a_verifier(None, a_verifier)


class Controles(SimpleTestCase):
    def test_college_du_gestionnaire(self):
        self.assertEqual(college_du_releve("COLLEGE SOAC 80% FAMILLE PLUS - CI"), ("FAMILLE PLUS", 80))
        self.assertEqual(college_du_releve("COLLEGE ESSAI - 70% CI FAMILLE"), ("FAMILLE", 70))
        self.assertEqual(college_du_releve("CADRES"), (None, None))

    def test_montant_au_taux_du_contrat(self):
        # Réclamé x taux - exclus : pharmacie (colonne TM à 0 dans le fichier), hospitalisation à 80 %, part entièrement exclue
        m = CONTRAT[0]
        self.assertEqual(montant_attendu(soin(1, "X", None, reclame=9810, rembourse=6867), m), (D(6867), D(70)))
        self.assertEqual(montant_attendu(soin(1, "X", None, reclame=115666, rembourse=80966, exclusion=11567), m), (D(80966), D(80)))
        self.assertEqual(montant_attendu(soin(1, "X", None, reclame=28400, rembourse=0, exclusion=19880), m)[0], D(0))
        self.assertIsNone(montant_attendu(soin(1, "X", None), {**m, "TauxExterne": None, "TauxHospitalisation": None}))

    def test_bilan_des_montants_et_de_la_formule(self):
        # Contrat à 80 %, pharmacie payée à 70 % par le gestionnaire
        membres = [membre(1, "KONE ALI", NE_ALI, formule="SOLO", externe=80)]
        prestations = [soin(7000000101, "KONE ALI", NE_ALI, reclame=14470, rembourse=10129, college="COLLEGE ESSAI 70% SOLO - CI", poste="PHARMACIE"),
                       soin(7000000101, "KONE ALI", NE_ALI, reclame=10000, rembourse=8000, college="COLLEGE ESSAI 70% SOLO - CI", numero=2)]
        resultat = bilan(prestations, membres)
        self.assertEqual((resultat["Montants"]["Controlees"], resultat["Montants"]["Conformes"]), (2, 1))
        self.assertEqual([(m["Attendu"], m["Rembourse"], m["Ecart"], m["Taux"]) for m in resultat["Montants"]["Ecarts"]], [(D(11576), D(10129), D(-1447), D(80))])
        self.assertEqual(resultat["Familles"][0]["Ecarts"], [{"Libelle": "Formule", "Fichier": "SOLO 70 %", "Contrat": "SOLO 80 %"}])

    def test_soins_hors_de_la_couverture(self):
        membres = [membre(1, "KONE ALI", NE_ALI, entree=dt.date(2026, 2, 3))]
        prestations = [soin(7000000101, "KONE ALI", NE_ALI, soins=dt.date(2026, 1, 20)), soin(7000000101, "KONE ALI", NE_ALI, numero=2)]
        personne = bilan(prestations, membres)["Familles"][0]["Personnes"][0]
        self.assertEqual((personne["Prestations"], personne["HorsCouverture"]), (2, {"Prestations": 1, "Rembourse": D(7000)}))
