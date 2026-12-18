# RAFAS : liste de l'effectif tenue par OREOLE (demande du 2026-12-18 ; modèle retenu « EFFECTIF AU 31-10-2026.xlsx », feuille TABLEAU, importé
# après le fichier des sinistres du gestionnaire). Chaque personne de la liste garde ce que la liste et son rapprochement lui donnent :
#   - zone : zone de concentration écrite dans la liste (vide pour CLUB SAINT MICHEL, sans zone) ;
#   - entreprise : EXAT AGRICULTURE ou CLUB SAINT MICHEL, deux entreprises distinctes (police du gestionnaire de la personne, sinon de sa famille) ;
#   - categorie : collège AM/O ou CADRES ;
#   - rapprochement : comment la personne a été retrouvée chez le gestionnaire (MATRICULE, NOM_NAISSANCE, NOM, PROCHE, ABSENT) ; vide pour une
#     ligne d'un effectif du gestionnaire.
# Lignes existantes : valeurs vides, rien ne change pour les effectifs du gestionnaire. Compatible PostgreSQL 11.
# Retour : python manage.py migrate production 0262

from django.db import migrations

AJOUT = """
ALTER TABLE public.lephare_rafas_beneficiaire ADD COLUMN IF NOT EXISTS zone varchar(80) NOT NULL DEFAULT '';
ALTER TABLE public.lephare_rafas_beneficiaire ADD COLUMN IF NOT EXISTS entreprise varchar(150) NOT NULL DEFAULT '';
ALTER TABLE public.lephare_rafas_beneficiaire ADD COLUMN IF NOT EXISTS categorie varchar(10) NOT NULL DEFAULT '';
ALTER TABLE public.lephare_rafas_beneficiaire ADD COLUMN IF NOT EXISTS rapprochement varchar(20) NOT NULL DEFAULT '';
COMMENT ON COLUMN public.lephare_rafas_beneficiaire.zone IS 'Liste de l''effectif d''OREOLE : zone de concentration';
COMMENT ON COLUMN public.lephare_rafas_beneficiaire.entreprise IS 'Liste de l''effectif d''OREOLE : entreprise du groupe souscripteur';
COMMENT ON COLUMN public.lephare_rafas_beneficiaire.categorie IS 'Liste de l''effectif d''OREOLE : collège AM/O ou CADRES';
COMMENT ON COLUMN public.lephare_rafas_beneficiaire.rapprochement IS 'Liste de l''effectif d''OREOLE : rapprochement avec le gestionnaire (vide : effectif du gestionnaire)';
"""
RETRAIT = """
ALTER TABLE public.lephare_rafas_beneficiaire DROP COLUMN IF EXISTS rapprochement;
ALTER TABLE public.lephare_rafas_beneficiaire DROP COLUMN IF EXISTS categorie;
ALTER TABLE public.lephare_rafas_beneficiaire DROP COLUMN IF EXISTS entreprise;
ALTER TABLE public.lephare_rafas_beneficiaire DROP COLUMN IF EXISTS zone;
"""


class Migration(migrations.Migration):

    dependencies = [
        ("production", "0262_reglages_suivi_rafas_consommations"),
    ]

    operations = [
        migrations.RunSQL(AJOUT, RETRAIT),
    ]
