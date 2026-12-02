"""
Liste des ayants droit de l'IA MINENE d'une police Santé : document « Liste des ayants droit (IA MINENE) » de la fiche
d'un contrat Santé MINENE (GET /api/ayantdroitminene/<police>?contrat=<idcontrat>).

Demande du 2026-12-02 : « faire la liste des ayants droit, si aucun ayant droit mettre juste « ayant droit » ».
L'ancienne lecture, reprise d'URANUS, cherchait l'assuré par stdclient.adresse2 = numéro de police : elle ne trouvait
personne et la liste sortait vide.

Assurés de l'IA MINENE = adhérents Santé en vigueur sur la période du contrat (incorporations comprises, retirés
écartés : devis de composition de la période, comme la liste des assurés). Pour chacun :
- ses ayants droit IA (stdayantdroitia de sa fiche client) s'il est assuré d'une IA rattachée à la police sur la
  période (lignes du devis IA, matricule = fiche client) ;
- sinon ses affiliés Santé (conjoint, enfants), que l'émission du package copie comme ayants droit IA
  (minene_package._completer_ia) : cas d'une ancienne IA écrite sur le seul assuré principal.
Un assuré sans ayant droit est imprimé avec la seule mention « Ayant droit ».
"""
import re

from .periode_contrat import periode_contrat

ID_PRODUIT_SANTE, ID_PRODUIT_IA = 5, 2
CODES_BASE = ("AFN", "REN", "RPP", "TRP")


def _lignes(cursor, sql, params=None):
    cursor.execute(sql, params or [])
    colonnes = [c[0] for c in cursor.description]
    return [dict(zip(colonnes, l)) for l in cursor.fetchall()]


def _cle(*parties):
    """Nom comparable : majuscules, espaces réduits."""
    return re.sub(r"\s+", " ", " ".join(str(p or "") for p in parties)).strip().upper()


def _periode(cursor, police, id_contrat):
    """Période du contrat demandé s'il porte bien cette police, sinon celle du dernier contrat Santé de base de la police."""
    if id_contrat:
        periode = periode_contrat(cursor, id_contrat)
        if periode and (periode["NumeroPolice"] or "").strip() == police and periode["IdProduit"] == ID_PRODUIT_SANTE:
            return periode
    cursor.execute(f"""SELECT c.idcontrat FROM stdcontrat c JOIN stdavenant a ON a.idavenant = c.idavenant
                       WHERE c.idproduit = {ID_PRODUIT_SANTE} AND TRIM(c.numeropolice) = %s AND a.codeavenant IN {CODES_BASE}
                         AND COALESCE(c.idcontratannulation, 0) = 0
                       ORDER BY c.dateeffet DESC, c.idcontrat DESC LIMIT 1""", [police])
    ligne = cursor.fetchone()
    return periode_contrat(cursor, ligne[0]) if ligne else None


def composer(adherents, clients_ia, ayants_par_client, affilies_par_adherent):
    """Liste par assuré, sans base : adhérents [{idadherent, nom, prenom}] dans l'ordre ; clients_ia [{idclient, nom, prenoms}]
    assurés des IA de la période ; ayants_par_client {idclient: [ayant droit]} ; affilies_par_adherent {idadherent: [ayant
    droit]} déjà traduits (qualité). Rapprochement adhérent -> fiche client par nom et prénoms, sinon par le seul nom s'il
    est unique parmi les fiches restantes."""
    restants = list(clients_ia)

    def prendre(test, unique=False):
        trouves = [c for c in restants if test(c)]
        if trouves and (not unique or len(trouves) == 1):
            restants.remove(trouves[0])
            return trouves[0]
        return None

    resultat = []
    for adherent in adherents:
        complet, nom = _cle(adherent["nom"], adherent["prenom"]), _cle(adherent["nom"])
        client = (prendre(lambda c: _cle(c["nom"], c["prenoms"]) == complet)
                  or prendre(lambda c: bool(nom) and _cle(c["nom"]) == nom, unique=True))
        if client:
            ayants, source = ayants_par_client.get(client["idclient"], []), "IA"
        else:
            ayants, source = affilies_par_adherent.get(adherent["idadherent"], []), "Sante"
        resultat.append({
            "IdAdherent": adherent["idadherent"], "IdClient": client["idclient"] if client else None,
            "Nom": (adherent["nom"] or "").strip(), "Prenoms": (adherent["prenom"] or "").strip(),
            "Source": source, "AyantsDroit": ayants,
        })
    return resultat


def ayants_droit_police(cursor, police, id_contrat=None):
    """Assurés de l'IA MINENE de la police sur la période et leurs ayants droit (voir l'en-tête du module) ; [] sans période."""
    from configuration_api.models import QualiteAyantDroit

    from .views import _build_lien_qualite_map

    police = (police or "").strip()
    periode = _periode(cursor, police, id_contrat) if police else None
    if not periode:
        return []
    id_devis = periode["IdDevisComposition"] or periode["IdDevisBase"]
    adherents = _lignes(cursor, """
        SELECT idadherent, TRIM(COALESCE(nom, '')) AS nom, TRIM(COALESCE(prenom, '')) AS prenom
        FROM stdadherent WHERE iddevis = %s AND COALESCE(actif, TRUE) ORDER BY idadherent""", [id_devis])
    if not adherents:
        return []
    # Assurés des IA rattachées à la police sur la période (affaire nouvelle, renouvellement, incorporations) : matricule = fiche
    # client sur 20 chiffres ; comparaison en texte (un matricule non numérique ne fait pas échouer la lecture)
    clients_ia = _lignes(cursor, f"""
        SELECT cl.idclient, TRIM(COALESCE(cl.nom, '')) AS nom, TRIM(COALESCE(cl.prenoms, '')) AS prenoms, MIN(dd.iddevisdetail) AS ordre
        FROM stdcontrat ct
        JOIN stddevisdetail dd ON dd.iddevis = ct.iddevis
        JOIN stdclient cl ON cl.idclient::text = NULLIF(LTRIM(TRIM(COALESCE(dd.matricule, '')), '0'), '')
        WHERE ct.idproduit = {ID_PRODUIT_IA} AND TRIM(COALESCE(ct.numeropoliceconnexe, '')) = %s
          AND COALESCE(ct.idcontratannulation, 0) = 0 AND ct.dateeffet::date BETWEEN %s::date AND %s::date
        GROUP BY cl.idclient, cl.nom, cl.prenoms ORDER BY ordre""", [police, periode["DateEffet"], periode["DateExpiration"]])

    qualites = {q.id_qualite: (q.libelle_qualite_ayant_droit or "").strip() for q in QualiteAyantDroit.objects.all()}
    ayants_par_client = {}
    if clients_ia:
        for a in _lignes(cursor, """
                SELECT idassure, idqualiteayantdroit, TRIM(COALESCE(nomayantdroit, '')) AS nom, TRIM(COALESCE(prenomsayantdroit, '')) AS prenoms,
                       COALESCE(part, 0) AS part
                FROM stdayantdroitia WHERE idassure = ANY(%s) ORDER BY idayantdroit""", [[c["idclient"] for c in clients_ia]]):
            ayants_par_client.setdefault(a["idassure"], []).append({
                "libelle_qualite": qualites.get(a["idqualiteayantdroit"], ""), "nom_ayant_droit": a["nom"],
                "prenoms_ayant_droit": a["prenoms"], "part": float(a["part"] or 0),
            })

    # Affiliés Santé traduits comme à l'émission du package : lien -> qualité, l'adhérent lui-même (sans qualité) écarté
    liens = _build_lien_qualite_map()
    affilies_par_adherent = {}
    for f in _lignes(cursor, """
            SELECT idadherent, TRIM(COALESCE(lien, '')) AS lien, TRIM(COALESCE(nom, '')) AS nom, TRIM(COALESCE(prenom, '')) AS prenom
            FROM stdaffilie WHERE idadherent = ANY(%s) AND COALESCE(actif, TRUE) ORDER BY idaffilie""",
            [[a["idadherent"] for a in adherents]]):
        qualite = liens.get(f["lien"])
        if qualite:
            affilies_par_adherent.setdefault(f["idadherent"], []).append({
                "libelle_qualite": qualites.get(qualite, ""), "nom_ayant_droit": f["nom"], "prenoms_ayant_droit": f["prenom"], "part": 0,
            })
    return composer(adherents, clients_ia, ayants_par_client, affilies_par_adherent)
