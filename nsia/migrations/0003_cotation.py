# Cotations Auto obtenues de NSIA (accord de l'utilisateur du 2026-12-24 pour la migration des nouveaux champs) :
# numéro de devis NSIA (police), client NSIA, risque, offre, options choisies, primes rendues par NSIA, devis OREOLE.
# Table nouvelle, rien d'autre de modifié. Retour : python manage.py migrate nsia 0002

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('nsia', '0002_reglage'),
    ]

    operations = [
        migrations.CreateModel(
            name='CotationNsia',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('environnement', models.CharField(db_column='environnement', max_length=12)),
                ('police', models.CharField(db_column='police', max_length=40)),
                ('avenant', models.CharField(blank=True, db_column='avenant', default='', max_length=50)),
                ('client_nsia', models.CharField(blank=True, db_column='client_nsia', default='', max_length=40)),
                ('identifiant_risque', models.CharField(blank=True, db_column='identifiant_risque', default='', max_length=60)),
                ('produit', models.CharField(db_column='produit', max_length=20)),
                ('categorie', models.CharField(db_column='categorie', max_length=10)),
                ('offre', models.CharField(db_column='offre', max_length=60)),
                ('libelle_offre', models.CharField(blank=True, db_column='libelle_offre', default='', max_length=150)),
                ('garanties', models.JSONField(blank=True, db_column='garanties', default=list)),
                ('choix', models.JSONField(blank=True, db_column='choix', default=dict)),
                ('prime_nette', models.DecimalField(db_column='prime_nette', decimal_places=2, default=0, max_digits=14)),
                ('accessoires_compagnie', models.DecimalField(db_column='accessoires_compagnie', decimal_places=2, default=0, max_digits=14)),
                ('accessoires_courtier', models.DecimalField(db_column='accessoires_courtier', decimal_places=2, default=0, max_digits=14)),
                ('taxes', models.DecimalField(db_column='taxes', decimal_places=2, default=0, max_digits=14)),
                ('fga', models.DecimalField(db_column='fga', decimal_places=2, default=0, max_digits=14)),
                ('cedeao', models.DecimalField(db_column='cedeao', decimal_places=2, default=0, max_digits=14)),
                ('prime_ttc', models.DecimalField(db_column='prime_ttc', decimal_places=2, default=0, max_digits=14)),
                ('date_effet', models.DateField(blank=True, db_column='date_effet', null=True)),
                ('date_expiration', models.DateField(blank=True, db_column='date_expiration', null=True)),
                ('messages', models.JSONField(blank=True, db_column='messages', default=list)),
                ('iddevis', models.IntegerField(blank=True, db_column='iddevis', db_index=True, null=True)),
                ('idechange', models.IntegerField(blank=True, db_column='idechange', null=True)),
                ('idoperateur', models.IntegerField(blank=True, db_column='idoperateur', null=True)),
                ('operateur', models.CharField(blank=True, db_column='operateur', default='', max_length=150)),
                ('date_creation', models.DateTimeField(auto_now_add=True, db_column='date_creation')),
                ('date_cotation', models.DateTimeField(auto_now=True, db_column='date_cotation')),
            ],
            options={
                'verbose_name': 'Cotation NSIA',
                'verbose_name_plural': 'Cotations NSIA',
                'db_table': 'lephare_nsia_cotation',
                'ordering': ['-date_cotation'],
            },
        ),
        migrations.AddConstraint(
            model_name='cotationnsia',
            constraint=models.UniqueConstraint(fields=('environnement', 'police'), name='nsia_cotation_unique'),
        ),
    ]
