# Automobile NSIA : manuel tarifaire v4 (« TARIF AUTOMOBILE CLASSIQUE », dossier TARIF_REVISE reçu le 2026-12-16), qui corrige
# le barème en place. Les devis et contrats enregistrés gardent leurs montants ; AMSA, SUNU et les offres TECK, ACCACIA,
# BAOBAB, EBENE ne changent pas.
# - 201 et 212 : collision 3,80 % ; vol des accessoires 3 % (minimum 10 000), vandalisme compris ; protection conducteur
#   ouverte en 201 (25 % de la RC, minimum 26 250).
# - 202 et 203 : dommages 4,20 %, collision 4,00 %, vol des accessoires 3 % (minimum 10 000), vandalisme compris ; employés
#   transportés 2 500 F par personne (202) ; aucune surprime de remorque pour un tracteur routier ; grille du vol et de
#   l'incendie (203) : véhicule récent = moins de 2 ans.
# - 209 : vol 2,10 ‰, incendie 10,50 ‰ (bitumeuses) ou 1,60 ‰, RC avec remorque 86 269 ; offre avec dommages, vol, incendie.
# - Défense-recours avec dommages ou collision : 4 240 F. Individuelle chauffeur : 10 000 F et ses capitaux.
# - Sécurité routière : 63 primes recalculées (2 x 0,025 % du capital par place + frais de traitement).
# - Offres VTC : garanties et taux du tarif spécial VTC, RC et recours au Pool TPV.
# - Franchises : vol 10 % (min. 250 000), accessoires 10 % (10 000 à 50 000), dommages du 202 sans franchise.
# Les lignes modifiées ou supprimées sont gardées dans lephare_tarif_nsia_sauvegarde pour le retour en arrière.
# Retour : python manage.py migrate production 0258 (une offre créée ici et déjà utilisée par un devis est désactivée).

import json

from django.db import migrations

from uranus.utils.migrations import load_sql_upgrade

NSIA = 1
CLES = {
    "stdtarifdetail": "iddetail",
    "stdoffre": "idoffre",
    "stdoffregarantie": "idoffregarantie",
    "stdformulesecuriteroutiere": "idformule",
    "stdtauxtaxegarantieproduit": "id",
    "lephare_auto_regle_interaction": "id",
    "lephare_parametre": "cle",
}
# Ordre du retour : les garanties des offres avant les offres
ORDRE_RETOUR = [
    "stdoffregarantie", "stdtarifdetail", "stdformulesecuriteroutiere", "stdtauxtaxegarantieproduit",
    "lephare_auto_regle_interaction", "lephare_parametre", "stdoffre",
]

# (tarifs, sous-garanties, taux en ‰, prime minimum) ; vandalisme (14) compris dans le vol des accessoires (15)
TAUX = [
    ((89, 99), (8,), "38", "0"),
    ((90, 91), (7,), "42", "0"),
    ((90, 91), (8,), "40", "0"),
    ((89, 90, 91, 99), (15,), "30", "10000"),  # manuel v4 : 20 000, ramené à 10 000 le 2026-12-16
    ((89, 90, 91, 99), (14,), "0", "0"),
    ((112, 118), (7,), "76.5", "0"),
    ((112, 118), (10, 12, 13), "1.75", "0"),
    ((113, 114, 115, 116, 117), (170,), "250", "26250"),
]
# Individuelle chauffeur : 10 000 F, décès 1 000 000, invalidité 2 000 000, frais de traitement 100 000
INDIVIDUELLE_CHAUFFEUR = (10000, 1000000, 2000000, 100000)
TARIFS_INDIVIDUELLE_CHAUFFEUR = (90, 91, 94, 95, 97, 119, 120, 121, 122, 123)
TARIFS_VTC = (112, 118)

# Frais de traitement de la sécurité routière : capital -> primes de 3 à 9 places
FRAIS_TRAITEMENT = {
    100000: (3900, 4500, 5150, 5950, 6845, 7870, 9050),
    150000: (4500, 5175, 5950, 6845, 7870, 9050, 10950),
    200000: (5400, 6210, 7140, 8215, 9445, 11030, 13680),
    250000: (6300, 7245, 8330, 9585, 11020, 13010, 16110),
    300000: (7200, 8280, 9520, 10950, 12595, 14980, 18845),
    350000: (8280, 9525, 10950, 12595, 14485, 17025, 20865),
    400000: (9360, 10770, 12380, 14240, 16375, 19070, 22885),
    450000: (10440, 12015, 13810, 15885, 18265, 21115, 24905),
    500000: (11520, 13250, 15235, 17520, 20150, 23170, 26970),
}

# Franchises : (sous-garanties, taux, minimum, maximum)
FRANCHISE_VOL = ("10", "250000", "0")
FRANCHISE_ACCESSOIRES = ("10", "10000", "50000")

OFFRES_VTC = (88, 94)
GARANTIES_VTC = (7, 9, 10, 12, 13, 16)

# Offres créées : libellé, offre modèle, garanties ajoutées à celles du modèle, franchises particulières
OFFRES = [
    ("OFFRE AUTOMOBILE TIERS SIMPLE + PROTECTION CONDUCTEUR", 4, (170,), {}),
    ("OFFRE AUTOMOBILE TIERS SIMPLE + INDIVIDUELLE CHAUFFEUR CATEGORIE 2", 47, (16,), {}),
    ("OFFRE AUTOMOBILE TIERS SIMPLE + INDIVIDUELLE CHAUFFEUR CATEGORIE 3", 52, (16,), {}),
    ("OFFRE ENGINS MOBILES DE CHANTIER TOUS RISQUES", 147, (4, 7, 10, 12, 13, 16),
     {7: ("20", "100000", "500000"), 12: FRANCHISE_VOL, 13: FRANCHISE_VOL}),
]

# clé, libellé, aide, type, valeur, unité, minimum, ordre
REGLAGES = [
    ("cat3.rc_engin_remorque", "Engin de chantier avec remorque : prime RC", "Catégorie 209 : prime RC annuelle d'un engin avec remorque.",
     "montant", "86269", "F", 0, 90),
    ("cat3.engin_incendie_autres", "Engin de chantier autre qu'une bitumeuse : taux incendie",
     "Catégorie 209, sur la valeur vénale ; le taux des bitumeuses est celui de la ligne Incendie du tarif.", "decimal", "1.6", "‰", 0, 91),
    ("vtc.age_maximum", "Offres VTC : âge maximum du véhicule", "Âge à la date d'effet au-delà duquel l'offre est refusée.",
     "entier", "2", "ans", 0, 1),
    ("vtc.duree_minimum_mois", "Offres VTC : durée minimum du contrat", "Contrat d'un an ferme : aucune durée plus courte.",
     "entier", "12", "mois", 1, 2),
]


def _modifier(curseur, table, sql_where, parametres, valeurs):
    """UPDATE des lignes visées, après sauvegarde de leur état ; renvoie le nombre de lignes."""
    _sauver(curseur, table, sql_where, parametres)
    affectations = ", ".join(f"{colonne} = %s" for colonne in valeurs)
    curseur.execute(f"UPDATE {table} SET {affectations} WHERE {sql_where}", [*valeurs.values(), *parametres])
    return curseur.rowcount


def _supprimer(curseur, table, sql_where, parametres):
    _sauver(curseur, table, sql_where, parametres)
    curseur.execute(f"DELETE FROM {table} WHERE {sql_where}", parametres)


def _sauver(curseur, table, sql_where, parametres):
    """État d'origine des lignes (la première sauvegarde d'une ligne est gardée)."""
    curseur.execute(
        f"""INSERT INTO lephare_tarif_nsia_sauvegarde (nomtable, cle, ligne)
            SELECT %s, t.{CLES[table]}::text, to_jsonb(t) FROM {table} AS t WHERE {sql_where}
            ON CONFLICT (nomtable, cle) DO NOTHING""", [table, *parametres])


def _inserer(curseur, table, valeurs):
    """INSERT d'une ligne, notée sans état d'origine (supprimée au retour) ; renvoie sa clé."""
    curseur.execute(
        f"INSERT INTO {table} ({', '.join(valeurs)}) VALUES ({', '.join(['%s'] * len(valeurs))}) RETURNING {CLES[table]}",
        list(valeurs.values()))
    cle = curseur.fetchone()[0]
    curseur.execute(
        "INSERT INTO lephare_tarif_nsia_sauvegarde (nomtable, cle, ligne) VALUES (%s, %s, NULL) ON CONFLICT (nomtable, cle) DO NOTHING",
        [table, str(cle)])
    return cle


def _lignes(curseur, sql, parametres=()):
    curseur.execute(sql, parametres)
    colonnes = [c[0] for c in curseur.description]
    return [dict(zip(colonnes, ligne)) for ligne in curseur.fetchall()]


def _recaler(curseur, table):
    """Séquence de la table après ses clés existantes (lignes reprises d'URANUS avec leur identifiant)."""
    cle = CLES[table]
    curseur.execute(
        f"SELECT setval(pg_get_serial_sequence('public.{table}', '{cle}'), GREATEST((SELECT COALESCE(MAX({cle}), 1) FROM {table}), 1))")


def _tarifs(curseur):
    for tarifs, garanties, taux, minimum in TAUX:
        _modifier(curseur, "stdtarifdetail", "idtarif = ANY(%s) AND idgarantie = ANY(%s)", [list(tarifs), list(garanties)],
                  {"taux": taux, "primemin": minimum})
    prime, deces, ipp, frais = INDIVIDUELLE_CHAUFFEUR
    forfait = {"taux": 0, "primemin": 0, "primegar": prime, "deces": deces, "ipp": ipp, "fraismed": frais}
    _modifier(curseur, "stdtarifdetail", "idtarif = ANY(%s) AND idgarantie = 16", [list(TARIFS_INDIVIDUELLE_CHAUFFEUR)], forfait)
    # Lignes absentes : individuelle chauffeur des tarifs VTC, protection conducteur du tarif 89 (201)
    absentes = [(tarif, 16, forfait) for tarif in TARIFS_VTC]
    absentes.append((89, 170, {"taux": 250, "primemin": 26250, "primegar": 0}))
    for tarif, garantie, valeurs in absentes:
        if _lignes(curseur, "SELECT 1 FROM stdtarifdetail WHERE idtarif = %s AND idgarantie = %s", [tarif, garantie]):
            _modifier(curseur, "stdtarifdetail", "idtarif = %s AND idgarantie = %s", [tarif, garantie], valeurs)
            continue
        modele = _lignes(curseur, "SELECT * FROM stdtarifdetail WHERE idtarif = %s AND idgarantie = 7 ORDER BY iddetail LIMIT 1", [tarif])
        if not modele:
            continue
        ligne = {c: v for c, v in modele[0].items() if c != "iddetail"}
        ligne.update({"idgarantie": garantie, "taux": 0, "primemin": 0, "primegar": 0, "deces": 0, "ipp": 0, "fraismed": 0, **valeurs})
        _inserer(curseur, "stdtarifdetail", ligne)


def _securite_routiere(curseur):
    for f in _lignes(curseur, "SELECT idformule, capitaldeces, capitalipp, capitalft, nombreplace FROM stdformulesecuriteroutiere"
                              " WHERE idcompagnie = %s", [NSIA]):
        frais = FRAIS_TRAITEMENT.get(int(f["capitalft"]))
        if not frais or not 3 <= f["nombreplace"] <= 9:
            continue
        # 0,025 % du capital décès et du capital invalidité, par place
        prime = round((f["capitaldeces"] + f["capitalipp"]) * f["nombreplace"] / 4000) + frais[f["nombreplace"] - 3]
        _modifier(curseur, "stdformulesecuriteroutiere", "idformule = %s", [f["idformule"]], {"primenette": prime})


def _franchises(curseur):
    automobile = "idcompagnie = %s AND idoffre IN (SELECT o.idoffre FROM stdoffre o JOIN stdtarif f ON f.idtarif = o.idtarif WHERE f.codecategorie LIKE '2%%')"
    colonnes = ("tauxfranchise", "franchiseminimum", "franchisemaximum")
    _modifier(curseur, "stdoffregarantie", f"{automobile} AND idsousgarantie IN (14, 15)", [NSIA], dict(zip(colonnes, FRANCHISE_ACCESSOIRES)))
    _modifier(curseur, "stdoffregarantie", f"{automobile} AND idsousgarantie IN (12, 13) AND tauxfranchise = 0", [NSIA], dict(zip(colonnes, FRANCHISE_VOL)))
    # Offre « TOUS RISQUES CATEGORIE 2 » : dommages sans franchise (celle de 50 000 F du 203 est gardée)
    _modifier(curseur, "stdoffregarantie", "idcompagnie = %s AND idoffre = 46 AND idsousgarantie = 7", [NSIA], dict(zip(colonnes, ("0", "0", "0"))))


def _offres_vtc(curseur):
    _supprimer(curseur, "stdoffregarantie", "idcompagnie = %s AND idoffre = ANY(%s) AND NOT (idsousgarantie = ANY(%s))",
               [NSIA, list(OFFRES_VTC), list(GARANTIES_VTC)])
    _modifier(curseur, "stdoffregarantie", "idcompagnie = %s AND idoffre = ANY(%s) AND idsousgarantie IN (7, 12, 13)", [NSIA, list(OFFRES_VTC)],
              {"tauxfranchise": "10", "franchiseminimum": "250000", "franchisemaximum": "0"})
    for offre in OFFRES_VTC:
        if _lignes(curseur, "SELECT 1 FROM stdoffregarantie WHERE idcompagnie = %s AND idoffre = %s LIMIT 1", [NSIA, offre]):
            _ajouter_garantie(curseur, offre, 16)


def _ajouter_garantie(curseur, offre, garantie, franchise=("0", "0", "0")):
    if _lignes(curseur, "SELECT 1 FROM stdoffregarantie WHERE idcompagnie = %s AND idoffre = %s AND idsousgarantie = %s", [NSIA, offre, garantie]):
        return
    taux, minimum, maximum = franchise
    _inserer(curseur, "stdoffregarantie", {
        "idoffre": offre, "idsousgarantie": garantie, "idcompagnie": NSIA, "tauxfranchise": taux, "franchiseminimum": minimum,
        "franchisemaximum": maximum, "ordreaffichage": 0})


def _offres(curseur):
    for libelle, modele, ajoutees, franchises in OFFRES:
        if _lignes(curseur, "SELECT 1 FROM stdoffre WHERE libelleoffre = %s", [libelle]):
            continue
        offre_modele = _lignes(curseur, "SELECT * FROM stdoffre WHERE idoffre = %s", [modele])
        if not offre_modele:
            continue
        ligne = {c: v for c, v in offre_modele[0].items() if c != "idoffre"}
        offre = _inserer(curseur, "stdoffre", {**ligne, "libelleoffre": libelle, "actif": True})
        garanties = [g["idsousgarantie"] for g in _lignes(
            curseur, "SELECT idsousgarantie FROM stdoffregarantie WHERE idcompagnie = %s AND idoffre = %s ORDER BY 1", [NSIA, modele])]
        for garantie in (*garanties, *ajoutees):
            _ajouter_garantie(curseur, offre, garantie, franchises.get(garantie, ("0", "0", "0")))


def _regles(curseur):
    regle = "idcompagnie = %s AND idsousgarantie = %s AND type = %s"
    source = "Manuel tarifaire NSIA v4"
    _modifier(curseur, "lephare_auto_regle_interaction", f"{regle} AND primeannuelle = 4200", [NSIA, 4, "PRIME_SI"], {
        "primeannuelle": 4240, "modifiepar": source,
        "commentaire": "Défense-recours : forfait de 4 240 F (au lieu de 7 950 F) avec les dommages au véhicule ou la collision. "
                       "Catégories 3 et 4 : 10 % de la RC sans lien avec les dommages."})
    _modifier(curseur, "lephare_auto_regle_interaction", regle, [NSIA, 14, "REQUIERT"], {
        "liees": "15", "modifiepar": source,
        "commentaire": "Vandalisme : compris dans le vol des accessoires, ne se souscrit pas sans lui."})
    _modifier(curseur, "lephare_auto_regle_interaction", regle, [NSIA, 170, "NON_PROPOSEE"], {
        "categories": "212", "modifiepar": source,
        "commentaire": "Protection conducteur : réservée aux véhicules de tourisme des personnes physiques (201)."})


def _reglages(curseur):
    for code, valeur in (("cat2.surprime_place_employes", "2500"), ("cat3.age_vehicule_neuf", "1")):
        _modifier(curseur, "lephare_parametre", "cle = %s", [f"auto.moteur.{NSIA}.{code}"], {"valeur": valeur, "valeurorigine": valeur})
    _modifier(curseur, "lephare_parametre", "cle = %s", [f"auto.moteur.{NSIA}.cat3.age_vehicule_neuf"], {
        "aide": "Âge en années révolues : 1 = véhicule de moins de 2 ans, grille « véhicule récent » ; au-delà, grille « véhicule ancien »."})
    for code, libelle, aide, type_, valeur, unite, minimum, ordre in REGLAGES:
        cle = f"auto.moteur.{NSIA}.{code}"
        if _lignes(curseur, "SELECT 1 FROM lephare_parametre WHERE cle = %s", [cle]):
            continue
        curseur.execute("SELECT now()")
        _inserer(curseur, "lephare_parametre", {
            "cle": cle, "groupe": "auto_moteur", "libelle": libelle, "aide": aide, "type": type_, "valeur": valeur, "valeurorigine": valeur,
            "unite": unite, "minimum": minimum, "ordre": ordre, "datemodification": curseur.fetchone()[0], "modifiepar": ""})


def _taxe(curseur):
    """Taux de taxe de la protection conducteur : absent, sa taxe serait restée à 0."""
    if not _lignes(curseur, "SELECT 1 FROM stdtauxtaxegarantieproduit WHERE idproduit = 1 AND idgarantie = 170"):
        modele = _lignes(curseur, "SELECT * FROM stdtauxtaxegarantieproduit WHERE idproduit = 1 AND idgarantie = 16 LIMIT 1")
        if modele:
            _inserer(curseur, "stdtauxtaxegarantieproduit", {**{c: v for c, v in modele[0].items() if c != "id"}, "idgarantie": 170})


def appliquer(apps, schema_editor):
    with schema_editor.connection.cursor() as curseur:
        for table in ("stdtarifdetail", "stdoffre", "stdoffregarantie", "stdtauxtaxegarantieproduit"):
            _recaler(curseur, table)
        for etape in (_tarifs, _securite_routiere, _franchises, _offres_vtc, _offres, _regles, _reglages, _taxe):
            etape(curseur)


def retablir(apps, schema_editor):
    with schema_editor.connection.cursor() as curseur:
        for table in ORDRE_RETOUR:
            cle = CLES[table]
            for ligne in _lignes(curseur, "SELECT cle, ligne FROM lephare_tarif_nsia_sauvegarde WHERE nomtable = %s", [table]):
                if ligne["ligne"] is None:
                    if table == "stdoffre" and _lignes(
                            curseur, "SELECT 1 FROM stddevis WHERE idoffre = %s UNION ALL SELECT 1 FROM stddevisdetail WHERE idoffre = %s"
                                     " UNION ALL SELECT 1 FROM stdcontratdetail WHERE idoffre = %s LIMIT 1", [int(ligne["cle"])] * 3):
                        curseur.execute("UPDATE stdoffre SET actif = FALSE WHERE idoffre = %s", [int(ligne["cle"])])
                        continue
                    curseur.execute(f"DELETE FROM {table} WHERE {cle}::text = %s", [ligne["cle"]])
                    continue
                origine = ligne["ligne"] if isinstance(ligne["ligne"], str) else json.dumps(ligne["ligne"])
                colonnes = list(json.loads(origine))
                curseur.execute(
                    f"INSERT INTO {table} SELECT * FROM jsonb_populate_record(NULL::{table}, %s::jsonb)"
                    f" ON CONFLICT ({cle}) DO UPDATE SET " + ", ".join(f"{c} = EXCLUDED.{c}" for c in colonnes if c != cle), [origine])


class Migration(migrations.Migration):

    dependencies = [
        ("production", "0258_accessoires_baremes_dates"),
    ]

    operations = [
        migrations.RunSQL(
            """CREATE TABLE IF NOT EXISTS public.lephare_tarif_nsia_sauvegarde (
                   nomtable varchar(60) NOT NULL,
                   cle varchar(100) NOT NULL,
                   ligne jsonb,
                   PRIMARY KEY (nomtable, cle)
               );
               COMMENT ON TABLE public.lephare_tarif_nsia_sauvegarde IS
                   'Lignes du tarif Auto NSIA avant le manuel v4 (production 0259) ; ligne NULL : ligne créée par la migration.';""",
            "DROP TABLE IF EXISTS public.lephare_tarif_nsia_sauvegarde;",
        ),
        migrations.RunSQL(*load_sql_upgrade(__file__, "functions/fn_garantie_offre_cat1_nsia", from_version=6, to_version=7)),
        migrations.RunSQL(*load_sql_upgrade(__file__, "functions/fn_garantie_offre_cat2_nsia", from_version=6, to_version=7)),
        migrations.RunSQL(*load_sql_upgrade(__file__, "functions/fn_garantie_offre_cat3_nsia", from_version=6, to_version=7)),
        migrations.RunSQL(*load_sql_upgrade(__file__, "functions/fn_lephare_auto_taux_reduction_cp", from_version=2, to_version=3)),
        migrations.RunPython(appliquer, retablir),
    ]
