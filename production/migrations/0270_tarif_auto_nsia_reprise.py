# Automobile NSIA : reprise du paramétrage d'après le manuel tarifaire v4 (dossier TARIF_REVISE), catégorie 2 en tête.
# Moteur (fn_garantie_offre_cat1_nsia v8, cat2_nsia v9, cat3_nsia v9) :
# - recours express tarifé au taux du tarif sur la valeur vénale (manuel : 1 % en catégorie 1, 1,25 % en catégories 2 et 3) ; le
#   moteur ne calculait pas cette garantie, restée à 0 dans les offres tous risques ;
# - tracteur routier reconnu à tous ses usages (017, 020 et 021 des auto-écoles, 022 « tracteur routier (TPM) », 032 des véhicules
#   spéciaux) : RC du tracteur, sans surprime de remorque (seul 017 l'était ; un tracteur TPM était tarifé à sa charge utile) ;
# - catégorie 202 : Assist'Car seulement jusqu'à 3,5 tonnes de charge utile (« la garantie Assist'Car n'est applicable qu'aux
#   véhicules dont la charge utile est inférieure ou égale à 3,5 tonnes »), limite réglable dans « Montants du moteur » ; l'option
#   d'assistance choisie s'ajoute en catégorie 2 comme en catégories 1 et 3.
# Paramétrage :
# - offre 102 « TIERCE COLLISION CATÉGORIE 2 », vide : garanties de l'offre tous risques de la catégorie 2 (46), la collision
#   (4 % de la valeur à neuf, sans franchise) au lieu des dommages, sans recours anticipé ni sécurité routière (absents du manuel en
#   catégorie 2) ;
# - offre 105 « TIERS SIMPLE + SR CATÉGORIE 2 » : sa seule garantie NSIA, la sécurité routière, retirée (offre sans responsabilité
#   civile, qui donnait un devis sans RC) ; l'offre n'est plus proposée avec NSIA ;
# - réglage « Assist'Car : charge utile maximale » (3 500 kg) dans « Montants du moteur », catégorie 2.
# Non changé, à trancher : la sécurité routière reste proposée en 202 (offres 46 et 148, formules TPC) bien que le manuel la
# réserve à la catégorie 1.
# AMSA et SUNU ne changent pas. Devis et contrats enregistrés : inchangés.
# Lignes modifiées ou supprimées gardées dans lephare_tarif_auto_sauvegarde (migration « 0270 ») pour le retour en arrière.
# Retour : python manage.py migrate production 0269 (un réglage modifié depuis dans l'administration est gardé).

import json

from django.db import migrations

from uranus.utils.migrations import load_sql_upgrade

NSIA = 1
MIGRATION = "0270"
CLES = {"stdoffregarantie": "idoffregarantie", "lephare_parametre": "cle"}

OFFRE_TIERCE_COLLISION_CAT2 = (102, "OFFRE AUTOMOBILE TIERCE COLLISION CATEGORIE 2")
OFFRE_TOUS_RISQUES_CAT2 = 46
OFFRE_TIERS_SR_CAT2 = (105, "OFFRE AUTOMOBILE TIERS SIMPLE+SR CATEGORIE 2")
# Garanties de l'offre tous risques de la catégorie 2 non reprises : dommages (remplacés par la collision), recours anticipé (sans
# prime au manuel en catégorie 2), sécurité routière et personnes transportées (catégorie 1 seulement)
NON_REPRISES = (5, 7, 163, 169)
COLLISION = 8
SECURITE_ROUTIERE = (169, 163)

REGLAGE = {
    "cle": f"auto.moteur.{NSIA}.cat2.assistance_charge_utile_max",
    "groupe": "auto_moteur",
    "libelle": "Assist'Car : charge utile maximale",
    "aide": "Catégorie 202 : au-delà de cette charge utile, l'assistance n'est pas accordée (manuel tarifaire NSIA v4 : 3,5 tonnes).",
    "type": "entier",
    "valeur": "3500",
    "valeurorigine": "3500",
    "unite": "kg",
    "minimum": 0,
    "ordre": 28,
}


def _lignes(curseur, sql, parametres=()):
    curseur.execute(sql, parametres)
    colonnes = [c[0] for c in curseur.description]
    return [dict(zip(colonnes, ligne)) for ligne in curseur.fetchall()]


def _sauver(curseur, table, sql_where, parametres):
    """État d'origine des lignes (la première sauvegarde d'une ligne est gardée)."""
    curseur.execute(
        f"""INSERT INTO lephare_tarif_auto_sauvegarde (migration, nomtable, cle, ligne)
            SELECT %s, %s, t.{CLES[table]}::text, to_jsonb(t) FROM {table} AS t WHERE {sql_where}
            ON CONFLICT (migration, nomtable, cle) DO NOTHING""", [MIGRATION, table, *parametres])


def _inserer(curseur, table, valeurs):
    """INSERT d'une ligne, notée sans état d'origine (supprimée au retour)."""
    curseur.execute(
        f"INSERT INTO {table} ({', '.join(valeurs)}) VALUES ({', '.join(['%s'] * len(valeurs))}) RETURNING {CLES[table]}",
        list(valeurs.values()))
    cle = curseur.fetchone()[0]
    curseur.execute(
        "INSERT INTO lephare_tarif_auto_sauvegarde (migration, nomtable, cle, ligne) VALUES (%s, %s, %s, NULL)"
        " ON CONFLICT (migration, nomtable, cle) DO NOTHING", [MIGRATION, table, str(cle)])


def _offre(curseur, idoffre, libelle):
    """L'offre attendue (même numéro, même libellé), sinon rien : une base où elle diffère n'est pas modifiée."""
    return bool(_lignes(curseur, "SELECT 1 FROM stdoffre WHERE idoffre = %s AND UPPER(TRIM(libelleoffre)) = %s", [idoffre, libelle]))


def _tierce_collision(curseur):
    idoffre, libelle = OFFRE_TIERCE_COLLISION_CAT2
    if not _offre(curseur, idoffre, libelle) or _lignes(
            curseur, "SELECT 1 FROM stdoffregarantie WHERE idoffre = %s AND idcompagnie = %s", [idoffre, NSIA]):
        return
    curseur.execute(
        "SELECT setval(pg_get_serial_sequence('public.stdoffregarantie', 'idoffregarantie'),"
        " GREATEST((SELECT COALESCE(MAX(idoffregarantie), 1) FROM stdoffregarantie), 1))")
    modele = _lignes(curseur, """SELECT idsousgarantie, tauxfranchise, franchiseminimum, franchisemaximum, ordreaffichage
                                 FROM stdoffregarantie WHERE idoffre = %s AND idcompagnie = %s AND NOT (idsousgarantie = ANY(%s))
                                 ORDER BY idsousgarantie""", [OFFRE_TOUS_RISQUES_CAT2, NSIA, list(NON_REPRISES)])
    if not any(g["idsousgarantie"] == 1 for g in modele):
        return
    garanties = modele + [{"idsousgarantie": COLLISION, "tauxfranchise": 0, "franchiseminimum": 0, "franchisemaximum": 0, "ordreaffichage": 0}]
    for g in sorted(garanties, key=lambda g: g["idsousgarantie"]):
        _inserer(curseur, "stdoffregarantie", {"idoffre": idoffre, "idcompagnie": NSIA, **g})


def _tiers_securite_routiere(curseur):
    idoffre, libelle = OFFRE_TIERS_SR_CAT2
    if not _offre(curseur, idoffre, libelle):
        return
    garanties = [g["idsousgarantie"] for g in _lignes(
        curseur, "SELECT idsousgarantie FROM stdoffregarantie WHERE idoffre = %s AND idcompagnie = %s", [idoffre, NSIA])]
    # Seulement l'offre cassée (sécurité routière seule, sans responsabilité civile)
    if garanties and set(garanties) <= set(SECURITE_ROUTIERE):
        where = "idoffre = %s AND idcompagnie = %s"
        _sauver(curseur, "stdoffregarantie", where, [idoffre, NSIA])
        curseur.execute(f"DELETE FROM stdoffregarantie WHERE {where}", [idoffre, NSIA])


def _reglage(curseur):
    if _lignes(curseur, "SELECT 1 FROM lephare_parametre WHERE cle = %s", [REGLAGE["cle"]]):
        return
    curseur.execute("SELECT now()")
    _inserer(curseur, "lephare_parametre", {**REGLAGE, "datemodification": curseur.fetchone()[0], "modifiepar": ""})


def appliquer(apps, schema_editor):
    with schema_editor.connection.cursor() as curseur:
        for etape in (_tierce_collision, _tiers_securite_routiere, _reglage):
            etape(curseur)


def retablir(apps, schema_editor):
    with schema_editor.connection.cursor() as curseur:
        sauvegarde = _lignes(curseur, "SELECT nomtable, cle, ligne FROM lephare_tarif_auto_sauvegarde WHERE migration = %s", [MIGRATION])
        for ligne in sauvegarde:
            table, cle = ligne["nomtable"], CLES[ligne["nomtable"]]
            if ligne["ligne"] is None:
                # Réglage créé ici : supprimé s'il n'a pas été modifié depuis
                condition = " AND valeur = valeurorigine" if table == "lephare_parametre" else ""
                curseur.execute(f"DELETE FROM {table} WHERE {cle}::text = %s{condition}", [ligne["cle"]])
                continue
            origine = ligne["ligne"] if isinstance(ligne["ligne"], str) else json.dumps(ligne["ligne"])
            colonnes = list(json.loads(origine))
            curseur.execute(
                f"INSERT INTO {table} SELECT * FROM jsonb_populate_record(NULL::{table}, %s::jsonb)"
                f" ON CONFLICT ({cle}) DO UPDATE SET " + ", ".join(f"{c} = EXCLUDED.{c}" for c in colonnes if c != cle), [origine])
        curseur.execute("DELETE FROM lephare_tarif_auto_sauvegarde WHERE migration = %s", [MIGRATION])


class Migration(migrations.Migration):

    dependencies = [
        ("production", "0269_image_cheque"),
    ]

    operations = [
        migrations.RunSQL(*load_sql_upgrade(__file__, "functions/fn_garantie_offre_cat1_nsia", from_version=7, to_version=8)),
        migrations.RunSQL(*load_sql_upgrade(__file__, "functions/fn_garantie_offre_cat2_nsia", from_version=8, to_version=9)),
        migrations.RunSQL(*load_sql_upgrade(__file__, "functions/fn_garantie_offre_cat3_nsia", from_version=8, to_version=9)),
        migrations.RunPython(appliquer, retablir),
    ]
