# Courriers de renouvellement (modèles OREOLE reçus le 2026-12-01 : « COURRIER DE RENOUVELLEMENT 2027 (1) » pour Oreole Santé,
# « COURRIER DE RENOUVELLEMENT_MINENE » et « COURRIER DE RENOUVELLEMENT 2027_oreole_plus_divers ») :
# - Oreole Santé : textes revus sur le nouveau modèle (consommations arrêtées 1 mois avant le courrier, fermeture le jour de
#   l'échéance à 17:45, « par la Tutelle », « Yvette DA », passages en gras du modèle) et objet réglable. Un texte déjà
#   modifié dans l'administration est gardé tel quel ;
# - MINENE : mêmes textes, objet « RENOUVELLEMENT ASSURANCES MINENE » (Réglages Santé MINENE, onglet « Courrier de renouvellement ») ;
# - plusieurs contrats d'un même client (fiche client) : Administration > Le cabinet, onglet « Documents imprimés ».
# Valeurs d'origine : production/courrier_renouvellement.TEXTES, imprimées tant que la migration n'est pas appliquée.
# Retour : python manage.py migrate configuration_api 0114 (textes Oreole de 0114 rétablis s'ils n'ont pas été modifiés depuis).
#
# Appliquée en local le 2026-12-01 : ne plus la modifier. Réglages ajoutés ensuite (mois de dépenses, avis d'échéance) et
# libellés à jour : production/courrier_renouvellement.py, page Administration > Courriers de renouvellement, qui crée un
# réglage absent à son premier enregistrement (configuration_api/parametrage_courriers.py).

import importlib

from django.db import migrations

CIMA = ("Conformément aux dispositions de **l'article 13 nouveau du Code des Assurances - Code CIMA**, la prise d'effet du contrat "
        "d'assurance est subordonnée au paiement de la prime par le souscripteur. Cette disposition vient d'être rappelée avec plus de "
        "fermeté le 13 novembre 2026 par la Tutelle.")
FERMETURE = ("**Nous voudrions attirer votre attention sur le fait que le {echeance}, sera un {jour_echeance}. Par conséquent, nos locaux "
             "seront fermés à compter du {jour_echeance} {echeance} à 17:45 et ouvriront le {reouverture} à 7:45.**")
REGLEMENT = ("Nous vous prions de prendre toutes les dispositions, pour le règlement de la prime **avant le {echeance} afin de ne pas "
             "rester sans assurances%s pendant le très long week-end des fêtes de cette fin d'année {annee_echeance}.**")
CONCLUSION = ("Nous vous souhaitons bonne réception de la présente et profitons de cette correspondance pour vous réaffirmer notre "
              "engagement à toujours vous servir.")
POLITESSE = "Veuillez agréer, {appellation}, nos distinguées salutations."
SIGNATAIRE = "LE DIRECTEUR GENERAL\nYvette DA"
SANTE = {
    "introduction": ("Nous vous transmettons par la présente le point des assurés, des dépenses sur {mois_consommations} mois et la "
                     "prime de renouvellement au {renouvellement}."),
    "corps": (CIMA + "\nAfin de permettre que votre contrat qui arrive à échéance au {echeance}, soit renouvelé au **{renouvellement}**, "
              "vous trouverez en annexe de la présente la facture de prime d'Assurance **OREOLE SANTE {annee}.**"),
    "fin_annee": FERMETURE + "\n" + REGLEMENT % " santé",
    "conclusion": CONCLUSION, "politesse": POLITESSE,
    "pieces": "Facture de renouvellement {annee}\nEtat détaillé des consommations au {date_consommations}",
    "signataire": SIGNATAIRE, "delai_consommations": "1",
}
DIVERS = {
    "objet": "RENOUVELLEMENT ASSURANCES {annee}",
    "introduction": ("Nous vous transmettons par la présente les avis d'échéances de vos différents contrats de renouvellement au "
                     "{renouvellement}."),
    "corps": (CIMA + "\nAfin de permettre à tous vos contrats qui arrivent à échéance au {echeance}, d'être renouvelés au "
              "**{renouvellement}**, vous trouverez en annexe de la présente les différentes factures de renouvellements **{annee}.**"),
    "fin_annee": FERMETURE + "\n" + REGLEMENT % "",
    "conclusion": CONCLUSION, "politesse": POLITESSE,
    "pieces": "Factures de renouvellement {annee}\nAvis d'échéance",
    "signataire": SIGNATAIRE,
}
GRAS = " ; **texte** imprimé en gras"
# suffixe : (libellé, aide, type, ordre)
CHAMPS = {
    "objet": ("Objet", "Imprimé en gras après « OBJET : ».", "texte", 0),
    "introduction": ("Introduction", "Premier paragraphe, après l'appellation. Une ligne par paragraphe" + GRAS + ".", "texte_long", 1),
    "corps": ("Corps du courrier", "Paragraphes qui suivent l'introduction. Une ligne par paragraphe" + GRAS + ".", "texte_long", 2),
    "fin_annee": ("Fin d'année", "Imprimé seulement pour un renouvellement au 1er janvier. Une ligne par paragraphe" + GRAS + ".", "texte_long", 3),
    "conclusion": ("Conclusion", "Paragraphe avant la formule de politesse" + GRAS + ".", "texte_long", 4),
    "politesse": ("Formule de politesse", "", "texte", 5),
    "pieces": ("Pièces jointes", "Une pièce par ligne.", "texte_long", 6),
    "signataire": ("Signataire", "Première ligne au-dessus de la signature et du cachet du cabinet, dernière ligne en dessous.", "texte_long", 7),
    "delai_consommations": ("Arrêté des consommations",
                            "Mois entre la fin des consommations et le courrier : 1 pour un courrier de novembre arrêté au 31 octobre.",
                            "entier", 8),
}
# (préfixe, groupe, textes, ordre de départ)
COURRIERS = [
    ("sante.minene.courrier_", "minene_courrier", {"objet": "RENOUVELLEMENT ASSURANCES MINENE {annee}", **SANTE}, 1),
    ("courrier.renouvellement_", "courrier_renouvellement", DIVERS, 1),
]
ORIGINE_0114 = importlib.import_module("configuration_api.migrations.0114_oreole_courrier_renouvellement")


def _ligne(suffixe, valeur, groupe, ordre):
    libelle, aide, type_, rang = CHAMPS[suffixe]
    entier = type_ == "entier"
    return {
        "Groupe": groupe, "Libelle": libelle, "Aide": aide, "Type": type_, "Valeur": valeur, "ValeurOrigine": valeur,
        "Unite": "mois" if entier else "", "Minimum": 0 if entier else None, "Maximum": 12 if entier else None, "Ordre": ordre + rang,
    }


def creer(apps, schema_editor):
    modele = apps.get_model("configuration_api", "ParametreGeneral")
    # Oreole Santé : nouveau modèle ; un texte modifié dans l'administration (valeur différente de l'origine) n'est pas touché
    for suffixe, valeur in {"objet": "RENOUVELLEMENT ASSURANCES {annee}", **SANTE}.items():
        ligne = _ligne(suffixe, valeur, "oreole_sante", 29)
        parametre, cree = modele.objects.get_or_create(Cle="oreole.courrier_" + suffixe, defaults=ligne)
        if cree:
            continue
        parametre.Libelle, parametre.Aide, parametre.Ordre = ligne["Libelle"], ligne["Aide"], ligne["Ordre"]
        if parametre.Valeur == parametre.ValeurOrigine:
            parametre.Valeur = valeur
        parametre.ValeurOrigine = valeur
        parametre.save()
    for prefixe, groupe, textes, ordre in COURRIERS:
        for suffixe, valeur in textes.items():
            modele.objects.get_or_create(Cle=prefixe + suffixe, defaults=_ligne(suffixe, valeur, groupe, ordre))


def retirer(apps, schema_editor):
    modele = apps.get_model("configuration_api", "ParametreGeneral")
    cles = [prefixe + suffixe for prefixe, _groupe, textes, _ordre in COURRIERS for suffixe in textes]
    modele.objects.filter(Cle__in=cles + ["oreole.courrier_objet"]).delete()
    for cle, libelle, aide, _type, valeur, _minimum, _maximum, ordre in ORIGINE_0114.COURRIER:
        parametre = modele.objects.filter(Cle=cle).first()
        if not parametre:
            continue
        if parametre.Valeur == parametre.ValeurOrigine:
            parametre.Valeur = valeur
        parametre.Libelle, parametre.Aide, parametre.ValeurOrigine, parametre.Ordre = libelle, aide, valeur, ordre
        parametre.save()


class Migration(migrations.Migration):

    dependencies = [
        ("configuration_api", "0114_oreole_courrier_renouvellement"),
    ]

    operations = [
        migrations.RunPython(creer, retirer),
    ]
