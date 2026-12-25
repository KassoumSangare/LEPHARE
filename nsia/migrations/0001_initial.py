# Passerelle NSIA, socle (demande du 2026-12-24 : « est-ce possible de commencer le développement du côté auto ») :
# journal des échanges avec NSIA (en ajout seul), référentiels NSIA lus (offres, formulaires, listes) et correspondances
# entre les listes OREOLE et les codes NSIA. Trois tables nouvelles, aucune table existante modifiée, aucune donnée reprise.
# Retour : python manage.py migrate nsia zero

from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name="EchangeNsia",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("date", models.DateTimeField(auto_now_add=True, db_column="date_echange", db_index=True)),
                ("environnement", models.CharField(db_column="environnement", max_length=12)),
                ("operation", models.CharField(db_column="operation", max_length=60)),
                ("methode", models.CharField(db_column="methode", max_length=8)),
                ("route", models.CharField(db_column="route", max_length=300)),
                ("ecriture", models.BooleanField(db_column="ecriture", default=False)),
                ("resultat", models.CharField(choices=[("succes", "Réussi"), ("refus", "Refusé par NSIA"),
                                                       ("indisponible", "NSIA indisponible"), ("acces", "Accès refusé"),
                                                       ("bloque", "Non envoyé")],
                                              db_column="resultat", db_index=True, max_length=16)),
                ("statut_http", models.IntegerField(blank=True, db_column="statut_http", null=True)),
                ("code_nsia", models.CharField(blank=True, db_column="code_nsia", default="", max_length=60)),
                ("message", models.TextField(blank=True, db_column="message", default="")),
                ("reference", models.CharField(blank=True, db_column="reference", default="", max_length=80)),
                ("requete_nsia", models.CharField(blank=True, db_column="requete_nsia", default="", max_length=80)),
                ("trace", models.CharField(blank=True, db_column="trace", default="", max_length=80)),
                ("duree_ms", models.IntegerField(blank=True, db_column="duree_ms", null=True)),
                ("envoi", models.JSONField(blank=True, db_column="envoi", null=True)),
                ("reponse", models.JSONField(blank=True, db_column="reponse", null=True)),
                ("objet", models.CharField(blank=True, db_column="objet", default="", max_length=40)),
                ("idobjet", models.IntegerField(blank=True, db_column="idobjet", null=True)),
                ("idoperateur", models.IntegerField(blank=True, db_column="idoperateur", null=True)),
                ("operateur", models.CharField(blank=True, db_column="operateur", default="", max_length=150)),
            ],
            options={
                "verbose_name": "Échange avec NSIA",
                "verbose_name_plural": "Échanges avec NSIA",
                "db_table": "lephare_nsia_echange",
                "ordering": ["-id"],
                "indexes": [models.Index(fields=["objet", "idobjet"], name="nsia_echange_objet")],
            },
        ),
        migrations.CreateModel(
            name="ReferentielNsia",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("nature", models.CharField(db_column="nature", max_length=20)),
                ("environnement", models.CharField(db_column="environnement", max_length=12)),
                ("produit", models.CharField(blank=True, db_column="produit", default="", max_length=20)),
                ("categorie", models.CharField(blank=True, db_column="categorie", default="", max_length=10)),
                ("type_client", models.CharField(blank=True, db_column="type_client", default="", max_length=20)),
                ("mode", models.CharField(blank=True, db_column="mode", default="", max_length=10)),
                ("nom", models.CharField(blank=True, db_column="nom", default="", max_length=60)),
                ("donnees", models.JSONField(db_column="donnees")),
                ("nombre", models.IntegerField(db_column="nombre", default=0)),
                ("empreinte", models.CharField(db_column="empreinte", max_length=64)),
                ("date_lecture", models.DateTimeField(db_column="date_lecture")),
                ("date_changement", models.DateTimeField(db_column="date_changement")),
                ("idechange", models.BigIntegerField(blank=True, db_column="idechange", null=True)),
            ],
            options={
                "verbose_name": "Référentiel NSIA",
                "verbose_name_plural": "Référentiels NSIA",
                "db_table": "lephare_nsia_referentiel",
                "ordering": ["nature", "produit", "categorie", "type_client", "mode", "nom"],
                "constraints": [
                    models.UniqueConstraint(
                        fields=["environnement", "nature", "produit", "categorie", "type_client", "mode", "nom"],
                        name="nsia_referentiel_unique"),
                ],
            },
        ),
        migrations.CreateModel(
            name="CorrespondanceNsia",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("liste", models.CharField(db_column="liste", max_length=20)),
                ("valeur_oreole", models.CharField(db_column="valeur_oreole", max_length=40)),
                ("libelle_oreole", models.CharField(blank=True, db_column="libelle_oreole", default="", max_length=200)),
                ("code_nsia", models.CharField(db_column="code_nsia", max_length=120)),
                ("libelle_nsia", models.CharField(blank=True, db_column="libelle_nsia", default="", max_length=250)),
                ("origine", models.CharField(db_column="origine", default="manuel", max_length=10)),
                ("idoperateur", models.IntegerField(blank=True, db_column="idoperateur", null=True)),
                ("operateur", models.CharField(blank=True, db_column="operateur", default="", max_length=150)),
                ("date_maj", models.DateTimeField(auto_now=True, db_column="date_maj")),
            ],
            options={
                "verbose_name": "Correspondance OREOLE - NSIA",
                "verbose_name_plural": "Correspondances OREOLE - NSIA",
                "db_table": "lephare_nsia_correspondance",
                "ordering": ["liste", "libelle_oreole"],
                "constraints": [models.UniqueConstraint(fields=["liste", "valeur_oreole"], name="nsia_correspondance_unique")],
            },
        ),
    ]
