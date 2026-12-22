import {
  Banknote, BarChart3, Building2, Compass, FileText, FolderOpen, HeartPulse, Settings, ShieldCheck, TrendingUp, TriangleAlert, Users,
} from 'lucide-react';
import { ADMIN_MENU } from '../../../components/layout/adminMenu';
import { avecAccesCorrections } from '../../../utils/corrections';
import { DROIT_COCKPIT, DROIT_TABLEAU, droitDeLaRoute, exigenceSatisfaite } from '../../../utils/droits';
import { moduleOuvert } from '../../../utils/parametrage';
import { normaliserTexte } from '../../../utils/financeUtils';

/* =========================================================================
   GUIDE D'UTILISATION PAR PROFIL (demande du 2026-12-15)
   Une partie = un droit « guide.* » (Administration > Rôles, groupe « Guides ») ; sans droit : toujours montrée.
   Une consigne porte le droit que le serveur exige pour l'action décrite (autorisations/garde.py) : elle ne s'affiche
   qu'aux profils qui peuvent la faire, le guide suit donc les droits sans être réécrit.
   Écrire une consigne :
   - droit : code, liste (un suffit) ou { tous: [...] } ; `administration: true` : réservée à qui ouvre cet espace ;
   - branche : module de saisie ; branche fermée dans Administration > Produits : consigne masquée ;
   - les boutons et les écrans sont cités entre « », avec leur libellé exact.
   ========================================================================= */

export const PARTIES_GUIDE = [
  {
    cle: 'demarrer',
    titre: 'Prise en main',
    icone: Compass,
    couleur: 'var(--primary-500)',
    consignes: [
      {
        cle: 'reperes',
        titre: 'Se repérer',
        etapes: [
          'Le menu de gauche montre les écrans de votre profil ; une ligne avec un nombre se déroule.',
          'Les trois traits, en haut à gauche, masquent ou affichent le menu.',
          'La cloche signale ce qui attend : devis à échéance, chèques à déposer.',
          'Le soleil ou la lune change le thème, clair ou sombre.',
        ],
      },
      {
        cle: 'espaces',
        titre: "Changer d'espace",
        administration: true,
        etapes: [
          '« Opérateur » ouvre la production : clients, devis, contrats, caisse.',
          '« Admin » ouvre la direction : états, reversements, réglages.',
        ],
      },
      {
        cle: 'compte',
        titre: 'Protéger son compte',
        etapes: [
          'La clé, à côté de votre nom, ouvre « Changer mon mot de passe » : 8 caractères au moins.',
          'Un mot de passe provisoire se remplace à la première connexion.',
          'Après 5 erreurs, le compte est bloqué 15 minutes.',
          'Quittez votre poste avec « Déconnexion ».',
        ],
        retenir: "Chaque action est enregistrée à votre nom : ne prêtez jamais votre compte.",
      },
      {
        cle: 'imprimer',
        titre: 'Imprimer ou enregistrer en PDF',
        etapes: [
          "Le document s'ouvre en aperçu sur l'écran.",
          '« Imprimer / PDF » lance l\'impression ou l\'enregistrement.',
          '« Fermer », ou la touche Échap, revient à votre travail.',
        ],
      },
      {
        cle: 'refus',
        titre: 'Action refusée ou motif demandé',
        etapes: [
          '« Action non autorisée » nomme le droit qui manque : demandez-le à l\'administrateur.',
          'Une opération sensible demande un motif : il est gardé au journal avec votre nom.',
        ],
      },
    ],
  },

  {
    cle: 'clients',
    droit: 'guide.clients',
    titre: 'Clients',
    icone: Users,
    couleur: 'var(--accent-cyan)',
    consignes: [
      {
        cle: 'client-consulter',
        titre: 'Retrouver un client',
        droit: 'clients.view',
        ecran: 'Clientèle',
        lien: '/user/clients',
        etapes: [
          'Tapez son nom, son matricule, son téléphone ou sa pièce dans la recherche.',
          'Une personne sans fiche, citée sur un contrat ou un devis, sort sous la liste : assuré, conjoint, enfant, conducteur, bénéficiaire.',
          '« Fiche » ouvre son dossier : coordonnées, contrats, devis en cours, primes émises.',
          '« Imprimer la fiche » en sort une copie.',
        ],
      },
      {
        cle: 'client-creer',
        titre: 'Créer un client',
        droit: 'clients.create',
        ecran: 'Clientèle',
        lien: '/user/clients',
        etapes: [
          'Cherchez-le d\'abord : il existe peut-être déjà.',
          '« Nouveau Client », puis « Personne physique » ou « Personne morale ».',
          'Personne physique : « Carte d\'identité », « Ajouter » la photo ou le PDF, recto et verso ; les champs lus se remplissent.',
          'Vérifiez et complétez « Identité », « Coordonnées », « Domaine d\'activité », « Banque & Fiscalité ».',
          '« Créer & Enregistrer le Client ».',
        ],
        retenir: 'La carte d\'identité est exigée pour une personne physique ; elle reste visible dans la fiche du client. Un client déjà enregistré est refusé, avec le motif : reprenez la fiche existante.',
      },
      {
        cle: 'client-modifier',
        titre: 'Modifier une fiche',
        droit: 'clients.update',
        ecran: 'Clientèle',
        lien: '/user/clients',
        etapes: [
          '« Modifier » sur la ligne du client.',
          'Corrigez les champs, puis enregistrez ; une carte d\'identité ajoutée ici remplit les champs vides et propose de remplacer les autres.',
        ],
      },
      {
        cle: 'client-releve',
        titre: 'Relevé de compte',
        droit: 'clients.view',
        ecran: 'Clientèle',
        lien: '/user/clients',
        etapes: [
          'Ouvrez la fiche du client, puis « Relevé de compte ».',
          'Choisissez la période, décochez les lignes qui ne doivent pas y figurer.',
          '« Imprimer le relevé ».',
        ],
      },
      {
        cle: 'client-courrier',
        titre: 'Courrier de renouvellement',
        droit: 'clients.view',
        ecran: 'Clientèle',
        lien: '/user/clients',
        etapes: [
          'Ouvrez la fiche du client, puis « Courrier de renouvellement ».',
          "Choisissez la date de renouvellement et les contrats, puis « Imprimer le courrier et l'avis d'échéance ».",
        ],
      },
      {
        cle: 'client-archiver',
        titre: 'Archiver un client',
        droit: 'clients.delete',
        ecran: 'Clientèle',
        lien: '/user/clients',
        etapes: [
          '« Archiver » sur la ligne, puis « Confirmer l\'Archivage ».',
          'Son historique reste conservé ; la fiche se retrouve dans « Archives ».',
        ],
      },
      {
        cle: 'client-fusion',
        titre: 'Statuer sur deux fiches en double',
        droit: avecAccesCorrections('clients.merge'),
        ecran: 'Fiches clients en double',
        lien: '/admin/corrections/clients',
        etapes: [
          '« Comparer » sur une paire, ou saisissez les deux numéros de fiche.',
          'Lisez les critères : vert identique, rouge différent.',
          'Doublon : vérifiez la fiche gardée, indiquez le motif, puis fusionnez.',
          'Deux clients différents : « Ce n\'est pas un doublon », avec le motif.',
        ],
        retenir: 'Une paire écartée n\'est plus proposée ; l\'onglet « Écartés » permet d\'annuler la décision.',
      },
    ],
  },

  {
    cle: 'commercial',
    droit: 'guide.commercial',
    titre: 'Suivi commercial',
    icone: TrendingUp,
    couleur: 'var(--accent-amber)',
    consignes: [
      {
        cle: 'crm-activite',
        titre: "Suivre l'activité",
        droit: 'crm.view',
        ecran: 'Suivi commercial',
        lien: '/user/crm',
        etapes: [
          '« Activité commerciale » : devis émis et transformés, relances, renouvellements.',
          '« Prospects » : les affaires en cours, étape par étape, en « Kanban » ou en « Liste ».',
        ],
      },
      {
        cle: 'crm-prospect',
        titre: 'Suivre un prospect',
        droit: 'crm.update',
        ecran: 'Suivi commercial',
        lien: '/user/crm',
        etapes: [
          '« Nouveau prospect » : contact, branche, prime estimée, prochaine relance.',
          '« Étape suivante » fait avancer l\'affaire.',
          '« Perdue » la clôt ; « Rouvrir » la remet en négociation.',
        ],
      },
      {
        cle: 'crm-devis',
        titre: "Passer du prospect au devis",
        droit: { tous: ['crm.view', 'devis.create'] },
        ecran: 'Suivi commercial',
        lien: '/user/crm',
        etapes: [
          '« Devis » sur la carte du prospect ouvre le formulaire de sa branche.',
          'Complétez le devis, puis enregistrez.',
        ],
      },
      {
        cle: 'crm-questionnaire',
        titre: 'Utiliser un questionnaire',
        droit: 'crm.update',
        ecran: 'Questionnaires prospects',
        lien: '/user/crm/questionnaires',
        etapes: [
          '« Télécharger » le questionnaire de la branche, puis envoyez-le au client.',
          'À son retour, « Déposer un questionnaire rempli » : ses réponses sont lues.',
          '« Établir le devis » reprend les réponses dans le formulaire.',
        ],
      },
    ],
  },

  {
    cle: 'devis',
    droit: 'guide.devis',
    titre: 'Devis',
    icone: FileText,
    couleur: 'var(--accent-indigo)',
    consignes: [
      {
        cle: 'devis-consulter',
        titre: 'Retrouver et imprimer un devis',
        droit: 'devis.view',
        ecran: 'Production',
        lien: '/user/quotes',
        etapes: [
          "Choisissez l'onglet de la branche, puis cherchez par numéro, assuré ou compagnie.",
          "« Consulter » ouvre la fiche : primes, garanties, risque, pièces.",
          '« Imprimer Facture Proforma » ou « Imprimer Conditions Particulières ».',
        ],
      },
      {
        cle: 'devis-modifier',
        titre: 'Modifier un devis',
        droit: 'devis.update',
        ecran: 'Production',
        lien: '/user/quotes',
        etapes: [
          '« Modifier » sur la ligne rouvre le formulaire de la branche.',
          'Changez ce qui doit l\'être, vérifiez les primes, puis enregistrez.',
        ],
        retenir: 'Un devis confirmé ne se modifie plus : passez par le contrat.',
      },
      {
        cle: 'devis-brouillon',
        titre: 'Reprendre une saisie interrompue',
        droit: 'devis.create',
        ecran: 'Production',
        lien: '/user/quotes',
        etapes: [
          '« Enregistrer le brouillon » garde la saisie en cours.',
          'Dans « Brouillons en cours », « Reprendre » la rouvre à la même étape.',
        ],
      },
      {
        cle: 'devis-primes',
        titre: 'Imposer les primes',
        droit: 'devis.primes',
        ecran: 'Production',
        lien: '/user/quotes',
        etapes: [
          'Ouvrez la fiche du devis, puis « Imposer les primes ».',
          'Saisissez les montants de la compagnie et le motif demandé.',
          'La mention « Primes imposées » apparaît sur le décompte.',
        ],
      },
      {
        cle: 'devis-confirmer',
        titre: 'Transformer un devis en contrat',
        droit: 'devis.validate',
        ecran: 'Production',
        lien: '/user/quotes',
        etapes: [
          'Vérifiez le client, les dates, les garanties et la prime.',
          '« Confirmer » sur la ligne, puis « Confirmer & Émettre Police ».',
          'Doublon possible signalé (même client, même branche, mêmes dates) : comparez, puis « Enregistrer quand même » ou « Revenir au devis ».',
          'La police et sa quittance sont créées : le contrat passe dans « Contrats ».',
        ],
        retenir: 'Un devis expiré garde ses dates : changez-les avant de confirmer pour une nouvelle période.',
      },
      {
        cle: 'devis-archiver',
        titre: 'Archiver un devis',
        droit: 'devis.cancel',
        ecran: 'Production',
        lien: '/user/quotes',
        etapes: [
          '« Archiver » sur la ligne du devis, puis confirmez.',
          'Il quitte le registre et se retrouve dans « Archives ».',
        ],
      },
      {
        cle: 'devis-supprimer',
        titre: 'Supprimer un devis',
        droit: 'devis.delete',
        ecran: 'Production',
        lien: '/user/quotes',
        etapes: [
          'Ouvrez la fiche du devis, puis « Supprimer ».',
          'Lisez ce qui sera effacé, indiquez le motif, puis confirmez.',
        ],
        retenir: 'La suppression est définitive. Dans le doute, archivez.',
      },
      {
        cle: 'devis-auto',
        titre: 'Devis Auto',
        droit: 'devis.create',
        branche: 'auto',
        ecran: 'Devis Auto',
        lien: '/user/quotes/auto',
        etapes: [
          '« Contrat » : compagnie, catégorie, « MONO-VÉHICULE » ou « FLOTTE », dates.',
          'NSIA : statut socioprofessionnel du conducteur habituel et sinistres de l\'année écoulée, pour la réduction, le malus ou le bonus de la flotte.',
          '« Véhicule » : caractéristiques, valeurs et pièces du véhicule.',
          'En flotte, « Ajouter le véhicule courant à la flotte » après chaque véhicule : les champs de la carte grise se vident pour le suivant.',
          '« Offre & décompte » : offre, garanties, primes calculées.',
          '« Client » : souscripteur, assuré, conducteur, puis « Enregistrer le Devis ».',
        ],
        retenir: 'Les offres VTC de NSIA se font pour un an, sur un véhicule de 2 ans au plus. Auto-écoles et location sans chauffeur ne comptent pas dans la réduction flotte.',
      },
      {
        cle: 'devis-flotte-excel',
        titre: 'Flotte depuis un fichier Excel',
        droit: { tous: ['devis.create', 'imports.excel'] },
        branche: 'auto',
        ecran: 'Devis Auto',
        lien: '/user/quotes/auto',
        etapes: [
          'Choisissez la compagnie, la catégorie et « FLOTTE ».',
          '« Importer un fichier Excel » : la liste des véhicules est lue et contrôlée.',
          'Corrigez les lignes signalées, vérifiez les primes, puis enregistrez.',
        ],
      },
      {
        cle: 'devis-auto-nsia',
        titre: 'Fichier des véhicules pour NSIA',
        droit: 'devis.view',
        branche: 'auto',
        ecran: 'Production',
        lien: '/user/quotes',
        etapes: [
          'Ouvrez la fiche du devis Auto.',
          '« Excel du véhicule pour NSIA », ou « Excel des véhicules pour NSIA » pour une flotte.',
          'Complétez les cellules restées vides avant l\'envoi.',
        ],
      },
      {
        cle: 'devis-mrh',
        titre: 'Devis MRH',
        droit: 'devis.create',
        branche: 'mrh',
        ecran: 'Devis MRH',
        lien: '/user/quotes/mrh',
        etapes: [
          '« Contrat » : compagnie et dates.',
          '« Habitations » : une ou plusieurs maisons, saisies ou importées d\'un fichier Excel.',
          '« Tarification » : prime nette de chaque maison, taxe et accessoire saisis à la main.',
          '« Souscripteur », puis « Récapitulatif » et « Enregistrer le devis ».',
        ],
      },
      {
        cle: 'devis-sante',
        titre: 'Devis Santé',
        droit: 'devis.create',
        branche: 'sante',
        ecran: 'Devis Santé',
        lien: '/user/quotes/sante',
        etapes: [
          '« Contrat » : type de contrat, compagnie, offre commerciale et dates.',
          '« Couvertures souscrites » : formules et collèges.',
          '« Souscripteur, assurés & primes » : le souscripteur signe et paie ; les assurés sont les adhérents et affiliés, saisis ou importés en Excel.',
          'Contrôlez les primes par famille, puis « Enregistrer le devis ».',
        ],
      },
      {
        cle: 'devis-oreole',
        titre: 'Oreole Santé',
        droit: 'devis.create',
        branche: 'sante',
        ecran: 'Devis Oreole Santé',
        lien: '/user/quotes/oreole-sante',
        etapes: [
          'Choisissez « Une famille », « Un groupe » ou « Renouveler par fichier ».',
          'Avancez : « Souscripteur », « Offre », « Famille » ou « Adhérents ».',
          '« Trois polices » : Santé, Individuelle Accidents et Assistance funéraire sortent ensemble.',
        ],
      },
      {
        cle: 'devis-ia',
        titre: 'Devis Individuelle Accidents',
        droit: 'devis.create',
        branche: 'ia',
        ecran: 'Devis IA',
        lien: '/user/quotes/ia',
        etapes: [
          '« Contrat » : compagnie, catégorie, offre et dates.',
          '« Souscripteur & assurés » : saisie, ou « Importer » une liste Excel pour un groupe.',
          '« Récapitulatif » : vérifiez les primes, puis « Enregistrer le devis ».',
        ],
      },
      {
        cle: 'devis-rc',
        titre: 'Devis Responsabilité civile',
        droit: 'devis.create',
        branche: 'rc',
        ecran: 'Devis RC',
        lien: '/user/quotes/rc',
        etapes: [
          '« Contrat et risque » : compagnie, activité, dates.',
          '« Garanties » : capitaux et franchises.',
          '« Prime et souscripteur », puis enregistrez.',
        ],
      },
      {
        cle: 'devis-mrp',
        titre: 'Devis Multirisque Professionnelle',
        droit: 'devis.create',
        branche: 'mrp',
        ecran: 'Devis MRP',
        lien: '/user/quotes/mrp',
        etapes: [
          '« Contrat et risque » : compagnie, activité, dates.',
          '« Garanties » : ajoutez ou retirez les garanties, avec leurs capitaux.',
          '« Prime et souscripteur », puis enregistrez.',
        ],
      },
      {
        cle: 'devis-dommages',
        titre: 'Devis Dommages',
        droit: 'devis.create',
        branche: 'tous-dommages',
        ecran: 'Devis Dommages',
        lien: '/user/quotes/tous-dommages',
        etapes: [
          'Choisissez la catégorie : Caution, Tous Risques Informatiques, Chantiers, Bris de Machines…',
          'Décrivez le risque, puis saisissez les garanties et les primes.',
          'Choisissez le souscripteur, puis enregistrez.',
        ],
      },
      {
        cle: 'devis-voyage',
        titre: 'Devis Voyage',
        droit: 'devis.create',
        branche: 'voyage',
        ecran: 'Devis Voyage',
        lien: '/user/quotes/voyage',
        etapes: [
          '« Assuré » : identité, passeport, nationalité.',
          '« Voyage » : destination et dates.',
          '« Offre & prime », puis « Récapitulatif » et enregistrement.',
          "L'attestation de voyage s'imprime depuis la fiche du devis.",
        ],
      },
      {
        cle: 'devis-transport',
        titre: 'Cotation Transport hors GUCE',
        droit: 'devis.create',
        branche: 'transport',
        ecran: 'Devis Transport',
        lien: '/user/quotes/transport',
        etapes: [
          '« Cotation hors GUCE », puis le type de police : voyage, annuelle ou abonnement.',
          'Avancez : « Police », « Marchandise », « Trajet », « Garanties et prime ».',
          'Dans « Garanties et prime » : le risque assuré et, par la route, le nombre de camions.',
          'Vérifiez le « Récapitulatif », puis enregistrez.',
        ],
      },
      {
        cle: 'devis-guce',
        titre: 'Importer un bordereau GUCE',
        droit: 'imports.guce',
        branche: 'transport',
        ecran: 'Import GUCE',
        lien: '/user/quotes/transport/guce',
        etapes: [
          'Choisissez le fichier et la période, puis « Analyser le bordereau ».',
          'Contrôlez les certificats et les lignes écartées.',
          "Validez l'import : le résumé donne le devis créé.",
        ],
      },
      {
        cle: 'devis-vie',
        titre: 'Devis Vie',
        droit: 'devis.create',
        branche: 'afa',
        ecran: 'Devis Vie',
        lien: '/user/quotes/afa',
        etapes: [
          '« Contrat » : offre commerciale (AFA, Retraite complémentaire, Temporaire décès) et dates.',
          '« Assurés » ou « Cotisations » : saisie, ou fichier Excel.',
          '« Vérification », puis enregistrez.',
        ],
      },
      {
        cle: 'devis-age',
        titre: "Admettre un assuré hors limite d'âge",
        droit: 'devis.derogation_age',
        branche: 'sante',
        ecran: 'Devis Santé',
        lien: '/user/quotes/sante',
        etapes: [
          'Votre profil admet, en saisie ou à l\'import, un assuré que la limite d\'âge refuserait.',
          'Le message « Admis par dérogation » nomme les personnes concernées : vérifiez-les.',
        ],
      },
    ],
  },

  {
    cle: 'contrats',
    droit: 'guide.contrats',
    titre: 'Contrats et avenants',
    icone: ShieldCheck,
    couleur: 'var(--accent-emerald)',
    consignes: [
      {
        cle: 'contrat-consulter',
        titre: 'Retrouver un contrat',
        droit: 'contrats.view',
        ecran: 'Contrats',
        lien: '/user/contracts',
        etapes: [
          'Cherchez par police, client, produit ou compagnie ; la recherche couvre tout l\'historique.',
          'Filtrez par branche et par statut : « En cours », « À renouveler », « Échu »…',
          '« Fiche » montre la prime, les règlements, les documents et l\'historique de la police.',
        ],
      },
      {
        cle: 'contrat-documents',
        titre: 'Imprimer les documents',
        droit: 'contrats.view',
        ecran: 'Contrats',
        lien: '/user/contracts',
        etapes: [
          'Ouvrez la fiche du contrat, rubrique « Documents ».',
          'Choisissez la pièce : conditions particulières, facture, quittance, attestation…',
          'En Auto, « Excel des véhicules pour NSIA » prépare le fichier de la compagnie.',
        ],
      },
      {
        cle: 'contrat-renouveler',
        titre: 'Renouveler une police',
        droit: 'contrats.avenant',
        ecran: 'Contrats',
        lien: '/user/contracts',
        etapes: [
          '« Renouveler » sur la ligne, ou « Renouveler la Police » sur la fiche.',
          'Vérifiez la compagnie et les dates, décochez ce qui n\'est pas reconduit.',
          '« Créer le devis de renouvellement », puis contrôlez-le et confirmez-le.',
        ],
        retenir: 'La police garde son numéro, sauf si la compagnie change.',
      },
      {
        cle: 'contrat-renouveler-ia',
        titre: "Renouveler une IA avec la liste du client",
        droit: { tous: ['contrats.avenant', 'imports.excel'] },
        branche: 'ia',
        ecran: 'Contrats',
        lien: '/user/contracts',
        etapes: [
          'Sur l\'écran de renouvellement, « Choisir le fichier » dans la liste Excel des assurés.',
          'Lisez la comparaison : reconduits, nouveaux, absents, à vérifier, en double.',
          'Corrigez les lignes signalées, puis créez le devis de renouvellement.',
        ],
      },
      {
        cle: 'contrat-incorporer',
        titre: 'Incorporer en cours de contrat',
        droit: 'contrats.avenant',
        ecran: 'Contrats',
        lien: '/user/contracts',
        etapes: [
          'Sur la fiche : « Incorporer un véhicule », « Incorporer une maison », « Incorporer une personne ».',
          'En Santé : « Incorporer ou retirer un membre ».',
          'Indiquez la date d\'incorporation ; l\'échéance de la police ne change pas.',
          'Flotte : plusieurs véhicules à des dates différentes ? Changez la date de chacun dans la liste ; à l\'enregistrement, chaque date a son devis d\'incorporation.',
          'Complétez le devis d\'incorporation, puis confirmez-le (un devis par date).',
        ],
      },
      {
        cle: 'contrat-retirer',
        titre: 'Retirer un véhicule, une maison ou une personne',
        droit: 'contrats.avenant',
        ecran: 'Contrats',
        lien: '/user/contracts',
        etapes: [
          'Sur la fiche, le bouton « Retirer… » de la branche.',
          'Saisissez la date, cochez les éléments à retirer et indiquez le motif.',
          'Lisez les montants, dont la ristourne, puis « Émettre l\'avenant ».',
        ],
        retenir: 'Avec ristourne, « Facture » s\'imprime sur la fiche de l\'avenant. La ristourne se règle ensuite à la caisse.',
      },
      {
        cle: 'contrat-immatriculation',
        titre: "Changer une immatriculation",
        droit: 'contrats.avenant',
        branche: 'auto',
        ecran: 'Contrats',
        lien: '/user/contracts',
        etapes: [
          "Sur la fiche, « Changer l'immatriculation ».",
          'Choisissez le véhicule, saisissez le nouveau numéro et le motif.',
          "« Émettre l'avenant » : la prime ne change pas.",
        ],
      },
      {
        cle: 'contrat-nom',
        titre: 'Changer le nom du souscripteur',
        droit: 'contrats.avenant',
        ecran: 'Contrats',
        lien: '/user/contracts',
        etapes: [
          'Sur la fiche, « Changer le nom » : Auto, MRH, RC, MRP et Dommages.',
          'Choisissez le nouveau souscripteur, la date et le motif.',
          "« Émettre l'avenant », puis imprimez-le.",
        ],
        retenir: 'Les pièces déjà émises gardent l\'ancien nom.',
      },
      {
        cle: 'contrat-attestation',
        titre: 'Annuler une attestation',
        droit: 'contrats.avenant',
        branche: 'auto',
        ecran: 'Contrats',
        lien: '/user/contracts',
        etapes: [
          'Sur la fiche, « Annuler une attestation ».',
          "Choisissez le véhicule, saisissez le n° de l'attestation et le motif.",
          "« Émettre l'avenant » : le véhicule reste assuré.",
        ],
      },
      {
        cle: 'contrat-resilier',
        titre: 'Résilier une police',
        droit: 'contrats.cancel',
        ecran: 'Contrats',
        lien: '/user/contracts',
        etapes: [
          'Sur la fiche, « Résilier ».',
          'Saisissez la date et le motif, puis lisez la ristourne calculée.',
          "« Émettre l'avenant », puis imprimez-le ; avec ristourne, « Facture » est en haut de sa fiche.",
        ],
        retenir: 'Une police résiliée ne se renouvelle plus. Déjà renouvelée : la résiliation porte sur la période ouverte, le renouvellement reste.',
      },
      {
        cle: 'contrat-registre',
        titre: 'Suivre les avenants',
        droit: 'contrats.view',
        ecran: 'Registre des avenants',
        lien: '/user/endorsements',
        etapes: [
          '« Émis » : tous les avenants, leur prime ou leur ristourne.',
          '« En préparation » : les devis d\'avenant à terminer.',
          '« Nouvel avenant » cherche la police et ouvre sa fiche.',
        ],
      },
      {
        cle: 'contrat-abonnement',
        titre: "Transport : police d'abonnement",
        droit: 'contrats.avenant',
        branche: 'transport',
        ecran: "Polices d'abonnement",
        lien: '/user/quotes/transport/abonnements',
        etapes: [
          '« Déclarer un voyage » : dates, trajet, valeur ; la prime se calcule.',
          'En fin de mois, la ressortie réunit les voyages et crée la facture du mois.',
        ],
      },
      {
        cle: 'contrat-pieces',
        titre: 'Ajouter une pièce à un contrat',
        droit: 'contrats.update',
        ecran: 'Contrats',
        lien: '/user/contracts',
        etapes: [
          'Sur la fiche, rubrique « Documents », ouvrez les pièces du contrat.',
          'Ajoutez le fichier ; en flotte, il se range sous son immatriculation.',
        ],
      },
      {
        cle: 'contrat-reprise',
        titre: 'Saisir une affaire antérieure',
        droit: 'contrats.reprise',
        ecran: 'Affaires antérieures',
        lien: '/user/reprises',
        etapes: [
          'Une affaire : ouvrez le devis de sa branche, saisissez-le, puis « Finaliser » avec la quittance d\'origine.',
          'Plusieurs affaires : « Modèle Excel », remplissez-le, puis « Analyser » et « Importer ».',
          'L\'analyse n\'enregistre rien : corrigez d\'abord les lignes refusées.',
        ],
      },
      {
        cle: 'contrat-corriger',
        titre: 'Corriger un contrat émis',
        droit: avecAccesCorrections('contrats.admin_update'),
        ecran: 'Corriger un contrat',
        lien: '/admin/contracts/edit',
        etapes: [
          'Cherchez le contrat, puis ouvrez-le.',
          'Corrigez les informations, les risques ou les garanties ; les primes se recalculent.',
          'Indiquez la justification, puis enregistrez.',
        ],
        retenir: 'La quittance suit la correction. Les valeurs avant et après restent au journal.',
      },
      {
        cle: 'contrat-supprimer',
        titre: 'Supprimer un contrat',
        droit: 'contrats.delete',
        ecran: 'Contrats',
        lien: '/user/contracts',
        etapes: [
          'Sur la fiche, « Supprimer ».',
          'Lisez ce qui sera effacé, indiquez le motif, puis confirmez.',
          'Le devis d\'origine revient en attente.',
        ],
        retenir: 'Impossible tant qu\'un encaissement est en cours : annulez-le d\'abord.',
      },
    ],
  },

  {
    cle: 'caisse',
    droit: 'guide.caisse',
    titre: 'Caisse',
    icone: Banknote,
    couleur: 'var(--accent-emerald)',
    consignes: [
      {
        cle: 'caisse-encaisser',
        titre: 'Encaisser une prime',
        droit: 'encaissements.create',
        ecran: 'Encaisser Primes',
        lien: '/user/cash',
        etapes: [
          '« Qui paie ? » : cherchez le client, la police ou la quittance.',
          '« Quelles quittances règle-t-il ? » : cochez-les ; « Totalité » ou « Acompte ».',
          '« Comment paie-t-il » : mode de paiement, banque, numéro, dates.',
          '« Vérifiez avant de valider », puis imprimez le reçu.',
        ],
        retenir: 'Un même chèque peut régler plusieurs quittances : son reste disponible est proposé.',
      },
      {
        cle: 'caisse-recu',
        titre: 'Retrouver un règlement ou un reçu',
        droit: 'encaissements.view',
        ecran: 'Rechercher un règlement',
        lien: '/user/cash/recherche',
        etapes: [
          'Tapez un numéro de chèque, de virement, une police, un client ou un montant.',
          'Le résultat montre les quittances réglées et le reste disponible.',
          "L'imprimante de la ligne ressort le reçu.",
        ],
      },
      {
        cle: 'caisse-echeancier',
        titre: 'Enregistrer un échéancier de chèques',
        droit: 'encaissements.create',
        ecran: 'Portefeuille des règlements',
        lien: '/user/cheques',
        etapes: [
          '« Nouvel échéancier » : client, banque, numéro, montant et date de dépôt de chaque chèque.',
          'La cloche rappelle les chèques à déposer.',
          "Le jour du dépôt, encaissez le chèque depuis « Encaisser Primes ».",
        ],
      },
      {
        cle: 'caisse-corriger',
        titre: 'Corriger une saisie du jour',
        droit: 'encaissements.create',
        ecran: 'Encaisser Primes',
        lien: '/user/cash',
        etapes: [
          '« Corriger » sur votre encaissement du jour.',
          'Choisissez ce qui est faux : la référence, le client ou le montant, le moyen de paiement, une saisie en double, ou tout le chèque.',
          'Indiquez le motif, validez, puis réimprimez le reçu.',
        ],
      },
      {
        cle: 'caisse-annuler',
        titre: 'Annuler un chèque ou un règlement',
        droit: 'encaissements.cancel',
        ecran: 'Portefeuille des règlements',
        lien: '/user/cheques',
        etapes: [
          '« Annuler » sur le chèque ou sur le règlement, avec le motif et la date.',
          'Choisissez la suite : « À réencaisser », ou « Définitivement » si le chèque est rendu, perdu ou saisi par erreur.',
          'Les quittances réglées redeviennent à encaisser.',
          '« Réencaisser » ou « Réutiliser » quand le client régularise.',
        ],
        retenir: 'Un chèque annulé définitivement ne règle plus rien. « Rétablir » défait une erreur.',
      },
      {
        cle: 'caisse-cheques-utilises',
        titre: 'Décider du sort d\'un chèque utilisé',
        droit: 'encaissements.view',
        ecran: 'Portefeuille des règlements, onglet « Chèques utilisés »',
        lien: '/user/cheques',
        etapes: [
          '« À traiter » liste les chèques annulés dont les quittances attendent encore un règlement.',
          '« Gérer » ouvre la fiche du chèque : ses pièces, ses réencaissements et son historique.',
          '« Que s\'est-il passé ? » : rejeté par la banque, le client régularise, mauvais client, quittance ou montant, numéro ou banque mal saisis, annulé par erreur, rendu au client, perdu ou volé, saisi par erreur ou en double.',
          'Indiquez le motif, puis validez la suite proposée.',
        ],
        retenir: 'Seul un chèque saisi par erreur ou en double se supprime du système ; un chèque rendu ou perdu est gardé pour mémoire.',
      },
      {
        cle: 'caisse-corriger-ancien',
        titre: 'Corriger un encaissement ancien',
        droit: avecAccesCorrections('encaissements.cancel'),
        ecran: 'Corriger un encaissement',
        lien: '/admin/corrections/encaissements',
        etapes: [
          'Cherchez la pièce, quelle que soit sa date.',
          '« Corriger », choisissez l\'erreur et indiquez le motif.',
        ],
      },
      {
        cle: 'caisse-etat',
        titre: 'Sortir l\'état des encaissements',
        droit: 'encaissements.view',
        ecran: 'État des encaissements',
        lien: '/user/cash/etat',
        etapes: [
          'Filtrez par période, compagnie, produit, mode et statut : l\'état se met à jour aussitôt.',
          "Exportez en Excel, imprimez, ou sortez le « Bordereau récapitulatif ».",
        ],
      },
      {
        cle: 'caisse-ristourne',
        titre: 'Régler une ristourne',
        droit: 'encaissements.create',
        ecran: 'Ristournes à régler',
        lien: '/user/cash/ristournes',
        etapes: [
          'Ou depuis « Encaisser Primes » : « Contrats avec ristourne », puis « Régler ».',
          '« Rembourser » : mode, montant et bénéficiaire.',
          '« Imputer » : la ristourne paie une autre prime du même client.',
          '« Bon » imprime la pièce à faire signer, « Facture » celle de la ristourne.',
        ],
      },
    ],
  },

  {
    cle: 'finances',
    droit: 'guide.finances',
    titre: 'Reversements et commissions',
    icone: Building2,
    couleur: 'var(--accent-purple)',
    consignes: [
      {
        cle: 'reversement-preparer',
        titre: 'Préparer un reversement',
        droit: 'reversements.create',
        ecran: 'Reversements aux compagnies',
        lien: '/admin/remittances',
        etapes: [
          'Choisissez la compagnie, puis « Quittances à reverser ».',
          'Cochez les primes et générez le bordereau avec son courrier.',
          'Règlement à l\'ordre du cabinet : reversement de prime. À l\'ordre de la compagnie, ou espèces : réclamation de commission.',
          'Au retour du bordereau cacheté, « Enregistrer la décharge ».',
        ],
        retenir: 'La prime est reversée entière : la commission n\'est jamais déduite.',
      },
      {
        cle: 'reversement-payer',
        titre: 'Enregistrer le paiement du bordereau',
        droit: 'reversements.validate',
        ecran: 'Reversements aux compagnies',
        lien: '/admin/remittances',
        etapes: [
          'Dans « Bordereaux », « Voir et imprimer ».',
          'Saisissez le mode, la banque, le numéro et la date lue sur le chèque, puis « Enregistrer le paiement ».',
          'Une erreur ? « Corriger le paiement », avec le motif.',
        ],
        retenir: 'La date saisie est celle imprimée au bas du bordereau.',
      },
      {
        cle: 'reversement-suivre',
        titre: 'Suivre les primes reversées',
        droit: 'reversements.view',
        ecran: 'Reversements aux compagnies',
        lien: '/admin/remittances',
        etapes: [
          '« Suivi des primes et commissions » : une ligne par quittance, par compagnie et par produit.',
          '« État récapitulatif » : encaissements, reversements et commissions par mois.',
          'Le bouton Excel télécharge les états.',
        ],
      },
      {
        cle: 'reversement-annuler',
        titre: 'Annuler un bordereau',
        droit: 'reversements.cancel',
        ecran: 'Reversements aux compagnies',
        lien: '/admin/remittances',
        etapes: [
          'Ouvrez le bordereau, puis « Annuler le bordereau ».',
          'Indiquez le motif : ses primes redeviennent à reverser.',
        ],
        retenir: 'Si la commission a été réclamée sur un autre bordereau, annulez d\'abord cette réclamation.',
      },
      {
        cle: 'commission-suivre',
        titre: 'Suivre les commissions',
        droit: 'commissions.view',
        ecran: 'Commissions du cabinet',
        lien: '/admin/commissions',
        etapes: [
          'Trois situations : « À réclamer », « Réclamées », « Encaissées ».',
          'Filtrez par compagnie, produit (Auto, IA, Santé…), période ou client : les trois onglets suivent.',
          "L'Excel et l'impression reprennent les filtres choisis.",
        ],
      },
      {
        cle: 'commission-reclamer',
        titre: 'Réclamer une commission',
        droit: 'commissions.create',
        ecran: 'Commissions du cabinet',
        lien: '/admin/commissions',
        etapes: [
          'Affichez « À réclamer », puis cochez les quittances.',
          '« Émettre le bordereau récapitulatif » : un bordereau par compagnie.',
          'Imprimez le bordereau et le « Courrier de réclamation ».',
        ],
      },
      {
        cle: 'commission-encaisser',
        titre: 'Encaisser une commission',
        droit: 'commissions.validate',
        ecran: 'Commissions du cabinet',
        lien: '/admin/commissions',
        etapes: [
          'Dans « Bordereaux de réclamation », « Encaisser » sur le bordereau réglé.',
          'Saisissez le mode, la référence et la date ; cochez les affaires payées.',
          'La somme des affaires doit être égale au montant reçu, puis « Enregistrer le règlement ».',
        ],
      },
      {
        cle: 'commission-cheque',
        titre: 'Utiliser un chèque au fur et à mesure',
        droit: 'commissions.validate',
        ecran: 'Préencaissement des chèques',
        lien: '/admin/cheques-commissions',
        etapes: [
          '« Nouveau chèque » : compagnie, montant, banque et numéro.',
          '« Utiliser », puis cochez les commissions qu\'il règle.',
          'Le reste du chèque demeure disponible pour les prochaines.',
        ],
      },
      {
        cle: 'apporteur-creer',
        titre: 'Créer un apporteur',
        droit: 'apporteurs.update',
        ecran: "Apporteurs d'affaires",
        lien: '/admin/apporteurs',
        etapes: [
          '« Nouvel apporteur » : identité, téléphone, compte bancaire ou mobile money.',
          'Commission générale : « Un taux » ou « Un montant par assuré ».',
        ],
      },
      {
        cle: 'apporteur-rattacher',
        titre: 'Rattacher un apporteur à une affaire',
        droit: 'apporteurs.rattacher',
        ecran: 'Production',
        lien: '/user/quotes',
        etapes: [
          'Sur la fiche du devis ou du contrat, « Rattacher un apporteur ».',
          "Choisissez l'apporteur, puis son taux ou son montant pour cette affaire.",
        ],
      },
      {
        cle: 'apporteur-payer',
        titre: 'Régler un apporteur',
        droit: 'apporteurs.payer',
        ecran: "Apporteurs d'affaires",
        lien: '/admin/apporteurs',
        etapes: [
          'Onglet « Commissions », cochez celles à payer.',
          'Saisissez la date, le mode et la référence, puis « Enregistrer le règlement ».',
        ],
      },
    ],
  },

  {
    cle: 'sinistres',
    droit: 'guide.sinistres',
    titre: 'Sinistres',
    icone: TriangleAlert,
    couleur: 'var(--accent-rose)',
    consignes: [
      {
        cle: 'sinistre-consulter',
        titre: 'Suivre les dossiers',
        droit: 'sinistres.view',
        ecran: 'Suivi des sinistres',
        lien: '/user/claims',
        etapes: [
          'Cherchez par numéro, assuré ou police ; filtrez par statut et par compagnie.',
          'La colonne « Délégation » indique si l\'accord de la compagnie est requis.',
        ],
      },
      {
        cle: 'sinistre-declarer',
        titre: 'Déclarer un sinistre',
        droit: 'sinistres.create',
        ecran: 'Suivi des sinistres',
        lien: '/user/claims',
        etapes: [
          '« Déclarer un Sinistre » : police, date, lieu et nature.',
          'Décrivez les circonstances, le tiers et le premier chiffrage.',
          '« Ouvrir le Dossier Sinistre ».',
        ],
      },
      {
        cle: 'sinistre-instruire',
        titre: 'Instruire un dossier',
        droit: 'sinistres.update',
        ecran: 'Suivi des sinistres',
        lien: '/user/claims',
        etapes: [
          '« Instruire » sur la ligne du dossier.',
          'Cochez les pièces reçues dans la liste des pièces.',
          'Au-delà du plafond, « Demander Accord Préalable Compagnie ».',
        ],
      },
      {
        cle: 'sinistre-regler',
        titre: 'Régler un sinistre',
        droit: 'sinistres.settle',
        ecran: 'Suivi des sinistres',
        lien: '/user/claims',
        etapes: [
          'Dans le dossier complet, saisissez le montant final accordé.',
          'Validez le règlement : la quittance subrogative est émise, imprimez-la.',
        ],
      },
    ],
  },

  {
    cle: 'sante',
    droit: 'guide.sante',
    titre: 'Consommations santé et RAFAS',
    icone: HeartPulse,
    couleur: 'var(--accent-rose)',
    consignes: [
      {
        cle: 'conso-fiche',
        titre: "Voir les droits et les soins d'un assuré",
        droit: 'consommations.view',
        ecran: 'Consommations santé',
        lien: '/user/sante/consommations',
        etapes: [
          'Choisissez « Oreole Santé » ou « MINENE Santé ».',
          '« Fiche assuré » : cherchez par nom, matricule ou police.',
          'La fiche réunit la famille, les prestations, les plafonds et les soldes.',
        ],
        retenir: 'Données de santé : ne les communiquez qu\'à l\'assuré ou aux personnes habilitées.',
      },
      {
        cle: 'conso-statistiques',
        titre: "Préparer la statistique d'un souscripteur",
        droit: 'consommations.view',
        ecran: 'Consommations santé',
        lien: '/user/sante/consommations',
        etapes: [
          '« Statistiques » : choisissez la date d\'arrêté et le souscripteur.',
          'Lisez le rapport S/P et le taux proposé, ajustez le taux commercial.',
          '« Exporter cet état » ou « Exporter le fichier statistique ».',
        ],
      },
      {
        cle: 'conso-anomalies',
        titre: 'Instruire une anomalie',
        droit: 'consommations.fraude',
        ecran: 'Consommations santé',
        lien: '/user/sante/consommations',
        etapes: [
          '« Anomalie » : filtrez par niveau, puis « Instruire ».',
          'Vérifiez les prestations, notez vos constats, puis « Enregistrer la décision ».',
        ],
        retenir: 'Un signal n\'est pas une preuve : la décision est la vôtre et reste à votre nom.',
      },
      {
        cle: 'conso-importer',
        titre: 'Importer un relevé du gestionnaire',
        droit: 'consommations.import',
        ecran: 'Consommations santé',
        lien: '/user/sante/consommations',
        etapes: [
          '« Imports » : choisissez le fichier Excel, puis « Analyser ».',
          'Lisez les lignes nouvelles, connues et refusées, puis « Importer ».',
        ],
        retenir: 'Une prestation déjà importée n\'est jamais comptée deux fois.',
      },
      {
        cle: 'rafas-suivre',
        titre: 'RAFAS : suivre un régime',
        droit: 'rafas.view',
        ecran: 'RAFAS',
        lien: '/user/rafas',
        etapes: [
          'Ouvrez la convention ; filtrez par période, entreprise et collège.',
          '« Vue d\'ensemble », « Dépenses » et « Contrôles » : consommation, dépassements, anomalies.',
          '« Rapport Word » sort le rapport de la période affichée.',
        ],
      },
      {
        cle: 'rafas-fonds',
        titre: 'RAFAS : gérer la convention et le fonds',
        droit: 'rafas.manage',
        ecran: 'RAFAS',
        lien: '/user/rafas',
        etapes: [
          '« Nouvelle convention » : partez de l\'effectif reçu du gestionnaire.',
          '« Fonds et honoraires » : « Appel de fonds », puis « Versement reçu ».',
          '« Incorporer des familles » ou « Retirer des familles » en cours d\'exercice.',
        ],
      },
      {
        cle: 'rafas-importer',
        titre: 'RAFAS : importer les fichiers',
        droit: 'rafas.import',
        ecran: 'RAFAS',
        lien: '/user/rafas',
        etapes: [
          'Dans la convention, « Importer un fichier » : effectif ou relevé de prestations.',
          'Contrôlez les feuilles cochées et la date de situation, puis importez.',
        ],
      },
    ],
  },

  {
    cle: 'documents',
    droit: 'guide.documents',
    titre: 'Documents, dérogations et archives',
    icone: FolderOpen,
    couleur: 'var(--accent-cyan)',
    consignes: [
      {
        cle: 'ged-consulter',
        titre: 'Retrouver un document',
        droit: 'documents.view',
        ecran: 'Documents (GED)',
        lien: '/user/documents',
        etapes: [
          'Cherchez par document, police, sinistre ou assuré ; filtrez par catégorie.',
          '« Aperçu » l\'affiche, la flèche le télécharge.',
        ],
      },
      {
        cle: 'ged-classer',
        titre: 'Classer un document',
        droit: 'documents.update',
        ecran: 'Documents (GED)',
        lien: '/user/documents',
        etapes: [
          '« Archiver un Document » : intitulé, catégorie et dossier lié.',
          'Joignez le fichier PDF, 15 Mo au plus, puis enregistrez.',
        ],
      },
      {
        cle: 'derogation-demander',
        titre: 'Demander une autorisation',
        droit: 'approbations.view',
        ecran: 'Workflows & Dérogations',
        lien: '/user/derogations',
        etapes: [
          '« Nouvelle Demande d\'Autorisation » : opération, objet et motif détaillé.',
          '« Transmettre à la Direction ».',
          'Une fois la demande approuvée, cliquez sur le jeton pour le copier.',
        ],
      },
      {
        cle: 'derogation-decider',
        titre: 'Décider sur une demande',
        droit: 'approbations.decider',
        ecran: 'Demandes à valider',
        lien: '/admin/approvals',
        etapes: [
          'Lisez l\'objet, le motif et le demandeur.',
          '« Approuver » : choisissez la durée du jeton, de 12 à 72 heures. Sinon « Rejeter ».',
        ],
      },
      {
        cle: 'archives-consulter',
        titre: 'Consulter les archives',
        droit: 'devis.view',
        ecran: 'Archives',
        lien: '/user/archives',
        etapes: [
          'Filtrez par catégorie (clients, devis, contrats, sinistres) et par date.',
          '« Imprimer la Liste » sort le registre filtré.',
        ],
      },
      {
        cle: 'archives-restaurer',
        titre: 'Restaurer un élément',
        droit: 'archives.restore',
        ecran: 'Archives',
        lien: '/user/archives',
        etapes: [
          '« Restaurer » sur la ligne, puis confirmez.',
          "L'élément retrouve sa place dans son registre.",
        ],
      },
    ],
  },

  {
    cle: 'pilotage',
    droit: 'guide.pilotage',
    titre: 'Pilotage et états',
    icone: BarChart3,
    couleur: 'var(--accent-amber)',
    consignes: [
      {
        cle: 'cockpit',
        titre: 'Lire le cockpit',
        droit: DROIT_COCKPIT,
        ecran: 'Cockpit Opérationnel',
        lien: '/user/dashboard',
        etapes: [
          'Les blocs donnent la situation du jour : production, caisse, échéances.',
          'Un clic sur un chiffre ou une ligne ouvre l\'écran concerné.',
          'Commencez la journée par « À traiter » et « Échéances à suivre », s\'ils vous sont accordés.',
        ],
      },
      {
        cle: 'tableau',
        titre: 'Lire le tableau de bord',
        droit: DROIT_TABLEAU,
        ecran: 'Tableau de bord',
        lien: '/admin/dashboard',
        etapes: [
          "Choisissez l'exercice : chaque bloc se compare au précédent.",
          'Le chiffre d\'affaires suit la date d\'effet des contrats.',
        ],
      },
      {
        cle: 'etat-cima',
        titre: 'États réglementaires CIMA',
        droit: 'reporting.view',
        ecran: 'États réglementaires CIMA',
        lien: '/admin/reporting/cima',
        etapes: [
          "Choisissez l'exercice, puis l'état E1 ou E2.",
          'Contrôlez les totaux, puis « Export Officiel CIMA ».',
        ],
      },
      {
        cle: 'etat-emissions',
        titre: 'Bordereau des émissions',
        droit: 'reporting.view',
        ecran: 'Bordereau des émissions',
        lien: '/admin/reporting/emissions',
        etapes: [
          'Choisissez la période, du et au.',
          'Sortez le bordereau en « Excel » ou en « PDF ».',
        ],
      },
      {
        cle: 'etat-gestion',
        titre: 'États de gestion',
        droit: 'reporting.view',
        ecran: 'États de gestion',
        lien: '/admin/reporting/etats-decisionnels',
        etapes: [
          "Choisissez l'état : émissions, commissions ou encaissements.",
          'Filtrez, puis exportez ou imprimez.',
        ],
      },
      {
        cle: 'journal',
        titre: "Contrôler une opération au journal",
        droit: 'audit.view',
        ecran: "Journal d'audit",
        lien: '/admin/audit',
        etapes: [
          'Filtrez par utilisateur, module, action ou période.',
          'Le détail montre les valeurs avant et après, le motif et l\'auteur.',
        ],
      },
      {
        cle: 'journal-export',
        titre: 'Exporter le journal',
        droit: 'audit.export',
        ecran: "Journal d'audit",
        lien: '/admin/audit',
        etapes: ['Posez les filtres, puis « Exporter (CSV) ».'],
      },
    ],
  },

  {
    cle: 'administration',
    droit: 'guide.administration',
    titre: 'Administration',
    icone: Settings,
    couleur: 'var(--accent-purple)',
    consignes: [
      {
        cle: 'admin-creer-compte',
        titre: 'Créer un utilisateur',
        droit: 'users.create',
        ecran: 'Utilisateurs',
        lien: '/admin/users',
        etapes: [
          '« Nouvel utilisateur » : adresse e-mail, nom, mot de passe provisoire.',
          'Cochez son ou ses rôles, puis « Créer le compte ».',
          'Transmettez le mot de passe par un moyen sûr : il le changera à sa première connexion.',
        ],
      },
      {
        cle: 'admin-roles-compte',
        titre: "Changer les rôles d'un utilisateur",
        droit: 'users.update',
        ecran: 'Utilisateurs',
        lien: '/admin/users',
        etapes: [
          '« Détail » sur la ligne, puis cochez ou décochez ses rôles.',
          '« Enregistrer » ; « Droits effectifs » montre ce qu\'il peut faire.',
        ],
      },
      {
        cle: 'admin-mot-de-passe',
        titre: 'Débloquer un utilisateur',
        droit: 'users.password',
        ecran: 'Utilisateurs',
        lien: '/admin/users',
        etapes: [
          '« Mot de passe provisoire » sur la ligne, puis saisissez-en un nouveau.',
          'Ses sessions ouvertes sont fermées.',
        ],
      },
      {
        cle: 'admin-desactiver',
        titre: "Fermer l'accès d'un départ",
        droit: 'users.disable',
        ecran: 'Utilisateurs',
        lien: '/admin/users',
        etapes: [
          '« Désactiver » : la personne est déconnectée aussitôt.',
          'Son historique reste à son nom ; « Activer » rouvre le compte.',
        ],
      },
      {
        cle: 'admin-role',
        titre: 'Régler un rôle',
        droit: 'roles.manage',
        ecran: 'Rôles',
        lien: '/admin/profiles',
        etapes: [
          'Choisissez un rôle, ou « Nouveau rôle », ou « Dupliquer » pour partir d\'un rôle existant.',
          'Cochez les droits, module par module, puis « Enregistrer ».',
          "Les droits s'appliquent dès la prochaine action des personnes concernées.",
        ],
      },
      {
        cle: 'admin-guide',
        titre: "Activer le guide d'un profil",
        droit: 'roles.manage',
        ecran: "Guide d'utilisation",
        lien: '/user/guide',
        etapes: [
          'En haut de ce guide, choisissez le profil.',
          'Activez son guide, puis les parties utiles.',
          'Les mêmes droits se cochent dans « Rôles », groupe « Guides ».',
        ],
      },
      {
        cle: 'admin-motif',
        titre: 'Exiger un motif ou séparer les tâches',
        droit: 'roles.manage',
        ecran: 'Droits',
        lien: '/admin/roles-permissions',
        etapes: [
          '« Motif » : l\'opération demande une justification, gardée au journal.',
          '« Séparation » : l\'auteur d\'une opération ne peut pas la valider lui-même.',
        ],
      },
      {
        cle: 'admin-corrections',
        titre: 'Traiter les erreurs repérées',
        droit: 'corrections.view',
        ecran: 'Centre des corrections',
        lien: '/admin/corrections',
        etapes: [
          '« À corriger » liste les erreurs trouvées dans les données, avec l\'outil qui corrige chacune.',
          '« Erreurs et outils » dit quel écran utiliser selon l\'erreur.',
          '« Journal » garde les corrections faites et leur motif.',
        ],
      },
      {
        cle: 'admin-cabinet',
        titre: 'Régler le cabinet et les documents',
        droit: 'parametrage.update',
        ecran: 'Le cabinet & règles de gestion',
        lien: '/admin/settings/cabinet',
        etapes: [
          '« Identité du cabinet » et « Documents imprimés » : coordonnées, logos, mentions.',
          '« Règles de gestion » : délais, alertes et délais de suivi, arrondi des montants.',
          'Les textes des courriers se règlent dans « Courriers de renouvellement ».',
        ],
      },
      {
        cle: 'admin-reglages-sante',
        titre: 'Régler le RAFAS et les contrôles santé',
        droit: ['rafas.manage', 'consommations.fraude'],
        ecran: 'Réglages RAFAS et consommations santé',
        lien: '/admin/settings/sante-suivi',
        etapes: [
          '« RAFAS » : seuil et appel de fonds, honoraires, collèges, conditions d\'une nouvelle convention, alertes.',
          '« Consommations santé » : seuils des contrôles.',
          'Modifiez la valeur, puis « Enregistrer » ; « Rétablir » remet la valeur d\'origine.',
        ],
        retenir: 'Les conventions et exercices déjà enregistrés gardent leurs valeurs.',
      },
      {
        cle: 'admin-tarifs',
        titre: 'Mettre à jour un tarif',
        droit: 'tarifs.update',
        ecran: 'Toutes les branches',
        lien: '/admin/settings/branches',
        etapes: [
          'Ouvrez la branche, puis le barème à changer.',
          'Corrigez la valeur, puis enregistrez.',
          'Contrôlez la prime sur un nouveau devis, sans l\'enregistrer.',
        ],
        retenir: 'Les devis et contrats déjà enregistrés ne changent pas.',
      },
      {
        cle: 'admin-accessoires',
        titre: 'Appliquer un barème d\'accessoires',
        droit: 'tarifs.update',
        ecran: 'Accessoires',
        lien: '/admin/settings/tarifs',
        etapes: [
          '« Barèmes datés », puis la compagnie.',
          'Saisissez la date d\'effet, vérifiez les montants, puis « Enregistrer ».',
          'Pour changer un barème déjà appliqué : « Nouvelle version », avec sa propre date.',
        ],
        retenir: 'Ce qui prend effet avant la date garde l\'ancien accessoire.',
      },
      {
        cle: 'admin-plan',
        titre: "Trouver un écran d'administration",
        droit: 'guide.view',
        ecran: "Guide de l'administration",
        lien: '/admin/guide',
        etapes: ["Tapez ce que vous cherchez : chaque carte explique l'écran et l'ouvre."],
      },
    ],
  },
];

// Écrans de l'administration (hors plan) : en avoir un ouvre l'espace « Admin » (AuthContext)
const ECRANS_ADMIN = ADMIN_MENU.flatMap((g) => g.items).filter((i) => i.to !== '/admin/guide');
const ouvreAdministration = (droits) => ECRANS_ADMIN.some((i) => exigenceSatisfaite(i.droit, droits));

const consigneVisible = (consigne, droits) => (!consigne.branche || moduleOuvert(consigne.branche))
  && (!consigne.administration || ouvreAdministration(droits))
  && exigenceSatisfaite(consigne.droit, droits);

/**
 * Guide d'un profil : parties et consignes que ses droits permettent.
 * `droits` : Set des codes. Chaque partie renvoyée porte `active` (droit de la partie accordé) ; une partie sans aucune
 * consigne utile au profil est laissée de côté.
 */
export const guideDuProfil = (droits) => PARTIES_GUIDE
  .map((partie) => ({
    ...partie,
    active: exigenceSatisfaite(partie.droit, droits),
    consignes: partie.consignes.filter((c) => consigneVisible(c, droits)),
  }))
  .filter((partie) => partie.consignes.length > 0);

/** Parties réduites aux consignes qui répondent à la recherche (accents et majuscules sans effet). */
export const chercherDansGuide = (parties, recherche) => {
  const termes = normaliserTexte(recherche).split(/\s+/).filter(Boolean);
  if (!termes.length) return parties;
  return parties
    .map((partie) => ({
      ...partie,
      consignes: partie.consignes.filter((c) => {
        const texte = normaliserTexte([partie.titre, c.titre, c.ecran, ...c.etapes, c.retenir].filter(Boolean).join(' '));
        return termes.every((t) => texte.includes(t));
      }),
    }))
    .filter((partie) => partie.consignes.length > 0);
};

/** L'écran d'une consigne s'ouvre-t-il avec ces droits ? (même règle que AppLayout) */
export const ecranOuvert = (lien, droits) => exigenceSatisfaite(droitDeLaRoute(lien, ADMIN_MENU), droits);
