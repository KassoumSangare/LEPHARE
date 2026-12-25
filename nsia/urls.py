from django.urls import path

from . import views

# Sous /api/nsia/ (uranus/urls.py) ; droits : autorisations/garde.py (nsia.view, nsia.manage, devis.* pour nsia/auto/)
urlpatterns = [
    path("etat/", views.etat_passerelle, name="nsia_etat"),
    path("etat/tester/", views.tester_connexion, name="nsia_tester"),
    path("reglage/", views.reglage, name="nsia_reglage"),
    path("referentiels/", views.liste_referentiels, name="nsia_referentiels"),
    path("referentiels/actualiser/", views.actualiser_referentiels, name="nsia_referentiels_actualiser"),
    path("referentiels/offres/", views.offres_categorie, name="nsia_offres"),
    path("correspondances/", views.synthese_correspondances, name="nsia_correspondances"),
    path("correspondances/<str:liste>/", views.correspondances_liste, name="nsia_correspondances_liste"),
    path("correspondances/<str:liste>/options/", views.options_correspondance, name="nsia_correspondances_options"),
    path("correspondances/<str:liste>/proposer/", views.proposer_correspondances, name="nsia_correspondances_proposer"),
    path("echanges/", views.journal_echanges, name="nsia_echanges"),
    path("echanges/<int:pk>/", views.detail_echange, name="nsia_echange"),
    # Cotation Auto par NSIA (écran du devis Auto) : droits des devis
    path("auto/preparation/", views.auto_preparation, name="nsia_auto_preparation"),
    path("auto/cotation/", views.auto_cotation, name="nsia_auto_cotation"),
    path("auto/cotation/<int:pk>/rattacher/", views.auto_rattacher, name="nsia_auto_rattacher"),
    # Devis Voyage par NSIA (écran du devis Voyage) : droits des devis
    path("voyage/preparation/", views.voyage_preparation, name="nsia_voyage_preparation"),
    path("voyage/cotation/", views.voyage_cotation, name="nsia_voyage_cotation"),
    path("voyage/cotation/<int:pk>/produit/", views.voyage_produit, name="nsia_voyage_produit"),
    path("voyage/cotation/<int:pk>/rattacher/", views.voyage_rattacher, name="nsia_voyage_rattacher"),
    # Émission des polices NSIA : état et saisie à la confirmation (devis), émission après coup (contrat)
    path("emission/<int:iddevis>/", views.emission_etat, name="nsia_emission_etat"),
    path("emission/<int:iddevis>/saisie/", views.emission_saisie, name="nsia_emission_saisie"),
    path("emission/<int:iddevis>/emettre/", views.emission_emettre, name="nsia_emission_emettre"),
]
