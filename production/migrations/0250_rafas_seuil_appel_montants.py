# RAFAS : seuil d'alerte et appel de fonds en francs (règle de l'utilisateur du 2026-12-09 : « le fonds d'alerte pour un appel de fonds est de
# 15 000 000 F et l'appel de fonds est de 40 000 000 F »). Ils remplacent dans les calculs le seuil et la provision exprimés en mois de
# dépenses (seuil_alerte_mois, mois_provision : colonnes gardées, plus lues).
#   - seuil_alerte_montant : provision disponible en dessous de laquelle le fonds est en alerte et un appel de fonds conseillé ;
#   - montant_appel : montant d'un appel de fonds (appel conseillé : autant d'appels qu'il en faut pour repasser au-dessus du seuil, appels
#     émis et pas encore versés compris).
# Exercices existants : 15 000 000 F et 40 000 000 F. Retour : python manage.py migrate production 0249

from django.db import migrations

AJOUT = """
ALTER TABLE public.lephare_rafas_exercice ADD COLUMN IF NOT EXISTS seuil_alerte_montant numeric(16, 0) NOT NULL DEFAULT 15000000
    CHECK (seuil_alerte_montant >= 0);
ALTER TABLE public.lephare_rafas_exercice ADD COLUMN IF NOT EXISTS montant_appel numeric(16, 0) NOT NULL DEFAULT 40000000
    CHECK (montant_appel >= 0);
COMMENT ON COLUMN public.lephare_rafas_exercice.seuil_alerte_montant IS 'Provision disponible sous laquelle un appel de fonds est conseillé (F CFA)';
COMMENT ON COLUMN public.lephare_rafas_exercice.montant_appel IS 'Montant d''un appel de fonds (F CFA)';
"""
RETRAIT = """
ALTER TABLE public.lephare_rafas_exercice DROP COLUMN IF EXISTS montant_appel;
ALTER TABLE public.lephare_rafas_exercice DROP COLUMN IF EXISTS seuil_alerte_montant;
"""


class Migration(migrations.Migration):

    dependencies = [
        ("production", "0249_rafas_annulation_facturation"),
    ]

    operations = [
        migrations.RunSQL(AJOUT, RETRAIT),
    ]
