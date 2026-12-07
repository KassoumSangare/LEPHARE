# RAFAS : appels de fonds par entité et historique de la demande (demande du 2026-12-07 : « on lance un appel de fonds, c'est-à-dire une
# demande d'approvisionnement, et cette demande tient compte de la consommation des assurés ; on doit pouvoir consulter l'historique de
# cette demande, si possible via un graphique ; les entités d'EXAT peuvent être séparées »).
#   - entite : société du groupe souscripteur (EXAT AGRICULTURE, CLUB SAINT MICHEL...) à laquelle se rapporte un appel de fonds, un
#     versement ou une facture, lue dans les libellés des collèges (sante/rafas.py, entite_college) ; vide : convention à une seule entité
#     ou ligne enregistrée avant cette migration (à affecter dans l'onglet Fonds) ;
#   - base (appel) : consommation et situation du fonds au moment de l'appel (dépenses remboursées, mois connus, rythme, provision
#     disponible, appel conseillé, factures en stock), gardées pour l'historique et la lettre d'appel.
# Sans cette migration, l'onglet Fonds reste celui d'avant (sans entités ni base). Retour : python manage.py migrate production 0247

from django.db import migrations

AJOUT = """
ALTER TABLE public.lephare_rafas_appel ADD COLUMN IF NOT EXISTS entite varchar(200) NOT NULL DEFAULT '';
ALTER TABLE public.lephare_rafas_appel ADD COLUMN IF NOT EXISTS base jsonb NOT NULL DEFAULT '{}'::jsonb;
ALTER TABLE public.lephare_rafas_versement ADD COLUMN IF NOT EXISTS entite varchar(200) NOT NULL DEFAULT '';
ALTER TABLE public.lephare_rafas_honoraire ADD COLUMN IF NOT EXISTS entite varchar(200) NOT NULL DEFAULT '';
"""
RETRAIT = """
ALTER TABLE public.lephare_rafas_appel DROP COLUMN IF EXISTS entite;
ALTER TABLE public.lephare_rafas_appel DROP COLUMN IF EXISTS base;
ALTER TABLE public.lephare_rafas_versement DROP COLUMN IF EXISTS entite;
ALTER TABLE public.lephare_rafas_honoraire DROP COLUMN IF EXISTS entite;
"""


class Migration(migrations.Migration):

    dependencies = [
        ("production", "0247_annulation_arrondi_ttc"),
    ]

    operations = [
        migrations.RunSQL(AJOUT, RETRAIT),
    ]
