# Règlement de commission en espèces ou par paiement mobile (demande du 2026-12-08) : nouveaux choix du mode,
# sans changement de la colonne (3 caractères) ; aucune requête SQL.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("commissions", "0002_reclamations_et_reglements"),
    ]

    operations = [
        migrations.AlterField(
            model_name="paiementcommission",
            name="mode_paiement",
            field=models.CharField(
                choices=[("CHQ", "Chèque"), ("VIR", "Virement"), ("ESP", "Espèces"), ("PYM", "Paiement mobile")],
                default="VIR",
                max_length=3,
            ),
        ),
    ]
