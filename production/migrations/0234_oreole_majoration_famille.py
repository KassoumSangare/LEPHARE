# Oreole Santé : majoration d'une famille, en montant ou en pourcentage, à côté de la réduction (demande du 2026-11-30 : « revoir la
# prise en compte de la majoration que ce soit en pourcentage ou en montant »). Sens de l'ajustement : R réduction (retirée des frais
# courtiers), M majoration (ajoutée au chargement pour sinistres à payer) ; reductionvaleur et montantreduction restent positifs
# (contraintes de la 0228) et portent la valeur saisie et le montant calculé de l'ajustement, dans son sens.
# Retour : python manage.py migrate production 0233

from django.db import migrations

AVANT = """
ALTER TABLE public.lephare_oreole_adherent
    ADD COLUMN IF NOT EXISTS ajustementsens varchar(1) NOT NULL DEFAULT 'R' CHECK (ajustementsens IN ('R', 'M'));
COMMENT ON COLUMN public.lephare_oreole_adherent.ajustementsens IS 'Ajustement de la famille : R réduction, M majoration (reductiontype, reductionvaleur, montantreduction)';
COMMENT ON COLUMN public.lephare_oreole_adherent.montantreduction IS 'Montant de l''ajustement (réduction ou majoration selon ajustementsens), hors cartes';
"""

ARRIERE = """
ALTER TABLE public.lephare_oreole_adherent DROP COLUMN IF EXISTS ajustementsens;
COMMENT ON COLUMN public.lephare_oreole_adherent.montantreduction IS 'Réduction retirée de la cotisation hors cartes (frais courtiers)';
"""


class Migration(migrations.Migration):

    dependencies = [
        ("production", "0233_correction_contrat_fichier"),
    ]

    operations = [
        migrations.RunSQL(AVANT, ARRIERE),
    ]
