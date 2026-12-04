# Oreole Santé : surprimes d'âge de la convention d'assurances OREOLE « TYM MEDICAL 2026 » (décision de l'utilisateur du
# 2026-12-04 : « on conserve de 60 à 65 ans : 25 % ; de 66 à 70 ans : 50 % pour Oreole Santé »). Jusqu'ici, les réglages
# reprenaient la règle MINENE (30 % de 60 à 64 ans, 50 % de 65 à 69 ans). Réglages d'Administration > Oreole Santé, toujours
# modifiables ; valeur d'origine alignée. MINENE inchangé (sante.minene.*). Contrats émis inchangés : la règle vaut pour les
# devis tarifés ensuite (affaires nouvelles, renouvellements, devis enregistrés de nouveau).
# Retour : python manage.py migrate production 0241 (anciennes valeurs).

from django.db import migrations

CONVENTION = (("oreole.surprime_age_1_debut", "60"), ("oreole.surprime_age_1_taux", "25"), ("oreole.surprime_age_2_debut", "66"),
              ("oreole.surprime_age_2_taux", "50"), ("oreole.age_max_adulte", "70"))
AVANT = (("oreole.surprime_age_1_debut", "60"), ("oreole.surprime_age_1_taux", "30"), ("oreole.surprime_age_2_debut", "65"),
         ("oreole.surprime_age_2_taux", "50"), ("oreole.age_max_adulte", "69"))


def _sql(valeurs):
    lignes = ", ".join(f"('{cle}', '{valeur}')" for cle, valeur in valeurs)
    return f"""
UPDATE public.lephare_parametre AS p
SET valeur = v.valeur, valeurorigine = v.valeur, datemodification = now()
FROM (VALUES {lignes}) AS v(cle, valeur)
WHERE p.cle = v.cle;
"""


class Migration(migrations.Migration):

    dependencies = [
        ("production", "0241_minene_imposition_colonnes"),
    ]

    operations = [
        migrations.RunSQL(_sql(CONVENTION), _sql(AVANT)),
    ]
