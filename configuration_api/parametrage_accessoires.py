"""
Barèmes d'accessoires datés par compagnie (Administration > Tarifs > Accessoires, demande du 2026-12-16, nouveau barème NSIA).

Un barème s'applique aux affaires et avenants qui prennent effet à partir de sa date d'effet, jusqu'au barème suivant de la
même compagnie ; sans date d'effet ou désactivé, l'ancien barème (stdaccessoire) reste appliqué, de même que pour un type
d'affaire sans ligne. Lu par
fn_lephare_accessoire_regle (production 0258) ; calcul et détail : production/accessoires.py.

Un barème déjà appliqué à une quittance ne se modifie plus (il est figé sur elle) : on crée une nouvelle version, à une autre
date d'effet, reprise de lui.

La Santé garde ses propres accessoires : aucun barème daté.

- GET  /api/parametrage/accessoires/               barèmes, lignes, compagnies, cas
- POST /api/parametrage/accessoires/               {IdCompagnie, Libelle, DateEffet, Copie ou Regles} : nouveau barème, repris d'un autre ou non
- PUT  /api/parametrage/accessoires/<id>/          {Libelle, Source, DateEffet, Actif, OffresExclues, Regles}
- DELETE /api/parametrage/accessoires/<id>/        barème jamais appliqué
Lecture pour tout utilisateur connecté, modification avec le droit tarifs.update, inscrite au journal d'audit.
"""

import re
from decimal import Decimal

from django.db import connection, transaction
from rest_framework import permissions, status
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.response import Response

from .models import BaremeAccessoire, Compagnie, RegleAccessoire
from .parametrage import ErreurParametrage, _auteur, _journal, _reponse_erreur, _texte
from .parametrage_ia import _decimal, _nombre
from .views_grilles_voyage import AUTHENTIFICATION, EstAdministrateur

CAS = dict(RegleAccessoire.CAS)
CENT, MONTANT_MAX = Decimal("100"), Decimal("100000000")
CHAMPS_REGLE = ("DureeMin", "DureeMax", "PrimeMax", "Montant", "Taux", "MontantUnite", "UnitesComprises", "Minimum")


def _utilisations():
    """{idbareme: nombre de quittances émises avec lui}."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT to_regclass('public.lephare_quittance_bareme') IS NOT NULL")
        if not cursor.fetchone()[0]:
            return {}
        cursor.execute("SELECT idbareme, COUNT(*) FROM lephare_quittance_bareme WHERE idbareme IS NOT NULL GROUP BY 1")
        return dict(cursor.fetchall())


def _regle_json(r):
    return {"Cas": r.Cas, **{c: _nombre(getattr(r, c)) for c in CHAMPS_REGLE}}


def _cle_tri(r):
    ordre = list(CAS).index(r.Cas) if r.Cas in CAS else len(CAS)
    return ordre, r.DureeMax or 999, r.PrimeMax if r.PrimeMax is not None else Decimal("Infinity")


def _json(bareme, utilisations=None):
    return {
        "Id": bareme.id, "IdCompagnie": bareme.IdCompagnie, "Libelle": bareme.Libelle, "Source": bareme.Source,
        "DateEffet": bareme.DateEffet.isoformat() if bareme.DateEffet else None, "Actif": bareme.Actif, "OffresExclues": bareme.OffresExclues,
        "ModifiePar": bareme.ModifiePar, "DateModification": bareme.DateModification.isoformat() if bareme.DateModification else None,
        "Quittances": (utilisations if utilisations is not None else _utilisations()).get(bareme.id, 0),
        "Regles": [_regle_json(r) for r in sorted(bareme.regles.all(), key=_cle_tri)],
    }


def _date_effet(valeur):
    from production.renouvellement import _date

    if valeur in (None, ""):
        return None
    jour = _date(valeur)
    if not jour:
        raise ErreurParametrage("Date d'effet : date attendue.")
    return jour


def _entier(valeur, libelle, minimum, maximum):
    nombre = _decimal(valeur, libelle, Decimal(minimum), Decimal(maximum), vide_permis=True)
    if nombre is not None and nombre != int(nombre):
        raise ErreurParametrage(f"{libelle} : nombre entier attendu.")
    return None if nombre is None else int(nombre)


def lire_regles(lignes):
    """Lignes saisies, contrôlées : chaque couple cas et durée a ses tranches, plafonds distincts, et une seule ligne « au-delà »
    pour qu'aucune prime ne reste sans accessoire (sauf courte durée : au-delà, le barème annuel s'applique)."""
    if not isinstance(lignes, list) or not lignes:
        raise ErreurParametrage("Lignes du barème : liste attendue.")
    regles, groupes = [], {}
    for i, l in enumerate(lignes, start=1):
        cas = str((l or {}).get("Cas") or "")
        if cas not in CAS:
            raise ErreurParametrage(f"Ligne {i} : type d'affaire inconnu.")
        nom = f"{CAS[cas]}, ligne {i}"
        r = RegleAccessoire(
            Cas=cas, DureeMin=_entier(l.get("DureeMin"), f"{nom} : durée minimale", 1, 12),
            DureeMax=_entier(l.get("DureeMax"), f"{nom} : durée maximale", 1, 12),
            PrimeMax=_decimal(l.get("PrimeMax"), f"{nom} : prime jusqu'à", Decimal("1"), vide_permis=True),
            Montant=_decimal(l.get("Montant"), f"{nom} : montant", maximum=MONTANT_MAX, vide_permis=True) or 0,
            Taux=_decimal(l.get("Taux"), f"{nom} : pourcentage de la prime", maximum=CENT, vide_permis=True) or 0,
            MontantUnite=_decimal(l.get("MontantUnite"), f"{nom} : montant par unité", maximum=MONTANT_MAX, vide_permis=True) or 0,
            UnitesComprises=_entier(l.get("UnitesComprises"), f"{nom} : unités comprises", 0, 1000) or 0,
            Minimum=_decimal(l.get("Minimum"), f"{nom} : minimum", maximum=MONTANT_MAX, vide_permis=True) or 0,
        )
        if r.DureeMin and r.DureeMax and r.DureeMin > r.DureeMax:
            raise ErreurParametrage(f"{nom} : la durée minimale dépasse la durée maximale.")
        plafonds = groupes.setdefault((cas, r.DureeMin, r.DureeMax), [])
        if r.PrimeMax in plafonds:
            raise ErreurParametrage(f"{nom} : deux lignes pour la même tranche.")
        plafonds.append(r.PrimeMax)
        regles.append(r)
    for (cas, mini, maxi), plafonds in groupes.items():
        if mini is None and maxi is None and None not in plafonds:
            raise ErreurParametrage(f"{CAS[cas]} : il manque la ligne « au-delà », sans plafond de prime.")
    return regles


def _verifier_date(bareme, jour):
    autre = BaremeAccessoire.objects.filter(IdCompagnie=bareme.IdCompagnie, DateEffet=jour).exclude(pk=bareme.pk).first() if jour else None
    if autre:
        raise ErreurParametrage(f"« {autre.Libelle} » prend déjà effet à cette date pour cette compagnie.")


@api_view(["GET", "POST"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated, EstAdministrateur])
def baremes(request):
    if request.method == "GET":
        utilisations = _utilisations()
        return Response({
            "Baremes": [_json(b, utilisations) for b in BaremeAccessoire.objects.prefetch_related("regles")],
            "Compagnies": [{"IdCompagnie": c.IdCompagnie, "RaisonSociale": (c.RaisonSociale or "").strip()}
                           for c in Compagnie.objects.exclude(IdCompagnie=0).order_by("RaisonSociale")],
            "Cas": [{"Code": code, "Libelle": libelle} for code, libelle in RegleAccessoire.CAS],
        })
    d = request.data or {}
    try:
        copie = BaremeAccessoire.objects.filter(pk=d.get("Copie") or 0).first()
        compagnie = Compagnie.objects.filter(IdCompagnie=int(d.get("IdCompagnie") or (copie.IdCompagnie if copie else 0))).exclude(IdCompagnie=0).first()
        if not compagnie:
            raise ErreurParametrage("Choisissez la compagnie.")
        bareme = BaremeAccessoire(
            IdCompagnie=compagnie.IdCompagnie, Libelle=_texte(d.get("Libelle"), 120, "Nom du barème", obligatoire=True),
            DateEffet=_date_effet(d.get("DateEffet")), Actif=True, OffresExclues=copie.OffresExclues if copie else "", ModifiePar=_auteur(request))
        _verifier_date(bareme, bareme.DateEffet)
        if copie:
            regles = [RegleAccessoire(Cas=r.Cas, **{c: getattr(r, c) for c in CHAMPS_REGLE}) for r in copie.regles.all()]
        else:
            regles = lire_regles(d.get("Regles"))
    except (ErreurParametrage, ValueError) as erreur:
        return _reponse_erreur(erreur if isinstance(erreur, ErreurParametrage) else ErreurParametrage("Compagnie : identifiant attendu."))
    with transaction.atomic():
        bareme.save()
        for r in regles:
            r.Bareme = bareme
        RegleAccessoire.objects.bulk_create(regles)
    _journal(request, f"Barème d'accessoires « {bareme.Libelle} » créé ({compagnie.RaisonSociale})", {"apres": _json(bareme, {})})
    return Response(_json(bareme), status=status.HTTP_201_CREATED)


@api_view(["PUT", "DELETE"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated, EstAdministrateur])
def bareme(request, pk):
    b = BaremeAccessoire.objects.filter(pk=pk).first()
    if not b:
        return Response({"error": "Barème introuvable."}, status=status.HTTP_404_NOT_FOUND)
    avant = _json(b)
    figes = avant["Quittances"]
    if request.method == "DELETE":
        if figes:
            return _reponse_erreur(ErreurParametrage(f"Barème déjà appliqué à {figes} quittance(s) : il ne peut pas être supprimé."))
        b.delete()
        _journal(request, f"Barème d'accessoires « {avant['Libelle']} » supprimé", {"avant": avant, "apres": {}})
        return Response(status=status.HTTP_204_NO_CONTENT)
    d = request.data or {}
    try:
        jour = _date_effet(d["DateEffet"]) if "DateEffet" in d else b.DateEffet
        regles = lire_regles(d["Regles"]) if "Regles" in d else None
        exclues = _texte(d.get("OffresExclues", b.OffresExclues), 250, "Offres exclues")
        if exclues and not re.fullmatch(r"\s*\d+(\s*[,;\s]\s*\d+)*\s*", exclues):
            raise ErreurParametrage("Offres exclues : numéros d'offre séparés par des virgules.")
        nouvelles = [_regle_json(r) for r in sorted(regles, key=_cle_tri)] if regles is not None else avant["Regles"]
        if figes and (jour != b.DateEffet or nouvelles != avant["Regles"] or exclues != b.OffresExclues):
            raise ErreurParametrage(f"Barème déjà appliqué à {figes} quittance(s) : créez une nouvelle version avec sa date d'effet.")
        _verifier_date(b, jour)
        b.Libelle = _texte(d.get("Libelle", b.Libelle), 120, "Nom du barème", obligatoire=True)
        b.Source = _texte(d.get("Source", b.Source), 250, "Source")
        b.DateEffet, b.OffresExclues, b.Actif = jour, exclues, bool(d.get("Actif", b.Actif))
    except ErreurParametrage as erreur:
        return _reponse_erreur(erreur)
    b.ModifiePar = _auteur(request)
    with transaction.atomic():
        b.save()
        if regles is not None and nouvelles != avant["Regles"]:
            b.regles.all().delete()
            for r in regles:
                r.Bareme = b
            RegleAccessoire.objects.bulk_create(regles)
    apres = _json(BaremeAccessoire.objects.get(pk=pk))
    _journal(request, f"Barème d'accessoires « {b.Libelle} » modifié", {"avant": avant, "apres": apres})
    return Response(apres)
