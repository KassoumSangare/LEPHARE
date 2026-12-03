# Automobile : aucune réduction sur la responsabilité civile (consigne de l'utilisateur du 2026-12-03 : « En automobile
# aucune réduction ne doit s'appliquer sur la RC »).
#  - La réduction commerciale ne s'appliquait déjà pas au groupe RC (stdsousgarantie.idgarantie = 1) ; le BNS, si. Il en
#    est retiré : NSIA (fn_calcul_prime_prorata v3, appelée par fn_garantie_offre_cat1/2/3/5_nsia), AMSA et SUNU
#    (fn_garantie_offre_cat1/2/3/5_amsa et _sunu v3). Le FGA (2 % de la prime nette RC) suit, comme le tarif à lecture
#    directe (coefficients calculés par le barème). La réduction pour système d'alarme ne touche que le vol.
#  - Conditions Particulières : colonne BNS à 0 sur la RC (fn_lephare_auto_taux_reduction_cp v2), sauf pour un véhicule
#    calculé avant, dont la prime RC porte encore le BNS (fn_liste_garanties_souscrites v3).
# Les devis et contrats déjà enregistrés ne changent pas ; un devis recalculé suit la nouvelle règle.

from django.db import migrations
from uranus.utils.migrations import load_sql_upgrade

MOTEURS = [f"fn_garantie_offre_cat{n}_{compagnie}" for n in (1, 2, 3, 5) for compagnie in ("amsa", "sunu")]


class Migration(migrations.Migration):

    dependencies = [
        ("production", "0234_oreole_majoration_famille"),
    ]

    operations = [
        migrations.RunSQL(*load_sql_upgrade(__file__, "functions/fn_calcul_prime_prorata", from_version=2, to_version=3)),
        *[
            migrations.RunSQL(*load_sql_upgrade(__file__, f"functions/{moteur}", from_version=2, to_version=3))
            for moteur in MOTEURS
        ],
        migrations.RunSQL(*load_sql_upgrade(__file__, "functions/fn_lephare_auto_taux_reduction_cp", from_version=1, to_version=2)),
        migrations.RunSQL(*load_sql_upgrade(__file__, "functions/fn_liste_garanties_souscrites", from_version=2, to_version=3)),
    ]
