# Consommations MINENE Santé : assurés du gestionnaire vérifiés à la main (demande du 2026-12-14 : « permettre une vérification manuelle avant
# validation de l'importation »). Une ligne par matricule du gestionnaire : la personne désignée d'un contrat (PERSONNE) ou l'absence
# confirmée au contrat (ABSENTE), retenue pour les imports suivants et pour la statistique (sante/consommations_identification.py).
# idaffilie change à chaque avenant ou renouvellement : police, nom et date de naissance retrouvent alors la même personne.
# Table nouvelle, aucune donnée existante touchée. Retour : python manage.py migrate production 0255

from django.db import migrations

CREATION = """
CREATE TABLE IF NOT EXISTS public.lephare_sante_rattachement (
    matricule_beneficiaire bigint PRIMARY KEY,
    matricule_assure bigint,
    nom_releve varchar(200) NOT NULL DEFAULT '',
    decision varchar(10) NOT NULL CHECK (decision IN ('PERSONNE', 'ABSENTE')),
    idaffilie integer,
    police varchar(50),
    nom varchar(250),
    date_naissance date,
    idoperateur integer,
    operateur varchar(150) NOT NULL DEFAULT '',
    datemaj timestamptz NOT NULL DEFAULT now(),
    CHECK (decision = 'ABSENTE' OR idaffilie IS NOT NULL)
);
COMMENT ON TABLE public.lephare_sante_rattachement IS 'Assurés des relevés MINENE rattachés à la main à une personne des contrats (ou absents du contrat)';
"""
RETRAIT = """
DROP TABLE IF EXISTS public.lephare_sante_rattachement;
"""


class Migration(migrations.Migration):

    dependencies = [
        ("production", "0255_rafas_montants_entites"),
    ]

    operations = [
        migrations.RunSQL(CREATION, RETRAIT),
    ]
