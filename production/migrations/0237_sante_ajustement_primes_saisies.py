# Santé hors MINENE : la réduction ou la majoration saisie s'applique aux primes saisies (demande de l'utilisateur du
# 2026-12-03 : « dans les champs de saisie de santé applique la réduction lorsqu'elle est remplie »).
#  - sp_creation_devis_sante v14 : prime par famille, par affilié ou globale et surprime saisie multipliées par
#    (1 - taux / 100), taux positif = réduction, négatif = majoration, chaque montant arrondi au franc ; accessoire
#    inchangé. Jusqu'ici, comme URANUS, le taux était enregistré sans être appliqué. MINENE inchangé.
#  - Écran (aperçu) et état des assurés : prime avant ajustement et réduction ou majoration affichées (sante/utils.py).
# Les devis et contrats déjà enregistrés ne changent pas ; un devis réenregistré ou renouvelé applique son taux.
# Retour : python manage.py migrate production 0236 (v13 rétablie)

from django.db import migrations
from uranus.utils.migrations import load_sql_upgrade


class Migration(migrations.Migration):

    dependencies = [
        ("production", "0236_ventilation_rc_gardee"),
    ]

    operations = [
        migrations.RunSQL(*load_sql_upgrade(__file__, "procedures/sp_creation_devis_sante", from_version=13, to_version=14)),
    ]
