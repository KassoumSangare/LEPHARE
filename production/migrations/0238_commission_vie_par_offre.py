# Taux de commission de la branche Vie par offre commerciale (demande de l'utilisateur du 2026-12-03 : « le taux de commission
# de la branche de vie, le produit AFA est 30 %, retraite complémentaire 2 % »). Jusqu'ici la Vie prenait le seul taux de la
# compagnie (barème produit x compagnie : ALLIANZ CI VIE 30 %), y compris pour la Retraite complémentaire, et 0 % tant que
# ce barème n'était pas réglé.
#  - lephare_vie_offre.taux_commission : AFA 30 %, Retraite complémentaire 2 %, réglable dans Réglages par branche > Vie ;
#    vide = taux de la compagnie (Temporaire décès, offres nouvelles).
#  - fn_lephare_taux_commission_vie v1 : taux de l'offre du devis (ou du devis dont il découle, sinon AFA).
#  - sp_confirmation_devis v5 et sp_lephare_correction_contrat v2 : un devis Vie prend ce taux à la confirmation et à la
#    correction ; production/afa.py l'applique déjà au devis.
#  - Contrats Vie émis dans LE PHARE (depuis le 01/12/2025, hors affaires antérieures et avenants d'annulation) : taux et
#    commission alignés sur l'offre (contrat, devis, quittance), sauf commission déjà réclamée ou payée à la compagnie, ou
#    commission d'apporteur calculée sur la commission (ces contrats se corrigent dans Modifier les contrats).
# Retour : python manage.py migrate production 0237 (procédures v4 et v1 rétablies, taux des offres retiré) ; les commissions
# alignées ne reviennent pas à l'ancien taux (une remise en bloc écraserait les corrections faites ensuite à la main).

from django.db import migrations
from uranus.utils.migrations import load_sql_upgrade, load_sql_version

COLONNE = """
ALTER TABLE public.lephare_vie_offre ADD COLUMN IF NOT EXISTS taux_commission numeric(5, 2)
    CHECK (taux_commission IS NULL OR taux_commission BETWEEN 0 AND 100);
COMMENT ON COLUMN public.lephare_vie_offre.taux_commission IS
    'Taux de commission du cabinet en % de la prime nette ; vide : taux de la compagnie (stdcommissionproduitcompagnie)';
UPDATE public.lephare_vie_offre SET taux_commission = 30 WHERE code = 'AFA';
UPDATE public.lephare_vie_offre SET taux_commission = 2 WHERE code = 'RETRAITE';
"""
RETRAIT_COLONNE = "ALTER TABLE public.lephare_vie_offre DROP COLUMN IF EXISTS taux_commission;"
RETRAIT_FONCTION = "DROP FUNCTION IF EXISTS public.fn_lephare_taux_commission_vie(integer);"

# Commission réclamée ou payée à la compagnie sur la quittance du contrat (montant figé dans un bordereau)
COMMISSION_FIGEE = """
    EXISTS (SELECT 1 FROM stdquittance q
            JOIN stddetailencaissement de ON de.numeroquittance = q.numeroquittance
            JOIN stddetailreversement dr ON dr.iddetailencaissement = de.iddetailencaissement
            WHERE q.idquittance = c.idquittance
              AND (EXISTS (SELECT 1 FROM std_detail_reclamation_commission rc WHERE rc.detail_reversement_id = dr.iddetailreversement)
                   OR EXISTS (SELECT 1 FROM std_detail_paiement_commission dp
                              WHERE dp.detail_reversement_id = dr.iddetailreversement AND NOT COALESCE(dp.est_annule, FALSE))))
"""
CANDIDATS = """
    SELECT c.idcontrat, c.iddevis, c.idquittance, public.fn_lephare_taux_commission_vie(c.iddevis) AS taux,
           (""" + COMMISSION_FIGEE + """) AS figee,
           EXISTS (SELECT 1 FROM lephare_commission_apporteur ap WHERE ap.idcontrat = c.idcontrat AND ap.assiette = 'COMMISSION'
                   AND COALESCE(ap.statut, '') <> 'ANNULEE') AS apporteur
    FROM stdcontrat c
    LEFT JOIN stdavenant a ON a.idavenant = c.idavenant
    WHERE c.idproduit = 10 AND c.dateemission >= DATE '2025-12-01'
      AND COALESCE(a.codeavenant, '') NOT IN ('ANL', 'ANP', 'RET', 'RES', 'MPE', 'CHI')
      AND NOT EXISTS (SELECT 1 FROM lephare_reprise r WHERE r.idcontrat = c.idcontrat)
"""


def aligner_contrats(_apps, schema_editor):
    with schema_editor.connection.cursor() as cursor:
        cursor.execute(f"""
            CREATE TEMPORARY TABLE tmp_commission_vie ON COMMIT DROP AS
            SELECT t.* FROM ({CANDIDATS}) t JOIN stdcontrat c ON c.idcontrat = t.idcontrat
            WHERE t.taux IS NOT NULL AND COALESCE(c.taux_commission, 0) <> t.taux""")
        cursor.execute("SELECT COUNT(*) FILTER (WHERE figee), COUNT(*) FILTER (WHERE apporteur AND NOT figee) FROM tmp_commission_vie")
        figees, apporteurs = cursor.fetchone()
        cursor.execute("DELETE FROM tmp_commission_vie WHERE figee OR apporteur")
        cursor.execute("""UPDATE stdcontrat c SET taux_commission = t.taux,
                                 commissionintermediaire = ROUND(COALESCE(c.primenette, 0) * t.taux / 100, 0)
                          FROM tmp_commission_vie t WHERE c.idcontrat = t.idcontrat""")
        contrats = cursor.rowcount
        cursor.execute("""UPDATE stddevis d SET commissionintermediaire = ROUND(COALESCE(d.primenette, 0) * t.taux / 100, 0)
                          FROM tmp_commission_vie t WHERE d.iddevis = t.iddevis""")
        cursor.execute("""UPDATE stdquittance q SET taux_commission = t.taux
                          FROM tmp_commission_vie t WHERE q.idquittance = t.idquittance""")
        print(f"\n  Contrats Vie alignés sur le taux de leur offre : {contrats}"
              f" ; gardés (commission réclamée ou payée) : {figees} ; gardés (commission d'apporteur sur la commission) : {apporteurs}")


class Migration(migrations.Migration):

    dependencies = [
        ("production", "0237_sante_ajustement_primes_saisies"),
    ]

    operations = [
        migrations.RunSQL(COLONNE, RETRAIT_COLONNE),
        migrations.RunSQL(load_sql_version(__file__, "functions/fn_lephare_taux_commission_vie", 1), RETRAIT_FONCTION),
        migrations.RunSQL(*load_sql_upgrade(__file__, "procedures/sp_confirmation_devis", from_version=4, to_version=5)),
        migrations.RunSQL(*load_sql_upgrade(__file__, "procedures/sp_lephare_correction_contrat", from_version=1, to_version=2)),
        migrations.RunPython(aligner_contrats, migrations.RunPython.noop),
    ]
