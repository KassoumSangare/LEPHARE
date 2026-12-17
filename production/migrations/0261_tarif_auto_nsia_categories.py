# Automobile NSIA : suite du manuel tarifaire v4 (dossier TARIF_REVISE), parties que la migration 0259 n'avait pas reprises.
# - 207 auto-écoles : quatre tarifs (tourisme ou utilitaire, avec ou sans double commande), RC du manuel, dommages 15, 18, 25 et
#   30 % de la valeur à neuf (franchise de 50 000 F pour les utilitaires), incendie et vol des catégories 1 et 2.
# - 208 location sans chauffeur : tourisme, véhicules de la catégorie 2, véhicules de la catégorie 3 ; dommages 16,70 % et
#   25,50 %, franchise de 50 000 F ; remorque + 20 %.
# - 210 véhicules spéciaux : tourisme (ambulances, corbillards, fourgons) et utilitaires au tarif de la catégorie 2.
# - Tracteurs routiers des auto-écoles et de la location : prime RC propre au tarif.
# - 205 : tandems, triporteurs et side-cars ; RC des motocyclettes au-delà de 350 cm³ sans chevauchement.
# - 209 : vol des accessoires 3 % (minimum 10 000 F), vandalisme compris, dans l'offre tous risques.
# - Réglages : réduction socioprofessionnelle (classes a à f) et malus (sinistre responsable, responsabilité partagée,
#   plafond, retour à 1) ; table du détail par véhicule (production/bonus_malus_auto.py).
# Catégories 207, 208, 210 : calculées pour NSIA par le moteur de la catégorie dont le manuel reprend le tarif
# (lephare_auto_tarif_moteur, fn_garantie_offre v3). AMSA et SUNU ne changent pas. Devis et contrats enregistrés : inchangés.
# Lignes modifiées ou supprimées gardées dans lephare_tarif_auto_sauvegarde pour le retour en arrière.
# Retour : python manage.py migrate production 0260 (une offre créée ici et déjà utilisée par un devis est désactivée).

import json
from decimal import Decimal

from django.db import migrations, models

from uranus.utils.migrations import load_sql_upgrade

NSIA = 1
MIGRATION = "0261"
CLES = {
    "stdtarif": "idtarif",
    "stdtarifdetail": "iddetail",
    "stdoffre": "idoffre",
    "stdoffregarantie": "idoffregarantie",
    "lephare_auto_tarif_moteur": "idtarif",
}
# Ordre du retour : garanties des offres, offres, lignes, puis tarifs
ORDRE_RETOUR = ["stdoffregarantie", "stdoffre", "lephare_auto_tarif_moteur", "stdtarifdetail", "stdtarif"]

# Bornes des tranches de RC
PUISSANCE_ESSENCE = ((0, 2), (3, 6), (7, 9), (10, 11), (12, 999))
PUISSANCE_DIESEL = ((0, 1), (2, 4), (5, 6), (7, 8), (9, 999))
TONNAGE_CAT2 = ((0, 1000), (1001, 3000), (3001, 5000), (5001, 8000), (8001, 11000), (11001, 13000), (13001, 15000),
                (15001, 999999999))
TONNAGE_CAT3 = ((0, 1000), (1001, 3000), (3001, 5000), (5001, 9000), (9001, 12000), (12001, 15000), (15001, 999999999))
CYLINDREE_TANDEM = ((0, 175), (176, 30000))
TRANCHES = {"cat1": None, "cat2": TONNAGE_CAT2, "cat3": TONNAGE_CAT3, "cat5": CYLINDREE_TANDEM}
# Tarif dont les lignes hors RC sont reprises (incendie, vol, recours, accessoires...)
TARIF_MODELE = {"cat1": 89, "cat2": 90, "cat3": 91, "cat5": 93}
# Sous-garanties du tarif modèle non reprises : protection conducteur (réservée au 201)
NON_REPRISES = (170,)

# idtarif existant (renommé) ou None (créé) ; libellé ; catégorie ; moteur ; primes RC ; dommages en ‰ ; tracteur ;
# surprime de remorque ; franchise des dommages ; individuelle chauffeur
TARIFS = [
    (95, "AUTO-ÉCOLE UTILITAIRE SANS DOUBLE COMMANDE", "207", "cat2",
     (214137, 279342, 341487, 440311, 469665, 492133, 592929, 776389), "300", 926797, None, 50000, True),
    (None, "AUTO-ÉCOLE UTILITAIRE AVEC DOUBLE COMMANDE", "207", "cat2",
     (178448, 232785, 284573, 366926, 391388, 410111, 494108, 646991), "250", 772331, None, 50000, True),
    (None, "AUTO-ÉCOLE TOURISME AVEC DOUBLE COMMANDE", "207", "cat1",
     (88013, 100328, 110123, 172040, 193587), "150", None, None, 0, True),
    (None, "AUTO-ÉCOLE TOURISME SANS DOUBLE COMMANDE", "207", "cat1",
     (105615, 120393, 132147, 206447, 232304), "180", None, None, 0, True),
    (96, "LOCATION SANS CHAUFFEUR TOURISME", "208", "cat1",
     (106675, 121603, 133481, 208525, 234644), "167", None, None, 50000, True),
    (None, "LOCATION SANS CHAUFFEUR CATÉGORIE 2", "208", "cat2",
     (237930, 310380, 379431, 489234, 521853, 546816, 658812, 862654), "255", 927850, 20, 50000, True),
    (None, "LOCATION SANS CHAUFFEUR CATÉGORIE 3", "208", "cat3",
     (267000, 342600, 430000, 539400, 678800, 889000, 978000), "255", 978000, 20, 50000, True),
    (98, "VÉHICULES SPÉCIAUX TOURISME", "210", "cat1",
     (53340, 60802, 66741, 104265, 117324), None, None, None, 0, False),
    (None, "VÉHICULES SPÉCIAUX UTILITAIRES ET COLLECTIVITÉS", "210", "cat2",
     (118965, 155190, 189715, 244617, 260925, 273407, 329405, 431327), None, None, None, 0, False),
    (None, "TANDEMS, TRIPORTEURS ET SIDE-CARS", "205", "cat5",
     (30017, 43838), None, None, None, 0, False),
]
# Tarif d'origine des lignes de stdtarif créées (usage, catégorie ASACI...)
TARIF_FRERE = {"207": 95, "208": 96, "210": 98, "205": 93}

FRANCHISE_VOL = ("10", "250000", "0")
FRANCHISE_ACCESSOIRES = ("10", "10000", "50000")
INDIVIDUELLE_CHAUFFEUR = {"taux": 0, "primemin": 0, "primegar": 10000, "deces": 1000000, "ipp": 2000000, "fraismed": 100000}
# Formules : libellé, garanties par moteur
FORMULES = [
    ("TIERS SIMPLE", {"cat1": (1, 3, 4, 164), "cat2": (1, 3, 4, 164), "cat3": (1, 3, 4, 164)}),
    ("TIERS SIMPLE + INDIVIDUELLE CHAUFFEUR", {"cat1": (1, 3, 4, 16, 164), "cat2": (1, 3, 4, 16, 164), "cat3": (1, 3, 4, 16, 164)}),
    ("TIERS COMPLET", {"cat1": (1, 3, 4, 5, 10, 12, 13, 14, 15, 164), "cat2": (1, 3, 4, 5, 9, 10, 12, 13, 14, 15, 164),
                       "cat3": (1, 3, 4, 5, 9, 10, 12, 13, 14, 15, 164)}),
    ("TOUS RISQUES", {"cat1": (1, 3, 4, 6, 7, 9, 10, 12, 13, 14, 15, 164), "cat2": (1, 3, 4, 7, 9, 10, 12, 13, 14, 15, 164),
                      "cat3": (1, 3, 4, 7, 9, 10, 12, 13, 14, 15, 164)}),
]
# Offre dont la ligne stdoffre est reprise (échéance, paiement...), par moteur et formule
OFFRE_MODELE = {"cat1": {"TIERS SIMPLE": 4, "TIERS COMPLET": 3, "TOUS RISQUES": 2},
                "cat2": {"TIERS SIMPLE": 47, "TIERS COMPLET": 45, "TOUS RISQUES": 46},
                "cat3": {"TIERS SIMPLE": 52, "TIERS COMPLET": 53, "TOUS RISQUES": 50}}
OFFRE_TANDEM = 64

# Réglages : clé, libellé, aide, type, valeur, unité, minimum, maximum, ordre
AIDE_SOCIO = ("Réduction NSIA selon le statut socioprofessionnel du conducteur habituel, avant le bonus ou le malus, sur les "
              "garanties où s'applique la réduction commerciale (jamais sur la RC).")
REGLAGES = [
    ("auto.socioprofessionnel.a", "Réduction classe a : salariés, employés de bureau, fonctionnaires", AIDE_SOCIO, "pourcentage", "5", "%", 0, 100, 30),
    ("auto.socioprofessionnel.b", "Réduction classe b : exploitants agricoles", AIDE_SOCIO, "pourcentage", "5", "%", 0, 100, 31),
    ("auto.socioprofessionnel.c", "Réduction classe c : artisans", AIDE_SOCIO, "pourcentage", "5", "%", 0, 100, 32),
    ("auto.socioprofessionnel.d", "Réduction classe d : religieux", AIDE_SOCIO, "pourcentage", "10", "%", 0, 100, 33),
    ("auto.socioprofessionnel.e", "Réduction classe e : retraités, conjoints au foyer, sans emploi", AIDE_SOCIO, "pourcentage", "10", "%", 0, 100, 34),
    ("auto.socioprofessionnel.f", "Réduction classe f : agents commerciaux, de recouvrement, VRP", AIDE_SOCIO, "pourcentage", "0", "%", 0, 100, 35),
    ("auto.malus.sinistre_responsable", "Malus : coefficient par sinistre responsable",
     "Contrat mono-véhicule : coefficient de l'année précédente multiplié par ce coefficient pour chaque sinistre responsable.",
     "decimal", "1.15", "", 1, 3, 40),
    ("auto.malus.sinistre_partage", "Malus : coefficient par sinistre à responsabilité partagée",
     "Contrat mono-véhicule : coefficient de l'année précédente multiplié par ce coefficient pour chaque sinistre partagé.",
     "decimal", "1.075", "", 1, 3, 41),
    ("auto.malus.plafond", "Malus : coefficient maximum", "Le coefficient de malus ne peut dépasser cette valeur.",
     "decimal", "1.52", "", 1, 5, 42),
    ("auto.malus.annees_retour", "Malus : années sans accident pour revenir à 1",
     "Après ce nombre d'années consécutives sans accident, le coefficient est ramené à 1.", "entier", "2", "ans", 1, 10, 43),
]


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


def _modifier(curseur, table, sql_where, parametres, valeurs):
    _sauver(curseur, table, sql_where, parametres)
    affectations = ", ".join(f"{colonne} = %s" for colonne in valeurs)
    curseur.execute(f"UPDATE {table} SET {affectations} WHERE {sql_where}", [*valeurs.values(), *parametres])
    return curseur.rowcount


def _supprimer(curseur, table, sql_where, parametres):
    _sauver(curseur, table, sql_where, parametres)
    curseur.execute(f"DELETE FROM {table} WHERE {sql_where}", parametres)


def _inserer(curseur, table, valeurs):
    """INSERT d'une ligne, notée sans état d'origine (supprimée au retour) ; renvoie sa clé."""
    curseur.execute(
        f"INSERT INTO {table} ({', '.join(valeurs)}) VALUES ({', '.join(['%s'] * len(valeurs))}) RETURNING {CLES[table]}",
        list(valeurs.values()))
    cle = curseur.fetchone()[0]
    curseur.execute(
        "INSERT INTO lephare_tarif_auto_sauvegarde (migration, nomtable, cle, ligne) VALUES (%s, %s, %s, NULL)"
        " ON CONFLICT (migration, nomtable, cle) DO NOTHING", [MIGRATION, table, str(cle)])
    return cle


def _recaler(curseur, table):
    cle = CLES[table]
    curseur.execute(
        f"SELECT setval(pg_get_serial_sequence('public.{table}', '{cle}'), GREATEST((SELECT COALESCE(MAX({cle}), 1) FROM {table}), 1))")


def _lignes_rc(moteur, primes):
    """[{puissancemin, puissancemax, tonnagemin, tonnagemax, codecarburant, primegar}] des tranches de RC."""
    if moteur == "cat1":
        return [{"puissancemin": a, "puissancemax": b, "tonnagemin": 0, "tonnagemax": 30000, "codecarburant": carburant, "primegar": prime}
                for carburant, tranches in ((1, PUISSANCE_ESSENCE), (2, PUISSANCE_DIESEL))
                for (a, b), prime in zip(tranches, primes)]
    if moteur == "cat5":
        return [{"puissancemin": a, "puissancemax": b, "tonnagemin": 0, "tonnagemax": 30000, "codecarburant": 3, "primegar": prime}
                for (a, b), prime in zip(CYLINDREE_TANDEM, primes)]
    return [{"puissancemin": 0, "puissancemax": 30000, "tonnagemin": a, "tonnagemax": b, "codecarburant": 3, "primegar": prime}
            for (a, b), prime in zip(TRANCHES[moteur], primes)]


def _tarif(curseur, idtarif, libelle, categorie):
    """Tarif renommé (existant) ou créé à partir du tarif de la même catégorie."""
    if idtarif:
        _modifier(curseur, "stdtarif", "idtarif = %s", [idtarif], {"libelle": libelle})
        return idtarif
    existant = _lignes(curseur, "SELECT idtarif FROM stdtarif WHERE libelle = %s AND TRIM(codecategorie) = %s", [libelle, categorie])
    if existant:
        return existant[0]["idtarif"]
    frere = _lignes(curseur, "SELECT * FROM stdtarif WHERE idtarif = %s", [TARIF_FRERE[categorie]])[0]
    return _inserer(curseur, "stdtarif", {**{c: v for c, v in frere.items() if c != "idtarif"}, "libelle": libelle})


def _detail(curseur, idtarif, moteur, primes, dommages, individuelle):
    """Lignes du tarif : RC du manuel, autres garanties reprises du tarif modèle, dommages et individuelle chauffeur."""
    _supprimer(curseur, "stdtarifdetail", "idtarif = %s", [idtarif])
    modele = _lignes(curseur, "SELECT * FROM stdtarifdetail WHERE idtarif = %s AND idgarantie <> 1 AND NOT (idgarantie = ANY(%s))"
                              " ORDER BY idgarantie, tonnagemax DESC, puissancemax DESC, iddetail", [TARIF_MODELE[moteur], list(NON_REPRISES)])
    rc_modele = _lignes(curseur, "SELECT * FROM stdtarifdetail WHERE idtarif = %s AND idgarantie = 1 ORDER BY iddetail LIMIT 1",
                        [TARIF_MODELE[moteur]])
    vues = set()
    gabarit = None
    for ligne in modele:
        # Doublons du tarif modèle (même garantie) : une seule ligne, celle aux bornes les plus larges
        if ligne["idgarantie"] in vues:
            continue
        vues.add(ligne["idgarantie"])
        valeurs = {c: v for c, v in ligne.items() if c != "iddetail"}
        valeurs["idtarif"] = idtarif
        if dommages is not None and ligne["idgarantie"] in (7, 8):
            valeurs.update({"taux": dommages, "primemin": 0})
        if ligne["idgarantie"] == 16:
            valeurs.update(INDIVIDUELLE_CHAUFFEUR)
        gabarit = gabarit or valeurs
        _inserer(curseur, "stdtarifdetail", valeurs)
    if individuelle and not any(l["idgarantie"] == 16 for l in modele) and gabarit:
        _inserer(curseur, "stdtarifdetail", {**gabarit, "idgarantie": 16, **INDIVIDUELLE_CHAUFFEUR})
    base = {c: v for c, v in (rc_modele[0] if rc_modele else gabarit or {}).items() if c != "iddetail"}
    for rc in _lignes_rc(moteur, primes):
        _inserer(curseur, "stdtarifdetail", {**base, "idtarif": idtarif, "idgarantie": 1, "taux": 0, "primemin": 0,
                                             "deces": 0, "ipp": 0, "fraismed": 0, **rc})


def _ajouter_garantie(curseur, offre, garantie, franchise=("0", "0", "0")):
    if _lignes(curseur, "SELECT 1 FROM stdoffregarantie WHERE idcompagnie = %s AND idoffre = %s AND idsousgarantie = %s", [NSIA, offre, garantie]):
        return
    taux, minimum, maximum = franchise
    _inserer(curseur, "stdoffregarantie", {
        "idoffre": offre, "idsousgarantie": garantie, "idcompagnie": NSIA, "tauxfranchise": taux, "franchiseminimum": minimum,
        "franchisemaximum": maximum, "ordreaffichage": 0})


def _offre(curseur, idtarif, libelle, modele):
    existante = _lignes(curseur, "SELECT idoffre FROM stdoffre WHERE libelleoffre = %s AND idtarif = %s", [libelle, idtarif])
    if existante:
        return existante[0]["idoffre"]
    ligne = _lignes(curseur, "SELECT * FROM stdoffre WHERE idoffre = %s", [modele])[0]
    return _inserer(curseur, "stdoffre", {**{c: v for c, v in ligne.items() if c != "idoffre"}, "idtarif": idtarif,
                                          "libelleoffre": libelle, "actif": True})


def _franchise(garantie, franchise_dommages):
    if garantie in (12, 13):
        return FRANCHISE_VOL
    if garantie in (14, 15):
        return FRANCHISE_ACCESSOIRES
    if garantie == 7 and franchise_dommages:
        return ("0", str(franchise_dommages), "0")
    return ("0", "0", "0")


def _offres(curseur, idtarif, libelle_tarif, moteur, franchise_dommages, individuelle):
    if moteur == "cat5":
        offre = _offre(curseur, idtarif, f"OFFRE {libelle_tarif}", OFFRE_TANDEM)
        for g in _lignes(curseur, "SELECT idsousgarantie FROM stdoffregarantie WHERE idcompagnie = %s AND idoffre = %s ORDER BY 1",
                         [NSIA, OFFRE_TANDEM]):
            _ajouter_garantie(curseur, offre, g["idsousgarantie"])
        return
    for formule, garanties in FORMULES:
        if "INDIVIDUELLE" in formule and not individuelle:
            continue
        modele = OFFRE_MODELE[moteur].get(formule.split(" + ")[0])
        offre = _offre(curseur, idtarif, f"OFFRE {formule} {libelle_tarif}", modele)
        for garantie in garanties[moteur]:
            _ajouter_garantie(curseur, offre, garantie, _franchise(garantie, franchise_dommages))


def _tarifs(curseur):
    for idtarif, libelle, categorie, moteur, primes, dommages, tracteur, remorque, franchise, individuelle in TARIFS:
        idtarif = _tarif(curseur, idtarif, libelle, categorie)
        _detail(curseur, idtarif, moteur, primes, dommages, individuelle)
        if moteur != "cat5":
            if not _lignes(curseur, "SELECT 1 FROM lephare_auto_tarif_moteur WHERE idtarif = %s", [idtarif]):
                _inserer(curseur, "lephare_auto_tarif_moteur", {
                    "idtarif": idtarif, "moteur": moteur, "rc_tracteur": tracteur, "surprime_remorque": remorque,
                    "commentaire": f"Manuel tarifaire NSIA v4, catégorie {categorie}"})
        _offres(curseur, idtarif, libelle, moteur, franchise, individuelle)


def _corrections(curseur):
    # 205 : motocyclettes au-delà de 350 cm³ (la tranche commençait à 350, déjà comptée dans la précédente)
    _modifier(curseur, "stdtarifdetail", "idtarif = 93 AND idgarantie = 1 AND puissancemin = 350 AND puissancemax > 350", [],
              {"puissancemin": 351})
    # 209 : vol des accessoires 3 % (minimum 10 000), vandalisme compris
    _modifier(curseur, "stdtarifdetail", "idtarif = 97 AND idgarantie = 15", [], {"taux": "30", "primemin": "10000"})
    _modifier(curseur, "stdtarifdetail", "idtarif = 97 AND idgarantie = 14", [], {"taux": "0", "primemin": "0"})
    for offre in _lignes(curseur, "SELECT idoffre FROM stdoffre WHERE idtarif = 97 AND libelleoffre = %s",
                         ["OFFRE ENGINS MOBILES DE CHANTIER TOUS RISQUES"]):
        for garantie in (14, 15):
            _ajouter_garantie(curseur, offre["idoffre"], garantie, FRANCHISE_ACCESSOIRES)


def _reglages(apps):
    Parametre = apps.get_model("configuration_api", "ParametreGeneral")
    for cle, libelle, aide, type_, valeur, unite, minimum, maximum, ordre in REGLAGES:
        Parametre.objects.get_or_create(Cle=cle, defaults={
            "Groupe": "auto_bns", "Libelle": libelle, "Aide": aide, "Type": type_, "Valeur": valeur, "ValeurOrigine": valeur,
            "Unite": unite, "Minimum": Decimal(minimum), "Maximum": Decimal(maximum), "Ordre": ordre,
        })


def appliquer(apps, schema_editor):
    with schema_editor.connection.cursor() as curseur:
        for table in ("stdtarif", "stdtarifdetail", "stdoffre", "stdoffregarantie"):
            _recaler(curseur, table)
        _tarifs(curseur)
        _corrections(curseur)
    _reglages(apps)


def retablir(apps, schema_editor):
    Parametre = apps.get_model("configuration_api", "ParametreGeneral")
    Parametre.objects.filter(Cle__in=[r[0] for r in REGLAGES]).delete()
    with schema_editor.connection.cursor() as curseur:
        for table in ORDRE_RETOUR:
            cle = CLES[table]
            for ligne in _lignes(curseur, "SELECT cle, ligne FROM lephare_tarif_auto_sauvegarde WHERE migration = %s AND nomtable = %s",
                                 [MIGRATION, table]):
                if ligne["ligne"] is None:
                    if table in ("stdoffre", "stdtarif") and _lignes(
                            curseur, f"SELECT 1 FROM stddevisdetail WHERE {cle} = %s UNION ALL SELECT 1 FROM stdcontratdetail WHERE {cle} = %s"
                                     + (" UNION ALL SELECT 1 FROM stddevis WHERE idoffre = %s" if table == "stdoffre" else "") + " LIMIT 1",
                            [int(ligne["cle"])] * (3 if table == "stdoffre" else 2)):
                        if table == "stdoffre":
                            curseur.execute("UPDATE stdoffre SET actif = FALSE WHERE idoffre = %s", [int(ligne["cle"])])
                        continue
                    curseur.execute(f"DELETE FROM {table} WHERE {cle}::text = %s", [ligne["cle"]])
                    continue
                origine = ligne["ligne"] if isinstance(ligne["ligne"], str) else json.dumps(ligne["ligne"])
                colonnes = list(json.loads(origine))
                curseur.execute(
                    f"INSERT INTO {table} SELECT * FROM jsonb_populate_record(NULL::{table}, %s::jsonb)"
                    f" ON CONFLICT ({cle}) DO UPDATE SET " + ", ".join(f"{c} = EXCLUDED.{c}" for c in colonnes if c != cle), [origine])
        curseur.execute("DELETE FROM lephare_tarif_auto_sauvegarde WHERE migration = %s", [MIGRATION])


TAUX = dict(decimal_places=2, max_digits=6, null=True)


class Migration(migrations.Migration):

    dependencies = [
        ("production", "0260_document_client"),
        ("configuration_api", "0118_baremes_accessoires"),
    ]

    operations = [
        migrations.RunSQL(
            """CREATE TABLE IF NOT EXISTS public.lephare_tarif_auto_sauvegarde (
                   migration varchar(10) NOT NULL,
                   nomtable varchar(60) NOT NULL,
                   cle varchar(100) NOT NULL,
                   ligne jsonb,
                   PRIMARY KEY (migration, nomtable, cle)
               );
               COMMENT ON TABLE public.lephare_tarif_auto_sauvegarde IS
                   'Lignes du tarif Auto avant une migration (colonne migration) ; ligne NULL : ligne créée par la migration.';
               CREATE TABLE IF NOT EXISTS public.lephare_auto_tarif_moteur (
                   idtarif integer PRIMARY KEY REFERENCES public.stdtarif (idtarif),
                   moteur varchar(4) NOT NULL CHECK (moteur IN ('cat1', 'cat2', 'cat3')),
                   rc_tracteur numeric(12, 0),
                   surprime_remorque numeric(5, 2),
                   commentaire varchar(200) NOT NULL DEFAULT ''
               );
               COMMENT ON TABLE public.lephare_auto_tarif_moteur IS
                   'NSIA, catégories 207, 208, 210 : moteur de calcul du tarif (fn_garantie_offre v3), RC du tracteur routier et surprime de remorque propres au tarif.';""",
            "DROP TABLE IF EXISTS public.lephare_auto_tarif_moteur; DROP TABLE IF EXISTS public.lephare_tarif_auto_sauvegarde;",
        ),
        migrations.CreateModel(
            name="ReductionVehiculeAuto",
            fields=[
                ("iddevisdetail", models.IntegerField(db_column="iddevisdetail", primary_key=True, serialize=False)),
                ("iddevis", models.IntegerField(db_column="iddevis", db_index=True)),
                ("classe_socioprofessionnelle", models.CharField(blank=True, default="", max_length=1, db_column="classe_socioprofessionnelle")),
                ("taux_socioprofessionnel", models.DecimalField(db_column="taux_socioprofessionnel", decimal_places=2, default=0, max_digits=5)),
                ("taux_commercial", models.DecimalField(db_column="taux_commercial", decimal_places=2, default=0, max_digits=5)),
                ("sinistres_responsables", models.SmallIntegerField(db_column="sinistres_responsables", null=True)),
                ("sinistres_partages", models.SmallIntegerField(db_column="sinistres_partages", null=True)),
                ("coefficient_precedent", models.DecimalField(db_column="coefficient_precedent", decimal_places=4, max_digits=6, null=True)),
                ("flotte_vehicules", models.DecimalField(db_column="flotte_vehicules", **TAUX)),
                ("flotte_sinistres", models.SmallIntegerField(db_column="flotte_sinistres", null=True)),
                ("flotte_sp", models.DecimalField(db_column="flotte_sp", **TAUX)),
                ("taux_bonus_malus", models.DecimalField(db_column="taux_bonus_malus", **TAUX)),
                ("datemodification", models.DateTimeField(auto_now=True, db_column="datemodification")),
            ],
            options={
                "verbose_name": "Réduction et bonus-malus d'un véhicule Automobile",
                "verbose_name_plural": "Réductions et bonus-malus des véhicules Automobile",
                "db_table": "lephare_auto_reduction_vehicule",
            },
        ),
        migrations.RunSQL(
            "ALTER TABLE public.lephare_auto_reduction_vehicule ADD CONSTRAINT lephare_auto_reduction_vehicule_detail_fk "
            "FOREIGN KEY (iddevisdetail) REFERENCES public.stddevisdetail (iddevisdetail) ON DELETE CASCADE;",
            "ALTER TABLE public.lephare_auto_reduction_vehicule DROP CONSTRAINT IF EXISTS lephare_auto_reduction_vehicule_detail_fk;",
        ),
        migrations.RunSQL(*load_sql_upgrade(__file__, "functions/fn_garantie_offre", from_version=2, to_version=3)),
        migrations.RunSQL(*load_sql_upgrade(__file__, "functions/fn_garantie_offre_cat2_nsia", from_version=7, to_version=8)),
        migrations.RunSQL(*load_sql_upgrade(__file__, "functions/fn_garantie_offre_cat3_nsia", from_version=7, to_version=8)),
        migrations.RunSQL(*load_sql_upgrade(__file__, "functions/fn_calcul_prime_prorata", from_version=3, to_version=4)),
        migrations.RunSQL(*load_sql_upgrade(__file__, "functions/fn_lephare_auto_taux_reduction_cp", from_version=3, to_version=4)),
        migrations.RunPython(appliquer, retablir),
    ]
