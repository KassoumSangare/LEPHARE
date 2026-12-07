# RAFAS : évolution des appels de fonds (demande du 2026-12-07, « Évolution du module RAFAS - gestion des appels de fonds et suivi des
# consommations », dossier de référence OREOLE ASSURANCE\RAFAS : courriers d'appel à provision n°1 et n°3, factures et relevé de compte).
#   - appel : numero_facture, numéro de la facture d'appel à provision imprimé comme celles d'OREOLE (« 03-REM-MUC/APPRORAFAS-026 » :
#     rang de l'appel de l'entité dans l'exercice, code de l'entité, année de l'exercice), unique parmi les appels non annulés ;
#   - appel et versement : annulation avec motif, date et opérateur au lieu de la suppression (historique gardé, journal d'audit) ;
#   - honoraire : sur_fonds, facture réglée en prélevant la provision du souscripteur (relevé du CLUB SAINT MICHEL 2025) ou facturée à
#     part au souscripteur (facture normalisée des honoraires et de la commission EXAT 2026) ; vrai pour les factures déjà enregistrées,
#     comptées jusqu'ici sur la provision.
# Sans cette migration, l'onglet Fonds reste celui de la migration 0248. Retour : python manage.py migrate production 0248

from django.db import migrations

AJOUT = """
ALTER TABLE public.lephare_rafas_appel ADD COLUMN IF NOT EXISTS numero_facture varchar(60) NOT NULL DEFAULT '';
ALTER TABLE public.lephare_rafas_appel ADD COLUMN IF NOT EXISTS annule boolean NOT NULL DEFAULT false;
ALTER TABLE public.lephare_rafas_appel ADD COLUMN IF NOT EXISTS motif_annulation text NOT NULL DEFAULT '';
ALTER TABLE public.lephare_rafas_appel ADD COLUMN IF NOT EXISTS date_annulation timestamptz;
ALTER TABLE public.lephare_rafas_appel ADD COLUMN IF NOT EXISTS operateur_annulation varchar(150) NOT NULL DEFAULT '';
ALTER TABLE public.lephare_rafas_versement ADD COLUMN IF NOT EXISTS annule boolean NOT NULL DEFAULT false;
ALTER TABLE public.lephare_rafas_versement ADD COLUMN IF NOT EXISTS motif_annulation text NOT NULL DEFAULT '';
ALTER TABLE public.lephare_rafas_versement ADD COLUMN IF NOT EXISTS date_annulation timestamptz;
ALTER TABLE public.lephare_rafas_versement ADD COLUMN IF NOT EXISTS operateur_annulation varchar(150) NOT NULL DEFAULT '';
ALTER TABLE public.lephare_rafas_honoraire ADD COLUMN IF NOT EXISTS sur_fonds boolean NOT NULL DEFAULT true;
CREATE UNIQUE INDEX IF NOT EXISTS lephare_rafas_appel_facture ON public.lephare_rafas_appel (upper(numero_facture))
    WHERE numero_facture <> '' AND NOT annule;
"""
RETRAIT = """
DROP INDEX IF EXISTS public.lephare_rafas_appel_facture;
ALTER TABLE public.lephare_rafas_honoraire DROP COLUMN IF EXISTS sur_fonds;
ALTER TABLE public.lephare_rafas_versement DROP COLUMN IF EXISTS operateur_annulation;
ALTER TABLE public.lephare_rafas_versement DROP COLUMN IF EXISTS date_annulation;
ALTER TABLE public.lephare_rafas_versement DROP COLUMN IF EXISTS motif_annulation;
ALTER TABLE public.lephare_rafas_versement DROP COLUMN IF EXISTS annule;
ALTER TABLE public.lephare_rafas_appel DROP COLUMN IF EXISTS operateur_annulation;
ALTER TABLE public.lephare_rafas_appel DROP COLUMN IF EXISTS date_annulation;
ALTER TABLE public.lephare_rafas_appel DROP COLUMN IF EXISTS motif_annulation;
ALTER TABLE public.lephare_rafas_appel DROP COLUMN IF EXISTS annule;
ALTER TABLE public.lephare_rafas_appel DROP COLUMN IF EXISTS numero_facture;
"""


class Migration(migrations.Migration):

    dependencies = [
        ("production", "0248_rafas_entites_appels"),
    ]

    operations = [
        migrations.RunSQL(AJOUT, RETRAIT),
    ]
