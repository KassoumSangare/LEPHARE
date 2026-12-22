from django.db import migrations, models


class Migration(migrations.Migration):
    """Décisions du Centre des corrections sur les doublons de clients (2026-12-22) : paires jugées « deux clients
    différents », plus proposées à la fusion. Table seule, aucune donnée existante modifiée."""

    dependencies = [
        ("customer", "0017_client_nettoyage"),
    ]

    operations = [
        migrations.CreateModel(
            name="DecisionDoublon",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("idclient_a", models.IntegerField()),
                ("idclient_b", models.IntegerField()),
                ("decision", models.CharField(choices=[("distinctes", "Deux clients différents")], default="distinctes", max_length=12)),
                ("motif", models.TextField()),
                ("criteres", models.JSONField(blank=True, default=dict)),
                ("auteur", models.CharField(blank=True, default="", max_length=254)),
                ("date_decision", models.DateTimeField(auto_now_add=True)),
            ],
            options={
                "db_table": "lephare_client_doublon_decision",
            },
        ),
        migrations.AddConstraint(
            model_name="decisiondoublon",
            constraint=models.UniqueConstraint(fields=("idclient_a", "idclient_b"), name="client_doublon_paire_unique"),
        ),
    ]
