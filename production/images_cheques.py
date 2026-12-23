"""
Image des chèques (demande du 2026-12-23 : « pour partout les chèques sont utilisés implémenter la possibilité de téléverser le
chèque »).

Photo ou PDF du chèque (une seule face utile : pas de verso), rattaché à l'enregistrement qui porte le chèque dans son circuit (origine) :
- prime : chèque du portefeuille (stdcheque), saisi au guichet, à l'échéancier ou au réencaissement ;
- ristourne : chèque du cabinet qui rembourse une ristourne (pièce de caisse négative, stdencaissement) ;
- commission : chèque de commission préenregistré (std_cheque_commission) ;
- reglement-commission : chèque saisi directement à l'encaissement d'une commission (std_paiement_commission) ;
- reversement : chèque du cabinet qui paie un bordereau de reversement (stdreversementcompagnie) ;
- apporteur : chèque d'un règlement d'apporteur (lephare_reglement_apporteur) ;
- rafas : chèque d'un versement de fonds RAFAS (lephare_rafas_versement).

Un même chèque (même famille, même banque, même n° sans espaces, ponctuation, casse ni zéros de tête) qui règle plusieurs
enregistrements montre partout la même image (colonne cle, posée à l'envoi) ; une image reste aussi attachée à son
enregistrement (idobjet) quand le n° est corrigé ensuite. Un chèque de caisse supprimé puis ressaisi (correction d'un
encaissement) retrouve ainsi ses images.

Jamais exigée : aucune saisie n'attend l'image. Fichier : PDF, JPEG ou PNG reconnu à son contenu, 10 Mo au plus (photo allégée
dans le navigateur), une image par chèque (remplacer=1 à l'envoi : la nouvelle prend la place de l'ancienne), nom stocké sans donnée du client ; affiché dans l'application, jamais exécuté.

Droits (autorisations/garde.py, _image_cheque) : ceux du circuit. Consultation avec le droit de lecture, ajout avec celui de la
saisie ; retrait par l'auteur de l'image avec le droit de la saisie, ou par le responsable du circuit.
"""
import posixpath
import re
import uuid
from collections import namedtuple

from django.db import DatabaseError, connection, transaction
from django.db.models import Q
from django.http import Http404
from rest_framework import permissions, status
from rest_framework.authentication import BasicAuthentication
from rest_framework.decorators import api_view, authentication_classes, parser_classes, permission_classes
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response

from autorisations.rbac import a_le_droit
from institutionnel.authentication import KnoxOrDemoTokenAuthentication

from .documents_auto import _operateur, _verifier_fichier
from .models import ImageCheque, PieceJointe
from .pieces_jointes import fiche, reponse_fichier

AUTHENTIFICATION = [KnoxOrDemoTokenAuthentication, BasicAuthentication]
IMAGES_MAX = 1  # le chèque n'a pas de verso (précision du 2026-12-23)
COMPTES_MAX = 1000
INDISPONIBLE = ("Les images des chèques ne sont pas encore installées sur ce serveur (migration production 0269) : "
                "le règlement s'enregistre sans elles.")

# table, identifiant, banque (texte), n° du chèque ; lecture, saisie, responsable
Origine = namedtuple("Origine", "famille table colonne banque numero lecture ajout responsable")
ORIGINES = {
    "prime": Origine("prime", "stdcheque", "idcheque", "idbanque::text", "numerocheque",
                     "encaissements.view", "encaissements.create", "encaissements.cancel"),
    "ristourne": Origine("ristourne", "stdencaissement", "idencaissement", "idbanque::text", "numerocheque",
                         "encaissements.view", "encaissements.create", "encaissements.cancel"),
    "commission": Origine("commission", "std_cheque_commission", "id", "idbanque::text", "numero",
                          "commissions.view", "commissions.validate", "commissions.cancel"),
    "reglement-commission": Origine("commission", "std_paiement_commission", "id", "idbanque::text", "reference_paiement",
                                    "commissions.view", "commissions.validate", "commissions.cancel"),
    "reversement": Origine("reversement", "stdreversementcompagnie", "idreversement", "idbanque::text", "numerocheque",
                           "reversements.view", "reversements.create", "reversements.validate"),
    "apporteur": Origine("apporteur", "lephare_reglement_apporteur", "idreglement", "idbanque::text", "reference",
                         "apporteurs.view", "apporteurs.payer", "apporteurs.cancel"),
    # Le versement RAFAS garde le nom de sa banque (pas d'identifiant)
    "rafas": Origine("rafas", "lephare_rafas_versement", "idversement", "banque", "reference",
                     "rafas.view", "rafas.manage", "rafas.manage"),
}


def droits_origine(origine):
    """{lecture, ajout} exigés par la garde pour ce circuit ; None pour une origine inconnue."""
    o = ORIGINES.get(str(origine or ""))
    return {"lecture": o.lecture, "ajout": o.ajout} if o else None


def cle_cheque(banque, numero):
    """Banque et n° réduits : « BA-197 4814 » = « ba1974814 », « 0001234 » = « 1234 » (comme views_finance.cle_reglement).
    Vide sans n° : l'image ne vaut alors que pour son enregistrement."""
    ref = re.sub(r"[^0-9A-Z]", "", str(numero or "").upper())
    ref = ref.lstrip("0") or ref
    if not ref:
        return ""
    banque = re.sub(r"[^0-9A-Z]", "", str(banque or "").upper())
    return f"{banque}:{ref}"[:120]


def _origine(nom):
    o = ORIGINES.get(str(nom or ""))
    if not o:
        raise Http404("Circuit de chèque inconnu.")
    return o


def _objets(origine, ids):
    """{id: cle} des enregistrements qui existent."""
    o = ORIGINES[origine]
    with connection.cursor() as cur:
        cur.execute(f"SELECT {o.colonne}, {o.banque}, {o.numero} FROM {o.table} WHERE {o.colonne} = ANY(%s)", [list(ids)])
        return {ligne[0]: cle_cheque(ligne[1], ligne[2]) for ligne in cur.fetchall()}


def _filtre(origine, idobjet, cle):
    """Images de ce chèque : celles de l'enregistrement, et celles du même chèque dans la même famille."""
    o = ORIGINES[origine]
    filtre = Q(origine=origine, idobjet=idobjet)
    if cle:
        filtre |= Q(cle=cle)
    return Q(famille=o.famille) & filtre


def peut_retirer(user, origine, image):
    o = ORIGINES[origine]
    if a_le_droit(user, o.responsable):
        return True
    return a_le_droit(user, o.ajout) and image.idoperateur is not None and image.idoperateur == user.id


def _ligne(image, user, origine):
    piece = fiche(image.piece, "cheque")
    return {
        "Id": image.pk,
        "Origine": image.origine,
        "IdObjet": image.idobjet,
        "Nom": piece.get("Nom"),
        "TypeFichier": piece.get("Type"),
        "Taille": piece.get("Taille"),
        "Date": image.date_creation.isoformat() if image.date_creation else None,
        "Operateur": image.operateur,
        "Disponible": piece.get("Disponible"),
        "Affichable": piece.get("Affichable"),
        "Retirable": peut_retirer(user, origine, image),
    }


def _indisponible():
    return Response({"detail": INDISPONIBLE, "Images": [], "Indisponible": True}, status=status.HTTP_503_SERVICE_UNAVAILABLE)


def _ajouter(request, origine, idobjet, cle):
    o = ORIGINES[origine]
    if not a_le_droit(request.user, o.ajout):
        return Response({"detail": "Ajout réservé au droit de saisir ce règlement."}, status=status.HTTP_403_FORBIDDEN)
    fichier = request.FILES.get("fichier")
    if not fichier:
        return Response({"detail": "Aucun fichier reçu."}, status=status.HTTP_400_BAD_REQUEST)
    reconnu, erreur = _verifier_fichier(fichier)
    if erreur:
        return Response({"detail": erreur}, status=status.HTTP_400_BAD_REQUEST)
    type_mime, extension = reconnu
    nom_original = posixpath.basename(str(fichier.name or "").replace("\\", "/"))[:200] or f"cheque.{extension}"
    with transaction.atomic():
        # Verrou de l'enregistrement : deux postes qui joignent en même temps ne dépassent pas IMAGES_MAX
        with connection.cursor() as cur:
            cur.execute(f"SELECT 1 FROM {o.table} WHERE {o.colonne} = %s FOR UPDATE", [idobjet])
        anciennes = list(ImageCheque.objects.select_related("piece").filter(_filtre(origine, idobjet, cle)))
        if len(anciennes) >= IMAGES_MAX:
            if str(request.data.get("remplacer") or "").strip().lower() not in ("1", "true", "oui"):
                return Response({"detail": "Ce chèque a déjà son image : remplacez-la."}, status=status.HTTP_400_BAD_REQUEST)
            if not all(peut_retirer(request.user, origine, i) for i in anciennes):
                return Response({"detail": "Remplacement réservé à l'auteur de l'image ou au responsable de ce circuit."},
                                status=status.HTTP_403_FORBIDDEN)
            _retirer_anciennes(anciennes)
        piece = PieceJointe(nom_original=nom_original, type_fichier=type_mime, taille=fichier.size)
        # Nom stocké sans le nom d'origine (pas de donnée du client dans le chemin)
        piece.fichier.save(f"cheque_{uuid.uuid4().hex}.{extension}", fichier, save=False)
        piece.save()
        image = ImageCheque.objects.create(origine=origine, famille=o.famille, idobjet=idobjet, cle=cle, piece=piece,
                                           idoperateur=request.user.id, operateur=_operateur(request.user))
    return Response(_ligne(image, request.user, origine), status=status.HTTP_201_CREATED)


def _retirer_anciennes(anciennes):
    """Images remplacées : lignes et pièces supprimées dans la transaction de l'envoi ; fichiers effacés seulement après sa validation
    (un envoi qui échoue garde l'ancienne image intacte)."""
    pieces = {i.piece_id: i.piece for i in anciennes}
    ImageCheque.objects.filter(pk__in=[i.pk for i in anciennes]).delete()
    for piece in pieces.values():
        if piece.images_cheque.exists():
            continue
        nom, stockage = piece.fichier.name, piece.fichier.storage
        PieceJointe.objects.filter(pk=piece.pk).delete()
        if nom:
            transaction.on_commit(lambda nom=nom, stockage=stockage: stockage.delete(nom))


@api_view(["GET", "POST"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
@parser_classes([MultiPartParser, FormParser, JSONParser])
def images(request, origine, idobjet):
    """GET /api/images-cheques/<origine>/<idobjet>/ : image du chèque ; POST (multipart : fichier, remplacer) : ajout ou remplacement."""
    _origine(origine)
    objets = _objets(origine, [idobjet])
    if idobjet not in objets:
        raise Http404("Règlement introuvable.")
    cle = objets[idobjet]
    try:
        if request.method == "POST":
            return _ajouter(request, origine, idobjet, cle)
        liste = ImageCheque.objects.filter(_filtre(origine, idobjet, cle)).select_related("piece")
        return Response({"Origine": origine, "IdObjet": idobjet, "Max": IMAGES_MAX,
                         "Images": [_ligne(i, request.user, origine) for i in liste]})
    except DatabaseError:
        return _indisponible()


@api_view(["GET"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
def comptes(request, origine):
    """GET /api/images-cheques/<origine>/comptes/?ids=1,2,3 : {id: nombre d'images} des enregistrements qui en ont (listes)."""
    _origine(origine)
    ids = sorted({int(x) for x in re.findall(r"\d+", str(request.query_params.get("ids") or ""))})[:COMPTES_MAX]
    if not ids:
        return Response({"Comptes": {}})
    return Response({"Comptes": {str(i): n for i, n in nombres_images(origine, ids).items()}})


def _image(origine, pk):
    _origine(origine)
    try:
        image = ImageCheque.objects.select_related("piece").filter(pk=pk, famille=ORIGINES[origine].famille).first()
    except DatabaseError:
        return None, _indisponible()
    if not image:
        raise Http404("Image introuvable.")
    return image, None


@api_view(["GET"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
def contenu(request, origine, pk):
    """GET /api/images-cheques/<origine>/fichiers/<pk>/contenu/ : le fichier, affiché dans l'application."""
    image, erreur = _image(origine, pk)
    return erreur or reponse_fichier(image.piece)


@api_view(["DELETE"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
def retirer(request, origine, pk):
    """DELETE /api/images-cheques/<origine>/fichiers/<pk>/ : image retirée avec son fichier."""
    image, erreur = _image(origine, pk)
    if erreur:
        return erreur
    if not peut_retirer(request.user, origine, image):
        return Response({"detail": "Retrait réservé à l'auteur de l'image ou au responsable de ce circuit."},
                        status=status.HTTP_403_FORBIDDEN)
    with transaction.atomic():
        piece = image.piece
        image.delete()
        if not piece.images_cheque.exists():
            piece.delete()
    return Response(status=status.HTTP_204_NO_CONTENT)


def nombres_images(origine, ids):
    """{id: nombre d'images} des enregistrements qui en ont ; {} si la table n'est pas installée."""
    o = ORIGINES[origine]
    objets = _objets(origine, ids)
    try:
        lignes = list(ImageCheque.objects.filter(Q(famille=o.famille) & (Q(origine=origine, idobjet__in=list(objets))
                                                                       | Q(cle__in={c for c in objets.values() if c})))
                      .values("origine", "idobjet", "cle"))
    except DatabaseError:
        return {}
    resultat = {}
    for idobjet, cle in objets.items():
        n = sum(1 for l in lignes if (l["origine"] == origine and l["idobjet"] == idobjet) or (cle and l["cle"] == cle))
        if n:
            resultat[idobjet] = n
    return resultat
