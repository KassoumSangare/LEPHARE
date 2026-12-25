/**
 * Plan de l'espace Administration : une seule définition, utilisée par le menu latéral
 * et par la page « Guide de l'administration ». Les groupes suivent ce que l'on veut faire,
 * avec des libellés simples et une phrase d'explication par écran.
 */
import {
  Archive,
  AlertTriangle,
  BadgeCheck,
  Banknote,
  Bus,
  BarChart3,
  Boxes,
  Calculator,
  Briefcase,
  Building2,
  CheckCheck,
  ClipboardList,
  Coins,
  Compass,
  Factory,
  FileSignature,
  FileSpreadsheet,
  FolderOpen,
  HeartPulse,
  HeartHandshake,
  KeyRound,
  Landmark,
  LayoutDashboard,
  Layers,
  Car,
  Package,
  Percent,
  Plane,
  Receipt,
  ScrollText,
  Shield,
  Tag,
  TrafficCone,
  TrendingDown,
  TrendingUp,
  Truck,
  UserCheck,
  UserCog,
  UserPlus,
  Users,
  Table2,
  Link2,
  LayoutGrid,
  Handshake,
  Mail,
  PlugZap,
  Wrench,
} from 'lucide-react';
import { BRANCHES, adresseBranche } from '../../utils/branchesProduction';
import { DROIT_CORRECTIONS, avecAccesCorrections } from '../../utils/corrections';
import { DROIT_TABLEAU } from '../../utils/droits';

export const ADMIN_MENU = [
  {
    id: 'vue',
    titre: "Vue d'ensemble",
    description: 'Les chiffres du cabinet et le suivi des clients.',
    items: [
      { to: '/admin/guide', droit: 'guide.view', label: "Guide de l'administration", icon: Compass, description: "Le plan de cet espace : ce que contient chaque écran et où trouver un réglage." },
      { to: '/admin/dashboard', droit: DROIT_TABLEAU, label: 'Tableau de bord', icon: LayoutDashboard, description: 'Production, encaissements, résultats et alertes de conformité du cabinet.' },
      { to: '/user/crm', droit: 'crm.view', label: 'Suivi commercial', icon: TrendingUp, description: 'Devis émis et transformés, relances, renouvellements et prospects, étape par étape.' },
      { to: '/user/crm/questionnaires', droit: 'crm.view', label: 'Questionnaires prospects', icon: ClipboardList, description: 'Questionnaires à faire remplir par le client (Word, Excel) et questionnaires remplis reçus.' },
      { to: '/user/crm/360', droit: 'clients.view', label: 'Fiche client complète', icon: Users, description: "Tout sur un client : devis, contrats, sinistres et paiements." },
    ],
  },
  {
    id: 'cabinet',
    titre: 'Le cabinet',
    description: "Identité du cabinet, ce que reprennent les documents imprimés et les règles de gestion.",
    items: [
      { to: '/admin/settings/cabinet', droit: 'parametrage.update', label: 'Le cabinet & règles de gestion', icon: Landmark, description: "Coordonnées, logos et mentions des documents ; règles de gestion communes à toutes les branches : registre des devis, reversements, arrondi des primes, alertes et délais de suivi (cockpit, portefeuille, suivi commercial, tableau de bord, commissions, courrier de renouvellement) ; délais d'avis d'échéance. Les règles propres à une branche sont dans « Réglages par branche »." },
      { to: '/admin/settings/courriers', droit: 'parametrage.update', label: 'Courriers de renouvellement', icon: Mail, description: "Textes des courriers de renouvellement envoyés aux clients : Oreole Santé, MINENE et toutes les branches hormis la Santé (avec l'avis d'échéance), aperçu avec un client fictif." },
    ],
  },
  {
    id: 'corrections',
    titre: 'Corrections',
    description: "Les erreurs de saisie repérées dans les données et l'outil qui corrige chacune, avec motif et trace au journal.",
    items: [
      { to: '/admin/corrections', droit: DROIT_CORRECTIONS, label: 'Centre des corrections', icon: Wrench, description: "Erreurs probables trouvées dans les données (doublons, encaissements saisis deux fois, chèques au solde faux, contrats en désaccord avec leur quittance…), l'outil qui corrige chaque erreur possible et le journal des corrections." },
      { to: '/admin/contracts/edit', droit: avecAccesCorrections('contrats.admin_update'), label: 'Corriger un contrat', icon: FileSignature, description: "Informations, risques/véhicules et garanties d'un contrat ; primes recalculées jusqu'à la quittance ; souscripteur, compagnie et n° de police reportés sur la quittance, le devis, les soldes et, au choix, toute la police ; ou devis du contrat rouvert en modification dans l'écran de sa branche." },
      { to: '/admin/corrections/encaissements', droit: avecAccesCorrections('encaissements.cancel'), label: 'Corriger un encaissement', icon: Receipt, description: "Tout encaissement, quelle que soit sa date : références, annulation et réaffectation, doublon." },
      { to: '/admin/corrections/clients', droit: avecAccesCorrections('clients.merge'), label: 'Fiches clients en double', icon: Users, description: "Comparer deux fiches puis fusionner : contrats, devis, quittances et chèques passent sur la fiche gardée, l'autre est archivée." },
    ],
  },
  {
    id: 'argent',
    titre: 'Argent & validations',
    description: "Ce que le cabinet reverse, ce qu'il perçoit et ce qui attend l'accord de la direction.",
    items: [
      { to: '/admin/remittances', droit: 'reversements.view', label: 'Reversements aux compagnies', icon: Building2, description: 'Primes encaissées reversées entières aux compagnies (Code CIMA : commission non déduite), bordereaux et paiements.' },
      { to: '/admin/commissions', droit: 'commissions.view', label: 'Commissions du cabinet', icon: Coins, description: 'Réclamation des commissions sur les primes reversées, encaissement par chèque, virement, espèces ou paiement mobile, états payées / non payées.' },
      { to: '/admin/cheques-commissions', droit: 'commissions.view', label: 'Préencaissement des chèques', icon: Banknote, description: "Chèques de commission des compagnies, enregistrés une seule fois puis débités au fur et à mesure des commissions réglées : montant, débits et solde de chaque chèque." },
      { to: '/admin/apporteurs', droit: 'apporteurs.view', label: "Apporteurs d'affaires", icon: Handshake, description: 'Fiches des apporteurs, rattachement aux affaires avec un taux par affaire, commissions à payer, payées et annulées, règlements.' },
      { to: '/admin/approvals', droit: 'approbations.view', label: 'Demandes à valider', icon: CheckCheck, description: "Remises commerciales, annulations de quittances et autres dérogations qui attendent votre accord." },
    ],
  },
  {
    id: 'catalogue',
    titre: 'Catalogue : ce que nous vendons',
    description: 'Les compagnies, produits, offres, garanties, tarifs, taxes et commissions utilisés pour établir les devis.',
    items: [
      { to: '/admin/settings/companies', droit: 'parametrage.update', label: 'Compagnies partenaires', icon: Building2, description: "Les assureurs avec qui le cabinet travaille : coordonnées, logo et mentions de leurs documents, modèle d'attestation voyage, accès à leurs barèmes." },
      { to: '/admin/conventions', droit: 'parametrage.update', label: 'Conventions avec les compagnies', icon: FileSignature, description: "Les accords signés avec chaque compagnie : mandat d'encaissement, délais de reversement, plafonds de délégation." },
      { to: '/admin/settings/products', droit: 'parametrage.update', label: 'Produits', icon: Package, description: 'Automobile, Santé, IA, MRH… : onglet du registre des devis, formulaire de saisie, saisie ouverte ou fermée.' },
      { to: '/admin/settings/offres', droit: 'tarifs.view', label: 'Offres', icon: Boxes, description: 'Les formules proposées par compagnie et par catégorie, avec les garanties comprises et leurs franchises.' },
      { to: '/admin/settings/garanties-oreole', droit: 'tarifs.view', label: 'Garanties & sous-garanties', icon: Shield, description: "La liste de toutes les garanties utilisables dans les offres ; pour en rattacher une à une offre, voir « Offres »." },
      { to: '/admin/settings/tarifs', droit: 'tarifs.view', label: 'Accessoires', icon: Receipt, description: 'Frais de dossier par tranche de prime nette : ceux de chaque compagnie (par produit) et la part du cabinet.' },
      { to: '/admin/settings/taxes', droit: 'tarifs.view', label: 'Taxes', icon: Percent, description: "Taux de taxe sur les contrats d'assurance, par produit et par garantie, avec leur période de validité." },
      { to: '/admin/settings/commissions-baremes', droit: 'tarifs.view', label: 'Taux de commission', icon: Coins, description: 'Commission du cabinet par compagnie et par produit, avec sa période de validité.' },
    ],
  },
  {
    id: 'branches',
    titre: 'Réglages par branche',
    description: "Tout ce qui se règle pour une branche de production, au même endroit : compagnie proposée, saisie ouverte, règles, tarif et listes propres, tables communes filtrées sur la branche.",
    items: [
      // Une entrée par branche (masquée tant que la saisie de la branche est fermée, Administration > Produits)
      ...BRANCHES.map((b) => ({
        to: adresseBranche(b.module), droit: 'tarifs.view', label: b.libelle, icon: b.icone, description: b.description,
        module: b.module, inclut: b.pages || [],
      })),
      // Écrans détaillés, ouverts depuis la page de leur branche
      { to: '/admin/settings/branches', droit: 'tarifs.view', label: 'Toutes les branches', icon: LayoutGrid, description: "Les branches de production, leur saisie (ouverte ou fermée) et leur compagnie proposée.", menu: false },
      { to: '/admin/settings/grilles-voyage', droit: 'tarifs.view', label: 'Grilles Voyage', icon: Plane, description: 'Primes, accessoires et taxes Voyage par compagnie, offres proposées par zone et zone de chaque pays de destination.', menu: false, branche: 'Voyage' },
      { to: '/admin/settings/dommages', droit: 'tarifs.view', label: 'Réglages Dommages', icon: Layers, description: 'Caution, Tous Risques Informatiques, Chantiers, Bris de Machines… : catégories proposées, description du risque demandée, garanties par compagnie avec taux proposé, franchise et taxe.', menu: false, branche: 'Dommages' },
      { to: '/admin/settings/oreole-sante', droit: 'tarifs.view', label: 'Réglages Oreole Santé', icon: HeartPulse, description: "OREOLE SANTÉ (Santé MCI, IA NSIA, Assistance funéraire) : prix, décomposition et barème de chaque offre, honoraires, compagnies, carte d'assurance, surprimes et carences.", menu: false, branche: 'Santé' },
      { to: '/admin/settings/sante-suivi', droit: ['rafas.manage', 'consommations.fraude', 'tarifs.view'], label: 'Réglages RAFAS et consommations santé', icon: HeartHandshake, description: "RAFAS : seuil d'alerte et appel de fonds, honoraires, commission, plafonds et cotisations des collèges, conditions d'une nouvelle convention, alertes. Consommations santé : seuils des contrôles (bons, pharmacie, plafond, provision, délais, actes). Modifiables avec le droit du domaine.", menu: false, branche: 'Santé' },
      { to: '/admin/settings/sante', droit: 'tarifs.view', label: 'Réglages Santé MINENE', icon: HeartPulse, description: "MINENE SANTÉ (Santé, IA et RC chef de famille) : prime et barème de soins de chaque formule, surprimes et âges, capitaux IA et RC, délais de carence, clause d'ajustement et répartition de la prime.", menu: false, branche: 'Santé' },
      { to: '/admin/settings/marques', droit: 'parametrage.update', label: 'Marques de véhicules', icon: Tag, description: 'Liste des marques proposées lors de la saisie du véhicule.', menu: false, branche: 'Automobile' },
      { to: '/admin/settings/flotte', droit: 'tarifs.view', label: 'Réductions flotte', icon: Truck, description: "Remise accordée automatiquement selon le nombre de véhicules d'un devis flotte, par compagnie.", menu: false, branche: 'Automobile' },
      { to: '/admin/settings/securite-routiere', droit: 'tarifs.view', label: 'Sécurité routière', icon: TrafficCone, description: 'Formules de la garantie des personnes transportées, par compagnie : capitaux et prime nette.', menu: false, branche: 'Automobile' },
      { to: '/admin/settings/regles-garanties', droit: 'tarifs.view', label: 'Règles des garanties', icon: Link2, description: "Liens entre garanties par compagnie : obligatoires, offertes ou à prime forfaitaire selon celles souscrites, exigées, exclues, non commercialisées dans une catégorie (tarif annoté NSIA). Les règles marquées « Barème » sont aussi appliquées par le calcul des primes (NSIA : défense-recours 4 240 F, bris de glace et recours anticipé offerts avec les dommages ou la collision).", menu: false, branche: 'Automobile' },
      { to: '/admin/settings/bareme-auto', droit: 'tarifs.view', label: 'Barème automobile', icon: Calculator, description: "Barème de chaque catégorie (RC par puissance et énergie, CEDEAO, recours, taux des dommages, du bris de glace, de l'incendie et du vol, primes minimums) et montants du moteur de chaque compagnie (surprimes remorque et matières inflammables, places transportées, FGA, défense-recours, taux et franchises AMSA et SUNU, grille vol et incendie de la catégorie 3).", menu: false, branche: 'Automobile' },
      { to: '/admin/settings/tarifs-directs', droit: 'tarifs.view', label: 'Tarifs à lecture directe', icon: Table2, description: "Primes toutes faites de chaque compagnie (NSIA : VP essence, VP diesel, TPC, TPM) par tranche et par durée, appliquées d'office aux offres cochées ; coefficients des contrats de moins d'un an.", menu: false, branche: 'Automobile' },
      { to: '/admin/settings/pool-tpv', droit: 'tarifs.view', label: 'Pool TPV (catégorie 204)', icon: Bus, description: "Tarif du Pool des transports publics de voyageurs (RC selon les places, Recours, fractions selon la durée, accessoires) et primes RC + Recours dues au Pool.", menu: false, branche: 'Automobile' },
      { to: '/admin/settings/depreciation', droit: 'tarifs.view', label: 'Dépréciation et âge des véhicules', icon: TrendingDown, description: "Tableau de la CIEAMI (valeur vénale proposée à la saisie, à l'import et au renouvellement) et garanties admises selon l'âge du véhicule (NSIA : tous risques de 0 à 5 ans, Auto Plus de 5 à 10 ans : cochée d'office à l'écran, âge minimum suivi par le calcul des primes).", menu: false, branche: 'Automobile' },
    ],
  },
  {
    id: 'listes',
    titre: 'Listes de référence',
    description: 'Les listes proposées dans les formulaires (clients, véhicules, zones).',
    items: [
      { to: '/admin/settings/vehicle-geo', droit: 'parametrage.update', label: 'Listes véhicules', icon: Car, description: "Genres, types, carrosseries, énergies et catégories de permis proposés à la saisie d'un véhicule." },
      { to: '/admin/settings/professions', droit: 'parametrage.update', label: 'Professions', icon: Briefcase, description: 'Professions proposées sur les fiches clients.' },
      { to: '/admin/settings/secteurs-activite', droit: 'parametrage.update', label: "Secteurs d'activité", icon: Factory, description: "Secteurs d'activité des entreprises clientes." },
      { to: '/admin/settings/types-souscripteur', droit: 'parametrage.update', label: 'Types de souscripteur', icon: UserPlus, description: 'Personne physique, entreprise, association…' },
      { to: '/admin/settings/types-assure', droit: 'parametrage.update', label: "Types d'assuré", icon: UserCheck, description: "Catégories de personnes ou de biens assurés." },
      { to: '/admin/settings/banques', droit: 'parametrage.update', label: 'Banques', icon: Banknote, description: "Banques proposées pour les chèques, virements et traites : caisse, échéanciers, reversements, paiements de commissions." },
    ],
  },
  {
    id: 'rapports',
    titre: 'Rapports & contrôle',
    description: 'États à produire, suivi de la conformité, sinistres et documents.',
    items: [
      { to: '/admin/reporting/cima', droit: 'reporting.view', label: 'États réglementaires CIMA', icon: FileSpreadsheet, description: "États officiels pour l'autorité de contrôle, la DGTCP et les commissaires aux comptes." },
      { to: '/admin/reporting/emissions', droit: 'reporting.view', label: 'Bordereau des émissions', icon: ScrollText, description: 'Polices émises par compagnie, par branche et par client.' },
      { to: '/admin/reporting/etats-decisionnels', droit: 'reporting.view', label: 'États de gestion', icon: BarChart3, description: 'Tableaux de suivi : émissions, commissions, encaissements.' },
      { to: '/admin/compliance', droit: 'audit.view', label: 'Conformité & audit', icon: BadgeCheck, description: "Agrément, garantie financière de 50 M FCFA et journal de toutes les opérations." },
      { to: '/user/claims', droit: 'sinistres.view', label: 'Suivi des sinistres', icon: AlertTriangle, description: 'Sinistres déclarés et gérés pour le compte des compagnies.' },
      { to: '/user/sante/consommations', droit: 'consommations.view', label: 'Consommations santé', icon: HeartPulse, description: "Droits, prestations, plafonds et soldes de chaque assuré d'après les relevés du gestionnaire ; statistiques, contrôles et détection des anomalies." },
      { to: '/user/rafas', droit: 'rafas.view', label: 'RAFAS - Régimes autofinancés', icon: HeartHandshake, description: "Conventions de régime autofinancé d'assurance santé : fonds et appels de fonds, honoraires et commission, effectifs et dépenses du gestionnaire, contrôles et rapport." },
      { to: '/user/documents', droit: 'documents.view', label: 'Documents (GED)', icon: FolderOpen, description: 'Pièces justificatives classées par client et par contrat.' },
      { to: '/user/archives', droit: 'devis.view', label: 'Archives', icon: Archive, description: 'Devis et contrats archivés.' },
    ],
  },
  {
    id: 'connexions',
    titre: 'Connexions aux compagnies',
    description: "La liaison directe d'OREOLE avec le système d'une compagnie.",
    items: [
      { to: '/admin/settings/passerelle-nsia', droit: 'nsia.view', label: 'Passerelle NSIA', icon: PlugZap, description: "Connexion à NSIA EVO : état, correspondances entre les listes OREOLE et les codes NSIA, référentiels NSIA (offres, garanties, champs) et journal de chaque échange." },
    ],
  },
  {
    id: 'acces',
    titre: 'Utilisateurs & sécurité',
    description: "Qui peut se connecter, ce que chacun a le droit de faire, et la trace de tout ce qui est fait.",
    items: [
      { to: '/admin/users', droit: 'users.view', label: 'Utilisateurs', icon: Users, description: 'Comptes, rôles attribués, droits effectifs, activation, mot de passe provisoire et activité récente.' },
      { to: '/admin/profiles', droit: 'roles.view', label: 'Rôles', icon: UserCog, description: 'Rôles (Direction, Gestionnaire, Agent de saisie…) : création, activation et droits accordés par module.' },
      { to: '/admin/roles-permissions', droit: 'roles.view', label: 'Droits', icon: KeyRound, description: "Catalogue des actions contrôlées par module, rôles qui les accordent, motif obligatoire et séparation des tâches." },
      { to: '/admin/audit', droit: 'audit.view', label: "Journal d'audit", icon: ScrollText, description: "Qui a fait quoi, quand, sur quel objet, avec quel résultat et quelles valeurs avant / après." },
    ],
  },
];

// Premier écran d'administration permis par les droits (peut : fonction de AuthContext) ; à défaut le guide ou une page
// de l'espace Production rangée dans ce menu, sinon le cockpit
export const premierEcranAdmin = (peut) => {
  const permis = ADMIN_MENU.flatMap((g) => g.items).filter((i) => i.menu !== false && peut(i.droit));
  const ecran = permis.find((i) => i.to.startsWith('/admin') && i.to !== '/admin/guide') || permis[0];
  return ecran ? ecran.to : '/user/dashboard';
};

// Un écran est actif si l'adresse courante est la sienne (ou une de ses sous-pages)
export const estActif = (pathname, to) => pathname === to || pathname.startsWith(`${to}/`);

/** Entrée du menu active pour l'adresse : la sienne, ou un écran détaillé qu'elle regroupe (`inclut`). */
export const entreeActive = (pathname, item) => estActif(pathname, item.to) || (item.inclut || []).some((to) => estActif(pathname, to));
