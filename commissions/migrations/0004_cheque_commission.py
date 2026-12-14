# Préencaissement des chèques de commission (demande du 2026-12-14) : chèque de l'assureur enregistré une seule fois, puis
# débité au fur et à mesure des règlements (std_paiement_commission.cheque_commission_id). Table vide et colonne facultative : les
# règlements déjà enregistrés ne changent pas. La colonne ne s'appelle pas cheque_id : une ancienne migration absente du dépôt
# (0002_paiementcommission_cheque, 2026-09-06) a laissé ce nom sur des bases, vers les chèques de primes (stdcheque).

from decimal import Decimal

import django.core.validators
import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("configuration_api", "0072_apporteur"),
        ("commissions", "0003_modes_paiement_especes_mobile"),
    ]

    operations = [
        migrations.CreateModel(
            name="ChequeCommission",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("numero", models.CharField(max_length=50)),
                ("cle_numero", models.CharField(editable=False, max_length=50)),
                ("montant", models.DecimalField(
                    decimal_places=4, max_digits=19,
                    validators=[django.core.validators.MinValueValidator(Decimal("0.01"))])),
                ("date_cheque", models.DateField(blank=True, null=True)),
                ("date_reception", models.DateField(db_index=True, default=django.utils.timezone.localdate)),
                ("notes", models.TextField(blank=True, default="")),
                ("annule", models.BooleanField(db_index=True, default=False)),
                ("motif_annulation", models.TextField(blank=True, default="")),
                ("annule_le", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("annule_par", models.ForeignKey(
                    blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                    related_name="cheques_commission_annules", to=settings.AUTH_USER_MODEL)),
                ("banque", models.ForeignKey(
                    db_column="idbanque", on_delete=django.db.models.deletion.PROTECT,
                    related_name="cheques_commission", to="configuration_api.banque")),
                ("compagnie", models.ForeignKey(
                    on_delete=django.db.models.deletion.PROTECT, related_name="cheques_commission",
                    to="configuration_api.compagnie")),
                ("created_by", models.ForeignKey(
                    on_delete=django.db.models.deletion.PROTECT, related_name="cheques_commission_crees",
                    to=settings.AUTH_USER_MODEL)),
            ],
            options={
                "verbose_name": "Chèque de commission",
                "verbose_name_plural": "Chèques de commission",
                "db_table": "std_cheque_commission",
                "ordering": ["-date_reception", "-id"],
            },
        ),
        migrations.AddConstraint(
            model_name="chequecommission",
            constraint=models.UniqueConstraint(
                condition=models.Q(("annule", False)), fields=("cle_numero", "banque"), name="cheque_commission_unique"),
        ),
        migrations.AddConstraint(
            model_name="chequecommission",
            constraint=models.CheckConstraint(check=models.Q(("montant__gt", 0)), name="cheque_commission_montant_positif"),
        ),
        migrations.AddField(
            model_name="paiementcommission",
            name="cheque_commission",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="paiements",
                to="commissions.chequecommission"),
        ),
    ]
