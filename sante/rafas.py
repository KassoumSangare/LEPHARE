"""
Branche RAFAS : Régime autofinancé d'assurance santé (demande du 2026-11-10 ; modèle : convention RAFAS EXAT AGRICULTURE 2024-2025, avenant n°1
2025-2026, étude « RAPPORT COMPLET EXAT FEVRIER-JUIN 2026 »).

Le souscripteur (EXAT AGRICULTURE) finance lui-même les dépenses de santé de son personnel. Le gestionnaire (VITALIS SANTE) gère les
bénéficiaires, traite et paie les prestations et transmet ses états ; le courtier (OREOLE) conseille, suit le fonds et analyse les dépenses.
- Convention : souscripteur, gestionnaire, polices du gestionnaire, période de 12 mois reconduite par avenant de renouvellement (exercices),
  taux de couverture, règles d'âge et de composition de la famille, collèges avec cotisation annuelle par famille, nombre de familles, plafond
  annuel par famille et barème de prise en charge.
- Budget d'un exercice = somme des cotisations (cotisation par famille x familles) ; honoraires du gestionnaire (8,5 %) et commission du
  courtier (6,5 %, chiffre d'affaires d'OREOLE, demande du 2026-11-10) sur ces cotisations ; le reste est l'enveloppe des sinistres.
- Appels de fonds : la provision que le souscripteur met à la disposition du courtier pour faire face aux dépenses de santé, demandée en début
  d'année puis ajustée selon les dépenses. Solde du fonds = versements reçus - dépenses remboursées (relevés du gestionnaire) - honoraires
  réglés. Seuil d'alerte et montant d'un appel en francs, fixés par l'exercice (règle du 2026-12-09 : 15 000 000 F et 40 000 000 F,
  migration production 0250) : appel conseillé quand le solde, appels émis et pas encore versés compris, passe sous le seuil. Une entreprise
  du groupe peut avoir les siens (2026-12-14 : CLUB SAINT MICHEL, seuil 1 500 000 F, appel saisi à chaque fois ; migration production 0255).
- Régularisation des honoraires (2026-12-14) : en fin d'exercice, honoraires du gestionnaire et commission recalculés sur les familles
  réellement couvertes (effectif du gestionnaire), comparés aux factures émises ; l'écart se facture.
- Entités (demande du 2026-12-07) : sociétés du groupe souscripteur (EXAT AGRICULTURE, CLUB SAINT MICHEL...), lues dans les libellés des
  collèges ; chacune a ses dépenses, ses appels de fonds, ses versements et ses factures, donc sa propre provision, comme les feuilles du
  relevé de compte d'OREOLE. Chaque appel garde la consommation qui l'a fondé (base, arrêtée à la date de l'appel, même saisi après coup :
  mois clos avant cette date, versements et règlements reçus jusqu'à elle) : historique de la demande, graphique de l'onglet Fonds, lettre
  d'appel, facture par entité et relevé des dépenses joint (migration production 0248).
- Évolution du 2026-12-07 (dossier de référence OREOLE ASSURANCE\RAFAS, migration production 0249) : numéro de facture d'appel au modèle
  d'OREOLE (« 03-REM-MUC/APPRORAFAS-026 »), annulation des appels et versements avec motif au lieu de la suppression, doubles saisies
  refusées, honoraires prélevés ou non sur la provision, écarts appelé / versé / dépensé, alertes (dépassement, seuil, consommation
  élevée, appel non versé), dépassement signalé à l'import d'un relevé (jamais bloqué : la convention ajuste la provision aux dépenses
  réelles), report à nouveau de l'exercice précédent, relevé de compte joint au modèle d'OREOLE.
- Fichiers du gestionnaire : effectifs et relevés de prestations (sante/rafas_lecture.py) ; analyse et contrôles (sante/rafas_analyse.py) ;
  rapport Word (sante/rafas_rapport.py).

Routes /api/rafas/* (sante/urls.py) ; droits rafas.view, rafas.manage, rafas.import (autorisations/garde.py).
"""

import datetime as dt
import json
import logging
import re
from collections import Counter, defaultdict
from decimal import Decimal

from django.db import DatabaseError, connection, transaction
from django.http import HttpResponse
from rest_framework import permissions, status
from rest_framework.decorators import api_view, authentication_classes, parser_classes, permission_classes
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response

from autorisations.garde import MOTIF_LONGUEUR_MIN, _motif
from autorisations.journal import completer_audit, journaliser
from production.renouvellement import AUTHENTIFICATION

from .rafas_analyse import Contexte, analyser, mois_entre, moins_un_an
from .rafas_effectif import SOURCE_LISTE, classeur_statistiques, rapprocher, statistiques
from .rafas_lecture import (CHAMPS_PRESTATION, ErreurRafas, categorie_depuis_college, categorie_ligne, cle_police, fin_de_mois, libelle_mois, lire_classeur,
                            nom_police, normaliser, proposer_college, repartir_sinistres, zone_depuis_college)
from .rafas_modeles import (PLAFONDS_FAMILLE, cotisation_convention, defauts_convention, defauts_exercice, modeles, montant_appel_fonds,
                            montants_entites, seuil_alerte_fonds, seuil_famille)

logger = logging.getLogger(__name__)

CHAMPS_CONVENTION = {
    "idclient": int, "souscripteur": str, "adresse": str, "contact": str, "representant": str, "gestionnaire": str, "code_garant": str,
    "numero_client": str, "polices": str, "nature_risque": str, "taux_soins": Decimal, "taux_hospitalisation": Decimal, "territoire": str,
    "composition_famille": str, "enfants_max": int, "age_adulte": int, "age_enfant": int, "age_etudiant": int, "preavis_mois": int,
    "delai_remboursement_mois": int, "delai_contestation_jours": int, "statut": str, "observations": str,
}
LONGUEURS_CONVENTION = {"souscripteur": 200, "adresse": 200, "contact": 100, "representant": 150, "gestionnaire": 100, "code_garant": 30,
                        "numero_client": 30, "polices": 200, "nature_risque": 100, "territoire": 100, "composition_famille": 100, "statut": 12}
CHAMPS_EXERCICE = {"rang": int, "date_effet": dt.date, "date_echeance": dt.date, "taux_honoraires": Decimal, "taux_commission": Decimal,
                   "mois_provision": int, "seuil_alerte_mois": Decimal, "seuil_alerte_montant": int, "montant_appel": int, "date_signature": dt.date,
                   "observations": str}
MODES = ("VIREMENT", "CHEQUE", "ESPECES", "MOBILE", "COMPENSATION")
# Honoraires de gestion réglés sur la provision du souscripteur : mode de règlement de la facture, référence « VRS-<n° du versement> »
MODE_PRELEVEMENT = "PRELEVEMENT"
PREFIXES = {"APPEL": "RAF-AF", "COURTIER": "RAF-FC", "GESTIONNAIRE": "RAF-HG", "INCORPORATION": "RAF-IN", "RETRAIT": "RAF-RE"}
NATURES_MOUVEMENT = {"INCORPORATION": "Incorporation", "RETRAIT": "Retrait"}


# ------------------------------------------------------------------ outils
def _lignes(cursor, sql, params=None):
    cursor.execute(sql, params or [])
    colonnes = [c[0] for c in cursor.description]
    return [dict(zip(colonnes, l)) for l in cursor.fetchall()]


def _une(cursor, sql, params=None):
    l = _lignes(cursor, sql, params)
    return l[0] if l else None


def _json(v):
    if isinstance(v, Decimal):
        return int(v) if v == v.to_integral_value() else float(v)
    if isinstance(v, (dt.date, dt.datetime)):
        return v.isoformat()
    if isinstance(v, dict):
        return {k: _json(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_json(x) for x in v]
    if isinstance(v, set):
        return [_json(x) for x in sorted(v, key=str)]
    return v


def _date(v):
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    t = str(v or "").strip()[:10]
    for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return dt.datetime.strptime(t, fmt).date()
        except ValueError:
            continue
    return None


def _date_saisie(v, nom):
    """Date saisie : vide -> None ; illisible -> refus (jamais remplacée en silence par une autre date)."""
    if v in (None, "") or (isinstance(v, str) and not v.strip()):
        return None
    jour = _date(v)
    if not jour:
        raise ErreurRafas(f"{nom} : date invalide (jj/mm/aaaa).")
    return jour


def _mois(v):
    """« 2026-06 », « 2026-06-15 » ou une date -> 1er du mois."""
    t = str(v or "").strip()
    m = re.fullmatch(r"(\d{4})-(\d{1,2})", t)
    if m:
        return dt.date(int(m.group(1)), int(m.group(2)), 1)
    d = _date(t)
    return dt.date(d.year, d.month, 1) if d else None


def _decimal(v, nom, mini=None, maxi=None):
    try:
        d = Decimal(str(v).replace(" ", "").replace(",", ".")) if v not in (None, "") else None
    except Exception:
        raise ErreurRafas(f"{nom} : nombre attendu.")
    if d is not None and ((mini is not None and d < mini) or (maxi is not None and d > maxi)):
        bornes = f"{mini} à {maxi}" if mini is not None and maxi is not None else (f"minimum {mini}" if mini is not None else f"maximum {maxi}")
        raise ErreurRafas(f"{nom} : valeur hors limites ({bornes}).")
    return d


# Plafond des montants saisis (10 000 milliards de F) : en deçà des colonnes numeric(16, 0), un montant démesuré reçoit un message clair
ENTIER_MAX = 10 ** 13


def _entier(v, nom, mini=0, maxi=ENTIER_MAX):
    d = _decimal(v, nom, mini, maxi)
    return int(d) if d is not None else None


def _operateur(user):
    return ((user.get_full_name() if hasattr(user, "get_full_name") else "") or getattr(user, "email", "") or "")[:150]


def code_college(libelle, existants):
    base = re.sub(r"[^A-Z0-9]+", "-", normaliser(libelle)).strip("-")[:36] or "COLLEGE"
    code, n = base, 2
    while code in existants:
        code, n = f"{base}-{n}", n + 1
    return code


def budget(colleges, taux_honoraires, taux_commission, familles=None):
    """Cotisations (familles x cotisation par famille), honoraires du gestionnaire, commission du courtier et enveloppe des sinistres.
    familles : {code collège: nombre} pour calculer sur l'effectif réel au lieu des familles de la convention."""
    cotisations = sum(Decimal(c["cotisation"] or 0) * (familles.get(c["code"], 0) if familles is not None else (c["familles"] or 0)) for c in colleges)
    honoraires = (cotisations * Decimal(taux_honoraires or 0) / 100).quantize(Decimal("1"))
    commission = (cotisations * Decimal(taux_commission or 0) / 100).quantize(Decimal("1"))
    return {"Cotisations": int(cotisations), "Honoraires": int(honoraires), "Commission": int(commission), "Enveloppe": int(cotisations - honoraires - commission)}


# ------------------------------------------------------------------ entités du groupe souscripteur (demande du 2026-12-07)
def entite_college(libelle, souscripteur=""):
    """Entité d'un collège : société du groupe lue dans son libellé « ENTITÉ - CATÉGORIE », comme les crée l'assistant de convention
    (« EXAT AGRICULTURE - CADRES » -> EXAT AGRICULTURE) ; sans tiret, le souscripteur."""
    morceaux = re.split(r"\s+-\s+", str(libelle or "").strip())
    return " - ".join(morceaux[:-1]).strip() if len(morceaux) > 1 else str(souscripteur or "").strip()


def libelle_gestionnaire(libelle):
    """Libellé d'un collège repris tel quel du fichier du gestionnaire (« COLLEGE EXAT (AM/O-SAN PEDRO) - 80% CI FAMILLE ») : son entité se
    lit dans sa police, pas dans le libellé."""
    n = normaliser(libelle)
    return bool(re.match(r"(COLLEGE|EMPLOYES)\b", n)) or "%" in n


def entite_par_police(code, liens):
    """Entité d'un collège de la convention d'après les polices des collèges du gestionnaire qui lui sont rattachés (la plus fréquente)."""
    noms = Counter(nom_police(l["police"]) for l in (liens or {}).values() if code and l.get("college") == code and str(l.get("police") or "").strip())
    return noms.most_common(1)[0][0] if noms else None


def annoter_entites(colleges, liens):
    """Entité de chaque collège repris du fichier du gestionnaire, lue dans sa police (clé « entite ») ; les autres gardent la règle du libellé."""
    for c in colleges:
        c["entite"] = entite_par_police(c.get("code"), liens) if libelle_gestionnaire(c.get("libelle")) else None
    return colleges


def entite_de(c, souscripteur=""):
    """Entité d'un collège de la convention : celle de sa police pour un collège repris du fichier du gestionnaire (annoter_entites), sinon
    celle de son libellé « ENTITÉ - CATÉGORIE » (entite_college) ; collège du fichier sans police connue : le souscripteur."""
    if c.get("entite"):
        return c["entite"]
    if libelle_gestionnaire(c.get("libelle")):
        return str(souscripteur or "").strip()
    return entite_college(c.get("libelle"), souscripteur)


def liste_entites(colleges, souscripteur=""):
    """Entités des collèges, dans leur ordre."""
    vues = []
    for c in colleges:
        e = entite_de(c, souscripteur)
        if e and all(normaliser(e) != normaliser(x) for x in vues):
            vues.append(e)
    return vues


def entite_connue(nom, entites):
    """Nom de l'entité tel qu'il figure dans les collèges (comparaison sans accents ni casse), sinon None."""
    cle = normaliser(nom)
    return next((e for e in entites if normaliser(e) == cle), None) if cle else None


COLONNES_LISTE = ("zone", "entreprise", "categorie", "rapprochement")


def colonnes_liste(cursor):
    """Migration production 0263 appliquée : zone, entreprise, collège AM/O ou CADRES et rapprochement de chaque personne de la liste de
    l'effectif d'OREOLE."""
    cursor.execute("""SELECT COUNT(*) FROM information_schema.columns WHERE table_schema = 'public' AND table_name = 'lephare_rafas_beneficiaire'
                      AND column_name = ANY(%s)""", [list(COLONNES_LISTE)])
    return cursor.fetchone()[0] == len(COLONNES_LISTE)


def colonnes_entite(cursor):
    """Migration production 0248 appliquée : entité et base des appels de fonds, entité des versements et des factures."""
    cursor.execute("""SELECT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = 'public' AND table_name = 'lephare_rafas_appel'
                      AND column_name = 'entite')""")
    return cursor.fetchone()[0]


def colonnes_annulation(cursor):
    """Migration production 0249 appliquée : numéro de facture et annulation des appels, annulation des versements, honoraires prélevés
    ou non sur la provision."""
    cursor.execute("""SELECT COUNT(*) FROM information_schema.columns WHERE table_schema = 'public'
                      AND ((table_name = 'lephare_rafas_appel' AND column_name IN ('annule', 'numero_facture'))
                           OR (table_name = 'lephare_rafas_versement' AND column_name = 'annule')
                           OR (table_name = 'lephare_rafas_honoraire' AND column_name = 'sur_fonds'))""")
    return cursor.fetchone()[0] == 4


def colonnes_montants_fonds(cursor):
    """Migration production 0250 appliquée : seuil d'alerte et montant d'un appel de fonds en francs sur l'exercice."""
    cursor.execute("""SELECT COUNT(*) FROM information_schema.columns WHERE table_schema = 'public' AND table_name = 'lephare_rafas_exercice'
                      AND column_name IN ('seuil_alerte_montant', 'montant_appel')""")
    return cursor.fetchone()[0] == 2


def _arrondi_haut(x, pas=100000):
    return int(-(-int(round(x)) // pas) * pas)


def colonne_montants_entites(cursor):
    """Migration production 0255 appliquée : seuil d'alerte et appel de fonds propres à une entreprise du groupe, sur l'exercice."""
    cursor.execute("""SELECT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = 'public' AND table_name = 'lephare_rafas_exercice'
                      AND column_name = 'montants_entites')""")
    return cursor.fetchone()[0]


def _montants_saisis(exercice):
    """Seuils et appels propres aux entreprises enregistrés sur l'exercice (jsonb rendu en texte par le curseur) : {nom normalisé: valeurs}."""
    brut = exercice.get("montants_entites")
    if isinstance(brut, str):
        try:
            brut = json.loads(brut or "{}")
        except ValueError:
            brut = {}
    return {normaliser(k): {"Entite": k, **v} for k, v in (brut or {}).items() if isinstance(v, dict) and normaliser(k)}


def montants_fonds(exercice, entite=None):
    """Seuil d'alerte et montant d'un appel de fonds (règle de l'utilisateur du 2026-12-09 : 15 000 000 F et 40 000 000 F), ceux de
    l'exercice, à défaut ces valeurs (avant la migration 0250). Une entreprise du groupe prend d'abord ceux que l'exercice lui fixe
    (migration 0255), sinon ceux du réglage rafas.montants_entites (rafas_modeles.MONTANTS_ENTITES à défaut : CLUB SAINT MICHEL, seuil
    1 500 000 F, appel 1 200 000 F des courriers d'OREOLE),
    sinon ceux de l'exercice. Appel 0 : montant saisi à chaque appel de fonds."""
    seuil = exercice.get("seuil_alerte_montant")
    appel = exercice.get("montant_appel")
    seuil, appel = (int(seuil) if seuil is not None else seuil_alerte_fonds()), (int(appel) if appel is not None else montant_appel_fonds())
    if entite:
        cle = normaliser(entite)
        propre = _montants_saisis(exercice).get(cle) or next((v for k, v in montants_entites().items() if normaliser(k) == cle), None)
        if propre:
            seuil = int(propre["seuil"]) if propre.get("seuil") is not None else seuil
            appel = int(propre["appel"]) if propre.get("appel") is not None else appel
    return seuil, appel


def montants_par_entite(exercice, entites):
    """Seuil et appel de chaque entreprise d'un groupe (écran de l'exercice) ; rien pour une convention à une seule entreprise."""
    if len(entites) < 2:
        return []
    return [{"Entite": e, "Seuil": s, "Appel": a, "AppelSaisi": a == 0} for e in entites for s, a in [montants_fonds(exercice, e)]]


def lire_montants_entites(valeur):
    """Seuils et appels par entreprise envoyés avec l'exercice : {entreprise: {seuil, appel}} ou liste [{Entite, Seuil, Appel, AppelSaisi}] ;
    appel 0 ou AppelSaisi : montant saisi à chaque appel."""
    lignes = valeur.items() if isinstance(valeur, dict) else [(x.get("Entite") or x.get("entite"), x) for x in (valeur or []) if isinstance(x, dict)]
    resultat = {}
    for nom, x in lignes:
        nom = str(nom or "").strip()[:150]
        if not nom or not isinstance(x, dict):
            continue
        seuil = _entier(x.get("seuil", x.get("Seuil")), f"Seuil d'alerte de {nom}")
        saisi = _oui(x.get("AppelSaisi", x.get("appel_saisi", False)))
        appel = 0 if saisi else _entier(x.get("appel", x.get("Appel")), f"Appel de fonds de {nom}")
        if seuil is None or appel is None:
            raise ErreurRafas(f"Indiquez le seuil d'alerte et l'appel de fonds de {nom}.")
        resultat[nom] = {"seuil": seuil, "appel": appel}
    return resultat


def appel_conseille(solde, en_attente, seuil, montant_appel):
    """Appel de fonds conseillé : rien tant que la provision disponible, augmentée des appels émis et pas encore versés, atteint le seuil
    d'alerte (et n'est pas vide) ; sinon un appel du montant fixé, ou plusieurs si un seul ne ramène pas le fonds au-dessus du seuil
    (dépassement important). Sans montant d'appel fixé : le manque, arrondi à la centaine de mille supérieure."""
    prevu = int(round(solde)) + int(en_attente or 0)
    if prevu >= seuil and prevu > 0:
        return 0
    manque = max(seuil - prevu, 1)
    if montant_appel > 0:
        return -(-manque // montant_appel) * montant_appel
    return _arrondi_haut(manque)


# Numéro de la facture d'appel à provision, comme ceux d'OREOLE : « 03-REM-MUC/APPRORAFAS-026 » (EXAT AGRICULTURE, 3e appel de l'exercice
# 2026), « 02-RAF-CSM/APPRORAFAS-025 » (CLUB SAINT MICHEL, 2e appel de 2025) : rang de l'appel de l'entité dans l'exercice sur deux chiffres,
# code de l'entité, année de début de l'exercice sur trois chiffres
MOTIF_FACTURE = re.compile(r"^\s*\d+\s*-\s*(.+?)\s*/\s*APPRORAFAS\s*-\s*\d+\s*$", re.IGNORECASE)


def code_entite_facture(entite):
    """Code d'une entité à défaut d'appel précédent numéroté : RAF- puis les initiales de ses trois premiers mots (CLUB SAINT MICHEL ->
    RAF-CSM, comme la facture d'OREOLE), ou les trois premières lettres d'un nom plus court (EXAT AGRICULTURE -> RAF-EXA)."""
    mots = [m for m in re.split(r"[^A-Z0-9]+", normaliser(entite)) if m]
    if not mots:
        return "RAF"
    return f"RAF-{''.join(m[0] for m in mots[:3]) if len(mots) >= 3 else mots[0][:3]}"


def numero_facture_appel(rang, code, annee):
    return f"{int(rang):02d}-{str(code).strip().upper()}/APPRORAFAS-{int(annee) % 1000:03d}"


def premier_numero_libre(rang, code, annee, pris):
    """Numéro de facture au rang de l'appel, ou au premier rang suivant qu'aucun appel en cours ne porte (pris : numéros en majuscules)."""
    rang = max(int(rang), 1)
    while numero_facture_appel(rang, code, annee).upper() in pris:
        rang += 1
    return numero_facture_appel(rang, code, annee)


def facture_proposee(cursor, idconvention, annee, entite, rang):
    """Numéro de facture du prochain appel d'une entité, attribué d'office à l'émission (demande du 2026-12-18) : code repris de son dernier
    appel numéroté, toutes périodes de la convention (« REM-MUC » pour EXAT AGRICULTURE chez OREOLE), sinon code_entite_facture ; rang suivant
    si un appel non annulé porte déjà ce numéro. Migration 0249 requise (colonne annule)."""
    precedents = _lignes(cursor, """SELECT a.numero_facture, a.entite FROM lephare_rafas_appel a JOIN lephare_rafas_exercice e ON e.idexercice = a.idexercice
                                    WHERE e.idconvention = %s AND a.numero_facture <> '' ORDER BY a.date_appel DESC, a.idappel DESC""", [idconvention])
    cle = normaliser(entite)
    code = next((m.group(1) for p in precedents if normaliser(p["entite"]) == cle for m in [MOTIF_FACTURE.match(p["numero_facture"])] if m), None)
    cursor.execute("SELECT upper(numero_facture) FROM lephare_rafas_appel WHERE numero_facture <> '' AND NOT annule")
    return premier_numero_libre(rang, code or code_entite_facture(entite), annee, {x[0] for x in cursor.fetchall()})


def _fr(n):
    return f"{int(round(n)):,}".replace(",", " ") + " F"


def alertes_fonds(r, jour, entite=None):
    """Contrôles du fonds (convention RAFAS : la provision est ajustée selon les dépenses, aucune règle n'arrête les remboursements quand
    elle est épuisée ; le dépassement est donc signalé, jamais bloqué) :
    - dépassement : provision disponible négative, dépenses remboursées au-delà des fonds reçus ;
    - seuil d'alerte de l'exercice : provision sous le montant fixé par l'exercice (15 000 000 F, règle du 2026-12-09) ;
    - consommation élevée : dépenses du dernier mois connu au-dessus du budget mensuel des sinistres (enveloppe de la convention / mois de
      l'exercice), et projection à l'échéance au-delà de l'enveloppe ;
    - appel de fonds non versé après sa date limite."""
    alertes = []
    nom = f"{entite} : " if entite else ""

    def ajouter(code, niveau, titre, texte):
        alertes.append({"Code": code, "Niveau": niveau, "Titre": titre, "Texte": f"{nom}{texte}", "Entite": entite or ""})

    if r["Solde"] < 0:
        ajouter("DEPASSEMENT", "critique", "Dépassement des fonds reçus",
                f"les dépenses remboursées ({_fr(r['Depenses'])}) dépassent de {_fr(-r['Solde'])} la provision reçue "
                f"({_fr(r['Versements'])}{' moins les honoraires prélevés' if sum(r['HonorairesPreleves'].values()) else ''}).")
    elif r["Seuil"] is not None and r["Solde"] < r["Seuil"]:
        ajouter("SEUIL", "attention", "Provision sous le seuil d'alerte", f"{_fr(r['Solde'])} disponibles, sous le seuil d'alerte de {_fr(r['Seuil'])}.")
    enveloppe = r["Budget"]["Enveloppe"]
    mensuel = enveloppe / max(len(r["Mensuel"]), 1) if enveloppe else None
    dernier = next((m for m in reversed(r["Mensuel"]) if m["Depenses"] is not None), None)
    if mensuel and dernier and dernier["Depenses"] > mensuel:
        ajouter("MOIS_ELEVE", "attention", "Consommation élevée",
                f"{dernier['Libelle']} : {_fr(dernier['Depenses'])} remboursés, au-dessus du budget mensuel des sinistres ({_fr(mensuel)}).")
    if r["Projection"] and enveloppe and r["Projection"] > enveloppe:
        ajouter("PROJECTION", "attention", "Enveloppe dépassée au rythme actuel",
                f"projection à l'échéance {_fr(r['Projection'])} pour une enveloppe des sinistres de {_fr(enveloppe)}.")
    for a in r["Appels"]:
        if a["reste"] > 0 and a.get("date_limite") and a["date_limite"] < jour:
            ajouter("APPEL_EN_RETARD", "attention", "Appel de fonds non versé",
                    f"{a.get('numero_facture') or a['numero']} : {_fr(a['reste'])} restent à verser depuis le {a['date_limite'].strftime('%d/%m/%Y')}.")
    return alertes


def historique_fonds(mois, par_mois, appels, versements, honoraires, jour):
    """Historique mois par mois de l'exercice : dépenses du mois et cumulées (jusqu'au dernier mois connu du gestionnaire), appels de fonds,
    versements et honoraires réglés cumulés, provision disponible en fin de mois (versements - dépenses - honoraires réglés), appels émis
    dans le mois. Arrêté au mois en cours ou au dernier mouvement ; une date hors de l'exercice compte au premier ou au dernier mois."""
    def rang(d):
        m = dt.date(d.year, d.month, 1)
        return 0 if m < mois[0] else len(mois) - 1 if m > mois[-1] else mois.index(m)
    connus = [i for i, m in enumerate(mois) if m in par_mois]
    dernier_depense = connus[-1] if connus else -1
    bornes = [dernier_depense] + [rang(a["date_appel"]) for a in appels] + [rang(v["date_versement"]) for v in versements]
    bornes += [rang(h["date_paiement"]) for h in honoraires if h["date_paiement"]]
    if jour >= mois[0]:
        bornes.append(rang(jour))
    dernier = max(bornes)
    serie, depenses, appele, verse, regle = [], 0, 0, 0, 0
    for i, m in enumerate(mois):
        if i > dernier:
            serie.append({"Mois": m.isoformat(), "Libelle": libelle_mois(m), "LibelleCourt": libelle_mois(m, court=True), "DepensesMois": None,
                          "Depenses": None, "Appele": None, "Verse": None, "HonorairesRegles": None, "Provision": None, "Appels": []})
            continue
        depenses += (par_mois.get(m) or {}).get("Depenses", 0) if i <= dernier_depense else 0
        du_mois = [a for a in appels if rang(a["date_appel"]) == i]
        appele += sum(int(a["montant"]) for a in du_mois)
        verse += sum(int(v["montant"]) for v in versements if rang(v["date_versement"]) == i)
        regle += sum(int(h["montant"]) for h in honoraires if h["date_paiement"] and rang(h["date_paiement"]) == i)
        serie.append({"Mois": m.isoformat(), "Libelle": libelle_mois(m), "LibelleCourt": libelle_mois(m, court=True),
                      "DepensesMois": (par_mois.get(m) or {}).get("Depenses", 0) if i <= dernier_depense else None,
                      "Depenses": depenses if i <= dernier_depense else None, "Appele": appele, "Verse": verse, "HonorairesRegles": regle,
                      "Provision": verse - depenses - regle, "Appels": [{"Numero": a["numero"], "Montant": int(a["montant"]), "Entite": a.get("entite") or ""}
                                                                          for a in du_mois]})
    return serie


# ------------------------------------------------------------------ incorporations et retraits (demande du 2026-11-20)
def fraction_restante(exercice, date_effet):
    """Part de l'exercice qui reste à courir à partir de la date d'effet (jours inclus)."""
    total = (exercice["date_echeance"] - exercice["date_effet"]).days + 1
    restant = (exercice["date_echeance"] - max(date_effet, exercice["date_effet"])).days + 1
    return Decimal(max(0, min(total, restant))) / Decimal(total) if total > 0 else Decimal(0)


def montant_mouvement(nature, cotisation, familles, fraction):
    """Cotisations apportées (incorporation) ou retirées (retrait) : cotisation annuelle par famille x familles x part de l'exercice."""
    montant = (Decimal(cotisation or 0) * familles * Decimal(fraction)).quantize(Decimal("1"))
    return montant if nature == "INCORPORATION" else -montant


def familles_ajustees(colleges, mouvements):
    """Familles de chaque collège après les incorporations et retraits non annulés de l'exercice."""
    familles = {c["code"]: int(c["familles"] or 0) for c in colleges}
    for m in mouvements:
        if not m["annule"]:
            familles[m["code_college"]] = familles.get(m["code_college"], 0) + (m["familles"] if m["nature"] == "INCORPORATION" else -m["familles"])
    return familles


def budget_ajuste(exercice, mouvements):
    """Budget de la convention corrigé des mouvements de l'exercice : cotisations initiales + cotisations des incorporations - celles des
    retraits ; honoraires, commission et enveloppe recalculés aux taux de l'exercice. None sans mouvement."""
    actifs = [m for m in mouvements if not m["annule"]]
    if not actifs:
        return None
    cotisations = Decimal(exercice["budget"]["Cotisations"]) + sum((Decimal(m["montant"]) for m in actifs), Decimal(0))
    honoraires = (cotisations * Decimal(exercice["taux_honoraires"] or 0) / 100).quantize(Decimal("1"))
    commission = (cotisations * Decimal(exercice["taux_commission"] or 0) / 100).quantize(Decimal("1"))
    return {"Cotisations": int(cotisations), "Honoraires": int(honoraires), "Commission": int(commission),
            "Enveloppe": int(cotisations - honoraires - commission)}


def _mouvements(cursor, idexercice):
    cursor.execute("SELECT to_regclass('public.lephare_rafas_mouvement') IS NOT NULL")
    if not cursor.fetchone()[0]:
        return []
    lignes = _lignes(cursor, "SELECT * FROM lephare_rafas_mouvement WHERE idexercice = %s ORDER BY date_effet, idmouvement", [idexercice])
    for m in lignes:
        m["adherents"] = m["adherents"] if isinstance(m["adherents"], list) else json.loads(m["adherents"] or "[]")
    return lignes


def _adherents(brut):
    """Adhérents concernés par un mouvement : [{Nom, Matricule, Personnes}] (facultatif ; leur nombre donne celui des familles)."""
    resultat = []
    for a in (brut or [])[:500]:
        a = a if isinstance(a, dict) else {"Nom": str(a)}
        nom = str(a.get("Nom") or "").strip()[:150]
        if not nom:
            continue
        personnes = a.get("Personnes")
        resultat.append({"Nom": nom, "Matricule": str(a.get("Matricule") or "").strip()[:30],
                         "Personnes": _entier(personnes, f"Personnes de {nom}", mini=1, maxi=30) if personnes not in (None, "") else None})
    return resultat


def _cle_famille(matricule, nom):
    """Identité d'une famille : matricule de l'adhérent s'il est connu, sinon son nom normalisé."""
    matricule = str(matricule or "").strip()
    return ("M", matricule) if matricule else ("N", normaliser(nom))


def familles_college(cursor, idconvention, exercice, code_college, jour=None):
    """Familles d'un collège de l'exercice (demande du 2026-11-20 : « le système doit présenter la liste des familles et on choisit la famille
    à retirer », puis « revois l'incorporation ») : adhérents distincts de l'effectif le plus récent du gestionnaire, avec leurs dates
    d'entrée et de sortie et le nombre de membres présents, puis familles incorporées par avenant.
    - Nouvelle : entrée dans l'effectif en cours de contrat (après le premier jour de l'exercice), donc à incorporer par avenant ;
    - Sortie : date de sortie de l'adhérent, ou du dernier membre quand toute la famille sort (sortie passée ou annoncée), donc à retirer ;
      une famille sortie avant le début de l'exercice n'est pas reprise ;
    - Incorporee / Retiree : numéro de l'avenant d'incorporation ou de retrait qui la porte déjà.
    Renvoie (familles, situation)."""
    jour = jour or dt.date.today()
    _convention, _exercices_, _liens_, ctx = _contexte(cursor, idconvention, jour)
    situation, _imports = _situation(cursor, idconvention)
    membres = defaultdict(list)
    if situation:
        for b in _beneficiaires(cursor, situation["idimport"]):
            b = ctx.enrichir(b)
            if b["_college"] == code_college:
                membres[_cle_famille(b["matricule_adherent"] or b["matricule"], "")].append(b)
    familles = {}
    for cle, liste in membres.items():
        adherent = next((b for b in liste if b["lien"] == "A"), liste[0])
        presents = [b for b in liste if not b["date_sortie"] or b["date_sortie"] >= jour]
        sortie = adherent["date_sortie"] if adherent["lien"] == "A" and adherent["date_sortie"] else (
            max(b["date_sortie"] for b in liste) if all(b["date_sortie"] for b in liste) else None)
        if sortie and sortie < exercice["date_effet"]:
            continue
        # Entrée de la famille : celle de l'adhérent, à défaut celle du premier membre entré
        entrees = sorted((b["lien"] != "A", b["date_entree"]) for b in liste if b["date_entree"])
        familles[cle] = {"Matricule": str(adherent["matricule_adherent"] or adherent["matricule"]), "Nom": adherent["adherent"] or adherent["nom"],
                         "Personnes": len(presents) or len(liste), "Source": "EFFECTIF", "Avenant": "", "Entree": entrees[0][1] if entrees else None,
                         "Sortie": sortie}
    mouvements = [m for m in _mouvements(cursor, exercice["idexercice"]) if not m["annule"] and m["code_college"] == code_college]
    portees = {"INCORPORATION": {}, "RETRAIT": {}}
    for m in mouvements:
        for a in m["adherents"]:
            portees[m["nature"]][_cle_famille(a.get("Matricule"), a.get("Nom"))] = m["numero"]
            portees[m["nature"]][("N", normaliser(a.get("Nom")))] = m["numero"]
            if m["nature"] == "INCORPORATION":
                familles.setdefault(_cle_famille(a.get("Matricule"), a.get("Nom")), {
                    "Matricule": a.get("Matricule") or "", "Nom": a.get("Nom") or "", "Personnes": a.get("Personnes") or 0,
                    "Source": "INCORPORATION", "Avenant": m["numero"], "Entree": m["date_effet"], "Sortie": None})

    def porteur(nature, cle, f):
        return portees[nature].get(cle) or portees[nature].get(("N", normaliser(f["Nom"]))) or ""

    # Règle de l'utilisateur (2026-11-20) : « l'incorporation se fait en cours de contrat » ; une famille entrée le premier jour de l'exercice
    # fait partie de la population de départ, comptée par la convention
    lignes = [{**f, "Nouvelle": bool(f["Entree"] and f["Entree"] > exercice["date_effet"]), "Incorporee": porteur("INCORPORATION", cle, f),
               "Retiree": porteur("RETRAIT", cle, f)} for cle, f in familles.items()]
    # Familles sorties en tête (à retirer), familles déjà retirées en fin de liste
    lignes.sort(key=lambda f: (bool(f["Retiree"]), not f["Sortie"], normaliser(f["Nom"])))
    return lignes, situation


def liste_familles_college(idexercice, params):
    with connection.cursor() as cursor:
        e = _exercice_de(cursor, idexercice)
        exercice = next(x for x in _exercices(cursor, e["idconvention"]) if x["idexercice"] == e["idexercice"])
        code = str(params.get("college") or "")
        if not any(c["code"] == code for c in exercice["colleges"]):
            raise ErreurRafas("Choisissez un collège de l'exercice.")
        familles, situation = familles_college(cursor, e["idconvention"], exercice, code)
    return _json({"Familles": familles, "Situation": situation["situation"] if situation else None})


def creer_mouvement(idexercice, d, user):
    nature = str(d.get("nature") or "").upper()
    if nature not in NATURES_MOUVEMENT:
        raise ErreurRafas("Choisissez une incorporation ou un retrait.")
    adherents = _adherents(d.get("adherents"))
    familles = _entier(d.get("familles"), "Nombre de familles", mini=1, maxi=100000) if d.get("familles") not in (None, "") else len(adherents)
    if not familles:
        raise ErreurRafas("Indiquez le nombre de familles ou la liste des adhérents.")
    if adherents and len(adherents) != familles:
        raise ErreurRafas(f"La liste compte {len(adherents)} adhérent(s) pour {familles} famille(s) : une ligne par famille.")
    vues = set()
    for a in adherents:
        cle = _cle_famille(a["Matricule"], a["Nom"])
        if cle in vues:
            raise ErreurRafas(f"La famille {a['Nom']} figure deux fois dans l'avenant.")
        vues.add(cle)
    jour = _date(d.get("date_effet"))
    if not jour:
        raise ErreurRafas("Date d'effet obligatoire.")
    personnes_saisies = d.get("personnes") not in (None, "")
    personnes = _entier(d.get("personnes"), "Personnes", mini=0, maxi=1000000) if personnes_saisies else (
        sum(a["Personnes"] or 0 for a in adherents) or None)
    prorata = d.get("prorata") in (True, "true", "1", 1)
    motif = str(d.get("motif") or "").strip()[:500]
    with transaction.atomic(), connection.cursor() as cursor:
        e = _exercice_de(cursor, idexercice)
        if not e["date_effet"] <= jour <= e["date_echeance"]:
            raise ErreurRafas(f"La date d'effet doit être dans l'exercice, du {e['date_effet']:%d/%m/%Y} au {e['date_echeance']:%d/%m/%Y}.")
        if nature == "INCORPORATION" and jour == e["date_effet"]:
            raise ErreurRafas(f"Une incorporation se fait en cours de contrat : date d'effet après le {e['date_effet']:%d/%m/%Y}.")
        exercice = next(x for x in _exercices(cursor, e["idconvention"]) if x["idexercice"] == e["idexercice"])
        college = next((c for c in exercice["colleges"] if c["code"] == str(d.get("code_college") or "")), None)
        if not college:
            raise ErreurRafas("Choisissez un collège de l'exercice.")
        cursor.execute("LOCK TABLE lephare_rafas_mouvement IN SHARE ROW EXCLUSIVE MODE")
        actuelles = familles_ajustees(exercice["colleges"], _mouvements(cursor, idexercice)).get(college["code"], 0)
        if nature == "RETRAIT" and familles > actuelles:
            raise ErreurRafas(f"Le collège {college['libelle']} ne compte que {actuelles} famille(s) : {familles} ne peuvent pas en être retirées.")
        if nature == "RETRAIT":
            # Effectif du gestionnaire importé : le retrait se choisit dans la liste des familles du collège (effectif, incorporations) ;
            # sans effectif, les familles de la convention ne sont pas nommées : familles saisies ou nombre seul, sauf famille déjà retirée
            connues, situation_eff = familles_college(cursor, e["idconvention"], exercice, college["code"])
            if not situation_eff:
                for a in adherents:
                    deja = next((f["Retiree"] for f in connues if f["Retiree"] and (_cle_famille(f["Matricule"], f["Nom"]) == _cle_famille(a["Matricule"], a["Nom"])
                                                                                     or normaliser(f["Nom"]) == normaliser(a["Nom"]))), "")
                    if deja:
                        raise ErreurRafas(f"La famille {a['Nom']} a déjà été retirée ({deja}).")
            elif connues:
                if not adherents:
                    raise ErreurRafas("Choisissez dans la liste les familles à retirer.")
                disponibles = {_cle_famille(f["Matricule"], f["Nom"]) for f in connues if not f["Retiree"]}
                disponibles |= {("N", normaliser(f["Nom"])) for f in connues if not f["Retiree"]}
                for a in adherents:
                    if _cle_famille(a["Matricule"], a["Nom"]) not in disponibles:
                        deja = next((f["Retiree"] for f in connues if f["Retiree"] and _cle_famille(f["Matricule"], f["Nom"]) == _cle_famille(a["Matricule"], a["Nom"])), "")
                        raise ErreurRafas(f"La famille {a['Nom']} a déjà été retirée ({deja})." if deja
                                          else f"La famille {a['Nom']} ne figure pas dans le collège {college['libelle']}.")
        if nature == "INCORPORATION":
            # Familles nommées : entrées dans l'effectif depuis le début de l'exercice (choisies dans la liste), ou pas encore dans l'effectif ;
            # une famille déjà comptée par la convention ou déjà incorporée est refusée
            if not adherents:
                raise ErreurRafas("Choisissez dans la liste ou ajoutez les familles à incorporer.")
            connues, _situation_eff = familles_college(cursor, e["idconvention"], exercice, college["code"])
            par_cle = {}
            for f in connues:
                par_cle.setdefault(_cle_famille(f["Matricule"], f["Nom"]), f)
                par_cle.setdefault(("N", normaliser(f["Nom"])), f)
            for a in adherents:
                f = par_cle.get(_cle_famille(a["Matricule"], a["Nom"])) or par_cle.get(("N", normaliser(a["Nom"])))
                if not f or f["Retiree"]:
                    continue
                if f["Incorporee"]:
                    raise ErreurRafas(f"La famille {a['Nom']} est déjà incorporée ({f['Incorporee']}).")
                if not f["Nouvelle"]:
                    depuis = f" depuis le {f['Entree']:%d/%m/%Y}" if f.get("Entree") else ""
                    raise ErreurRafas(f"La famille {a['Nom']} fait déjà partie du collège{depuis} : elle est comptée par la convention.")
                if not a["Personnes"] and f["Personnes"]:
                    a["Personnes"] = f["Personnes"]
            if not personnes_saisies:
                personnes = sum(a["Personnes"] or 0 for a in adherents) or None
        fraction = fraction_restante(e, jour) if prorata else Decimal(1)
        montant = montant_mouvement(nature, college["cotisation"], familles, fraction)
        numero = _numero(cursor, "lephare_rafas_mouvement", PREFIXES[nature], jour.year)
        cursor.execute(
            """INSERT INTO lephare_rafas_mouvement (idexercice, numero, nature, code_college, date_effet, familles, personnes, adherents, cotisation,
                                                    prorata, fraction, montant, motif, idoperateur, operateur)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s, %s, %s, %s, %s) RETURNING idmouvement""",
            [idexercice, numero, nature, college["code"], jour, familles, personnes, json.dumps(adherents, ensure_ascii=False), college["cotisation"],
             prorata, fraction.quantize(Decimal("0.000001")), montant, motif, getattr(user, "id", None), _operateur(user)])
        idmouvement = cursor.fetchone()[0]
    return {"IdMouvement": idmouvement, "Numero": numero, **fonds(e["idconvention"], {"exercice": idexercice})}


def annuler_mouvement(idmouvement, d):
    motif = str(d.get("motif") or "").strip()
    if len(motif) < 5:
        raise ErreurRafas("Indiquez le motif de l'annulation (5 caractères au moins).")
    with transaction.atomic(), connection.cursor() as cursor:
        m = _une(cursor, """SELECT m.*, e.idconvention FROM lephare_rafas_mouvement m JOIN lephare_rafas_exercice e ON e.idexercice = m.idexercice
                            WHERE m.idmouvement = %s FOR UPDATE OF m""", [idmouvement])
        if not m:
            raise ErreurRafas("Mouvement introuvable.")
        if m["annule"]:
            raise ErreurRafas("Ce mouvement est déjà annulé.")
        if m["nature"] == "INCORPORATION":
            # Annuler une incorporation retire ses familles : le collège ne doit pas passer sous zéro (retraits enregistrés après elle)
            exercice = next(x for x in _exercices(cursor, m["idconvention"]) if x["idexercice"] == m["idexercice"])
            reste = familles_ajustees(exercice["colleges"], [x for x in _mouvements(cursor, m["idexercice"]) if x["idmouvement"] != idmouvement])
            if reste.get(m["code_college"], 0) < 0:
                raise ErreurRafas("Des retraits enregistrés après cette incorporation portent sur ses familles : annulez-les d'abord.")
        cursor.execute("""UPDATE lephare_rafas_mouvement SET annule = true, motif_annulation = %s, date_annulation = now() WHERE idmouvement = %s""",
                       [motif[:500], idmouvement])
    return fonds(m["idconvention"], {"exercice": m["idexercice"]})


def _tables_presentes(cursor):
    cursor.execute("SELECT to_regclass('public.lephare_rafas_convention') IS NOT NULL")
    return cursor.fetchone()[0]


# ------------------------------------------------------------------ lecture des conventions
def _exercices(cursor, idconvention):
    exercices = _lignes(cursor, "SELECT * FROM lephare_rafas_exercice WHERE idconvention = %s ORDER BY date_effet", [idconvention])
    colleges = _lignes(cursor, """SELECT c.* FROM lephare_rafas_college c JOIN lephare_rafas_exercice e ON e.idexercice = c.idexercice
                                  WHERE e.idconvention = %s ORDER BY c.ordre, c.idcollege""", [idconvention])
    par_exercice = defaultdict(list)
    for c in colleges:
        c["bareme"] = c["bareme"] if isinstance(c["bareme"], list) else json.loads(c["bareme"] or "[]")
        par_exercice[c["idexercice"]].append(c)
    annoter_entites(colleges, _liens(cursor, idconvention))
    for e in exercices:
        e["colleges"] = par_exercice[e["idexercice"]]
        e["budget"] = budget(e["colleges"], e["taux_honoraires"], e["taux_commission"])
        if "montants_entites" in e:
            e["montants_entites"] = {v["Entite"]: {"seuil": v.get("seuil"), "appel": v.get("appel")} for v in _montants_saisis(e).values()}
    return exercices


def exercice_du_jour(exercices, jour):
    """Exercice en cours au jour donné, sinon le dernier commencé, sinon le premier."""
    for e in exercices:
        if e["date_effet"] <= jour <= e["date_echeance"]:
            return e
    passes = [e for e in exercices if e["date_effet"] <= jour]
    return passes[-1] if passes else (exercices[0] if exercices else None)


def _liens(cursor, idconvention):
    return {l["code_college"]: l for l in _lignes(cursor, "SELECT * FROM lephare_rafas_college_gestionnaire WHERE idconvention = %s ORDER BY code_college", [idconvention])}


def _colleges_convention(exercices):
    """Collèges de toutes les périodes (le plus récent libellé l'emporte), dans l'ordre du dernier exercice."""
    vus = {}
    for e in exercices:
        for c in e["colleges"]:
            vus[c["code"]] = {"code": c["code"], "libelle": c["libelle"], "categorie": c["categorie"], "entite": c.get("entite")}
    return list(vus.values())


def _situation(cursor, idconvention, au=None):
    """Effectif retenu : celui dont la date de situation est la plus proche avant la fin de période (sinon le premier après). À même date, la
    liste de l'effectif d'OREOLE l'emporte sur l'effectif du gestionnaire (elle est importée après lui et le complète)."""
    imports = _lignes(cursor, """SELECT idimport, situation, lignes, fichier, feuille, COALESCE(details->>'Source', '') AS source
                                 FROM lephare_rafas_import WHERE idconvention = %s AND nature = 'EFFECTIF' AND situation IS NOT NULL
                                 ORDER BY situation, COALESCE(details->>'Source', '') = %s, idimport""", [idconvention, SOURCE_LISTE])
    if not imports:
        return None, imports
    if au is None:
        return imports[-1], imports
    avant = [i for i in imports if i["situation"] <= au]
    return (avant[-1] if avant else imports[0]), imports


def _beneficiaires(cursor, idimport):
    return _lignes(cursor, "SELECT * FROM lephare_rafas_beneficiaire WHERE idimport = %s", [idimport])


def _familles_reelles(cursor, convention_id, liens, jour=None):
    """Familles (adhérents distincts) de l'effectif le plus récent, par collège de la convention, hors sortis."""
    situation, _imports = _situation(cursor, convention_id)
    if not situation:
        return None, None
    jour = jour or dt.date.today()
    familles = defaultdict(set)
    for b in _lignes(cursor, "SELECT matricule, matricule_adherent, code_college, date_sortie FROM lephare_rafas_beneficiaire WHERE idimport = %s",
                     [situation["idimport"]]):
        if b["date_sortie"] and b["date_sortie"] < jour:
            continue
        code = (liens.get(b["code_college"]) or {}).get("college") or ""
        familles[code].add(b["matricule_adherent"] or b["matricule"])
    return {k: len(v) for k, v in familles.items()}, situation


def familles_couvertes(lignes, liens, debut, fin):
    """Familles (adhérents distincts) couvertes au moins un jour de l'exercice [debut, fin], par collège de la convention : entrées au plus
    tard à l'échéance, pas sorties avant le début. Base de la régularisation des honoraires (« l'ensemble des familles bénéficiant des
    prestations », convention RAFAS) ; une famille compte une fois, pour l'exercice entier (tarif forfaitaire, sans prorata)."""
    familles = defaultdict(set)
    for b in lignes:
        if (b.get("date_entree") and b["date_entree"] > fin) or (b.get("date_sortie") and b["date_sortie"] < debut):
            continue
        code = (liens.get(b["code_college"]) or {}).get("college") or ""
        familles[code].add(b["matricule_adherent"] or b["matricule"])
    return {k: len(v) for k, v in familles.items()}


def _familles_couvertes(cursor, idconvention, liens, exercice):
    """Familles couvertes pendant l'exercice d'après l'effectif du gestionnaire le plus proche de son échéance (familles_couvertes)."""
    situation, _imports = _situation(cursor, idconvention, exercice["date_echeance"])
    if not situation:
        return None, None
    lignes = _lignes(cursor, """SELECT matricule, matricule_adherent, code_college, date_entree, date_sortie FROM lephare_rafas_beneficiaire
                                WHERE idimport = %s""", [situation["idimport"]])
    return familles_couvertes(lignes, liens, exercice["date_effet"], exercice["date_echeance"]), situation


def regularisation_honoraires(colleges, taux_honoraires, taux_commission, familles, honoraires):
    """Régularisation des honoraires de gestion (réponse de l'utilisateur du 2026-12-14 : recalculés en fin d'exercice sur les familles
    réellement couvertes) : honoraires du gestionnaire et commission de courtage dus sur les cotisations de ces familles, face aux factures
    déjà émises de l'exercice ; écart positif : reste à facturer, négatif : trop facturé (aucun avoir automatique)."""
    du = budget(colleges, taux_honoraires, taux_commission, familles)
    lignes = []
    for beneficiaire, taux, cle in (("GESTIONNAIRE", taux_honoraires, "Honoraires"), ("COURTIER", taux_commission, "Commission")):
        facture = sum(int(h["montant"]) for h in honoraires if h["beneficiaire"] == beneficiaire)
        lignes.append({"Beneficiaire": beneficiaire, "Taux": float(taux or 0), "Du": du[cle], "Facture": facture, "Ecart": du[cle] - facture})
    return {"Familles": sum(familles.get(c["code"], 0) for c in colleges), "FamillesConvention": sum(int(c["familles"] or 0) for c in colleges),
            "Cotisations": du["Cotisations"], "Lignes": lignes}


def _prestations(cursor, idconvention, du, au, champs=None):
    champs = champs or CHAMPS_PRESTATION
    lignes = _lignes(cursor, f"SELECT {', '.join(champs)} FROM lephare_rafas_prestation WHERE idconvention = %s AND mois BETWEEN %s AND %s",
                     [idconvention, du, au])
    for p in lignes:
        for c in ("reclame", "exclus", "depassement", "rembourse", "part_patient"):
            if c in p:
                p[c] = int(p[c] or 0)
        if "tm" in p:
            p["tm"] = float(p["tm"] or 0)
    return lignes


def _depenses_par_mois(cursor, idconvention, du, au, codes=None):
    """Dépenses remboursées par mois ; codes : collèges du gestionnaire retenus (une entité), None pour toute la convention."""
    if codes is not None and not codes:
        return {}
    filtre, params = ("AND code_college = ANY(%s)", [list(codes)]) if codes is not None else ("", [])
    return {l["mois"]: {"Depenses": int(l["d"] or 0), "Actes": l["n"], "Reclame": int(l["r"] or 0)} for l in _lignes(cursor, f"""
        SELECT mois, SUM(rembourse) AS d, SUM(reclame) AS r, COUNT(*) AS n FROM lephare_rafas_prestation
        WHERE idconvention = %s AND mois BETWEEN %s AND %s {filtre} GROUP BY mois""", [idconvention, du, au] + params)}


def _finances(cursor, exercice, entite=None):
    """Appels de fonds (versé, dernier versement), versements et factures de l'exercice ; entite : ceux de cette entité seulement (un
    versement rattaché à un appel suit l'entité de l'appel). Appels et versements annulés (migration 0249) : à part, hors de tout calcul ;
    rang de chaque appel parmi ceux de son entité (1er, 2e appel de fonds de l'exercice)."""
    avec = colonnes_entite(cursor)
    annulation = colonnes_annulation(cursor)
    actif = " AND NOT v.annule" if annulation else ""
    appels = _lignes(cursor, f"""SELECT a.*, COALESCE((SELECT SUM(v.montant) FROM lephare_rafas_versement v WHERE v.idappel = a.idappel{actif}), 0) AS verse,
                                       (SELECT MAX(v.date_versement) FROM lephare_rafas_versement v WHERE v.idappel = a.idappel{actif}) AS dernier_versement
                                 FROM lephare_rafas_appel a WHERE a.idexercice = %s ORDER BY a.date_appel, a.idappel""", [exercice["idexercice"]])
    versements = _lignes(cursor, f"""SELECT v.*, a.numero AS numero_appel{", a.numero_facture AS facture_appel" if annulation else ""}
                                            {", COALESCE(NULLIF(a.entite, ''), v.entite) AS entite_versement" if avec else ""}
                                     FROM lephare_rafas_versement v LEFT JOIN lephare_rafas_appel a ON a.idappel = v.idappel
                                     WHERE v.idexercice = %s ORDER BY v.date_versement, v.idversement""", [exercice["idexercice"]])
    honoraires = _lignes(cursor, "SELECT * FROM lephare_rafas_honoraire WHERE idexercice = %s ORDER BY date_emission, idhonoraire", [exercice["idexercice"]])
    for a in appels:
        if avec:
            a["base"] = a["base"] if isinstance(a["base"], dict) else json.loads(a["base"] or "{}")
        a.setdefault("annule", False)
        a.setdefault("numero_facture", "")
    for v in versements:
        if avec:
            v["entite"] = v.pop("entite_versement")
        v.setdefault("annule", False)
    for h in honoraires:
        h.setdefault("sur_fonds", True)
    if entite is not None and avec:
        cle = normaliser(entite)
        appels = [a for a in appels if normaliser(a["entite"]) == cle]
        versements = [v for v in versements if normaliser(v["entite"]) == cle]
        honoraires = [h for h in honoraires if normaliser(h["entite"]) == cle]
    annules = {"Appels": [a for a in appels if a["annule"]], "Versements": [v for v in versements if v["annule"]]}
    appels = [a for a in appels if not a["annule"]]
    versements = [v for v in versements if not v["annule"]]
    rangs = Counter()
    for a in appels:
        rangs[normaliser(a.get("entite"))] += 1
        a["rang"] = rangs[normaliser(a.get("entite"))]
    return appels, versements, honoraires, annules


def _depenses_par_college(cursor, idconvention, mois, codes_gestionnaire, liens, colleges, souscripteur, avant=None):
    """Dépenses remboursées de chaque collège de la convention, mois par mois sur l'exercice (relevé de compte d'OREOLE : CADRES, AM/O) ;
    avant : mois clos avant cette date seulement (relevé joint à un appel de fonds). Collèges du gestionnaire non rattachés : une ligne à part."""
    filtre, params = ("AND code_college = ANY(%s)", [list(codes_gestionnaire)]) if codes_gestionnaire is not None else ("", [])
    if codes_gestionnaire is not None and not codes_gestionnaire:
        return []
    lignes = _lignes(cursor, f"""SELECT mois, code_college, SUM(rembourse) AS d FROM lephare_rafas_prestation
                                 WHERE idconvention = %s AND mois BETWEEN %s AND %s {filtre} GROUP BY mois, code_college""",
                     [idconvention, mois[0], mois[-1]] + params)
    par = defaultdict(lambda: defaultdict(int))
    for l in lignes:
        if avant and l["mois"] >= dt.date(avant.year, avant.month, 1):
            continue
        par[(liens.get(l["code_college"]) or {}).get("college") or ""][l["mois"]] += int(l["d"] or 0)
    resultat = []
    for c in colleges + [{"code": "", "libelle": "Collèges du gestionnaire non rattachés"}]:
        if c["code"] == "" and not par.get(""):
            continue
        valeurs = par.get(c["code"], {})
        e = entite_de(c, souscripteur)
        libelle = c["libelle"][len(e):].lstrip(" -") if c["code"] and normaliser(c["libelle"]).startswith(normaliser(e)) and len(c["libelle"]) > len(e) else c["libelle"]
        resultat.append({"Libelle": libelle, "Mois": [{"Mois": m, "Depenses": valeurs.get(m)} for m in mois], "Total": sum(valeurs.values())})
    return resultat


def situation_fonds(cursor, convention, exercice, liens=None, jour=None, entite=None, arrete=False, detail=True):
    """Fonds d'un exercice : budget (convention et effectif réel), dépenses mensuelles, versements, honoraires, solde, alerte et appel conseillé ;
    entite : fonds d'une entité du groupe (ses collèges et leurs dépenses, ses appels, versements et factures) ; arrete : situation arrêtée
    au jour donné (base d'un appel de fonds, même saisi après coup) : dépenses des mois clos avant le mois du jour, appels, versements et
    règlements datés au plus tard ce jour ; detail : fonds de chaque entité en plus (vue d'ensemble d'un groupe).
    Provision disponible = versements - dépenses remboursées - honoraires prélevés sur la provision (factures sur_fonds réglées ; une
    facture réglée à part par le souscripteur n'y touche pas, comme les honoraires et la commission EXAT 2026)."""
    jour = jour or dt.date.today()
    liens = liens if liens is not None else _liens(cursor, convention["idconvention"])
    complet = exercice
    entites = liste_entites(exercice["colleges"], convention["souscripteur"])
    separables = len(entites) > 1 and colonnes_entite(cursor)
    entite = entite if len(entites) > 1 else None
    codes_gestionnaire = codes = None
    if entite:
        nom = entite_connue(entite, entites)
        if not nom:
            raise ErreurRafas(f"Entité inconnue sur cet exercice : {entite}.")
        if not separables:
            raise ErreurRafas("Séparer les entités demande la migration production 0248 (python manage.py migrate production).")
        entite = nom
        colleges = [c for c in exercice["colleges"] if normaliser(entite_de(c, convention["souscripteur"])) == normaliser(nom)]
        codes = {c["code"] for c in colleges}
        exercice = {**exercice, "colleges": colleges, "budget": budget(colleges, exercice["taux_honoraires"], exercice["taux_commission"])}
        codes_gestionnaire = [k for k, l in liens.items() if l["college"] in codes]
    mois = mois_entre(exercice["date_effet"], exercice["date_echeance"])
    par_mois = _depenses_par_mois(cursor, convention["idconvention"], mois[0], mois[-1], codes_gestionnaire)
    appels, versements, honoraires, annules = _finances(cursor, exercice, entite)
    if arrete:
        par_mois = {m: v for m, v in par_mois.items() if m < dt.date(jour.year, jour.month, 1)}
        versements = [v for v in versements if v["date_versement"] <= jour]
        appels = [{**a, "verse": sum(int(v["montant"]) for v in versements if v["idappel"] == a["idappel"])} for a in appels if a["date_appel"] <= jour]
        honoraires = [{**h, "date_paiement": h["date_paiement"] if h["date_paiement"] and h["date_paiement"] <= jour else None}
                      for h in honoraires if h["date_emission"] <= jour]
    familles, situation = _familles_reelles(cursor, convention["idconvention"], liens, jour)
    # Budget de la convention corrigé des incorporations et retraits de l'exercice : il remplace le budget initial dans les calculs
    mouvements = [m for m in _mouvements(cursor, exercice["idexercice"]) if codes is None or m["code_college"] in codes]
    b_ajuste = budget_ajuste(exercice, mouvements)
    familles_apres = familles_ajustees(exercice["colleges"], mouvements)
    b_conv = b_ajuste or exercice["budget"]
    b_reel = budget(exercice["colleges"], exercice["taux_honoraires"], exercice["taux_commission"], familles) if familles is not None else None
    depenses = sum(m["Depenses"] for m in par_mois.values())
    avec = [m for m in mois if m in par_mois]
    rythme = depenses / len(avec) if avec else None
    verse = sum(int(v["montant"]) for v in versements)
    regle = {b: sum(int(h["montant"]) for h in honoraires if h["beneficiaire"] == b and h["date_paiement"]) for b in ("GESTIONNAIRE", "COURTIER")}
    emis = {b: sum(int(h["montant"]) for h in honoraires if h["beneficiaire"] == b) for b in ("GESTIONNAIRE", "COURTIER")}
    sur_fonds = [h for h in honoraires if h["sur_fonds"]]
    preleve = {b: sum(int(h["montant"]) for h in sur_fonds if h["beneficiaire"] == b and h["date_paiement"]) for b in ("GESTIONNAIRE", "COURTIER")}
    du_fonds = {b: sum(int(h["montant"]) for h in sur_fonds if h["beneficiaire"] == b) - preleve[b] for b in ("GESTIONNAIRE", "COURTIER")}
    solde = verse - depenses - preleve["GESTIONNAIRE"] - preleve["COURTIER"]
    # Seuil d'alerte et montant d'un appel en francs (règle du 2026-12-09), ceux de l'entreprise s'ils lui sont propres (2026-12-14)
    seuil, montant_appel = montants_fonds(complet, entite)
    # Appel conseillé : appels du montant fixé quand le solde, augmenté de ce que les appels déjà émis doivent encore apporter, est sous le seuil
    en_attente = sum(max(0, int(a["montant"]) - int(a["verse"])) for a in appels)
    proposition = appel_conseille(solde, en_attente, seuil, montant_appel)
    # Régularisation des honoraires sur les familles couvertes pendant l'exercice (effectif du gestionnaire)
    couvertes, situation_couvertes = _familles_couvertes(cursor, convention["idconvention"], liens, exercice)
    regularisation = None
    if couvertes is not None:
        regularisation = {**regularisation_honoraires(exercice["colleges"], exercice["taux_honoraires"], exercice["taux_commission"], couvertes, honoraires),
                          "Situation": situation_couvertes["situation"]}
    mois_restants = len([m for m in mois if m > (avec[-1] if avec else dt.date(jour.year, jour.month, 1))])
    cumul, serie = 0, []
    for m in mois:
        d = par_mois.get(m)
        cumul += d["Depenses"] if d else 0
        serie.append({"Mois": m.isoformat(), "Libelle": libelle_mois(m), "LibelleCourt": libelle_mois(m, court=True), "Depenses": d["Depenses"] if d else None,
                      "Actes": d["Actes"] if d else None, "Cumul": cumul if (d or (avec and m <= avec[-1])) else None,
                      "Prorata": round((b_reel or b_conv)["Enveloppe"] * (mois.index(m) + 1) / len(mois))})
    echeance = exercice["date_echeance"]
    preavis = dt.date(echeance.year, echeance.month, 1) - dt.timedelta(days=1)
    for _ in range(max(0, int(convention.get("preavis_mois") or 0) - 1)):
        preavis = dt.date(preavis.year, preavis.month, 1) - dt.timedelta(days=1)
    jours_exercice = (exercice["date_echeance"] - exercice["date_effet"]).days + 1
    resultat = {
        "Entite": entite, "Entites": entites, "EntitesSeparables": separables, "DernierMois": avec[-1] if avec else None,
        "Appele": sum(int(a["montant"]) for a in appels),
        "Historique": historique_fonds(mois, par_mois, appels, versements, sur_fonds, jour),
        "Exercice": {**{k: exercice[k] for k in ("idexercice", "rang", "date_effet", "date_echeance", "taux_honoraires", "taux_commission")},
                     **dict(zip(("seuil_alerte_montant", "montant_appel"), montants_fonds(complet)))},
        "JoursExercice": jours_exercice,
        "Colleges": [{"Code": c["code"], "Libelle": c["libelle"], "Entite": entite_de(c, convention["souscripteur"]), "Categorie": c["categorie"],
                      "Cotisation": int(c["cotisation"]), "Familles": c["familles"],
                      "FamillesApresMouvements": familles_apres.get(c["code"], 0),
                      "FamillesReelles": familles.get(c["code"], 0) if familles is not None else None,
                      "Budget": int(c["cotisation"]) * c["familles"],
                      "BudgetReel": int(c["cotisation"]) * familles.get(c["code"], 0) if familles is not None else None} for c in exercice["colleges"]],
        "FamillesNonRattachees": familles.get("", 0) if familles and not entite else 0,
        "SituationEffectif": situation["situation"] if situation else None,
        # Budget : convention après incorporations et retraits ; BudgetInitial : familles de la convention seules
        "Budget": b_conv, "BudgetInitial": exercice["budget"], "BudgetReel": b_reel,
        "Mouvements": [{
            "IdMouvement": m["idmouvement"], "Numero": m["numero"], "Nature": m["nature"], "Libelle": NATURES_MOUVEMENT[m["nature"]],
            "CodeCollege": m["code_college"],
            "College": next((c["libelle"] for c in exercice["colleges"] if c["code"] == m["code_college"]), m["code_college"]),
            "DateEffet": m["date_effet"], "Familles": m["familles"], "Personnes": m["personnes"], "Adherents": m["adherents"],
            "Cotisation": m["cotisation"], "Prorata": m["prorata"], "Fraction": m["fraction"], "Montant": m["montant"], "Motif": m["motif"],
            "Operateur": m["operateur"], "DateSaisie": m["date_saisie"], "Annule": m["annule"], "MotifAnnulation": m["motif_annulation"],
            "DateAnnulation": m["date_annulation"],
        } for m in mouvements],
        "Mensuel": serie, "Depenses": depenses, "MoisAvecDonnees": len(avec), "Rythme": rythme,
        "Projection": rythme * len(mois) if rythme else None, "TauxEnveloppe": depenses / b_conv["Enveloppe"] if b_conv["Enveloppe"] else None,
        "TauxEnveloppeReel": depenses / b_reel["Enveloppe"] if b_reel and b_reel["Enveloppe"] else None,
        "Versements": verse, "HonorairesRegles": regle, "HonorairesEmis": emis, "HonorairesPreleves": preleve, "Solde": solde, "Seuil": seuil,
        "MontantAppel": montant_appel, "AppelSaisi": montant_appel == 0, "MontantsEntites": montants_par_entite(complet, entites),
        "Regularisation": regularisation, "Alerte": solde < seuil or solde <= 0 < depenses,
        "AppelConseille": proposition, "EnAttente": en_attente, "MoisRestants": mois_restants,
        "BesoinEcheance": max(0, int((rythme or 0) * mois_restants + du_fonds["GESTIONNAIRE"] + du_fonds["COURTIER"] - solde)) if rythme else None,
        "Echeance": echeance, "Preavis": preavis, "JoursAvantEcheance": (echeance - jour).days, "JoursAvantPreavis": (preavis - jour).days,
        "Appels": [{**a, "reste": int(a["montant"]) - int(a["verse"])} for a in appels], "ListeVersements": versements, "Honoraires": honoraires,
        "AppelsAnnules": annules["Appels"], "VersementsAnnules": annules["Versements"],
        # Écarts suivis : appelé et pas encore versé, versé sans appel, provision reçue face aux dépenses ; part des fonds reçus consommée
        "Ecarts": {"AppeleNonVerse": en_attente, "VerseHorsAppel": sum(int(v["montant"]) for v in versements if not v["idappel"]),
                   "VerseMoinsDepense": verse - depenses, "AppeleMoinsDepense": sum(int(a["montant"]) for a in appels) - depenses},
        "TauxConsommationFonds": depenses / verse if verse else None,
    }
    resultat["Alertes"] = alertes_fonds(resultat, jour, entite)
    if separables and not entite and detail:
        # Fonds de chaque entité, comme les feuilles du relevé de compte d'OREOLE ; lignes sans entité (enregistrées avant la migration
        # 0248) à affecter, sinon comptées seulement pour l'ensemble. Alertes de l'ensemble : celles de chaque entité, plus précises
        resultat["ParEntite"] = [resume_entite(situation_fonds(cursor, convention, complet, liens, jour, e, arrete)) for e in entites]
        resultat["Alertes"] = [x for e in resultat["ParEntite"] for x in e["Alertes"]]
        # Seuil, alerte et appel conseillé de l'ensemble : ceux des entités, chacune suivie sur sa propre provision
        resultat.update({"Seuil": sum(e["Seuil"] for e in resultat["ParEntite"]), "MontantAppel": sum(e["MontantAppel"] for e in resultat["ParEntite"]),
                         "Alerte": any(e["Alerte"] for e in resultat["ParEntite"]), "AppelSaisi": all(e["AppelSaisi"] for e in resultat["ParEntite"]),
                         "AppelConseille": sum(e["AppelConseille"] for e in resultat["ParEntite"])})
        resultat["DepensesNonRattachees"] = depenses - sum(x["Depenses"] for x in resultat["ParEntite"])
        connues = {normaliser(e) for e in entites}
        resultat["SansEntite"] = {"Appels": sum(1 for a in appels if normaliser(a["entite"]) not in connues),
                                  "Versements": sum(1 for v in versements if normaliser(v["entite"]) not in connues),
                                  "Honoraires": sum(1 for h in honoraires if normaliser(h["entite"]) not in connues)}
    return resultat


def resume_entite(s):
    """Ligne du tableau des entités : budget, consommation, appels, versements, provision disponible et appel conseillé de l'entité."""
    return {"Entite": s["Entite"], "Budget": s["Budget"], "BudgetReel": s["BudgetReel"], "Familles": sum(c["Familles"] for c in s["Colleges"]),
            "FamillesApresMouvements": sum(c["FamillesApresMouvements"] for c in s["Colleges"]),
            "FamillesReelles": sum(c["FamillesReelles"] or 0 for c in s["Colleges"]) if s["BudgetReel"] else None,
            **{k: s[k] for k in ("Depenses", "MoisAvecDonnees", "DernierMois", "Rythme", "Projection", "TauxEnveloppe", "TauxEnveloppeReel", "Appele",
                                 "Versements", "HonorairesRegles", "HonorairesEmis", "HonorairesPreleves", "Solde", "Seuil", "MontantAppel", "AppelSaisi",
                                 "Alerte", "AppelConseille", "EnAttente", "BesoinEcheance", "Ecarts", "TauxConsommationFonds", "Alertes", "Regularisation")},
            "NombreAppels": len(s["Appels"])}


CONDITIONS = ("gestionnaire", "nature_risque", "taux_soins", "taux_hospitalisation", "territoire", "composition_famille", "enfants_max", "age_adulte",
              "age_enfant", "age_etudiant", "preavis_mois", "delai_remboursement_mois", "delai_contestation_jours")
CONDITIONS_EXERCICE = ("taux_honoraires", "taux_commission", "mois_provision", "seuil_alerte_mois")
MONTANTS_FONDS = ("seuil_alerte_montant", "montant_appel")


def modeles_proposes(cursor):
    """Valeurs d'une nouvelle convention (demande du 2026-11-10 : « il y a des valeurs qui n'ont pas besoin d'être saisies ») : conditions de la
    dernière convention enregistrée (gestionnaire, couverture, règles de la famille, préavis et délais ; honoraires, commission et fonds de son
    dernier exercice ; plafond et barème de son dernier collège de chaque catégorie), à défaut celles de la convention RAFAS EXAT."""
    m = modeles()
    m["Source"] = None
    if not _tables_presentes(cursor):
        return m
    derniere = _une(cursor, f"""SELECT idconvention, souscripteur, {', '.join(CONDITIONS)} FROM lephare_rafas_convention
                                ORDER BY date_creation DESC, idconvention DESC LIMIT 1""")
    if not derniere:
        return m
    m["Source"] = derniere["souscripteur"]
    m["Convention"] = {**m["Convention"], **{k: derniere[k] for k in CONDITIONS if derniere[k] not in (None, "")}}
    conditions = CONDITIONS_EXERCICE + (MONTANTS_FONDS if colonnes_montants_fonds(cursor) else ())
    exercice = _une(cursor, f"SELECT idexercice, {', '.join(conditions)} FROM lephare_rafas_exercice WHERE idconvention = %s ORDER BY date_effet DESC LIMIT 1",
                    [derniere["idconvention"]])
    if exercice:
        m["Exercice"] = {**m["Exercice"], **{k: exercice[k] for k in conditions if exercice[k] is not None}}
        for c in _lignes(cursor, "SELECT categorie, plafond_famille, bareme FROM lephare_rafas_college WHERE idexercice = %s ORDER BY ordre DESC", [exercice["idexercice"]]):
            bareme = c["bareme"] if isinstance(c["bareme"], list) else json.loads(c["bareme"] or "[]")
            if c["categorie"] in m["Colleges"] and bareme:
                m["Colleges"][c["categorie"]] = {**m["Colleges"][c["categorie"]], "plafond_famille": c["plafond_famille"], "bareme": bareme}
    return m


def liste_conventions():
    with connection.cursor() as cursor:
        if not _tables_presentes(cursor):
            raise ErreurRafas("Les tables RAFAS n'existent pas encore : appliquez la migration production 0218 (python manage.py migrate production).")
        conventions = _lignes(cursor, "SELECT * FROM lephare_rafas_convention ORDER BY statut, souscripteur")
        resultat = []
        jour = dt.date.today()
        proposes = modeles_proposes(cursor)
        for c in conventions:
            exercices = _exercices(cursor, c["idconvention"])
            e = exercice_du_jour(exercices, jour)
            ligne = {"Convention": c, "Exercices": len(exercices), "Exercice": None, "Fonds": None}
            if e:
                fonds = situation_fonds(cursor, c, e, jour=jour)
                ligne["Exercice"] = {k: e[k] for k in ("idexercice", "rang", "date_effet", "date_echeance")}
                ligne["Fonds"] = {k: fonds[k] for k in ("Budget", "BudgetReel", "Depenses", "TauxEnveloppe", "TauxEnveloppeReel", "Solde", "Alerte",
                                                        "AppelConseille", "Versements", "Echeance", "Preavis", "JoursAvantEcheance", "JoursAvantPreavis",
                                                        "SituationEffectif", "MoisAvecDonnees", "Rythme", "Projection")}
                ligne["Fonds"]["Familles"] = sum(x["Familles"] for x in fonds["Colleges"])
                ligne["Fonds"]["FamillesReelles"] = sum(x["FamillesReelles"] or 0 for x in fonds["Colleges"]) if fonds["BudgetReel"] else None
                ligne["Fonds"]["CommissionEmise"] = fonds["HonorairesEmis"]["COURTIER"]
            ligne["Beneficiaires"] = (_une(cursor, """SELECT COUNT(*) AS n FROM lephare_rafas_beneficiaire WHERE idimport = (
                SELECT idimport FROM lephare_rafas_import WHERE idconvention = %s AND nature = 'EFFECTIF' AND situation IS NOT NULL
                ORDER BY situation DESC LIMIT 1)""", [c["idconvention"]]) or {}).get("n")
            resultat.append(ligne)
    return _json({"Conventions": resultat, "Modeles": proposes})


def lire_convention(idconvention):
    with connection.cursor() as cursor:
        c = _une(cursor, "SELECT * FROM lephare_rafas_convention WHERE idconvention = %s", [idconvention])
        if not c:
            raise ErreurRafas("Convention RAFAS introuvable.")
        exercices = _exercices(cursor, idconvention)
        liens = _liens(cursor, idconvention)
        imports = _lignes(cursor, """SELECT idimport, nature, fichier, feuille, lignes, situation, mois_du, mois_au, montant, details, operateur, date_import
                                     FROM lephare_rafas_import WHERE idconvention = %s ORDER BY date_import DESC, idimport DESC""", [idconvention])
        mois = [l["mois"] for l in _lignes(cursor, "SELECT DISTINCT mois FROM lephare_rafas_prestation WHERE idconvention = %s ORDER BY mois", [idconvention])]
        client = None
        if c["idclient"]:
            client = _une(cursor, "SELECT idclient, TRIM(CONCAT_WS(' ', nom, prenoms)) AS nom FROM stdclient WHERE idclient = %s", [c["idclient"]])
        for x in exercices:
            x["MontantsEntites"] = montants_par_entite(x, liste_entites(x["colleges"], c["souscripteur"]))
        e = exercice_du_jour(exercices, dt.date.today())
        fonds = situation_fonds(cursor, c, e, liens) if e else None
        proposes = modeles_proposes(cursor)
    # détails des imports : jsonb rendu en texte par le curseur ; les listes lourdes (doublons, lignes à corriger, répartition) restent
    # dans la base, l'écran n'en garde que le nombre (la liste d'OREOLE se reconnaît à details.Source)
    for i in imports:
        d = i["details"] if isinstance(i["details"], dict) else json.loads(i["details"] or "{}")
        i["details"] = {k: (len(v) if k in ("Doublons", "Anomalies") and isinstance(v, list) else v) for k, v in d.items() if k != "Repartition"}
    effectifs = [i for i in imports if i["nature"] == "EFFECTIF"]
    return _json({"Convention": c, "Client": client, "Exercices": exercices, "ExerciceCourant": e["idexercice"] if e else None,
                  "Liens": list(liens.values()), "Imports": imports, "MoisDisponibles": mois,
                  "Situations": sorted(({"IdImport": i["idimport"], "Situation": i["situation"], "Lignes": i["lignes"], "Feuille": i["feuille"],
                                         "Source": i["details"].get("Source") or ""} for i in effectifs if i["situation"]),
                                       key=lambda x: (x["Situation"], x["Source"] == SOURCE_LISTE)),
                  "Fonds": fonds, "Modeles": proposes})


# ------------------------------------------------------------------ écritures : convention, exercices, collèges
def _valeurs(donnees, champs, longueurs=None):
    v = {}
    for nom, type_ in champs.items():
        if nom not in donnees:
            continue
        x = donnees[nom]
        if type_ is str:
            v[nom] = str(x or "").strip()[:(longueurs or {}).get(nom, 10000)]
        elif type_ is int:
            v[nom] = _entier(x, nom, mini=0) if x not in (None, "") else None
        elif type_ is Decimal:
            v[nom] = _decimal(x, nom, Decimal(0), Decimal(100) if nom.startswith("taux") else Decimal(1000))
        elif type_ is dt.date:
            v[nom] = _date(x) if x else None
    return v


def _valider_colleges(colleges):
    if not colleges:
        raise ErreurRafas("Ajoutez au moins un collège avec sa cotisation par famille.")
    libelles = set()
    propres = []
    for i, c in enumerate(colleges, start=1):
        libelle = str(c.get("libelle") or "").strip()[:150]
        if not libelle:
            raise ErreurRafas(f"Collège {i} : libellé obligatoire.")
        if normaliser(libelle) in libelles:
            raise ErreurRafas(f"Collège « {libelle} » en double.")
        libelles.add(normaliser(libelle))
        categorie = c.get("categorie") if c.get("categorie") in PLAFONDS_FAMILLE else categorie_depuis_college(libelle)
        bareme = c.get("bareme") if isinstance(c.get("bareme"), list) else []
        propres.append({"code": str(c.get("code") or "").strip()[:40], "libelle": libelle, "categorie": categorie,
                        "cotisation": _entier(c.get("cotisation") or 0, f"Cotisation du collège {libelle}"),
                        "familles": _entier(c.get("familles") or 0, f"Familles du collège {libelle}"),
                        "plafond_famille": _entier(c.get("plafond_famille"), f"Plafond du collège {libelle}") if c.get("plafond_famille") not in (None, "") else None,
                        "bareme": [_ligne_bareme(l) for l in bareme][:60], "ordre": i})
    return propres


def _ligne_bareme(l):
    def nombre(x):
        try:
            return float(x) if x not in (None, "") else None
        except (TypeError, ValueError):
            return None
    return {"Rubrique": str(l.get("Rubrique") or "")[:80], "Prestation": str(l.get("Prestation") or "")[:200], "Taux": nombre(l.get("Taux")),
            "Plafond": nombre(l.get("Plafond")), "Observation": str(l.get("Observation") or "")[:200], "Garanti": bool(l.get("Garanti", True)),
            "Accord": bool(l.get("Accord", False)), "Controle": str(l.get("Controle") or "")[:30]}


def _enregistrer_colleges(cursor, idexercice, colleges, codes_convention):
    existants = {l["code"]: l["idcollege"] for l in _lignes(cursor, "SELECT code, idcollege FROM lephare_rafas_college WHERE idexercice = %s", [idexercice])}
    gardes = set()
    # code stable : celui du collège de même libellé dans la convention, sinon un nouveau code unique
    deja = dict(codes_convention)
    for c in colleges:
        code = c["code"] if c["code"] in existants or c["code"] in deja.values() else deja.get(normaliser(c["libelle"])) or code_college(c["libelle"], set(deja.values()) | gardes)
        deja[normaliser(c["libelle"])] = code
        gardes.add(code)
        valeurs = [c["libelle"], c["categorie"], c["cotisation"], c["familles"], c["plafond_famille"], json.dumps(c["bareme"], ensure_ascii=False), c["ordre"]]
        if code in existants:
            cursor.execute("""UPDATE lephare_rafas_college SET libelle = %s, categorie = %s, cotisation = %s, familles = %s, plafond_famille = %s,
                              bareme = %s::jsonb, ordre = %s WHERE idcollege = %s""", valeurs + [existants[code]])
        else:
            cursor.execute("""INSERT INTO lephare_rafas_college (libelle, categorie, cotisation, familles, plafond_famille, bareme, ordre, idexercice, code)
                              VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s)""", valeurs + [idexercice, code])
    retires = [i for code, i in existants.items() if code not in gardes]
    if retires:
        cursor.execute("DELETE FROM lephare_rafas_college WHERE idcollege = ANY(%s)", [retires])


def _codes_convention(cursor, idconvention):
    return {normaliser(l["libelle"]): l["code"] for l in _lignes(cursor, """SELECT c.libelle, c.code FROM lephare_rafas_college c
        JOIN lephare_rafas_exercice e ON e.idexercice = c.idexercice WHERE e.idconvention = %s ORDER BY e.date_effet""", [idconvention])}


def _verifier_periode(cursor, idconvention, debut, fin, idexercice=None):
    if not debut or not fin or fin <= debut:
        raise ErreurRafas("Période : la date d'échéance doit suivre la date d'effet.")
    if (fin - debut).days > 731:
        raise ErreurRafas("Période de plus de deux ans : vérifiez les dates.")
    chevauche = _une(cursor, """SELECT date_effet, date_echeance FROM lephare_rafas_exercice WHERE idconvention = %s AND idexercice <> %s
                                AND date_effet <= %s AND date_echeance >= %s""", [idconvention, idexercice or 0, fin, debut])
    if chevauche:
        raise ErreurRafas(f"Cette période chevauche l'exercice du {chevauche['date_effet']:%d/%m/%Y} au {chevauche['date_echeance']:%d/%m/%Y}.")


def _ecrire_exercice(cursor, idconvention, donnees, idexercice=None):
    v = _valeurs(donnees, CHAMPS_EXERCICE)
    colleges = _valider_colleges(donnees.get("colleges") or [])
    # Seuil d'alerte et montant d'un appel (migration 0250) : écrits avec l'exercice quand les colonnes existent ; avant, seules les valeurs
    # par défaut (celles que l'écran affiche alors) passent
    montants = MONTANTS_FONDS if colonnes_montants_fonds(cursor) else ()
    if not montants and any(v.get(k) not in (None, defauts_exercice()[k]) for k in MONTANTS_FONDS):
        raise ErreurRafas("Le seuil d'alerte et l'appel de fonds en francs demandent la migration production 0250 (python manage.py migrate production).")
    # Seuil et appel propres à une entreprise du groupe (migration 0255) ; avant elle, seules les valeurs par défaut passent
    par_entite = lire_montants_entites(donnees.get("montants_entites")) if donnees.get("montants_entites") is not None else None
    if par_entite is not None and not colonne_montants_entites(cursor):
        sans = {k: x for k, x in v.items() if k in MONTANTS_FONDS and x is not None}
        if any((x["seuil"], x["appel"]) != montants_fonds(sans, k) for k, x in par_entite.items()):
            raise ErreurRafas("Un seuil d'alerte propre à une entreprise demande la migration production 0255 (python manage.py migrate production).")
        par_entite = None
    if idexercice:
        actuel = _une(cursor, "SELECT * FROM lephare_rafas_exercice WHERE idexercice = %s AND idconvention = %s", [idexercice, idconvention])
        if not actuel:
            raise ErreurRafas("Exercice introuvable.")
        actuel.update({k: x for k, x in v.items() if x is not None or k in ("date_signature", "observations")})
        _verifier_periode(cursor, idconvention, actuel["date_effet"], actuel["date_echeance"], idexercice)
        cursor.execute(f"""UPDATE lephare_rafas_exercice SET rang = %s, date_effet = %s, date_echeance = %s, taux_honoraires = %s, taux_commission = %s,
                           mois_provision = %s, seuil_alerte_mois = %s, date_signature = %s, observations = %s{''.join(f', {k} = %s' for k in montants)}
                           WHERE idexercice = %s""",
                       [actuel["rang"], actuel["date_effet"], actuel["date_echeance"], actuel["taux_honoraires"], actuel["taux_commission"],
                        actuel["mois_provision"], actuel["seuil_alerte_mois"], actuel["date_signature"], actuel["observations"] or "",
                        *[actuel[k] for k in montants], idexercice])
        if par_entite is not None:
            cursor.execute("UPDATE lephare_rafas_exercice SET montants_entites = %s::jsonb WHERE idexercice = %s", [json.dumps(par_entite), idexercice])
    else:
        complet = {**defauts_exercice(), **{k: x for k, x in v.items() if x is not None}}
        _verifier_periode(cursor, idconvention, complet.get("date_effet"), complet.get("date_echeance"))
        if complet.get("rang") is None:
            complet["rang"] = (_une(cursor, "SELECT COALESCE(MAX(rang) + 1, 0) AS r FROM lephare_rafas_exercice WHERE idconvention = %s", [idconvention]) or {}).get("r", 0)
        cursor.execute(f"""INSERT INTO lephare_rafas_exercice (idconvention, rang, date_effet, date_echeance, taux_honoraires, taux_commission,
                           mois_provision, seuil_alerte_mois, date_signature, observations{''.join(f', {k}' for k in montants)})
                           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s{', %s' * len(montants)}) RETURNING idexercice""",
                       [idconvention, complet["rang"], complet["date_effet"], complet["date_echeance"], complet["taux_honoraires"], complet["taux_commission"],
                        complet["mois_provision"], complet["seuil_alerte_mois"], complet.get("date_signature"), complet.get("observations") or "",
                        *[complet[k] for k in montants]])
        idexercice = cursor.fetchone()[0]
        if par_entite is not None:
            cursor.execute("UPDATE lephare_rafas_exercice SET montants_entites = %s::jsonb WHERE idexercice = %s", [json.dumps(par_entite), idexercice])
    _enregistrer_colleges(cursor, idexercice, colleges, _codes_convention(cursor, idconvention))
    return idexercice


def enregistrer_convention(donnees, user, idconvention=None):
    v = _valeurs(donnees.get("Convention") or {}, CHAMPS_CONVENTION, LONGUEURS_CONVENTION)
    if "statut" in v and v["statut"] not in ("EN_VIGUEUR", "RESILIEE"):
        raise ErreurRafas("Statut inconnu.")
    if v.get("code_garant") is not None:
        v["code_garant"] = v["code_garant"].upper()
    premiers = []
    with transaction.atomic(), connection.cursor() as cursor:
        if idconvention:
            if not _une(cursor, "SELECT 1 AS x FROM lephare_rafas_convention WHERE idconvention = %s", [idconvention]):
                raise ErreurRafas("Convention RAFAS introuvable.")
            if "souscripteur" in v and not v["souscripteur"]:
                raise ErreurRafas("Souscripteur obligatoire.")
            if v:
                cursor.execute(f"UPDATE lephare_rafas_convention SET {', '.join(f'{k} = %s' for k in v)}, date_modification = now() WHERE idconvention = %s",
                               [*v.values(), idconvention])
        else:
            complet = {**defauts_convention(), **{k: x for k, x in v.items() if x not in (None, "") or k in ("observations",)}}
            if not complet.get("souscripteur"):
                raise ErreurRafas("Souscripteur obligatoire.")
            if not donnees.get("Exercice"):
                raise ErreurRafas("Période et collèges de la convention obligatoires.")
            colonnes = list(complet) + ["idoperateur"]
            cursor.execute(f"INSERT INTO lephare_rafas_convention ({', '.join(colonnes)}) VALUES ({', '.join(['%s'] * len(colonnes))}) RETURNING idconvention",
                           [*complet.values(), getattr(user, "id", None)])
            idconvention = cursor.fetchone()[0]
            idexercice = _ecrire_exercice(cursor, idconvention, donnees["Exercice"])
            _liens_proposes(cursor, idconvention, donnees.get("Liens") or [])
            premiers = _premiers_versements(cursor, idexercice, donnees.get("Versements") or [], user)
    r = lire_convention(idconvention)
    if premiers:
        # Versements créés, par entité : l'image du chèque s'y rattache après l'enregistrement (images_cheques, origine rafas)
        r["PremiersVersements"] = premiers
    return r


def _premiers_versements(cursor, idexercice, versements, user):
    """Premier versement du souscripteur, saisi avec la convention (demande du 2026-12-10 : « à la création de la convention il y a un premier
    montant qui est versé ») : un par entité du groupe au plus ; honoraires de gestion prélevés dessus si demandé (_prelever_frais)."""
    lignes = [v for v in versements if isinstance(v, dict) and str(v.get("montant") or "").strip() not in ("", "0")]
    crees = []  # versements créés : [{"Entite", "IdVersement"}]
    if not lignes:
        return crees
    e = _exercice_de(cursor, idexercice)
    vues = set()
    for v in lignes:
        montant, jour, mode, reference = _lire_versement(v)
        entite = _entite_saisie(cursor, e, v.get("entite"), "du premier versement") if colonnes_entite(cursor) else ""
        if normaliser(entite) in vues:
            raise ErreurRafas(f"Un seul premier versement par entité : {entite or e['souscripteur']}.")
        vues.add(normaliser(entite))
        idversement, _entite = _inserer_versement(cursor, e, None, entite, montant, jour, mode, reference, v, user)
        crees.append({"Entite": str(v.get("entite") or ""), "IdVersement": idversement})
        if _oui(v.get("prelever_frais")):
            _prelever_frais(cursor, e, entite, jour, idversement, user)
    return crees


def _oui(v):
    return str(v).strip().lower() in ("true", "1", "oui", "on")


def frais_convention(cursor, e, entite=None):
    """Honoraires de gestion dus selon la convention sur l'exercice e (ligne de _exercice_de) pour une entité du groupe (None : toute la
    convention) : cotisations de ses collèges après incorporations et retraits, honoraires du gestionnaire et commission de courtage à leur
    taux (budget_ajuste). Renvoie (budget, exercice complet avec ses collèges)."""
    ex = next(x for x in _exercices(cursor, e["idconvention"]) if x["idexercice"] == e["idexercice"])
    colleges = ex["colleges"]
    if entite and len(liste_entites(colleges, e["souscripteur"])) > 1:
        colleges = [c for c in colleges if normaliser(entite_de(c, e["souscripteur"])) == normaliser(entite)]
    codes = {c["code"] for c in colleges}
    partiel = {**ex, "colleges": colleges, "budget": budget(colleges, ex["taux_honoraires"], ex["taux_commission"])}
    return budget_ajuste(partiel, [m for m in _mouvements(cursor, ex["idexercice"]) if m["code_college"] in codes]) or partiel["budget"], ex


def _prelever_frais(cursor, e, entite, jour, idversement, user):
    """Honoraires de gestion prélevés sur un versement (demande du 2026-12-10 : « un premier montant est versé, sur lequel s'appliquent les
    frais de prestation du gestionnaire et d'OREOLE ; après ces frais, le fichier des sinistres débite les fonds restants »). La convention
    les définit (« par honoraires de gestion, il faut entendre le coût des prestations du gestionnaire et la commission du courtier, basés sur
    la cotisation par famille ») : honoraires du gestionnaire au taux de l'exercice (8,5 %) et commission de courtage (6,5 %) sur les
    cotisations de l'entité (frais_convention). Une facture par bénéficiaire pour toute la période, émise et réglée sur la provision le jour du
    versement (mode PRELEVEMENT, référence VRS-<versement>) : la provision disponible = versement - honoraires, puis les sinistres la débitent.
    Une part déjà facturée pour l'entité sur l'exercice ne l'est pas deux fois ; un taux nul ne facture rien. Renvoie les factures créées."""
    b, ex = frais_convention(cursor, e, entite)
    avec, sur = colonnes_entite(cursor), colonnes_annulation(cursor)
    deja = _lignes(cursor, f"SELECT beneficiaire{', entite' if avec else ''} FROM lephare_rafas_honoraire WHERE idexercice = %s", [e["idexercice"]])
    crees = []
    for beneficiaire, taux, montant in (("GESTIONNAIRE", ex["taux_honoraires"], b["Honoraires"]), ("COURTIER", ex["taux_commission"], b["Commission"])):
        if montant <= 0 or any(h["beneficiaire"] == beneficiaire and (not avec or normaliser(h["entite"]) == normaliser(entite)) for h in deja):
            continue
        numero = _numero(cursor, "lephare_rafas_honoraire", PREFIXES[beneficiaire], jour.year)
        valeurs = {"idexercice": e["idexercice"], "beneficiaire": beneficiaire, "numero": numero, "periode_du": ex["date_effet"],
                   "periode_au": ex["date_echeance"], "base": b["Cotisations"], "taux": taux, "montant": montant, "date_emission": jour,
                   "observations": f"Prélevé sur le versement du {jour:%d/%m/%Y}", "idoperateur": getattr(user, "id", None),
                   "date_paiement": jour, "mode": MODE_PRELEVEMENT, "reference": f"VRS-{idversement}"}
        if avec:
            valeurs["entite"] = entite
        if sur:
            valeurs["sur_fonds"] = True
        cursor.execute(f"INSERT INTO lephare_rafas_honoraire ({', '.join(valeurs)}) VALUES ({', '.join(['%s'] * len(valeurs))})", list(valeurs.values()))
        crees.append({"Beneficiaire": beneficiaire, "Numero": numero, "Montant": montant, "Entite": entite})
    return crees


def _rendre_prelevements(cursor, idversement):
    """Versement annulé ou supprimé : les honoraires prélevés dessus ne sont plus réglés (ils restent dus, à régler à nouveau)."""
    cursor.execute("UPDATE lephare_rafas_honoraire SET date_paiement = NULL, mode = '', reference = '' WHERE mode = %s AND reference = %s",
                   [MODE_PRELEVEMENT, f"VRS-{idversement}"])


def _liens_proposes(cursor, idconvention, liens):
    """Collèges du gestionnaire rattachés dès la création (proposition d'après le fichier) : collège désigné par son libellé dans la convention."""
    codes = _codes_convention(cursor, idconvention)
    for l in liens:
        code = _entier(l.get("code_college"), "Code du collège du gestionnaire", mini=None)
        if code is None:
            continue
        cursor.execute("""INSERT INTO lephare_rafas_college_gestionnaire (idconvention, code_college, libelle, police, idpolice, college, categorie, zone)
                          VALUES (%s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING""",
                       [idconvention, code, str(l.get("libelle") or "")[:150], str(l.get("police") or "")[:150], _entier(l.get("idpolice"), "Police", mini=None),
                        codes.get(normaliser(l.get("college_libelle")), ""), l.get("categorie") if l.get("categorie") in PLAFONDS_FAMILLE else "",
                        str(l.get("zone") or "").strip().upper()[:60]])


def enregistrer_exercice(idconvention, donnees, idexercice=None):
    with transaction.atomic(), connection.cursor() as cursor:
        if not _une(cursor, "SELECT 1 AS x FROM lephare_rafas_convention WHERE idconvention = %s", [idconvention]):
            raise ErreurRafas("Convention RAFAS introuvable.")
        _ecrire_exercice(cursor, idconvention, donnees, idexercice)
    return lire_convention(idconvention)


def renouveler(idconvention, donnees):
    """Avenant de renouvellement : nouvel exercice de 12 mois à la suite du dernier, mêmes collèges, cotisations et barèmes ; familles de la
    convention reprises, ou celles de l'effectif le plus récent si demandé (donnees.familles = 'effectif')."""
    with transaction.atomic(), connection.cursor() as cursor:
        exercices = _exercices(cursor, idconvention)
        if not exercices:
            raise ErreurRafas("Aucun exercice à renouveler.")
        dernier = exercices[-1]
        effet = dernier["date_echeance"] + dt.timedelta(days=1)
        try:
            echeance = effet.replace(year=effet.year + 1) - dt.timedelta(days=1)
        except ValueError:
            echeance = dt.date(effet.year + 1, 2, 28)
        familles = None
        if donnees.get("familles") == "effectif":
            familles, _situation_eff = _familles_reelles(cursor, idconvention, _liens(cursor, idconvention))
        colleges = [{**{k: c[k] for k in ("code", "libelle", "categorie", "cotisation", "plafond_famille", "bareme")},
                     "familles": familles.get(c["code"], 0) if familles is not None else c["familles"]} for c in dernier["colleges"]]
        _ecrire_exercice(cursor, idconvention, {
            "rang": dernier["rang"] + 1, "date_effet": effet, "date_echeance": echeance, "taux_honoraires": dernier["taux_honoraires"],
            "taux_commission": dernier["taux_commission"], "mois_provision": dernier["mois_provision"], "seuil_alerte_mois": dernier["seuil_alerte_mois"],
            **{k: dernier[k] for k in MONTANTS_FONDS if dernier.get(k) is not None}, "colleges": colleges,
            **({"montants_entites": dernier["montants_entites"]} if dernier.get("montants_entites") else {})})
    return lire_convention(idconvention)


def supprimer_exercice(idconvention, idexercice):
    with transaction.atomic(), connection.cursor() as cursor:
        lie = _une(cursor, """SELECT (SELECT COUNT(*) FROM lephare_rafas_appel WHERE idexercice = %(e)s) + (SELECT COUNT(*) FROM lephare_rafas_versement WHERE idexercice = %(e)s)
                              + (SELECT COUNT(*) FROM lephare_rafas_honoraire WHERE idexercice = %(e)s) AS n""", {"e": idexercice})
        if lie and lie["n"]:
            raise ErreurRafas("Cet exercice porte des appels de fonds, des versements ou des honoraires : supprimez-les d'abord.")
        if (_une(cursor, "SELECT COUNT(*) AS n FROM lephare_rafas_exercice WHERE idconvention = %s", [idconvention]) or {}).get("n", 0) <= 1:
            raise ErreurRafas("Une convention garde au moins un exercice.")
        cursor.execute("DELETE FROM lephare_rafas_exercice WHERE idexercice = %s AND idconvention = %s", [idexercice, idconvention])
    return lire_convention(idconvention)


def enregistrer_liens(idconvention, lignes):
    with transaction.atomic(), connection.cursor() as cursor:
        codes = {c["code"] for c in _colleges_convention(_exercices(cursor, idconvention))}
        for l in lignes or []:
            code = _entier(l.get("code_college"), "Code du collège", mini=None)
            if code is None:
                continue
            college = str(l.get("college") or "")
            if college and college not in codes:
                raise ErreurRafas("Collège de la convention inconnu.")
            cursor.execute("""UPDATE lephare_rafas_college_gestionnaire SET college = %s, zone = %s, categorie = %s
                              WHERE idconvention = %s AND code_college = %s""",
                           [college, str(l.get("zone") or "").strip().upper()[:60], l.get("categorie") if l.get("categorie") in PLAFONDS_FAMILLE else "",
                            idconvention, code])
    return lire_convention(idconvention)


# ------------------------------------------------------------------ import des fichiers du gestionnaire
def _propositions_liens(colleges, liens, lignes):
    """Collèges du gestionnaire rencontrés dans le fichier et pas encore rattachés : collège de la convention, catégorie et zone proposés
    (zone de la colonne « Zone Concentration » du fichier quand elle existe)."""
    zones = defaultdict(Counter)
    vus = {}
    for x in lignes:
        code = x.get("code_college")
        if code is None:
            continue
        vus.setdefault(code, x)
        if x.get("zone"):
            zones[code][normaliser(x["zone"])] += 1
    nouveaux, lues = [], categories_par_code(lignes)
    for code, x in sorted(vus.items()):
        if code in liens:
            continue
        categorie = lues.get(code) or categorie_depuis_college(x.get("college"), x.get("police"))
        nouveaux.append({"code_college": code, "libelle": (x.get("college") or "")[:150], "police": (x.get("police") or "")[:150], "idpolice": x.get("idpolice"),
                         "college": proposer_college(colleges, x.get("police") or "", x.get("college") or "", categorie) or "",
                         "categorie": categorie,
                         "zone": (zones[code].most_common(1)[0][0] if zones[code] else zone_depuis_college(x.get("college")))[:60]})
    return nouveaux


def _lire(idconvention, contenu, nom):
    lecture = lire_classeur(contenu, nom)
    with connection.cursor() as cursor:
        convention = _une(cursor, "SELECT * FROM lephare_rafas_convention WHERE idconvention = %s", [idconvention])
        if not convention:
            raise ErreurRafas("Convention RAFAS introuvable.")
        exercices = _exercices(cursor, idconvention)
        liens = _liens(cursor, idconvention)
    return lecture, convention, exercices, liens


def effectif_propose(f):
    """Feuille d'effectif cochée d'office : un matricule n'y figure qu'une fois (tolérance de 1 %). Les feuilles de travail qui réunissent deux
    périodes (EFFECTIF_CONDENSÉ, EFFECTIF FUSION des études d'OREOLE) répètent les matricules : signalées, non cochées."""
    doublons = len(f["Lignes"]) - len({b["matricule"] for b in f["Lignes"]})
    return doublons <= max(5, len(f["Lignes"]) // 100), doublons


def _garant(convention, lecture):
    garants = Counter(x.get("code_garant") for f in lecture["Sinistres"] + lecture["Effectifs"] for x in f["Lignes"] if x.get("code_garant"))
    code = (convention["code_garant"] or "").upper()
    return code, garants


def _resume_feuilles(lecture, code):
    """Feuilles reconnues d'un classeur : mois et montants des relevés (feuilles recopiées non cochées), effectifs (situation, familles)."""
    retenus = repartir_sinistres(lecture["Sinistres"])
    feuilles = []
    for f in lecture["Sinistres"]:
        couples = retenus.get(f["Feuille"], set())
        autres = [p for p in f["Lignes"] if code and p.get("code_garant") and p["code_garant"].upper() != code]
        par_mois = defaultdict(lambda: {"Lignes": 0, "Rembourse": 0, "Retenu": False})
        for p in f["Lignes"]:
            m = par_mois[p["mois"]]
            m["Lignes"] += 1
            m["Rembourse"] += p["rembourse"]
            m["Retenu"] = m["Retenu"] or (p["mois"], cle_police(p)) in couples
        feuilles.append({"Feuille": f["Feuille"], "Nature": "SINISTRES", "Lignes": len(f["Lignes"]), "Totaux": f["Totaux"], "SansMatricule": f["SansMatricule"],
                         "AutreGarant": len(autres), "Rembourse": sum(p["rembourse"] for p in f["Lignes"]), "Proposee": bool(couples),
                         "Mois": [{"Mois": m, "Libelle": libelle_mois(m), **v} for m, v in sorted(par_mois.items())],
                         "Polices": sorted({p.get("police") or "" for p in f["Lignes"]})})
    for f in lecture["Effectifs"]:
        autres = [b for b in f["Lignes"] if code and b.get("code_garant") and b["code_garant"].upper() != code]
        propose, doublons = effectif_propose(f)
        feuilles.append({"Feuille": f["Feuille"], "Nature": "EFFECTIF", "Lignes": len(f["Lignes"]), "SansMatricule": f["SansMatricule"], "AutreGarant": len(autres),
                         "Doublons": doublons, "Situation": f["Situation"], "Proposee": propose, "Beneficiaires": len({b["matricule"] for b in f["Lignes"]}),
                         "Motif": "" if propose else f"{doublons} matricules en double : feuille de travail qui réunit plusieurs périodes, à ne pas importer comme effectif.",
                         "Familles": len({b.get("matricule_adherent") or b["matricule"] for b in f["Lignes"]}),
                         "Liens": dict(Counter(b["lien"] or "?" for b in f["Lignes"])), "Sorties": sum(1 for b in f["Lignes"] if b.get("date_sortie")),
                         "Repartition": repartition_effectif(f["Lignes"])})
    return feuilles


# ------------------------------------------------------------------ liste de l'effectif d'OREOLE (sante/rafas_effectif.py)
ORDRE_LISTE = ("Importez d'abord le fichier des sinistres du gestionnaire : il donne le matricule, le sexe et l'entreprise de chaque personne "
               "de la liste de l'effectif.")
MIGRATION_LISTE = "La liste de l'effectif d'OREOLE demande la migration production 0263 (zone, entreprise et collège de chaque personne)."


def _sources_gestionnaire(cursor, idconvention, lecture=None):
    """Personnes connues du gestionnaire pour la convention, la plus sûre d'abord : effectifs et relevés du fichier lu (aperçu), puis effectifs
    importés (le plus récent d'abord), puis relevés de prestations importés (le dernier mois de chaque personne)."""
    sources = []
    if lecture:
        for f in sorted(lecture["Effectifs"], key=lambda f: f["Situation"] or dt.date.min, reverse=True):
            sources += f["Lignes"]
        for f in lecture["Sinistres"]:
            sources += [{**p, "nom": p["patient"], "adherent": p["assure"], "lien": p["statut"]} for p in f["Lignes"]]
    sources += _lignes(cursor, """SELECT b.matricule, b.matricule_adherent, b.adherent, b.nom, b.date_naissance, b.sexe, b.lien, b.idpolice, b.police,
                                         b.code_college, b.college, b.date_effet, b.date_entree
                                  FROM lephare_rafas_beneficiaire b JOIN lephare_rafas_import i ON i.idimport = b.idimport
                                  WHERE i.idconvention = %s AND COALESCE(i.details->>'Source', '') <> %s AND b.matricule > 0
                                  ORDER BY i.situation DESC NULLS LAST, i.idimport DESC""", [idconvention, SOURCE_LISTE])
    sources += _lignes(cursor, """SELECT DISTINCT ON (matricule) matricule, matricule_adherent, assure AS adherent, patient AS nom, date_naissance, sexe,
                                         statut AS lien, idpolice, police, code_college, college
                                  FROM lephare_rafas_prestation WHERE idconvention = %s ORDER BY matricule, mois DESC""", [idconvention])
    return sources


def _rapprocher_liste(cursor, idconvention, convention, f, lecture=None):
    """Liste d'OREOLE rapprochée des personnes du gestionnaire : (bénéficiaires, résumé, nombre de personnes connues du gestionnaire)."""
    _convention, _exercices_lus, _liens_lus, ctx = _contexte(cursor, idconvention, f["Situation"] or dt.date.today())
    sources = _sources_gestionnaire(cursor, idconvention, lecture)
    beneficiaires, resume = rapprocher(f["Lignes"], sources, ctx, liste_entites(ctx.colleges, convention["souscripteur"]), convention["souscripteur"])
    return beneficiaires, resume, len({s["matricule"] for s in sources if s.get("matricule")})


def _resume_liste(f, resume, connues, premiere, migration):
    """Aperçu d'une liste de l'effectif d'OREOLE : personnes et familles par entreprise et par collège, rapprochement, points à vérifier."""
    motif = (ORDRE_LISTE if not connues else MIGRATION_LISTE if not migration
             else "" if premiere else "Autre liste du classeur : une seule liste de l'effectif est importée à la fois.")
    return {"Feuille": f["Feuille"], "Nature": "LISTE", "Lignes": len(f["Lignes"]), "Situation": f["Situation"], "Proposee": not motif, "Motif": motif,
            "Bloquee": bool(not connues or not migration), "Connues": connues, "Beneficiaires": resume["Personnes"], "Familles": resume["Familles"],
            "Repartition": resume["Repartition"], "Rapprochement": resume["Rapprochement"], "Absents": resume["Absents"], "NomSeul": resume["NomSeul"],
            "Doublons": resume["Doublons"], "NombreDoublons": resume["NombreDoublons"], "SexeInconnu": resume["SexeInconnu"],
            "Anomalies": f["Anomalies"]}


def analyser_import(idconvention, contenu, nom):
    lecture, convention, exercices, liens = _lire(idconvention, contenu, nom)
    code, garants = _garant(convention, lecture)
    feuilles = _resume_feuilles(lecture, code)
    toutes = [x for f in lecture["Sinistres"] + lecture["Effectifs"] for x in f["Lignes"]]
    mois_existants = []
    with connection.cursor() as cursor:
        mois_fichier = sorted({p["mois"] for f in lecture["Sinistres"] for p in f["Lignes"]})
        if mois_fichier:
            mois_existants = [l["mois"] for l in _lignes(cursor, "SELECT DISTINCT mois FROM lephare_rafas_prestation WHERE idconvention = %s AND mois = ANY(%s) ORDER BY mois",
                                                         [idconvention, mois_fichier])]
        situations = {l["situation"] for l in _lignes(cursor, "SELECT situation FROM lephare_rafas_import WHERE idconvention = %s AND nature = 'EFFECTIF'", [idconvention])}
        if lecture["Listes"]:
            migration = colonnes_liste(cursor)
            for k, f in enumerate(lecture["Listes"]):
                _beneficiaires_lus, resume, connues = _rapprocher_liste(cursor, idconvention, convention, f, lecture)
                feuilles.append(_resume_liste(f, resume, connues, k == 0, migration))
    return _json({"Fichier": nom, "Feuilles": feuilles, "Ignorees": lecture["Ignorees"], "CodeGarant": code, "Garants": dict(garants),
                  "GarantPropose": garants.most_common(1)[0][0] if not code and garants else None,
                  "NouveauxColleges": _propositions_liens(_colleges_convention(exercices), liens, toutes),
                  "MoisRemplaces": [libelle_mois(m) for m in mois_existants],
                  "SituationsExistantes": sorted(s for s in situations if s)})


def importer(idconvention, contenu, nom, choix, user):
    """choix : {"feuilles": [noms], "situations": {feuille: date}}. Relevé : chaque (mois de clôture, police) du fichier remplace les lignes déjà
    importées pour ce mois et cette police. Effectif : une photo par date de situation, qui remplace celle de même date."""
    lecture, convention, exercices, liens = _lire(idconvention, contenu, nom)
    code, garants = _garant(convention, lecture)
    retenus_defaut = repartir_sinistres(lecture["Sinistres"])
    choisies = set(choix.get("feuilles") or [f["Feuille"] for f in lecture["Sinistres"] if retenus_defaut.get(f["Feuille"])]
                   + [f["Feuille"] for f in lecture["Effectifs"] if effectif_propose(f)[0]])
    situations = choix.get("situations") or {}
    sinistres = [f for f in lecture["Sinistres"] if f["Feuille"] in choisies]
    effectifs = [f for f in lecture["Effectifs"] if f["Feuille"] in choisies]
    # Liste de l'effectif d'OREOLE : la première du classeur, d'office ; une seule à la fois
    listes = [f for f in lecture["Listes"] if f["Feuille"] in choisies] if choix.get("feuilles") else lecture["Listes"][:1]
    if len(listes) > 1:
        raise ErreurRafas("Une seule liste de l'effectif d'OREOLE à la fois : décochez les autres feuilles de liste.")
    if not sinistres and not effectifs and not listes:
        raise ErreurRafas("Aucune feuille à importer : choisissez au moins un relevé ou un effectif.")
    if not code and len(garants) == 1:
        code = next(iter(garants))
    garde = (lambda x: not code or not x.get("code_garant") or x["code_garant"].upper() == code)
    retenus = repartir_sinistres(sinistres)
    operateur = _operateur(user)
    compte = {"Prestations": 0, "Remplacees": 0, "Rembourse": 0, "Beneficiaires": 0, "Effectifs": [], "Ecartees": 0, "Listes": []}
    toutes = [x for f in sinistres + effectifs for x in f["Lignes"]]
    mois_importes = sorted({p["mois"] for f in sinistres for p in f["Lignes"] if p.get("mois")})
    with transaction.atomic(), connection.cursor() as cursor:
        cursor.execute("SELECT 1 FROM lephare_rafas_convention WHERE idconvention = %s FOR UPDATE", [idconvention])
        avant = _soldes_exercices(cursor, convention, exercices, liens, mois_importes)
        if code and not convention["code_garant"]:
            cursor.execute("UPDATE lephare_rafas_convention SET code_garant = %s WHERE idconvention = %s", [code, idconvention])
        for l in _propositions_liens(_colleges_convention(exercices), liens, toutes):
            cursor.execute("""INSERT INTO lephare_rafas_college_gestionnaire (idconvention, code_college, libelle, police, idpolice, college, categorie, zone)
                              VALUES (%s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING""",
                           [idconvention, l["code_college"], l["libelle"], l["police"], l["idpolice"], l["college"], l["categorie"], l["zone"]])
        for f in sinistres:
            couples = retenus.get(f["Feuille"], set())
            lignes = [p for p in f["Lignes"] if (p["mois"], cle_police(p)) in couples and garde(p)]
            compte["Ecartees"] += sum(1 for p in f["Lignes"] if not garde(p))
            if not lignes:
                continue
            mois = sorted({p["mois"] for p in lignes})
            cursor.execute("""INSERT INTO lephare_rafas_import (idconvention, nature, fichier, feuille, lignes, mois_du, mois_au, montant, details, idoperateur, operateur)
                              VALUES (%s, 'SINISTRES', %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s) RETURNING idimport""",
                           [idconvention, nom[:255], f["Feuille"][:120], len(lignes), mois[0], mois[-1], sum(p["rembourse"] for p in lignes),
                            json.dumps({"Mois": [m.isoformat() for m in mois], "Polices": sorted({p.get("police") or "" for p in lignes})}, ensure_ascii=False),
                            getattr(user, "id", None), operateur])
            idimport = cursor.fetchone()[0]
            par_police = defaultdict(set)
            for p in lignes:
                par_police[p["mois"]].add(p.get("idpolice"))
            for m, polices in par_police.items():
                avec = [x for x in polices if x is not None]
                cursor.execute("""DELETE FROM lephare_rafas_prestation WHERE idconvention = %s AND mois = %s
                                  AND (idpolice = ANY(%s::int[]) OR (%s AND idpolice IS NULL))""", [idconvention, m, avec, None in polices])
                compte["Remplacees"] += cursor.rowcount
            colonnes = CHAMPS_PRESTATION + ["idconvention", "idimport"]
            cursor.executemany(f"INSERT INTO lephare_rafas_prestation ({', '.join(colonnes)}) VALUES ({', '.join(['%s'] * len(colonnes))})",
                               [[p[c] for c in CHAMPS_PRESTATION] + [idconvention, idimport] for p in lignes])
            compte["Prestations"] += len(lignes)
            compte["Rembourse"] += sum(p["rembourse"] for p in lignes)
        # Effectifs : une photo par date de situation ; plusieurs feuilles de même date dans le fichier (une par police) sont réunies
        par_situation = defaultdict(list)
        for f in effectifs:
            situation = _date(situations.get(f["Feuille"])) or f["Situation"]
            if not situation:
                raise ErreurRafas(f"Feuille « {f['Feuille']} » : indiquez la date de situation de l'effectif (effectif à jour au).")
            par_situation[situation].append(f)
        for situation, groupe in sorted(par_situation.items()):
            par_matricule, lues = {}, 0
            for f in groupe:
                lues += len(f["Lignes"])
                for b in f["Lignes"]:
                    if garde(b):
                        par_matricule[b["matricule"]] = b
                    else:
                        compte["Ecartees"] += 1
            # l'effectif du gestionnaire remplace celui de même date, jamais la liste d'OREOLE de cette date
            cursor.execute("""DELETE FROM lephare_rafas_import WHERE idconvention = %s AND nature = 'EFFECTIF' AND situation = %s
                              AND COALESCE(details->>'Source', '') <> %s""", [idconvention, situation, SOURCE_LISTE])
            cursor.execute("""INSERT INTO lephare_rafas_import (idconvention, nature, fichier, feuille, lignes, situation, details, idoperateur, operateur)
                              VALUES (%s, 'EFFECTIF', %s, %s, %s, %s, %s::jsonb, %s, %s) RETURNING idimport""",
                           [idconvention, nom[:255], ", ".join(f["Feuille"] for f in groupe)[:120], len(par_matricule), situation,
                            json.dumps({"Familles": len({b.get('matricule_adherent') or b['matricule'] for b in par_matricule.values()}),
                                        "Doublons": lues - len(par_matricule) - sum(1 for f in groupe for b in f["Lignes"] if not garde(b))}),
                            getattr(user, "id", None), operateur])
            idimport = cursor.fetchone()[0]
            champs = ["matricule", "matricule_adherent", "adherent", "nom", "date_naissance", "sexe", "lien", "idpolice", "police", "code_college", "college",
                      "date_effet", "date_entree", "date_sortie", "motif_sortie", "etat"]
            cursor.executemany(f"INSERT INTO lephare_rafas_beneficiaire (idimport, {', '.join(champs)}) VALUES (%s, {', '.join(['%s'] * len(champs))})",
                               [[idimport] + [b[c] for c in champs] for b in par_matricule.values()])
            compte["Beneficiaires"] += len(par_matricule)
            compte["Effectifs"].append({"Feuilles": [f["Feuille"] for f in groupe], "Situation": situation, "Beneficiaires": len(par_matricule)})
        # Liste de l'effectif d'OREOLE, après le relevé et l'effectif du gestionnaire du même envoi : rapprochée de tout ce que le gestionnaire a
        # transmis pour la convention, elle remplace la liste de même date
        for f in listes:
            if not colonnes_liste(cursor):
                raise ErreurRafas(MIGRATION_LISTE)
            situation = _date(situations.get(f["Feuille"])) or f["Situation"]
            if not situation:
                raise ErreurRafas(f"Feuille « {f['Feuille']} » : indiquez la date de situation de la liste (effectif à jour au).")
            f = {**f, "Situation": situation}
            beneficiaires, resume, connues = _rapprocher_liste(cursor, idconvention, convention, f)
            if not connues:
                raise ErreurRafas(ORDRE_LISTE)
            cursor.execute("""DELETE FROM lephare_rafas_import WHERE idconvention = %s AND nature = 'EFFECTIF' AND situation = %s
                              AND COALESCE(details->>'Source', '') = %s""", [idconvention, situation, SOURCE_LISTE])
            details = {"Source": SOURCE_LISTE, "Familles": resume["Familles"], "Rapprochement": resume["Rapprochement"],
                       "Doublons": resume["Doublons"], "NombreDoublons": resume["NombreDoublons"], "SexeInconnu": resume["SexeInconnu"],
                       "Anomalies": f["Anomalies"][:500], "Repartition": resume["Repartition"]}
            cursor.execute("""INSERT INTO lephare_rafas_import (idconvention, nature, fichier, feuille, lignes, situation, details, idoperateur, operateur)
                              VALUES (%s, 'EFFECTIF', %s, %s, %s, %s, %s::jsonb, %s, %s) RETURNING idimport""",
                           [idconvention, nom[:255], f["Feuille"][:120], len(beneficiaires), situation, json.dumps(details, ensure_ascii=False, default=str),
                            getattr(user, "id", None), operateur])
            idimport = cursor.fetchone()[0]
            champs = ["matricule", "matricule_adherent", "adherent", "nom", "date_naissance", "sexe", "lien", "idpolice", "police", "code_college", "college",
                      "date_effet", "date_entree", "date_sortie", "motif_sortie", "etat", *COLONNES_LISTE]
            cursor.executemany(f"INSERT INTO lephare_rafas_beneficiaire (idimport, {', '.join(champs)}) VALUES (%s, {', '.join(['%s'] * len(champs))})",
                               [[idimport] + [b[c] for c in champs] for b in beneficiaires])
            compte["Beneficiaires"] += len(beneficiaires)
            compte["Listes"].append({"Feuille": f["Feuille"], "Situation": situation, "Beneficiaires": len(beneficiaires), "Familles": resume["Familles"],
                                     "Absents": sum(x["Personnes"] for x in resume["Rapprochement"] if x["Mode"] == "ABSENT"),
                                     "Repartition": resume["Repartition"]})
        # Liste d'OREOLE déjà importée avant ces nouvelles données du gestionnaire : à réimporter pour en profiter
        if (sinistres or effectifs) and not listes:
            derniere = _une(cursor, """SELECT MAX(situation) AS situation FROM lephare_rafas_import WHERE idconvention = %s AND nature = 'EFFECTIF'
                                       AND COALESCE(details->>'Source', '') = %s""", [idconvention, SOURCE_LISTE])
            compte["ListeAReimporter"] = (derniere or {}).get("situation")
        # imports de relevé dont toutes les lignes ont été remplacées : retirés de l'historique
        cursor.execute("""DELETE FROM lephare_rafas_import i WHERE i.idconvention = %s AND i.nature = 'SINISTRES'
                          AND NOT EXISTS (SELECT 1 FROM lephare_rafas_prestation p WHERE p.idimport = i.idimport)""", [idconvention])
        # Consommations validées : le fichier des sinistres débite la provision. Un relevé qui la fait passer sous le seuil d'alerte (15 000 000 F)
        # ou la rend négative est signalé avec l'appel de fonds conseillé (40 000 000 F), jamais refusé (la convention ajuste la provision aux
        # dépenses réelles)
        apres = _soldes_exercices(cursor, convention, exercices, _liens(cursor, idconvention), mois_importes)
        compte["AlertesFonds"] = [{"Exercice": x["Exercice"]["date_effet"], "Echeance": x["Exercice"]["date_echeance"], "Entite": x["Entite"],
                                   "Avant": avant[cle]["Solde"] if cle in avant else None, "Apres": x["Solde"], "Depassement": max(0, -x["Solde"]),
                                   "Niveau": "depassement" if x["Solde"] < 0 else "seuil", "Seuil": x["Seuil"], "AppelConseille": x["AppelConseille"],
                                   "AppelSaisi": x["AppelSaisi"], "EnAttente": x["EnAttente"]}
                                  for cle, x in apres.items() if x["Solde"] < x["Seuil"] and (cle not in avant or x["Solde"] < avant[cle]["Solde"])]
    return _json({**compte, "Convention": lire_convention(idconvention)})


def _soldes_exercices(cursor, convention, exercices, liens, mois):
    """Provision disponible des exercices qui contiennent l'un des mois : par entité quand le groupe en a plusieurs, sinon de la convention.
    {(idexercice, entité): {Exercice, Entite, Solde, Seuil, AppelConseille, AppelSaisi, EnAttente}}."""
    soldes = {}
    for x in exercices:
        if not any(dt.date(x["date_effet"].year, x["date_effet"].month, 1) <= m <= x["date_echeance"] for m in mois):
            continue
        s = situation_fonds(cursor, convention, x, liens)
        for e in s.get("ParEntite") or [s]:
            soldes[(x["idexercice"], e["Entite"] or "")] = {"Exercice": x, "Entite": e["Entite"] or "", **{k: e[k] for k in ("Solde", "Seuil", "AppelConseille", "AppelSaisi", "EnAttente")}}
    return soldes


def alertes_cloche(jour=None):
    """Fonds sous le seuil d'alerte, pour la cloche de la barre du haut (droit rafas.view ; demande du 2026-12-10 : « quand le seuil sera à
    15 M on doit avoir une alerte pour l'appel de réapprovisionnement de fonds de 40 M ») : conventions en vigueur, exercice en cours, une
    ligne par entité sous son seuil avec l'appel de fonds conseillé, ou les appels émis restant à verser."""
    jour = jour or dt.date.today()
    resultat = []
    with connection.cursor() as cursor:
        if not _tables_presentes(cursor):
            return resultat
        for c in _lignes(cursor, "SELECT * FROM lephare_rafas_convention WHERE statut = 'EN_VIGUEUR' ORDER BY souscripteur, idconvention"):
            e = next((x for x in _exercices(cursor, c["idconvention"]) if x["date_effet"] <= jour <= x["date_echeance"]), None)
            if not e:
                continue
            s = situation_fonds(cursor, c, e, jour=jour)
            for x in s.get("ParEntite") or [s]:
                if x["Alerte"]:
                    resultat.append({"IdConvention": c["idconvention"], "Souscripteur": c["souscripteur"], "Entite": x["Entite"] or "",
                                     "Solde": x["Solde"], "Seuil": x["Seuil"], "AppelConseille": x["AppelConseille"], "AppelSaisi": x["AppelSaisi"],
                                     "EnAttente": x["EnAttente"]})
    return _json(resultat)


# ------------------------------------------------------------------ nouvelle convention d'après un fichier du gestionnaire
def _frequent(valeurs):
    compte = Counter(v for v in valeurs if v not in (None, ""))
    return compte.most_common(1)[0][0] if compte else None


def periode_proposee(beneficiaires):
    """Période de la police d'après l'effectif (dateEffetPolice, sinon dateEcheance - 1 an + 1 jour) ; rang de l'avenant = années depuis la
    première entrée du même jour et du même mois que l'effet (début de la convention)."""
    effet = _frequent(b.get("date_effet_police") for b in beneficiaires)
    echeance = _frequent(b.get("date_echeance") for b in beneficiaires)
    if not effet and echeance:
        effet = moins_un_an(echeance) + dt.timedelta(days=1)
    if not effet:
        return None
    if not echeance or echeance <= effet:
        try:
            echeance = effet.replace(year=effet.year + 1) - dt.timedelta(days=1)
        except ValueError:
            echeance = dt.date(effet.year + 1, 2, 28)
    entrees = [b["date_entree"] for b in beneficiaires if b.get("date_entree") and b["date_entree"] <= effet
               and (b["date_entree"].month, b["date_entree"].day) == (effet.month, effet.day)]
    debut = min(entrees) if entrees else effet
    return {"date_effet": effet, "date_echeance": echeance, "rang": effet.year - debut.year, "debut_convention": debut}


def categories_par_code(lignes):
    """Collège AM/O ou CADRES écrit dans le fichier (colonne « Collège (aide) »), le plus fréquent pour chaque collège du gestionnaire."""
    compte = defaultdict(Counter)
    for x in lignes:
        if x.get("code_college") is not None and x.get("categorie_fichier"):
            compte[x["code_college"]][x["categorie_fichier"]] += 1
    return {code: c.most_common(1)[0][0] for code, c in compte.items()}


def colleges_proposes(beneficiaires, prestations, situation=None):
    """Collèges de la convention : un par entreprise et par collège AM/O ou CADRES (règle de l'utilisateur du 2026-12-10 : « EXAT et CLUB
    SAINT sont des entreprises, le collège est AM/O et CADRES » ; les vingt collèges du fichier du gestionnaire sont des découpages par zone,
    rattachés à leur collège avec leur zone). Entreprise = société de la police ; collège = colonne « Collège (aide) » du fichier quand elle
    existe, sinon le libellé du collège du gestionnaire. Familles = adhérents distincts de l'effectif (sortis exclus), bénéficiaires."""
    sources = beneficiaires or prestations
    par_code, zones = {}, defaultdict(Counter)
    for x in sources:
        if x.get("code_college") is None:
            continue
        par_code.setdefault(x["code_college"], x)
        if x.get("zone"):
            zones[x["code_college"]][normaliser(x["zone"])] += 1
    lues = categories_par_code(sources)
    groupes, liens = {}, []
    for code, x in sorted(par_code.items()):
        categorie = lues.get(code) or categorie_depuis_college(x.get("college"), x.get("police"))
        entreprise = nom_police(x.get("police") or x.get("college"))
        libelle = f"{entreprise} - {categorie}"
        g = groupes.setdefault(libelle, {"libelle": libelle, "entreprise": entreprise, "categorie": categorie, "codes": [], "familles": set(),
                                         "beneficiaires": 0, "lignes": 0})
        g["codes"].append(code)
        liens.append({"code_college": code, "libelle": (x.get("college") or "")[:150], "police": (x.get("police") or "")[:150], "idpolice": x.get("idpolice"),
                      "college_libelle": g["libelle"], "categorie": categorie,
                      "zone": (zones[code].most_common(1)[0][0] if zones[code] else zone_depuis_college(x.get("college")))[:60]})
    groupe_de = {code: g for g in groupes.values() for code in g["codes"]}
    for b in beneficiaires:
        g = groupe_de.get(b.get("code_college"))
        if g and not (b.get("date_sortie") and situation and b["date_sortie"] <= situation):
            g["familles"].add(b.get("matricule_adherent") or b["matricule"])
            g["beneficiaires"] += 1
    for p in prestations:
        g = groupe_de.get(p.get("code_college"))
        if g:
            g["lignes"] += 1
    poids = Counter()
    for g in groupes.values():
        poids[g["entreprise"]] += g["beneficiaires"] or g["lignes"]
    ordre = sorted(groupes.values(), key=lambda g: (-poids[g["entreprise"]], g["entreprise"], g["categorie"] != "CADRES", g["libelle"]))
    return [{"libelle": g["libelle"], "categorie": g["categorie"], "entite": g["entreprise"], "familles": len(g["familles"]),
             "beneficiaires": g["beneficiaires"], "codes": g["codes"]} for g in ordre], liens


def repartition_effectif(beneficiaires, situation=None):
    """Effectif d'un fichier par entreprise (société de la police) et par collège AM/O ou CADRES : familles, assurés, conjoints, enfants et
    personnes, montré à l'import pour le filtrer avant de l'enregistrer. Un matricule compte une fois (la dernière ligne, comme l'import) ;
    personnes sorties à la date de situation écartées."""
    groupes = {}
    for b in {b["matricule"]: b for b in beneficiaires if b.get("matricule") is not None}.values():
        if situation and b.get("date_sortie") and b["date_sortie"] <= situation:
            continue
        entreprise = nom_police(b.get("police") or b.get("college")) if str(b.get("police") or b.get("college") or "").strip() else "Non renseignée"
        cle = (entreprise, categorie_ligne(b))
        g = groupes.setdefault(cle, {"Entreprise": cle[0], "College": cle[1], "familles": set(), "A": 0, "C": 0, "E": 0, "Autres": 0, "Personnes": 0})
        g["familles"].add(b.get("matricule_adherent") or b["matricule"])
        lien = (b.get("lien") or "").upper()
        g[lien if lien in ("A", "C", "E") else "Autres"] += 1
        g["Personnes"] += 1
    poids = Counter()
    for g in groupes.values():
        poids[g["Entreprise"]] += g["Personnes"]
    ordre = sorted(groupes.values(), key=lambda g: (-poids[g["Entreprise"]], g["Entreprise"], g["College"] != "CADRES"))
    return [{**{k: v for k, v in g.items() if k != "familles"}, "Familles": len(g["familles"])} for g in ordre]


def cotisations_existantes(exercices, souscripteur):
    """Cotisations annuelles par famille du dernier exercice d'une convention existante du même souscripteur, par (entité, catégorie) et par
    catégorie quand elle n'a qu'un montant : reprises dans les collèges proposés d'après le fichier."""
    if not exercices:
        return {}, {}
    par_entite, par_categorie = {}, defaultdict(set)
    for c in exercices[-1]["colleges"]:
        if not int(c["cotisation"] or 0):
            continue
        par_entite.setdefault((normaliser(entite_de(c, souscripteur)), c["categorie"]), int(c["cotisation"]))
        par_categorie[c["categorie"]].add(int(c["cotisation"]))
    return par_entite, {k: next(iter(v)) for k, v in par_categorie.items() if len(v) == 1}


SANS_ACCENT_CLIENT = "UPPER(translate(CONCAT_WS(' ', nom, prenoms), 'àâäéèêëîïôöùûüçÀÂÄÉÈÊËÎÏÔÖÙÛÜÇ', 'aaaeeeeiioouuucAAAEEEEIIOOUUUC'))"
SANS_ACCENT_SOUSCRIPTEUR = "UPPER(translate(TRIM(souscripteur), 'àâäéèêëîïôöùûüçÀÂÄÉÈÊËÎÏÔÖÙÛÜÇ', 'aaaeeeeiioouuucAAAEEEEIIOOUUUC'))"


def _client_du_portefeuille(cursor, nom):
    mots = [m for m in re.split(r"[^A-Z0-9]+", normaliser(nom)) if len(m) > 2 and m not in {"SOCIETE", "SARL", "LES", "DES", "COLLEGE"}]
    if not mots:
        return None
    lignes = _lignes(cursor, f"""SELECT idclient, TRIM(CONCAT_WS(' ', nom, prenoms)) AS nom, COALESCE(adresse1, '') AS adresse,
                                        COALESCE(NULLIF(TRIM(telephone), ''), NULLIF(TRIM(mobile), ''), '') AS telephone
                                 FROM stdclient WHERE COALESCE(statut, '') <> 'A' AND {' AND '.join([f'{SANS_ACCENT_CLIENT} LIKE %s'] * len(mots))}
                                 ORDER BY idclient DESC LIMIT 3""", [f"%{m}%" for m in mots])
    return lignes[0] if lignes else None


def proposer_convention(contenu, nom):
    """Nouvelle convention d'après un fichier du gestionnaire (effectif et, ou, relevé de prestations) : souscripteur, code, n° client, polices,
    période, rang de l'avenant, collèges avec leurs familles, rattachements et zones ; conditions types ; client du portefeuille ; convention
    existante du même souscripteur. Aucune écriture : la création suit, puis l'import du même fichier."""
    lecture = lire_classeur(contenu, nom)
    effectifs = [f for f in lecture["Effectifs"] if effectif_propose(f)[0] and f["Lignes"]]
    sinistres = [f for f in lecture["Sinistres"] if f["Lignes"]]
    # La convention commence par l'effectif assuré (demande du 2026-12-10 : « pour commencer la convention on doit d'abord importer la liste
    # de l'effectif ») : un relevé de prestations seul ne suffit plus
    if not effectifs and lecture["Listes"]:
        raise ErreurRafas("Ce classeur est la liste de l'effectif d'OREOLE. La convention commence par le fichier des sinistres du gestionnaire "
                          "(feuille EFFECTIF du mois) ; la liste s'importe ensuite dans « Fichiers du gestionnaire ».")
    if not effectifs:
        raise ErreurRafas(("Ce classeur ne contient qu'un relevé de prestations. " if sinistres else "Ce classeur ne contient pas l'effectif assuré. ")
                          + "La convention commence par l'effectif : choisissez la liste de l'effectif du gestionnaire (numéro de bénéficiaire, "
                          "lien de parenté, collège).")
    effectif = max(effectifs, key=lambda f: (f["Situation"] or dt.date.min, len(f["Lignes"]))) if effectifs else None
    # un matricule en double dans l'effectif compte une fois, comme à l'import (la dernière ligne l'emporte)
    beneficiaires = list({b["matricule"]: b for b in effectif["Lignes"]}.values()) if effectif else []
    retenus = repartir_sinistres(sinistres)
    prestations = [p for f in sinistres for p in f["Lignes"] if (p["mois"], cle_police(p)) in retenus.get(f["Feuille"], set())]
    toutes = beneficiaires + prestations
    code = (_frequent(x.get("code_garant") for x in toutes) or "").upper()
    polices = {}
    for x in toutes:
        cle = x.get("idpolice") if x.get("idpolice") is not None else normaliser(x.get("police"))
        police = polices.setdefault(cle, {"Numero": None, "Libelle": x.get("police") or "", "Beneficiaires": 0, "Prestations": 0})
        police["Numero"] = police["Numero"] or x.get("numero_police")
        police["Beneficiaires" if "lien" in x else "Prestations"] += 1
    polices = sorted(polices.values(), key=lambda p: (str(p["Numero"] or ""), p["Libelle"]))
    libelle = _frequent(x.get("garant_libelle") for x in toutes)
    souscripteur = (re.sub(r"^SOCIETE\s+", "", normaliser(libelle)) if libelle
                    else nom_police(max(polices, key=lambda p: p["Beneficiaires"] + p["Prestations"])["Libelle"]))
    situation = effectif["Situation"] if effectif else None
    colleges, liens = colleges_proposes(beneficiaires, prestations, situation)
    periode = periode_proposee(beneficiaires)
    with connection.cursor() as cursor:
        m = modeles_proposes(cursor)
        existante = None
        if _tables_presentes(cursor):
            existante = _une(cursor, f"""SELECT idconvention, souscripteur, CASE WHEN %s <> '' AND UPPER(code_garant) = %s THEN 'code' ELSE 'nom' END AS motif
                                         FROM lephare_rafas_convention
                                         WHERE (%s <> '' AND UPPER(code_garant) = %s) OR {SANS_ACCENT_SOUSCRIPTEUR} = %s ORDER BY idconvention LIMIT 1""",
                             [code, code, code, code, souscripteur])
        client = _client_du_portefeuille(cursor, souscripteur)
        par_entite, par_categorie = cotisations_existantes(_exercices(cursor, existante["idconvention"]), existante["souscripteur"]) if existante else ({}, {})
    for c in colleges:
        # Cotisation annuelle par famille : celle de la convention existante du même souscripteur pour l'entité et la catégorie, sinon celle
        # que fixe la convention RAFAS (tableau « Cotisation annuelle par collège », COTISATIONS_CONVENTION), sinon la seule de la catégorie
        # dans la convention existante, sinon à saisir
        precedente = par_entite.get((normaliser(c["entite"]), c["categorie"]))
        fixee = cotisation_convention(c["entite"], c["categorie"])
        categorie = par_categorie.get(c["categorie"])
        c.update(cotisation=precedente or fixee or categorie or "", cotisation_source="precedente" if precedente or not fixee and categorie else "convention" if fixee else "",
                 plafond_famille=m["Colleges"][c["categorie"]]["plafond_famille"], bareme=m["Colleges"][c["categorie"]]["bareme"])
    mois = sorted({p["mois"] for p in prestations})
    return _json({
        "Fichier": nom, "Feuilles": _resume_feuilles(lecture, code), "Ignorees": lecture["Ignorees"],
        "Convention": {**m["Convention"], "souscripteur": souscripteur, "code_garant": code,
                       "numero_client": str(_frequent(p.get("numero_client") for p in prestations) or ""),
                       "polices": "/".join(str(p["Numero"]) for p in polices if p["Numero"]),
                       "adresse": (client or {}).get("adresse", ""), "contact": (client or {}).get("telephone", ""), "idclient": (client or {}).get("idclient")},
        "Exercice": {**m["Exercice"], **(periode or {})}, "Colleges": colleges, "Liens": liens, "Polices": polices,
        "Situation": situation, "Beneficiaires": len(beneficiaires), "Familles": len({b.get("matricule_adherent") or b["matricule"] for b in beneficiaires}),
        "Repartition": repartition_effectif(beneficiaires),
        "Prestations": len(prestations), "MoisReleves": [libelle_mois(x) for x in (mois[0], mois[-1])] if mois else [],
        "Client": client, "Existante": existante, "Modeles": m,
    })


def supprimer_import(idconvention, idimport):
    with transaction.atomic(), connection.cursor() as cursor:
        i = _une(cursor, "SELECT nature FROM lephare_rafas_import WHERE idimport = %s AND idconvention = %s", [idimport, idconvention])
        if not i:
            raise ErreurRafas("Import introuvable.")
        if i["nature"] == "SINISTRES":
            cursor.execute("DELETE FROM lephare_rafas_prestation WHERE idimport = %s", [idimport])
        cursor.execute("DELETE FROM lephare_rafas_import WHERE idimport = %s", [idimport])
    return lire_convention(idconvention)


# ------------------------------------------------------------------ analyse, effectif, famille
def _contexte(cursor, idconvention, au):
    convention = _une(cursor, "SELECT * FROM lephare_rafas_convention WHERE idconvention = %s", [idconvention])
    if not convention:
        raise ErreurRafas("Convention RAFAS introuvable.")
    exercices = _exercices(cursor, idconvention)
    liens = _liens(cursor, idconvention)
    colleges = _colleges_convention(exercices)
    for c in colleges:
        c["entite"] = entite_de(c, convention["souscripteur"])
    return convention, exercices, liens, Contexte(colleges, liens, au.year)


def selection_colleges(colleges, params):
    """Collèges analysés : la liste « colleges » (codes) si elle est donnée, sinon ceux de l'entreprise et du collège AM/O ou CADRES choisis
    (« entreprise », « categorie ») ; aucun filtre : tous. colleges : ceux du contexte, entité renseignée."""
    selection = [c for c in str(params.get("colleges") or "").split(",") if c]
    entreprise, categorie = normaliser(params.get("entreprise")), normaliser(params.get("categorie"))
    if selection or not (entreprise or categorie):
        return selection
    choisis = [c["code"] for c in colleges if (not entreprise or normaliser(c.get("entite")) == entreprise)
               and (not categorie or normaliser(c.get("categorie")) == categorie)]
    return choisis or ["-"]  # aucun collège ne répond au filtre : analyse vide


def periode_par_defaut(cursor, idconvention, exercices):
    """Exercice en cours : de son premier mois au dernier mois de clôture importé (sinon le mois courant)."""
    e = exercice_du_jour(exercices, dt.date.today())
    if not e:
        return None, None
    du = dt.date(e["date_effet"].year, e["date_effet"].month, 1)
    fin = dt.date(e["date_echeance"].year, e["date_echeance"].month, 1)
    dernier = (_une(cursor, "SELECT MAX(mois) AS m FROM lephare_rafas_prestation WHERE idconvention = %s AND mois BETWEEN %s AND %s",
                    [idconvention, du, fin]) or {}).get("m")
    return du, dernier or min(fin, dt.date(dt.date.today().year, dt.date.today().month, 1))


def charger_analyse(idconvention, params):
    with connection.cursor() as cursor:
        exercices = _exercices(cursor, idconvention)
        du, au = _mois(params.get("du")), _mois(params.get("au"))
        if not du or not au:
            du_defaut, au_defaut = periode_par_defaut(cursor, idconvention, exercices)
            du, au = du or du_defaut, au or au_defaut
        if not du or not au:
            raise ErreurRafas("Aucun exercice : enregistrez d'abord la période de la convention.")
        if au < du:
            du, au = au, du
        if len(mois_entre(du, au)) > 24:
            raise ErreurRafas("Période de 24 mois au plus.")
        convention, exercices, liens, ctx = _contexte(cursor, idconvention, au)
        selection = selection_colleges(ctx.colleges, params)
        situation, imports = _situation(cursor, idconvention, fin_de_mois(au))
        if params.get("situation"):
            choisie = [i for i in imports if str(i["idimport"]) == str(params["situation"])]
            situation = choisie[0] if choisie else situation
        effectif = _beneficiaires(cursor, situation["idimport"]) if situation else []
        reference, reference_info = None, None
        if situation:
            cible = moins_un_an(situation["situation"])
            anterieurs = [i for i in imports if i["situation"] <= situation["situation"] - dt.timedelta(days=180)]
            if anterieurs:
                proche = min(anterieurs, key=lambda i: abs((i["situation"] - cible).days))
                reference = _beneficiaires(cursor, proche["idimport"])
                reference_info = proche
        prestations = _prestations(cursor, idconvention, du, au)
        du_ref, au_ref = moins_un_an(du), moins_un_an(au)
        prestations_ref = _prestations(cursor, idconvention, du_ref, au_ref)
        exercice = next((e for e in exercices if e["date_effet"] <= fin_de_mois(au) and e["date_echeance"] >= au), None) or exercice_du_jour(exercices, au)
        prestations_ex, enveloppe, colleges_ex = [], None, []
        if exercice:
            prestations_ex = _prestations(cursor, idconvention, dt.date(exercice["date_effet"].year, exercice["date_effet"].month, 1),
                                          dt.date(exercice["date_echeance"].year, exercice["date_echeance"].month, 1))
            enveloppe = exercice["budget"]["Enveloppe"]
            colleges_ex = exercice["colleges"]
        tous = _lignes(cursor, """SELECT b.matricule, b.date_entree, b.date_effet, b.date_sortie FROM lephare_rafas_beneficiaire b
                                  JOIN lephare_rafas_import i ON i.idimport = b.idimport WHERE i.idconvention = %s""", [idconvention])
        mois_disponibles = [l["mois"] for l in _lignes(cursor, "SELECT DISTINCT mois FROM lephare_rafas_prestation WHERE idconvention = %s ORDER BY mois", [idconvention])]
    try:
        seuil = int(params.get("seuil") or seuil_famille())
    except (TypeError, ValueError):
        seuil = seuil_famille()
    a = analyser(ctx, convention, effectif, prestations, du, au, selection=selection, reference=reference,
                 prestations_ref=prestations_ref if prestations_ref else None, tous_beneficiaires=tous, prestations_exercice=prestations_ex,
                 colleges_exercice=colleges_ex, enveloppe=enveloppe, exercice=exercice, seuil_famille=seuil)
    a["Convention"] = {"idconvention": convention["idconvention"], "souscripteur": convention["souscripteur"], "gestionnaire": convention["gestionnaire"],
                       "polices": convention["polices"]}
    a["Selection"] = selection
    a["Colleges"] = [{"Code": c["code"], "Libelle": c["libelle"], "Categorie": c["categorie"], "Entite": entite_de(c, convention["souscripteur"])}
                     for c in ctx.colleges]
    a["Situation"] = {"IdImport": situation["idimport"], "Date": situation["situation"]} if situation else None
    a["Reference"] = {"IdImport": reference_info["idimport"], "Date": reference_info["situation"]} if reference is not None else None
    a["ReferenceDepenses"] = {"Du": du_ref, "Au": au_ref, "Disponible": bool(prestations_ref)}
    a["Situations"] = [{"IdImport": i["idimport"], "Date": i["situation"], "Lignes": i["lignes"]} for i in imports]
    a["MoisDisponibles"] = mois_disponibles
    a["Exercice"] = {k: exercice[k] for k in ("idexercice", "rang", "date_effet", "date_echeance")} if exercice else None
    a["Seuil"] = seuil
    return _json(a)


def liste_effectif(idconvention, params):
    with connection.cursor() as cursor:
        jour = dt.date.today()
        convention, exercices, liens, ctx = _contexte(cursor, idconvention, jour)
        situation, imports = _situation(cursor, idconvention)
        if params.get("situation"):
            choisie = [i for i in imports if str(i["idimport"]) == str(params["situation"])]
            situation = choisie[0] if choisie else situation
        if not situation:
            return {"Lignes": [], "Total": 0, "Situation": None, "Situations": []}
        ctx.annee = situation["situation"].year
        lignes = [ctx.enrichir(b) for b in _beneficiaires(cursor, situation["idimport"])]
    q = normaliser(params.get("q"))
    college, lien, zone = params.get("college") or "", (params.get("lien") or "").upper(), normaliser(params.get("zone"))
    entreprise, categorie = normaliser(params.get("entreprise")), normaliser(params.get("categorie"))
    # Choix des listes : sur tout l'effectif, avant les filtres
    entreprises = sorted({b["_entite"] for b in lignes}, key=lambda e: (-sum(1 for b in lignes if b["_entite"] == e), e))
    categories = [c for c in ("CADRES", "AM/O") if any(b["_categorie"] == c for b in lignes)]
    zones = sorted({b["_zone"] for b in lignes})
    if entreprise:
        lignes = [b for b in lignes if normaliser(b["_entite"]) == entreprise]
    if categorie:
        lignes = [b for b in lignes if normaliser(b["_categorie"]) == categorie]
    if q:
        lignes = [b for b in lignes if q in normaliser(f"{b['nom']} {b['adherent']} {b['matricule']} {b['matricule_adherent']}")]
    if college:
        lignes = [b for b in lignes if b["_college"] == college]
    if lien:
        lignes = [b for b in lignes if b["lien"] == lien]
    if zone:
        lignes = [b for b in lignes if normaliser(b["_zone"]) == zone]
    lignes.sort(key=lambda b: (b["adherent"], b["lien"] != "A", b["lien"], b["nom"]))
    try:
        page = max(1, int(params.get("page") or 1))
    except (TypeError, ValueError):
        page = 1
    taille = 50
    extrait = lignes[(page - 1) * taille:page * taille]
    return _json({"Total": len(lignes), "Page": page, "Taille": taille, "Situation": situation["situation"],
                  "Situations": [{"IdImport": i["idimport"], "Date": i["situation"]} for i in imports],
                  "Zones": zones, "Entreprises": entreprises, "Categories": categories,
                  # matricule provisoire (négatif) d'une personne ou d'une famille de la liste d'OREOLE absente des fichiers du gestionnaire : non affiché
                  "Lignes": [{"Matricule": b["matricule"] if b["matricule"] > 0 else None,
                              "MatriculeAdherent": b["matricule_adherent"] if (b["matricule_adherent"] or 0) > 0 else None, "Adherent": b["adherent"], "Nom": b["nom"],
                              "Statut": b["_statut"], "Sexe": b["sexe"], "Naissance": b["date_naissance"], "Age": b["_age"],
                              "Entreprise": b["_entite"], "Categorie": b["_categorie"], "College": ctx.libelle(b["_college"]),
                              "Zone": b["_zone"], "Entree": b["date_entree"], "Sortie": b["date_sortie"], "Motif": b["motif_sortie"],
                              "Absent": b.get("rapprochement") == "ABSENT"} for b in extrait]})


def fiche_famille(idconvention, matricule_adherent):
    with connection.cursor() as cursor:
        jour = dt.date.today()
        convention, exercices, liens, ctx = _contexte(cursor, idconvention, jour)
        situation, _imports = _situation(cursor, idconvention)
        membres = _lignes(cursor, "SELECT * FROM lephare_rafas_beneficiaire WHERE idimport = %s AND matricule_adherent = %s",
                          [situation["idimport"], matricule_adherent]) if situation else []
        e = exercice_du_jour(exercices, jour)
        du = dt.date(e["date_effet"].year, e["date_effet"].month, 1) if e else dt.date(jour.year, 1, 1)
        au = dt.date(e["date_echeance"].year, e["date_echeance"].month, 1) if e else dt.date(jour.year, 12, 1)
        prestations = _lignes(cursor, f"""SELECT {', '.join(CHAMPS_PRESTATION)} FROM lephare_rafas_prestation
                                          WHERE idconvention = %s AND matricule_adherent = %s AND mois BETWEEN %s AND %s ORDER BY date_soins DESC NULLS LAST""",
                              [idconvention, matricule_adherent, du, au])
    ctx.annee = jour.year
    membres = [ctx.enrichir(b) for b in membres]
    prestations = [ctx.enrichir(p) for p in prestations]
    college = (membres or prestations or [{}])[0].get("_college")
    c = next((x for x in (e or {}).get("colleges", []) if x["code"] == college), None)
    total = sum(int(p["rembourse"]) for p in prestations)
    par_membre = defaultdict(lambda: {"Depenses": 0, "Actes": 0})
    for p in prestations:
        par_membre[p["matricule"]]["Depenses"] += int(p["rembourse"])
        par_membre[p["matricule"]]["Actes"] += 1
    familles = Counter(p.get("famille") or "" for p in prestations)
    return _json({
        "Matricule": matricule_adherent, "Adherent": (membres[0]["adherent"] if membres else (prestations[0]["assure"] if prestations else "")),
        "College": ctx.libelle(college), "Plafond": c["plafond_famille"] if c else None, "Consomme": total,
        "Taux": total / int(c["plafond_famille"]) if c and c["plafond_famille"] else None,
        "Exercice": {"Du": du, "Au": au},
        "Membres": [{"Matricule": b["matricule"], "Nom": b["nom"], "Statut": b["_statut"], "Sexe": b["sexe"], "Naissance": b["date_naissance"], "Age": b["_age"],
                     "Entree": b["date_entree"], "Sortie": b["date_sortie"], **par_membre.get(b["matricule"], {"Depenses": 0, "Actes": 0})} for b in membres],
        "Familles": [{"Famille": f, "Depenses": sum(int(p["rembourse"]) for p in prestations if (p.get("famille") or "") == f), "Actes": n} for f, n in familles.most_common()],
        "Prestations": [{"Date": p["date_soins"], "Patient": p["patient"], "Famille": p["famille"], "Acte": p["acte"], "Centre": p["centre_executant"],
                         "Medecin": p["medecin"], "Reclame": int(p["reclame"]), "Rembourse": int(p["rembourse"])} for p in prestations[:200]],
    })


# ------------------------------------------------------------------ statistiques de l'effectif par entreprise (sante/rafas_effectif.py)
def _source(i):
    return "Liste d'OREOLE" if i.get("source") == SOURCE_LISTE else "Gestionnaire"


def _charger_statistiques(idconvention, params):
    """Effectif retenu (le plus récent, ou celui choisi), effectif comparé (celui choisi ; d'office le précédent de même source, sinon le
    précédent), incorporations et retraits de l'exercice de la date de situation."""
    with connection.cursor() as cursor:
        convention, exercices, _liens_lus, ctx = _contexte(cursor, idconvention, dt.date.today())
        situation, imports = _situation(cursor, idconvention)
        if params.get("situation"):
            situation = next((i for i in imports if str(i["idimport"]) == str(params["situation"])), situation)
        if not situation:
            return convention, ctx, None, None, imports, None, {"Entreprises": [], "Total": 0}
        anterieurs = [i for i in imports if i["situation"] < situation["situation"]]
        choix = str(params.get("reference") or "")
        if choix == "aucun":
            reference_info = None
        elif choix:
            reference_info = next((i for i in imports if str(i["idimport"]) == choix and i["idimport"] != situation["idimport"]), None)
        else:
            memes = [i for i in anterieurs if i["source"] == situation["source"]]
            reference_info = (memes or anterieurs or [None])[-1]
        ctx.annee = situation["situation"].year
        effectif = [ctx.enrichir(b) for b in _beneficiaires(cursor, situation["idimport"])]
        reference = [ctx.enrichir(b) for b in _beneficiaires(cursor, reference_info["idimport"])] if reference_info else None
        details = (_une(cursor, "SELECT details FROM lephare_rafas_import WHERE idimport = %s", [situation["idimport"]]) or {}).get("details") or {}
        details = details if isinstance(details, dict) else json.loads(details or "{}")
        exercice = exercice_du_jour(exercices, situation["situation"])
        mouvements = _mouvements(cursor, exercice["idexercice"]) if exercice else []
    stats = statistiques(ctx, effectif, situation["situation"], reference=reference,
                         reference_info={"Date": reference_info["situation"]} if reference_info else None, mouvements=mouvements, details=details)
    stats["Exercice"] = {k: exercice[k] for k in ("idexercice", "rang", "date_effet", "date_echeance")} if exercice else None
    return convention, ctx, situation, reference_info, imports, exercice, stats


def statistiques_effectif(idconvention, params):
    convention, _ctx, situation, reference_info, imports, _exercice, stats = _charger_statistiques(idconvention, params)
    return _json({
        **stats, "Convention": {"idconvention": convention["idconvention"], "souscripteur": convention["souscripteur"]},
        "Situation": {"IdImport": situation["idimport"], "Date": situation["situation"], "Source": _source(situation), "Fichier": situation["fichier"]} if situation else None,
        "Reference": {"IdImport": reference_info["idimport"], "Date": reference_info["situation"], "Source": _source(reference_info)} if reference_info else None,
        "Situations": [{"IdImport": i["idimport"], "Date": i["situation"], "Source": _source(i), "Lignes": i["lignes"]} for i in reversed(imports)],
        "AgeAu": f"31/12/{situation['situation'].year}" if situation else None,
    })


def export_statistiques(idconvention, params):
    """Classeur Excel des statistiques d'une entreprise (« entreprise », d'office la plus nombreuse) : (contenu, nom du fichier, entreprise)."""
    convention, _ctx, situation, reference_info, _imports, _exercice, stats = _charger_statistiques(idconvention, params)
    if not situation or not stats["Entreprises"]:
        raise ErreurRafas("Aucun effectif importé : importez le fichier des sinistres, puis la liste de l'effectif.")
    voulue = normaliser(params.get("entreprise"))
    e = next((x for x in stats["Entreprises"] if normaliser(x["Entreprise"]) == voulue), stats["Entreprises"][0])
    contenu = classeur_statistiques(convention, situation["situation"], e, {"Date": reference_info["situation"]} if reference_info else None)
    nom = re.sub(r"[^A-Za-z0-9 ._-]+", "", f"Statistiques effectif {e['Entreprise']} au {situation['situation']:%d-%m-%Y}.xlsx")
    return contenu, nom, e


# ------------------------------------------------------------------ fonds : appels, versements, honoraires
def fonds(idconvention, params):
    with connection.cursor() as cursor:
        c = _une(cursor, "SELECT * FROM lephare_rafas_convention WHERE idconvention = %s", [idconvention])
        if not c:
            raise ErreurRafas("Convention RAFAS introuvable.")
        exercices = _exercices(cursor, idconvention)
        e = next((x for x in exercices if str(x["idexercice"]) == str(params.get("exercice"))), None) or exercice_du_jour(exercices, dt.date.today())
        if not e:
            raise ErreurRafas("Aucun exercice.")
        liens = _liens(cursor, idconvention)
        resultat = situation_fonds(cursor, c, e, liens, entite=str(params.get("entite") or "").strip() or None)
        noms = [resultat["Entite"]] if resultat["Entite"] else resultat["Entites"]
        if colonnes_annulation(cursor):
            # Numéro de facture du prochain appel de chaque entité, attribué d'office à l'émission
            resultat["ProchainesFactures"] = {n: facture_proposee(cursor, idconvention, e["date_effet"].year, n, sum(
                1 for a in resultat["Appels"] if normaliser(a.get("entite")) == normaliser(n)) + 1) for n in noms}
        resultat["ReportANouveau"] = report_a_nouveau(cursor, c, exercices, e, liens, noms if resultat["EntitesSeparables"] else [None])
    resultat["Convention"] = {k: c[k] for k in ("idconvention", "souscripteur", "gestionnaire", "polices", "adresse", "representant", "code_garant",
                                                "composition_famille", "enfants_max")}
    resultat["ExercicesListe"] = [{"idexercice": x["idexercice"], "rang": x["rang"], "date_effet": x["date_effet"], "date_echeance": x["date_echeance"]} for x in exercices]
    return _json(resultat)


def report_a_nouveau(cursor, convention, exercices, exercice, liens, entites):
    """Solde de l'exercice précédent, par entité (None : toute la convention) : le « report à nouveau » du courrier du 1er appel de fonds
    2026 d'OREOLE (dépenses consolidées de l'exercice écoulé face à la provision reçue, dépassement en faveur du cabinet). Information et
    ligne de la lettre d'appel : il ne change pas la provision de l'exercice en cours ; un versement sur l'exercice précédent le solde."""
    precedents = [x for x in exercices if x["date_effet"] < exercice["date_effet"]]
    if not precedents:
        return None
    prec = precedents[-1]
    connues = liste_entites(prec["colleges"], convention["souscripteur"])
    if len(connues) <= 1 or entites == [None]:
        cibles = [None]
    else:
        cibles = [n for n in (entite_connue(e, connues) for e in entites if e) if n]
    lignes = []
    for nom in cibles:
        s = situation_fonds(cursor, convention, prec, liens, entite=nom, detail=False)
        if not s["Versements"] and not s["Depenses"]:
            continue
        lignes.append({"Entite": nom or (connues[0] if len(connues) == 1 else ""), "Solde": s["Solde"], "Depenses": s["Depenses"], "Versements": s["Versements"],
                       "HonorairesPreleves": sum(s["HonorairesPreleves"].values()), "MoisAvecDonnees": s["MoisAvecDonnees"], "DernierMois": s["DernierMois"]})
    if not lignes:
        return None
    return {"Exercice": {k: prec[k] for k in ("idexercice", "rang", "date_effet", "date_echeance")}, "ParEntite": lignes,
            "Solde": sum(l["Solde"] for l in lignes)}


def _exercice_de(cursor, idexercice):
    e = _une(cursor, """SELECT e.*, c.souscripteur FROM lephare_rafas_exercice e JOIN lephare_rafas_convention c ON c.idconvention = e.idconvention
                        WHERE e.idexercice = %s""", [idexercice])
    if not e:
        raise ErreurRafas("Exercice introuvable.")
    return e


def _numero(cursor, table, prefixe, annee):
    cursor.execute(f"LOCK TABLE {table} IN SHARE ROW EXCLUSIVE MODE")
    motif = f"{prefixe}-{annee}-"
    dernier = _une(cursor, f"SELECT MAX(SUBSTRING(numero FROM %s)::int) AS n FROM {table} WHERE numero LIKE %s", [rf"^{re.escape(motif)}(\d+)$", motif + "%"])
    return f"{motif}{((dernier or {}).get('n') or 0) + 1:03d}"


def _entite_saisie(cursor, e, valeur, quoi):
    """Entité d'un appel de fonds, d'un versement ou d'une facture de l'exercice e : obligatoire quand ses collèges relèvent de plusieurs
    entités ; sinon l'entité unique."""
    colleges = _lignes(cursor, "SELECT code, libelle FROM lephare_rafas_college WHERE idexercice = %s ORDER BY ordre, idcollege", [e["idexercice"]])
    entites = liste_entites(annoter_entites(colleges, _liens(cursor, e["idconvention"])), e["souscripteur"])
    if len(entites) <= 1:
        return entites[0] if entites else ""
    nom = entite_connue(valeur, entites)
    if not nom:
        raise ErreurRafas(f"Entité inconnue sur cet exercice : {valeur}." if str(valeur or "").strip() else f"Choisissez l'entité {quoi}.")
    return nom


def base_appel(s, jour, actes="", stock=None, stock_au=None, rang=None, report=None, colleges_mois=None):
    """Consommation et situation du fonds sur lesquelles s'appuie un appel, gardées avec lui : historique de la demande, lettre d'appel,
    facture (collèges et familles de l'entité) et relevé de compte joint, au modèle d'OREOLE : règlements (appels de fonds de l'entité,
    encaissements et leur nature), dépenses de chaque collège mois par mois, provision disponible, coût moyen des dépenses mensuelles."""
    b = s["BudgetReel"] or s["Budget"]
    mois_appel = dt.date(jour.year, jour.month, 1).isoformat()
    premier = next((m["Mois"] for m in s["Mensuel"] if m["Depenses"] is not None), None)
    return _json({
        "Actes": actes, "Rang": rang, "Depenses": s["Depenses"], "NombreActes": sum(m["Actes"] or 0 for m in s["Mensuel"]),
        "MoisAvecDonnees": s["MoisAvecDonnees"], "PremierMois": premier, "DernierMois": s["DernierMois"],
        "Rythme": round(s["Rythme"]) if s["Rythme"] else None, "Appele": s["Appele"], "EnAttente": s["EnAttente"],
        # Honoraires prélevés sur la provision (réglés et sur_fonds), seuls retranchés de la provision disponible
        "Versements": s["Versements"], "HonorairesRegles": sum(s["HonorairesPreleves"].values()), "Solde": s["Solde"],
        "Seuil": s["Seuil"], "MontantAppel": s["MontantAppel"], "AppelConseille": s["AppelConseille"], "Cotisations": b["Cotisations"],
        "Enveloppe": b["Enveloppe"], "TauxEnveloppe": s["TauxEnveloppeReel"] if s["BudgetReel"] else s["TauxEnveloppe"],
        "FacturesEnStock": stock, "FacturesEnStockAu": stock_au, "Report": report,
        "Colleges": [{"Libelle": c["Libelle"], "Cotisation": c["Cotisation"], "Familles": c["FamillesApresMouvements"]} for c in s["Colleges"]],
        "Releve": [{k: h[k] for k in ("Mois", "Libelle", "DepensesMois", "Depenses", "Verse", "HonorairesRegles", "Provision")}
                   for h in s["Historique"] if h["Mois"] <= mois_appel and h["Appele"] is not None],
        "ReleveColleges": colleges_mois,
        "Reglements": [{"Rang": a["rang"], "Numero": a["numero"], "NumeroFacture": a.get("numero_facture") or "", "DateAppel": a["date_appel"],
                        "Entite": a.get("entite") or "", "Montant": int(a["montant"]), "Encaisse": int(a["verse"]),
                        "Versements": [{"Date": v["date_versement"], "Mode": v["mode"], "Banque": v["banque"], "Reference": v["reference"],
                                        "Montant": int(v["montant"])} for v in s["ListeVersements"] if v["idappel"] == a["idappel"]]}
                       for a in s["Appels"]],
    })


def creer_appel(idexercice, d, user):
    """Appel de fonds au souscripteur. Plusieurs entités : lignes [{entite, montant, actes}], un appel numéroté par entité, à la même date
    (l'écran envoie une entreprise à la fois : appel de fonds séparé pour chacune, une lettre par entreprise, demande du 2026-12-18) ; factures en stock
    à solder : une évaluation pour toute la lettre. Chaque appel garde sa base : consommation et situation du fonds de son entité à la date
    de l'appel. Migration 0249 : lignes[].numero_facture (vide, cas de l'écran : attribué d'office, unique parmi les appels non annulés), lignes[].report (report à
    nouveau du dépassement de l'exercice précédent, ligne de la lettre comme au 1er appel 2026 d'OREOLE, hors du montant appelé) ; même
    entité, même date et même montant qu'un appel non annulé : refusé (double saisie)."""
    jour = _date_saisie(d.get("date_appel"), "Date de l'appel") or dt.date.today()
    date_limite = _date_saisie(d.get("date_limite"), "Date limite")
    lignes = d.get("lignes") if isinstance(d.get("lignes"), list) and d.get("lignes") else [d]
    demandes = []
    for l in lignes:
        montant = _entier(l.get("montant"), "Montant", mini=0)
        if montant:
            demandes.append((str(l.get("entite") or "").strip(), montant, str(l.get("actes") or "").strip()[:300],
                             re.sub(r"\s+", "", str(l.get("numero_facture") or ""))[:60].upper(), str(l.get("report") or "").lower() in ("1", "true", "oui")))
    if not demandes:
        raise ErreurRafas("Montant de l'appel de fonds obligatoire.")
    stock = _entier(d.get("factures_stock"), "Factures en stock", mini=0) if d.get("factures_stock") not in (None, "") else None
    stock_au = _date_saisie(d.get("factures_stock_au"), "Factures en stock au") if stock else None
    objet = str(d.get("objet") or "Provision pour dépenses de santé")[:200]
    crees = []
    with transaction.atomic(), connection.cursor() as cursor:
        e = _exercice_de(cursor, idexercice)
        avec = colonnes_entite(cursor)
        annulation = colonnes_annulation(cursor)
        noms = [_entite_saisie(cursor, e, x[0], "de l'appel de fonds") if avec else "" for x in demandes]
        if len({normaliser(n) for n in noms}) < len(noms):
            raise ErreurRafas("Une entité figure deux fois dans l'appel de fonds." if avec else "Un seul montant par appel de fonds.")
        if avec:
            convention = _une(cursor, "SELECT * FROM lephare_rafas_convention WHERE idconvention = %s", [e["idconvention"]])
            exercices = _exercices(cursor, e["idconvention"])
            exercice = next(x for x in exercices if x["idexercice"] == e["idexercice"])
            liens = _liens(cursor, e["idconvention"])
            entites = liste_entites(exercice["colleges"], convention["souscripteur"])
            separables = len(entites) > 1
        actif = " AND NOT annule" if annulation else ""
        for nom, (_n, montant, actes, facture, report) in zip(noms, demandes):
            numero = _numero(cursor, "lephare_rafas_appel", PREFIXES["APPEL"], jour.year)
            existants = _lignes(cursor, f"SELECT numero, montant, date_appel{', entite' if avec else ''} FROM lephare_rafas_appel WHERE idexercice = %s{actif}",
                                [idexercice])
            existants = [x for x in existants if not avec or normaliser(x["entite"]) == normaliser(nom)]
            # Double saisie : même entité, même date, même montant
            double = next((x for x in existants if x["date_appel"] == jour and int(x["montant"]) == montant), None)
            if double:
                raise ErreurRafas(f"L'appel {double['numero']}{f' de {nom}' if nom else ''} du {jour.strftime('%d/%m/%Y')} porte déjà sur {_fr(montant)} : "
                                  "il n'est pas enregistré une seconde fois.")
            valeurs = [idexercice, numero, jour, objet, montant, date_limite, str(d.get("observations") or ""), getattr(user, "id", None)]
            if avec:
                rang = len(existants) + 1
                if annulation:
                    facture = facture or facture_proposee(cursor, e["idconvention"], e["date_effet"].year, nom, rang)
                    porte = _une(cursor, "SELECT numero FROM lephare_rafas_appel WHERE upper(numero_facture) = %s AND NOT annule", [facture.upper()])
                    if porte:
                        raise ErreurRafas(f"La facture n° {facture} est déjà celle de l'appel {porte['numero']} : changez le numéro.")
                s = situation_fonds(cursor, convention, exercice, liens, jour, nom, arrete=True)
                report_base = None
                if report:
                    r = report_a_nouveau(cursor, convention, exercices, exercice, liens, [nom] if separables else [None])
                    ligne = next((x for x in (r or {}).get("ParEntite", []) if not separables or normaliser(x["Entite"]) == normaliser(nom)), None)
                    if not ligne or ligne["Solde"] >= 0:
                        raise ErreurRafas(f"Aucun dépassement de l'exercice précédent à reporter{f' pour {nom}' if nom else ''}.")
                    report_base = {"Montant": -ligne["Solde"], "Depenses": ligne["Depenses"], "Versements": ligne["Versements"],
                                   "HonorairesPreleves": ligne["HonorairesPreleves"], "MoisAvecDonnees": ligne["MoisAvecDonnees"],
                                   "DernierMois": ligne["DernierMois"], "Du": r["Exercice"]["date_effet"], "Au": r["Exercice"]["date_echeance"],
                                   "Mois": len(mois_entre(r["Exercice"]["date_effet"], r["Exercice"]["date_echeance"]))}
                colleges = [c for c in exercice["colleges"] if not separables or normaliser(entite_de(c, convention["souscripteur"])) == normaliser(nom)]
                codes = {c["code"] for c in colleges}
                gestion = [k for k, l in liens.items() if l["college"] in codes] if separables else None
                mois = mois_entre(exercice["date_effet"], exercice["date_echeance"])
                base = base_appel(s, jour, actes, stock, stock_au, rang, report_base,
                                  _depenses_par_college(cursor, e["idconvention"], mois, gestion, liens, colleges, convention["souscripteur"], avant=jour))
                base["NumeroFacture"] = facture if annulation else ""
                base["Reglements"].append({"Rang": rang, "Numero": numero, "NumeroFacture": base["NumeroFacture"], "DateAppel": jour.isoformat(),
                                           "Entite": nom, "Montant": montant, "Encaisse": 0, "Versements": []})
                colonnes, extra = ("entite, base, numero_facture", [nom, json.dumps(base, ensure_ascii=False), facture]) if annulation \
                    else ("entite, base", [nom, json.dumps(base, ensure_ascii=False)])
                cursor.execute(f"""INSERT INTO lephare_rafas_appel (idexercice, numero, date_appel, objet, montant, date_limite, observations, idoperateur,
                                   {colonnes}) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb{', %s' if annulation else ''}) RETURNING idappel""",
                               valeurs + extra)
            else:
                cursor.execute("""INSERT INTO lephare_rafas_appel (idexercice, numero, date_appel, objet, montant, date_limite, observations, idoperateur)
                                  VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING idappel""", valeurs)
            crees.append({"IdAppel": cursor.fetchone()[0], "Numero": numero, "NumeroFacture": facture if avec and annulation else ""})
    return {"IdAppel": crees[0]["IdAppel"], "Numero": crees[0]["Numero"], "Crees": crees, **fonds(e["idconvention"], {"exercice": idexercice})}


TABLES_ENTITE = {"appel": ("lephare_rafas_appel", "idappel"), "versement": ("lephare_rafas_versement", "idversement"),
                 "honoraire": ("lephare_rafas_honoraire", "idhonoraire")}


def affecter_entite(nature, ident, d):
    """Entité d'un appel de fonds, d'un versement ou d'une facture enregistré sans elle (avant la migration 0248) ; les versements d'un appel
    suivent son entité."""
    table, cle = TABLES_ENTITE[nature]
    with transaction.atomic(), connection.cursor() as cursor:
        if not colonnes_entite(cursor):
            raise ErreurRafas("Séparer les entités demande la migration production 0248 (python manage.py migrate production).")
        l = _une(cursor, f"SELECT * FROM {table} WHERE {cle} = %s", [ident])
        if not l:
            raise ErreurRafas("Ligne introuvable.")
        if nature == "versement" and l["idappel"]:
            raise ErreurRafas("Ce versement suit l'entité de son appel de fonds.")
        e = _exercice_de(cursor, l["idexercice"])
        nom = _entite_saisie(cursor, e, d.get("entite"), "à affecter")
        cursor.execute(f"UPDATE {table} SET entite = %s WHERE {cle} = %s", [nom, ident])
        if nature == "appel":
            cursor.execute("UPDATE lephare_rafas_versement SET entite = %s WHERE idappel = %s", [nom, ident])
    return fonds(e["idconvention"], {"exercice": l["idexercice"]})


def instantane(table, cle, ident):
    """Ligne telle qu'enregistrée, pour le journal d'audit (valeurs avant une annulation ou une suppression)."""
    with connection.cursor() as cursor:
        l = _une(cursor, f"SELECT * FROM {table} WHERE {cle} = %s", [ident])
    if l and isinstance(l.get("base"), str):
        l["base"] = json.loads(l["base"] or "{}")
    return _json(l) if l else None


def supprimer_appel(idappel):
    """Avant la migration 0249 seulement : ensuite un appel de fonds s'annule avec un motif et reste dans l'historique."""
    with transaction.atomic(), connection.cursor() as cursor:
        if colonnes_annulation(cursor):
            raise ErreurRafas("Un appel de fonds ne se supprime pas : annulez-le avec un motif, il reste dans l'historique.")
        a = _une(cursor, "SELECT a.idexercice, e.idconvention FROM lephare_rafas_appel a JOIN lephare_rafas_exercice e ON e.idexercice = a.idexercice WHERE idappel = %s", [idappel])
        if not a:
            raise ErreurRafas("Appel de fonds introuvable.")
        if _une(cursor, "SELECT 1 AS x FROM lephare_rafas_versement WHERE idappel = %s LIMIT 1", [idappel]):
            raise ErreurRafas("Des versements sont rattachés à cet appel : supprimez-les d'abord.")
        cursor.execute("DELETE FROM lephare_rafas_appel WHERE idappel = %s", [idappel])
    return fonds(a["idconvention"], {"exercice": a["idexercice"]})


def _motif_annulation(d):
    motif = str(d.get("motif") or "").strip()
    if len(motif) < 5:
        raise ErreurRafas("Motif d'annulation obligatoire (5 caractères au moins).")
    return motif[:500]


def annuler_appel(idappel, d, user):
    """Annulation d'un appel de fonds (migration 0249) : gardé avec son motif, sa date et son opérateur, hors des calculs du fonds ; son
    numéro de facture redevient libre. Ses versements s'annulent d'abord."""
    motif = _motif_annulation(d)
    with transaction.atomic(), connection.cursor() as cursor:
        if not colonnes_annulation(cursor):
            raise ErreurRafas("L'annulation des appels de fonds demande la migration production 0249 (python manage.py migrate production).")
        a = _une(cursor, """SELECT a.idexercice, a.annule, e.idconvention FROM lephare_rafas_appel a JOIN lephare_rafas_exercice e ON e.idexercice = a.idexercice
                            WHERE a.idappel = %s FOR UPDATE OF a""", [idappel])
        if not a:
            raise ErreurRafas("Appel de fonds introuvable.")
        if a["annule"]:
            raise ErreurRafas("Cet appel de fonds est déjà annulé.")
        if _une(cursor, "SELECT 1 AS x FROM lephare_rafas_versement WHERE idappel = %s AND NOT annule LIMIT 1", [idappel]):
            raise ErreurRafas("Des versements sont rattachés à cet appel : annulez-les d'abord.")
        cursor.execute("""UPDATE lephare_rafas_appel SET annule = true, motif_annulation = %s, date_annulation = now(), operateur_annulation = %s
                          WHERE idappel = %s""", [motif, _operateur(user), idappel])
    return fonds(a["idconvention"], {"exercice": a["idexercice"]})


def annuler_versement(idversement, d, user):
    """Annulation d'un versement (migration 0249) : gardé avec son motif, hors de la provision reçue ; l'appel qu'il réglait redevient dû."""
    motif = _motif_annulation(d)
    with transaction.atomic(), connection.cursor() as cursor:
        if not colonnes_annulation(cursor):
            raise ErreurRafas("L'annulation des versements demande la migration production 0249 (python manage.py migrate production).")
        v = _une(cursor, """SELECT v.idexercice, v.annule, e.idconvention FROM lephare_rafas_versement v JOIN lephare_rafas_exercice e ON e.idexercice = v.idexercice
                            WHERE v.idversement = %s FOR UPDATE OF v""", [idversement])
        if not v:
            raise ErreurRafas("Versement introuvable.")
        if v["annule"]:
            raise ErreurRafas("Ce versement est déjà annulé.")
        cursor.execute("""UPDATE lephare_rafas_versement SET annule = true, motif_annulation = %s, date_annulation = now(), operateur_annulation = %s
                          WHERE idversement = %s""", [motif, _operateur(user), idversement])
        _rendre_prelevements(cursor, idversement)
    return fonds(v["idconvention"], {"exercice": v["idexercice"]})


def _lire_versement(d):
    montant = _entier(d.get("montant"), "Montant", mini=1)
    if not montant:
        raise ErreurRafas("Montant du versement obligatoire.")
    jour = _date_saisie(d.get("date_versement"), "Date du versement")
    if not jour:
        raise ErreurRafas("Date du versement obligatoire.")
    mode = str(d.get("mode") or "VIREMENT").upper()
    if mode not in MODES:
        raise ErreurRafas("Mode de versement inconnu.")
    return montant, jour, mode, str(d.get("reference") or "").strip()[:60]


def creer_versement(idexercice, d, user):
    """Versement du souscripteur ; prelever_frais : honoraires de gestion de l'entité prélevés sur ce versement (_prelever_frais), comme
    pour le premier versement saisi avec la convention."""
    montant, jour, mode, reference = _lire_versement(d)
    with transaction.atomic(), connection.cursor() as cursor:
        e = _exercice_de(cursor, idexercice)
        # Saisies simultanées du même versement : une à la fois par exercice
        cursor.execute("SELECT 1 FROM lephare_rafas_exercice WHERE idexercice = %s FOR UPDATE", [idexercice])
        idappel = _entier(d.get("idappel"), "Appel", mini=1) if d.get("idappel") else None
        idversement, entite = _inserer_versement(cursor, e, idappel, None, montant, jour, mode, reference, d, user)
        preleves = _prelever_frais(cursor, e, entite, jour, idversement, user) if _oui(d.get("prelever_frais")) else []
    r = fonds(e["idconvention"], {"exercice": idexercice})
    r["Preleves"] = preleves
    r["IdVersement"] = idversement
    return r


def _inserer_versement(cursor, e, idappel, entite_imposee, montant, jour, mode, reference, d, user):
    """Contrôles et écriture d'un versement de l'exercice e : appel réglé (reste à verser, entité de l'appel) ou entité du groupe, double
    saisie refusée. entite_imposee : entité déjà vérifiée (premier versement saisi avec la convention). Renvoie (idversement, entité)."""
    idexercice = e["idexercice"]
    avec = colonnes_entite(cursor)
    annulation = colonnes_annulation(cursor)
    actif = " AND NOT annule" if annulation else ""
    entite = ""
    if idappel:
        a = _une(cursor, f"""SELECT montant, COALESCE((SELECT SUM(montant) FROM lephare_rafas_versement WHERE idappel = %s{actif}), 0) AS verse
                             {", entite" if avec else ""}{", annule" if annulation else ""} FROM lephare_rafas_appel WHERE idappel = %s AND idexercice = %s""",
                 [idappel, idappel, idexercice])
        if not a:
            raise ErreurRafas("Appel de fonds introuvable dans cet exercice.")
        if a.get("annule"):
            raise ErreurRafas("Cet appel de fonds est annulé.")
        if montant > int(a["montant"]) - int(a["verse"]):
            raise ErreurRafas(f"Le versement dépasse le reste à verser de l'appel ({int(a['montant']) - int(a['verse']):,} F).".replace(",", " "))
        entite = a.get("entite") or ""
    elif avec:
        entite = entite_imposee if entite_imposee is not None else _entite_saisie(cursor, e, d.get("entite"), "du versement")
    # Double saisie : même entité payeuse (rattaché à un appel ou non), même date, même montant, même référence (ou même mode sans référence)
    for x in _lignes(cursor, f"""SELECT v.date_versement, v.montant, v.mode, v.reference, v.idappel{", v.entite" if avec else ""}
                                 FROM lephare_rafas_versement v WHERE v.idexercice = %s AND v.date_versement = %s AND v.montant = %s{actif}""",
                     [idexercice, jour, montant]):
        meme_origine = normaliser(x["entite"]) == normaliser(entite) if avec else True
        meme_piece = normaliser(x["reference"]) == normaliser(reference) if (reference or x["reference"]) else x["mode"] == mode
        if meme_origine and meme_piece:
            raise ErreurRafas(f"Ce versement de {_fr(montant)} du {jour.strftime('%d/%m/%Y')} est déjà enregistré"
                              + (f", référence {reference} : il n'est pas compté deux fois." if reference else
                                 " : il n'est pas compté deux fois. S'il s'agit d'un autre versement, indiquez sa référence."))
    valeurs = [idexercice, idappel, jour, montant, mode, reference, str(d.get("banque") or "")[:80],
               str(d.get("observations") or ""), getattr(user, "id", None)]
    if avec:
        cursor.execute("""INSERT INTO lephare_rafas_versement (idexercice, idappel, date_versement, montant, mode, reference, banque, observations,
                          idoperateur, entite) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING idversement""", valeurs + [entite])
    else:
        cursor.execute("""INSERT INTO lephare_rafas_versement (idexercice, idappel, date_versement, montant, mode, reference, banque, observations,
                          idoperateur) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING idversement""", valeurs)
    return cursor.fetchone()[0], entite


def supprimer_versement(idversement):
    """Avant la migration 0249 seulement : ensuite un versement s'annule avec un motif et reste dans l'historique."""
    with transaction.atomic(), connection.cursor() as cursor:
        if colonnes_annulation(cursor):
            raise ErreurRafas("Un versement ne se supprime pas : annulez-le avec un motif, il reste dans l'historique.")
        v = _une(cursor, """SELECT v.idexercice, e.idconvention FROM lephare_rafas_versement v JOIN lephare_rafas_exercice e ON e.idexercice = v.idexercice
                            WHERE idversement = %s""", [idversement])
        if not v:
            raise ErreurRafas("Versement introuvable.")
        cursor.execute("DELETE FROM lephare_rafas_versement WHERE idversement = %s", [idversement])
        _rendre_prelevements(cursor, idversement)
    return fonds(v["idconvention"], {"exercice": v["idexercice"]})


def creer_honoraire(idexercice, d, user):
    beneficiaire = str(d.get("beneficiaire") or "").upper()
    if beneficiaire not in ("COURTIER", "GESTIONNAIRE"):
        raise ErreurRafas("Bénéficiaire : courtier ou gestionnaire.")
    du, au = _date_saisie(d.get("periode_du"), "Période du"), _date_saisie(d.get("periode_au"), "Période au")
    if not du or not au or au < du:
        raise ErreurRafas("Période de facturation invalide.")
    montant = _entier(d.get("montant"), "Montant", mini=0)
    if montant is None:
        raise ErreurRafas("Montant obligatoire.")
    jour = _date_saisie(d.get("date_emission"), "Date d'émission") or dt.date.today()
    # Prélevée sur la provision du souscripteur (par défaut, comme avant la migration 0249) ou facturée à part
    sur_fonds = str(d.get("sur_fonds", True)).strip().lower() not in ("false", "0", "non", "none")
    with transaction.atomic(), connection.cursor() as cursor:
        e = _exercice_de(cursor, idexercice)
        cursor.execute("SELECT 1 FROM lephare_rafas_exercice WHERE idexercice = %s FOR UPDATE", [idexercice])
        avec = colonnes_entite(cursor)
        entite = _entite_saisie(cursor, e, d.get("entite"), "de la facture") if avec else ""
        saisi = str(d.get("numero") or "").strip()[:30]
        # Double saisie : même numéro de facture, ou même bénéficiaire, période et montant pour la même entité
        for x in _lignes(cursor, f"""SELECT numero, periode_du, periode_au, montant{", entite" if avec else ""} FROM lephare_rafas_honoraire
                                     WHERE idexercice = %s AND beneficiaire = %s""", [idexercice, beneficiaire]):
            if (saisi and normaliser(x["numero"]) == normaliser(saisi)) or (
                    x["periode_du"] == du and x["periode_au"] == au and int(x["montant"]) == montant and (not avec or normaliser(x["entite"]) == normaliser(entite))):
                raise ErreurRafas(f"Cette facture est déjà enregistrée : {x['numero']}.")
        numero = saisi or _numero(cursor, "lephare_rafas_honoraire", PREFIXES[beneficiaire], jour.year)
        valeurs = [idexercice, beneficiaire, numero, du, au, _entier(d.get("base") or 0, "Base"), _decimal(d.get("taux") or 0, "Taux", Decimal(0), Decimal(100)),
                   montant, jour, str(d.get("observations") or ""), getattr(user, "id", None)]
        if avec and colonnes_annulation(cursor):
            cursor.execute("""INSERT INTO lephare_rafas_honoraire (idexercice, beneficiaire, numero, periode_du, periode_au, base, taux, montant,
                              date_emission, observations, idoperateur, entite, sur_fonds) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                           valeurs + [entite, sur_fonds])
        elif avec:
            cursor.execute("""INSERT INTO lephare_rafas_honoraire (idexercice, beneficiaire, numero, periode_du, periode_au, base, taux, montant,
                              date_emission, observations, idoperateur, entite) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""", valeurs + [entite])
        else:
            cursor.execute("""INSERT INTO lephare_rafas_honoraire (idexercice, beneficiaire, numero, periode_du, periode_au, base, taux, montant,
                              date_emission, observations, idoperateur) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""", valeurs)
    return fonds(e["idconvention"], {"exercice": idexercice})


def regler_honoraire(idhonoraire, d):
    with transaction.atomic(), connection.cursor() as cursor:
        h = _une(cursor, """SELECT h.idexercice, e.idconvention FROM lephare_rafas_honoraire h JOIN lephare_rafas_exercice e ON e.idexercice = h.idexercice
                            WHERE idhonoraire = %s""", [idhonoraire])
        if not h:
            raise ErreurRafas("Facture introuvable.")
        paye = d.get("date_paiement")
        jour = _date(paye) if paye else None
        if paye and not jour:
            raise ErreurRafas("Date de règlement invalide.")
        mode = str(d.get("mode") or "").upper()
        if jour and mode not in MODES + (MODE_PRELEVEMENT,):
            raise ErreurRafas("Mode de règlement inconnu.")
        cursor.execute("UPDATE lephare_rafas_honoraire SET date_paiement = %s, mode = %s, reference = %s WHERE idhonoraire = %s",
                       [jour, mode if jour else "", str(d.get("reference") or "")[:60] if jour else "", idhonoraire])
    r = fonds(h["idconvention"], {"exercice": h["idexercice"]})
    # Règlement prélevé sur la provision qui la rend négative : signalé (la convention ne l'interdit pas), au journal par la réponse
    facture = next((x for x in r["Honoraires"] if x["idhonoraire"] == int(idhonoraire)), None)
    if jour and facture and facture.get("sur_fonds", True):
        ligne = next((x for x in r.get("ParEntite") or [] if normaliser(x["Entite"]) == normaliser(facture.get("entite"))), None) or r
        if ligne["Solde"] < 0:
            nom = f" de {ligne['Entite']}" if ligne.get("Entite") else ""
            r["Avertissement"] = f"Règlement prélevé sur la provision{nom} : dépassement de {_fr(-ligne['Solde'])}."
    return r


def supprimer_honoraire(idhonoraire):
    with transaction.atomic(), connection.cursor() as cursor:
        h = _une(cursor, """SELECT h.idexercice, h.date_paiement, e.idconvention FROM lephare_rafas_honoraire h
                            JOIN lephare_rafas_exercice e ON e.idexercice = h.idexercice WHERE idhonoraire = %s""", [idhonoraire])
        if not h:
            raise ErreurRafas("Facture introuvable.")
        if h["date_paiement"]:
            raise ErreurRafas("Facture réglée : annulez d'abord le règlement.")
        cursor.execute("DELETE FROM lephare_rafas_honoraire WHERE idhonoraire = %s", [idhonoraire])
    return fonds(h["idconvention"], {"exercice": h["idexercice"]})


# ------------------------------------------------------------------ suppression d'une convention
# Demande du 2026-12-18 : « permettre la suppression d'une convention RAFAS ». Droit rafas.delete, motif obligatoire, état d'avant au journal.
# Toutes les tables RAFAS dépendent de la convention (ON DELETE CASCADE) : exercices, collèges, fichiers du gestionnaire, bénéficiaires,
# prestations, appels, versements, factures, mouvements. Refusée tant que de l'argent y reste enregistré : versement non annulé, facture
# réglée (comme un contrat, supprimable seulement sans encaissement). La fiche du client du portefeuille n'est pas touchée.
def _quantite(n, singulier, pluriel=None):
    n = int(n or 0)
    return f"{n:,}".replace(",", " ") + " " + (singulier if n <= 1 else (pluriel or singulier + "s"))


def _bilan_suppression(cursor, idconvention):
    """(convention, effets, blocages) : ce que la suppression emporte et ce qui l'empêche."""
    convention = _une(cursor, "SELECT idconvention, souscripteur, polices, gestionnaire, idclient FROM lephare_rafas_convention WHERE idconvention = %s",
                      [idconvention])
    if not convention:
        raise ErreurRafas("Convention RAFAS introuvable.")
    actif = " AND NOT v.annule" if colonnes_annulation(cursor) else ""
    par_exercice = {t: f"JOIN lephare_rafas_exercice e ON e.idexercice = {t}.idexercice WHERE e.idconvention = %(c)s" for t in "avhm"}
    n = _une(cursor, f"""SELECT
        (SELECT COUNT(*) FROM lephare_rafas_exercice WHERE idconvention = %(c)s) AS exercices,
        (SELECT COUNT(*) FROM lephare_rafas_import WHERE idconvention = %(c)s) AS imports,
        (SELECT COUNT(*) FROM lephare_rafas_beneficiaire b JOIN lephare_rafas_import i ON i.idimport = b.idimport WHERE i.idconvention = %(c)s) AS beneficiaires,
        (SELECT COUNT(*) FROM lephare_rafas_prestation WHERE idconvention = %(c)s) AS prestations,
        (SELECT COUNT(*) FROM lephare_rafas_appel a {par_exercice['a']}) AS appels,
        (SELECT COUNT(*) FROM lephare_rafas_versement v {par_exercice['v']}) AS versements,
        (SELECT COUNT(*) FROM lephare_rafas_versement v {par_exercice['v']}{actif}) AS versements_actifs,
        (SELECT COALESCE(SUM(v.montant), 0) FROM lephare_rafas_versement v {par_exercice['v']}{actif}) AS montant_verse,
        (SELECT COUNT(*) FROM lephare_rafas_honoraire h {par_exercice['h']}) AS factures,
        (SELECT COUNT(*) FROM lephare_rafas_honoraire h {par_exercice['h']} AND h.date_paiement IS NOT NULL) AS factures_reglees,
        (SELECT COUNT(*) FROM lephare_rafas_mouvement m {par_exercice['m']}) AS mouvements""", {"c": idconvention})
    blocages = []
    if n["versements_actifs"]:
        blocages.append(f"{_fr(n['montant_verse'])} reçus du souscripteur ({_quantite(n['versements_actifs'], 'versement')}) : "
                        "annulez d'abord ces versements dans l'onglet Fonds et honoraires.")
    if n["factures_reglees"]:
        blocages.append(f"{_quantite(n['factures_reglees'], 'facture réglée', 'factures réglées')} : retirez d'abord le règlement de ces factures "
                        "dans l'onglet Fonds et honoraires.")
    effets = [f"La convention et {'son exercice' if n['exercices'] <= 1 else 'ses ' + _quantite(n['exercices'], 'exercice')}, "
              "avec leurs collèges, cotisations et barèmes."]
    if n["imports"]:
        fichiers = _quantite(n["imports"], "fichier du gestionnaire", "fichiers du gestionnaire")
        effectif = _quantite(n["beneficiaires"], "ligne d'effectif", "lignes d'effectif")
        effets.append(f"{fichiers} : {effectif}, {_quantite(n['prestations'], 'prestation')}.")
    if n["appels"]:
        effets.append(f"{_quantite(n['appels'], 'appel de fonds', 'appels de fonds')}.")
    if n["versements"]:
        effets.append(f"{_quantite(n['versements'], 'versement annulé', 'versements annulés')}.")
    if n["factures"]:
        effets.append(f"{_quantite(n['factures'], 'facture')} d'honoraires et de commission, retirées du chiffre d'affaires du cabinet.")
    if n["mouvements"]:
        effets.append(f"{_quantite(n['mouvements'], 'incorporation ou retrait', 'incorporations et retraits')} de familles.")
    if convention["idclient"]:
        effets.append("La fiche du client reste dans le portefeuille.")
    return convention, effets, blocages


def apercu_suppression_convention(idconvention):
    with connection.cursor() as cursor:
        convention, effets, blocages = _bilan_suppression(cursor, idconvention)
    return {"IdConvention": convention["idconvention"], "Souscripteur": convention["souscripteur"], "Polices": convention["polices"] or "",
            "Gestionnaire": convention["gestionnaire"] or "", "Supprimable": not blocages, "Effets": effets, "Blocages": blocages}


def resume_convention(idconvention):
    """État d'avant la suppression, pour le journal d'audit : convention, exercices, fichiers, appels, versements et factures (les lignes
    d'effectif et de prestations sont comptées, pas recopiées)."""
    with connection.cursor() as cursor:
        convention = _une(cursor, "SELECT * FROM lephare_rafas_convention WHERE idconvention = %s", [idconvention])
        if not convention:
            return None
        par_exercice = "FROM {t} x JOIN lephare_rafas_exercice e ON e.idexercice = x.idexercice WHERE e.idconvention = %s ORDER BY 1"
        resume = {
            "Convention": convention,
            "Exercices": _lignes(cursor, "SELECT idexercice, rang, date_effet, date_echeance FROM lephare_rafas_exercice WHERE idconvention = %s "
                                         "ORDER BY date_effet", [idconvention]),
            "Fichiers": _lignes(cursor, "SELECT idimport, nature, fichier, situation, mois_du, mois_au, lignes, montant, date_import, operateur "
                                        "FROM lephare_rafas_import WHERE idconvention = %s ORDER BY idimport", [idconvention]),
            "Appels": _lignes(cursor, "SELECT x.idappel, x.numero, x.date_appel, x.montant, x.entite, x.annule "
                                      + par_exercice.format(t="lephare_rafas_appel"), [idconvention]),
            "Versements": _lignes(cursor, "SELECT x.idversement, x.date_versement, x.montant, x.mode, x.reference, x.entite, x.annule, x.motif_annulation "
                                          + par_exercice.format(t="lephare_rafas_versement"), [idconvention]),
            "Factures": _lignes(cursor, "SELECT x.idhonoraire, x.numero, x.beneficiaire, x.entite, x.montant, x.date_emission, x.date_paiement "
                                        + par_exercice.format(t="lephare_rafas_honoraire"), [idconvention]),
        }
    return _json(resume)


def supprimer_convention(idconvention):
    with transaction.atomic(), connection.cursor() as cursor:
        cursor.execute("SELECT 1 FROM lephare_rafas_convention WHERE idconvention = %s FOR UPDATE", [idconvention])
        convention, _, blocages = _bilan_suppression(cursor, idconvention)
        if blocages:
            raise ErreurRafas("Suppression impossible : " + " ".join(blocages))
        cursor.execute("DELETE FROM lephare_rafas_convention WHERE idconvention = %s", [idconvention])
    return {"IdConvention": convention["idconvention"], "Souscripteur": convention["souscripteur"]}


# Chiffre d'affaires : la commission du courtier (factures COURTIER) est lue par production/chiffre_affaires.py (lire_rafas),
# rattachée à l'exercice où commence la période facturée


# ------------------------------------------------------------------ vues
def _reponse(fonction, *args, code=status.HTTP_200_OK):
    try:
        return Response(fonction(*args), status=code)
    except ErreurRafas as erreur:
        return Response({"error": str(erreur)}, status=status.HTTP_400_BAD_REQUEST)
    except DatabaseError as erreur:
        logger.exception("RAFAS : erreur de base")
        texte = str(erreur).split("\n")[0]
        if "lephare_rafas_mouvement" in texte and ("does not exist" in texte or "n'existe pas" in texte):
            texte = "Les incorporations et retraits RAFAS ne sont pas encore installés : appliquez la migration production 0226."
        elif "lephare_rafas" in texte and ("does not exist" in texte or "n'existe pas" in texte):
            texte = "Les tables RAFAS n'existent pas encore : appliquez la migration production 0218."
        return Response({"error": texte}, status=status.HTTP_400_BAD_REQUEST)


def _fichier(request):
    fichier = request.FILES.get("fichier")
    if not fichier:
        raise ErreurRafas("Joignez le classeur Excel du gestionnaire.")
    return fichier.read(), fichier.name


def _choix(request):
    brut = request.data.get("choix")
    try:
        return json.loads(brut) if isinstance(brut, str) and brut else (brut or {})
    except ValueError:
        raise ErreurRafas("Choix d'import illisible.")


@api_view(["GET", "POST"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
def vue_conventions(request):
    if request.method == "POST":
        return _reponse(enregistrer_convention, request.data, request.user, code=status.HTTP_201_CREATED)
    return _reponse(liste_conventions)


@api_view(["POST"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
@parser_classes([MultiPartParser, FormParser])
def vue_proposition(request):
    """POST /api/rafas/conventions/proposition/ : nouvelle convention proposée d'après un fichier du gestionnaire, sans écriture."""
    def executer():
        contenu, nom = _fichier(request)
        return proposer_convention(contenu, nom)
    return _reponse(executer)


@api_view(["GET", "PUT"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
def vue_convention(request, idconvention):
    if request.method == "PUT":
        return _reponse(enregistrer_convention, request.data, request.user, idconvention)
    return _reponse(lire_convention, idconvention)


@api_view(["GET", "DELETE"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
def vue_suppression_convention(request, idconvention):
    """GET : ce que la suppression emporterait, ou ce qui l'empêche ; DELETE : suppression définitive (droit rafas.delete, motif en
    en-tête X-Motif, état d'avant au journal d'audit)."""
    if request.method == "GET":
        return _reponse(apercu_suppression_convention, idconvention)
    # Le motif est exigé ici aussi : la garde le demande seulement quand le droit est déjà inscrit en base.
    if len(_motif(request)) < MOTIF_LONGUEUR_MIN:
        return Response({"error": "Motif obligatoire pour « Supprimer une convention RAFAS ».", "code": "motif_requis",
                         "droit": "rafas.delete", "libelle": "Supprimer une convention RAFAS"},
                        status=status.HTTP_428_PRECONDITION_REQUIRED)
    avant = resume_convention(idconvention)
    if avant:
        completer_audit(request, objet_type="rafas_convention", objet_id=str(idconvention), avant=avant,
                        description=f"Suppression de la convention RAFAS {avant['Convention']['souscripteur']}")
    return _reponse(supprimer_convention, idconvention)


@api_view(["POST"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
def vue_exercices(request, idconvention):
    if request.data.get("renouvellement"):
        return _reponse(renouveler, idconvention, request.data, code=status.HTTP_201_CREATED)
    return _reponse(enregistrer_exercice, idconvention, request.data, code=status.HTTP_201_CREATED)


@api_view(["PUT", "DELETE"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
def vue_exercice(request, idconvention, idexercice):
    if request.method == "DELETE":
        return _reponse(supprimer_exercice, idconvention, idexercice)
    return _reponse(enregistrer_exercice, idconvention, request.data, idexercice)


@api_view(["PUT"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
def vue_liens(request, idconvention):
    return _reponse(enregistrer_liens, idconvention, request.data.get("Liens"))


@api_view(["POST"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
@parser_classes([MultiPartParser, FormParser])
def vue_import_analyse(request, idconvention):
    def executer():
        contenu, nom = _fichier(request)
        return analyser_import(idconvention, contenu, nom)
    return _reponse(executer)


@api_view(["POST"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
@parser_classes([MultiPartParser, FormParser, JSONParser])
def vue_import(request, idconvention):
    def executer():
        contenu, nom = _fichier(request)
        r = importer(idconvention, contenu, nom, _choix(request), request.user)
        if r.get("AlertesFonds"):
            completer_audit(request, description="Import d'un relevé RAFAS - dépassement des fonds reçus : " + " ; ".join(
                f"{a['Entite'] or 'convention'} {_fr(a['Apres'])}" for a in r["AlertesFonds"]))
        return r
    return _reponse(executer, code=status.HTTP_201_CREATED)


@api_view(["DELETE"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
def vue_supprimer_import(request, idconvention, idimport):
    return _reponse(supprimer_import, idconvention, idimport)


@api_view(["GET"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
def vue_analyse(request, idconvention):
    return _reponse(charger_analyse, idconvention, request.query_params)


@api_view(["GET"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
def vue_effectif(request, idconvention):
    return _reponse(liste_effectif, idconvention, request.query_params)


@api_view(["GET"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
def vue_famille(request, idconvention, matricule):
    return _reponse(fiche_famille, idconvention, matricule)


@api_view(["GET"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
def vue_statistiques(request, idconvention):
    """GET /api/rafas/conventions/<id>/statistiques/?situation=&reference= : statistiques de l'effectif par entreprise ; &format=xlsx&entreprise= :
    classeur Excel d'une entreprise (droit rafas.view par la garde)."""
    if request.query_params.get("format") != "xlsx":
        return _reponse(statistiques_effectif, idconvention, request.query_params)
    try:
        contenu, nom, e = export_statistiques(idconvention, request.query_params)
    except (ErreurRafas, DatabaseError):
        return _reponse(export_statistiques, idconvention, request.query_params)
    journaliser(request=request, module="rafas", action="rafas.statistiques", objet_type="effectif_rafas", objet_id=str(idconvention),
                description=f"Export des statistiques de l'effectif RAFAS de {e['Entreprise']} ({e['Synthese']['Personnes']} personnes).")
    reponse = HttpResponse(contenu, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    reponse["Content-Disposition"] = f'attachment; filename="{nom}"'
    return reponse


@api_view(["GET"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
def vue_fonds(request, idconvention):
    return _reponse(fonds, idconvention, request.query_params)


@api_view(["POST"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
def vue_appels(request, idexercice):
    return _reponse(creer_appel, idexercice, request.data, request.user, code=status.HTTP_201_CREATED)


@api_view(["DELETE"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
def vue_appel(request, idappel):
    completer_audit(request, objet_type="rafas_appel", objet_id=str(idappel), avant=instantane("lephare_rafas_appel", "idappel", idappel))
    return _reponse(supprimer_appel, idappel)


@api_view(["POST"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
def vue_annulation_appel(request, idappel):
    """Annulation d'un appel de fonds avec motif (droit rafas.manage par la garde) ; journal : l'appel tel qu'il était."""
    avant = instantane("lephare_rafas_appel", "idappel", idappel)
    completer_audit(request, description=f"Annulation de l'appel de fonds RAFAS {(avant or {}).get('numero', idappel)}", objet_type="rafas_appel",
                    objet_id=str(idappel), avant=avant)
    return _reponse(annuler_appel, idappel, request.data, request.user)


@api_view(["POST"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
def vue_annulation_versement(request, idversement):
    """Annulation d'un versement avec motif (droit rafas.manage par la garde) ; journal : le versement tel qu'il était."""
    completer_audit(request, description="Annulation d'un versement RAFAS", objet_type="rafas_versement", objet_id=str(idversement),
                    avant=instantane("lephare_rafas_versement", "idversement", idversement))
    return _reponse(annuler_versement, idversement, request.data, request.user)


@api_view(["POST"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
def vue_versements(request, idexercice):
    return _reponse(creer_versement, idexercice, request.data, request.user, code=status.HTTP_201_CREATED)


@api_view(["DELETE"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
def vue_versement(request, idversement):
    completer_audit(request, objet_type="rafas_versement", objet_id=str(idversement), avant=instantane("lephare_rafas_versement", "idversement", idversement))
    return _reponse(supprimer_versement, idversement)


@api_view(["POST"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
def vue_honoraires(request, idexercice):
    return _reponse(creer_honoraire, idexercice, request.data, request.user, code=status.HTTP_201_CREATED)


@api_view(["POST"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
def vue_entite(request, nature, ident):
    """Entité d'un appel de fonds, d'un versement ou d'une facture enregistré sans elle (droit rafas.manage par la garde)."""
    return _reponse(affecter_entite, nature, ident, request.data)


@api_view(["POST"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
def vue_mouvements(request, idexercice):
    """Incorporation ou retrait de familles dans un collège de l'exercice (droit rafas.manage par la garde)."""
    return _reponse(creer_mouvement, idexercice, request.data, request.user, code=status.HTTP_201_CREATED)


@api_view(["GET"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
def vue_familles_college(request, idexercice):
    """Familles d'un collège de l'exercice, pour choisir celles à retirer (droit rafas.view par la garde)."""
    return _reponse(liste_familles_college, idexercice, request.query_params)


@api_view(["POST"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
def vue_annulation_mouvement(request, idmouvement):
    return _reponse(annuler_mouvement, idmouvement, request.data)


@api_view(["PUT", "DELETE"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
def vue_honoraire(request, idhonoraire):
    completer_audit(request, objet_type="rafas_honoraire", objet_id=str(idhonoraire), avant=instantane("lephare_rafas_honoraire", "idhonoraire", idhonoraire))
    if request.method == "DELETE":
        return _reponse(supprimer_honoraire, idhonoraire)
    return _reponse(regler_honoraire, idhonoraire, request.data)
