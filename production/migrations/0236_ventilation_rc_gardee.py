# Automobile : la RC garde sa prime pleine quand une prime est imposée (consigne de l'utilisateur du 2026-12-03 : « les
# réductions ne doivent pas s'appliquer sur la RC c'est-à-dire la prime annuelle est égale à prime nette sauf en cas de
# prorata »).
#  - sp_lephare_ventiler_prime_imposee v2 : les garanties du groupe RC (stdsousgarantie.idgarantie = 1) d'un devis ou
#    contrat Automobile gardent leur prime calculée (barème sans réduction sur la RC, 0235) ; la prime imposée est
#    ventilée sur les autres garanties. Si elle ne couvre pas la RC, ou sans autre garantie à primes : ventilation de
#    toutes les garanties, comme en v1. Les autres branches ne changent pas.
#  - Le tarif à lecture directe (configuration_api/parametrage_auto.py, tarif_direct), appliqué comme une prime imposée,
#    porte désormais la RC pleine du barème au lieu de la RC réduite de 35 % des grilles NSIA.
# Les devis et contrats déjà enregistrés ne changent pas ; une nouvelle imposition suit la nouvelle règle.
# Retour : python manage.py migrate production 0235 (v1 rétablie)

from django.db import migrations
from uranus.utils.migrations import load_sql_upgrade


class Migration(migrations.Migration):

    dependencies = [
        ("production", "0235_auto_rc_sans_reduction"),
    ]

    operations = [
        migrations.RunSQL(*load_sql_upgrade(__file__, "procedures/sp_lephare_ventiler_prime_imposee", from_version=1, to_version=2)),
    ]
