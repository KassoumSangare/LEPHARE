# LE PHARE en production

`npm run dev` et `python manage.py runserver` sont des serveurs de **développement** : l'interface est envoyée module par
module et recompilée à la demande (des centaines de fichiers par page, dont des écrans de 100 à 270 Ko), et l'API traite
les postes sans serveur de production. C'est la première cause de lenteur en production.

## Démarrage

Double-cliquer sur `demarrer_production.bat` à la racine du projet, ou lancer à la main :

```bat
:: 1. API (une fois : pip install waitress)
python serveur_production.py

:: 2. Interface compilée (dans frontend\)
npm run build
npm run preview
```

L'adresse ne change pas : http://<serveur>:3000. L'interface renvoie toujours `/api` vers l'API sur 127.0.0.1:8001
(port 8000 laissé à un autre projet depuis le 2026-11-30 ; autre port possible par la variable `LEPHARE_PORT`, à
définir pour l'API et pour vite).

Après chaque mise à jour du code de l'interface, relancer `npm run build` (le `.bat` le fait) : `vite preview` sert
le dossier `frontend\dist` compilé, il ne voit pas les fichiers modifiés tant qu'on ne recompile pas.

Quand `frontend\package.json` change, lancer `npm install` avant `npm run build`. Depuis le 2026-12-09, `npm run build`
copie aussi dans `frontend\public\ocr` (dossier non suivi par git) les fichiers de lecture des pièces Automobile (carte
grise, visite technique, preuve de paiement : tesseract.js et pdf.js, `frontend\scripts\copier-ocr.mjs`) ; ils sont
servis par l'application elle-même, sans accès à Internet, et les pièces sont lues sur le poste de l'utilisateur.

## Réglages à vérifier dans `.env`

- `DEBUG=0` : en DEBUG, Django garde chaque requête SQL en mémoire et ralentit au fil de la journée ; il affiche aussi
  des pages d'erreur détaillées.
- `DJANGO_ALLOWED_HOSTS` doit contenir au moins `127.0.0.1 localhost` (avec DEBUG=0, Django refuse les autres hôtes).
- `DB_CONN_MAX_AGE` : laisser 60 (connexions PostgreSQL réutilisées).
- Passerelle NSIA : les accès (environnement, adresse, identifiant, mot de passe, code intermédiaire, passerelle ouverte,
  écritures permises) se saisissent dans Gestion des Devis > Connexion NSIA ou Administration > Passerelle NSIA > État
  > Accès à NSIA (droit « Régler la passerelle NSIA ») ; le mot de passe y est chiffré et n'est jamais réaffiché. Tant que rien n'y a été enregistré, les
  variables `NSIA_ACTIF`, `NSIA_ENVIRONNEMENT`, `NSIA_URL`, `NSIA_IDENTIFIANT`, `NSIA_MOT_DE_PASSE`, `NSIA_ECRITURES` et
  `NSIA_INTERMEDIAIRE` de `.env` s'appliquent (`nsia/config.py`). Les écritures (cotations, émissions, encaissements,
  sinistres) restent fermées tant qu'elles ne sont pas permises. Le serveur doit pouvoir joindre NSIA en HTTPS.
  Seules les adresses HTTPS des domaines de `NSIA_DOMAINES` (par défaut `nsiaholdingassurances.com` et ses
  sous-domaines, plusieurs domaines séparés par des virgules) sont acceptées ; aucune redirection n'est suivie et le
  mot de passe enregistré est à ressaisir dès que l'adresse ou l'identifiant change. Seules les routes NSIA de
  `ROUTES_PERMISES` (`nsia/passerelle.py`) partent, avec leur nature (lecture ou écriture) ; toute autre est refusée
  sans être envoyée.
- Émission des polices chez NSIA (contrat Auto mono ou flotte, souscription Voyage) : fermée tant que
  `NSIA_EMISSIONS=1` n'est pas posé dans `.env` du serveur, en plus des écritures permises. Ce réglage ne se change pas
  depuis l'écran. Fermée, la confirmation d'un devis coté par NSIA crée le contrat OREOLE et laisse la police NSIA
  « Non émise » ; NSIA injoignable à la confirmation, elle reste « À émettre » et s'émet ensuite depuis la fiche du
  contrat (bouton « Émettre chez NSIA »).
- Parcours servis par NSIA (compagnie NSIA, affaire nouvelle) : Auto mono et flotte (offre NSIA par véhicule, prix
  imposé véhicule par véhicule), Voyage (devis Cover-Edge, produit NSIA au choix, prix imposé au devis). Panne, prix
  illisible, flotte mêlant Pool TPV ou deux produits NSIA : barème ou grille OREOLE, signalé à l'écran. Pool TPV n'est
  pas encore relié à NSIA.

## Options de l'API

```bat
python serveur_production.py --fils 24     :: plus de postes en même temps (une connexion PostgreSQL par fil)
python serveur_production.py --port 8001
```

## Retour à l'ancien mode

`python manage.py runserver` et `npm run dev` fonctionnent toujours, pour le développement.
