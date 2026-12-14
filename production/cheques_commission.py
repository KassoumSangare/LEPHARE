"""
Préencaissement des chèques de commission (demande du 2026-12-14 : « préenregistrer un chèque qui sera débité au fur et à
mesure », pour éviter les erreurs de saisie et le double encaissement d'un chèque).

1. Le chèque de l'assureur est enregistré une seule fois : compagnie, banque, n°, montant, dates.
2. Chaque règlement de commission choisit ce chèque au lieu de ressaisir son n° : il est débité de la somme des quittances
   cochées (views_finance.enregistrer_reglement), sans jamais dépasser son solde.
3. Solde = montant - débits non annulés, toujours calculé sur les lignes de règlement.
4. Un n° saisi à l'encaissement est reconnu (demande du 2026-12-14) : l'écran propose aussitôt le chèque préenregistré
   (reconnaitre), et un règlement envoyé avec son n° et sa banque le débite au lieu d'être refusé (cheque_reconnu).

Un même chèque (n° sans espaces, ponctuation ni zéros de tête, et banque) n'existe qu'une fois, qu'il soit préenregistré ou
saisi directement à l'encaissement ; le même n° sur une autre banque est à confirmer (banque mal choisie, ou en double dans la
liste). Tant qu'il n'est pas débité, tout le chèque se corrige ; ensuite le n°, la banque et la compagnie sont figés et son
montant ne descend pas sous ce qui est déjà débité. Annuler un débit rend la somme au chèque et les commissions à régler.
"""

from datetime import date

from django.db import transaction
from django.db.models import Count, Max, Min, Q, Sum
from django.utils import timezone
from rest_framework import permissions, status
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.response import Response

from .views_finance import (
    AUTHENTIFICATION, AConfirmer, CENTIME, EcrituresAdministrateur, ErreurFinance, ZERO, _date, _entier, _erreur, _iso, _lignes,
    _montant, _nombre, _reglement_deja_saisi, actualiser_statut_bordereaux, cle_reglement, enregistrer_reglement, francs_texte,
    message_deja_saisi, verrou_reglements,
)

STATUTS = {"DISPONIBLE": "Disponible", "ENTAME": "Entamé", "SOLDE": "Soldé", "ANNULE": "Annulé"}


# ------------------------------------------------------------------ calculs
def statut_cheque(montant, debite, annule=False):
    """DISPONIBLE (aucun débit), ENTAME (solde restant), SOLDE (débité en entier) ou ANNULE."""
    if annule:
        return "ANNULE"
    if debite <= 0:
        return "DISPONIBLE"
    return "ENTAME" if debite < montant else "SOLDE"


def controler_debit(numero, solde, montant):
    """Un débit ne dépasse jamais le solde du chèque."""
    if solde <= 0:
        raise ErreurFinance(f"Le chèque {numero} est soldé : il a été débité en entier.")
    if montant > solde:
        raise ErreurFinance(f"Les affaires cochées ({francs_texte(montant)} F) dépassent le solde du chèque {numero} "
                            f"({francs_texte(solde)} F).")


def controler_correction(ancien, nouveau, debite, premier_debit=None):
    """Chèque déjà débité : n°, banque et compagnie figés (repris sur ses règlements et leurs bordereaux), montant au moins
    égal aux débits, réception au plus tard le jour du premier débit."""
    if debite <= 0:
        return
    for champ, libelle in (("numero", "Le n°"), ("banque_id", "La banque"), ("compagnie_id", "La compagnie")):
        if ancien[champ] != nouveau[champ]:
            raise ErreurFinance(f"{libelle} du chèque ne se modifie plus : il est déjà débité de {francs_texte(debite)} F. "
                                "Annulez d'abord ses débits.")
    if nouveau["montant"] < debite:
        raise ErreurFinance(f"Le montant du chèque ne peut pas être inférieur à ce qui est déjà débité ({francs_texte(debite)} F).")
    if premier_debit and nouveau["date_reception"] > premier_debit:
        raise ErreurFinance(f"La réception du chèque ne peut pas suivre son premier débit du {premier_debit:%d/%m/%Y}.")


def message_preenregistre(numero, banque, compagnie, jour, solde):
    """Refus d'un chèque déjà préenregistré."""
    return (f"Le chèque {numero} ({banque}) est déjà préenregistré : {compagnie}, reçu le {jour:%d/%m/%Y}, "
            + ("débité en entier." if solde <= 0 else f"solde {francs_texte(solde)} F."))


# ------------------------------------------------------------------ lecture
def _cheques(**filtres):
    from commissions.models import ChequeCommission

    actif = Q(paiements__details__est_annule=False)
    return (
        ChequeCommission.objects.filter(**filtres)
        .annotate(
            debite=Sum("paiements__details__montant_commission_paye", filter=actif),
            debits=Count("paiements", filter=actif, distinct=True),
            premier_debit=Min("paiements__date_paiement", filter=actif),
            dernier_debit=Max("paiements__date_paiement", filter=actif),
        )
        .order_by("-date_reception", "-id")
    )


def _cheque(id_cheque):
    return _cheques(pk=id_cheque).first()


def _solde(cheque):
    return (cheque.montant - (cheque.debite or ZERO)).quantize(CENTIME)


def _auteur(utilisateur):
    return (getattr(utilisateur, "name", "") or getattr(utilisateur, "email", "") or "") if utilisateur else ""


def _cheque_json(cheque):
    debite = (cheque.debite or ZERO).quantize(CENTIME)
    statut = statut_cheque(cheque.montant, debite, cheque.annule)
    return {
        "IdCheque": cheque.id,
        "Numero": cheque.numero,
        "IdBanque": cheque.banque_id,
        "Banque": (cheque.banque.libelle or "").strip(),
        "IdCompagnie": cheque.compagnie_id,
        "Compagnie": (cheque.compagnie.RaisonSociale or "").strip(),
        "Montant": _nombre(cheque.montant),
        "Debite": _nombre(debite),
        # Chèque annulé : plus rien à débiter
        "Solde": 0.0 if cheque.annule else _nombre(_solde(cheque)),
        "NombreDebits": cheque.debits,
        "DernierDebit": _iso(cheque.dernier_debit),
        "DateCheque": _iso(cheque.date_cheque),
        "DateReception": _iso(cheque.date_reception),
        "Notes": cheque.notes,
        "Statut": statut,
        "LibelleStatut": STATUTS[statut],
        "EnregistrePar": _auteur(cheque.created_by),
        "MotifAnnulation": cheque.motif_annulation,
        "AnnuleLe": _iso(timezone.localtime(cheque.annule_le)) if cheque.annule_le else None,
        "AnnulePar": _auteur(cheque.annule_par),
    }


def _debits(id_cheque):
    """Débits du chèque, du plus récent au plus ancien, annulés compris : règlement, quittances réglées et leurs bordereaux."""
    debits = {}
    for l in _lignes(
        """
        SELECT pc.id, pc.reference, pc.date_paiement, pc.notes, COALESCE(NULLIF(TRIM(u.name), ''), u.email) AS auteur,
               dp.montant_commission_paye AS montant, dp.est_annule, q.numeroquittance, q.numeropolice,
               TRIM(COALESCE(cl.nom, '') || ' ' || COALESCE(cl.prenoms, '')) AS client,
               (SELECT x.reference FROM std_detail_reclamation_commission dx
                JOIN std_reclamation_commission x ON x.id = dx.reclamation_id AND x.statut <> 'ANNULEE'
                WHERE dx.detail_reversement_id = dp.detail_reversement_id ORDER BY x.id DESC LIMIT 1) AS bordereau,
               (SELECT an.motif FROM std_detail_annulation da JOIN std_annulation_paiement_commission an ON an.id = da.annulation_id
                WHERE da.detail_paiement_id = dp.id ORDER BY an.id DESC LIMIT 1) AS motif
        FROM std_paiement_commission pc
        JOIN std_detail_paiement_commission dp ON dp.paiement_id = pc.id
        JOIN stdquittance q ON q.idquittance = dp.quittance_id
        LEFT JOIN stdclient cl ON cl.idclient = q.idclient
        LEFT JOIN account_uranususer u ON u.id = pc.created_by_id
        WHERE pc.cheque_commission_id = %s
        ORDER BY pc.date_paiement DESC, pc.id DESC, dp.id
        """,
        [id_cheque],
    ):
        d = debits.setdefault(l["id"], {
            "IdPaiement": l["id"], "Reference": l["reference"], "DatePaiement": _iso(l["date_paiement"]), "Notes": l["notes"] or "",
            "Auteur": l["auteur"] or "", "Montant": 0.0, "Annule": True, "MotifAnnulation": "", "Affaires": [],
        })
        d["Montant"] = round(d["Montant"] + _nombre(l["montant"]), 2)
        d["Annule"] = d["Annule"] and l["est_annule"]
        d["MotifAnnulation"] = d["MotifAnnulation"] or l["motif"] or ""
        d["Affaires"].append({
            "NumeroQuittance": l["numeroquittance"], "NumeroPolice": l["numeropolice"] or "", "Client": l["client"] or "",
            "Bordereau": l["bordereau"] or "", "Montant": _nombre(l["montant"]),
        })
    return list(debits.values())


def _reponse(id_cheque, code=status.HTTP_200_OK):
    cheque = _cheque(id_cheque)
    if not cheque:
        return Response({"error": "Chèque introuvable."}, status=status.HTTP_404_NOT_FOUND)
    return Response({**_cheque_json(cheque), "Debits": _debits(id_cheque)}, status=code)


# ------------------------------------------------------------------ contrôles en base (sous verrou_reglements)
def controler_unique(cle, exclure=None, confirme=False, reglement=False):
    """Chèque (ou référence d'un règlement direct) jamais saisi : ni préenregistré, ni encaissé directement. Le même n° de chèque
    sur une autre banque est accepté après confirmation. reglement : saisi à l'encaissement d'une commission."""
    if not cle:
        return
    mode, numero, id_banque = cle
    if mode == "CHQ":
        autres = _cheques(cle_numero=numero, annule=False).exclude(pk=exclure)
        deja = autres.filter(banque_id=id_banque).first()
        if deja:
            raise ErreurFinance(message_preenregistre(deja.numero, deja.banque.libelle, deja.compagnie.RaisonSociale,
                                                      deja.date_reception, _solde(deja)))
    regle = _reglement_deja_saisi(cle)
    if regle:
        raise ErreurFinance(message_deja_saisi(regle, conseil=reglement))
    if mode != "CHQ" or confirme:
        return
    semblable = autres.first()
    if semblable:
        raise AConfirmer(message_preenregistre(semblable.numero, semblable.banque.libelle, semblable.compagnie.RaisonSociale,
                                               semblable.date_reception, _solde(semblable)))
    regle = _reglement_deja_saisi(cle, autre_banque=True)
    if regle:
        raise AConfirmer(message_deja_saisi(regle, conseil=False))


def cheque_reconnu(cle):
    """Chèque préenregistré (non annulé) de ce n° et de cette banque, saisi directement à l'encaissement : id, ou None."""
    if not cle or cle[0] != "CHQ":
        return None
    trouve = _cheques(cle_numero=cle[1], banque_id=cle[2], annule=False).first()
    return trouve.id if trouve else None


def reconnaitre(numero):
    """N° de chèque en cours de saisie : chèques préenregistrés qui le portent, toutes banques et compagnies confondues ; à
    défaut, message du règlement de commission déjà encaissé avec ce n°."""
    cle = cle_reglement("CHQ", numero)
    if not cle:
        return {"Cheques": [], "DejaEncaisse": ""}
    trouves = [_cheque_json(c) for c in _cheques(cle_numero=cle[1], annule=False)]
    regle = None if trouves else _reglement_deja_saisi(cle) or _reglement_deja_saisi(cle, autre_banque=True)
    return {"Cheques": trouves, "DejaEncaisse": message_deja_saisi(regle, conseil=False) if regle else ""}


def cheque_a_debiter(id_cheque, montant, date_paiement, reclamation=None):
    """Chèque préenregistré d'un règlement : en cours, de la compagnie du bordereau, solde suffisant, déjà reçu à cette date."""
    cheque = _cheque(id_cheque)
    if not cheque:
        raise ErreurFinance("Chèque préenregistré introuvable.")
    if cheque.annule:
        raise ErreurFinance(f"Le chèque {cheque.numero} est annulé.")
    if reclamation and reclamation.compagnie_id != cheque.compagnie_id:
        raise ErreurFinance(f"Le chèque {cheque.numero} est de {cheque.compagnie.RaisonSociale} : il ne règle pas une commission "
                            f"de {reclamation.compagnie.RaisonSociale}.")
    if date_paiement < cheque.date_reception:
        raise ErreurFinance(f"Le règlement ne peut pas précéder la réception du chèque ({cheque.date_reception:%d/%m/%Y}).")
    controler_debit(cheque.numero, _solde(cheque), montant)
    return cheque


def _saisie(donnees):
    from configuration_api.models import Banque, Compagnie

    compagnie = Compagnie.objects.filter(pk=_entier(donnees.get("IdCompagnie"), "Compagnie")).first()
    if not compagnie:
        raise ErreurFinance("Compagnie inconnue.")
    id_banque = _entier(donnees.get("IdBanque"), "Banque", obligatoire=False)
    banque = Banque.objects.filter(pk=id_banque).first() if id_banque > 1 else None  # 1 = « NEANT »
    if not banque:
        raise ErreurFinance("La banque du chèque est à renseigner.")
    numero = " ".join(str(donnees.get("Numero") or "").split())
    cle = cle_reglement("CHQ", numero, banque.pk)
    if not cle:
        raise ErreurFinance("Le n° du chèque est à renseigner.")
    if len(numero) > 50:
        raise ErreurFinance("N° du chèque : 50 caractères au plus.")
    date_reception = _date(donnees.get("DateReception") or date.today(), "Date de réception")
    if date_reception > date.today():
        raise ErreurFinance("La date de réception du chèque ne peut pas être après aujourd'hui.")
    return cle, {
        "compagnie_id": compagnie.pk, "banque_id": banque.pk, "numero": numero, "cle_numero": cle[1],
        "montant": _montant(donnees.get("Montant"), "Montant du chèque").quantize(CENTIME),
        "date_cheque": _date(donnees.get("DateCheque"), "Date du chèque", obligatoire=False),
        "date_reception": date_reception, "notes": str(donnees.get("Notes") or "").strip()[:2000],
    }


def _motif(request):
    motif = " ".join(str(request.data.get("Motif") or "").split())
    if not motif:
        raise ErreurFinance("Le motif de l'annulation est à renseigner.")
    return motif[:1000]


# ------------------------------------------------------------------ routes
@api_view(["GET", "POST"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated, EcrituresAdministrateur])
def cheques(request):
    """GET /api/finance/commissions/cheques/?compagnie=&disponibles=1 : chèques préenregistrés (disponibles : solde restant).
    GET ?numero= : chèque reconnu à la saisie de son n° (reconnaitre).
    POST : { IdCompagnie, IdBanque, Numero, Montant, DateCheque, DateReception, Notes, Confirme }."""
    from commissions.models import ChequeCommission

    if request.method == "GET":
        if request.query_params.get("numero"):
            return Response(reconnaitre(request.query_params["numero"][:50]))
        try:
            id_compagnie = _entier(request.query_params.get("compagnie"), "Compagnie", obligatoire=False)
        except ErreurFinance as erreur:
            return _erreur(erreur)
        liste = [_cheque_json(c) for c in _cheques(**({"compagnie_id": id_compagnie} if id_compagnie else {}))]
        if request.query_params.get("disponibles"):
            liste = [c for c in liste if c["Solde"] > 0]
        return Response({"Cheques": liste})
    try:
        cle, valeurs = _saisie(request.data)
        with transaction.atomic():
            verrou_reglements()
            controler_unique(cle, confirme=bool(request.data.get("Confirme")))
            cree = ChequeCommission.objects.create(**valeurs, created_by=request.user)
    except ErreurFinance as erreur:
        return _erreur(erreur)
    return _reponse(cree.id, status.HTTP_201_CREATED)


@api_view(["GET", "PATCH"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated, EcrituresAdministrateur])
def cheque(request, id_cheque):
    """GET /api/finance/commissions/cheques/<id>/ : chèque et ses débits ; PATCH : correction (mêmes champs que la création)."""
    from commissions.models import ChequeCommission

    if request.method == "PATCH":
        try:
            cle, valeurs = _saisie(request.data)
            with transaction.atomic():
                verrou_reglements()
                objet = _cheque(id_cheque)
                if not objet:
                    raise ErreurFinance("Chèque introuvable.")
                if objet.annule:
                    raise ErreurFinance("Ce chèque est annulé.")
                ancien = {champ: getattr(objet, champ) for champ in valeurs}
                controler_correction(ancien, valeurs, (objet.debite or ZERO).quantize(CENTIME), objet.premier_debit)
                if (ancien["cle_numero"], ancien["banque_id"]) != (valeurs["cle_numero"], valeurs["banque_id"]):
                    controler_unique(cle, exclure=id_cheque, confirme=bool(request.data.get("Confirme")))
                ChequeCommission.objects.filter(pk=id_cheque).update(**valeurs, updated_at=timezone.now())
        except ErreurFinance as erreur:
            return _erreur(erreur)
    return _reponse(id_cheque)


@api_view(["POST"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated, EcrituresAdministrateur])
def annuler_cheque(request, id_cheque):
    """POST /api/finance/commissions/cheques/<id>/annuler/ { Motif } : chèque saisi par erreur, rendu ou impayé, sans débit."""
    from commissions.models import ChequeCommission

    try:
        motif = _motif(request)
        with transaction.atomic():
            verrou_reglements()
            objet = _cheque(id_cheque)
            if not objet:
                raise ErreurFinance("Chèque introuvable.")
            if objet.annule:
                raise ErreurFinance("Ce chèque est déjà annulé.")
            if objet.debits:
                raise ErreurFinance(f"Ce chèque est débité de {francs_texte(objet.debite)} F : annulez d'abord ses débits.")
            ChequeCommission.objects.filter(pk=id_cheque).update(
                annule=True, motif_annulation=motif, annule_le=timezone.now(), annule_par=request.user, updated_at=timezone.now())
    except ErreurFinance as erreur:
        return _erreur(erreur)
    return _reponse(id_cheque)


@api_view(["POST"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated, EcrituresAdministrateur])
def debiter(request, id_cheque):
    """POST /api/finance/commissions/cheques/<id>/debits/ { DatePaiement, Notes, Affaires: [{ IdDetailReversement, Montant }] } :
    commissions réglées par ce chèque, sur un ou plusieurs bordereaux de la compagnie."""
    try:
        enregistrer_reglement(request.data, request.user, id_cheque=id_cheque)
    except (ErreurFinance, ValueError) as erreur:  # ValueError : contrôles de DetailPaiementCommission.save
        return _erreur(erreur)
    return _reponse(id_cheque, status.HTTP_201_CREATED)


@api_view(["POST"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated, EcrituresAdministrateur])
def annuler_debit(request, id_cheque, id_paiement):
    """POST /api/finance/commissions/cheques/<id>/debits/<id_paiement>/annuler/ { Motif } : la somme revient au solde du chèque et
    les commissions redeviennent à régler sur leurs bordereaux."""
    from commissions.models import AnnulationPaiementCommission, DetailAnnulation, DetailPaiementCommission, DetailReclamationCommission

    try:
        motif = _motif(request)
        with transaction.atomic():
            verrou_reglements()
            details = list(DetailPaiementCommission.objects.select_for_update().filter(
                paiement_id=id_paiement, paiement__cheque_commission_id=id_cheque, est_annule=False))
            if not details:
                raise ErreurFinance("Ce débit est introuvable ou déjà annulé.")
            annulation = AnnulationPaiementCommission.objects.create(
                reference=f"AN-{id_paiement}-{details[0].id}", motif=motif, annule_par=request.user)
            DetailAnnulation.objects.bulk_create([DetailAnnulation(annulation=annulation, detail_paiement=d) for d in details])
            DetailPaiementCommission.objects.filter(pk__in=[d.pk for d in details]).update(est_annule=True)
            actualiser_statut_bordereaux(
                DetailReclamationCommission.objects.filter(detail_reversement_id__in=[d.detail_reversement_id for d in details])
                .exclude(reclamation__statut="ANNULEE").values_list("reclamation_id", flat=True).distinct())
    except ErreurFinance as erreur:
        return _erreur(erreur)
    return _reponse(id_cheque)
