"""
Consommations MINENE Santé : reconnaissance des assurés du fichier du gestionnaire dans les contrats de LE PHARE (demande du 2026-12-14 :
« le système doit être capable de reconnaître automatiquement les personnes dont les consommations sont importées », « ne pas se fier
uniquement aux noms et prénoms »).

Le fichier donne, pour chaque prestation, le matricule de la personne, celui de sa famille (le même sans ses deux derniers chiffres), son
nom, sa date de naissance, son sexe et son lien. Les contrats ont rarement le matricule (5 personnes sur 42 sur la base locale), mais ont
toujours la date de naissance. Une personne est reconnue, dans l'ordre :
1. VERIFIE    : rattachement confirmé par un utilisateur (lephare_sante_rattachement), retenu pour tous les imports suivants ;
2. MATRICULE  : même matricule, confirmé par la date de naissance ou par le nom (un matricule posé sur une autre personne est écarté) ;
3. NAISSANCE  : même date de naissance et même nom à l'orthographe près, chez le souscripteur du fichier d'abord ;
4. FAMILLE    : famille déjà reconnue par un autre de ses membres (du fichier ou des mois déjà importés), et même date de naissance.
Le nom seul ne reconnaît personne : il ne donne qu'une proposition, à confirmer avant l'import (« À vérifier »). Une personne que rien ne
rapproche est « Non reconnue » : l'utilisateur la désigne dans la liste des assurés, ou la déclare absente du contrat ; sa consommation
reste alors comptée avec sa famille.

Une personne reconnue apporte sa formule, son entreprise, sa police et ses taux ; le contrat sert de référence :
- écarts d'identité (naissance, sexe, lien, matricule), de formule (collège du fichier), soins hors de la période de couverture ;
- montants : remboursé = réclamé x taux de la formule - exclus - dépassement (vérifié sur 387 des 388 prestations de 2026 ; la colonne TM
  du fichier vaut 0 pour la pharmacie, le taux vient donc du contrat). Un écart est signalé, jamais réécrit : le fichier dit ce qui a été payé.

La statistique MINENE et l'analyse des consommations rattachent les dépenses aux familles par cette même reconnaissance.

GET    /api/consommations/minene/rattachements/              reconnaissance des prestations importées de l'exercice (consommations.view)
POST   /api/consommations/minene/rattachements/              rattachement confirmé : MatriculeBeneficiaire, MatriculeAssure, Nom, IdAffilie
                                                             (vide : absente du contrat) (consommations.import)
DELETE /api/consommations/minene/rattachements/<matricule>/  rattachement retiré (consommations.import)
"""

import datetime as dt
import re
from collections import Counter, defaultdict
from decimal import ROUND_HALF_UP, Decimal
from difflib import SequenceMatcher

from django.db import connection
from rest_framework import permissions, status
from rest_framework.decorators import api_view, authentication_classes, permission_classes

from production.minene_package import ID_PRODUIT_SANTE, SQL_MINENE
from production.periode_contrat import periode_contrat
from production.renouvellement import AUTHENTIFICATION, _lignes

from .consommations import ErreurConsommation, _reponse, lire_date
from .consommations_minene import GARANT_MINENE, cle_nom, entreprise_de, famille_du_matricule
from .consommations_statistiques import _json, matricule_gestionnaire

ZERO, CENT = Decimal(0), Decimal(100)
VERIFIE, MATRICULE, NAISSANCE, FAMILLE = "VERIFIE", "MATRICULE", "NAISSANCE", "FAMILLE"
MODES = {VERIFIE: "Vérifiée", MATRICULE: "Matricule", NAISSANCE: "Date de naissance et nom", FAMILLE: "Famille et date de naissance"}
RECONNUE, A_VERIFIER, NON_RECONNUE, ABSENTE = "RECONNUE", "A_VERIFIER", "NON_RECONNUE", "ABSENTE"
PERSONNE = "PERSONNE"  # décision enregistrée : la personne désignée (l'autre décision : ABSENTE)
A_TRAITER = (A_VERIFIER, NON_RECONNUE)
LIENS = {"A": "Assuré principal", "C": "Conjoint", "E": "Enfant"}
SEXES = {"M": "Homme", "F": "Femme"}
# Arrondis du gestionnaire, au franc, sur le remboursé et sur l'exclusion
TOLERANCE = Decimal(2)
TABLE_ABSENTE = "Base de données à mettre à jour avant de confirmer un assuré : migration production 0256 (rattachements des consommations)."


# ------------------------------------------------------------------ noms
def _mot_proche(a, b):
    """Même mot à l'orthographe près (« PHILIPPE » / « PILIPE », « HERMANN » / « HERMAN ») ou initiale (« F. » / « FABRICE »)."""
    if a == b:
        return True
    if len(a) == 1 or len(b) == 1:
        return a[0] == b[0]
    return min(len(a), len(b)) >= 4 and SequenceMatcher(None, a, b).ratio() >= 0.8


def meme_personne(nom_releve, nom_lephare):
    """Même assuré : chaque mot du nom le plus court (au moins deux mots de plus d'une lettre) retrouve un mot distinct de l'autre, à
    l'identique d'abord, puis à l'orthographe près ou par son initiale (« GORI JEAN PHILIPPE F. » = « GORI JEAN PILIPE FABRICE »)."""
    a, b = cle_nom(nom_releve).split(), cle_nom(nom_lephare).split()
    petit, grand = (a, b) if len(a) <= len(b) else (b, a)
    if sum(1 for m in petit if len(m) > 1) < 2:
        return False
    restants, a_rapprocher = list(grand), []
    for mot in petit:
        if mot in restants:
            restants.remove(mot)
        else:
            a_rapprocher.append(mot)
    for mot in sorted(a_rapprocher, key=len, reverse=True):
        trouve = next((x for x in restants if _mot_proche(mot, x)), None)
        if trouve is None:
            return False
        restants.remove(trouve)
    return True


def _cles(*noms):
    return {c for n in noms for c in (cle_nom(n), cle_nom(n, False))} - {""}


def _meme_souscripteur(personne, membre):
    return bool(_cles(personne["Souscripteur"], personne["PoliceReleve"]) & _cles(membre["Souscripteur"]))


# ------------------------------------------------------------------ personnes du fichier
def personnes_du_releve(prestations):
    """{matricule: personne} des prestations d'un fichier ou de la base : identité, famille, entreprise, collège et cumul. Identité =
    valeur la plus fréquente (une ligne mal saisie ne change pas la personne)."""
    personnes, valeurs = {}, defaultdict(lambda: defaultdict(Counter))
    for p in prestations:
        matricule = p.get("matricule_beneficiaire")
        if not matricule:
            continue
        x = personnes.setdefault(matricule, {
            "Matricule": matricule, "Famille": None, "Prestations": 0, "Rembourse": ZERO, "PremierSoin": None, "DernierSoin": None})
        x["Famille"] = x["Famille"] or p.get("matricule_assure") or famille_du_matricule(matricule)
        x["Prestations"] += 1
        x["Rembourse"] += Decimal(p.get("mt_rembourse") or 0)
        soins = p.get("date_soins_retenue") or p.get("date_soins")
        if soins:
            x["PremierSoin"] = min(filter(None, [x["PremierSoin"], soins]))
            x["DernierSoin"] = max(filter(None, [x["DernierSoin"], soins]))
        lues = {"Nom": p.get("beneficiaire"), "Assure": p.get("assure"), "Naissance": p.get("date_naissance"), "Sexe": (p.get("sexe") or "").strip().upper()[:1],
                "Lien": (p.get("statut") or "").strip().upper()[:1], "Souscripteur": entreprise_de(p), "PoliceReleve": p.get("police"),
                "College": p.get("college")}
        for champ, valeur in lues.items():
            if valeur:
                valeurs[matricule][champ][valeur] += 1
    for matricule, x in personnes.items():
        for champ in ("Nom", "Assure", "Naissance", "Sexe", "Lien", "Souscripteur", "PoliceReleve", "College"):
            comptes = valeurs[matricule][champ]
            x[champ] = comptes.most_common(1)[0][0] if comptes else None if champ == "Naissance" else ""
    return personnes


# ------------------------------------------------------------------ reconnaissance
def _un_seul(candidats):
    """La personne si les candidats n'en désignent qu'une (présente dans plusieurs polices : celle en vigueur, la plus récente), sinon None."""
    if not candidats:
        return None
    premier = candidats[0]
    if any(m["Naissance"] != premier["Naissance"] or not meme_personne(m["Nom"], premier["Nom"]) for m in candidats[1:]):
        return None
    return max(candidats, key=lambda m: (m["EnVigueur"], m["Effet"] or dt.date.min, m["IdAffilie"]))


def _membre_du_lien(lien, membres):
    """Personne d'un rattachement confirmé : son affiliation, sinon la même personne dans la composition actuelle (avenant, renouvellement)."""
    exact = [m for m in membres if m["IdAffilie"] == lien["idaffilie"]]
    if exact:
        return exact[0]
    memes = [m for m in membres if m["Naissance"] == lien["date_naissance"] and cle_nom(m["Nom"]) == cle_nom(lien["nom"])]
    de_la_police = [m for m in memes if m["Police"] == lien["police"]]
    return _un_seul(de_la_police or memes)


def _certaine(personne, membres):
    """(membre, mode) par le matricule, puis par la date de naissance et le nom ; (None, None) sinon."""
    m = _un_seul([x for x in membres if x["Matricule"] == personne["Matricule"]
                  and ((personne["Naissance"] and x["Naissance"] == personne["Naissance"]) or meme_personne(personne["Nom"], x["Nom"]))])
    if m:
        return m, MATRICULE
    if personne["Naissance"]:
        memes = [x for x in membres if x["Naissance"] == personne["Naissance"] and meme_personne(personne["Nom"], x["Nom"])]
        m = _un_seul([x for x in memes if _meme_souscripteur(personne, x)]) or _un_seul(memes)
        if m:
            return m, NAISSANCE
    return None, None


def _propositions(personne, membres, adherent, pris):
    """Assurés à proposer pour une personne non reconnue : même nom (dans la famille, chez le souscripteur, ailleurs), puis même date de
    naissance chez le souscripteur ; jamais une personne déjà reconnue sous un autre matricule."""
    libres = [m for m in membres if m["IdAffilie"] not in pris]

    def rang(m):
        proche = 0 if m["IdAdherent"] == adherent and adherent else 1 if _meme_souscripteur(personne, m) else 2
        if meme_personne(personne["Nom"], m["Nom"]):
            return proche
        if personne["Naissance"] and m["Naissance"] == personne["Naissance"] and proche < 2:
            return 3 + proche
        return None

    notes = [(rang(m), not m["EnVigueur"], -m["IdAffilie"], m) for m in libres]
    return [n[-1] for n in sorted((n for n in notes if n[0] is not None), key=lambda n: n[:3])][:3]


def identifier(personnes, membres, liens=None, connues=None):
    """Reconnaissance de chaque personne du fichier ({matricule: personne}) parmi les membres des contrats. liens : rattachements
    confirmés ({matricule: ligne de lephare_sante_rattachement}) ; connues : familles reconnues dans les mois déjà importés ({famille du
    gestionnaire: IdAdherent}). Renvoie ({matricule: {Statut, Mode, Membre, Propositions}}, {famille du gestionnaire: IdAdherent})."""
    liens, resultats = liens or {}, {}
    for matricule, p in personnes.items():
        lien = liens.get(matricule)
        if lien and lien["decision"] == ABSENTE:
            resultats[matricule] = {"Statut": ABSENTE, "Mode": None, "Membre": None, "Propositions": []}
            continue
        membre, mode = (_membre_du_lien(lien, membres), VERIFIE) if lien else (None, None)
        if membre is None:
            membre, mode = _certaine(p, membres)
        resultats[matricule] = {"Statut": RECONNUE if membre else NON_RECONNUE, "Mode": mode, "Membre": membre, "Propositions": []}

    def adherents():
        """Famille du contrat de chaque famille du gestionnaire : celle de la majorité de ses membres reconnus, l'assuré principal d'abord."""
        voix = defaultdict(Counter)
        for matricule, r in resultats.items():
            if r["Membre"] and personnes[matricule]["Famille"]:
                voix[personnes[matricule]["Famille"]][r["Membre"]["IdAdherent"]] += 2 if personnes[matricule]["Lien"] == "A" else 1
        return {**(connues or {}), **{famille: c.most_common(1)[0][0] for famille, c in voix.items()}}

    familles = adherents()
    for matricule, r in resultats.items():
        p = personnes[matricule]
        if r["Statut"] != NON_RECONNUE or not p["Naissance"] or p["Famille"] not in familles:
            continue
        memes = [m for m in membres if m["IdAdherent"] == familles[p["Famille"]] and m["Naissance"] == p["Naissance"]]
        if len(memes) == 1:
            r.update({"Statut": RECONNUE, "Mode": FAMILLE, "Membre": memes[0]})
    pris = {r["Membre"]["IdAffilie"] for r in resultats.values() if r["Membre"]}
    for matricule, r in resultats.items():
        if r["Statut"] == NON_RECONNUE:
            r["Propositions"] = _propositions(personnes[matricule], membres, familles.get(personnes[matricule]["Famille"]), pris)
            if r["Propositions"]:
                r["Statut"] = A_VERIFIER
    return resultats, adherents()


# ------------------------------------------------------------------ contrôles
def _ecart(libelle, fichier, contrat):
    return {"Libelle": libelle, "Fichier": fichier, "Contrat": contrat}


def ecarts_identite(personne, membre, membres):
    """Ce que le fichier et le contrat disent différemment de la personne reconnue."""
    ecarts = []
    if personne["Naissance"] and membre["Naissance"] and personne["Naissance"] != membre["Naissance"]:
        ecarts.append(_ecart("Date de naissance", personne["Naissance"], membre["Naissance"]))
    if not meme_personne(personne["Nom"], membre["Nom"]):
        ecarts.append(_ecart("Nom", personne["Nom"], membre["Nom"]))
    if personne["Sexe"] in SEXES and membre["Sexe"] in SEXES and personne["Sexe"] != membre["Sexe"]:
        ecarts.append(_ecart("Sexe", SEXES[personne["Sexe"]], SEXES[membre["Sexe"]]))
    if personne["Lien"] in LIENS and membre["Lien"] in LIENS and personne["Lien"] != membre["Lien"]:
        ecarts.append(_ecart("Lien", LIENS[personne["Lien"]], LIENS[membre["Lien"]]))
    autre = next((m for m in membres if m["Matricule"] == personne["Matricule"] and m["EnVigueur"] and m["IdAffilie"] != membre["IdAffilie"]
                  and not meme_personne(m["Nom"], membre["Nom"])), None)
    if autre:
        ecarts.append(_ecart("Matricule", personne["Matricule"], f"porté par {autre['Nom']}"))
    elif membre["Matricule"] and membre["Matricule"] != personne["Matricule"]:
        ecarts.append(_ecart("Matricule", personne["Matricule"], membre["Matricule"]))
    return ecarts


def college_du_releve(texte):
    """Formule et taux écrits dans le collège du gestionnaire : « COLLEGE SOAC 80% FAMILLE PLUS - CI » -> (FAMILLE PLUS, 80)."""
    t = cle_nom(str(texte or "").replace("%", " POURCENT "))
    formule = next((f for f in ("FAMILLE PLUS", "FAMILLE", "SOLO") if re.search(rf"\b{f}\b", t)), None)
    taux = re.search(r"\b(\d{2,3}) POURCENT\b", t)
    return formule, int(taux.group(1)) if taux else None


def ecart_formule(college, membre):
    """Écart entre le collège du gestionnaire et la formule du contrat (formule ou taux des soins externes), None s'ils concordent."""
    formule, taux = college_du_releve(college)
    au_contrat = membre["TauxExterne"]
    autre_formule = formule and membre["Formule"] and cle_nom(membre["Formule"]) in ("SOLO", "FAMILLE", "FAMILLE PLUS") and formule != cle_nom(membre["Formule"])
    autre_taux = taux and au_contrat and Decimal(taux) != Decimal(au_contrat)
    if not (autre_formule or autre_taux):
        return None
    ecrit = lambda f, t: " ".join(x for x in (f, f"{int(t)} %" if t else "") if x)  # noqa: E731
    return _ecart("Formule", ecrit(formule or membre["Formule"], taux), ecrit(membre["Formule"], au_contrat))


def montant_attendu(prestation, membre):
    """Remboursement attendu au taux de la formule du contrat (soins externes ou hospitalisation : le plus proche du remboursé) : réclamé
    x taux - exclus - dépassement, jamais négatif. (montant, taux), None sans taux au contrat."""
    reclame = Decimal(prestation.get("mt_reclame") or 0)
    retire = Decimal(prestation.get("exclusion") or 0) + Decimal(prestation.get("depassement") or 0)
    rembourse = Decimal(prestation.get("mt_rembourse") or 0)
    possibles = []
    for taux in {membre["TauxExterne"], membre["TauxHospitalisation"]} - {None}:
        attendu = max(ZERO, (reclame * Decimal(taux) / CENT - retire)).quantize(Decimal(1), ROUND_HALF_UP)
        possibles.append((abs(rembourse - attendu), attendu, taux))
    return min(possibles)[1:] if possibles else None


def hors_couverture(prestation, membre):
    """Soins d'avant l'entrée dans la police (effet d'une affaire nouvelle, adhésion), d'après la sortie ou l'échéance du contrat."""
    soins = prestation.get("date_soins_retenue") or prestation.get("date_soins")
    if not soins:
        return False
    return bool((membre["Entree"] and soins < membre["Entree"]) or (membre["Sortie"] and soins > membre["Sortie"])
                or (membre["Echeance"] and soins > membre["Echeance"]))


# ------------------------------------------------------------------ bilan
def _fiche(m):
    """Membre d'un contrat, pour l'écran."""
    return {"IdAffilie": m["IdAffilie"], "IdAdherent": m["IdAdherent"], "Nom": m["Nom"], "Naissance": m["Naissance"], "Lien": m["Lien"],
            "Principal": m["Principal"], "Formule": m["Formule"], "Police": m["Police"], "Souscripteur": m["Souscripteur"], "EnVigueur": m["EnVigueur"]}


def bilan(prestations, membres, liens=None, autres=(), connues=None):
    """Reconnaissance des prestations d'un fichier (ou de la base) : résumé, personnes à vérifier, familles reconnues avec leur contrat et
    leurs écarts, contrôle des montants. autres : personnes des contrats Santé hors MINENE, de même date de naissance ; connues : familles
    reconnues dans les mois déjà importés."""
    prestations = list(prestations)
    personnes = personnes_du_releve(prestations)
    resultats, adherents = identifier(personnes, membres, liens, connues)
    par_adherent = defaultdict(list)
    for m in membres:
        par_adherent[m["IdAdherent"]].append(m)

    def reference(matricule):
        """Contrat de référence d'une personne : le sien, sinon celui de sa famille."""
        membre = resultats[matricule]["Membre"]
        if membre:
            return membre
        de_la_famille = par_adherent.get(adherents.get(personnes[matricule]["Famille"]))
        return de_la_famille[0] if de_la_famille else None

    def entreprise(x):
        """Souscripteur du contrat qui porte le nom écrit dans le fichier (« SOCIETE X ( S.X ) » = « SOCIETE X »), sinon ce nom."""
        return next((m["Souscripteur"] for m in membres if _meme_souscripteur(x, m)), x["Souscripteur"])

    controlees, montants, hors = 0, [], defaultdict(lambda: {"Prestations": 0, "Rembourse": ZERO})
    for p in prestations:
        matricule = p.get("matricule_beneficiaire")
        ref = reference(matricule) if matricule in personnes else None
        if not ref:
            continue
        if hors_couverture(p, ref):
            hors[matricule]["Prestations"] += 1
            hors[matricule]["Rembourse"] += Decimal(p.get("mt_rembourse") or 0)
        attendu = montant_attendu(p, ref)
        if attendu is None:
            continue
        controlees += 1
        rembourse = Decimal(p.get("mt_rembourse") or 0)
        if abs(rembourse - attendu[0]) > TOLERANCE:
            montants.append({"NumeroPrest": p.get("numero_prest"), "Matricule": matricule, "Nom": personnes[matricule]["Nom"],
                             "Entreprise": ref["Souscripteur"], "Soins": p.get("date_soins_retenue") or p.get("date_soins"), "Poste": p.get("famille") or "",
                             "Reclame": Decimal(p.get("mt_reclame") or 0), "Exclus": Decimal(p.get("exclusion") or 0), "Taux": attendu[1],
                             "Attendu": attendu[0], "Rembourse": rembourse, "Ecart": rembourse - attendu[0]})

    familles = {}
    for matricule, x in personnes.items():
        r, ref = resultats[matricule], reference(matricule)
        cle = ref["IdAdherent"] if ref else f"M{x['Famille'] or matricule}"
        f = familles.setdefault(cle, {
            "Cle": str(cle), "Code": x["Famille"], "Reconnue": bool(ref), "Assure": ref["Principal"] if ref else x["Assure"] or x["Nom"],
            "Entreprise": ref["Souscripteur"] if ref else entreprise(x), "Police": ref["Police"] if ref else "", "IdContrat": ref["IdContrat"] if ref else None,
            "Formule": ref["Formule"] if ref else "", "TauxExterne": ref["TauxExterne"] if ref else None,
            "TauxHospitalisation": ref["TauxHospitalisation"] if ref else None, "Plafond": ref["Plafond"] if ref else None,
            "Effet": ref["Effet"] if ref else None, "Echeance": ref["Echeance"] if ref else None, "EnVigueur": ref["EnVigueur"] if ref else None,
            "Prestations": 0, "Rembourse": ZERO, "Ecarts": [], "Personnes": []})
        f["Prestations"] += x["Prestations"]
        f["Rembourse"] += x["Rembourse"]
        if ref:
            ecart = ecart_formule(x["College"], ref)
            if ecart and ecart not in f["Ecarts"]:
                f["Ecarts"].append(ecart)
        f["Personnes"].append({
            **{c: x[c] for c in ("Matricule", "Nom", "Naissance", "Sexe", "Lien", "Prestations", "Rembourse", "PremierSoin", "DernierSoin")},
            "Statut": r["Statut"], "Mode": r["Mode"], "LibelleMode": MODES.get(r["Mode"], ""), "Membre": _fiche(r["Membre"]) if r["Membre"] else None,
            "Ecarts": ecarts_identite(x, r["Membre"], membres) if r["Membre"] else [], "HorsCouverture": hors.get(matricule)})
    liste = sorted(familles.values(), key=lambda f: (cle_nom(f["Entreprise"]), f["Code"] or 0))
    for f in liste:
        f["Personnes"].sort(key=lambda p: p["Matricule"])
        f["AVerifier"] = sum(1 for p in f["Personnes"] if p["Statut"] in A_TRAITER)
        f["NombreEcarts"] = len(f["Ecarts"]) + sum(len(p["Ecarts"]) + bool(p["HorsCouverture"]) for p in f["Personnes"])

    a_verifier = []
    for matricule, x in sorted(personnes.items()):
        r = resultats[matricule]
        if r["Statut"] not in A_TRAITER:
            continue
        ref = reference(matricule)
        ailleurs = next((a for a in autres if a["Naissance"] == x["Naissance"] and meme_personne(x["Nom"], a["Nom"])), None)
        a_verifier.append({
            **{c: x[c] for c in ("Matricule", "Famille", "Nom", "Assure", "Naissance", "Sexe", "Lien", "Prestations", "Rembourse")},
            "Entreprise": entreprise(x), "Statut": r["Statut"], "Propositions": [_fiche(m) for m in r["Propositions"]],
            "FamilleReconnue": {"IdAdherent": ref["IdAdherent"], "Principal": ref["Principal"], "Formule": ref["Formule"], "Police": ref["Police"]} if ref else None,
            "AutreContrat": {"Nom": ailleurs["Nom"], "Police": ailleurs["Police"], "Programme": ailleurs["Programme"]} if ailleurs else None})
    statuts = Counter(r["Statut"] for r in resultats.values())
    modes = Counter(r["Mode"] for r in resultats.values() if r["Mode"])
    pris = {r["Membre"]["IdAffilie"] for r in resultats.values() if r["Membre"]}
    return {
        "Resume": {"Personnes": len(personnes), "Reconnues": statuts[RECONNUE], "AVerifier": sum(statuts[s] for s in A_TRAITER), "Absentes": statuts[ABSENTE],
                   "Familles": len(liste), "FamillesReconnues": sum(1 for f in liste if f["Reconnue"]), "Entreprises": len({f["Entreprise"] for f in liste}),
                   "Ecarts": sum(f["NombreEcarts"] for f in liste),
                   "Modes": [{"Code": m, "Libelle": libelle, "Personnes": modes[m]} for m, libelle in MODES.items() if modes[m]]},
        "AVerifier": a_verifier, "Familles": liste,
        "Montants": {"Controlees": controlees, "Conformes": controlees - len(montants), "Ecarts": montants},
        # Assurés à désigner à la main : ceux des contrats en vigueur que le fichier n'a pas déjà
        "Assures": [_fiche(m) for m in sorted(membres, key=lambda m: (cle_nom(m["Souscripteur"]), m["IdAdherent"], m["IdAffilie"]))
                    if m["EnVigueur"] and m["IdAffilie"] not in pris],
    }


# ------------------------------------------------------------------ base
# Dernière période de chaque police MINENE commencée à l'arrêté, échue ou résiliée comprise (les soins peuvent dater d'avant)
SQL_CONTRATS = f"""
    SELECT DISTINCT ON (TRIM(c.numeropolice)) c.idcontrat, c.iddevis, TRIM(c.numeropolice) AS police, a.codeavenant, c.dateeffet::date AS effet,
           c.dateexpiration::date AS echeance, TRIM(COALESCE(cl.nom, '') || ' ' || COALESCE(cl.prenoms, '')) AS souscripteur,
           (SELECT MIN(r.dateeffet)::date FROM stdcontrat r JOIN stdavenant ar ON ar.idavenant = r.idavenant
            WHERE TRIM(r.numeropolice) = TRIM(c.numeropolice) AND ar.codeavenant = 'RES' AND COALESCE(r.idcontratannulation, 0) = 0
              AND r.dateeffet >= c.dateeffet) AS resiliation
    FROM stdcontrat c
    JOIN stddevis d ON d.iddevis = c.iddevis
    JOIN stdavenant a ON a.idavenant = c.idavenant
    LEFT JOIN stdclient cl ON cl.idclient = c.idclient
    WHERE c.idproduit = {ID_PRODUIT_SANTE} AND COALESCE(c.idcontratannulation, 0) = 0 AND a.codeavenant IN ('AFN', 'REN', 'RPP', 'TRP')
      AND {SQL_MINENE} AND c.dateeffet::date <= %(arrete)s
    ORDER BY TRIM(c.numeropolice), c.dateeffet DESC, c.idcontrat DESC
"""

SQL_MEMBRES = """
    SELECT ad.iddevis, ad.idadherent, af.idaffilie, UPPER(LEFT(TRIM(COALESCE(af.lien, '')), 1)) AS lien,
           TRIM(COALESCE(af.nom, '') || ' ' || COALESCE(af.prenom, '')) AS nom, UPPER(LEFT(TRIM(COALESCE(af.sexe, '')), 1)) AS sexe,
           af.datenaissance::date AS naissance, af.dateadhesion::date AS adhesion, TRIM(COALESCE(af.matricule, '')) AS matricule,
           LEAST(ad.datesortie::date, af.datesortie::date) AS sortie, COALESCE(ad.actif, TRUE) AND COALESCE(af.actif, TRUE) AS actif,
           COALESCE(NULLIF(TRIM(sf.option), ''), TRIM(o.libelleoffre)) AS formule, sf.tauxsoinsexternes, sf.tauxhospitalisation, sf.plafondannuel
    FROM stdadherent ad
    JOIN stdaffilie af ON af.idadherent = ad.idadherent AND af.iddevis = ad.iddevis
    LEFT JOIN stdfiliale f ON f.idfiliale = ad.idfiliale
    CROSS JOIN LATERAL (SELECT COALESCE((SELECT s.idoffre FROM lephare_sante_formule s WHERE s.idoffre = f.idoffresante),
                                        (SELECT dd.idoffre FROM stddevisdetail dd WHERE dd.iddevis = ad.iddevis ORDER BY dd.iddevisdetail LIMIT 1))
                        AS idoffre) x
    LEFT JOIN stdoffre o ON o.idoffre = x.idoffre
    LEFT JOIN lephare_sante_formule sf ON sf.idoffre = x.idoffre
    WHERE ad.iddevis = ANY(%s)
    ORDER BY ad.iddevis, ad.idadherent, CASE UPPER(LEFT(TRIM(COALESCE(af.lien, '')), 1)) WHEN 'A' THEN 0 WHEN 'C' THEN 1 ELSE 2 END, af.idaffilie
"""

# Contrats Santé hors MINENE (Oreole Santé, Santé classique) des personnes non reconnues, retrouvées par leur date de naissance
SQL_AUTRES = f"""
    SELECT DISTINCT ON (TRIM(c.numeropolice), af.nom, af.prenom, af.datenaissance) TRIM(c.numeropolice) AS police,
           TRIM(COALESCE(af.nom, '') || ' ' || COALESCE(af.prenom, '')) AS nom, af.datenaissance::date AS naissance,
           CASE WHEN EXISTS (SELECT 1 FROM stddevisdetail dd JOIN stdoffre o ON o.idoffre = dd.idoffre
                             WHERE dd.iddevis = d.iddevis AND o.libelleoffre ILIKE '%%OREOLE%%') THEN 'Oreole Santé' ELSE 'Santé classique' END AS programme
    FROM stdaffilie af
    JOIN stdcontrat c ON c.iddevis = af.iddevis
    JOIN stddevis d ON d.iddevis = c.iddevis
    WHERE af.datenaissance::date = ANY(%s) AND c.idproduit = {ID_PRODUIT_SANTE} AND COALESCE(c.idcontratannulation, 0) = 0
      AND c.dateexpiration::date >= %s AND NOT {SQL_MINENE}
    ORDER BY TRIM(c.numeropolice), af.nom, af.prenom, af.datenaissance, c.dateeffet DESC
"""

SQL_PRESTATIONS = """
    SELECT p.* FROM lephare_sante_prestation p
    WHERE p.garant = %s AND p.date_cloture BETWEEN %s AND %s
    ORDER BY p.date_cloture, p.numero_prest
"""


# Une ligne par personne des mois déjà importés : leurs familles restent connues quand un fichier ne contient qu'un de leurs membres
SQL_PERSONNES_IMPORTEES = """
    SELECT DISTINCT ON (p.matricule_beneficiaire) p.matricule_beneficiaire, p.matricule_assure, p.beneficiaire, p.assure, p.date_naissance, p.statut,
           p.souscripteur, p.police
    FROM lephare_sante_prestation p WHERE p.garant = %s
    ORDER BY p.matricule_beneficiaire, p.date_cloture DESC NULLS LAST, p.numero_prest DESC
"""


def membres_minene(cursor, arrete):
    """Personnes des contrats MINENE à l'arrêté (dernière période de chaque police, avenants compris), avec leur contrat et leur formule."""
    contrats = {}
    for c in _lignes(cursor, SQL_CONTRATS, {"arrete": arrete}):
        c["composition"] = (periode_contrat(cursor, c["idcontrat"]) or {}).get("IdDevisComposition") or c["iddevis"]
        contrats[c["composition"]] = c
    membres, principaux = [], {}
    for l in _lignes(cursor, SQL_MEMBRES, [list(contrats)]) if contrats else []:
        c = contrats[l["iddevis"]]
        principaux.setdefault(l["idadherent"], l["nom"])
        entree = max(filter(None, [c["effet"], l["adhesion"]]), default=None) if c["codeavenant"] == "AFN" else l["adhesion"]
        fin = min(filter(None, [c["echeance"], c["resiliation"]]), default=None)
        sorti = not l["actif"] or (l["sortie"] is not None and l["sortie"] <= arrete)
        membres.append({
            "IdAffilie": l["idaffilie"], "IdAdherent": l["idadherent"], "IdContrat": c["idcontrat"], "Police": c["police"], "Souscripteur": c["souscripteur"],
            "Principal": principaux[l["idadherent"]], "Nom": l["nom"], "Naissance": l["naissance"], "Sexe": l["sexe"], "Lien": l["lien"],
            "Matricule": matricule_gestionnaire(l["matricule"]), "Formule": l["formule"] or "", "TauxExterne": l["tauxsoinsexternes"],
            "TauxHospitalisation": l["tauxhospitalisation"], "Plafond": l["plafondannuel"], "Effet": c["effet"], "Echeance": fin, "Entree": entree,
            "Sortie": l["sortie"], "EnVigueur": not sorti and (fin is None or fin >= arrete)})
    return membres


def _memorisable(cursor):
    """Migration production 0256 appliquée : les rattachements confirmés se gardent."""
    cursor.execute("SELECT to_regclass('public.lephare_sante_rattachement') IS NOT NULL")
    return bool(cursor.fetchone()[0])


def _liens(cursor):
    return {l["matricule_beneficiaire"]: l for l in _lignes(cursor, "SELECT * FROM lephare_sante_rattachement")}


def _familles_importees(cursor, membres, liens):
    return identifier(personnes_du_releve(_lignes(cursor, SQL_PERSONNES_IMPORTEES, [GARANT_MINENE])), membres, liens)[1]


def familles_reconnues(cursor, prestations, arrete):
    """Pour la statistique : {famille du gestionnaire: IdAdherent de la composition en vigueur} et nombre de personnes à vérifier."""
    membres, liens = membres_minene(cursor, arrete), _liens(cursor) if _memorisable(cursor) else {}
    resultats, adherents = identifier(personnes_du_releve(prestations), membres, liens, _familles_importees(cursor, membres, liens))
    return adherents, sum(1 for r in resultats.values() if r["Statut"] in A_TRAITER)


def reconnaitre(cursor, prestations, arrete=None):
    """Bilan de reconnaissance de prestations (fichier analysé ou base) à l'arrêté, la dernière clôture par défaut."""
    prestations = list(prestations)
    arrete = arrete or max((p["date_cloture"] for p in prestations if p.get("date_cloture")), default=None) or dt.date.today()
    memorisable = _memorisable(cursor)
    membres, liens = membres_minene(cursor, arrete), _liens(cursor) if memorisable else {}
    connues = _familles_importees(cursor, membres, liens)
    resultat = bilan(prestations, membres, liens, connues=connues)
    naissances = sorted({p["Naissance"] for p in resultat["AVerifier"] if p["Naissance"] and not p["Propositions"]})
    if naissances:
        autres = [{"Police": l["police"], "Nom": l["nom"], "Naissance": l["naissance"], "Programme": l["programme"]}
                  for l in _lignes(cursor, SQL_AUTRES, [naissances, dt.date(arrete.year, 1, 1)])]
        if autres:
            resultat = bilan(prestations, membres, liens, autres, connues)
    return {"Arrete": arrete, "Memorisable": memorisable, **resultat}


def refuser_si_a_verifier(cursor, prestations):
    """Import d'un fichier MINENE : refusé tant qu'une personne n'est pas reconnue, désignée ou déclarée absente du contrat."""
    if not _memorisable(cursor):
        return
    restantes = reconnaitre(cursor, prestations)["AVerifier"]
    if restantes:
        noms = ", ".join(p["Nom"] for p in restantes[:3]) + (" et d'autres" if len(restantes) > 3 else "")
        raise ErreurConsommation(f"{len(restantes)} personne{'s' if len(restantes) > 1 else ''} à vérifier avant l'import : {noms}.")


def rattachements(params):
    """Reconnaissance des prestations MINENE déjà importées, de l'exercice de l'arrêté (dernière clôture par défaut)."""
    with connection.cursor() as cursor:
        arrete = lire_date(params.get("arrete"))
        if not arrete:
            cursor.execute("SELECT MAX(date_cloture) FROM lephare_sante_prestation WHERE garant = %s", [GARANT_MINENE])
            arrete = (cursor.fetchone() or [None])[0] or dt.date.today()
        return _json(reconnaitre(cursor, _lignes(cursor, SQL_PRESTATIONS, [GARANT_MINENE, dt.date(arrete.year, 1, 1), arrete]), arrete))


def confirmer(donnees, user):
    """Rattachement confirmé d'une personne du gestionnaire : l'assuré désigné (IdAffilie d'un contrat MINENE), sinon absente du contrat."""
    matricule, famille = matricule_gestionnaire(donnees.get("MatriculeBeneficiaire")), matricule_gestionnaire(donnees.get("MatriculeAssure"))
    if not matricule:
        raise ErreurConsommation("Matricule de la personne manquant.")
    with connection.cursor() as cursor:
        if not _memorisable(cursor):
            raise ErreurConsommation(TABLE_ABSENTE)
        personne = None
        if donnees.get("IdAffilie"):
            try:
                identifiant = int(donnees["IdAffilie"])
            except (TypeError, ValueError):
                raise ErreurConsommation("Assuré illisible.") from None
            trouve = _lignes(cursor, f"""
                SELECT af.idaffilie, TRIM(COALESCE(af.nom, '') || ' ' || COALESCE(af.prenom, '')) AS nom, af.datenaissance::date AS naissance,
                       TRIM(c.numeropolice) AS police
                FROM stdaffilie af JOIN stdcontrat c ON c.iddevis = af.iddevis JOIN stddevis d ON d.iddevis = c.iddevis
                WHERE af.idaffilie = %s AND COALESCE(c.idcontratannulation, 0) = 0 AND {SQL_MINENE} LIMIT 1""", [identifiant])
            if not trouve:
                raise ErreurConsommation("Cette personne n'est dans aucun contrat MINENE Santé.")
            personne = trouve[0]
        operateur = ((user.get_full_name() if hasattr(user, "get_full_name") else "") or getattr(user, "email", "") or "")[:150]
        cursor.execute("""
            INSERT INTO lephare_sante_rattachement (matricule_beneficiaire, matricule_assure, nom_releve, decision, idaffilie, police, nom, date_naissance,
                                                    idoperateur, operateur)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (matricule_beneficiaire) DO UPDATE SET matricule_assure = EXCLUDED.matricule_assure, nom_releve = EXCLUDED.nom_releve,
                decision = EXCLUDED.decision, idaffilie = EXCLUDED.idaffilie, police = EXCLUDED.police, nom = EXCLUDED.nom,
                date_naissance = EXCLUDED.date_naissance, idoperateur = EXCLUDED.idoperateur, operateur = EXCLUDED.operateur, datemaj = now()""",
            [matricule, famille, str(donnees.get("Nom") or "")[:200], PERSONNE if personne else ABSENTE, personne["idaffilie"] if personne else None,
             personne["police"] if personne else None, personne["nom"][:250] if personne else None, personne["naissance"] if personne else None,
             getattr(user, "id", None), operateur])
    return {"MatriculeBeneficiaire": matricule, "Decision": PERSONNE if personne else ABSENTE, "IdAffilie": personne["idaffilie"] if personne else None}


def retirer(matricule):
    """Rattachement confirmé retiré : la personne repasse par la reconnaissance automatique."""
    with connection.cursor() as cursor:
        if not _memorisable(cursor):
            raise ErreurConsommation(TABLE_ABSENTE)
        cursor.execute("DELETE FROM lephare_sante_rattachement WHERE matricule_beneficiaire = %s", [matricule])
        if not cursor.rowcount:
            raise ErreurConsommation("Aucun rattachement enregistré pour cette personne.")
    return {"MatriculeBeneficiaire": matricule, "Retire": True}


# ------------------------------------------------------------------ routes
@api_view(["GET", "POST"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
def vue_rattachements(request):
    if request.method == "GET":
        return _reponse(rattachements, request.query_params)
    return _reponse(confirmer, request.data, request.user, code=status.HTTP_201_CREATED)


@api_view(["DELETE"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
def vue_rattachement(request, matricule):
    return _reponse(retirer, matricule)
