"""
Courriers de renouvellement (modèles OREOLE « COURRIER DE RENOUVELLEMENT 2027 », reçus le 2026-12-01) : Oreole Santé
(sante/oreole.py), MINENE et « plusieurs contrats » d'un même client. Textes réglables dans l'administration, mise en page
commune : frontend/src/utils/courrierRenouvellement.js.

GET /api/courrier-renouvellement/?client=<id> (ou ?devis=<id>, ?contrat=<id> : client du devis ou du contrat)
- Souscripteur : coordonnées imprimées du client (civilité, personne morale, ville, responsable : destinataire et appellation).
- Echeances (courrier des branches hormis la Santé, fiche client ; règles de l'utilisateur du 2026-12-01) : contrats EN COURS du client,
  c'est-à-dire la période (affaire nouvelle ou renouvellement) en vigueur aujourd'hui, qui arrivent à échéance d'ici JOURS_APRES
  jours, groupés par date de renouvellement (lendemain de l'échéance), avec la prime TTC du contrat. Les devis (de renouvellement
  ou autres) ne sont pas repris. Ni contrat qui ne se renouvelle pas (Voyage non annuel, Transport hors police annuelle hors GUCE :
  règle du 2026-12-02, production/contrats_renouvelables.py), ni police résiliée, ni Santé (Oreole Santé et MINENE ont leur propre
  courrier), ni l'IA, la RC ou l'AFA d'un package Oreole Santé ou MINENE.
"""

from collections import defaultdict
from datetime import date, timedelta

from django.db import DatabaseError, connection
from rest_framework import permissions, status
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.response import Response

from configuration_api.parametrage import entier_parametre, valeur_parametre
from production.contrats_renouvelables import sql_se_renouvelle
from production.minene_connexes import OFFRE_IA, OFFRE_RC, OFFRES_SANTE_MINENE
from production.renouvellement import AUTHENTIFICATION, CODES_BASE

# Hors du courrier des autres branches : Santé (« ce courrier est pour les branches hormis santé », 2026-12-01 : Oreole Santé et
# MINENE ont le leur) et contrats qui ne se renouvellent pas (Voyage non annuel, Transport : production/contrats_renouvelables.py)
ID_PRODUIT_SANTE = 5
OFFRES_MINENE = tuple(OFFRES_SANTE_MINENE) + (OFFRE_IA, OFFRE_RC)
# Horizon des contrats repris dans le courrier : valeur d'origine du réglage alertes.courrier_horizon_jours (Le cabinet & règles de gestion)
JOURS_APRES = 200

# ------------------------------------------------------------------ textes d'origine (modèles OREOLE du 2026-12-01)
# Un paragraphe par ligne ; **texte** imprimé en gras, comme dans les modèles ; champs entre accolades remplacés à l'impression
# (frontend/src/utils/courrierRenouvellement.js). configuration_api 0115 les reprend comme valeurs d'origine des réglages.
CIMA = ("Conformément aux dispositions de **l'article 13 nouveau du Code des Assurances - Code CIMA**, la prise d'effet du contrat "
        "d'assurance est subordonnée au paiement de la prime par le souscripteur. Cette disposition vient d'être rappelée avec plus de "
        "fermeté le 13 novembre 2026 par la Tutelle.")
FERMETURE = ("**Nous voudrions attirer votre attention sur le fait que le {echeance}, sera un {jour_echeance}. Par conséquent, nos locaux "
             "seront fermés à compter du {jour_echeance} {echeance} à 17:45 et ouvriront le {reouverture} à 7:45.**")
REGLEMENT = ("Nous vous prions de prendre toutes les dispositions, pour le règlement de la prime **avant le {echeance} afin de ne pas "
             "rester sans assurances%s pendant le très long week-end des fêtes de cette fin d'année {annee_echeance}.**")
CONCLUSION = ("Nous vous souhaitons bonne réception de la présente et profitons de cette correspondance pour vous réaffirmer notre "
              "engagement à toujours vous servir.")
POLITESSE = "Veuillez agréer, {appellation}, nos distinguées salutations."
SIGNATAIRE = "LE DIRECTEUR GENERAL\nYvette DA"
SANTE = {
    "Introduction": ("Nous vous transmettons par la présente le point des assurés, des dépenses sur {mois_consommations} mois et la "
                     "prime de renouvellement au {renouvellement}."),
    "Corps": (CIMA + "\nAfin de permettre que votre contrat qui arrive à échéance au {echeance}, soit renouvelé au **{renouvellement}**, "
              "vous trouverez en annexe de la présente la facture de prime d'Assurance **OREOLE SANTE {annee}.**"),
    "FinAnnee": FERMETURE + "\n" + REGLEMENT % " santé",
    "Conclusion": CONCLUSION, "Politesse": POLITESSE,
    "Pieces": "Facture de renouvellement {annee}\nEtat détaillé des consommations au {date_consommations}",
    "Signataire": SIGNATAIRE,
    # Consommations arrêtées à la fin du mois précédant le courrier (courrier de novembre : 31 octobre)
    "DelaiConsommations": 1,
}
TEXTES = {
    # Package Oreole Santé (sante/oreole.py) ; dépenses sur 10 mois, nombre fixé par l'utilisateur le 2026-12-01
    "oreole": {"Prefixe": "oreole.courrier_", "Objet": "RENOUVELLEMENT ASSURANCES {annee}", **SANTE, "MoisDepenses": 10},
    # MINENE Santé + IA + RC chef de famille (même courrier, objet MINENE) ; dépenses sur 9 mois (fixé le 2026-12-01)
    "minene": {"Prefixe": "sante.minene.courrier_", "Objet": "RENOUVELLEMENT ASSURANCES MINENE {annee}", **SANTE, "MoisDepenses": 9},
    # Toutes les branches hormis la Santé : polices d'un client renouvelées à la même date, avis d'échéance en annexe
    "divers": {
        "Prefixe": "courrier.renouvellement_", "Objet": "RENOUVELLEMENT ASSURANCES {annee}",
        "Introduction": ("Nous vous transmettons par la présente les avis d'échéances de vos différents contrats de renouvellement au "
                         "{renouvellement}."),
        "Corps": (CIMA + "\nAfin de permettre à tous vos contrats qui arrivent à échéance au {echeance}, d'être renouvelés au "
                  "**{renouvellement}**, vous trouverez en annexe de la présente les différentes factures de renouvellements **{annee}.**"),
        "FinAnnee": FERMETURE + "\n" + REGLEMENT % "",
        "Conclusion": CONCLUSION, "Politesse": POLITESSE,
        "Pieces": "Factures de renouvellement {annee}\nAvis d'échéance",
        "Signataire": SIGNATAIRE,
        "AvisTitre": "AVIS D'ÉCHÉANCE",
        "AvisIntroduction": "Contrats arrivant à échéance le **{echeance}**, à renouveler au **{renouvellement}**",
    },
}
# Champ renvoyé à l'écran -> suffixe de la clé du réglage (lephare_parametre)
SUFFIXES = {"Objet": "objet", "Introduction": "introduction", "Corps": "corps", "FinAnnee": "fin_annee", "Conclusion": "conclusion",
            "Politesse": "politesse", "Pieces": "pieces", "Signataire": "signataire", "DelaiConsommations": "delai_consommations",
            "MoisDepenses": "mois_depenses", "AvisTitre": "avis_titre", "AvisIntroduction": "avis_introduction"}
ENTIERS = ("DelaiConsommations", "MoisDepenses")

# ------------------------------------------------------------------ réglages de l'administration (configuration_api/parametrage_courriers.py)
GRAS = " ; **texte** imprimé en gras"
# Champ -> (libellé, aide, type) ; l'ordre d'affichage est celui du dictionnaire
CHAMPS = {
    "Objet": ("Objet", "Imprimé après « OBJET : ».", "texte"),
    "Introduction": ("Introduction", "Premier paragraphe, après l'appellation. Une ligne par paragraphe" + GRAS + ".", "texte_long"),
    "Corps": ("Corps du courrier", "Paragraphes qui suivent l'introduction. Une ligne par paragraphe" + GRAS + ".", "texte_long"),
    "FinAnnee": ("Fin d'année", "Imprimé seulement pour un renouvellement au 1er janvier. Une ligne par paragraphe" + GRAS + ".", "texte_long"),
    "Conclusion": ("Conclusion", "Paragraphe avant la formule de politesse" + GRAS + ".", "texte_long"),
    "Politesse": ("Formule de politesse", "", "texte"),
    "Pieces": ("Pièces jointes", "Une pièce par ligne.", "texte_long"),
    "Signataire": ("Signataire", "Première ligne au-dessus de la signature et du cachet du cabinet, dernière ligne en dessous.", "texte_long"),
    "MoisDepenses": ("Mois de dépenses", "Nombre de mois de dépenses annoncé dans le courrier (champ {mois_consommations}).", "entier"),
    "DelaiConsommations": ("Arrêté des consommations",
                           "Mois entre la fin des consommations et le courrier : 1 pour un courrier de novembre arrêté au 31 octobre.", "entier"),
    "AvisTitre": ("Avis d'échéance : titre", "Titre de la page jointe au courrier.", "texte"),
    "AvisIntroduction": ("Avis d'échéance : sous-titre", "Imprimé sous le titre" + GRAS + ".", "texte"),
}
# Courrier -> (titre à l'écran, groupe du réglage, ordre du premier réglage, description)
MODELES = {
    "oreole": ("Oreole Santé", "oreole_sante", 29, "Imprimé depuis un devis ou un contrat de renouvellement Oreole Santé."),
    "minene": ("MINENE", "minene_courrier", 1, "Imprimé depuis un devis ou un contrat de renouvellement MINENE."),
    "divers": ("Autres branches", "courrier_renouvellement", 1,
               "Toutes les branches hormis la Santé : imprimé depuis la fiche du client, avec l'avis d'échéance de ses contrats en cours "
               "renouvelés le même jour."),
}


def definition_reglage(cle):
    """(modèle, champ) d'une clé de réglage de courrier, None si la clé n'en est pas une."""
    for modele, origine in TEXTES.items():
        if cle.startswith(origine["Prefixe"]):
            suffixe = cle[len(origine["Prefixe"]):]
            for champ, s in SUFFIXES.items():
                if s == suffixe and champ in origine:
                    return modele, champ
    return None


def valeurs_reglage(modele, champ):
    """Colonnes d'un réglage de courrier (lephare_parametre) d'après sa définition : création au premier enregistrement."""
    libelle, aide, type_ = CHAMPS[champ]
    _titre, groupe, ordre, _description = MODELES[modele]
    entier = type_ == "entier"
    valeur = str(TEXTES[modele][champ])
    return {
        "Groupe": groupe, "Libelle": libelle, "Aide": aide, "Type": type_, "Valeur": valeur, "ValeurOrigine": valeur,
        "Unite": "mois" if entier else "", "Minimum": (1 if champ == "MoisDepenses" else 0) if entier else None,
        "Maximum": 12 if entier else None, "Ordre": ordre + list(CHAMPS).index(champ),
    }


def textes_courrier(modele):
    """Textes du courrier `modele` (oreole, minene, divers) : réglages de l'administration, textes d'origine à défaut."""
    origine = TEXTES[modele]
    textes = {}
    for champ, suffixe in SUFFIXES.items():
        if champ not in origine:
            continue
        valeur = valeur_parametre(origine["Prefixe"] + suffixe, origine[champ])
        if champ in ENTIERS:
            try:
                valeur = int(valeur)
            except (TypeError, ValueError):
                valeur = origine[champ]
        textes[champ] = valeur if champ in ENTIERS else str(valeur)
    return textes


def _lignes(cursor, sql, params=None):
    cursor.execute(sql, params or [])
    colonnes = [c[0] for c in cursor.description]
    return [dict(zip(colonnes, l)) for l in cursor.fetchall()]


def _client_demande(cursor, params):
    """Client du courrier : ?client=, sinon celui du devis ou du contrat. None si rien ne correspond."""
    for cle, sql in (("client", "SELECT idclient FROM stdclient WHERE idclient = %s"),
                     ("devis", "SELECT idclient FROM stddevis WHERE iddevis = %s"),
                     ("contrat", "SELECT idclient FROM stdcontrat WHERE idcontrat = %s")):
        valeur = str(params.get(cle) or "").strip()
        if valeur:
            if not valeur.isdigit():
                return None
            cursor.execute(sql, [int(valeur)])
            ligne = cursor.fetchone()
            return ligne[0] if ligne else None
    return None


def echeances_du_client(cursor, id_client, aujourdhui=None):
    """Contrats en cours du client (branches hormis la Santé) qui arrivent à échéance d'ici alertes.courrier_horizon_jours jours (200 à
    l'origine), groupés par date de renouvellement, de la plus proche à la plus lointaine."""
    aujourdhui = aujourdhui or date.today()
    fin = aujourdhui + timedelta(days=entier_parametre("alertes.courrier_horizon_jours", JOURS_APRES))
    periodes = _lignes(cursor, f"""
        SELECT c.idcontrat, c.iddevis, c.numeropolice, c.idproduit, a.codeavenant, c.dateeffet::date AS effet,
               c.dateexpiration::date AS expiration, COALESCE(c.primettc, 0) AS primettc, p.libelleproduit AS branche,
               co.raisonsociale AS compagnie, TRIM(COALESCE(asr.nom, '') || ' ' || COALESCE(asr.prenoms, '')) AS assure,
               -- Courrier propre : package Oreole Santé (une de ses trois polices) ou MINENE (Santé, IA ou RC chef de famille)
               (EXISTS (SELECT 1 FROM lephare_oreole_package op WHERE c.iddevis IN (op.iddevis_sante, op.iddevis_ia, op.iddevis_afa))
                OR EXISTS (SELECT 1 FROM stddevisdetail dd WHERE dd.iddevis = c.iddevis AND dd.idoffre IN {OFFRES_MINENE})
                OR EXISTS (SELECT 1 FROM stdfiliale f WHERE f.iddevis = c.iddevis AND f.idoffresante IN {OFFRES_SANTE_MINENE})) AS courrier_propre
        FROM stdcontrat c
        JOIN stdavenant a ON a.idavenant = c.idavenant
        LEFT JOIN stdproduit p ON p.idproduit = c.idproduit
        LEFT JOIN stdcompagnie co ON co.idcompagnie = c.idcompagnie
        LEFT JOIN stdclient asr ON asr.idclient = COALESCE(NULLIF(c.idassure, 0), c.idclient)
        WHERE c.idclient = %s AND a.codeavenant IN {CODES_BASE} AND COALESCE(c.idcontratannulation, 0) = 0
          AND c.idproduit <> {ID_PRODUIT_SANTE} AND c.dateeffet IS NOT NULL AND c.dateexpiration IS NOT NULL
          AND {sql_se_renouvelle('c')}
        ORDER BY c.numeropolice, c.dateeffet DESC, c.idcontrat DESC
    """, [id_client])
    resiliations = defaultdict(list)
    for l in _lignes(cursor, """
            SELECT c.numeropolice, c.dateeffet::date AS effet FROM stdcontrat c JOIN stdavenant a ON a.idavenant = c.idavenant
            WHERE c.idclient = %s AND a.codeavenant = 'RES' AND COALESCE(c.idcontratannulation, 0) = 0""", [id_client]):
        resiliations[l["numeropolice"]].append(l["effet"])

    par_police = defaultdict(list)
    for p in periodes:
        par_police[p["numeropolice"]].append(p)

    echeances = defaultdict(list)
    for police, liste in par_police.items():
        # Contrat en cours : la période en vigueur aujourd'hui ; les devis (de renouvellement ou autres) ne sont pas repris
        en_cours = next((p for p in liste if p["effet"] <= aujourdhui <= p["expiration"]), None)
        if not en_cours or en_cours["courrier_propre"] or any(r >= en_cours["effet"] for r in resiliations.get(police, [])):
            continue
        renouvellement = en_cours["expiration"] + timedelta(days=1)
        if renouvellement <= fin:
            echeances[renouvellement].append({
                "IdContrat": en_cours["idcontrat"], "NumeroPolice": police, "IdProduit": en_cours["idproduit"],
                "Branche": en_cours["branche"] or "", "Compagnie": en_cours["compagnie"] or "", "Assure": en_cours["assure"] or "",
                "DateEffet": en_cours["effet"].isoformat(), "DateExpiration": en_cours["expiration"].isoformat(),
                "PrimeTtc": float(en_cours["primettc"]),
            })
    return [
        {"Renouvellement": jour.isoformat(), "Echeance": (jour - timedelta(days=1)).isoformat(),
         "Contrats": sorted(contrats, key=lambda c: (c["Branche"], c["NumeroPolice"]))}
        for jour, contrats in sorted(echeances.items())
    ]


@api_view(["GET"])
@authentication_classes(AUTHENTIFICATION)
@permission_classes([permissions.IsAuthenticated])
def courrier_renouvellement(request):
    """?modele=minene|divers ajoute les textes de ce courrier (Oreole Santé : référentiels de sante/oreole.py)."""
    from sante.oreole import _coordonnees  # import local : sante.oreole lit textes_courrier

    modele = str(request.query_params.get("modele") or "").strip()
    try:
        with connection.cursor() as cursor:
            id_client = _client_demande(cursor, request.query_params)
            souscripteur = _coordonnees(cursor, id_client) if id_client else None
            if not souscripteur:
                return Response({"error": "Client introuvable."}, status=status.HTTP_404_NOT_FOUND)
            reponse = {"Souscripteur": souscripteur, "Echeances": echeances_du_client(cursor, id_client)}
            if modele in TEXTES:
                reponse["Textes"] = textes_courrier(modele)
            return Response(reponse)
    except DatabaseError as erreur:
        return Response({"error": str(erreur).split("\n")[0]}, status=status.HTTP_400_BAD_REQUEST)
