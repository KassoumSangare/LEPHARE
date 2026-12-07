# Oreole Santé : 4e offre Particuliers (famille), demande du 2026-12-04 : « créer une 4e offre en famille pour Oreole Santé avec pour
# prime santé 818 000 F, IA 17 000 F et AFA 15 000 F : on maintient le même mode de calcul que l'offre 850 000 F ».
# Cotisation 850 000 F par famille = Santé 818 000 + IA 17 000 + AFA 15 000. Tout le reste est recopié de l'offre P850 au moment de la
# migration : prime HT du gestionnaire, accessoires, capital AFA, enfant à partir du 5e, barème de soins (80 % / 100 %), plafond,
# réseau, nature Particuliers. IA à 17 000 F : offre IA 156 au capital de 4 000 000 F, comme les offres Entreprises à 17 000 F.
# Rangée en 4e position des offres Particuliers, réglable ensuite dans Administration > Oreole Santé.
# Retour : python manage.py migrate production 0242 (offre retirée si aucune famille ne l'utilise).

from django.db import migrations

AUTEUR = "Migration 0243 : 4e offre Particuliers (IA 17 000)"
CODE, CODE_MODELE = "P850IA", "P850"
LIBELLE = "Oreole Plus 850 000 IA 17 000"
COTISATION, PART_IA, PART_AFA = 850000, 17000, 15000
OFFRE_IA, CAPITAL_IA = 156, 4000000
ORDRE = 4  # après les offres Particuliers 600 000, 850 000 et 575 000


def appliquer(apps, schema_editor):
    with schema_editor.connection.cursor() as c:
        c.execute("SELECT 1 FROM public.lephare_oreole_offre WHERE code = %s", [CODE])
        if c.fetchone():
            return
        c.execute("SELECT idoffre FROM public.lephare_oreole_offre WHERE code = %s", [CODE_MODELE])
        modele = c.fetchone()
        if not modele:
            raise RuntimeError(f"Offre Oreole {CODE_MODELE} introuvable : la 4e offre Particuliers en recopie le mode de calcul.")
        modele = modele[0]
        c.execute("""
            INSERT INTO public.stdoffre (actif, anticipation, differe, echeance, entreprise, exoneredeaccess, exoneredetaxes, flotte, gestion,
                idoffre, jpaiement, libelleoffre, majfract, payement, ppr, renouvelable, visibilite, idtarif, idzonecouverture)
            SELECT o.actif, o.anticipation, o.differe, o.echeance, o.entreprise, o.exoneredeaccess, o.exoneredetaxes, o.flotte, o.gestion,
                   (SELECT COALESCE(MAX(idoffre), 0) + 1 FROM public.stdoffre), o.jpaiement, %s, o.majfract, o.payement, o.ppr,
                   o.renouvelable, o.visibilite, o.idtarif, o.idzonecouverture
            FROM public.stdoffre o WHERE o.idoffre = %s
            RETURNING idoffre
        """, ["OREOLE SANTE " + LIBELLE.upper(), modele])
        id_offre = c.fetchone()[0]
        c.execute("""
            INSERT INTO public.stdoffregarantie (idoffregarantie, idoffre, idsousgarantie, franchisemaximum, franchiseminimum, idcompagnie,
                tauxfranchise, ordreaffichage)
            SELECT (SELECT COALESCE(MAX(idoffregarantie), 0) FROM public.stdoffregarantie) + ROW_NUMBER() OVER (ORDER BY g.idoffregarantie),
                   %s, g.idsousgarantie, g.franchisemaximum, g.franchiseminimum, g.idcompagnie, g.tauxfranchise, g.ordreaffichage
            FROM public.stdoffregarantie g WHERE g.idoffre = %s
        """, [id_offre, modele])
        c.execute("UPDATE public.lephare_oreole_offre SET ordre = ordre + 1 WHERE ordre >= %s", [ORDRE])
        c.execute("""
            INSERT INTO public.lephare_oreole_offre (idoffre, code, cible, nature, libelle, cotisation, primeht, accessoires, partia, partafa,
                idoffreia, capitalia, capitalafa, enfantsupplementaire, tauxsoinsexternes, tauxhospitalisation, chambreparjour, ambulanceparcas,
                accouchementsimple, accouchementgemellaire, accouchementchirurgical, accouchementhorsstructure, optiqueadulte, optiqueenfant,
                dentaireparpersonne, plafondannuel, reseau, actif, ordre, modifiepar)
            SELECT %s, %s, m.cible, m.nature, %s, %s, m.primeht, m.accessoires, %s, %s, %s, %s, m.capitalafa, m.enfantsupplementaire,
                   m.tauxsoinsexternes, m.tauxhospitalisation, m.chambreparjour, m.ambulanceparcas, m.accouchementsimple,
                   m.accouchementgemellaire, m.accouchementchirurgical, m.accouchementhorsstructure, m.optiqueadulte, m.optiqueenfant,
                   m.dentaireparpersonne, m.plafondannuel, m.reseau, TRUE, %s, %s
            FROM public.lephare_oreole_offre m WHERE m.code = %s
        """, [id_offre, CODE, LIBELLE, COTISATION, PART_IA, PART_AFA, OFFRE_IA, CAPITAL_IA, ORDRE, AUTEUR, CODE_MODELE])


def retablir(apps, schema_editor):
    with schema_editor.connection.cursor() as c:
        c.execute("""SELECT o.idoffre FROM public.lephare_oreole_offre o WHERE o.code = %s
                     AND NOT EXISTS (SELECT 1 FROM public.lephare_oreole_adherent s WHERE s.idoffre = o.idoffre)""", [CODE])
        ligne = c.fetchone()
        if ligne:
            c.execute("DELETE FROM public.lephare_oreole_offre WHERE idoffre = %s", ligne)
            c.execute("DELETE FROM public.stdoffregarantie WHERE idoffre = %s", ligne)
            c.execute("DELETE FROM public.stdoffre WHERE idoffre = %s", ligne)
            c.execute("UPDATE public.lephare_oreole_offre SET ordre = ordre - 1 WHERE ordre > %s", [ORDRE])


class Migration(migrations.Migration):

    dependencies = [
        ("production", "0242_oreole_surprimes_age_convention"),
    ]

    operations = [migrations.RunPython(appliquer, retablir)]
