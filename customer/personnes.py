"""Recherche d'une personne par son nom, cliente ou non (demande du 2026-12-15) : « lorsqu'on tape le nom d'une personne le
système doit trouver cette personne quel que soit client ou pas du moment où le nom de cette personne figure sur une
condition particulière ou autre ».

Le répertoire ne montre que les souscripteurs. Sont cherchés en plus, dans les contrats et les devis en cours :
- les fiches archivées (assurés de listes importées, anciens prospects) ;
- l'assuré différent du souscripteur, toutes branches, et les assurés des listes IA et AFA (matricule = n° de client sur 20
  chiffres ; dans les autres branches le matricule n'est pas un n° de client) ;
- les affiliés Santé : assuré principal, conjoint, enfant ;
- les cotisants de la Retraite complémentaire et les bénéficiaires désignés (AFA) ;
- le conducteur Auto et l'assuré écrit sur le détail Transport ou Vie ;
- l'assuré et le souscripteur des certificats Transport.

Lecture seule. Une ligne par personne, avec les documents où elle figure. Un devis archivé n'est pas repris, les
consommations Santé non plus (secret médical).
"""
import re

from django.db import connection
from django.db.models import CharField, F, Func, Value
from django.db.models.functions import Coalesce, Concat, Upper
from django.utils import timezone

NOMBRE_PERSONNES = 30
NOMBRE_CITATIONS = 20
LETTRES_MINIMUM = 3

PRODUIT_AUTO, PRODUIT_IA, PRODUIT_TRANSPORT, PRODUIT_VIE = 1, 2, 6, 10
LIENS = {"A": "Assuré principal", "C": "Conjoint", "E": "Enfant"}
CIVILITES = {"M", "MR", "MME", "MLLE", "MONSIEUR", "MADAME", "MADEMOISELLE"}

# Même table en base (TRANSLATE) et en Python : accents retirés, ponctuation en espace, apostrophes supprimées
# (N'GUESSAN se trouve en tapant NGUESSAN). Pas d'extension unaccent sur les serveurs.
_ACCENTS = "àâäáãåçèéêëìíîïñòóôõöùúûüýÿÀÂÄÁÃÅÇÈÉÊËÌÍÎÏÑÒÓÔÕÖÙÚÛÜÝŸ"
_SIMPLES = "aaaaaaceeeeiiiinooooouuuuyyAAAAAACEEEEIIIINOOOOOUUUUYY"
_PONCTUATION = "-.,;:/()_ "
_APOSTROPHES = "'’‘`´"
_DEPUIS = _ACCENTS + _PONCTUATION + _APOSTROPHES
_VERS = _SIMPLES + " " * len(_PONCTUATION)
_TABLE = {ord(c): _VERS[i] if i < len(_VERS) else None for i, c in enumerate(_DEPUIS)}


def normaliser(texte):
    """Nom en majuscules sans accent ni ponctuation, mots séparés par une espace."""
    return " ".join(re.sub(r"[^0-9A-Z]+", " ", str(texte or "").translate(_TABLE).upper()).split())


def mots_cherches(texte):
    """Mots à retrouver (8 au plus), vide si la saisie n'a pas au moins 3 lettres (un n° de téléphone n'est pas un nom)."""
    mots = normaliser(texte).split()[:8]
    return mots if sum(c.isalpha() for mot in mots for c in mot) >= LETTRES_MINIMUM else []


def nom_normalise_orm():
    """Même normalisation pour une requête de l'ORM sur stdclient : nom et prénoms."""
    complet = Concat(F("Nom"), Value(" "), Coalesce(F("Prenoms"), Value("")), output_field=CharField())
    return Upper(Func(complet, Value(_DEPUIS), Value(_VERS), function="TRANSLATE", output_field=CharField()))


def _sql_normalise(expression):
    return "UPPER(TRANSLATE({}, '{}', '{}'))".format(expression, _DEPUIS.replace("'", "''"), _VERS)


def _contient(expression, mots):
    """Condition « chaque mot figure dans l'expression » et ses paramètres."""
    normalisee = _sql_normalise(expression)
    return " AND ".join([f"{normalisee} LIKE %s"] * len(mots)), [f"%{mot}%" for mot in mots]


def _matricule(id_client):
    return str(id_client).zfill(20)


def _jour(valeur):
    return valeur.date() if hasattr(valeur, "date") else valeur


# ---- lecture : mentions = {Nom, Naissance, IdClient, Role, Precision, IdContrat, IdDevis} ou une citation toute faite


def _mention(nom, role, naissance=None, id_client=None, precision="", id_contrat=None, id_devis=None, citation=None):
    return {"Nom": " ".join(str(nom or "").split()), "Naissance": _jour(naissance), "IdClient": id_client, "Role": role,
            "Precision": precision, "IdContrat": id_contrat, "IdDevis": id_devis, "Citation": citation}


def _fiches(cursor, mots):
    """(fiches par identifiant, correspondance fiche trouvée -> fiche à montrer : un doublon regroupé renvoie à sa référence)."""
    condition, parametres = _contient("CONCAT_WS(' ', cl.nom, cl.prenoms)", mots)
    cursor.execute(
        f"""SELECT cl.idclient, r.idclient, TRIM(CONCAT_WS(' ', r.nom, r.prenoms)), r.datenaissance, r.statut = 'A'
            FROM stdclient cl
            LEFT JOIN lephare_client_nettoyage n ON n.idclient = cl.idclient AND n.decision = 'regroupe'
            JOIN stdclient r ON r.idclient = COALESCE(n.idclient_reference, cl.idclient)
            WHERE cl.idclient <> 0 AND {condition}""", parametres)
    fiches, references = {}, {}
    for id_client, reference, nom, naissance, archivee in cursor.fetchall():
        references[id_client] = reference
        fiches[reference] = {"Nom": " ".join((nom or "").split()), "Naissance": _jour(naissance), "Archivee": bool(archivee)}
    return fiches, references


def _mentions_des_fiches(cursor, fiches, references):
    """Contrats et devis en cours où une fiche trouvée est assurée sans être le souscripteur ; devis des fiches archivées."""
    ids = list(references)
    if not ids:
        return []
    matricules = {_matricule(i): i for i in ids}
    mentions = []

    def ajouter(id_client, role, id_contrat=None, id_devis=None):
        fiche = fiches[references[id_client]]
        mentions.append(_mention(fiche["Nom"], role, fiche["Naissance"], references[id_client], id_contrat=id_contrat, id_devis=id_devis))

    cursor.execute("""SELECT c.idassure, c.idcontrat FROM stdcontrat c WHERE c.idassure = ANY(%s) AND c.idassure <> c.idclient
                      UNION SELECT d.idassure, c.idcontrat FROM stdcontratdetail d JOIN stdcontrat c ON c.idcontrat = d.idcontrat
                      WHERE d.idassure = ANY(%s) AND d.idassure <> c.idclient""", [ids, ids])
    for id_client, id_contrat in cursor.fetchall():
        ajouter(id_client, "Assuré", id_contrat=id_contrat)
    cursor.execute("""SELECT DISTINCT TRIM(d.matricule), c.idcontrat FROM stdcontratdetail d JOIN stdcontrat c ON c.idcontrat = d.idcontrat
                      WHERE c.idproduit IN (2, 10) AND TRIM(d.matricule) = ANY(%s)""", [list(matricules)])
    for matricule, id_contrat in cursor.fetchall():
        ajouter(matricules[matricule], "Assuré", id_contrat=id_contrat)

    cursor.execute("""SELECT v.idassure, v.iddevis FROM stddevis v WHERE v.idassure = ANY(%s) AND v.idassure <> v.idclient
                      AND NOT v.confirme AND NOT COALESCE(v.archive, FALSE)""", [ids])
    for id_client, id_devis in cursor.fetchall():
        ajouter(id_client, "Assuré", id_devis=id_devis)
    cursor.execute("""SELECT DISTINCT TRIM(d.matricule), v.iddevis FROM stddevisdetail d JOIN stddevis v ON v.iddevis = d.iddevis
                      WHERE v.idproduit IN (2, 10) AND TRIM(d.matricule) = ANY(%s) AND NOT v.confirme AND NOT COALESCE(v.archive, FALSE)""",
                   [list(matricules)])
    for matricule, id_devis in cursor.fetchall():
        ajouter(matricules[matricule], "Assuré", id_devis=id_devis)
    archivees = [i for i in ids if fiches[references[i]]["Archivee"]]
    if archivees:
        cursor.execute("""SELECT v.idclient, v.iddevis FROM stddevis v WHERE v.idclient = ANY(%s) AND NOT v.confirme
                          AND NOT COALESCE(v.archive, FALSE)""", [archivees])
        for id_client, id_devis in cursor.fetchall():
            ajouter(id_client, "Souscripteur", id_devis=id_devis)
    return mentions


def _mentions_ecrites(cursor, mots):
    """Noms écrits sur les contrats et les devis sans fiche client : Santé, Retraite, bénéficiaires, conducteurs, Transport."""
    mentions = []

    condition, parametres = _contient("CONCAT_WS(' ', a.nom, a.prenom)", mots)
    cursor.execute(f"""SELECT CONCAT_WS(' ', a.nom, a.prenom), a.datenaissance, a.lien, CONCAT_WS(' ', p.nom, p.prenom), a.datesortie, a.iddevis
                       FROM stdaffilie a LEFT JOIN stdadherent p ON p.idadherent = a.idadherent WHERE {condition}""", parametres)
    for nom, naissance, lien, principal, sortie, id_devis in cursor.fetchall():
        precision = [] if lien not in ("C", "E") or not (principal or "").strip() else [f"ayant droit de {' '.join(principal.split())}"]
        if sortie:
            precision.append(f"retiré le {_jour(sortie):%d/%m/%Y}")
        mentions.append(_mention(nom, LIENS.get(lien, "Assuré"), naissance, precision=", ".join(precision), id_devis=id_devis))

    condition, parametres = _contient("CONCAT_WS(' ', v.nom, v.prenoms)", mots)
    cursor.execute(f"SELECT CONCAT_WS(' ', v.nom, v.prenoms), v.iddevis FROM lephare_vie_cotisant v WHERE {condition}", parametres)
    mentions += [_mention(nom, "Cotisant", id_devis=id_devis) for nom, id_devis in cursor.fetchall()]

    condition, parametres = _contient("a.beneficiaires", mots)
    cursor.execute(f"""SELECT a.beneficiaires, TRIM(CONCAT_WS(' ', cl.nom, cl.prenoms)), a.iddevis FROM lephare_afa_assure a
                       LEFT JOIN stdclient cl ON cl.idclient = a.idclient WHERE {condition}""", parametres)
    mentions += [_mention(nom, "Bénéficiaire", precision=f"désigné par {assure}" if assure else "", id_devis=id_devis)
                 for nom, assure, id_devis in cursor.fetchall()]

    # Vie : l'assuré AFA a sa fiche (matricule sur 20 chiffres), il est trouvé par elle
    condition, parametres = _contient("d.conducteur", mots)
    for sql in (
        f"""SELECT d.conducteur, d.datenaicnd, c.idproduit, d.matricule, c.idcontrat, NULL
            FROM stdcontratdetail d JOIN stdcontrat c ON c.idcontrat = d.idcontrat
            WHERE c.idproduit IN (1, 6, 10) AND NOT (c.idproduit = 10 AND LENGTH(TRIM(COALESCE(d.matricule, ''))) = 20) AND {condition}""",
        f"""SELECT d.conducteur, d.datenaicnd, v.idproduit, d.matricule, NULL, v.iddevis
            FROM stddevisdetail d JOIN stddevis v ON v.iddevis = d.iddevis
            WHERE v.idproduit IN (1, 6, 10) AND NOT (v.idproduit = 10 AND LENGTH(TRIM(COALESCE(d.matricule, ''))) = 20)
              AND NOT v.confirme AND NOT COALESCE(v.archive, FALSE) AND {condition}""",
    ):
        cursor.execute(sql, parametres)
        for nom, naissance, produit, matricule, id_contrat, id_devis in cursor.fetchall():
            auto = produit == PRODUIT_AUTO
            plaque = " ".join(str(matricule or "").split()) if auto else ""
            mentions.append(_mention(nom, "Conducteur" if auto else "Assuré", naissance if auto else None,
                                     precision=f"véhicule {plaque}" if plaque else "", id_contrat=id_contrat, id_devis=id_devis))

    for colonne, role in (("assure", "Assuré"), ("nomsouscripteur", "Souscripteur")):
        condition, parametres = _contient(f"t.{colonne}", mots)
        cursor.execute(f"""SELECT t.{colonne}, t.numeropolice, COUNT(*), MIN(t.datecertificat), MAX(t.datecertificat),
                                  (ARRAY_AGG(t.referencecertificat ORDER BY t.datecertificat DESC NULLS LAST, t.idcertificat DESC))[1],
                                  cl.idclient, TRIM(CONCAT_WS(' ', cl.nom, cl.prenoms))
                           FROM stdcertificattransport t LEFT JOIN stdclient cl ON cl.idclient = t.idclienturanus AND cl.idclient <> 0
                           WHERE {condition} GROUP BY t.{colonne}, t.numeropolice, cl.idclient, cl.nom, cl.prenoms""", parametres)
        for nom, police, nombre, premier, dernier, reference, id_souscripteur, souscripteur in cursor.fetchall():
            reference = (reference or "").strip()
            precision = f"certificat {reference}".strip() if nombre == 1 else f"{nombre} certificats, le dernier {reference}".strip()
            mentions.append(_mention(nom, role, precision=precision, citation={
                "Type": "certificat", "Id": None, "Numero": (police or "").strip() or reference, "Branche": "TRANSPORT",
                "IdSouscripteur": id_souscripteur, "Souscripteur": souscripteur or "", "DateEffet": _jour(premier),
                "DateExpiration": _jour(dernier), "Statut": "", "Ordre": 0}))
    return mentions


def _statut(aujourdhui, effet, expiration, annule, resilie):
    if annule:
        return "Annulé"
    if resilie:
        return "Résilié"
    if effet and effet > aujourdhui:
        return "À venir"
    return "Échu" if expiration and expiration < aujourdhui else "En cours"


def _documents(cursor, mentions, aujourdhui):
    """Contrat ou devis en cours de chaque mention : ({idcontrat: citation}, {iddevis: citation}). Un devis confirmé est
    montré par son contrat."""
    id_contrats = list({m["IdContrat"] for m in mentions if m["IdContrat"]})
    id_devis = list({m["IdDevis"] for m in mentions if m["IdDevis"]})
    contrats, devis = {}, {}
    if not id_contrats and not id_devis:
        return contrats, devis
    cursor.execute("""
        SELECT c.idcontrat, c.iddevis, TRIM(c.numeropolice), p.libelleproduit, c.idclient, TRIM(CONCAT_WS(' ', cl.nom, cl.prenoms)),
               c.dateeffet, c.dateexpiration, a.codeavenant, COALESCE(c.idcontratannulation, 0) <> 0,
               a.codeavenant = 'RES' OR EXISTS (SELECT 1 FROM stdcontrat x JOIN stdavenant xa ON xa.idavenant = x.idavenant
                   WHERE x.numeropolice = c.numeropolice AND xa.codeavenant = 'RES' AND COALESCE(x.idcontratannulation, 0) = 0
                     AND x.dateeffet >= c.dateeffet AND x.dateeffet::date <= c.dateexpiration::date + 1)
        FROM stdcontrat c LEFT JOIN stdproduit p ON p.idproduit = c.idproduit LEFT JOIN stdclient cl ON cl.idclient = c.idclient
        LEFT JOIN stdavenant a ON a.idavenant = c.idavenant
        WHERE c.idcontrat = ANY(%s) OR c.iddevis = ANY(%s)""", [id_contrats, id_devis])
    for (id_contrat, id_origine, numero, branche, id_client, client, effet, expiration, avenant, annule, resilie) in cursor.fetchall():
        effet, expiration = _jour(effet), _jour(expiration)
        citation = {"Type": "contrat", "Id": id_contrat, "Numero": numero or "", "Branche": branche or "", "IdSouscripteur": id_client,
                    "Souscripteur": client or "", "DateEffet": effet, "DateExpiration": expiration,
                    "Statut": _statut(aujourdhui, effet, expiration, annule, resilie), "Ordre": id_contrat,
                    "Retrait": effet if avenant == "RET" else None}
        contrats[id_contrat] = citation
        if id_origine:
            devis[id_origine] = citation
    restants = [i for i in id_devis if i not in devis]
    if restants:
        cursor.execute("""
            SELECT v.iddevis, TRIM(v.numerodevis), p.libelleproduit, v.idclient, TRIM(CONCAT_WS(' ', cl.nom, cl.prenoms)), v.dateeffet, v.dateexpiration
            FROM stddevis v LEFT JOIN stdproduit p ON p.idproduit = v.idproduit LEFT JOIN stdclient cl ON cl.idclient = v.idclient
            WHERE v.iddevis = ANY(%s) AND NOT v.confirme AND NOT COALESCE(v.archive, FALSE)""", [restants])
        for identifiant, numero, branche, id_client, client, effet, expiration in cursor.fetchall():
            devis[identifiant] = {"Type": "devis", "Id": identifiant, "Numero": numero or "", "Branche": branche or "",
                                  "IdSouscripteur": id_client, "Souscripteur": client or "", "DateEffet": _jour(effet),
                                  "DateExpiration": _jour(expiration), "Statut": "Devis", "Ordre": identifiant}
    return contrats, devis


# ---- regroupement : sans base de données


def cle_nom(nom):
    """Mots du nom dans l'ordre alphabétique, civilité écartée : « KOFFI Awa » et « Mme AWA KOFFI » sont la même personne."""
    mots = normaliser(nom).split()
    return " ".join(sorted([m for m in mots if m not in CIVILITES] or mots))


def _rattacher(mentions, fiches):
    """{clé de personne: [mentions]}. Une mention sans fiche rejoint la personne du même nom née le même jour ; sans date de
    naissance d'un côté, seulement s'il n'y a qu'une personne de ce nom (deux homonymes ne sont jamais confondus)."""
    avec_fiche = {i: {"Nom": f["Nom"], "Naissance": f["Naissance"], "IdClient": i, "Archivee": f["Archivee"], "Mentions": []}
                  for i, f in fiches.items()}
    sans_fiche = []
    for m in mentions:
        (avec_fiche[m["IdClient"]]["Mentions"] if m["IdClient"] in avec_fiche else sans_fiche).append(m)
    par_nom = {}
    for p in avec_fiche.values():
        par_nom.setdefault(cle_nom(p["Nom"]), []).append(p)
    creees = {}
    # Les mentions datées d'abord : une mention sans date rejoint ensuite l'unique personne connue de ce nom
    for m in sorted(sans_fiche, key=lambda m: m["Naissance"] is None):
        nom = cle_nom(m["Nom"])
        memes = par_nom.setdefault(nom, [])
        choix = [p for p in memes if p["Naissance"] == m["Naissance"]]
        if len(choix) != 1:
            choix = memes if len(memes) == 1 and (memes[0]["Naissance"] is None or m["Naissance"] is None) else choix[:0]
        if choix:
            personne = choix[0]
            personne["Naissance"] = personne["Naissance"] or m["Naissance"]
        else:
            personne = creees.get((nom, m["Naissance"]))
            if personne is None:
                personne = creees[(nom, m["Naissance"])] = {"Nom": m["Nom"], "Naissance": m["Naissance"], "IdClient": None,
                                                            "Archivee": False, "Mentions": []}
                memes.append(personne)
        personne["Mentions"].append(m)
    return [p for memes in par_nom.values() for p in memes]


def _citations(personne, contrats, devis):
    """Documents où la personne figure, une ligne par police et par rôle (la période la plus récente), sans les contrats
    qu'elle a souscrits elle-même : ils sont dans son dossier."""
    retenues = {}
    nom = cle_nom(personne["Nom"]) if personne["Mentions"] else ""
    for m in personne["Mentions"]:
        document = m["Citation"] or contrats.get(m["IdContrat"]) or devis.get(m["IdDevis"])
        if not document:
            continue
        if not personne["Archivee"]:
            if personne["IdClient"] is not None and personne["IdClient"] == document["IdSouscripteur"]:
                continue
            if document["Souscripteur"] and cle_nom(document["Souscripteur"]) == nom:
                continue
        precision = m["Precision"]
        if document.get("Retrait"):
            precision = ", ".join(filter(None, [precision, f"retiré le {document['Retrait']:%d/%m/%Y}"]))
        citation = {**document, "Role": m["Role"], "Precision": precision}
        cle = (document["Type"], document["Numero"] or document["Id"], m["Role"], m["Precision"])
        rang = (citation["DateEffet"] is not None, citation["DateEffet"], citation["Ordre"])
        if cle not in retenues or rang > retenues[cle][0]:
            retenues[cle] = (rang, citation)
    ordonnees = sorted((c for _, c in retenues.values()), reverse=True,
                       key=lambda c: (c["DateExpiration"].toordinal() if c["DateExpiration"] else 0, c["Ordre"]))
    return [{k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in c.items() if k not in ("Ordre", "Retrait")} for c in ordonnees]


def regrouper(mots, mentions, fiches, contrats, devis):
    """{Total, Personnes} : fiches archivées et personnes citées, celles dont le nom commence par la saisie en tête."""
    personnes = []
    for p in _rattacher(mentions, fiches):
        citations = _citations(p, contrats, devis)
        if not citations and not p["Archivee"]:
            continue
        personnes.append({"IdClient": p["IdClient"], "Archivee": p["Archivee"], "Nom": p["Nom"],
                          "DateNaissance": p["Naissance"].isoformat() if p["Naissance"] else None,
                          "Nombre": len(citations), "Citations": citations[:NOMBRE_CITATIONS]})
    saisie = " ".join(mots)

    def rang(p):
        nom = normaliser(p["Nom"])
        return (not nom.startswith(saisie), not nom.startswith(mots[0]), not p["Nombre"], nom, p["IdClient"] or 0)

    personnes.sort(key=rang)
    return {"Total": len(personnes), "Personnes": personnes[:NOMBRE_PERSONNES]}


def rechercher(texte):
    """Personnes dont le nom contient chaque mot tapé, dans n'importe quel ordre, accents et apostrophes indifférents."""
    mots = mots_cherches(texte)
    if not mots:
        return {"Total": 0, "Personnes": []}
    with connection.cursor() as cursor:
        fiches, references = _fiches(cursor, mots)
        mentions = _mentions_des_fiches(cursor, fiches, references) + _mentions_ecrites(cursor, mots)
        contrats, devis = _documents(cursor, mentions, timezone.localdate())
    return regrouper(mots, mentions, fiches, contrats, devis)
