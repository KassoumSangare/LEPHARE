# MINENE : formule choisie à la main et prime imposée par famille (demande du 2026-12-04 : « en MINENE, permettre de changer de
# formule pour un adhérent dans un groupe en maintenant la fonctionnalité qui entraîne le changement de prime avec l'augmentation
# ou la réduction des membres d'une famille ; permettre d'imposer la prime d'un barème comme en auto »).
# - lephare_minene_famille, une ligne par famille réglée : formule choisie et taille de la famille à ce choix (sante/formules_minene.py :
#   la famille garde sa formule tant qu'elle ne grandit pas au-delà de son maximum ni ne diminue sous son minimum), prime Santé
#   annuelle imposée et formule à laquelle elle s'applique ; supprimée avec l'adhérent (clé étrangère en cascade).
# - sp_creation_devis_sante v15 : prime imposée d'une famille à la place de sa prime de base, de ses surprimes et de la réduction
#   ou de la majoration.
# Devis et contrats déjà enregistrés inchangés ; sans cette migration, l'écran garde la formule de la taille et le barème.
# Retour : python manage.py migrate production 0239 (v14 rétablie, table supprimée)

from django.db import migrations, models

from uranus.utils.migrations import load_sql_upgrade


class Migration(migrations.Migration):

    dependencies = [
        ("production", "0239_oreole_bareme_particuliers"),
    ]

    operations = [
        migrations.CreateModel(
            name="MineneFamille",
            fields=[
                ("idadherent", models.IntegerField(db_column="idadherent", primary_key=True, serialize=False)),
                ("iddevis", models.IntegerField(db_column="iddevis", db_index=True)),
                ("idoffrechoisie", models.IntegerField(blank=True, db_column="idoffrechoisie", null=True)),
                ("taillechoisie", models.IntegerField(blank=True, db_column="taillechoisie", null=True)),
                ("idoffreimposee", models.IntegerField(blank=True, db_column="idoffreimposee", null=True)),
                ("primeimposee", models.DecimalField(blank=True, db_column="primeimposee", decimal_places=4, max_digits=18, null=True)),
                ("idoperateur", models.IntegerField(blank=True, db_column="idoperateur", null=True)),
                ("datemodification", models.DateTimeField(auto_now=True, db_column="datemodification")),
            ],
            options={
                "verbose_name": "Réglage de famille MINENE",
                "verbose_name_plural": "Réglages des familles MINENE",
                "db_table": "lephare_minene_famille",
            },
        ),
        migrations.RunSQL(
            "ALTER TABLE public.lephare_minene_famille ADD CONSTRAINT lephare_minene_famille_adherent_fk "
            "FOREIGN KEY (idadherent) REFERENCES public.stdadherent (idadherent) ON DELETE CASCADE;",
            "ALTER TABLE public.lephare_minene_famille DROP CONSTRAINT IF EXISTS lephare_minene_famille_adherent_fk;",
        ),
        migrations.RunSQL(*load_sql_upgrade(__file__, "procedures/sp_creation_devis_sante", from_version=14, to_version=15)),
    ]
