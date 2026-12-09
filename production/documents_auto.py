"""
Pièces réglementaires d'un véhicule Automobile mono (demande du 2026-12-09) : « pour la souscription ou le renouvellement
d'un contrat automobile [...] la carte grise du véhicule ; une visite technique en cours de validité lorsqu'elle est
exigée ; la preuve du paiement de la prime d'assurance [...] ces documents peuvent être en format photo ou pdf. je veux
que les fichiers uploadés puissent remplir certains champs de saisie si possible mais le téléchargement de ces fichiers ne
doit pas être un facteur bloquant ».

- La lecture des pièces (remplissage des champs du véhicule) se fait dans le navigateur, avant l'envoi
  (frontend/src/utils/lectureDocumentsAuto.js) ; le serveur ne garde que le fichier et les champs lus, pour mémoire.
- Les pièces sont rattachées au devis, donc au contrat qui en est issu ; aucune n'est exigée pour enregistrer ni pour
  confirmer le devis. Une pièce manquante s'ajoute plus tard, depuis le devis ou depuis la fiche du contrat.
- Fichier : PDF, JPEG ou PNG reconnu à son contenu, 10 Mo au plus ; affiché dans l'application, jamais exécuté
  (pieces_jointes.reponse_fichier).

Droits (autorisations/garde.py) : lecture du devis ou du contrat ; ajout avec le droit de modifier ou de créer les devis
(pièces envoyées à l'enregistrement d'un nouveau devis), ou de modifier les contrats ; retrait d'une pièce d'un devis non
confirmé avec devis.update (ou par son auteur avec devis.create), d'un contrat émis avec contrats.update.
"""
import json
import posixpath
import uuid

from django.db import DatabaseError, connection, transaction
from django.http import Http404
from rest_framework import permissions, status
from rest_framework.authentication import BasicAuthentication
from rest_framework.decorators import api_view, authentication_classes, parser_classes, permission_classes
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response

from autorisations.rbac import a_le_droit
from institutionnel.authentication import KnoxOrDemoTokenAuthentication

from .models import DocumentAuto, PieceJointe
from .pieces_jointes import fiche, reponse_fichier

AUTHENTIFICATION = [KnoxOrDemoTokenAuthentication, BasicAuthentication]
ID_PRODUIT_AUTO = 1
TAILLE_MAX = 10 * 1024 * 1024
PAR_TYPE_MAX = 6
LIBELLES = dict(DocumentAuto.TYPES)
# Signature du contenu -> (type MIME, extensions admises)
SIGNATURES = (
    (b"%PDF-", "application/pdf", ("pdf",)),
    (b"\xff\xd8\xff", "image/jpeg", ("jpg", "jpeg")),
    (b"\x89PNG\r\n\x1a\n", "image/png", ("png",)),
)
# Champs lus sur la pièce gardés pour mémoire : texte court, rien d'autre
CHAMPS_LUS = {
    "immatriculation", "chassis", "moteur", "marque", "modele", "genre", "energie", "puissance", "places", "chargeUtile",
    "cylindree", "dateMec", "numeroCarteGrise", "dateValidite", "dateVisite", "centre", "montant", "datePaiement",
    "reference", "mode", "source",
}
INDISPONIBLE = ("Les pièces Automobile ne sont pas encore installées sur ce serveur (migration production 0251) : "
                "le devis s'enregistre sans elles.")


def _devis(iddevis):
    with connection.cursor() as cur:
        cur.execute("""SELECT d.iddevis, d.idproduit, COALESCE(d.confirme, false),
                              EXISTS (SELECT 1 FROM stdcontrat c WHERE c.iddevis = d.iddevis)
                       FROM stddevis d WHERE d.iddevis = %s""", [iddevis])
        ligne = cur.fetchone()
    if not ligne:
        raise Http404("Devis introuvable.")
    return {"iddevis": ligne[0], "idproduit": ligne[1], "confirme": bool(ligne[2]), "contrat": bool(ligne[3])}


def _devis_du_contrat(idcontrat):
    with connection.cursor() as cur:
        cur.execute("SELECT iddevis FROM stdcontrat WHERE idcontrat = %s", [idcontrat])
        ligne = cur.fetchone()
    if not ligne or not ligne[0]:
        raise Http404("Contrat introuvable.")
    return _devis(ligne[0])


def _operateur(user):
    nom = (getattr(user, "name", "") or (user.get_full_name() if hasattr(user, "get_full_name") else "")
           or getattr(user, "email", "") or "")
    return str(nom)[:150]


def _donnees(brut):
    """Champs lus par le navigateur : dictionnaire de textes courts, clés connues seulement."""
    if isinstance(brut, str):
        try:
            brut = json.loads(brut) if brut.strip() else {}
        except ValueError:
            brut = {}
    if not isinstance(brut, dict):
        return {}
    propres = {}
    for cle, valeur in brut.items():
        if cle in CHAMPS_LUS and isinstance(valeur, (str, int, float)) and not isinstance(valeur, bool):
            texte = str(valeur).strip()[:100]
            if texte:
                propres[cle] = texte
    return propres


def _ligne(doc):
    piece = fiche(doc.piece, "devis")
    return {
        "Id": doc.pk,
        "IdDevis": doc.iddevis,
        "Type": doc.type_document,
        "Libelle": LIBELLES.get(doc.type_document, doc.type_document),
        "Nom": piece.get("Nom"),
        "TypeFichier": piece.get("Type"),
        "Taille": piece.get("Taille"),
        "Date": doc.date_creation.isoformat() if doc.date_creation else None,
        "Operateur": doc.operateur,
        "Donnees": doc.donnees or {},
        "Disponible": piece.get("Disponible"),
        "Affichable": piece.get("Affichable"),
    }


def _liste(devis):
    documents = DocumentAuto.objects.filter(iddevis=devis["iddevis"]).select_related("piece")
    return {"IdDevis": devis["iddevis"], "Confirme": devis["confirme"], "Documents": [_ligne(d) for d in documents]}


def _verifier_fichier(fichier):
    """(type MIME, extension) d'un fichier reconnu à son contenu, sinon message d'erreur."""
    if fichier.size > TAILLE_MAX:
        return None, "Fichier trop lourd : 10 Mo au plus."
    if not fichier.size:
        return None, "Fichier vide."
    extension = posixpath.splitext(str(fichier.name or "").lower())[1].lstrip(".")
    debut = fichier.read(8)
    fichier.seek(0)
    for signature, type_mime, extensions in SIGNATURES:
        if debut.startswith(signature):
            if extension not in extensions:
                extension = extensions[0]
            return (type_mime, extension), None
    return None, "Format non reconnu : photo (JPEG ou PNG) ou PDF uniquement."


def _ajouter(request, devis):
    if devis["idproduit"] != ID_PRODUIT_AUTO:
        return Response({"detail": "Les pièces du véhicule ne concernent que l'Automobile."}, status=status.HTTP_400_BAD_REQUEST)
    type_document = str(request.data.get("type") or "").upper()
    if type_document not in LIBELLES:
        return Response({"detail": "Type de pièce inconnu."}, status=status.HTTP_400_BAD_REQUEST)
    fichier = request.FILES.get("fichier")
    if not fichier:
        return Response({"detail": "Aucun fichier reçu."}, status=status.HTTP_400_BAD_REQUEST)
    reconnu, erreur = _verifier_fichier(fichier)
    if erreur:
        return Response({"detail": erreur}, status=status.HTTP_400_BAD_REQUEST)
    type_mime, extension = reconnu
    if DocumentAuto.objects.filter(iddevis=devis["iddevis"], type_document=type_document).count() >= PAR_TYPE_MAX:
        return Response({"detail": f"{LIBELLES[type_document]} : {PAR_TYPE_MAX} fichiers au plus."},
                        status=status.HTTP_400_BAD_REQUEST)
    nom_original = posixpath.basename(str(fichier.name or "").replace("\\", "/"))[:200] or f"piece.{extension}"
    with transaction.atomic():
        piece = PieceJointe(nom_original=nom_original, type_fichier=type_mime, taille=fichier.size)
        # Nom stocké sans le nom d'origine (pas de donnée du client dans le chemin)
        piece.fichier.save(f"auto_{uuid.uuid4().hex}.{extension}", fichier, save=False)
        piece.save()
        doc = DocumentAuto.objects.create(iddevis=devis["iddevis"], type_document=type_document, piece=piece,
                                          donnees=_donnees(request.data.get("donnees")),
                                          idoperateur=request.user.id, operateur=_operateur(request.user))
    return Response(_ligne(doc), status=status.HTTP_201_CREATED)


def peut_consulter(user, devis):
    """Pièce d'un devis : droit de consulter les devis ; pièce d'un devis devenu contrat : celui des contrats suffit."""
    return a_le_droit(user, "devis.view") or (devis["contrat"] and a_le_droit(user, "contrats.view"))


def peut_retirer(user, devis, doc):
    """Contrat émis : droit de modifier les contrats. Devis : droit de modifier les devis, ou pièce envoyée par
    l'utilisateur lui-même (droit de créer les devis)."""
    if devis["confirme"]:
        return a_le_droit(user, "contrats.update")
    return a_le_droit(user, "devis.update") or (a_le_droit(user, "devis.create") and doc.idoperateur == user.id)


def _indisponible():
    return Response({"detail": INDISPONIBLE, "Documents": [], "Indisponible": True}, status=status.HTTP_503_SERVICE_UNAVAILABLE)


@api_view(["GET", "POST"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
@parser_classes([MultiPartParser, FormParser, JSONParser])
def documents_devis(request, iddevis):
    """GET /api/auto/documents/devis/<iddevis>/ : pièces du véhicule ; POST (multipart : type, fichier, donnees) : ajout."""
    devis = _devis(iddevis)
    try:
        if request.method == "POST":
            return _ajouter(request, devis)
        return Response(_liste(devis))
    except DatabaseError:
        return _indisponible()


@api_view(["GET", "POST"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
@parser_classes([MultiPartParser, FormParser, JSONParser])
def documents_contrat(request, idcontrat):
    """GET /api/auto/documents/contrat/<idcontrat>/ : pièces du devis d'origine du contrat ; POST : pièce ajoutée après
    l'émission (preuve de paiement reçue plus tard, visite technique renouvelée...)."""
    devis = _devis_du_contrat(idcontrat)
    try:
        if request.method == "POST":
            return _ajouter(request, devis)
        return Response(_liste(devis))
    except DatabaseError:
        return _indisponible()


@api_view(["GET"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
def fichier_document(request, pk):
    """GET /api/auto/documents/<pk>/fichier/ : le fichier, affiché dans l'application."""
    try:
        doc = DocumentAuto.objects.select_related("piece").filter(pk=pk).first()
    except DatabaseError:
        return _indisponible()
    if not doc:
        raise Http404("Pièce introuvable.")
    if not peut_consulter(request.user, _devis(doc.iddevis)):
        return Response({"detail": "Pièce d'un devis : consultation réservée au droit de consulter les devis."},
                        status=status.HTTP_403_FORBIDDEN)
    return reponse_fichier(doc.piece)


@api_view(["DELETE"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
def retirer_document(request, pk):
    """DELETE /api/auto/documents/<pk>/ : pièce retirée avec son fichier. Devis confirmé (contrat émis) : droit de
    modifier les contrats."""
    try:
        doc = DocumentAuto.objects.select_related("piece").filter(pk=pk).first()
    except DatabaseError:
        return _indisponible()
    if not doc:
        raise Http404("Pièce introuvable.")
    devis = _devis(doc.iddevis)
    if not peut_retirer(request.user, devis, doc):
        return Response({"detail": "Contrat émis : retrait réservé au droit de modifier les contrats." if devis["confirme"]
                         else "Retrait réservé au droit de modifier les devis."}, status=status.HTTP_403_FORBIDDEN)
    with transaction.atomic():
        piece = doc.piece
        doc.delete()
        if not piece.documents_auto.exists():
            piece.delete()
    return Response(status=status.HTTP_204_NO_CONTENT)
