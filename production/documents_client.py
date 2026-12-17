"""
Carte d'identité d'un client (demandes du 2026-12-17 : « pour la partie client permettre le chargement de sa carte d'identité pour
remplir les champs concernés [...] la carte téléversée doit être visible après enregistrement », puis « à la création du client on
doit téléverser la carte d'identité »).

- La carte est lue dans le navigateur avant l'envoi (frontend/src/utils/lectureCarteIdentite.js) : nom, prénoms, n°, date et lieu
  de naissance, sexe remplissent la fiche ; le serveur ne garde que le fichier et les champs lus, pour mémoire.
- Exigée à la création d'une personne physique par les écrans de création (Clientèle, ajout rapide des devis) ; jamais par l'API,
  pour ne bloquer ni les imports ni les reprises. Recto et verso en fichiers séparés, PAR_CLIENT_MAX au plus.
- Fichier : PDF, JPEG ou PNG reconnu à son contenu, 10 Mo au plus, nom stocké sans donnée du client ; affiché dans l'application,
  jamais exécuté (pieces_jointes.reponse_fichier).

Droits (autorisations/garde.py) : consultation avec clients.view ; ajout avec clients.update, ou avec clients.create pour la fiche
que l'utilisateur vient de créer (stdclient.idoperateur posé à la création, customer/views.py) ; retrait avec clients.update, ou
par l'auteur du fichier avec clients.create.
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

from .documents_auto import _operateur, _verifier_fichier
from .models import DocumentClient, PieceJointe
from .pieces_jointes import fiche, reponse_fichier

AUTHENTIFICATION = [KnoxOrDemoTokenAuthentication, BasicAuthentication]
PAR_CLIENT_MAX = 6
LIBELLES = dict(DocumentClient.TYPES)
# Champs lus sur la carte gardés pour mémoire : texte court, rien d'autre
CHAMPS_LUS = {
    "numero", "nom", "prenoms", "dateNaissance", "lieuNaissance", "sexe", "nationalite", "dateExpiration", "dateDelivrance",
    "profession", "face", "source",
}
INDISPONIBLE = ("Les cartes d'identité ne sont pas encore installées sur ce serveur (migration production 0260) : "
                "la fiche client s'enregistre sans elles.")


def donnees_lues(brut):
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


def _client(idclient):
    """{idclient, idoperateur} de la fiche, 404 si elle n'existe pas."""
    with connection.cursor() as cur:
        cur.execute("SELECT idclient, idoperateur FROM stdclient WHERE idclient = %s", [idclient])
        ligne = cur.fetchone()
    if not ligne:
        raise Http404("Client introuvable.")
    return {"idclient": ligne[0], "idoperateur": ligne[1]}


def peut_ajouter(user, client):
    """Droit de modifier les clients, ou fiche créée par l'utilisateur lui-même (carte jointe à la création)."""
    if a_le_droit(user, "clients.update"):
        return True
    return a_le_droit(user, "clients.create") and client["idoperateur"] is not None and client["idoperateur"] == user.id


def peut_retirer(user, doc):
    """Droit de modifier les clients, ou fichier envoyé par l'utilisateur lui-même (erreur de fichier à la création)."""
    if a_le_droit(user, "clients.update"):
        return True
    return a_le_droit(user, "clients.create") and doc.idoperateur is not None and doc.idoperateur == user.id


def _ligne(doc):
    piece = fiche(doc.piece, "client")
    return {
        "Id": doc.pk,
        "IdClient": doc.idclient,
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


def _indisponible():
    return Response({"detail": INDISPONIBLE, "Documents": [], "Indisponible": True}, status=status.HTTP_503_SERVICE_UNAVAILABLE)


def _ajouter(request, client):
    if not peut_ajouter(request.user, client):
        return Response({"detail": "Ajout réservé au droit de modifier les clients, ou à l'auteur de la fiche."},
                        status=status.HTTP_403_FORBIDDEN)
    type_document = str(request.data.get("type") or DocumentClient.CARTE_IDENTITE).upper()
    if type_document not in LIBELLES:
        return Response({"detail": "Type de pièce inconnu."}, status=status.HTTP_400_BAD_REQUEST)
    fichier = request.FILES.get("fichier")
    if not fichier:
        return Response({"detail": "Aucun fichier reçu."}, status=status.HTTP_400_BAD_REQUEST)
    reconnu, erreur = _verifier_fichier(fichier)
    if erreur:
        return Response({"detail": erreur}, status=status.HTTP_400_BAD_REQUEST)
    type_mime, extension = reconnu
    if DocumentClient.objects.filter(idclient=client["idclient"]).count() >= PAR_CLIENT_MAX:
        return Response({"detail": f"{PAR_CLIENT_MAX} fichiers au plus par client : retirez d'abord une ancienne carte."},
                        status=status.HTTP_400_BAD_REQUEST)
    nom_original = posixpath.basename(str(fichier.name or "").replace("\\", "/"))[:200] or f"carte.{extension}"
    with transaction.atomic():
        piece = PieceJointe(nom_original=nom_original, type_fichier=type_mime, taille=fichier.size)
        # Nom stocké sans le nom d'origine (pas de donnée du client dans le chemin)
        piece.fichier.save(f"client_{uuid.uuid4().hex}.{extension}", fichier, save=False)
        piece.save()
        doc = DocumentClient.objects.create(idclient=client["idclient"], type_document=type_document, piece=piece,
                                            donnees=donnees_lues(request.data.get("donnees")),
                                            idoperateur=request.user.id, operateur=_operateur(request.user))
    return Response(_ligne(doc), status=status.HTTP_201_CREATED)


@api_view(["GET", "POST"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
@parser_classes([MultiPartParser, FormParser, JSONParser])
def documents_client(request, idclient):
    """GET /api/clients/<idclient>/pieces-identite/ : cartes du client ; POST (multipart : fichier, donnees) : ajout."""
    client = _client(idclient)
    try:
        if request.method == "POST":
            return _ajouter(request, client)
        documents = DocumentClient.objects.filter(idclient=client["idclient"]).select_related("piece")
        return Response({"IdClient": client["idclient"], "Documents": [_ligne(d) for d in documents]})
    except DatabaseError:
        return _indisponible()


def _document(pk):
    try:
        doc = DocumentClient.objects.select_related("piece").filter(pk=pk).first()
    except DatabaseError:
        return None, _indisponible()
    if not doc:
        raise Http404("Carte introuvable.")
    return doc, None


@api_view(["GET"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
def fichier_document(request, pk):
    """GET /api/clients/pieces-identite/<pk>/fichier/ : le fichier, affiché dans l'application."""
    doc, erreur = _document(pk)
    return erreur or reponse_fichier(doc.piece)


@api_view(["DELETE"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
def retirer_document(request, pk):
    """DELETE /api/clients/pieces-identite/<pk>/ : carte retirée avec son fichier."""
    doc, erreur = _document(pk)
    if erreur:
        return erreur
    if not peut_retirer(request.user, doc):
        return Response({"detail": "Retrait réservé au droit de modifier les clients."}, status=status.HTTP_403_FORBIDDEN)
    with transaction.atomic():
        piece = doc.piece
        doc.delete()
        if not piece.documents_client.exists() and not piece.documents_auto.exists():
            piece.delete()
    return Response(status=status.HTTP_204_NO_CONTENT)
