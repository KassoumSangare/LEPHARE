# RAFAS : seuil d'alerte et appel de fonds propres à une entreprise du groupe souscripteur (réponse de l'utilisateur du 2026-12-14 pour
# CLUB SAINT MICHEL, 7 familles et 2,5 M de cotisations par an : « met seuil à 1,5M et le montant d'appel sera saisi »).
#   - montants_entites : {"CLUB SAINT MICHEL": {"seuil": 1500000, "appel": 0}} ; appel 0 = montant saisi à chaque appel de fonds ;
#     une entreprise absente prend les valeurs par défaut du code (sante/rafas_modeles.py MONTANTS_ENTITES), sinon celles de l'exercice
#     (seuil_alerte_montant, montant_appel, migration 0250).
# Exercices existants : rien d'enregistré, les valeurs par défaut s'appliquent. Retour : python manage.py migrate production 0254

from django.db import migrations

AJOUT = """
ALTER TABLE public.lephare_rafas_exercice ADD COLUMN IF NOT EXISTS montants_entites jsonb NOT NULL DEFAULT '{}'::jsonb;
COMMENT ON COLUMN public.lephare_rafas_exercice.montants_entites IS 'Seuil d''alerte et appel de fonds propres à une entreprise du groupe (F CFA ; appel 0 = saisi à chaque appel)';
"""
RETRAIT = """
ALTER TABLE public.lephare_rafas_exercice DROP COLUMN IF EXISTS montants_entites;
"""


class Migration(migrations.Migration):

    dependencies = [
        ("production", "0254_avenant_periode_renouvelee"),
    ]

    operations = [
        migrations.RunSQL(AJOUT, RETRAIT),
    ]
