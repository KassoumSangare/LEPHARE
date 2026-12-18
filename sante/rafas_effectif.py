"""
RAFAS : liste de l'effectif tenue par OREOLE et statistiques de l'effectif par entreprise (demande du 2026-12-18, besoins de « SANGARE.docx »).

Ordre des fichiers (réponse de l'utilisateur du 2026-12-18 : « le fichier effectif sera importé après ; le fichier des sinistres alimentera
l'application ») :
1. le fichier des sinistres du gestionnaire (relevé des prestations et feuille EFFECTIF du mois) donne à chaque personne son matricule, son
   sexe, sa police, donc son entreprise, et son collège ;
2. la liste de l'effectif d'OREOLE (modèle « EFFECTIF AU 31-10-2026.xlsx », feuille TABLEAU, même fichier à chaque fois, seul le contenu
   change) donne la zone de concentration, la famille, le statut et la date d'entrée. Chaque personne y est rapprochée des données du
   gestionnaire de la convention : nom et date de naissance, sinon nom seul, sinon date de naissance et deux mots du nom en commun. Une
   personne introuvable reçoit un matricule provisoire (négatif, le même d'un import à l'autre) ; son sexe reste non renseigné et elle est
   listée « absente des fichiers du gestionnaire ». Une personne écrite deux fois (même nom, même date de naissance) compte une fois.
EXAT AGRICULTURE et CLUB SAINT MICHEL sont deux entreprises distinctes : les statistiques ne les mélangent jamais. Le bloc sans zone en tête
de la liste est celui de CLUB SAINT MICHEL ; une « zone » qui porte le nom d'une entreprise n'est pas une zone. MISSEHI SASSANDRA reste une
zone à part, comme dans la liste.

Statistiques d'une entreprise (fonctions pures, chargées par sante/rafas.py) : zone x collège x sexe, zone x collège x statut, zone x sexe x
statut, collège x statut x sexe, tranche d'âge x collège x sexe, organisation par collège (collège, zone, famille), mouvements (comparaison
avec un effectif précédent, incorporations et retraits enregistrés, entrées par mois), points à vérifier ; classeur Excel des mêmes tableaux.
"""

import datetime as dt
import hashlib
import io
import re
from collections import Counter, defaultdict

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from .rafas_analyse import CATEGORIES, GENRES, div, ordre_tranches
from .rafas_lecture import libelle_mois, normaliser

SOURCE_LISTE = "LISTE_OREOLE"
SANS_ZONE = "Sans zone"
NR = "NR"  # sexe non renseigné
RAPPROCHEMENTS = {"MATRICULE": "Matricule du fichier", "NOM_NAISSANCE": "Nom et date de naissance", "NOM": "Nom seul",
                  "PROCHE": "Date de naissance et nom proche", "ABSENT": "Absent des fichiers du gestionnaire"}
STATUTS_COURTS = {"Assuré": "A", "Conjoint(e)": "C", "Enfant": "E", "Autre": "Autres"}
LISTE_MAX = 500


# ------------------------------------------------------------------ rapprochement de la liste d'OREOLE
def cle_nom(nom):
    """Nom comparable : majuscules sans accents, tout signe remplacé par une espace."""
    return re.sub(r"\s+", " ", re.sub(r"[^A-Z0-9]+", " ", normaliser(nom))).strip()


def matricule_provisoire(*parties):
    """Matricule négatif, stable, d'une personne ou d'une famille absente des fichiers du gestionnaire."""
    empreinte = hashlib.sha1("|".join(str(p or "") for p in parties).encode("utf-8")).hexdigest()
    return -(int(empreinte[:15], 16) % 10 ** 15 + 1)


class IndexGestionnaire:
    """Personnes connues du gestionnaire, par matricule, par nom et date de naissance, par nom, par date de naissance. Sources dans l'ordre de
    confiance : une source plus loin ne fait que compléter un champ vide (le sexe absent d'un effectif, lu dans un relevé)."""

    def __init__(self, sources):
        self.par_matricule = {}
        self.par_cle, self.par_nom, self.par_naissance = defaultdict(list), defaultdict(list), defaultdict(list)
        for s in sources:
            m = s.get("matricule")
            nom = cle_nom(s.get("nom"))
            if m is None or m < 0 or not nom:
                continue
            if m in self.par_matricule:
                connu = self.par_matricule[m]
                for k, v in s.items():
                    if connu.get(k) in (None, "") and v not in (None, ""):
                        connu[k] = v
                continue
            self.par_matricule[m] = dict(s)
            naissance = s.get("date_naissance")
            self.par_cle[(nom, naissance)].append(m)
            self.par_nom[nom].append(m)
            if naissance:
                self.par_naissance[naissance].append(m)

    def __len__(self):
        return len(self.par_matricule)

    def _choisir(self, candidats, adherent):
        """Un seul candidat : le sien ; des homonymes : celui dont l'adhérent porte le même nom, sinon aucun. Plusieurs au même adhérent : la
        même personne inscrite deux fois par le gestionnaire (famille réinscrite sous un autre numéro) ; l'inscription sans sortie d'abord,
        à égalité la source la plus sûre (la première lue)."""
        if len(candidats) == 1:
            return candidats[0]
        memes = [m for m in candidats if cle_nom(self.par_matricule[m].get("adherent")) == adherent]
        if not memes:
            return None
        return min(memes, key=lambda m: (self.par_matricule[m].get("date_sortie") is not None, candidats.index(m)))

    def trouver(self, p):
        """(matricule, mode de rapprochement) d'une personne de la liste ; (None, "ABSENT") si le gestionnaire ne la connaît pas."""
        if p.get("matricule") and p["matricule"] in self.par_matricule:
            return p["matricule"], "MATRICULE"
        nom, naissance, adherent = cle_nom(p.get("nom")), p.get("date_naissance"), cle_nom(p.get("adherent"))
        if naissance:
            m = self._choisir(self.par_cle.get((nom, naissance), []), adherent)
            if m is not None:
                return m, "NOM_NAISSANCE"
        m = self._choisir(self.par_nom.get(nom, []), adherent)
        if m is not None:
            return m, "NOM"
        if naissance:
            mots = set(nom.split())
            proches = [m for m in self.par_naissance.get(naissance, [])
                       if len(mots & set(cle_nom(self.par_matricule[m]["nom"]).split())) >= min(2, len(mots))]
            m = self._choisir(proches, adherent)
            if m is not None:
                return m, "PROCHE"
        return None, "ABSENT"


def _frequent(valeurs):
    compte = Counter(v for v in valeurs if v not in (None, ""))
    return compte.most_common(1)[0][0] if compte else None


def rapprocher(personnes, sources, ctx, entites=(), souscripteur=""):
    """Bénéficiaires à enregistrer pour la liste d'OREOLE et résumé du rapprochement.
    personnes : lire_liste ; sources : personnes du gestionnaire de la convention, la plus sûre d'abord ; ctx : Contexte de la convention
    (collège, entreprise et collège AM/O ou CADRES d'une personne du gestionnaire) ; entites : entreprises de la convention.
    Une personne introuvable prend le collège, la police et l'entreprise de sa famille, sinon ceux de son bloc de la liste (même zone) ;
    son collège AM/O ou CADRES : celui du fichier, sinon celui de sa famille, sinon celui de son bloc."""
    index = IndexGestionnaire(sources)
    entreprises = {normaliser(e): e for e in entites if e}
    vus_cle, doublons, candidats = {}, [], []
    for p in personnes:
        cle = (cle_nom(p["nom"]), p.get("date_naissance"))
        if cle in vus_cle:
            doublons.append({"Ligne": p.get("ligne"), "Nom": p["nom"], "Naissance": p.get("date_naissance"), "Adherent": p["adherent"],
                             "LigneOrigine": vus_cle[cle], "Motif": f"Déjà écrite ligne {vus_cle[cle]} : comptée une fois."})
            continue
        vus_cle[cle] = p.get("ligne")
        candidats.append((p, *index.trouver(p)))
    # Une personne du gestionnaire revient à une seule ligne de la liste : la mieux rapprochée (nom et date de naissance avant nom seul), à
    # égalité la première ; les autres lignes sont la même personne écrite autrement (famille recopiée dans une autre zone) : comptées une fois
    force = {"MATRICULE": 0, "NOM_NAISSANCE": 1, "NOM": 2, "PROCHE": 3}
    proprietaire = {}
    for rang, (_p, m, mode) in sorted(enumerate(candidats), key=lambda x: (force.get(x[1][2], 9), x[0])):
        if m is not None:
            proprietaire.setdefault(m, rang)
    lus = []
    for rang, (p, m, mode) in enumerate(candidats):
        if m is not None and proprietaire[m] != rang:
            origine = candidats[proprietaire[m]][0]
            doublons.append({"Ligne": p.get("ligne"), "Nom": p["nom"], "Naissance": p.get("date_naissance"), "Adherent": p["adherent"],
                             "LigneOrigine": origine.get("ligne"),
                             "Motif": f"Même personne que la ligne {origine.get('ligne')} ({origine['nom']}), écrite autrement : comptée une fois."})
            continue
        source = ctx.enrichir(index.par_matricule[m]) if m is not None else None
        zone, indice = p.get("zone") or "", None
        if normaliser(zone) in entreprises:  # « CLUB SAINT MICHEL » écrit dans la colonne des zones : une entreprise, pas une zone
            zone, indice = "", entreprises[normaliser(zone)]
        lus.append({"p": p, "m": m, "mode": mode, "s": source, "zone": zone, "indice": indice})

    def de_source(x, cle):
        return (x["s"] or {}).get(cle)

    def categorie_propre(x):
        return x["p"].get("categorie_fichier") or (x["s"]["_categorie"] if x["s"] else None)

    par_famille, par_bloc = defaultdict(list), defaultdict(list)
    for x in lus:
        par_famille[x["p"]["famille"]].append(x)
        par_bloc[x["p"]["bloc"]].append(x)
    famille_de, bloc_de = {}, {}
    for f, membres in par_famille.items():
        trouves = [x for x in membres if x["s"]]
        famille_de[f] = {"entreprise": _frequent(x["s"]["_entite"] for x in trouves) or _frequent(x["indice"] for x in membres),
                         "categorie": _frequent(categorie_propre(x) for x in membres),
                         "matricule_adherent": _frequent(de_source(x, "matricule_adherent") for x in trouves),
                         "source": next(iter(trouves), None)}
    for b, membres in par_bloc.items():
        trouves = [x for x in membres if x["s"]]
        bloc_de[b] = {"entreprise": _frequent(x["s"]["_entite"] for x in trouves) or _frequent(x["indice"] for x in membres),
                      "categorie": _frequent(categorie_propre(x) for x in membres),
                      "sources": {c: next((x for x in trouves if categorie_propre(x) == c), None) for c in CATEGORIES}}
    defaut = next(iter(entites), None) or souscripteur or "Non renseignée"
    beneficiaires = []
    for x in lus:
        p, s, fam, bloc = x["p"], x["s"], famille_de[x["p"]["famille"]], bloc_de[x["p"]["bloc"]]
        categorie = categorie_propre(x) or fam["categorie"] or bloc["categorie"] or "AM/O"
        entreprise = (s["_entite"] if s else None) or fam["entreprise"] or bloc["entreprise"] or defaut
        modele = s or (fam["source"] or {}).get("s") or (bloc["sources"].get(categorie) or {}).get("s") or {}
        adherent_lu = next((y for y in par_famille[p["famille"]] if y["p"]["lien"] == "A"), None)
        matricule_adherent = (fam["matricule_adherent"] or matricule_provisoire(
            "FAMILLE", cle_nom(p["adherent"]), (adherent_lu or {}).get("p", {}).get("date_naissance")))
        beneficiaires.append({
            "matricule": x["m"] if x["m"] is not None else matricule_provisoire("PERSONNE", cle_nom(p["nom"]), p.get("date_naissance")),
            "matricule_adherent": matricule_adherent, "adherent": p["adherent"][:150], "nom": p["nom"][:200],
            "date_naissance": p.get("date_naissance") or (s or {}).get("date_naissance"),
            "sexe": (p.get("sexe") or (s or {}).get("sexe") or "")[:1], "lien": (p.get("lien") or (s or {}).get("lien") or "")[:1],
            "idpolice": modele.get("idpolice"), "police": (modele.get("police") or "")[:150], "code_college": modele.get("code_college"),
            "college": (modele.get("college") or p.get("college") or "")[:150], "date_effet": (s or {}).get("date_effet"),
            "date_entree": p.get("date_entree") or (s or {}).get("date_entree"), "date_sortie": p.get("date_sortie"), "motif_sortie": "",
            "etat": "", "zone": x["zone"][:80], "entreprise": entreprise[:150], "categorie": categorie, "rapprochement": x["mode"],
            "_ligne": p.get("ligne"),
        })
    return beneficiaires, resume_rapprochement(beneficiaires, doublons)


def resume_rapprochement(beneficiaires, doublons=()):
    """Aperçu d'une liste rapprochée : par entreprise et collège (familles, A, C, E, personnes, F, M), modes de rapprochement, personnes
    absentes des fichiers du gestionnaire ou retrouvées par le nom seul, doublons."""
    groupes = {}
    for b in beneficiaires:
        cle = (b["entreprise"], b["categorie"])
        g = groupes.setdefault(cle, {"Entreprise": cle[0], "College": cle[1], "familles": set(), "zones": set(), "A": 0, "C": 0, "E": 0, "Autres": 0,
                                     "Personnes": 0, "F": 0, "M": 0, NR: 0})
        g["familles"].add(b["matricule_adherent"])
        g["zones"].add(b["zone"] or SANS_ZONE)
        g[b["lien"] if b["lien"] in ("A", "C", "E") else "Autres"] += 1
        g[b["sexe"] if b["sexe"] in GENRES else NR] += 1
        g["Personnes"] += 1
    poids = Counter()
    for g in groupes.values():
        poids[g["Entreprise"]] += g["Personnes"]
    ordre = sorted(groupes.values(), key=lambda g: (-poids[g["Entreprise"]], g["Entreprise"], g["College"] != "CADRES"))
    modes = Counter(b["rapprochement"] for b in beneficiaires)

    def ligne(b):
        return {"Ligne": b.get("_ligne"), "Nom": b["nom"], "Adherent": b["adherent"], "Naissance": b["date_naissance"], "Statut": b["lien"],
                "Zone": b["zone"] or SANS_ZONE, "Entreprise": b["entreprise"], "College": b["categorie"]}
    return {
        "Personnes": len(beneficiaires), "Familles": len({b["matricule_adherent"] for b in beneficiaires}),
        "Repartition": [{**{k: v for k, v in g.items() if k not in ("familles", "zones")}, "Familles": len(g["familles"]), "Zones": len(g["zones"] - {SANS_ZONE})}
                        for g in ordre],
        "Rapprochement": [{"Mode": k, "Libelle": RAPPROCHEMENTS[k], "Personnes": modes[k]} for k in RAPPROCHEMENTS if modes[k]],
        "Absents": [ligne(b) for b in beneficiaires if b["rapprochement"] == "ABSENT"][:LISTE_MAX],
        "NomSeul": [ligne(b) for b in beneficiaires if b["rapprochement"] in ("NOM", "PROCHE")][:LISTE_MAX],
        "Doublons": list(doublons)[:LISTE_MAX], "NombreDoublons": len(doublons),
        "SexeInconnu": sum(1 for b in beneficiaires if b["sexe"] not in GENRES),
    }


# ------------------------------------------------------------------ statistiques d'une entreprise
def present(b, jour):
    """Personne présente à la date de situation : sans date de sortie, ou sortie après cette date."""
    return not b.get("date_sortie") or not jour or b["date_sortie"] > jour


def _genre(b):
    return b["_genre"] if b["_genre"] in GENRES else NR


def _zone(b):
    return b["_zone"] or SANS_ZONE


def _statut(b):
    return STATUTS_COURTS.get(b["_statut"], "Autres")


def _familles(liste):
    return len({b.get("matricule_adherent") or b["matricule"] for b in liste})


def _sexes(liste, total=None):
    n = Counter(_genre(b) for b in liste)
    d = {"F": n["F"], "M": n["M"], NR: n[NR], "Total": len(liste)}
    if total is not None:
        d["Part"] = div(len(liste), total)
    return d


def _statuts(liste, total=None):
    n = Counter(_statut(b) for b in liste)
    d = {"A": n["A"], "C": n["C"], "E": n["E"], "Autres": n["Autres"], "Total": len(liste), "Familles": _familles(liste)}
    if total is not None:
        d["Part"] = div(len(liste), total)
    return d


def _ordre_zones(liste):
    poids = Counter(_zone(b) for b in liste)
    return sorted(poids, key=lambda z: (z == SANS_ZONE, -poids[z], z))


def _tableaux(personnes, categories):
    """Tableaux de l'effectif d'une entreprise : zones (sexe, statut, sexe par statut), collèges, âges."""
    total = len(personnes)
    par_cat = {c: [b for b in personnes if b["_categorie"] == c] for c in categories}
    zones = _ordre_zones(personnes)
    zones_sexe, zones_statut, zones_sexe_statut = [], [], []
    for z in zones + ["*"]:
        dans = personnes if z == "*" else [b for b in personnes if _zone(b) == z]
        niveau, libelle = ("total", "Total général") if z == "*" else ("zone", z)
        zones_sexe.append({"Zone": libelle, "Niveau": niveau, **_sexes(dans, total), "Familles": _familles(dans),
                           "ParCategorie": {c: _sexes([b for b in dans if b["_categorie"] == c], len(par_cat[c])) for c in categories}})
        zones_statut.append({"Zone": libelle, "Niveau": niveau, **_statuts(dans, total),
                             "ParCategorie": {c: _statuts([b for b in dans if b["_categorie"] == c], len(par_cat[c])) for c in categories}})
        zones_sexe_statut.append({"Zone": libelle, "Niveau": niveau, "Total": len(dans),
                                  "ParStatut": {s: _sexes([b for b in dans if _statut(b) == s]) for s in ("A", "C", "E")}})
    colleges = []
    for c in categories + ["*"]:
        dans = personnes if c == "*" else par_cat[c]
        for s in ("A", "C", "E", "Autres", "*"):
            de_s = dans if s == "*" else [b for b in dans if _statut(b) == s]
            if not de_s and s != "*":
                continue
            colleges.append({"College": "Total général" if c == "*" else c, "Statut": "Total" if s == "*" else s,
                             "Niveau": ("total" if c == "*" else "college") if s == "*" else "statut", **_sexes(de_s, total),
                             "Familles": _familles(de_s) if s in ("A", "*") else None})
    tranches = []
    for t in ordre_tranches() + ["*"]:
        dans = personnes if t == "*" else [b for b in personnes if b["_tranche"] == t]
        if not dans and t != "*":
            continue
        tranches.append({"Tranche": "Total général" if t == "*" else t, "Niveau": "total" if t == "*" else "tranche", **_sexes(dans, total),
                         "ParCategorie": {c: _sexes([b for b in dans if b["_categorie"] == c]) for c in categories}})
    ages = [b["_age"] for b in personnes if b["_age"] is not None and b["_age"] >= 0]
    return {"ZonesSexe": zones_sexe, "ZonesStatut": zones_statut, "ZonesSexeStatut": zones_sexe_statut, "Colleges": colleges, "Tranches": tranches,
            "AgeMoyen": round(sum(ages) / len(ages), 1) if ages else None}


def _organisation(personnes, categories, ctx):
    """Organisation par collège (feuille « ORGANISATION PAR COLLEGE » d'OREOLE) : collège AM/O ou CADRES, puis zone, puis famille et ses
    membres (assuré d'abord)."""
    ordre_statut = {"A": 0, "C": 1, "E": 2}
    resultat = []
    for c in categories:
        de_c = [b for b in personnes if b["_categorie"] == c]
        zones = []
        for z in _ordre_zones(de_c):
            dans = [b for b in de_c if _zone(b) == z]
            familles = defaultdict(list)
            for b in dans:
                familles[b.get("matricule_adherent") or b["matricule"]].append(b)
            liste = []
            for cle, membres in sorted(familles.items(), key=lambda kv: (kv[1][0]["adherent"] or kv[1][0]["nom"])):
                membres.sort(key=lambda b: (ordre_statut.get(_statut(b), 3), b["date_naissance"] or dt.date.max, b["nom"]))
                liste.append({"Cle": str(cle), "Adherent": membres[0]["adherent"] or membres[0]["nom"], **_statuts(membres),
                              "Membres": [{"Nom": b["nom"], "Statut": _statut(b), "Sexe": _genre(b), "Naissance": b["date_naissance"], "Age": b["_age"],
                                           "Entree": b.get("date_entree"), "Matricule": b["matricule"] if b["matricule"] > 0 else None,
                                           "College": ctx.libelle(b["_college"]) if b["_college"] else ""} for b in membres]})
            zones.append({"Zone": z, **_statuts(dans), **{k: v for k, v in _sexes(dans).items() if k != "Total"}, "Familles": len(liste), "Liste": liste})
        resultat.append({"College": c, **_statuts(de_c), **{k: v for k, v in _sexes(de_c).items() if k != "Total"}, "Zones": zones})
    return resultat


def _cles(b):
    cles = {("N", cle_nom(b["nom"]), b.get("date_naissance"))}
    if b["matricule"] and b["matricule"] > 0:
        cles.add(("M", b["matricule"]))
    return cles


def comparer(actuel, ancien):
    """Personnes maintenues, nouvelles et sorties entre deux effectifs (même matricule, sinon même nom et même date de naissance)."""
    cles_anciens = set().union(*(_cles(b) for b in ancien)) if ancien else set()
    cles_actuels = set().union(*(_cles(b) for b in actuel)) if actuel else set()
    nouveaux = [b for b in actuel if not (_cles(b) & cles_anciens)]
    sortis = [b for b in ancien if not (_cles(b) & cles_actuels)]
    return len(actuel) - len(nouveaux), nouveaux, sortis


def _ligne_mouvement(libelle, actuel, ancien, nouveaux, sortis, **autres):
    avant, apres = len(ancien), len(actuel)
    maintenus = apres - len(nouveaux)
    return {"Libelle": libelle, "Avant": avant, "Maintenus": maintenus, "Nouveaux": len(nouveaux), "Sortis": len(sortis), "Apres": apres,
            "Ecart": apres - avant, "TauxMaintien": div(avant - len(sortis), avant), "TauxSortie": div(len(sortis), avant),
            "TauxAdhesion": div(len(nouveaux), avant), **autres}


def _comparaison(personnes, ancien, categories):
    _, nouveaux, sortis = comparer(personnes, ancien)
    ids_nouveaux, ids_sortis = {id(b) for b in nouveaux}, {id(b) for b in sortis}

    def ventiler(cle, valeurs, libelles=None):
        lignes = []
        for v in valeurs:
            act = [b for b in personnes if cle(b) == v]
            anc = [b for b in ancien if cle(b) == v]
            if act or anc:
                lignes.append(_ligne_mouvement((libelles or {}).get(v, v), act, anc, [b for b in act if id(b) in ids_nouveaux],
                                               [b for b in anc if id(b) in ids_sortis]))
        return lignes

    statuts = {"A": "Assurés", "C": "Conjoints", "E": "Enfants", "Autres": "Autres"}
    zones = _ordre_zones(personnes + ancien)
    familles_avant = {b.get("matricule_adherent") or b["matricule"] for b in ancien}
    familles_apres = {b.get("matricule_adherent") or b["matricule"] for b in personnes}

    def ligne(b):
        return {"Nom": b["nom"], "Adherent": b["adherent"], "Statut": _statut(b), "Sexe": _genre(b), "College": b["_categorie"], "Zone": _zone(b),
                "Naissance": b["date_naissance"], "Entree": b.get("date_entree"), "Sortie": b.get("date_sortie")}
    tri = (lambda b: (b["adherent"], b["nom"]))
    return {
        "Total": _ligne_mouvement("Total", personnes, ancien, nouveaux, sortis,
                                  FamillesAvant=len(familles_avant), FamillesApres=len(familles_apres),
                                  FamillesNouvelles=len({b.get("matricule_adherent") or b["matricule"] for b in nouveaux if _statut(b) == "A"}),
                                  FamillesSorties=len({b.get("matricule_adherent") or b["matricule"] for b in sortis if _statut(b) == "A"})),
        "ParCollege": ventiler(lambda b: b["_categorie"], categories + [c for c in CATEGORIES if c not in categories]),
        "ParZone": ventiler(_zone, zones),
        "ParStatut": ventiler(_statut, ["A", "C", "E", "Autres"], statuts),
        "ParSexe": ventiler(_genre, ["F", "M", NR], {"F": "Femmes", "M": "Hommes", NR: "Non renseigné"}),
        "ParTranche": ventiler(lambda b: b["_tranche"], ordre_tranches()),
        "Nouveaux": [ligne(b) for b in sorted(nouveaux, key=tri)][:LISTE_MAX],
        "Sortis": [ligne(b) for b in sorted(sortis, key=tri)][:LISTE_MAX],
    }


def _avenants(mouvements, ctx, entreprise, personnes):
    """Incorporations et retraits enregistrés (avenants de l'onglet Fonds) pour l'entreprise : par mois, par collège et par zone (zone de
    l'adhérent dans l'effectif quand il y figure)."""
    zone_de = {}
    for b in personnes:
        zone_de.setdefault(("M", str(b.get("matricule_adherent") or "")), _zone(b))
        zone_de.setdefault(("N", cle_nom(b["adherent"])), _zone(b))
    retenus = []
    for m in mouvements:
        if m.get("annule"):
            continue
        c = ctx.par_code.get(m["code_college"]) or {}
        if normaliser(c.get("entite")) != normaliser(entreprise):
            continue
        retenus.append((m, c))
    if not retenus:
        return None
    par_mois, par_college, par_zone = defaultdict(Counter), defaultdict(Counter), defaultdict(Counter)
    liste = []
    for m, c in retenus:
        n = "Inc" if m["nature"] == "INCORPORATION" else "Ret"
        mois = dt.date(m["date_effet"].year, m["date_effet"].month, 1)
        for d in (par_mois[mois], par_college[c.get("categorie") or ""]):
            d[f"{n}Familles"] += m["familles"]
            d[f"{n}Personnes"] += m.get("personnes") or 0
            d[f"{n}Montant"] += int(m["montant"] or 0)
            d[f"{n}Nombre"] += 1
        adherents = m.get("adherents") or []
        for a in adherents:
            z = zone_de.get(("M", str(a.get("Matricule") or ""))) or zone_de.get(("N", cle_nom(a.get("Nom")))) or "Non retrouvée"
            par_zone[z][f"{n}Familles"] += 1
            par_zone[z][f"{n}Personnes"] += a.get("Personnes") or 0
        if len(adherents) < m["familles"]:
            par_zone["Adhérents non nommés"][f"{n}Familles"] += m["familles"] - len(adherents)
        liste.append({"Numero": m.get("numero"), "Nature": "Incorporation" if n == "Inc" else "Retrait", "Date": m["date_effet"],
                      "College": c.get("libelle") or m["code_college"], "Familles": m["familles"], "Personnes": m.get("personnes"),
                      "Montant": int(m["montant"] or 0), "Adherents": ", ".join(a.get("Nom") or "" for a in adherents)})
    cles = ("IncNombre", "IncFamilles", "IncPersonnes", "IncMontant", "RetNombre", "RetFamilles", "RetPersonnes", "RetMontant")

    def lignes(groupes, nom, libelle=None):
        resultat = [{nom: libelle(k) if libelle else k, **{x: g[x] for x in cles}} for k, g in groupes.items()]
        for r in resultat:
            r["SoldeFamilles"] = r["IncFamilles"] - r["RetFamilles"]
        return resultat
    total = Counter()
    for g in par_mois.values():
        total.update(g)
    return {"ParMois": lignes(dict(sorted(par_mois.items())), "Mois", libelle_mois),
            "ParCollege": lignes(par_college, "College"), "ParZone": sorted(lignes(par_zone, "Zone"), key=lambda r: -(r["IncFamilles"] + r["RetFamilles"])),
            "Total": {**{x: total[x] for x in cles}, "SoldeFamilles": total["IncFamilles"] - total["RetFamilles"]},
            "Liste": sorted(liste, key=lambda r: (r["Date"], r["Numero"] or ""))}


def _entrees(personnes, categories):
    """Entrées par mois d'après la date d'entrée de chaque personne (24 derniers mois où il y en a)."""
    par_mois = defaultdict(list)
    for b in personnes:
        if b.get("date_entree"):
            par_mois[dt.date(b["date_entree"].year, b["date_entree"].month, 1)].append(b)
    lignes = []
    for mois in sorted(par_mois)[-24:]:
        dans = par_mois[mois]
        lignes.append({"Mois": mois, "Libelle": libelle_mois(mois), **_statuts(dans), **{k: v for k, v in _sexes(dans).items() if k != "Total"},
                       "ParCategorie": {c: sum(1 for b in dans if b["_categorie"] == c) for c in categories}})
    return lignes


def statistiques(ctx, effectif, situation, *, reference=None, reference_info=None, mouvements=(), details=None):
    """Statistiques de l'effectif, une entreprise à la fois. effectif, reference : bénéficiaires enrichis (Contexte.enrichir) de l'effectif
    retenu et de l'effectif comparé ; situation : date de situation ; mouvements : incorporations et retraits des exercices ; details :
    détails de l'import de l'effectif retenu (liste d'OREOLE : rapprochement, points à vérifier)."""
    personnes = [b for b in effectif if present(b, situation)]
    anciens = [b for b in (reference or []) if present(b, reference_info["Date"] if reference_info else None)] if reference is not None else None
    poids = Counter(b["_entite"] for b in personnes)
    resultat = []
    details = details or {}
    for entreprise in sorted(poids, key=lambda e: (-poids[e], e)):
        dans = [b for b in personnes if b["_entite"] == entreprise]
        categories = [c for c in CATEGORIES if any(b["_categorie"] == c for b in dans)]
        tableaux = _tableaux(dans, categories)
        sexes, statuts = _sexes(dans), _statuts(dans)
        zones = [z for z in _ordre_zones(dans) if z != SANS_ZONE]
        a_verifier = {
            "Absents": [{"Nom": b["nom"], "Adherent": b["adherent"], "Naissance": b["date_naissance"], "Statut": _statut(b), "College": b["_categorie"],
                         "Zone": _zone(b)} for b in dans if b.get("rapprochement") == "ABSENT"][:LISTE_MAX],
            "NomSeul": [{"Nom": b["nom"], "Adherent": b["adherent"], "Naissance": b["date_naissance"], "Statut": _statut(b), "Zone": _zone(b),
                         "Mode": RAPPROCHEMENTS.get(b.get("rapprochement"), "")} for b in dans if b.get("rapprochement") in ("NOM", "PROCHE")][:LISTE_MAX],
            "SexeInconnu": sexes[NR],
            "StatutInconnu": statuts["Autres"],
        }
        ligne = {
            "Entreprise": entreprise, "Categories": categories, "Zones": zones,
            "Synthese": {"Personnes": len(dans), "Familles": statuts["Familles"], "F": sexes["F"], "M": sexes["M"], NR: sexes[NR],
                         "A": statuts["A"], "C": statuts["C"], "E": statuts["E"], "Autres": statuts["Autres"], "Zones": len(zones),
                         "AgeMoyen": tableaux["AgeMoyen"], "TailleFamille": div(len(dans), statuts["Familles"]),
                         "Absents": sum(1 for b in dans if b.get("rapprochement") == "ABSENT")},
            **{k: v for k, v in tableaux.items() if k != "AgeMoyen"},
            "Organisation": _organisation(dans, categories, ctx),
            "Entrees": _entrees(dans, categories),
            "Avenants": _avenants(mouvements, ctx, entreprise, dans),
            "Comparaison": _comparaison(dans, [b for b in anciens if b["_entite"] == entreprise], categories) if anciens is not None else None,
            "AVerifier": a_verifier,
        }
        resultat.append(ligne)
    return {"Entreprises": resultat, "Total": len(personnes), "Anomalies": details.get("Anomalies") or [], "Doublons": details.get("Doublons") or [],
            "Rapprochement": details.get("Rapprochement") or []}


# ------------------------------------------------------------------ classeur Excel
BLEU, GRIS, CLAIR = "1F4E79", "D9E1F2", "F2F2F2"
_TRAIT = Side(style="thin", color="BFBFBF")
_BORD = Border(left=_TRAIT, right=_TRAIT, top=_TRAIT, bottom=_TRAIT)
ENTIER, POURCENT = "#,##0", "0.0%"


class _Feuille:
    def __init__(self, classeur, titre, entete):
        self.ws = classeur.create_sheet(titre[:31])
        self.ligne = 1
        self.largeurs = defaultdict(int)
        self.ecrire([entete], gras=True, taille=13)
        self.ligne += 1

    def ecrire(self, valeurs, gras=False, fond=None, blanc=False, taille=10, formats=None):
        for j, v in enumerate(valeurs, start=1):
            c = self.ws.cell(row=self.ligne, column=j, value=v)
            c.font = Font(name="Calibri", size=taille, bold=gras or blanc, color="FFFFFF" if blanc else None)
            if fond:
                c.fill = PatternFill("solid", fgColor=fond)
            if fond or formats is not None:
                c.border = _BORD
            f = (formats or {}).get(j)
            if f:
                c.number_format = f
            elif isinstance(v, (int, float)) and not isinstance(v, bool):
                c.number_format = ENTIER
            elif isinstance(v, dt.date):
                c.number_format = "DD/MM/YYYY"
            if isinstance(v, (int, float)):
                c.alignment = Alignment(horizontal="right")
            self.largeurs[j] = max(self.largeurs[j], min(45, len(str(v if not isinstance(v, dt.date) else "00/00/0000")) + 2 if v is not None else 0))
        self.ligne += 1

    def tableau(self, titre, entetes, lignes, pourcents=(), niveaux=None):
        """entetes : libellés ; lignes : listes de valeurs ; pourcents : colonnes (à partir de 1) en pourcentage ; niveaux : « total » en gras."""
        if titre:
            self.ecrire([titre], gras=True, taille=11)
        self.ecrire(entetes, fond=BLEU, blanc=True)
        formats = {j: POURCENT for j in pourcents}
        for k, valeurs in enumerate(lignes):
            niveau = (niveaux or [None] * len(lignes))[k]
            self.ecrire(valeurs, gras=niveau in ("total", "college"), fond=GRIS if niveau == "total" else CLAIR if niveau == "college" else None,
                        formats=formats)
        self.ligne += 1

    def finir(self):
        for j, l in self.largeurs.items():
            self.ws.column_dimensions[get_column_letter(j)].width = max(9, l)
        self.ws.freeze_panes = None


def _sexe_cols(d, nr):
    return [d["F"], d["M"]] + ([d[NR]] if nr else []) + [d["Total"]]


def classeur_statistiques(convention, situation, e, reference=None):
    """Classeur Excel des statistiques d'une entreprise : synthèse, zones et sexe, zones et statut (feuille REPARTION d'OREOLE), zones, sexe et
    statut, collèges, âges, organisation par collège (une ligne par personne), mouvements, points à vérifier."""
    wb = Workbook()
    wb.remove(wb.active)
    cats = e["Categories"]
    nr = bool(e["Synthese"][NR])
    genres = ["F", "M"] + (["N.R."] if nr else [])
    nom = e["Entreprise"] if normaliser(e["Entreprise"]) == normaliser(convention["souscripteur"]) else f"{convention['souscripteur']} - {e['Entreprise']}"
    titre = f"{nom} - effectif au {situation:%d/%m/%Y}"
    s = e["Synthese"]

    f = _Feuille(wb, "Synthèse", titre)
    f.tableau("", ["Indicateur", "Valeur"], [
        ["Personnes", s["Personnes"]], ["Familles", s["Familles"]], ["Assurés", s["A"]], ["Conjoints", s["C"]], ["Enfants", s["E"]],
        ["Femmes", s["F"]], ["Hommes", s["M"]], ["Sexe non renseigné", s[NR]], ["Zones de concentration", s["Zones"]],
        ["Âge moyen au 31/12", s["AgeMoyen"]], ["Personnes par famille", round(s["TailleFamille"], 2) if s["TailleFamille"] else None],
        ["Absents des fichiers du gestionnaire", s["Absents"]]])
    if reference:
        f.ecrire([f"Effectif comparé : {reference['Date']:%d/%m/%Y}"])
    f.finir()

    if e["Zones"]:
        f = _Feuille(wb, "Zones et sexe", f"{titre} - par zone, collège et sexe")
        entetes = ["Zone"] + [f"{c} {g}" for c in cats for g in genres + ["Total", "%"]] + [f"Total {g}" for g in genres] + ["Total", "%", "Familles"]
        largeur = len(genres) + 2
        pourcents = [2 + k * largeur + len(genres) + 1 for k in range(len(cats))] + [1 + len(cats) * largeur + len(genres) + 2]
        f.tableau("", entetes, [[z["Zone"]] + [v for c in cats for v in _sexe_cols(z["ParCategorie"][c], nr) + [z["ParCategorie"][c]["Part"]]]
                                + _sexe_cols(z, nr) + [z["Part"], z["Familles"]] for z in e["ZonesSexe"]],
                  pourcents=pourcents, niveaux=[z["Niveau"] for z in e["ZonesSexe"]])
        f.finir()

        f = _Feuille(wb, "Zones et statut", f"{titre} - répartition par zone, collège et statut")
        entetes = ["Zone"] + [f"{c} {x}" for c in cats for x in ("A", "C", "E", "Total", "%")] + ["A", "C", "E", "Total", "%", "Familles"]
        pourcents = [2 + k * 5 + 4 for k in range(len(cats))] + [2 + len(cats) * 5 + 4]
        f.tableau("", entetes, [[z["Zone"]] + [v for c in cats for v in (z["ParCategorie"][c]["A"], z["ParCategorie"][c]["C"], z["ParCategorie"][c]["E"],
                                                                         z["ParCategorie"][c]["Total"], z["ParCategorie"][c]["Part"])]
                                + [z["A"], z["C"], z["E"], z["Total"], z["Part"], z["Familles"]] for z in e["ZonesStatut"]],
                  pourcents=pourcents, niveaux=[z["Niveau"] for z in e["ZonesStatut"]])
        f.finir()

        f = _Feuille(wb, "Zones, sexe, statut", f"{titre} - par zone, sexe et statut")
        entetes = ["Zone"] + [f"{x} {g}" for x in ("Assurés", "Conjoints", "Enfants") for g in genres + ["Total"]] + ["Total"]
        f.tableau("", entetes, [[z["Zone"]] + [v for x in ("A", "C", "E") for v in _sexe_cols(z["ParStatut"][x], nr)] + [z["Total"]]
                                for z in e["ZonesSexeStatut"]], niveaux=[z["Niveau"] for z in e["ZonesSexeStatut"]])
        f.finir()

    f = _Feuille(wb, "Collèges", f"{titre} - par collège, statut et sexe")
    libelles = {"A": "Assurés", "C": "Conjoints", "E": "Enfants", "Autres": "Autres", "Total": "Total"}
    f.tableau("", ["Collège", "Statut"] + genres + ["Total", "%", "Familles"],
              [[c["College"], libelles[c["Statut"]]] + _sexe_cols(c, nr) + [c["Part"], c["Familles"]] for c in e["Colleges"]],
              pourcents=[3 + len(genres) + 1], niveaux=[c["Niveau"] for c in e["Colleges"]])
    f.finir()

    f = _Feuille(wb, "Âges", f"{titre} - par tranche d'âge, collège et sexe (âge au 31/12)")
    entetes = ["Tranche"] + [f"{c} {g}" for c in cats for g in genres + ["Total"]] + [f"Total {g}" for g in genres] + ["Total", "%"]
    f.tableau("", entetes, [[t["Tranche"]] + [v for c in cats for v in _sexe_cols(t["ParCategorie"][c], nr)] + _sexe_cols(t, nr) + [t["Part"]]
                            for t in e["Tranches"]], pourcents=[len(entetes)], niveaux=[t["Niveau"] for t in e["Tranches"]])
    f.finir()

    f = _Feuille(wb, "Organisation par collège", f"{titre} - organisation par collège")
    lignes = []
    for c in e["Organisation"]:
        for z in c["Zones"]:
            for fam in z["Liste"]:
                for m in fam["Membres"]:
                    lignes.append([c["College"], z["Zone"], fam["Adherent"], m["Nom"], m["Statut"], "N.R." if m["Sexe"] == NR else m["Sexe"],
                                   m["Naissance"], m["Age"], m["Entree"], m["Matricule"], m["College"]])
    f.tableau("", ["Collège", "Zone", "Adhérent", "Bénéficiaire", "Statut", "Sexe", "Naissance", "Âge", "Entrée", "Matricule", "Collège du gestionnaire"], lignes)
    f.ws.freeze_panes = "A4"
    f.finir()

    comparaison, avenants = e.get("Comparaison"), e.get("Avenants")
    if comparaison or avenants or e["Entrees"]:
        f = _Feuille(wb, "Mouvements", f"{titre} - mouvements")
        entetes = ["", "Avant", "Maintenus", "Nouveaux", "Sortis", "Après", "Écart", "Maintien", "Sortie", "Adhésion"]

        def mvt(r):
            return [r["Libelle"], r["Avant"], r["Maintenus"], r["Nouveaux"], r["Sortis"], r["Apres"], r["Ecart"], r["TauxMaintien"], r["TauxSortie"], r["TauxAdhesion"]]
        if comparaison:
            f.ecrire([f"Comparaison avec l'effectif du {reference['Date']:%d/%m/%Y}" if reference else "Comparaison"], gras=True, taille=11)
            for nom, cle in (("Par collège", "ParCollege"), ("Par zone", "ParZone"), ("Par statut", "ParStatut"), ("Par sexe", "ParSexe"),
                             ("Par tranche d'âge", "ParTranche")):
                f.tableau(nom, entetes, [mvt(r) for r in comparaison[cle]] + [mvt(comparaison["Total"])], pourcents=(8, 9, 10),
                          niveaux=[None] * len(comparaison[cle]) + ["total"])
            for nom, cle in (("Nouveaux", "Nouveaux"), ("Sortis", "Sortis")):
                f.tableau(f"{nom} ({len(comparaison[cle])})", ["Nom", "Adhérent", "Statut", "Sexe", "Collège", "Zone", "Naissance", "Entrée"],
                          [[r["Nom"], r["Adherent"], r["Statut"], r["Sexe"], r["College"], r["Zone"], r["Naissance"], r["Entree"]] for r in comparaison[cle]])
        if avenants:
            entetes_av = ["", "Incorporations", "Familles", "Personnes", "Montant", "Retraits", "Familles", "Personnes", "Montant", "Solde familles"]

            def av(nom, r):
                return [nom, r["IncNombre"], r["IncFamilles"], r["IncPersonnes"], r["IncMontant"], r["RetNombre"], r["RetFamilles"], r["RetPersonnes"],
                        r["RetMontant"], r["SoldeFamilles"]]
            f.tableau("Incorporations et retraits enregistrés, par mois", entetes_av,
                      [av(r["Mois"], r) for r in avenants["ParMois"]] + [av("Total", avenants["Total"])], niveaux=[None] * len(avenants["ParMois"]) + ["total"])
            f.tableau("Par collège", entetes_av, [av(r["College"], r) for r in avenants["ParCollege"]])
            f.tableau("Par zone", ["Zone", "Familles incorporées", "Personnes incorporées", "Familles retirées", "Personnes retirées"],
                      [[r["Zone"], r["IncFamilles"], r["IncPersonnes"], r["RetFamilles"], r["RetPersonnes"]] for r in avenants["ParZone"]])
            f.tableau("Avenants", ["N°", "Nature", "Date d'effet", "Collège", "Familles", "Personnes", "Montant", "Adhérents"],
                      [[r["Numero"], r["Nature"], r["Date"], r["College"], r["Familles"], r["Personnes"], r["Montant"], r["Adherents"]] for r in avenants["Liste"]])
        if e["Entrees"]:
            f.tableau("Entrées par mois (date d'entrée)", ["Mois"] + cats + ["Assurés", "Conjoints", "Enfants", "Total", "Familles"],
                      [[r["Libelle"]] + [r["ParCategorie"][c] for c in cats] + [r["A"], r["C"], r["E"], r["Total"], r["Familles"]] for r in e["Entrees"]])
        f.finir()

    v = e["AVerifier"]
    if v["Absents"] or v["NomSeul"]:
        f = _Feuille(wb, "À vérifier", f"{titre} - points à vérifier")
        if v["Absents"]:
            f.tableau(f"Absents des fichiers du gestionnaire ({len(v['Absents'])}) : sexe non renseigné", ["Nom", "Adhérent", "Naissance", "Statut", "Collège", "Zone"],
                      [[r["Nom"], r["Adherent"], r["Naissance"], r["Statut"], r["College"], r["Zone"]] for r in v["Absents"]])
        if v["NomSeul"]:
            f.tableau(f"Retrouvés sans la date de naissance exacte ({len(v['NomSeul'])})", ["Nom", "Adhérent", "Naissance", "Statut", "Zone", "Rapprochement"],
                      [[r["Nom"], r["Adherent"], r["Naissance"], r["Statut"], r["Zone"], r["Mode"]] for r in v["NomSeul"]])
        f.finir()

    sortie = io.BytesIO()
    wb.save(sortie)
    return sortie.getvalue()
