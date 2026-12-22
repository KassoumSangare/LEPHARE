# Incorporation dans une flotte Automobile : sp_finalisation_devis v11 (constaté le 2026-12-22 en essayant l'incorporation de
# plusieurs véhicules à des dates différentes). La v10 (0258) lisait la colonne partcabinet, que fn_lephare_accessoire_regle ne
# rend pas : la finalisation de tout devis d'incorporation Auto échouait (« la colonne r.partcabinet n'existe pas ») et ses totaux
# restaient à 0. Part du cabinet dans l'accessoire du barème daté : celle de la fiche de la compagnie, 0 sans réglage, comme prévu.
# Aucun devis ni contrat n'est modifié ; les devis d'incorporation déjà enregistrés se totalisent en les enregistrant de nouveau.
# Retour : python manage.py migrate production 0267 (v10 remise).

from django.db import migrations

from uranus.utils.migrations import load_sql_upgrade


class Migration(migrations.Migration):

    dependencies = [
        ("production", "0267_auto_sommes_securite_routiere"),
    ]

    operations = [
        migrations.RunSQL(*load_sql_upgrade(__file__, "procedures/sp_finalisation_devis", from_version=10, to_version=11)),
    ]
