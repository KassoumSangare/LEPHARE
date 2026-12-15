"""
Renouvellement d'une police Individuelle Accidents avec la liste Excel des assurés de la nouvelle période (demande du 2026-12-15 :
« permettre l'importation d'un fichier lors du renouvellement de la police, et ce renouvellement ne doit pas enregistrer les personnes en
doublon »).

- POST /api/renouvellement/<idcontrat>/fichier-ia/ (FichierExcel, DateEffet, DateExpiration) : fichier lu et comparé aux assurés de la
  police, rien n'est enregistré. Chaque personne est reconduite (au contrat), nouvelle, ou en double dans le fichier ; les assurés de la
  police que le fichier ne cite pas sont rendus à part : la page les décoche, l'utilisateur peut les garder.
- POST /api/renouvellement/<idcontrat>/ avec le même fichier (production/renouvellement.py) : le devis de renouvellement est créé comme
  d'habitude, puis la liste y est importée par l'import IA de l'écran (anti_doublons/importateur.py). Une personne du contrat garde sa
  fiche et sa ligne, aux capitaux et primes du fichier. Tout ou rien : une ligne refusée annule le devis.

La même reconnaissance (anti_doublons/appariement.py) sert à l'aperçu et à l'enregistrement. IA MINENE : pas de fichier, ses assurés et sa
prime viennent de la police Santé. Police individuelle (une seule personne, hors groupe) : pas de liste non plus.
"""

import os
import tempfile
from collections import Counter
from contextlib import contextmanager
from datetime import date
from types import SimpleNamespace

from django.db import DatabaseError, connection
from rest_framework import permissions, status
from rest_framework.decorators import api_view, authentication_classes, parser_classes, permission_classes
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response

from .anti_doublons.appariement import apparier, doublons_du_fichier, motif_a_verifier, personne_du_fichier, personnes_de_la_police
from .ia_montants_imposes import OFFRES_HORS_MONTANTS_GARDES
from .renouvellement import AUTHENTIFICATION, ID_PRODUIT_IA, ErreurRenouvellement, _contrat_base, _finaliser, _iso, _periode, _verifier_renouvelable

TAILLE_MAXIMALE = 5 * 1024 * 1024
EXTENSIONS = (".xlsx", ".xls")


def import_possible(base, personnes):
    """Liste d'assurés importable : police IA de groupe ou à plusieurs personnes, hors IA MINENE."""
    return (base["idproduit"] == ID_PRODUIT_IA and (bool(base["flotte"]) or len(personnes) > 1)
            and not any(p["IdOffre"] in OFFRES_HORS_MONTANTS_GARDES for p in personnes))


def marquer_doublons(personnes, objets):
    """Personne inscrite deux fois sur la police (même nom complet, même date de naissance) : signalée, la page la décoche."""
    doubles = {personnes[i]["Matricule"] for i in doublons_du_fichier(personnes)}
    for objet in objets:
        if objet["Matricule"] in doubles:
            objet["EnDouble"] = True


@contextmanager
def fichier_temporaire(fichier):
    """Chemin du fichier Excel envoyé, effacé ensuite."""
    extension = os.path.splitext(fichier.name or "")[1].lower()
    if extension not in EXTENSIONS:
        raise ErreurRenouvellement("Choisissez la liste des assurés au format Excel (.xlsx ou .xls).")
    if fichier.size > TAILLE_MAXIMALE:
        raise ErreurRenouvellement("Fichier trop volumineux (5 Mo au plus).")
    with tempfile.NamedTemporaryFile(delete=False, suffix=extension) as temporaire:
        for morceau in fichier.chunks():
            temporaire.write(morceau)
    try:
        yield temporaire.name
    finally:
        os.remove(temporaire.name)


def _conditions(personnes):
    """Offre, catégorie et réduction de la plupart des assurés de la police : celles des lignes du fichier qui n'en indiquent pas."""
    communes = Counter((p["IdOffre"], p["IdTarif"], p["TauxReduction"]) for p in personnes).most_common(1)
    offre, tarif, reduction = communes[0][0] if communes else (0, 0, 0)
    return {"IdOffre": offre, "IdTarif": tarif, "TauxReduction": reduction}


def _lire(chemin, id_offre):
    """(assurés du fichier, offre). Police reprise d'URANUS sans offre : offre groupe aux primes du fichier, sinon offre groupe au tarif."""
    from .import_assures import OFFRE_SPECIFIQUE_GROUPE, OFFRE_STANDARD_GROUPE, ValidationError, extraire_assures

    try:
        assures = extraire_assures(chemin, id_offre)
        if not id_offre:
            primes = assures and all((a.get("PrimeHT") or 0) > 0 for a in assures)
            id_offre = OFFRE_SPECIFIQUE_GROUPE if primes else OFFRE_STANDARD_GROUPE
            assures = extraire_assures(chemin, id_offre)
    except ValidationError as erreur:
        if "file format cannot be determined" in str(erreur) or "not a zip file" in str(erreur):
            raise ErreurRenouvellement("Ce fichier n'est pas un classeur Excel lisible : enregistrez la liste au format .xlsx.") from erreur
        raise ErreurRenouvellement(str(erreur)) from erreur
    if not assures:
        raise ErreurRenouvellement("Aucun assuré trouvé dans ce fichier.")
    return assures, id_offre


def comparer(assures, connues):
    """Personnes du fichier face aux assurés de la police (sans base de données) : {Personnes, Absents, EnDouble, Erreurs, TotalTtc}."""
    personnes = [personne_du_fichier(a) for a in assures]
    doublons = doublons_du_fichier(personnes)
    trouvees = apparier(personnes, connues, ecartees=doublons)
    lignes, erreurs, total = [], [], 0
    for i, (assure, p) in enumerate(zip(assures, personnes)):
        connue, niveau = (connues[trouvees[i][0]], trouvees[i][1]) if i in trouvees else (None, None)
        naissance = min(p["Dates"] or (connue["Dates"] if connue else ()), default=None)
        statut = "DOUBLON" if i in doublons else "RECONDUIT" if connue else "NOUVEAU"
        if statut != "DOUBLON":
            total += assure.get("PrimeTTC") or 0
            if not naissance:
                erreurs.append(f"{p['Nom']} : date de naissance manquante.")
        lignes.append({
            "Assure": p["Nom"], "DateNaissance": _iso(naissance), "Statut": statut, "Matricule": connue["Matricule"] if connue else "",
            "Motif": motif_a_verifier(p, connue, niveau) if connue else "", "PrimeTtc": float(assure.get("PrimeTTC") or 0),
        })
    reconnues = {l["Matricule"] for l in lignes if l["Matricule"]}
    # Assuré inscrit deux fois sur la police : la ligne que le fichier n'a pas retrouvée est en double, pas absente
    police = sorted(connues, key=lambda c: c["Matricule"] not in reconnues)
    en_double = [police[i]["Matricule"] for i in doublons_du_fichier(police) if police[i]["Matricule"] not in reconnues]
    return {"Personnes": lignes, "Absents": [c["Matricule"] for c in connues if c["Matricule"] not in reconnues.union(en_double)],
            "EnDouble": en_double, "Erreurs": erreurs, "TotalTtc": float(total)}


@api_view(["POST"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
@parser_classes([MultiPartParser, FormParser])
def analyser_fichier(request, pk):
    """Aperçu, sans écriture : personnes reconduites, nouvelles, en double, et assurés de la police absents du fichier."""
    from .anti_doublons.importateur import _controler_entete

    try:
        fichier = request.FILES.get("FichierExcel")
        if not fichier:
            raise ErreurRenouvellement("Choisissez la liste Excel des assurés.")
        with fichier_temporaire(fichier) as chemin, connection.cursor() as cursor:
            base = _contrat_base(cursor, pk)
            _verifier_renouvelable(cursor, base)
            connues = personnes_de_la_police(cursor, base["numeropolice"])
            if not import_possible(base, connues):
                raise ErreurRenouvellement("Cette police ne se renouvelle pas avec une liste d'assurés.")
            effet, expiration = _periode(cursor, base, request.data.get("DateEffet"), request.data.get("DateExpiration"))
            assures, _offre = _lire(chemin, _conditions(connues)["IdOffre"])
            resultat = comparer(assures, connues)
            rapport = SimpleNamespace(avertissements=[])
            _controler_entete(assures[0].get("EnteteFichier") or {},
                              {"DateEffet": effet, "DateExpiration": expiration, "IdClient": base["idclient"], "IdAvenant": -1}, rapport)
        return Response({"Fichier": fichier.name, **resultat, "Avertissements": rapport.avertissements})
    except ErreurRenouvellement as erreur:
        return Response({"error": str(erreur)}, status=status.HTTP_400_BAD_REQUEST)
    except DatabaseError as erreur:
        return Response({"error": str(erreur).splitlines()[0][:300]}, status=status.HTTP_400_BAD_REQUEST)


def message_refus(rapport):
    """Motif du refus sans la trace de la base ; un même motif sur plusieurs lignes n'est dit qu'une fois."""
    if not rapport.erreurs:
        return (rapport.details_erreur or "Fichier illisible.").splitlines()[0]
    motifs = {}
    for erreur in rapport.erreurs:
        ligne, _sep, motif = str(erreur).splitlines()[0].partition("): ")
        for prefixe in ("Erreur lors de l'enregistrement de l'assuré: ", "Erreur lors de la création du devis: "):
            motif = motif.removeprefix(prefixe)
        motifs.setdefault(motif or ligne, []).append(f"{ligne})")
    motif, lignes = next(iter(motifs.items()))
    if len(lignes) == rapport.total_lignes > 1:
        return motif
    reste = len(rapport.erreurs) - 1
    return f"{lignes[0]} : {motif}" + (f" ({reste} autre(s) ligne(s) refusée(s))" if reste else "")


def importer_dans_le_devis(cursor, connues, id_devis, chemin, id_utilisateur):
    """Liste importée dans le devis de renouvellement qui vient d'être créé, dans la même transaction : une ligne refusée lève
    ErreurRenouvellement et rien n'est gardé. connues : assurés de la police renouvelée. Renvoie le bilan rendu à la page."""
    from .anti_doublons import ConfigurationImport, importer_assures_anti_doublons
    from .anti_doublons.rapport import ModeImport
    from .ia_montants_imposes import appliquer

    conditions = _conditions(connues)
    _assures, conditions["IdOffre"] = _lire(chemin, conditions["IdOffre"])
    cursor.execute("""SELECT idintermediaire, idcompagnie, idclient, idavenant, dateeffet::date, dateexpiration::date,
                             COALESCE(TRIM(numeropoliceconnexe), ''), COALESCE(TRIM(numeropolicecompagnie), '') FROM stddevis WHERE iddevis = %s""", [id_devis])
    intermediaire, compagnie, client, avenant, effet, expiration, connexe, police_compagnie = cursor.fetchone()
    config = ConfigurationImport(mode_import=ModeImport.METTRE_A_JOUR, verifier_hash_fichier=False, autoriser_reimport_meme_fichier=True,
                                 renouvellement=True)
    erreur, _id, rapport = importer_assures_anti_doublons(chemin, id_utilisateur, {
        "IdDevis": id_devis, "IdIntermediaire": intermediaire, "IdCompagnie": compagnie, "IdClient": client, "IdAvenant": avenant,
        "DateEffet": effet, "DateExpiration": expiration, "DateEmission": date.today(), "IdDuree": 0, "NumeroPoliceConnexe": connexe,
        "NumeroPoliceCompagnie": police_compagnie, **conditions,
    }, config)
    if erreur or rapport.erreurs:
        raise ErreurRenouvellement(f"Liste non importée, aucun devis créé. {message_refus(rapport)}")
    _finaliser(cursor, id_devis)
    appliquer(cursor, id_devis)
    cursor.execute("SELECT COALESCE(primettc, 0), (SELECT COUNT(*) FROM stddevisdetail x WHERE x.iddevis = d.iddevis) FROM stddevis d WHERE iddevis = %s",
                   [id_devis])
    prime_ttc, assures = cursor.fetchone()
    importes = {a.id_client for a in rapport.assures_mis_a_jour}
    contrat = {p["IdClient"] for p in connues}
    return {
        "Assures": assures, "Reconduits": len(importes & contrat), "Nouveaux": len(rapport.assures_nouveaux) + len(importes - contrat),
        "PrimeTtc": float(prime_ttc), "PrimeTtcFichier": rapport.totaux_fichier.get("prime_ttc") or 0, "Avertissements": rapport.avertissements,
    }
