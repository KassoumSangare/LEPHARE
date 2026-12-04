# Oreole Santé : barème Particuliers d'OREOLE mis à jour le 2026-12-03 (Bureau, _OREOLE ASSURANCE\SANTE\OREOLE SANTE\RENOUVELLEMENT
# OREOLE SANTE\TARIF ET BAREME MICROASSURANCE OREOLE SANTE- PARTICULIERS.xlsx) :
#  - feuille « OPTION 2- 850 000 FCFA » : prime HT 300 000 F (242 033 F avant ; chargement =(487430+89537)-57967 = 519 000 F), cotisation,
#    IA et AFA inchangées. Seuls la part du gestionnaire (prime HT), ses honoraires et la commission OREOLE changent ;
#  - feuille « TARIF ATITSO » : offre particulière de 575 000 F (option 3) : prime HT 242 032 F, Santé 561 500 F (accessoires de 10 000 F
#    reportés au chargement, règle du 2026-11-05), IA 6 000 F (capital 2 000 000 F, tarif IA 154), AFA 7 500 F (capital 500 000 F),
#    enfant à partir du 5e 50 000 F, barème 80 % / 80 % de l'offre 600 000 F.
# Aucune famille n'est enregistrée sur l'offre 850 000 F au 2026-12-03 ; devis et contrats déjà émis inchangés.
# Retour : python manage.py migrate production 0238 (prime HT 242 033 F, offre 575 000 F particuliers retirée si aucune famille ne l'utilise).

from django.db import migrations

AUTEUR = "Migration 0239 : barème Particuliers du 2026-12-03"
CODE_575 = "P575"
BAREME_80 = {"chambre": 20000, "ambulance": 20000, "simple": 150000, "gemellaire": 200000, "chirurgical": 300000, "hors": 50000,
             "optique_a": 50000, "optique_e": 40000, "dentaire": 80000, "plafond": 2500000}


def appliquer(apps, schema_editor):
    with schema_editor.connection.cursor() as c:
        c.execute("UPDATE public.lephare_oreole_offre SET primeht = 300000, datemodification = now(), modifiepar = %s WHERE code = 'P850'", [AUTEUR])
        c.execute("SELECT 1 FROM public.lephare_oreole_offre WHERE code = %s", [CODE_575])
        if c.fetchone():
            return
        c.execute("SELECT idtarif FROM public.stdtarif WHERE libelle = 'OREOLE SANTE' ORDER BY idtarif LIMIT 1")
        tarif = c.fetchone()
        if not tarif:
            return
        c.execute("""
            INSERT INTO public.stdoffre (actif, anticipation, differe, echeance, entreprise, exoneredeaccess, exoneredetaxes, flotte, gestion,
                idoffre, jpaiement, libelleoffre, majfract, payement, ppr, renouvelable, visibilite, idtarif, idzonecouverture)
            SELECT TRUE, 45, 0, 'L', FALSE, FALSE, TRUE, FALSE, FALSE, COALESCE(MAX(idoffre), 0) + 1, 26, 'OREOLE SANTE PARTICULIER 575 000',
                   0, 'A', 'S', 'N', 'T', %s, 1
            FROM public.stdoffre
            RETURNING idoffre
        """, [tarif[0]])
        id_offre = c.fetchone()[0]
        for sous_garantie in (98, 99, 167):
            c.execute("""
                INSERT INTO public.stdoffregarantie (idoffregarantie, idoffre, idsousgarantie, franchisemaximum, franchiseminimum, idcompagnie, tauxfranchise, ordreaffichage)
                SELECT COALESCE(MAX(idoffregarantie), 0) + 1, %s, %s, 0, 0, 29, 0, 0 FROM public.stdoffregarantie
            """, [id_offre, sous_garantie])
        ordre = 3  # après les offres 600 000 et 850 000 des particuliers
        g = BAREME_80
        c.execute("UPDATE public.lephare_oreole_offre SET ordre = ordre + 1 WHERE ordre >= %s", [ordre])
        c.execute("""
            INSERT INTO public.lephare_oreole_offre (idoffre, code, cible, nature, libelle, cotisation, primeht, accessoires, partia, partafa,
                idoffreia, capitalia, capitalafa, enfantsupplementaire, tauxsoinsexternes, tauxhospitalisation, chambreparjour, ambulanceparcas,
                accouchementsimple, accouchementgemellaire, accouchementchirurgical, accouchementhorsstructure, optiqueadulte, optiqueenfant,
                dentaireparpersonne, plafondannuel, reseau, ordre, modifiepar)
            VALUES (%s, %s, 'P', 'NEGOCIE', 'Particulier 575 000', 575000, 242032, 0, 6000, 7500, 154, 2000000, 500000, 50000, 80, 80,
                    %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'MCI_80', %s, %s)
        """, [id_offre, CODE_575, g["chambre"], g["ambulance"], g["simple"], g["gemellaire"], g["chirurgical"], g["hors"], g["optique_a"],
              g["optique_e"], g["dentaire"], g["plafond"], ordre, AUTEUR])


def retablir(apps, schema_editor):
    with schema_editor.connection.cursor() as c:
        c.execute("UPDATE public.lephare_oreole_offre SET primeht = 242033, datemodification = now(), modifiepar = 'Retour de la migration 0239' WHERE code = 'P850'")
        c.execute("""SELECT o.idoffre FROM public.lephare_oreole_offre o WHERE o.code = %s
                     AND NOT EXISTS (SELECT 1 FROM public.lephare_oreole_adherent s WHERE s.idoffre = o.idoffre)""", [CODE_575])
        ligne = c.fetchone()
        if ligne:
            c.execute("DELETE FROM public.lephare_oreole_offre WHERE idoffre = %s", ligne)
            c.execute("DELETE FROM public.stdoffregarantie WHERE idoffre = %s", ligne)
            c.execute("DELETE FROM public.stdoffre WHERE idoffre = %s", ligne)
            c.execute("UPDATE public.lephare_oreole_offre SET ordre = ordre - 1 WHERE ordre > 3")


class Migration(migrations.Migration):

    dependencies = [
        ("production", "0238_commission_vie_par_offre"),
    ]

    operations = [migrations.RunPython(appliquer, retablir)]
