# Barèmes d'accessoires datés par compagnie (demande du 2026-12-16, révision tarifaire NSIA) : tables
# lephare_accessoire_bareme et lephare_accessoire_regle, et barème NSIA validé par sa Direction générale, arrêté au
# 06/10/2026 (« Nouveau_Barème_Accessoires_NSIA_Assurances_CI_validé_DG.docx »), complété par les coûts de police des courtes
# périodes (« ACCESSOIRES 2026 NOVATECH Validé intégrant les courtes périodes.xlsx »).
#
# Date d'effet : 16/12/2026, donnée par OREOLE (les documents n'en indiquent pas). Les affaires et avenants qui prennent effet
# avant gardent l'ancien barème, ce qui est déjà émis aussi (production 0258). La Santé n'est pas concernée (décision d'OREOLE du
# 2026-12-16) : elle garde ses accessoires et leur partage. Réglable dans Administration > Accessoires >
# Barèmes datés.
# Retour : python manage.py migrate configuration_api 0116

from datetime import date
from decimal import Decimal

import django.db.models.deletion
from django.db import migrations, models

NSIA = 1
DATE_EFFET = date(2026, 12, 16)
# Offres MINENE : IA (66) et RC chef de famille (67), accessoires de leur propre tarif ; Santé MINENE a son calcul à part
OFFRES_EXCLUES = "66,67"


def _regles():
    """(cas, durée min, durée max, prime max, montant, taux, montant par unité, unités comprises, minimum)"""
    def ligne(cas, montant=0, prime=None, taux="0", unite=0, comprises=0, minimum=0, duree=(None, None)):
        return dict(Cas=cas, DureeMin=duree[0], DureeMax=duree[1], PrimeMax=prime, Montant=montant, Taux=Decimal(taux),
                    MontantUnite=unite, UnitesComprises=comprises, Minimum=minimum)

    regles = [
        # Courtes périodes (Excel) : un mois entamé compte pour un mois ; 2 mois comme 3, 4 et 5 comme 6 ; au-delà de 100 000 F
        # à 6 mois et de 7 à 11 mois : barème annuel sur la prime de la période
        ligne("AUTO_MONO", 1000, duree=(1, 1)),
        ligne("AUTO_MONO", 2500, duree=(2, 3)),
        ligne("AUTO_MONO", 5000, prime=100000, duree=(4, 6)),
    ]
    regles += [ligne("AUTO_MONO", m, prime=p) for p, m in (
        (100000, 6000), (250000, 9000), (500000, 12000), (1000000, 24000), (2500000, 36000), (5000000, 50000), (None, 60000))]
    regles.append(ligne("AUTO_FLOTTE", 8000, unite=2000, comprises=2))
    regles += [ligne("RISQUES_DIVERS", m, prime=p) for p, m in (
        (100000, 10000), (250000, 15000), (500000, 20000), (1000000, 35000), (2500000, 50000), (5000000, 100000))]
    # Au-delà de 5 000 000 F : 0,5 % + 50 000 F, jamais moins que la tranche précédente (100 000 F)
    regles.append(ligne("RISQUES_DIVERS", 50000, taux="0.5", minimum=100000))
    regles += [
        ligne("TRANSPORT_AERIEN", 2500), ligne("TRANSPORT_MARITIME", 2500), ligne("TRANSPORT_TERRESTRE", unite=6000),
        ligne("TRANSPORT_CORPS_RC", taux="2", minimum=10000),
    ]
    regles += [
        ligne("AVENANT_CHI", 2000), ligne("AVENANT_CHN", 2000), ligne("AVENANT_ANA", 2000), ligne("AVENANT_INC", unite=2000),
        ligne("AVENANT_RES", 6000),
    ]
    return regles


def creer(apps, schema_editor):
    Bareme = apps.get_model("configuration_api", "BaremeAccessoire")
    Regle = apps.get_model("configuration_api", "RegleAccessoire")
    bareme = Bareme.objects.create(
        IdCompagnie=NSIA, Libelle="Barème NSIA validé DG", DateEffet=DATE_EFFET, Actif=True, OffresExclues=OFFRES_EXCLUES,
        Source="Nouveau barème des accessoires validé DG, arrêté au 06/10/2026 ; courtes périodes : Excel NOVATECH 2026")
    Regle.objects.bulk_create([Regle(Bareme=bareme, **r) for r in _regles()])


class Migration(migrations.Migration):

    dependencies = [("configuration_api", "0116_oreole_convention")]

    operations = [
        migrations.CreateModel(
            name="BaremeAccessoire",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("IdCompagnie", models.IntegerField(db_column="idcompagnie")),
                ("Libelle", models.CharField(db_column="libelle", max_length=120)),
                ("Source", models.CharField(blank=True, db_column="source", default="", max_length=250)),
                ("DateEffet", models.DateField(blank=True, db_column="dateeffet", null=True)),
                ("Actif", models.BooleanField(db_column="actif", default=True)),
                ("OffresExclues", models.CharField(blank=True, db_column="offresexclues", default="", max_length=250)),
                ("DateModification", models.DateTimeField(auto_now=True, db_column="datemodification")),
                ("ModifiePar", models.CharField(blank=True, db_column="modifiepar", default="", max_length=150)),
            ],
            options={"verbose_name": "Barème d'accessoires", "verbose_name_plural": "Barèmes d'accessoires",
                     "db_table": "lephare_accessoire_bareme", "ordering": ["IdCompagnie", "-DateEffet", "id"]},
        ),
        migrations.AddConstraint(
            model_name="baremeaccessoire",
            constraint=models.UniqueConstraint(fields=("IdCompagnie", "DateEffet"), name="lephare_accessoire_bareme_unique"),
        ),
        migrations.CreateModel(
            name="RegleAccessoire",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("Cas", models.CharField(db_column="cas", max_length=30, choices=[
                    ("AUTO_MONO", "Automobile, un véhicule"),
                    ("AUTO_FLOTTE", "Automobile, flotte"),
                    ("RISQUES_DIVERS", "Risques divers et cautions"),
                    ("TRANSPORT_AERIEN", "Transport, facultés aériennes"),
                    ("TRANSPORT_MARITIME", "Transport, facultés maritimes"),
                    ("TRANSPORT_TERRESTRE", "Transport, facultés terrestres"),
                    ("TRANSPORT_CORPS_RC", "Transport, corps et responsabilité civile"),
                    ("AVENANT_CHI", "Avenant, changement d'immatriculation"),
                    ("AVENANT_CHN", "Avenant, changement de nom"),
                    ("AVENANT_ANA", "Avenant, annulation d'attestation"),
                    ("AVENANT_INC", "Avenant, incorporation de véhicule"),
                    ("AVENANT_RES", "Avenant, résiliation"),
                ])),
                ("DureeMin", models.SmallIntegerField(blank=True, db_column="dureemin", null=True)),
                ("DureeMax", models.SmallIntegerField(blank=True, db_column="dureemax", null=True)),
                ("PrimeMax", models.DecimalField(blank=True, db_column="primemax", decimal_places=2, max_digits=15, null=True)),
                ("Montant", models.DecimalField(db_column="montant", decimal_places=2, default=0, max_digits=15)),
                ("Taux", models.DecimalField(db_column="taux", decimal_places=4, default=0, max_digits=8)),
                ("MontantUnite", models.DecimalField(db_column="montantunite", decimal_places=2, default=0, max_digits=15)),
                ("UnitesComprises", models.SmallIntegerField(db_column="unitescomprises", default=0)),
                ("Minimum", models.DecimalField(db_column="minimum", decimal_places=2, default=0, max_digits=15)),
                ("Bareme", models.ForeignKey(db_column="idbareme", on_delete=django.db.models.deletion.CASCADE,
                                             related_name="regles", to="configuration_api.baremeaccessoire")),
            ],
            options={"verbose_name": "Règle d'accessoires", "verbose_name_plural": "Règles d'accessoires",
                     "db_table": "lephare_accessoire_regle", "ordering": ["Bareme", "Cas", "DureeMax", "PrimeMax", "id"]},
        ),
        migrations.RunPython(creer, migrations.RunPython.noop),
    ]
