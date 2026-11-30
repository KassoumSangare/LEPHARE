# Oreole Santé : clauses des conditions particulières (convention) réglables dans Administration > Réglages Oreole Santé, onglet
# « Conditions particulières » (demande du 2026-11-30 : « OREOLE SANTÉ : convention à paramétrer »). Valeurs d'origine : les textes
# imprimés jusqu'ici (sante/oreole.py, TEXTE_CP_*), qui restent imprimés tant que la migration n'est pas appliquée.
# Retour : python manage.py migrate configuration_api 0112

from django.db import migrations

COUVERTURE = ("Chaque cotisation couvre l'assuré principal, son conjoint et quatre enfants. La cotisation est forfaitaire : "
              "elle n'est ni proratisée ni remboursée en cours de contrat.")
RESERVE = ("Offre susceptible de modifications en fonction de certains antécédents médicaux et de l'existence de pathologies "
           "chroniques, celles-ci pouvant avoir un impact sur la sinistralité.")
ANNEXES = "Réseau de soins et réseau de pharmacies en annexe. La liste des adhérents est jointe aux présentes."

# (clé, libellé, aide, valeur, ordre)
CLAUSES = [
    ("oreole.cp_couverture", "Couverture et cotisation", "Paragraphe imprimé sous le contenu du package. Une ligne par paragraphe.", COUVERTURE, 22),
    ("oreole.cp_reserve", "Réserve sur l'offre", "Paragraphe imprimé après la couverture. Une ligne par paragraphe ; vide : rien n'est imprimé.", RESERVE, 23),
    ("oreole.cp_annexes", "Annexes", "Paragraphe imprimé avant la date et les signatures. Une ligne par paragraphe ; vide : rien n'est imprimé.", ANNEXES, 24),
]


def creer(apps, schema_editor):
    modele = apps.get_model("configuration_api", "ParametreGeneral")
    for cle, libelle, aide, valeur, ordre in CLAUSES:
        modele.objects.get_or_create(Cle=cle, defaults={
            "Groupe": "oreole_sante", "Libelle": libelle, "Aide": aide, "Type": "texte_long",
            "Valeur": valeur, "ValeurOrigine": valeur, "Unite": "", "Ordre": ordre,
        })


def retirer(apps, schema_editor):
    apps.get_model("configuration_api", "ParametreGeneral").objects.filter(Cle__in=[c[0] for c in CLAUSES]).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("configuration_api", "0112_signature_cabinet"),
    ]

    operations = [
        migrations.RunPython(creer, retirer),
    ]
