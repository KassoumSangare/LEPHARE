# Automobile NSIA : prime propre au vandalisme (consigne de l'utilisateur du 2026-12-21 : « la garantie vandalisme est toujours à 0 »).
# Le manuel tarifaire NSIA v4 donne une seule prime pour le « vol des accessoires (vandalisme inclus) » : 3 % de la valeur des
# accessoires, minimum 10 000 F. Les migrations 0259 et 0261 l'avaient mise entière sur le vol des accessoires (15) et laissé le
# vandalisme (14) à 0. Elle est désormais partagée en deux parts égales : 1,5 %, minimum 5 000 F pour chacune des deux garanties.
# - La prime totale des deux garanties ne change pas (3 %, minimum 10 000 F).
# - Les deux garanties se vendent ensemble (règle « Vendue avec », qui remplace « Exige le vol des accessoires » du vandalisme) : cocher ou
#   décocher l'une fait de même de l'autre, une moitié de la prime du manuel ne se vend pas seule.
# - Tarifs concernés : ceux où le vandalisme est à 0 et le vol des accessoires tarifé (201, 202, 203, 207, 208, 209, 210, 212). Seul le
#   moteur NSIA lit ces lignes : AMSA et SUNU ne changent pas.
# Devis et contrats enregistrés : inchangés. Valeurs d'origine gardées dans lephare_tarif_auto_sauvegarde (production 0261).
# Retour : python manage.py migrate production 0264 (une valeur modifiée depuis dans l'administration est gardée).

from django.db import migrations

NSIA = 1
VANDALISME, VOL_ACCESSOIRES = 14, 15
MIGRATION = "0265"
SOURCE = "Vandalisme tarifé (production 0265)"
# Garantie, garantie liée, commentaire (règles « COUPLEE » : vendues ensemble)
COUPLEES = (
    (VANDALISME, VOL_ACCESSOIRES, "Vandalisme : vendu avec le vol des accessoires."),
    (VOL_ACCESSOIRES, VANDALISME, "Vol des accessoires : vendu avec le vandalisme."),
)

# Tarifs dont le vandalisme n'a aucune prime alors que le vol des accessoires en a une
TARIFS_A_PARTAGER = """
    SELECT d.idtarif FROM stdtarifdetail AS d WHERE d.idgarantie IN (%(vandalisme)s, %(vol)s)
    GROUP BY d.idtarif
    HAVING COALESCE(SUM(COALESCE(d.taux, 0) + COALESCE(d.primemin, 0) + COALESCE(d.primegar, 0)) FILTER (WHERE d.idgarantie = %(vandalisme)s), -1) = 0
       AND COALESCE(MIN(COALESCE(d.taux, 0)) FILTER (WHERE d.idgarantie = %(vol)s), 0) > 0"""


def _tarifs(curseur):
    curseur.execute(TARIFS_A_PARTAGER, {"vandalisme": VANDALISME, "vol": VOL_ACCESSOIRES})
    for idtarif in sorted(ligne[0] for ligne in curseur.fetchall()):
        curseur.execute("SELECT taux, COALESCE(primemin, 0) FROM stdtarifdetail WHERE idtarif = %s AND idgarantie = %s ORDER BY iddetail LIMIT 1",
                        [idtarif, VOL_ACCESSOIRES])
        taux, minimum = curseur.fetchone()
        curseur.execute(
            """INSERT INTO lephare_tarif_auto_sauvegarde (migration, nomtable, cle, ligne)
               SELECT %s, 'stdtarifdetail', iddetail::text, jsonb_build_object('taux', taux, 'primemin', primemin, 'pose_taux', %s::numeric, 'pose_primemin', %s::numeric)
               FROM stdtarifdetail WHERE idtarif = %s AND idgarantie IN (%s, %s)
               ON CONFLICT (migration, nomtable, cle) DO NOTHING""",
            [MIGRATION, taux / 2, minimum / 2, idtarif, VANDALISME, VOL_ACCESSOIRES])
        curseur.execute("UPDATE stdtarifdetail SET taux = %s, primemin = %s WHERE idtarif = %s AND idgarantie IN (%s, %s)",
                        [taux / 2, minimum / 2, idtarif, VANDALISME, VOL_ACCESSOIRES])


def _regles(curseur):
    # « Vandalisme exige le vol des accessoires » (0259) devient « vendu avec »
    exige = "idcompagnie = %s AND idsousgarantie = %s AND type = 'REQUIERT' AND liees = %s"
    parametres = [NSIA, VANDALISME, str(VOL_ACCESSOIRES)]
    curseur.execute(
        f"""INSERT INTO lephare_tarif_auto_sauvegarde (migration, nomtable, cle, ligne)
            SELECT %s, 'lephare_auto_regle_interaction', id::text, jsonb_build_object('commentaire', commentaire, 'modifiepar', modifiepar)
            FROM lephare_auto_regle_interaction WHERE {exige}
            ON CONFLICT (migration, nomtable, cle) DO NOTHING""", [MIGRATION, *parametres])
    curseur.execute(f"UPDATE lephare_auto_regle_interaction SET type = 'COUPLEE', commentaire = %s, modifiepar = %s WHERE {exige}",
                    [COUPLEES[0][2], SOURCE, *parametres])
    curseur.execute("""SELECT setval(pg_get_serial_sequence('public.lephare_auto_regle_interaction', 'id'),
                              GREATEST((SELECT COALESCE(MAX(id), 1) FROM lephare_auto_regle_interaction), 1))""")
    for garantie, liee, commentaire in COUPLEES:
        curseur.execute("SELECT 1 FROM lephare_auto_regle_interaction WHERE idcompagnie = %s AND idsousgarantie = %s AND type = 'COUPLEE'",
                        [NSIA, garantie])
        if curseur.fetchone():
            continue
        curseur.execute(
            """INSERT INTO lephare_auto_regle_interaction
                   (idcompagnie, idsousgarantie, type, liees, categories, primeannuelle, commentaire, actif, ordre, datemodification, modifiepar, appliqueebareme)
               SELECT %s, %s, 'COUPLEE', %s, '', NULL, %s, TRUE, COALESCE(MAX(ordre), 0) + 1, NOW(), %s, FALSE FROM lephare_auto_regle_interaction
               RETURNING id""", [NSIA, garantie, str(liee), commentaire, SOURCE])
        curseur.execute(
            "INSERT INTO lephare_tarif_auto_sauvegarde (migration, nomtable, cle, ligne) VALUES (%s, 'lephare_auto_regle_interaction', %s, NULL)"
            " ON CONFLICT (migration, nomtable, cle) DO NOTHING", [MIGRATION, str(curseur.fetchone()[0])])


def appliquer(apps, schema_editor):
    with schema_editor.connection.cursor() as curseur:
        _tarifs(curseur)
        _regles(curseur)


def retablir(apps, schema_editor):
    with schema_editor.connection.cursor() as curseur:
        curseur.execute(
            """UPDATE stdtarifdetail AS d SET taux = (s.ligne->>'taux')::numeric, primemin = (s.ligne->>'primemin')::numeric
               FROM lephare_tarif_auto_sauvegarde AS s
               WHERE s.migration = %s AND s.nomtable = 'stdtarifdetail' AND s.cle = d.iddetail::text
                 AND d.taux = (s.ligne->>'pose_taux')::numeric AND d.primemin = (s.ligne->>'pose_primemin')::numeric""", [MIGRATION])
        curseur.execute(
            """UPDATE lephare_auto_regle_interaction AS r
               SET type = 'REQUIERT', commentaire = s.ligne->>'commentaire', modifiepar = s.ligne->>'modifiepar'
               FROM lephare_tarif_auto_sauvegarde AS s
               WHERE s.migration = %s AND s.nomtable = 'lephare_auto_regle_interaction' AND s.ligne IS NOT NULL AND s.cle = r.id::text
                 AND r.type = 'COUPLEE' AND r.liees = %s""", [MIGRATION, str(VOL_ACCESSOIRES)])
        curseur.execute(
            """DELETE FROM lephare_auto_regle_interaction AS r USING lephare_tarif_auto_sauvegarde AS s
               WHERE s.migration = %s AND s.nomtable = 'lephare_auto_regle_interaction' AND s.ligne IS NULL AND s.cle = r.id::text""", [MIGRATION])
        curseur.execute("DELETE FROM lephare_tarif_auto_sauvegarde WHERE migration = %s", [MIGRATION])


class Migration(migrations.Migration):

    dependencies = [
        ("production", "0264_rafas_appel_club_saint_michel"),
        ("configuration_api", "0118_baremes_accessoires"),
    ]

    operations = [migrations.RunPython(appliquer, retablir)]
