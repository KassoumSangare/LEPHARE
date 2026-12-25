"""
Tables de la passerelle NSIA (migration nsia 0001) :
- lephare_nsia_echange : journal de chaque appel fait à NSIA, en ajout seul (jamais modifié ni supprimé par l'application) ;
- lephare_nsia_referentiel : dernière lecture des référentiels NSIA (produits, catégories, offres, formulaires) ;
- lephare_nsia_correspondance : code NSIA retenu pour une valeur des listes OREOLE (marque, genre, ville, profession…) ;
- lephare_nsia_reglage (migration nsia 0002) : accès à NSIA saisis à l'écran, une seule ligne, mot de passe chiffré.
- lephare_nsia_cotation (migration nsia 0003) : cotation Auto obtenue de NSIA (devis NSIA, primes, choix), rattachée au devis OREOLE.
"""

from django.db import models


class EchangeNsia(models.Model):
    SUCCES = "succes"
    REFUS = "refus"  # NSIA a répondu et refusé (données invalides, règle métier)
    INDISPONIBLE = "indisponible"  # pas de réponse exploitable : réseau, délai dépassé, erreur serveur
    ACCES = "acces"  # accès refusés (identifiants, adresse IP)
    BLOQUE = "bloque"  # appel non envoyé : passerelle fermée ou écritures non permises
    RESULTATS = [(SUCCES, "Réussi"), (REFUS, "Refusé par NSIA"), (INDISPONIBLE, "NSIA indisponible"),
                 (ACCES, "Accès refusé"), (BLOQUE, "Non envoyé")]

    date = models.DateTimeField(auto_now_add=True, db_column="date_echange", db_index=True)
    environnement = models.CharField(max_length=12, db_column="environnement")
    operation = models.CharField(max_length=60, db_column="operation")
    methode = models.CharField(max_length=8, db_column="methode")
    route = models.CharField(max_length=300, db_column="route")
    ecriture = models.BooleanField(default=False, db_column="ecriture")
    resultat = models.CharField(max_length=16, choices=RESULTATS, db_column="resultat", db_index=True)
    statut_http = models.IntegerField(null=True, blank=True, db_column="statut_http")
    code_nsia = models.CharField(max_length=60, blank=True, default="", db_column="code_nsia")
    message = models.TextField(blank=True, default="", db_column="message")
    reference = models.CharField(max_length=80, blank=True, default="", db_column="reference")  # requestId envoyé
    requete_nsia = models.CharField(max_length=80, blank=True, default="", db_column="requete_nsia")  # requestId reçu
    trace = models.CharField(max_length=80, blank=True, default="", db_column="trace")  # en-tête X-Trace-Id
    duree_ms = models.IntegerField(null=True, blank=True, db_column="duree_ms")
    envoi = models.JSONField(null=True, blank=True, db_column="envoi")
    reponse = models.JSONField(null=True, blank=True, db_column="reponse")
    objet = models.CharField(max_length=40, blank=True, default="", db_column="objet")
    idobjet = models.IntegerField(null=True, blank=True, db_column="idobjet")
    idoperateur = models.IntegerField(null=True, blank=True, db_column="idoperateur")
    operateur = models.CharField(max_length=150, blank=True, default="", db_column="operateur")

    class Meta:
        db_table = "lephare_nsia_echange"
        verbose_name = "Échange avec NSIA"
        verbose_name_plural = "Échanges avec NSIA"
        ordering = ["-id"]
        indexes = [models.Index(fields=["objet", "idobjet"], name="nsia_echange_objet")]


class ReferentielNsia(models.Model):
    # produits, categories, offres, formulaire ; liste = options d'un champ réunies sur toutes les catégories d'un produit
    nature = models.CharField(max_length=20, db_column="nature")
    environnement = models.CharField(max_length=12, db_column="environnement")
    produit = models.CharField(max_length=20, blank=True, default="", db_column="produit")
    categorie = models.CharField(max_length=10, blank=True, default="", db_column="categorie")
    type_client = models.CharField(max_length=20, blank=True, default="", db_column="type_client")
    mode = models.CharField(max_length=10, blank=True, default="", db_column="mode")  # cotation ou contrat (formulaire)
    nom = models.CharField(max_length=60, blank=True, default="", db_column="nom")  # champ de la liste (client.ville…)
    donnees = models.JSONField(db_column="donnees")
    nombre = models.IntegerField(default=0, db_column="nombre")
    empreinte = models.CharField(max_length=64, db_column="empreinte")
    date_lecture = models.DateTimeField(db_column="date_lecture")
    date_changement = models.DateTimeField(db_column="date_changement")
    idechange = models.BigIntegerField(null=True, blank=True, db_column="idechange")

    class Meta:
        db_table = "lephare_nsia_referentiel"
        verbose_name = "Référentiel NSIA"
        verbose_name_plural = "Référentiels NSIA"
        ordering = ["nature", "produit", "categorie", "type_client", "mode", "nom"]
        constraints = [
            models.UniqueConstraint(fields=["environnement", "nature", "produit", "categorie", "type_client", "mode", "nom"],
                                    name="nsia_referentiel_unique"),
        ]


class CorrespondanceNsia(models.Model):
    AUTO = "auto"
    MANUEL = "manuel"

    liste = models.CharField(max_length=20, db_column="liste")
    valeur_oreole = models.CharField(max_length=40, db_column="valeur_oreole")
    libelle_oreole = models.CharField(max_length=200, blank=True, default="", db_column="libelle_oreole")
    code_nsia = models.CharField(max_length=120, db_column="code_nsia")
    libelle_nsia = models.CharField(max_length=250, blank=True, default="", db_column="libelle_nsia")
    origine = models.CharField(max_length=10, default=MANUEL, db_column="origine")
    idoperateur = models.IntegerField(null=True, blank=True, db_column="idoperateur")
    operateur = models.CharField(max_length=150, blank=True, default="", db_column="operateur")
    date_maj = models.DateTimeField(auto_now=True, db_column="date_maj")

    class Meta:
        db_table = "lephare_nsia_correspondance"
        verbose_name = "Correspondance OREOLE - NSIA"
        verbose_name_plural = "Correspondances OREOLE - NSIA"
        ordering = ["liste", "libelle_oreole"]
        constraints = [models.UniqueConstraint(fields=["liste", "valeur_oreole"], name="nsia_correspondance_unique")]


class ReglageNsia(models.Model):
    """Accès à la passerelle saisis dans Administration > Passerelle NSIA ; tant que la ligne n'existe pas, .env s'applique."""

    environnement = models.CharField(max_length=12, default="recette", db_column="environnement")
    url = models.CharField(max_length=250, blank=True, default="", db_column="url")
    identifiant = models.CharField(max_length=150, blank=True, default="", db_column="identifiant")
    mot_de_passe_chiffre = models.TextField(blank=True, default="", db_column="mot_de_passe_chiffre")
    intermediaire = models.CharField(max_length=60, blank=True, default="", db_column="intermediaire")
    actif = models.BooleanField(default=False, db_column="actif")
    ecritures = models.BooleanField(default=False, db_column="ecritures")
    idoperateur = models.IntegerField(null=True, blank=True, db_column="idoperateur")
    operateur = models.CharField(max_length=150, blank=True, default="", db_column="operateur")
    date_maj = models.DateTimeField(auto_now=True, db_column="date_maj")

    class Meta:
        db_table = "lephare_nsia_reglage"
        verbose_name = "Accès à la passerelle NSIA"
        verbose_name_plural = "Accès à la passerelle NSIA"


class CotationNsia(models.Model):
    """Dernière cotation NSIA d'un devis Auto : le numéro de devis NSIA (police) est renvoyé à chaque recalcul, si bien
    que le devis NSIA reste unique et modifiable. Montants tels que NSIA les rend ; CEDEAO = écart entre la TTC et la
    somme des montants détaillés (carte brune, que NSIA ne nomme pas)."""

    environnement = models.CharField(max_length=12, db_column="environnement")
    police = models.CharField(max_length=40, db_column="police")
    avenant = models.CharField(max_length=50, blank=True, default="", db_column="avenant")
    client_nsia = models.CharField(max_length=40, blank=True, default="", db_column="client_nsia")
    identifiant_risque = models.CharField(max_length=60, blank=True, default="", db_column="identifiant_risque")
    produit = models.CharField(max_length=20, db_column="produit")
    categorie = models.CharField(max_length=10, db_column="categorie")
    offre = models.CharField(max_length=60, db_column="offre")
    libelle_offre = models.CharField(max_length=150, blank=True, default="", db_column="libelle_offre")
    garanties = models.JSONField(default=list, blank=True, db_column="garanties")  # garanties retenues par NSIA
    choix = models.JSONField(default=dict, blank=True, db_column="choix")  # options NSIA choisies, garanties cochées
    prime_nette = models.DecimalField(max_digits=14, decimal_places=2, default=0, db_column="prime_nette")
    accessoires_compagnie = models.DecimalField(max_digits=14, decimal_places=2, default=0, db_column="accessoires_compagnie")
    accessoires_courtier = models.DecimalField(max_digits=14, decimal_places=2, default=0, db_column="accessoires_courtier")
    taxes = models.DecimalField(max_digits=14, decimal_places=2, default=0, db_column="taxes")
    fga = models.DecimalField(max_digits=14, decimal_places=2, default=0, db_column="fga")
    cedeao = models.DecimalField(max_digits=14, decimal_places=2, default=0, db_column="cedeao")
    prime_ttc = models.DecimalField(max_digits=14, decimal_places=2, default=0, db_column="prime_ttc")
    date_effet = models.DateField(null=True, blank=True, db_column="date_effet")
    date_expiration = models.DateField(null=True, blank=True, db_column="date_expiration")
    messages = models.JSONField(default=list, blank=True, db_column="messages")
    iddevis = models.IntegerField(null=True, blank=True, db_column="iddevis", db_index=True)
    idechange = models.IntegerField(null=True, blank=True, db_column="idechange")
    idoperateur = models.IntegerField(null=True, blank=True, db_column="idoperateur")
    operateur = models.CharField(max_length=150, blank=True, default="", db_column="operateur")
    date_creation = models.DateTimeField(auto_now_add=True, db_column="date_creation")
    date_cotation = models.DateTimeField(auto_now=True, db_column="date_cotation")

    class Meta:
        db_table = "lephare_nsia_cotation"
        verbose_name = "Cotation NSIA"
        verbose_name_plural = "Cotations NSIA"
        ordering = ["-date_cotation"]
        constraints = [models.UniqueConstraint(fields=["environnement", "police"], name="nsia_cotation_unique")]
