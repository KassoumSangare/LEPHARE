from django.http.response import JsonResponse

from rest_framework import viewsets, filters
from rest_framework import permissions
from rest_framework.views import APIView
from rest_framework import status

from rest_framework.decorators import action
from rest_framework.response import Response
from django.shortcuts import get_object_or_404

from configuration_api.models import Profession, Qualite, SecteurActivite, StatutJuridique, Ville
from .activite import annotations_activite, dernieres_operations, dossier_client, synthese_commerciale
from .serializers import ClientSerializer
from .models import STATUT_ARCHIVE, Client, ClientNettoyage
from .personnes import mots_cherches, nom_normalise_orm, rechercher
from django.db.models import Case, IntegerField, OuterRef, Q, Subquery, Value, When
import re
import phonenumbers as pn
from core.views import ResultsOnlyPagination


def valid_email_address(email):
    regex = r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,7}\b"
    return re.fullmatch(regex, email)


def valid_phone_number(phone_candidate):
    national_number = ""
    try:
        z = pn.parse(phone_candidate, "CI")
    except pn.phonenumberutil.NumberParseException as error:
        national_number = ""
    else:
        if pn.is_valid_number(z):
            national_number = z.national_number
    return national_number


def identite_client(client):
    """Identité du client avec les libellés des référentiels (jamais leurs identifiants)."""

    def libelle(modele, identifiant):
        if not identifiant:
            return ""
        return modele.objects.filter(pk=identifiant).values_list("Libelle", flat=True).first() or ""

    # Même règle que l'écran (normalizeClient) : « F » ou « 0 » = personne morale
    entreprise = client.Particulier in ("F", "0")
    return {
        "id": client.IdClient,
        "entreprise": entreprise,
        "nom": (client.Nom or "").strip(),
        "prenoms": (client.Prenoms or "").strip(),
        "matricule": client.Matricule or client.numero_assure or "",
        "categorie": getattr(client.idtypeclient, "libelle_type", "") or "",
        "vip": client.Vip == "V",
        # Civilité d'une personne physique, type d'entreprise d'une personne morale
        "civilite": libelle(Qualite, client.IdQualite),
        "statut_juridique": libelle(StatutJuridique, client.IdStatutJuridique),
        "piece_identite": client.CniPat or "",
        "date_naissance": client.DateNaissance,
        "lieu_naissance": client.LieuNaissance or "",
        "telephone": client.Telephone or "",
        "mobile": client.Mobile or "",
        "fixe": client.Fixe or "",
        "fax": client.Fax or "",
        "email": client.Email or "",
        "adresse": client.Adresse1 or "",
        "adresse_complement": client.Adresse2 or "",
        "ville": libelle(Ville, client.IdVille),
        "code_postal": client.CodePostal or "",
        "profession": libelle(Profession, client.IdProfession),
        "secteur_activite": libelle(SecteurActivite, client.IdSecteurActivite),
        "responsable": client.Responsable or "",
        "fonction": client.Fonction or "",
        # Valeur par défaut du modèle quand aucun compte n'a été attribué
        "numero_compte": "" if client.NumeroCompte in (None, "", "XXXXXXX") else client.NumeroCompte,
        "rib": client.Rib or "",
        "exonere_taxes": bool(client.ExonereDeTaxes),
        "exonere_accessoires": bool(client.ExonereDeAccess),
    }


class ClientViewSet(viewsets.ModelViewSet):
    queryset = Client.objects.filter(~Q(IdClient=0)).order_by("Nom", "Prenoms")
    serializer_class = ClientSerializer
    filter_backends = [filters.SearchFilter]
    search_fields = ["Nom", "Prenoms"]
    pagination_class = ResultsOnlyPagination
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        queryset = super().get_queryset()
        if self.action == "list":
            if self.request.query_params.get("archives"):
                # Page Archives : fiches retirées du répertoire par le nettoyage, avec le motif
                nettoyage = ClientNettoyage.objects.filter(idclient=OuterRef("pk"))
                return queryset.filter(Statut=STATUT_ARCHIVE).annotate(
                    motif_archivage=Subquery(nettoyage.values("motif")[:1]),
                    date_archivage=Subquery(nettoyage.values("date_application")[:1]),
                    fiche_reference=Subquery(nettoyage.values("idclient_reference")[:1]),
                )
            # Le répertoire ne montre pas les fiches archivées (sans contrat, ou doublons regroupés) ;
            # elles restent consultables par leur identifiant (devis, dossier 360°)
            queryset = queryset.exclude(Statut=STATUT_ARCHIVE)
            # ?leger=1 : liste de choix des écrans de devis (Auto, Santé, IA), sans l'activité commerciale de chaque client.
            # Les trois sous-requêtes par client (devis, polices, primes) rendaient la liste complète lente à chaque devis.
            if self.request.query_params.get("leger"):
                return queryset
        # Répertoire des clients : devis en cours, polices en vigueur et total des primes de
        # chaque client, calculés dans la même requête que la liste (voir activite.py)
        return queryset.annotate(**annotations_activite())

    def perform_create(self, serializer):
        # La clé unique est posée par le déclencheur de stdclient : la réponse la renvoie telle qu'en base.
        # Auteur de la fiche (2026-12-17) : il peut y joindre la carte d'identité sans le droit de modifier les clients
        # (production/documents_client.peut_ajouter)
        serializer.save(IdOperateur=getattr(self.request.user, "id", None))
        serializer.instance.refresh_from_db(fields=["cle_unique"])

    @action(detail=False, methods=["get"], url_path="personnes")
    def personnes(self, request):
        """GET /api/client/personnes/?q=<nom> : personnes nommées sur un contrat, un devis ou un certificat, clientes ou non,
        et fiches archivées (customer/personnes.py)."""
        return Response(rechercher(request.query_params.get("q") or ""))

    @action(detail=True, methods=["get"], url_path="fiche")
    def fiche(self, request, pk=None):
        """Données de la fiche client imprimable : identité avec les libellés des
        référentiels (jamais leurs identifiants), synthèse commerciale et dernières opérations."""
        client = get_object_or_404(Client.objects.select_related("idtypeclient"), pk=pk)
        return Response(
            {
                "client": identite_client(client),
                "synthese": synthese_commerciale(client),
                "operations": dernieres_operations(client),
            }
        )

    @action(detail=True, methods=["get"], url_path="dossier")
    def dossier(self, request, pk=None):
        """Dossier 360° du client en une requête : identité, synthèse commerciale, tous ses
        devis en cours et toutes les émissions de ses contrats (filtrés en base par idclient)."""
        client = get_object_or_404(Client.objects.select_related("idtypeclient"), pk=pk)
        return Response(
            {
                "client": identite_client(client),
                "synthese": synthese_commerciale(client),
                **dossier_client(client),
            }
        )

    @action(detail=True, methods=["get"], url_path="releve-compte")
    def releve_compte(self, request, pk=None):
        """Extrait de compte du client du <du> au <au> (AAAA-MM-JJ, année en cours par défaut) : quittances de la période et
        quittances non soldées, devis de la période (production/releve_compte.extrait_compte_client)."""
        from datetime import date

        from django.db import connection

        from production.releve_compte import extrait_compte_client

        aujourdhui = date.today()
        try:
            du = date.fromisoformat(request.query_params.get("du") or f"{aujourdhui.year}-01-01")
            au = date.fromisoformat(request.query_params.get("au") or f"{aujourdhui.year}-12-31")
        except ValueError:
            return Response({"error": "Période : dates attendues au format AAAA-MM-JJ."}, status=status.HTTP_400_BAD_REQUEST)
        if du > au:
            return Response({"error": "Période : la date de début dépasse la date de fin."}, status=status.HTTP_400_BAD_REQUEST)
        client = self.get_object()
        with connection.cursor() as cursor:
            return Response(extrait_compte_client(cursor, client.IdClient, du, au))


class ClientRestreintViewSet(viewsets.ModelViewSet):
    queryset = Client.objects.filter(~Q(IdClient=0)).exclude(Statut=STATUT_ARCHIVE).order_by("Nom", "Prenoms")[:5000]
    serializer_class = ClientSerializer
    filter_backends = [filters.SearchFilter]
    search_fields = ["Nom", "Prenoms"]
    pagination_class = ResultsOnlyPagination
    permission_classes = [permissions.IsAuthenticated]


class ClientRechercheView(APIView):
    permission_classes = [
        permissions.IsAuthenticated,
    ]

    @staticmethod
    def _par_nom(criteria):
        """Chaque mot tapé se retrouve dans le nom ou les prénoms, sans tenir compte des accents ni de l'ordre. Les fiches dont
        le nom contient la saisie viennent d'abord : les écrans ne montrent que les premières."""
        clients = Client.objects.exclude(IdClient=0)
        mots = mots_cherches(criteria)
        if not mots:
            return clients.filter(Nom__icontains=criteria)
        clients = clients.annotate(nom_recherche=nom_normalise_orm())
        for mot in mots:
            clients = clients.filter(nom_recherche__contains=mot)
        return clients.annotate(rang_recherche=Case(When(Nom__icontains=criteria, then=Value(0)), default=Value(1), output_field=IntegerField())
                                ).order_by("rang_recherche", "Nom", "Prenoms")

    def get(self, request, champrecherche):
        criteria = str(champrecherche).strip()
        if valid_email_address(criteria):
            clientrecherche = Client.objects.filter(Q(Email=criteria) & ~Q(IdClient=0))
        else:
            phone_number_part = valid_phone_number(criteria)
            if phone_number_part:
                clientrecherche = Client.objects.filter(
                    (
                        Q(Mobile__contains=phone_number_part)
                        | Q(Telephone__contains=phone_number_part)
                        | Q(Fixe__contains=phone_number_part)
                    )
                    & ~Q(IdClient=0)
                )
            else:
                clientrecherche = self._par_nom(criteria)
        # Une fiche sans contrat archivée reste trouvable (à réutiliser plutôt qu'à recréer en
        # double) ; un doublon regroupé non : tout est passé sur sa fiche de référence
        regroupes = ClientNettoyage.objects.filter(decision=ClientNettoyage.REGROUPE).values("idclient")
        clientrecherche = clientrecherche.exclude(Q(Statut=STATUT_ARCHIVE) & Q(IdClient__in=Subquery(regroupes)))
        if not clientrecherche.query.order_by:
            clientrecherche = clientrecherche.order_by("Nom", "Prenoms")

        serializer = ClientSerializer(clientrecherche, many=True)

        return JsonResponse(serializer.data, status=status.HTTP_200_OK, safe=False)
