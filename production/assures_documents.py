"""
Assurés d'un devis ou d'un contrat, pour la rubrique « Assuré » des documents imprimés (demande du 2026-12-22 : « la
distinction doit se faire sur les documents si les champs du souscripteur et de l'assuré est prévu »).

L'en-tête des devis de groupe porte le souscripteur comme assuré (idassure = idclient) : imprimée telle quelle, la
rubrique « Assuré » répétait l'entreprise ou l'organisme. Les personnes couvertes sont lues là où elles sont
enregistrées, sans rien modifier :
- Santé : adhérents (stdadherent) et personnes couvertes (stdaffilie, assuré principal compris) du devis, celui du
  contrat pour une police ;
- Individuelle Accidents et Vie : une ligne de détail par assuré (matricule = n° de client sur 20 chiffres).

Rendu : {"Branche", "Nombre" (adhérents en Santé, assurés sinon), "Personnes", "Principal" (nom de l'assuré unique),
"MemePersonne" (cet assuré est le souscripteur)} ; None pour les autres branches ou sans assuré enregistré, le document
garde alors l'assuré de l'en-tête.
"""
import unicodedata

ID_PRODUIT_IA = 2
ID_PRODUIT_SANTE = 5
ID_PRODUIT_VIE = 10


def _cle_nom(*parties):
    """Nom comparable : majuscules sans accents, mots dans l'ordre alphabétique (nom et prénoms parfois inversés)."""
    texte = " ".join(str(p or "").strip() for p in parties)
    texte = unicodedata.normalize("NFKD", texte).encode("ascii", "ignore").decode()
    return " ".join(sorted(texte.upper().split()))


def _nom(*parties):
    return " ".join(" ".join(str(p or "").strip() for p in parties).split())


def assures_document(cursor, iddevis=None, idcontrat=None):
    if idcontrat:
        cursor.execute(
            """SELECT c.idproduit, c.iddevis, c.idclient, cl.nom, cl.prenoms
               FROM stdcontrat c LEFT JOIN stdclient cl ON cl.idclient = c.idclient
               WHERE c.idcontrat = %s""",
            [idcontrat],
        )
    else:
        cursor.execute(
            """SELECT d.idproduit, d.iddevis, d.idclient, cl.nom, cl.prenoms
               FROM stddevis d LEFT JOIN stdclient cl ON cl.idclient = d.idclient
               WHERE d.iddevis = %s""",
            [iddevis],
        )
    ligne = cursor.fetchone()
    if not ligne:
        return None
    id_produit, id_devis, id_client, nom_client, prenoms_client = ligne
    souscripteur = _cle_nom(nom_client, prenoms_client)

    if id_produit == ID_PRODUIT_SANTE:
        if not id_devis:
            return None
        cursor.execute("SELECT nom, prenom FROM stdadherent WHERE iddevis = %s ORDER BY idadherent", [id_devis])
        adherents = cursor.fetchall()
        if not adherents:
            return None
        cursor.execute("SELECT count(*) FROM stdaffilie WHERE iddevis = %s", [id_devis])
        personnes = max(cursor.fetchone()[0] or 0, len(adherents))
        principal = _nom(*adherents[0]) if len(adherents) == 1 else None
        return {
            "Branche": "SANTE",
            "Nombre": len(adherents),
            "Personnes": personnes,
            "Principal": principal,
            "MemePersonne": bool(principal) and _cle_nom(*adherents[0]) == souscripteur,
        }

    if id_produit in (ID_PRODUIT_IA, ID_PRODUIT_VIE):
        table, cle, valeur = ("stdcontratdetail", "idcontrat", idcontrat) if idcontrat else ("stddevisdetail", "iddevis", iddevis)
        cursor.execute(
            f"""SELECT cl.idclient, cl.nom, cl.prenoms, dd.conducteur
                FROM {table} dd
                LEFT JOIN stdclient cl ON cl.idclient = CASE WHEN TRIM(dd.matricule) ~ '^0*[0-9]{{1,15}}$'
                                                         THEN TRIM(dd.matricule)::bigint END
                WHERE dd.{cle} = %s""",
            [valeur],
        )
        assures = cursor.fetchall()
        if not assures:
            return None
        principal = None
        meme = False
        if len(assures) == 1:
            id_assure, nom, prenoms, conducteur = assures[0]
            principal = _nom(nom, prenoms) or _nom(conducteur) or None
            meme = (id_assure is not None and id_assure == id_client) or (bool(principal) and _cle_nom(principal) == souscripteur)
        return {
            "Branche": "VIE" if id_produit == ID_PRODUIT_VIE else "IA",
            "Nombre": len(assures),
            "Personnes": len(assures),
            "Principal": principal,
            "MemePersonne": meme,
        }
    return None
