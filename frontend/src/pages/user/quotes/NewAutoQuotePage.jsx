import React, { useState, useEffect, useMemo, useRef } from 'react';
import { confirmer } from '../../../utils/dialogue';
import { useSearchParams } from 'react-router-dom';
import { useNavigate } from '../../../utils/navigationDevis';
import { dataStore } from '../../../api/dataStore';
import { formatDate, joursAnneeDepuis, joursInclusifs } from '../../../utils/dateUtils';
import { quoteApi, customerApi, settingsApi, contractApi, brouillonApi, documentsAutoApi } from '../../../api/endpoints';
import { useToast } from '../../../context/ToastContext';
import {
  Car,
  Shield,
  Check,
  Calculator,
  ArrowRight,
  ArrowLeft,
  Percent,
  Clock,
  Award,
  Building2,
  Plus,
  UserPlus,
  Layers,
  Trash2,
  FileText,
  User,
  Zap,
  RotateCcw,
  Save,
  CheckCircle2,
  AlertCircle,
  X,
  Edit3,
  FileSpreadsheet,
  Paperclip,
} from 'lucide-react';
import { ViewQuoteModal } from './ViewQuoteModal';
import { GarantiesVehiculeFlotteModal } from './GarantiesVehiculeFlotteModal';
import { ImportFlotteModal } from './ImportFlotteModal';
import { Modal } from '../../../components/common/Modal';
import { LIBELLES_CHAMPS, PiecesVehiculeAuto, envoyerPiecesEnAttente, valeurLue } from './PiecesVehiculeAuto';
import { BandeauQuestionnaire, useQuestionnaireDevis } from './QuestionnaireDevis';
import {
  messageErreurDemandeEditionAttestation,
  telechargerDemandeEditionAttestationAuto,
} from '../../../utils/attestationAuto';
import { aLeDroit } from '../../../utils/droits';
import { StatusBadge } from '../../../components/common/StatusBadge';
import { TermeContratSelect } from '../../../components/common/TermeContratSelect';
import { DureeContratSelect } from '../../../components/common/DureeContratSelect';
import {
  DUREES_CONTRAT,
  ID_TERME_PAR_DEFAUT,
  dureeSelonTerme,
  libelleTerme,
  termeEtDureeEnregistres,
} from '../../../utils/termesContrat';
import { QuickAddClientModal } from '../clients/QuickAddClientModal';
import { sortUniqueBy, trierParLibelle } from '../../../utils/sortUtils';
import { AmountInput } from '../../../components/common/AmountInput';
import { DetailAccessoire } from '../../../components/common/DetailAccessoire';
import { CLASSES_SOCIOPROFESSIONNELLES, bnsDeclare, combinerReductions, plafonnerReductions, tauxClasse } from '../../../utils/bonusMalusAuto';
import {
  ageAdmisGarantie, ageRestreintGaranties, ageVehiculeAns, arrondirMontant, garantieNonAdmise, parametre, reglesInteractionsAuto, compagnieParDefaut,
} from '../../../utils/parametrage';
import {
  appliquerReglesGaranties,
  baseAccessoireAuto,
  calculerTotauxDevisAuto,
  cedeaoDansPrimeNette,
  estGarantieRc,
  estOffreVtc,
  extraireLigneCumul,
  ID_SOUS_GARANTIE_NSIA_AUTO_PLUS,
  ID_SOUS_GARANTIE_CEDEAO,
  noteCalculGarantie,
  primeNettePourTtc,
  reglesOffreVtc,
  sansGarantiesNonAdmises,
  TAUX_TAXE_AUTO,
  taxeAuto,
  ventilerPrimeFichier,
} from '../../../utils/tarificationAuto';
import {
  SECURITE_ROUTIERE,
  aDesSommes,
  decomposerFranchise,
  estSecuriteRoutiere,
  sansFormuleSecurite,
  suivreFormuleSecurite,
  texteFranchise,
  texteSommesGarantie,
} from '../../../utils/sommesGarantiesAuto';
import { EtatCotationNsia, PanneauCotationNsia, useCotationNsia } from './nsia/CotationNsia';
import { PanneauCotationFlotteNsia, useCotationFlotteNsia } from './nsia/CotationFlotteNsia';

// Références conformes Django std & CIMA pour fallback instantané si API indisponible
// Code branche CIMA (stdbranche) du produit Automobile : seules les catégories 2xx sont proposées
const BRANCHE_AUTOMOBILE = '200';

// Formules NSIA (TARIF TECK, BAOBAB, EBENE…) : grilles stdtarif rattachées à une catégorie CIMA
// par son code (201, 202…), proposées dans « Formules NSIA » (compagnie NSIA seulement) et non
// dans « Catégorie »
const estTarifSpecifique = (cat) => /^TARIF\b/i.test(String(cat?.libelle || '').trim());

// Usages « tracteur routier » (017, 020, 021, 022, 032) : RC du tracteur au moteur NSIA, sans tranche de charge utile
const USAGES_TRACTEUR_ROUTIER = ['017', '020', '021', '022', '032'];
// Genres d'un véhicule conçu pour le transport de marchandises (manuel NSIA v4, annexe : catégories 2 et 3)
const GENRES_UTILITAIRES = /camion|fourgon|tracteur\s*routier|semi-remorque/i;
// Moteur NSIA de la catégorie, à défaut de celui renvoyé avec le tarif (/api/tarif/, MoteurCalcul)
const MOTEUR_PAR_CATEGORIE = { 201: 'cat1', 212: 'cat1', 202: 'cat2', 203: 'cat3', 209: 'cat3', 205: 'cat5', 204: 'tpv' };

const DEFAULT_CATEGORIES = [
  { id: 13, code: '201', libelle: 'PROMENADE & AFFAIRES' },
  { id: 14, code: '202', libelle: 'TRANSPORT POUR PROPRE COMPTE' },
  { id: 15, code: '203', libelle: 'TRANSPORT PUBLIC DE MARCHANDISES' },
  { id: 16, code: '204', libelle: 'TRANSPORT PUBLIC DE VOYAGEURS' },
  { id: 22, code: '210', libelle: 'VÉHICULES SPÉCIAUX' },
];

const DEFAULT_USAGES = [
  { id: 1, code: '001', libelle: 'VEHICULE DE TOURISME' },
  { id: 2, code: '002', libelle: 'UTILITAIRE COMMERCIAL' },
  { id: 3, code: '003', libelle: 'TRANSPORT DE PERSONNEL' },
  { id: 4, code: '004', libelle: 'TAXIS URBAINS & GBAKA' },
  { id: 5, code: '005', libelle: 'AMBULANCE ET VEHICULE DE SECOURS' },
];

const DEFAULT_CARROSSERIES = [
  { id: 1, libelle: 'CAMIONNETTE' },
  { id: 2, libelle: 'BERLINE' },
  { id: 3, libelle: 'BREAK / STATION WAGON' },
  { id: 4, libelle: 'FOURGONNETTE' },
  { id: 5, libelle: 'TRACTEUR ROUTIER' },
  { id: 6, libelle: 'PICK-UP DOUBLE CABINE' },
  { id: 7, libelle: 'BENNE BASCULANTE' },
];

// Libellé de la durée (transmis dans details.dureeContrat) : « Divers » pour la durée du terme « Autre »
const libelleDuree = (idDuree) => DUREES_CONTRAT.find((d) => d.id === Number(idDuree))?.libelle || 'Divers';

const DEFAULT_SYSTEMES_SECURITE = [
  { id: 0, code: 0, libelle: 'AUCUN SYSTEME' },
  { id: 1, code: 1, libelle: 'ALARME' },
  { id: 2, code: 2, libelle: 'COUPE-CIRCUIT' },
  { id: 3, code: 3, libelle: 'TRACKING GPS' },
  { id: 4, code: 4, libelle: 'ALARME + GPS' },
];

const DEFAULT_MARQUES = [
  { id: 1, libelle: 'ALFA ROMEO' },
  { id: 2, libelle: 'TOYOTA' },
  { id: 3, libelle: 'RENAULT' },
  { id: 4, libelle: 'PEUGEOT' },
  { id: 5, libelle: 'MERCEDES-BENZ' },
  { id: 6, libelle: 'HYUNDAI' },
  { id: 7, libelle: 'NISSAN' },
  { id: 8, libelle: 'KIA' },
  { id: 9, libelle: 'MITSUBISHI' },
  { id: 10, libelle: 'VOLKSWAGEN' },
];

const DEFAULT_GENRES = [
  { id: 1, libelle: 'Véhicule Particulier (Tourisme)', coef: 1.0 },
  { id: 2, libelle: 'Camion', coef: 1.6 },
  { id: 3, libelle: 'Camionnette / Fourgon', coef: 1.25 },
  { id: 4, libelle: 'Tracteur Routier', coef: 1.8 },
  { id: 5, libelle: 'Deux / Trois Roues', coef: 0.8 },
];

const DEFAULT_TYPES_COMMERCIAUX = [
  { id: 1, libelle: 'Ambulance' },
  { id: 2, libelle: 'Véhicule de Société' },
  { id: 3, libelle: 'Usage Personnel & Trajets' },
  { id: 4, libelle: 'Taxi Urbain' },
  { id: 5, libelle: 'Transport Interurbain' },
];

const DEFAULT_CATEGORIES_PERMIS = [
  { id: 0, code: 'INFO_NON_DISPO', libelle: 'INFO NON DISPONIBLE' },
  { id: 1, code: 'A', libelle: 'PERMIS A (Motos)' },
  { id: 2, code: 'B', libelle: 'PERMIS B (Tourisme & Léger)' },
  { id: 3, code: 'BCDE', libelle: 'PERMIS BCDE (Tous Véhicules/Poids Lourds)' },
];

const DEFAULT_OFFRES = [
  { id: 1, code: 'TOUS_RISQUES', libelle: 'OFFRE AUTOMOBILE TOUS RISQUES' },
  { id: 2, code: 'TIERS_SIMPLE', libelle: 'OFFRE AU TIERS SIMPLE (RC SEULE)' },
  { id: 3, code: 'TIERS_COLLISION', libelle: 'OFFRE TIERS COMPLET (VOL + INCENDIE + BRIS)' },
];

// Tuiles financières du mode "Imposer la prime" : null = la tuile n'est pas saisie à la main et
// suit en temps réel le total calculé à partir des garanties. La taxe n'en fait pas partie : elle
// est toujours calculée, (prime nette + accessoire) × 14,5 % (taxeAuto).
const TUILES_NON_IMPOSEES = { fga: null, accessoire: null, pa: null, pn: null, ttc: null };

// Message d'erreur lisible d'un appel d'enregistrement (erreurs DRF ou OutputMessage des procédures)
// Message d'une procédure PL/pgSQL sans le préfixe « ERREUR: » ni le contexte technique
// (« fonction PL/pgsql sp_enregistrement_vehicule(integer, …), ligne 230 à RAISE »), ni sa ponctuation finale :
// il est repris dans une phrase qui a la sienne (« changer.. »)
const sansContexteSql = (texte) => String(texte || '')
  .replace(/^\s*(ERREUR|ERROR)\s*:\s*/i, '')
  .replace(/\s*:?\s*(fonction PL\/pgsql|PL\/pgSQL function|CONTEXTE?\s*:)[\s\S]*$/i, '')
  .replace(/[\s.!]+$/, '')
  .trim();

const messageEnregistrement = (e) => {
  const reponse = e?.response?.data;
  // Erreurs de validation Django ({ "Valeur accessoire": ["…"] }) : seuls les messages sont affichés
  const messagesValidation = reponse && typeof reponse === 'object'
    ? Object.values(reponse).flat(Infinity).filter((m) => typeof m === 'string').join(' ; ')
    : '';
  const detail = Array.isArray(reponse)
    ? reponse[0]?.OutputMessage
    : (reponse?.OutputMessage || reponse?.detail || messagesValidation
      || (reponse && typeof reponse === 'object' ? JSON.stringify(reponse) : null));
  return sansContexteSql(detail) || e?.message || 'erreur du serveur';
};

// Garanties d'un véhicule telles que le moteur CIMA les calcule (fn_garantie_offre)
const garantiesDepuisMoteur = (lignes, places = 5) => (lignes || [])
  .filter((item) => item.IdGarantie !== 0 && item.LibelleSousGarantie)
  .map((item) => ({
    id_garantie: item.IdSousGarantie || item.IdGarantie,
    code: `GAR_${item.IdSousGarantie || item.IdGarantie}`,
    nom: item.LibelleSousGarantie,
    acquise: Boolean(item.Acquise ?? true),
    // Acquise au barème : une garantie décochée ensuite (âge du véhicule, choix de l'utilisateur)
    // fait corriger le devis enregistré
    acquiseBareme: Boolean(item.Acquise ?? true),
    capital: item.Capital ? `${Number(item.Capital).toLocaleString('fr-FR')} F` : 'Néant',
    capitalDeces: Number(item.CapitalDeces || 0),
    capitalIpp: Number(item.CapitalIpp || 0),
    capitalFt: Number(item.CapitalFt || 0),
    franchise: item.TexteFranchise || (item.Franchise ? `${item.Franchise} F` : 'Néant'),
    formule: item.Formule || 'CIMA Standard',
    place: item.NombrePlace || places || 5,
    primeAnnuelle: Number(item.PrimeAnnuelle || 0),
    primeNette: Number(item.PrimeNette || 0),
    taxe: Number(item.Taxe || 0),
    primeNetteOrigine: Number(item.PrimeNette || 0),
    is_new_garantie: false,
  }));

// Garanties réellement enregistrées d'un véhicule (stddevisdetgarantie)
const garantiesDepuisDevis = (lignes, places = 5) => (lignes || []).map((g) => ({
  id_garantie: g.IdGarantie,
  code: `GAR_${g.IdGarantie}`,
  nom: g.libellegarantie || `Garantie #${g.IdGarantie}`,
  acquise: Boolean(g.Acquise),
  capital: Number(g.Capital) ? `${Number(g.Capital).toLocaleString('fr-FR')} F` : 'Néant',
  capitalDeces: Number(g.deces || 0),
  capitalIpp: Number(g.ipp || 0),
  capitalFt: Number(g.fraismed || 0),
  franchise: g.TexteFranchise || 'Néant',
  formule: 'CIMA Standard',
  place: places || 5,
  primeAnnuelle: Number(g.primeannuelle || 0),
  primeNette: Number(g.PrimeNette || 0),
  taxe: Number(g.taxe || 0),
  primeNetteOrigine: Number(g.PrimeNette || 0),
  is_new_garantie: false,
}));

// Champs d'un véhicule transmis à sp_creation_devis : un véhicule de flotte n'est renvoyé à
// l'enregistrement que si l'un d'eux a changé (ses primes enregistrées sont sinon conservées)
const CHAMPS_VEHICULE = [
  'idTarif', 'codeUsage', 'idCarrosserie', 'idOffre', 'codeCarburant', 'codeAlarme', 'codeFormuleSecuriteRoutiere',
  'idOptionAssistance', 'idMarque', 'idGenreVehicule', 'typeCommercial', 'remorqueAttelee', 'modeleVehicule',
  'puissanceFiscale', 'chargeUtile', 'nombrePlace', 'valeurNeuf', 'valeurVenale', 'valeurAccessoire', 'immatriculation',
  'numeroCarteBrune', 'numeroChassis', 'numeroMoteur', 'dateMec', 'carburantAutreMatiere', 'transportEleves',
  'transportEmployes', 'transportPassagerSupplementaire', 'nsiaAutoPlus', 'dateIncorporation',
];
const empreinteVehicule = (v) => JSON.stringify(CHAMPS_VEHICULE.map((champ) => {
  const valeur = v?.[champ];
  if (typeof valeur === 'boolean') return valeur;
  if (typeof valeur === 'number') return valeur;
  return String(valeur ?? '').trim().toUpperCase();
}));

// Saisie d'une garantie ajoutée (devis mono) ; texte_franchise et taux_taxe viennent du calcul de ses primes
const FORMULAIRE_GARANTIE_VIDE = {
  capital: '0',
  prime_annuelle: '0',
  prime_nette: '0',
  montant_franchise: '0',
  taux_franchise: '0',
  franchise_minimum: '0',
  franchise_maximum: '0',
  capital_deces: '0',
  capital_ipp: '0',
  capital_ft: '0',
  reduction_commerciale: '0',
  reduction_bns: '0',
  acquise: true,
  texte_franchise: '',
  taux_taxe: null,
};

// Avenant de renouvellement (stdavenant, code REN) : la valeur vénale suit le tableau de dépréciation
const ID_AVENANT_RENOUVELLEMENT = 2;

// Ordre des écrans (numéros internes : 1 contrat, 2 véhicule, 3 offre et décompte, 4 client) : le client d'abord, pour
// que le BNS et le prix NSIA du décompte soient ceux du souscripteur ; le devis s'enregistre au décompte
const ETAPE_CLIENT = 4;
const ORDRE_ETAPES = [
  { stepNum: ETAPE_CLIENT, label: 'CLIENT' },
  { stepNum: 1, label: 'CONTRAT' },
  { stepNum: 2, label: 'VÉHICULE' },
  { stepNum: 3, label: 'OFFRE & DÉCOMPTE' },
];

// Clé des garanties personnalisées du véhicule saisi à l'écran Véhicule, pas encore dans la flotte
const CLE_SAISIE = '__saisie__';

// Garanties personnalisées envoyées à /api/garantiesvehiculeflotte/ : une garantie décochée est
// omise (le serveur additionne toutes les lignes d'un véhicule, acquises ou non). Prime imposée
// (saisie à la main dans « Garanties de l'offre », comme estImposee de la fenêtre) : gardée telle
// quelle par le serveur, sans réduction flotte
const listeGarantiesVehicule = (garanties) => garanties
  .filter((g) => g.acquise)
  .map((g) => ({
    id_garantie: Number(g.id_garantie),
    prime_annuelle: Math.round(Number(g.primeAnnuelle) || 0),
    prime_nette: Math.round(Number(g.primeNette) || 0),
    capital: g.is_new_garantie ? Number(g.capitalMontant) || 0 : null,
    imposee: !g.is_new_garantie && !g.primeAvantRegle && g.primeNetteRef !== undefined
      && (Number(g.primeNette) !== Number(g.primeNetteRef) || Number(g.primeAnnuelle) !== Number(g.primeAnnuelleRef)),
  }));

// Date AAAA-MM-JJ affichée JJ/MM/AAAA
const dateFrIso = (iso) => String(iso || '').slice(0, 10).split('-').reverse().join('/');

// Formateur DD-MM-YYYY pour Django
const toDmy = (dStr) => {
  if (!dStr) return '';
  if (dStr.includes('-') && dStr.split('-')[0].length === 4) {
    const [y, m, d] = dStr.split('-');
    return `${d}-${m}-${y}`;
  }
  return dStr.replace(/\//g, '-');
};

export const NewAutoQuotePage = () => {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const incorporationParam = searchParams.get('incorporation') === '1';
  const { success, error: toastError, info, warning } = useToast();

  // Devis d'incorporation dans une flotte (page Incorporation, ou devis INC rouvert depuis le registre) : période
  // fixée (date d'incorporation, échéance du contrat principal) et tarification au prorata des jours restants, ou
  // affaire forfaitaire : prime annuelle sans prorata, prime nette du fichier Excel reprise telle quelle
  const idDevisEdite = searchParams.get('edit');
  const [incorporation, setIncorporation] = useState(null);
  const enIncorporation = incorporationParam || Boolean(incorporation);
  const forfaitIncorporation = Boolean(incorporation?.Forfaitaire);
  useEffect(() => {
    if (!idDevisEdite) {
      setIncorporation(null);
      return undefined;
    }
    let actif = true;
    contractApi.lireDevisIncorporation(idDevisEdite)
      .then((r) => { if (actif) setIncorporation(r?.Incorporation ? r : null); })
      .catch(() => { if (actif) setIncorporation(null); });
    return () => { actif = false; };
  }, [idDevisEdite]);
  // Véhicules déjà assurés par la flotte à la date d'incorporation (demande du 2026-12-03 : « le véhicule incorporé à une
  // flotte doit figurer dans la liste de cette flotte ») : montrés avant les véhicules incorporés, en lecture seule, ni
  // renvoyés à l'enregistrement ni facturés
  const [flotteAssuree, setFlotteAssuree] = useState([]);
  const idDevisIncorporation = incorporation?.IdDevis;
  const dateIncorporationEnregistree = incorporation?.DateEffet;
  useEffect(() => {
    setFlotteAssuree([]);
    if (!idDevisIncorporation) return undefined;
    let actif = true;
    contractApi.vehiculesAssuresIncorporation(idDevisIncorporation)
      .then((v) => { if (actif) setFlotteAssuree(v); })
      .catch(() => { if (actif) setFlotteAssuree([]); });
    return () => { actif = false; };
  }, [idDevisIncorporation, dateIncorporationEnregistree]);
  // Flotte, véhicules incorporés le même jour à des dates différentes (demande du 2026-12-22) : un devis d'incorporation par date
  // (un avenant n'a qu'une date d'effet). Chaque véhicule a sa date dans la liste et rejoint à l'enregistrement le devis de sa date ;
  // les autres devis en cours de la police sont rappelés sous le bandeau
  const idContratIncorporation = incorporation?.IdContrat;
  const [devisAutresDates, setDevisAutresDates] = useState([]);
  const chargerDevisAutresDates = async () => {
    if (!idContratIncorporation || !idDevisIncorporation) {
      setDevisAutresDates([]);
      return;
    }
    try {
      const reponse = await contractApi.preparerIncorporation(idContratIncorporation);
      setDevisAutresDates((reponse?.DevisEnCours || []).filter((d) => Number(d.IdDevis) !== Number(idDevisIncorporation)));
    } catch {
      setDevisAutresDates([]);
    }
  };
  useEffect(() => {
    chargerDevisAutresDates();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [idContratIncorporation, idDevisIncorporation]);
  const cleImmatriculation = (valeur) => String(valeur || '').replace(/[^A-Za-z0-9]/g, '').toUpperCase();

  // Navigation étapes : 1 = CONTRAT, 2 = VÉHICULE, 3 = OFFRE & DÉCOMPTE, 4 = CLIENT/ASSURÉ/CONDUCTEUR (montrées dans
  // l'ordre de ORDRE_ETAPES : client, contrat, véhicule, offre)
  const [step, setStep] = useState(ETAPE_CLIENT);
  const [createdQuote, setCreatedQuote] = useState(null);
  const [loadingCalculation, setLoadingCalculation] = useState(false);

  // Données de référence
  const [clients, setClients] = useState([]);
  const [companies, setCompanies] = useState(() => dataStore.getActiveCompanies('Auto'));
  const [categories, setCategories] = useState(DEFAULT_CATEGORIES);
  const [usages, setUsages] = useState(DEFAULT_USAGES);
  const [carrosseries, setCarrosseries] = useState(DEFAULT_CARROSSERIES);
  const [marques, setMarques] = useState(DEFAULT_MARQUES);
  const [genres, setGenres] = useState(DEFAULT_GENRES);
  const [systemesSecurite, setSystemesSecurite] = useState(DEFAULT_SYSTEMES_SECURITE);
  const [typesVehicules, setTypesVehicules] = useState(DEFAULT_TYPES_COMMERCIAUX);
  const [categoriesPermis, setCategoriesPermis] = useState(DEFAULT_CATEGORIES_PERMIS);
  const [offresList, setOffresList] = useState(DEFAULT_OFFRES);
  const [sousGarantiesAll, setSousGarantiesAll] = useState([]);
  const [formulesSecurite, setFormulesSecurite] = useState([
    { code: 'AUCUNE', libelle: 'AUCUNE FORMULE' },
    { code: 'STD', libelle: 'SECURITE ROUTIERE STANDARD' },
    { code: 'CONFORT', libelle: 'SECURITE ROUTIERE CONFORT (Plafond 1M)' },
  ]);
  const [formulesAssistance, setFormulesAssistance] = useState([
    { id: 0, libelle: 'AUCUNE OPTION' },
    { id: 1, libelle: 'ASSISTANCE CLASSIC (Remorquage 50km)' },
    { id: 2, libelle: 'ASSISTANCE CONFORT (+ Véhicule relais)' },
  ]);

  // Modal ajouts
  const [isQuickAddClientOpen, setIsQuickAddClientOpen] = useState(false);
  const [isAddMarqueModalOpen, setIsAddMarqueModalOpen] = useState(false);
  const [newMarqueInput, setNewMarqueInput] = useState('');
  const [isAddGarantieModalOpen, setIsAddGarantieModalOpen] = useState(false);
  const [selectedSousGarantieId, setSelectedSousGarantieId] = useState('');
  const [newGarantieForm, setNewGarantieForm] = useState(FORMULAIRE_GARANTIE_VIDE);
  // Calcul des primes de la garantie choisie : { enCours, note } ; seul le dernier calcul demandé est appliqué
  const [calculGarantieAjoutee, setCalculGarantieAjoutee] = useState(null);
  const dernierCalculGarantieRef = useRef(0);

  // ----------------------------------------------------
  // ÉCRAN 1 : CONTRAT
  // ----------------------------------------------------
  const [typeContrat, setTypeContrat] = useState('MONO'); // 'MONO' | 'FLOTTE'
  const [numeroPoliceCompagnie, setNumeroPoliceCompagnie] = useState('');
  const [compagnieId, setCompagnieId] = useState(() => compagnieParDefaut(1));
  const [compagnie, setCompagnie] = useState(() => companies[0]?.nom || 'AXA ASSURANCES');
  const [categorieId, setCategorieId] = useState(1);
  const [categorieContrat, setCategorieContrat] = useState('PROMENADE ET AFFAIRES');
  const [usageId, setUsageId] = useState(1);
  const [usageVehicule, setUsageVehicule] = useState('VEHICULE DE TOURISME');
  const [carrosserieId, setCarrosserieId] = useState(1);
  const [carrosserie, setCarrosserie] = useState('CAMIONNETTE');
  const [reductionCommerciale, setReductionCommerciale] = useState(0);
  // Réduction commerciale maximale : Administration > Le cabinet & règles de gestion (35 % à l'origine, comme URANUS)
  const reductionMaxAuto = parametre('devis.reduction_max_auto', 35);
  const [bonusMalus, setBonusMalus] = useState(0);
  // NSIA (manuel tarifaire v4) : statut socioprofessionnel du conducteur habituel, sinistres de l'année écoulée
  const [classeSocio, setClasseSocio] = useState('');
  const [sinistresResponsables, setSinistresResponsables] = useState('');
  const [sinistresPartages, setSinistresPartages] = useState('');
  const [coefficientPrecedent, setCoefficientPrecedent] = useState('');
  const [flotteVehiculesMoyen, setFlotteVehiculesMoyen] = useState('');
  const [flotteSinistres, setFlotteSinistres] = useState('');
  const [flotteSp, setFlotteSp] = useState('');
  const [termeContrat, setTermeContrat] = useState(libelleTerme(ID_TERME_PAR_DEFAUT));
  const [termeId, setTermeId] = useState(ID_TERME_PAR_DEFAUT);

  // Détection dynamique OREOLE selon la Compagnie (NSIA id=1 ou nom contient NSIA)
  const isNsiaCompany = useMemo(() => {
    return Number(compagnieId) === 1 || (compagnie && compagnie.toUpperCase().includes('NSIA'));
  }, [compagnieId, compagnie]);
  // Tarif annoté NSIA (catégories 2, 3 et 8) : surprime remorque « sauf tracteur routier » ; la remorque attelée d'un
  // tracteur routier n'est donc ni tarifée ni enregistrée
  const tracteurSansSurprimeRemorque = (genre) => Boolean(isNsiaCompany) && /tracteur\s*routier/i.test(String(genre || ''));

  // Détection dynamique OREOLE selon la Catégorie / Tarif CIMA
  const transportCompteAssure = useMemo(() => {
    return Boolean(categorieContrat && categorieContrat.toUpperCase().includes("TRANSPORT POUR LE COMPTE DE L'ASSURE"));
  }, [categorieContrat]);

  const transportPublicMarchandise = useMemo(() => {
    return Boolean(categorieContrat && (categorieContrat.toUpperCase().includes('TRANSPORT PUBLIC DE MARCHANDISES') || categorieContrat.toUpperCase().includes('TPM')));
  }, [categorieContrat]);

  const todayStr = useMemo(() => new Date().toISOString().split('T')[0], []);
  // Date d'émission : toujours la date du jour, jamais saisie (le serveur l'impose aussi)
  const dateEmission = todayStr;
  const [dateEffet, setDateEffet] = useState(todayStr);
  const [dureeId, setDureeId] = useState(4); // 1: 1M, 2: 3M, 3: 6M, 4: 12M, 5: libre (terme « Autre »)
  const [dureeContrat, setDureeContrat] = useState('Annuelle');
  const [customDateExpiration, setCustomDateExpiration] = useState('');
  const [dateExpirationIncorporation, setDateExpirationIncorporation] = useState('');

  // Calcul dynamique de la Date d'expiration selon Date Effet + Durée
  const calculatedDateExpiration = useMemo(() => {
    if (!dateEffet) return '';
    if (Number(dureeId) === 5) {
      return customDateExpiration || '';
    }
    const d = new Date(dateEffet);
    let monthsToAdd = 12;
    if (Number(dureeId) === 1) monthsToAdd = 1;
    else if (Number(dureeId) === 2) monthsToAdd = 3;
    else if (Number(dureeId) === 3) monthsToAdd = 6;
    else if (Number(dureeId) === 4) monthsToAdd = 12;
    d.setMonth(d.getMonth() + monthsToAdd);
    d.setDate(d.getDate() - 1);
    return d.toISOString().split('T')[0];
  }, [dateEffet, dureeId, customDateExpiration]);

  const effectiveDateExpiration = enIncorporation
    ? (incorporation?.DateExpiration || dateExpirationIncorporation || customDateExpiration || calculatedDateExpiration)
    : Number(dureeId) === 5 ? (customDateExpiration || calculatedDateExpiration) : calculatedDateExpiration;
  // Incorporation : date au choix, seule l'échéance est figée ; durée et prorata suivent la date affichée
  const joursCouverts = joursInclusifs(dateEffet, effectiveDateExpiration);
  const joursAnneeCouverte = joursAnneeDepuis(dateEffet);
  const prorataIncorporation = Math.min(1, joursCouverts / joursAnneeCouverte);

  // ----------------------------------------------------
  // ÉCRAN 2 : VÉHICULE & FLOTTE
  // ----------------------------------------------------
  const [energieId, setEnergieId] = useState(1); // stdenergie : 1 Essence, 2 Diésel, 3 Électrique, 4 Hybride
  const [energie, setEnergie] = useState('Essence');
  const [systemeSecuriteId, setSystemeSecuriteId] = useState(1);
  const [systemeSecurite, setSystemeSecurite] = useState('ALARME');
  const [formuleSecuriteCode, setFormuleSecuriteCode] = useState('AUCUNE');
  const [formuleAssistanceId, setFormuleAssistanceId] = useState(0);
  const [marqueId, setMarqueId] = useState(1);
  const [marqueVehicule, setMarqueVehicule] = useState('ALFA ROMEO');
  const [genreId, setGenreId] = useState(1);
  const [genreVehicule, setGenreVehicule] = useState('Véhicule Particulier (Tourisme)');
  const [typeCommercial, setTypeCommercial] = useState('Usage Personnel & Trajets');
  const [remorqueAttelee, setRemorqueAttelee] = useState(false);
  const [modeleVehicule, setModeleVehicule] = useState('');
  const [puissanceFiscale, setPuissanceFiscale] = useState(7);
  const [chargeUtile, setChargeUtile] = useState(0);
  const [nombrePlace, setNombrePlace] = useState(5);
  const [valeurNeuf, setValeurNeuf] = useState(0);
  const [valeurVenale, setValeurVenale] = useState(0);
  // Valeur vénale du tableau de dépréciation (CIEAMI, Administration > Dépréciation des véhicules) :
  // proposée tant que le producteur n'a pas saisi la sienne (véhicule rouvert : valeur enregistrée gardée ; au
  // renouvellement elle suit le tableau, sauf si une autre valeur a été saisie dans le devis)
  const [valeurVenaleTableau, setValeurVenaleTableau] = useState(null);
  const [valeurVenaleSaisie, setValeurVenaleSaisie] = useState(false);
  const [valeurAccessoire, setValeurAccessoire] = useState(0);
  const [immatriculation, setImmatriculation] = useState('');
  const [numeroCarteBrune, setNumeroCarteBrune] = useState('');
  const [numeroChassis, setNumeroChassis] = useState('');
  const [numeroMoteur, setNumeroMoteur] = useState('');
  const [dateMec, setDateMec] = useState('2020-01-01');
  // Pièces du véhicule mono (carte grise, visite technique, preuve de paiement) choisies avant le premier
  // enregistrement du devis : jointes au devis dès qu'il est enregistré (PiecesVehiculeAuto)
  const [piecesEnAttente, setPiecesEnAttente] = useState([]);
  // Flotte (demande du 2026-12-09) : pièces de chaque véhicule, par clé du véhicule dans la liste (CLE_SAISIE pour le véhicule en
  // cours de saisie), jointes à l'enregistrement de la flotte ; pièces enregistrées de tout le devis (décompte par véhicule)
  const [piecesFlotte, setPiecesFlotte] = useState({});
  const [piecesFlotteEnregistrees, setPiecesFlotteEnregistrees] = useState([]);
  // Pièces d'un véhicule de la liste, consultées depuis son décompte : { cle, immat, cible }
  const [piecesVehiculeVues, setPiecesVehiculeVues] = useState(null);
  // Clé du véhicule en cours de saisie (pas encore ajouté à la liste) : il la garde à son ajout, avec ses pièces
  const [clePiecesSaisie, setClePiecesSaisie] = useState(() => `p${Date.now()}`);
  // Nouveau véhicule de flotte : champs de la carte grise vidés à chaque ajout (demande du 2026-12-17) ; {} = aucune valeur de
  // départ à remplacer d'office, seul un champ vide est rempli par la pièce lue
  const departFlotteRef = useRef(null);
  // Véhicule dont les pièces sont affichées : une lecture terminée après un changement de véhicule ne remplit pas la saisie
  const clePiecesAfficheeRef = useRef(null);

  // Checkboxes techniques métier OREOLE
  const [carburantAutreMatiere, setCarburantAutreMatiere] = useState(false);
  const [transportEleves, setTransportEleves] = useState(false);
  const [transportEmployes, setTransportEmployes] = useState(false);
  const [transportPassagerSupplementaire, setTransportPassagerSupplementaire] = useState(false);
  const [nsiaAutoPlus, setNsiaAutoPlus] = useState(false);

  // Gestion Parc Flotte Automobile. Vide au départ : les véhicules sont ceux ajoutés à la saisie
  // ou ceux du devis rouvert (enregistre: true, seuls à exister en base). Les deux véhicules
  // fictifs d'exemple portaient les ids 101/102 : les retirer supprimait en base les détails
  // 101/102 d'un autre devis (annulationsaisievehicule).
  const [flotteVehicules, setFlotteVehicules] = useState([]);
  const [editingFlotteIndex, setEditingFlotteIndex] = useState(null);

  // ----------------------------------------------------
  // ÉCRAN 3 : OFFRE, GARANTIES & IMPOSITION DES PRIMES
  // ----------------------------------------------------
  // idoffre=1 n'existe pas en base (idoffre=2 = "OFFRE AUTOMOBILE TOUS RISQUES") :
  // ce décalage entre l'id et le libellé par défaut faisait que le calcul partait
  // toujours sur une offre inexistante tant que l'utilisateur ne rouvrait pas
  // manuellement le menu déroulant pour resélectionner la même offre affichée.
  const [offreId, setOffreId] = useState(2);
  const [offreSelectionnee, setOffreSelectionnee] = useState('OFFRE AUTOMOBILE TOUS RISQUES');
  // Offres proposées pour le véhicule, comme dans URANUS : celles de sa catégorie
  // (fn_liste_offre_produit) - { idTarif, liste } - et, pour les signaler, celles que la
  // compagnie a paramétrées (stdoffregarantie) - Map id → nombre de garanties
  const [offresCategorie, setOffresCategorie] = useState(null);
  const [offresCompagnie, setOffresCompagnie] = useState(null);
  // Vrai quand l'utilisateur vient de changer de catégorie : l'offre suit alors la nouvelle liste
  const offreASuivreCategorieRef = useRef(false);
  // Dernière offre choisie dans chaque catégorie (id de catégorie → id d'offre), reprise au retour
  const offreParCategorieRef = useRef(new Map());
  const [isEditingPrimes, setIsEditingPrimes] = useState(false); // Mode "Imposer la prime"
  // Primes imposées validées par le bouton "Enregistrer" : elles restent appliquées (totaux et
  // enregistrement du devis) une fois la saisie terminée, jusqu'à un "Recalculer CIMA".
  const [primesImposees, setPrimesImposees] = useState(false);
  const impositionActive = isEditingPrimes || primesImposees;
  const [deletedGaranties, setDeletedGaranties] = useState([]);
  // true dès que les garanties réellement enregistrées d'un devis existant (stddevisdetgarantie)
  // ont été chargées : empêche le recalcul automatique silencieux d'écraser ces valeurs
  // (l'utilisateur reste libre de forcer un recalcul via le bouton "Recalculer CIMA").
  const garantiesChargeesDuDevisRef = useRef(false);
  // Recalcul des garanties demandé sans changement des données du moteur (réduction ramenée au maximum)
  const [relanceCalcul, setRelanceCalcul] = useState(0);

  // Tableau des garanties interactives avec inline editing et suppressions.
  // Vide au départ : les garanties viennent uniquement de l'offre (moteur CIMA / stdoffregarantie)
  // ou du devis rouvert - plus de liste figée avec des primes fictives.
  const [garanties, setGaranties] = useState([]);
  // Garanties affichées, lues après un appel au serveur (choisirFormuleSecurite)
  const garantiesCourantesRef = useRef(garanties);
  useEffect(() => { garantiesCourantesRef.current = garanties; }, [garanties]);
  const dernierChoixFormuleRef = useRef(0);
  // Garanties non admises pour l'âge du véhicule que l'utilisateur a cochées quand même : un
  // recalcul du barème ne les décoche plus
  const garantiesAccordeesRef = useRef(new Set());

  // Tuiles financières éditables en mode Imposition
  const [editedExtras, setEditedExtras] = useState(TUILES_NON_IMPOSEES);

  // Tarif à lecture directe de la compagnie (Administration > Réglages Automobile > Tarifs à lecture directe) :
  // ligne de grille applicable au véhicule, à l'offre et à la durée (POST /api/auto/tarif-direct/). Appliquée d'office
  // à un nouveau devis ; un devis rouvert ou renouvelé garde ses montants tant que l'utilisateur ne l'applique pas.
  // Une garantie retirée, décochée, ajoutée ou dont la prime est saisie suspend la grille (retour au barème).
  const [tarifDirect, setTarifDirect] = useState(null);
  const [choixTarifDirect, setChoixTarifDirect] = useState({ idLigne: null, actif: true, suspendu: false });
  // Prix rendu par NSIA EVO pour ce devis (nsia/CotationNsia.jsx, plus bas) : « NSIA fait la loi », il remplace le barème,
  // le tarif à lecture directe et toute imposition ; null tant que NSIA n'a pas coté la saisie (panne : barème OREOLE)
  const [montantsNsia, setMontantsNsia] = useState(null);
  const nsiaApplique = typeContrat !== 'FLOTTE' && Boolean(montantsNsia);
  const [tarifDirectParDefaut] = useState(() => {
    const parametres = new URLSearchParams(window.location.search);
    return !parametres.get('edit') && parametres.get('renouvellement') !== '1';
  });
  // Sécurité routière ajoutée à l'offre par la formule choisie : la grille ne la comprend pas, le devis est calculé au barème
  const securiteAjoutee = garanties.some((g) => g.ajoutFormule && g.acquise);
  const tarifDirectActif = typeContrat !== 'FLOTTE' && Boolean(tarifDirect) && !securiteAjoutee && !montantsNsia
    && (choixTarifDirect.idLigne === tarifDirect.IdLigne ? choixTarifDirect.actif : tarifDirectParDefaut);
  const choisirTarifDirect = (actif) => {
    if (!tarifDirect) return;
    setChoixTarifDirect({ idLigne: tarifDirect.IdLigne, actif, suspendu: false });
    if (actif) {
      if (securiteAjoutee) {
        choisirFormuleSecurite('AUCUNE');
        info('Formule de Sécurité routière retirée : elle n\'est pas comprise dans ce tarif.');
      }
      // La grille remplace les primes imposées à la main
      setIsEditingPrimes(false);
      setPrimesImposees(false);
      setEditedExtras(TUILES_NON_IMPOSEES);
    }
  };

  // Ligne cumul (IdGarantie = 0) renvoyée par fn_garantie_offre : accessoire (fn_get_accessoire,
  // fonction de la tranche de prime nette) et taxe sur accessoire - introuvables autrement côté écran.
  const [ligneCumul, setLigneCumul] = useState(null);
  // Motif du refus de l'offre choisie (offre VTC : durée, âge du véhicule)
  const [refusOffre, setRefusOffre] = useState('');
  // Numéro du dernier calcul de garanties lancé (handleRecalculateApi)
  const dernierCalculRef = useRef(0);
  // Totaux réellement enregistrés d'un devis rouvert en édition (stddevis) : URANUS affiche ces
  // montants tels quels (primes imposées comprises) tant que les garanties ne sont pas modifiées.
  const [totauxEnregistres, setTotauxEnregistres] = useState(null);
  const garantiesEnregistreesRef = useRef(null);
  // Devis rouvert : numéro et primes imposées (flotte remise à la règle de calcul à l'édition, enregistrerFlotte)
  const devisRouvertRef = useRef(null);

  // Accessoire de la prime nette réellement retenue à l'écran. La ligne cumul du moteur ne vaut
  // que pour l'offre complète (et n'existe pas pour un devis rouvert) : dès que des garanties sont
  // décochées, retirées, ajoutées ou leurs primes imposées, l'accessoire suit la tranche de la
  // nouvelle prime nette (fn_get_accessoire, comme à l'enregistrement). Flotte : l'accessoire est
  // calculé à l'enregistrement sur le total du devis. Prime nette saisie dans sa tuile (« Imposer la
  // prime ») : l'accessoire suit la tranche de cette prime, sauf accessoire saisi lui aussi.
  const pnSaisie = impositionActive && editedExtras.pn != null && editedExtras.pn !== '' ? Number(editedExtras.pn) : null;
  const baseAccessoire = useMemo(() => {
    if (pnSaisie === null) return baseAccessoireAuto(garanties);
    const totaux = calculerTotauxDevisAuto({ garanties });
    return pnSaisie + totaux.cedeao + totaux.fga;
  }, [garanties, pnSaisie]);
  const [accessoireGaranties, setAccessoireGaranties] = useState(null);
  useEffect(() => {
    if (typeContrat === 'FLOTTE' || !offreId || !compagnieId || !dateEffet || baseAccessoire <= 0) return undefined;
    let actif = true;
    const timer = setTimeout(() => {
      quoteApi.calculerAccessoireAuto({ primeNette: baseAccessoire, idOffre: offreId, idCompagnie: compagnieId, dateEffet, dateExpiration: effectiveDateExpiration })
        .then((acc) => { if (actif) setAccessoireGaranties({ base: baseAccessoire, ...acc }); })
        .catch((e) => console.warn("Accessoire indisponible : celui du moteur est conservé", e));
    }, 300);
    return () => { actif = false; clearTimeout(timer); };
  }, [typeContrat, baseAccessoire, offreId, compagnieId, dateEffet, effectiveDateExpiration]);

  // Calcul financier aligné sur URANUS (voir utils/tarificationAuto) : le moteur CIMA a déjà
  // appliqué réduction commerciale, BNS et prorata. La taxe n'est jamais saisie : (prime nette +
  // accessoire) × 14,5 %, recalculée à chaque modification, et la TTC suit ; une TTC saisie fait
  // déduire la prime nette. Taux : celui que la base applique à l'accessoire (fn_get_taux_taxe).
  const tauxTaxe = accessoireGaranties?.taux || TAUX_TAXE_AUTO;
  const calculFinancier = useMemo(() => {
    const vehiculesCount = typeContrat === 'FLOTTE' ? Math.max(1, flotteVehicules.length) : 1;
    const estSaisi = (champ) => !nsiaApplique && impositionActive && editedExtras[champ] != null && editedExtras[champ] !== '';
    const imposer = (champ, valeurCalculee) => (estSaisi(champ) ? Number(editedExtras[champ]) : valeurCalculee);

    // Accessoire et taxe sur accessoire : ceux de la prime nette affichée une fois connus, sinon
    // ceux du moteur (ou le dernier connu, pour un devis rouvert dont le moteur n'a pas tourné)
    const cumulAccessoire = (typeContrat !== 'FLOTTE' && accessoireGaranties?.base === baseAccessoire && accessoireGaranties)
      || ligneCumul
      || (typeContrat !== 'FLOTTE' ? accessoireGaranties : null);

    // Tarif à lecture directe appliqué : ses montants tels que publiés par la compagnie. Sinon, devis rouvert et
    // garanties intactes : on reprend exactement les totaux enregistrés
    const base = nsiaApplique
      ? {
        // Prime annuelle : la prime nette NSIA sur un an, sinon celle du barème (NSIA ne la donne pas)
        pa: Number(dureeId) === 4 ? montantsNsia.pn
          : calculerTotauxDevisAuto({ garanties, ligneCumul: cumulAccessoire, vehiculesCount, tauxTaxe }).pa,
        pn: montantsNsia.pn, taxe: montantsNsia.taxe, fga: montantsNsia.fga, accessoire: montantsNsia.accessoire,
        cedeao: montantsNsia.cedeao, ttc: montantsNsia.ttc,
      }
      : tarifDirectActif
      ? {
        pa: tarifDirect.PrimeAnnuelle, pn: tarifDirect.PrimeNette, taxe: tarifDirect.Taxe, fga: tarifDirect.Fga,
        accessoire: tarifDirect.Accessoire, cedeao: tarifDirect.Cedeao, ttc: tarifDirect.PrimeTtc,
      }
      : totauxEnregistres && garanties === garantiesEnregistreesRef.current
        ? totauxEnregistres
        : calculerTotauxDevisAuto({ garanties, ligneCumul: cumulAccessoire, vehiculesCount, tauxTaxe });

    const finalPA = imposer('pa', base.pa);
    const finalFga = imposer('fga', base.fga);
    // La CEDEAO est une garantie de la liste : elle suit sa ligne, sans saisie séparée
    const finalCedeao = base.cedeao;
    // Prime nette saisie : l'accessoire suit sa tranche (fn_get_accessoire) dès qu'elle est connue
    const accessoireTranche = estSaisi('pn') && accessoireGaranties?.base === baseAccessoire ? accessoireGaranties.accessoire : null;
    const finalAccessoire = imposer('accessoire', accessoireTranche ?? base.accessoire);
    // Arrondi de la TTC réglé comme à l'enregistrement (Règles de gestion > Arrondi des montants ; annulé le 2026-11-17)
    const arrondirTtc = (montant) => arrondirMontant(montant, 1);
    // TTC saisie : la prime nette s'en déduit (taxe comprise) ; sinon prime nette saisie ou calculée
    const ttcSaisie = estSaisi('ttc');
    const finalPN = ttcSaisie
      ? primeNettePourTtc({
        ttc: Number(editedExtras.ttc), cedeao: finalCedeao, fga: finalFga, accessoire: finalAccessoire, taux: tauxTaxe, arrondir: arrondirTtc,
      })
      : imposer('pn', base.pn);
    const finalTaxe = nsiaApplique ? base.taxe : taxeAuto(finalPN, finalAccessoire, tauxTaxe);

    // TTC toujours égale à la somme des montants affichés, même pour un devis rouvert ou une grille
    const finalTtc = arrondirTtc(finalPN + finalCedeao + finalFga + finalTaxe + finalAccessoire);

    return {
      primeAnnuelle: finalPA,
      // primeNette (hors CEDEAO) et cedeao sont transmis séparément à l'enregistrement ;
      // l'écran affiche la prime nette de toutes les garanties de la liste, CEDEAO comprise
      primeNette: finalPN,
      primeNetteGaranties: finalPN + finalCedeao,
      taxeEnregistrement: finalTaxe,
      fga: finalFga,
      accessoire: finalAccessoire,
      cedeao: finalCedeao,
      primeTtc: finalTtc,
      vehiculesCount,
    };
  }, [
    garanties,
    typeContrat,
    flotteVehicules,
    impositionActive,
    editedExtras,
    ligneCumul,
    accessoireGaranties,
    baseAccessoire,
    totauxEnregistres,
    tarifDirectActif,
    tarifDirect,
    tauxTaxe,
    nsiaApplique,
    montantsNsia,
    dureeId,
  ]);

  // Prime TTC qu'OREOLE donnerait pour la même saisie (tarif à lecture directe ou barème, sans imposition) : gardée avec
  // la cotation NSIA à l'enregistrement, pour l'écart affiché à l'écran et sur les fiches du devis et du contrat
  const baremeOreoleTtc = useMemo(() => {
    if (typeContrat === 'FLOTTE' || !garanties.some((g) => g.acquise)) return null;
    // Devis rouvert, garanties intactes : leurs primes sont celles enregistrées (prix NSIA ventilé), pas le barème
    if (garanties === garantiesEnregistreesRef.current) return null;
    const grille = Boolean(tarifDirect) && !securiteAjoutee
      && (choixTarifDirect.idLigne === tarifDirect.IdLigne ? choixTarifDirect.actif : tarifDirectParDefaut);
    if (grille) return Math.round(Number(tarifDirect.PrimeTtc) || 0) || null;
    const cumulAccessoire = (accessoireGaranties?.base === baseAccessoire && accessoireGaranties) || ligneCumul || accessoireGaranties;
    const totaux = calculerTotauxDevisAuto({ garanties, ligneCumul: cumulAccessoire, vehiculesCount: 1, tauxTaxe });
    return Math.round(Number(arrondirMontant(totaux.ttc, 1)) || 0) || null;
  }, [typeContrat, garanties, tarifDirect, securiteAjoutee, choixTarifDirect, tarifDirectParDefaut, accessoireGaranties,
    baseAccessoire, ligneCumul, tauxTaxe]);

  // Valeur affichée dans une tuile éditable : la saisie si elle existe, sinon le total calculé
  const valeurTuile = (champ, valeurCalculee) => editedExtras[champ] ?? String(valeurCalculee);

  // Saisie d'une tuile : la TTC saisie fait déduire la prime nette ; toute autre saisie (hors prime
  // annuelle) fait recalculer la TTC, la prime nette affichée (déduite d'une TTC saisie) étant gardée.
  // La taxe suit toujours le calcul.
  // Prime nette et accessoire affichés, figés (déduits d'une TTC saisie)
  const montantsAffichesFiges = (prev) => ({
    pn: String(calculFinancier.primeNette),
    accessoire: prev.accessoire != null && prev.accessoire !== '' ? prev.accessoire : String(calculFinancier.accessoire),
  });
  const handleTuileChange = (champ, valeur) => setEditedExtras((prev) => {
    const ttcSaisie = prev.ttc != null && prev.ttc !== '';
    return {
      ...prev,
      ...(ttcSaisie && !['ttc', 'pa', 'pn'].includes(champ) ? montantsAffichesFiges(prev) : {}),
      [champ]: valeur,
      ...(champ === 'ttc' ? { pn: null } : {}),
      ...(champ !== 'ttc' && champ !== 'pa' ? { ttc: null } : {}),
    };
  });
  // Sortie de la tuile TTC : la TTC affichée devient celle réellement retenue (somme exacte, sans arrondi,
  // à 1 F près de la saisie : chaque franc de prime nette en ajoute 1,145)
  const figerPrimeNetteDeLaTtc = () => setEditedExtras((prev) => (
    prev.ttc != null && prev.ttc !== '' ? { ...prev, ...montantsAffichesFiges(prev), ttc: null } : prev
  ));

  // Une prime de garantie a changé : les totaux qui en découlent reprennent le calcul pour
  // refléter la modification en temps réel. Un accessoire saisi à la main reste imposé ; sinon
  // il suit déjà la tranche de la nouvelle prime nette (accessoireGaranties).
  const libererTotauxDependants = () => {
    // Garanties personnalisées : le tarif à lecture directe ne vaut plus, retour au barème
    if (tarifDirectActif) setChoixTarifDirect({ idLigne: tarifDirect.IdLigne, actif: false, suspendu: true });
    setEditedExtras((prev) => ({
      ...prev, pa: null, pn: null, fga: null, ttc: null,
    }));
  };

  // Paramètres transmis au moteur CIMA (fn_garantie_offre). Mémorisés pour relancer le calcul
  // dès qu'une donnée d'entrée change : auparavant seuls offre/tarif/compagnie déclenchaient
  // le calcul, si bien que les garanties restaient calculées avec les valeurs par défaut
  // (valeurs véhicule à 0, réduction/BNS initiaux…) saisies avant l'écran Véhicule.
  const offreSelectionneeObj = offresList.find((o) => o.id === Number(offreId));
  // Comme URANUS, le calcul utilise la catégorie (grille stdtarif) choisie à l'écran
  // Contrat - c'est aussi celle transmise à l'enregistrement (details.idTarif). Calculer
  // avec la grille de l'offre affichait un montant différent du montant enregistré, par
  // exemple pour une société en catégorie 212 (RC +5 %) avec une offre paramétrée en 201.
  // Tant que les vraies grilles ne sont pas chargées (DEFAULT_CATEGORIES contient des
  // ids stdcategorie, pas stdtarif), on retombe sur la grille propre à l'offre.
  const categorieSelectionnee = categories !== DEFAULT_CATEGORIES
    ? categories.find((cat) => Number(cat.id) === Number(categorieId))
    : null;
  const idTarifCalcul = categorieSelectionnee?.id || offreSelectionneeObj?.idTarif || 1;
  // Manuel tarifaire NSIA v4 : RC à la charge utile (catégories 202, 203, utilitaires des 207, 208 et 210), à la puissance
  // (tourisme) ou à la cylindrée (205), d'après les lignes RC du barème (/api/tarif/, CritereRc)
  const codeCategorieTarif = String(categorieSelectionnee?.code || '');
  const critereRc = categorieSelectionnee?.critereRc || (['202', '203'].includes(codeCategorieTarif) ? 'CHARGE_UTILE' : '');
  const moteurTarif = categorieSelectionnee?.moteur || MOTEUR_PAR_CATEGORIE[codeCategorieTarif] || '';
  const usageTracteur = USAGES_TRACTEUR_ROUTIER.includes(String(usages.find((u) => Number(u.id) === Number(usageId))?.code || ''));
  const chargeUtileRequise = critereRc === 'CHARGE_UTILE' && !usageTracteur;
  // NSIA : un tracteur routier n'a la RC du tracteur qu'avec un usage « tracteur routier » (moteurs des catégories 2 et 3)
  const tracteurSansUsage = Boolean(isNsiaCompany) && ['cat2', 'cat3'].includes(moteurTarif) && codeCategorieTarif !== '209'
    && /tracteur\s*routier/i.test(String(genreVehicule || '')) && !usageTracteur;
  // Utilitaire (charge utile, genre ou type) dans une catégorie de tourisme, tarifée à la puissance : à confirmer
  const vehiculeUtilitaire = Number(chargeUtile) > 0 || GENRES_UTILITAIRES.test(String(genreVehicule || ''))
    || /utilitaire/i.test(String(typeCommercial || ''));
  const utilitaireEnTourisme = vehiculeUtilitaire && moteurTarif === 'cat1' && critereRc === 'PUISSANCE';
  // Assist'Car, catégorie 202 : jusqu'à 3,5 tonnes de charge utile (réglage « Montants du moteur »)
  const chargeUtileMaxAssistance = Number(parametre('auto.moteur.1.cat2.assistance_charge_utile_max', 3500)) || 3500;
  const assistanceExclue = Boolean(isNsiaCompany) && codeCategorieTarif === '202' && Number(chargeUtile) > chargeUtileMaxAssistance;
  // Options de transport : NSIA, catégories calculées par les moteurs 2 et 3 (hors engins de chantier) ; surprimes par
  // personne transportée (élèves, employés, passagers hors cabine) de la seule catégorie 202. Autres compagnies : libellé.
  const showTransportOptions = isNsiaCompany
    ? ['cat2', 'cat3'].includes(moteurTarif) && codeCategorieTarif !== '209'
    : transportCompteAssure || transportPublicMarchandise;
  const surprimesParPersonne = isNsiaCompany ? codeCategorieTarif === '202' : showTransportOptions;
  // Choix devenus sans objet pour le véhicule (assistance au-delà de la charge utile, options de transport masquées) : retirés
  useEffect(() => {
    if (assistanceExclue && Number(formuleAssistanceId)) setFormuleAssistanceId(0);
  }, [assistanceExclue]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!categorieSelectionnee) return;
    if (!showTransportOptions && carburantAutreMatiere) setCarburantAutreMatiere(false);
    if (!surprimesParPersonne) {
      if (transportEleves) setTransportEleves(false);
      if (transportEmployes) setTransportEmployes(false);
      if (transportPassagerSupplementaire) setTransportPassagerSupplementaire(false);
    }
  }, [categorieSelectionnee?.id, showTransportOptions, surprimesParPersonne]); // eslint-disable-line react-hooks/exhaustive-deps
  // Catégorie 204 : offre « POOL TPV (CAT 204) » (tarif du Pool, Administration > Réglages Automobile > Pool TPV)
  const idOffrePool = Number(parametre('auto.pool_tpv.offre', 0)) || 0;
  const grilleOffre = categories.find((cat) => Number(cat.id) === Number(offreSelectionneeObj?.idTarif));
  const categoriePersonneMorale = categories.find((cat) => cat.code === '212');
  // NSIA : réduction socioprofessionnelle combinée à la réduction commerciale, malus ou bonus de flotte déclaré, pour l'aperçu
  // des primes ; le serveur refait le calcul à l'enregistrement (production/bonus_malus_auto.py). Malus en cours (BNS négatif
  // rendu par /auto/bns/) : coefficient de l'année précédente par défaut
  const reductionsNsia = Boolean(isNsiaCompany) && String(categorieSelectionnee?.code || '') !== '204';
  const tauxSocio = reductionsNsia && classeSocio ? tauxClasse(classeSocio) : 0;
  const declarationBns = reductionsNsia ? bnsDeclare({
    flotte: typeContrat === 'FLOTTE',
    responsables: sinistresResponsables,
    partages: sinistresPartages,
    precedent: coefficientPrecedent !== '' ? coefficientPrecedent : (Number(bonusMalus) < 0 ? 1 - Number(bonusMalus) / 100 : 1),
    flotteVehicules: flotteVehiculesMoyen,
    flotteSinistres,
    flotteSp,
  }) : { taux: null, erreur: '' };
  const bnsEffectif = declarationBns.taux ?? (Number(bonusMalus) || 0);
  // BNS + réduction commerciale (réduction socioprofessionnelle comprise) : 40 % au plus
  const plafondReductions = plafonnerReductions({ bns: bnsEffectif, socio: tauxSocio, commercialeMax: reductionMaxAuto });
  const reductionCommercialeMax = plafondReductions.commercialeMax;
  const reductionCommercialeRetenue = Math.min(Number(reductionCommerciale) || 0, reductionCommercialeMax);
  const reductionEffective = plafondReductions.socio
    ? combinerReductions(reductionCommercialeRetenue, plafondReductions.socio) : reductionCommercialeRetenue;
  // Véhicule enregistré au-delà du maximum (devis antérieur à la règle, renouvellement aux taux du contrat) : flotte à recalculer
  const [reductionsAuDela, setReductionsAuDela] = useState(false);
  // Saisie envoyée à l'enregistrement (formatAutoQuoteForApi)
  const saisieReductionsNsia = reductionsNsia ? {
    TauxReductionCommerciale: reductionCommercialeRetenue,
    ClasseSocioprofessionnelle: classeSocio,
    SinistresResponsables: sinistresResponsables,
    SinistresPartages: sinistresPartages,
    CoefficientPrecedent: coefficientPrecedent,
    FlotteVehiculesMoyen: typeContrat === 'FLOTTE' ? flotteVehiculesMoyen : '',
    FlotteSinistres: typeContrat === 'FLOTTE' ? flotteSinistres : '',
    FlotteSp: typeContrat === 'FLOTTE' ? flotteSp : '',
  } : null;

  // La grille retenue (categorieId) est soit une catégorie CIMA, soit un tarif spécifique de
  // cette catégorie : les deux menus affichent chacun leur part de ce choix
  const categoriesCima = categories.filter((cat) => !estTarifSpecifique(cat));
  const grilleChoisie = categories.find((cat) => Number(cat.id) === Number(categorieId));
  const tarifSpecifiqueChoisi = estTarifSpecifique(grilleChoisie) ? grilleChoisie : null;
  const categorieCimaChoisie = tarifSpecifiqueChoisi
    ? categoriesCima.find((cat) => cat.code && cat.code === tarifSpecifiqueChoisi.code)
    : grilleChoisie;
  const tarifsSpecifiques = categorieCimaChoisie?.code
    ? categories.filter((cat) => estTarifSpecifique(cat) && cat.code === categorieCimaChoisie.code)
    : [];
  const choisirGrille = (grille) => {
    if (!grille) return;
    setCategorieId(grille.id);
    setCategorieContrat(grille.libelle);
    // L'offre suit la grille choisie (sa liste d'offres change)
    offreASuivreCategorieRef.current = true;
  };

  // Les formules NSIA ne sont proposées qu'avec la compagnie NSIA : avec une autre compagnie,
  // le tarif redevient celui de la catégorie CIMA
  useEffect(() => {
    if (!isNsiaCompany && tarifSpecifiqueChoisi && categorieCimaChoisie) choisirGrille(categorieCimaChoisie);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isNsiaCompany, tarifSpecifiqueChoisi?.id, categorieCimaChoisie?.id]);

  // Véhicule saisi à l'écran : instantané complet (paramètres tarifaires compris). En flotte,
  // chaque véhicule de la liste est un tel instantané, enregistré par son propre appel à
  // sp_creation_devis ; les clés sont celles attendues par formatAutoQuoteForApi (details).
  const instantaneVehicule = () => ({
    idTarif: Number(categorieId) || 0,
    categorieContrat,
    codeUsage: Number(usageId) || 0,
    usageVehicule,
    idCarrosserie: Number(carrosserieId) || 0,
    carrosserie,
    idOffre: Number(offreId) || 0,
    offreSelectionnee,
    codeCarburant: Number(energieId) || 0,
    energie,
    codeAlarme: Number(systemeSecuriteId) || 0,
    systemeSecurite,
    codeFormuleSecuriteRoutiere: formuleSecuriteCode,
    idOptionAssistance: Number(formuleAssistanceId) || 0,
    idMarque: Number(marqueId) || 0,
    marqueVehicule,
    idGenreVehicule: Number(genreId) || 0,
    genreVehicule,
    typeCommercial,
    remorqueAttelee: Boolean(remorqueAttelee) && !tracteurSansSurprimeRemorque(genreVehicule),
    modeleVehicule,
    puissanceFiscale: Number(puissanceFiscale) || 0,
    chargeUtile: Number(chargeUtile) || 0,
    nombrePlace: Number(nombrePlace) || 0,
    valeurNeuf: Number(valeurNeuf) || 0,
    valeurVenale: Number(valeurVenale) || 0,
    valeurAccessoire: Number(valeurAccessoire) || 0,
    immatriculation: String(immatriculation || '').trim().toUpperCase(),
    numeroCarteBrune,
    numeroChassis,
    numeroMoteur,
    dateMec,
    carburantAutreMatiere: Boolean(carburantAutreMatiere),
    transportEleves: Boolean(transportEleves),
    transportEmployes: Boolean(transportEmployes),
    transportPassagerSupplementaire: Boolean(transportPassagerSupplementaire),
    nsiaAutoPlus: Boolean(nsiaAutoPlus),
  });

  // Paramètres du moteur CIMA (fn_garantie_offre) pour un véhicule
  const payloadMoteur = (v) => {
    const categorieReelle = categories !== DEFAULT_CATEGORIES
      && categories.some((cat) => Number(cat.id) === Number(v.idTarif));
    const offre = offresList.find((o) => o.id === Number(v.idOffre));
    return {
      CodeCarburant: Number(v.codeCarburant || 1),
      CodeAlarme: Number(v.codeAlarme || 0),
      IdOffre: Number(v.idOffre || 1),
      IdTarif: Number((categorieReelle ? v.idTarif : null) || offre?.idTarif || 1),
      NsiaAutoPlus: Boolean(v.nsiaAutoPlus),
      IdCompagnie: Number(compagnieId || 1),
      ValNeuve: Number(v.valeurNeuf || 0),
      ValVenale: Number(v.valeurVenale || 0),
      ValAccessoire: Number(v.valeurAccessoire || 0),
      Puissance: Number(v.puissanceFiscale || 7),
      Tonnage: Number(v.chargeUtile || 0),
      TauxReduction: reductionEffective,
      // Incorporation : date propre au véhicule s'il rejoint le devis d'une autre date
      DateEffet: toDmy(v.dateIncorporation || dateEffet),
      DateExpiration: toDmy(effectiveDateExpiration),
      DateMec: toDmy(v.dateMec),
      Bns: bnsEffectif,
      RemorqueAttelee: Boolean(v.remorqueAttelee) && !tracteurSansSurprimeRemorque(v.genreVehicule),
      CodeFormuleSecuriteRoutiere: v.codeFormuleSecuriteRoutiere || '',
      NombrePlace: Number(v.nombrePlace || 5),
      CodeUsage: Number(v.codeUsage || 1),
      CarburantAutreMatiere: Boolean(v.carburantAutreMatiere),
      TransportEleves: Boolean(v.transportEleves),
      TransportEmployes: Boolean(v.transportEmployes),
      TansportPassagerSupplementaire: Boolean(v.transportPassagerSupplementaire),
      IdOptionAssistance: Number(v.idOptionAssistance || 0),
      // Incorporation : le moteur calcule comme à l'enregistrement (prorata des jours restants, ou prime entière)
      ...(incorporation ? { IdDevisIncorporation: Number(incorporation.IdDevis) } : {}),
    };
  };

  const calculPayload = useMemo(() => payloadMoteur(instantaneVehicule()), [
    energieId, systemeSecuriteId, offreId, idTarifCalcul, nsiaAutoPlus, compagnieId, valeurNeuf,
    valeurVenale, valeurAccessoire, puissanceFiscale, chargeUtile, reductionEffective, dateEffet,
    effectiveDateExpiration, dateMec, bnsEffectif, remorqueAttelee, genreVehicule, isNsiaCompany, formuleSecuriteCode,
    nombrePlace, usageId, carburantAutreMatiere, transportEleves, transportEmployes, transportPassagerSupplementaire,
    formuleAssistanceId, incorporation,
  ]);

  // Tarif à lecture directe applicable (un véhicule) : recherché à chaque changement des données de tarification
  useEffect(() => {
    if (typeContrat === 'FLOTTE' || !compagnieId || !offreId || !dateEffet) {
      setTarifDirect(null);
      return undefined;
    }
    let actif = true;
    const minuterie = setTimeout(() => {
      quoteApi.chercherTarifDirectAuto(calculPayload)
        .then((r) => { if (actif) setTarifDirect(r?.Trouve ? r : null); })
        .catch((e) => {
          console.warn('Tarif à lecture directe indisponible : calcul au barème', e);
          if (actif) setTarifDirect(null);
        });
    }, 300);
    return () => { actif = false; clearTimeout(minuterie); };
  }, [calculPayload, typeContrat, compagnieId, offreId, dateEffet]);

  // Valeur vénale du tableau de dépréciation pour le véhicule en saisie (genre, type, carrosserie,
  // catégorie, charge utile, valeur neuve, mise en circulation, date d'effet)
  const demandeVenale = (v) => ({
    IdGenre: Number(v.idGenreVehicule) || null,
    IdTypeVehicule: typesVehicules.find((tv) => tv.libelle === v.typeCommercial)?.id ?? v.idTypeVehicule ?? null,
    IdCarrosserie: Number(v.idCarrosserie) || null,
    IdTarif: Number(v.idTarif) || null,
    ChargeUtile: Number(v.chargeUtile) || 0,
    ValeurNeuve: Number(v.valeurNeuf) || 0,
    DateMec: v.dateMec,
  });
  useEffect(() => {
    if (!(Number(valeurNeuf) > 0) || !dateMec) {
      if (enRenouvellement && valeurVenaleSaisie) setValeurVenaleSaisie(false);
      setValeurVenaleTableau(null);
      return undefined;
    }
    let actif = true;
    const minuterie = setTimeout(async () => {
      try {
        const [r] = await quoteApi.calculerValeursVenales([demandeVenale(instantaneVehicule())], dateEffet);
        if (!actif) return;
        setValeurVenaleTableau(r || null);
        if (r?.ValeurVenale !== null && r?.ValeurVenale !== undefined && !valeurVenaleSaisie) setValeurVenale(r.ValeurVenale);
        // Renouvellement : valeur du tableau, ou véhicule que le tableau ne couvrait pas encore (valeur neuve manquante)
        if (enRenouvellement && valeurVenaleSaisie && r && (r.ValeurVenale === null || r.ValeurVenale === Number(valeurVenale))) setValeurVenaleSaisie(false);
      } catch {
        if (actif) setValeurVenaleTableau(null);
      }
    }, 400);
    return () => { actif = false; clearTimeout(minuterie); };
  }, [valeurNeuf, dateMec, genreId, typeCommercial, carrosserieId, categorieId, chargeUtile, dateEffet, valeurVenaleSaisie, typesVehicules]); // eslint-disable-line react-hooks/exhaustive-deps

  // Appel dynamique au backend /api/offregarantie si disponible
  const handleRecalculateApi = async (silent = false) => {
    // Plusieurs calculs peuvent se chevaucher (compagnie, catégorie, offre chargées coup sur
    // coup) : seule la réponse du dernier lancé est appliquée au tableau
    const numero = ++dernierCalculRef.current;
    setLoadingCalculation(true);
    // Un recalcul demandé explicitement remplace les garanties enregistrées : les
    // changements de saisie suivants doivent alors relancer le calcul automatiquement.
    if (!silent) garantiesChargeesDuDevisRef.current = false;
    try {
      const res = await quoteApi.calculateOffreGarantie(calculPayload);
      if (numero !== dernierCalculRef.current) return;
      if (res && Array.isArray(res.data)) {
        // Le tableau doit toujours refléter l'offre sélectionnée, y compris quand
        // elle n'a aucune garantie configurée pour cette compagnie (résultat vide) :
        // ne rien faire ici laissait affichées les garanties de l'offre précédente,
        // donnant l'impression que le tableau ne changeait jamais.
        // Garanties non admises pour l'âge du véhicule : décochées, sauf celles que l'utilisateur a accordées
        const motif = retireeDOffice(instantaneVehicule());
        const bareme = avecReglesGaranties(sansGarantiesNonAdmises(
          garantiesDepuisMoteur(res.data, nombrePlace),
          (id) => !garantiesAccordeesRef.current.has(Number(id)) && motif(id),
        ), instantaneVehicule(), true);
        let mapped = bareme;
        try {
          mapped = await avecFormuleSecurite(bareme, instantaneVehicule());
        } catch (e) {
          toastError(`Sécurité routière non calculée : ${messageEnregistrement(e)}.`);
        }
        if (numero !== dernierCalculRef.current) return;

        setRefusOffre('');
        setLigneCumul(extraireLigneCumul(res.data));
        setGaranties(mapped);
        if (!silent) {
          // Retour au barème : les primes imposées et le tarif à lecture directe sont abandonnés
          setPrimesImposees(false);
          setEditedExtras(TUILES_NON_IMPOSEES);
          if (tarifDirect) setChoixTarifDirect({ idLigne: tarifDirect.IdLigne, actif: false, suspendu: false });
          if (mapped.length > 0) {
            info('Garanties et primes mises à jour depuis le moteur de tarification CIMA !');
          } else {
            toastError("Aucune garantie n'est configurée pour cette offre avec cette compagnie (à paramétrer dans Offres & Garanties).");
          }
        }
      }
    } catch (err) {
      // Offre refusée pour ce véhicule ou cette durée (VTC : un an ferme, 0 à 2 ans) : aucune prime de l'offre précédente
      if (err?.response?.data?.Refus) {
        if (numero === dernierCalculRef.current) {
          setRefusOffre(err.response.data.error);
          setLigneCumul(null);
          setAccessoireGaranties(null);
          setGaranties([]);
        }
        return;
      }
      console.warn('Recalcul API /api/offregarantie non disponible, tarification CIMA locale maintenue', err);
    } finally {
      if (numero === dernierCalculRef.current) setLoadingCalculation(false);
    }
  };

  // ----------------------------------------------------
  // FLOTTE : liste de véhicules complets, enregistrés un par un (sp_creation_devis) puis
  // totalisés par sp_finalisation_devis, comme dans URANUS
  // ----------------------------------------------------
  // Véhicules déjà enregistrés retirés de la liste : supprimés en base à l'enregistrement du
  // devis seulement (sp_suppression_vehicule), pour qu'abandonner la saisie ne supprime rien.
  const [vehiculesRetires, setVehiculesRetires] = useState([]);
  // Primes estimées par le moteur CIMA pour les véhicules nouveaux ou modifiés
  const [estimationsFlotte, setEstimationsFlotte] = useState({});
  const [estimationFlotteEnCours, setEstimationFlotteEnCours] = useState(false);
  // « Garanties de l'offre » des véhicules de flotte, par clé de véhicule (CLE_SAISIE pour celui
  // saisi à l'écran Véhicule avant son ajout à la liste) :
  //   { garanties, signature } : garanties personnalisées (retirées, ajoutées, primes imposées),
  //     appliquées au seul véhicule après son enregistrement ; signature = données de tarification
  //     pour lesquelles elles ont été établies
  //   { bareme: true } : véhicule enregistré à remettre au barème (il est renvoyé à sp_creation_devis)
  const [garantiesFlotte, setGarantiesFlotte] = useState({});
  // Véhicule dont la fenêtre « Garanties de l'offre » est ouverte : { cle }
  const [garantiesOuvertes, setGarantiesOuvertes] = useState(null);
  // Taux de taxe par garantie du produit Automobile (Map id → taux), pour des taxes exactes à l'écran
  const [tauxTaxesAuto, setTauxTaxesAuto] = useState(null);

  const nouvelleCleVehicule = () => `v${Date.now()}${Math.random().toString(36).slice(2)}`;

  // Données de tarification d'un véhicule : des garanties personnalisées ne valent que pour elles
  const signatureTarif = (v) => JSON.stringify(payloadMoteur(v));
  const garantiesPersonnalisees = (v) => (garantiesFlotte[v.cle]?.garanties ? garantiesFlotte[v.cle] : null);
  const garantiesAReviser = (v) => {
    const perso = garantiesPersonnalisees(v);
    return Boolean(perso) && perso.signature !== signatureTarif(v);
  };

  const oublierGarantiesVehicule = (cle) => setGarantiesFlotte((prev) => {
    if (!(cle in prev)) return prev;
    const { [cle]: _oublie, ...reste } = prev;
    return reste;
  });

  // Replace un véhicule de la flotte dans l'écran Véhicule (pour le modifier)
  const chargerVehicule = (v) => {
    offreASuivreCategorieRef.current = false;
    setCategorieId(v.idTarif);
    if (v.categorieContrat) setCategorieContrat(v.categorieContrat);
    setUsageId(v.codeUsage);
    if (v.usageVehicule) setUsageVehicule(v.usageVehicule);
    setCarrosserieId(v.idCarrosserie);
    if (v.carrosserie) setCarrosserie(v.carrosserie);
    setOffreId(v.idOffre);
    if (v.offreSelectionnee) setOffreSelectionnee(v.offreSelectionnee);
    setEnergieId(v.codeCarburant);
    if (v.energie) setEnergie(v.energie);
    setSystemeSecuriteId(v.codeAlarme);
    if (v.systemeSecurite) setSystemeSecurite(v.systemeSecurite);
    setFormuleSecuriteCode(v.codeFormuleSecuriteRoutiere || 'AUCUNE');
    setFormuleAssistanceId(v.idOptionAssistance || 0);
    setMarqueId(v.idMarque);
    if (v.marqueVehicule) setMarqueVehicule(v.marqueVehicule);
    setGenreId(v.idGenreVehicule);
    if (v.genreVehicule) setGenreVehicule(v.genreVehicule);
    if (v.typeCommercial) setTypeCommercial(v.typeCommercial);
    setRemorqueAttelee(Boolean(v.remorqueAttelee));
    setModeleVehicule(v.modeleVehicule || '');
    setPuissanceFiscale(v.puissanceFiscale);
    setChargeUtile(v.chargeUtile);
    setNombrePlace(v.nombrePlace);
    setValeurNeuf(v.valeurNeuf);
    setValeurVenale(v.valeurVenale);
    setValeurVenaleSaisie(Number(v.valeurVenale) > 0);
    setValeurAccessoire(v.valeurAccessoire);
    setImmatriculation(v.immatriculation || '');
    setNumeroCarteBrune(v.numeroCarteBrune || '');
    setNumeroChassis(v.numeroChassis || '');
    setNumeroMoteur(v.numeroMoteur || '');
    if (v.dateMec) setDateMec(v.dateMec);
    setCarburantAutreMatiere(Boolean(v.carburantAutreMatiere));
    setTransportEleves(Boolean(v.transportEleves));
    setTransportEmployes(Boolean(v.transportEmployes));
    setTransportPassagerSupplementaire(Boolean(v.transportPassagerSupplementaire));
    setNsiaAutoPlus(Boolean(v.nsiaAutoPlus));
  };

  // Véhicule enregistré (ligne stddevisdetail de /devisdetail) sous forme d'instantané
  const vehiculeDepuisDetail = (l) => ({
    idTarif: Number(l.idtarif) || 0,
    categorieContrat: categories.find((cat) => Number(cat.id) === Number(l.idtarif))?.libelle || '',
    codeUsage: Number(l.idusage?.IdUsage ?? 0),
    usageVehicule: l.idusage?.LibelleUsage || '',
    idCarrosserie: Number(l.idcarrosserie) || 0,
    carrosserie: carrosseries.find((car) => Number(car.id) === Number(l.idcarrosserie))?.libelle || '',
    idOffre: Number(l.idoffre) || 0,
    offreSelectionnee: offresList.find((o) => Number(o.id) === Number(l.idoffre))?.libelle || '',
    codeCarburant: Number(l.essence?.IdEnergie ?? 0),
    energie: l.essence?.Libelle || '',
    codeAlarme: Number(l.securite?.IdSystemeSecurite ?? 0),
    systemeSecurite: l.securite?.LibelleSystemeSecurite || '',
    // Formule d'un véhicule enregistré sans la garantie (offre qui ne la contient pas) : ni garantie ni prime, à choisir de nouveau
    codeFormuleSecuriteRoutiere: sansFormuleSecurite(l.formule_securite_routiere)
      || ((l.garanties_enregistrees || []).length > 0
        && !l.garanties_enregistrees.some((g) => SECURITE_ROUTIERE.includes(Number(g.IdGarantie))))
      ? 'AUCUNE' : l.formule_securite_routiere,
    idOptionAssistance: Number(l.assistance_automobie || 0),
    idMarque: Number(l.idmarque?.IdMarque ?? 0),
    marqueVehicule: l.idmarque?.LibelleMarque || '',
    idGenreVehicule: Number(l.idgenrevehicule?.IdGenre ?? 0),
    genreVehicule: l.idgenrevehicule?.LibelleGenre || '',
    typeCommercial: l.idtypevehicule?.libelle_type || '',
    idTypeVehicule: l.idtypevehicule?.id,
    remorqueAttelee: Boolean(l.remorque),
    modeleVehicule: l.modelevehicule || '',
    puissanceFiscale: Number(l.puissancefiscale || 0),
    chargeUtile: Number(l.chargeutile || 0),
    nombrePlace: Number(l.nombreplace || 0),
    valeurNeuf: Number(l.valeurneuve || 0),
    valeurVenale: Number(l.valeurvenale || 0),
    valeurAccessoire: Number(l.valeuraccessoire || 0),
    immatriculation: String(l.matricule || '').trim().toUpperCase(),
    numeroCarteBrune: l.numcarteverte || '',
    numeroChassis: l.numchassis || '',
    numeroMoteur: l.nummoteur || '',
    dateMec: toIsoDate(l.datemec),
    carburantAutreMatiere: Boolean(l.carburant_autre_matiere),
    transportEleves: Boolean(l.transport_eleves),
    transportEmployes: Boolean(l.transport_employes),
    transportPassagerSupplementaire: Boolean(l.transport_passager_supplementaire),
    // NSIA Auto Plus n'est pas stocké : seule la garantie qu'il fait retenir le trahit
    nsiaAutoPlus: (l.garanties_enregistrees || []).some(
      (g) => Number(g.IdGarantie) === ID_SOUS_GARANTIE_NSIA_AUTO_PLUS && g.Acquise,
    ),
  });

  // Garanties non admises pour l'âge du véhicule (règles de la compagnie) : motif par sous-garantie
  const contexteAge = (v) => ({
    idCompagnie: compagnieId,
    ageAns: ageVehiculeAns(v?.dateMec, dateEffet),
    codeCategorie: categories.find((cat) => Number(cat.id) === Number(v?.idTarif))?.code || '',
  });
  const nonAdmisePour = (v) => {
    const contexte = contexteAge(v);
    return (idSousGarantie) => garantieNonAdmise({ ...contexte, idSousGarantie });
  };
  // Règles entre garanties de la compagnie pour la catégorie du véhicule (Administration > Réglages Automobile >
  // Règles des garanties) : obligatoires, offertes, exigées, exclues, non commercialisées…
  const reglesGarantiesPour = (v) => {
    const { codeCategorie } = contexteAge(v);
    const regles = reglesInteractionsAuto(compagnieId, codeCategorie);
    const libelleOffre = offresList.find((o) => Number(o.id) === Number(v?.idOffre))?.libelle;
    return estOffreVtc(libelleOffre) ? [...regles, ...reglesOffreVtc(codeCategorie)] : regles;
  };
  // basculee : garantie que l'utilisateur vient de cocher, décocher ou ajouter (garanties vendues ensemble)
  const avecReglesGaranties = (liste, v, initial = false, basculee = null) => appliquerReglesGaranties(
    liste, reglesGarantiesPour(v), { codeCategorie: contexteAge(v).codeCategorie, initial, basculee },
  );
  // Sécurité routière de la formule choisie pour un véhicule, au tarif de la compagnie ; null sans formule, ou si la compagnie ne la
  // tarife pas pour ce véhicule (catégorie, nombre de places)
  const ligneFormuleSecurite = async (v) => {
    if (sansFormuleSecurite(v.codeFormuleSecuriteRoutiere)) return null;
    const { codeCategorie } = contexteAge(v);
    const nonCommercialisees = reglesGarantiesPour(v)
      .filter((r) => r.Type === 'NON_PROPOSEE' && String(r.Categories || '').split(',').includes(String(codeCategorie)))
      .map((r) => Number(r.IdSousGarantie));
    for (const id of SECURITE_ROUTIERE.filter((x) => !nonCommercialisees.includes(x))) {
      // eslint-disable-next-line no-await-in-loop
      const r = await quoteApi.calculerPrimeGarantieAuto(payloadMoteur(v), id);
      if (r?.Trouvee && Number(r.CapitalDeces) > 0 && Number(r.PrimeNette) > 0) {
        return {
          id_garantie: id,
          code: `GAR_${id}`,
          nom: r.Libelle || 'SÉCURITÉ ROUTIÈRE',
          acquise: true,
          capital: 'Néant',
          capitalDeces: Number(r.CapitalDeces),
          capitalIpp: Number(r.CapitalIpp),
          capitalFt: Number(r.CapitalFt),
          franchise: 'Néant',
          formule: 'Complémentaire',
          place: Number(v.nombrePlace) || 5,
          primeAnnuelle: Number(r.PrimeAnnuelle),
          primeNette: Number(r.PrimeNette),
          taxe: Number(r.Taxe) || 0,
          primeNetteOrigine: Number(r.PrimeNette),
          is_new_garantie: true,
          ajoutFormule: true,
        };
      }
    }
    return null;
  };
  // Formule choisie alors que l'offre ne contient pas la Sécurité routière (Tiers Simple…) : garantie ajoutée au véhicule
  const avecFormuleSecurite = async (liste, v) => {
    if (!liste.length || liste.some((g) => estSecuriteRoutiere(g) && aDesSommes(g))) return liste;
    const ligne = await ligneFormuleSecurite(v);
    return ligne && !liste.some((g) => Number(g.id_garantie) === ligne.id_garantie) ? avecReglesGaranties([...liste, ligne], v) : liste;
  };
  // Formule choisie à l'écran Véhicule. Devis rouvert ou primes imposées : garanties non recalculées d'office, seule la Sécurité
  // routière suit la formule
  const choisirFormuleSecurite = async (code) => {
    setFormuleSecuriteCode(code);
    const numero = ++dernierChoixFormuleRef.current;
    if (typeContrat === 'FLOTTE' || !garanties.length || !(garantiesChargeesDuDevisRef.current || impositionActive)) return;
    const v = { ...instantaneVehicule(), codeFormuleSecuriteRoutiere: code };
    try {
      const ligne = await ligneFormuleSecurite(v);
      if (numero !== dernierChoixFormuleRef.current) return;
      const avant = garantiesCourantesRef.current;
      const apres = suivreFormuleSecurite(avant, ligne, impositionActive);
      const total = (liste) => liste.reduce((s, g) => s + (g.acquise ? Number(g.primeNette) || 0 : 0), 0);
      if (total(avant) === total(apres)) {
        // Sommes seules modifiées : les totaux enregistrés du devis restent les siens
        if (garantiesEnregistreesRef.current === avant) garantiesEnregistreesRef.current = apres;
        setGaranties(apres);
      } else {
        setGaranties(avecReglesGaranties(apres, v));
        libererTotauxDependants();
      }
    } catch (e) {
      toastError(`Sécurité routière non calculée : ${messageEnregistrement(e)}.`);
    }
  };
  const reglesGarantiesEcran = reglesGarantiesPour({ idTarif: idTarifCalcul, idOffre: offreId });
  // Garanties proposées à l'ajout : sans celles que la compagnie ne commercialise pas dans la catégorie
  const codeCategorieEcran = contexteAge({ idTarif: idTarifCalcul }).codeCategorie;
  const garantiesAjoutables = sousGarantiesAll.filter((sg) => !reglesGarantiesEcran.some((r) => (
    r.Type === 'NON_PROPOSEE' && Number(r.IdSousGarantie) === Number(sg.IdSousGarantie || sg.id)
    && String(r.Categories || '').split(',').includes(String(codeCategorieEcran))
  )));
  // NSIA Auto Plus demandée d'office pour un véhicule NSIA de 5 ans et plus, dans l'âge que la compagnie admet
  // (fiche « NSIA AUTO PLUS » : 5 à 10 ans, Administration > Dépréciation et âge des véhicules) ; la case reste
  // modifiable. Le moteur ne la retient pas dans les offres tous risques (dommages).
  const autoPlusDOffice = (v) => {
    if (!isNsiaCompany) return false;
    const age = ageVehiculeAns(v?.dateMec, dateEffet);
    return age !== null && age >= 5 && !nonAdmisePour(v)(ID_SOUS_GARANTIE_NSIA_AUTO_PLUS);
  };
  // Garanties non admises non accordées d'office : sauf NSIA Auto Plus quand sa case est cochée,
  // l'utilisateur l'ayant demandée
  const retireeDOffice = (v) => {
    const motif = nonAdmisePour(v);
    return (idSousGarantie) => !(v?.nsiaAutoPlus && Number(idSousGarantie) === ID_SOUS_GARANTIE_NSIA_AUTO_PLUS)
      && motif(idSousGarantie);
  };
  // Pièce du véhicule lue (carte grise, visite technique) : chaque champ lu remplit la saisie s'il est vide ou encore à
  // sa valeur de départ (nouveau devis, ou nouveau véhicule de flotte) ; un champ déjà saisi autrement est proposé au
  // remplacement. Rend le bilan affiché sous la pièce (PiecesVehiculeAuto).
  const departVehicule = useRef({ marqueVehicule, genreVehicule, energie, puissanceFiscale, nombrePlace, chargeUtile, dateMec }).current;
  const appliquerLecturePiece = (type, lecture) => {
    if (type === 'PREUVE_PAIEMENT') return null;
    const champs = lecture?.champs || {};
    const nouveauFlotte = typeContrat === 'FLOTTE' && editingFlotteIndex === null;
    const nouveau = nouveauFlotte || (!editIddevis && !brouillonParam);
    const depart = (nouveauFlotte && departFlotteRef.current) || departVehicule;
    const bilan = { appliques: [], differents: [], alertes: [] };
    const proposer = (cle, lu, actuel, depart, appliquer) => {
      if (lu === undefined || lu === null || lu === '') return;
      const libelle = LIBELLES_CHAMPS[cle] || cle;
      const texteLu = typeof lu === 'object' ? String(lu.libelle ?? '') : String(lu);
      if (String(actuel ?? '').trim().toUpperCase() === texteLu.trim().toUpperCase()) {
        bilan.appliques.push({ libelle, valeur: valeurLue(cle, lu) });
        return;
      }
      if (actuel === '' || actuel === null || actuel === undefined || (nouveau && actuel === depart)) {
        appliquer();
        bilan.appliques.push({ libelle, valeur: valeurLue(cle, lu) });
      } else {
        bilan.differents.push({ libelle, lu: valeurLue(cle, lu), actuel: valeurLue(cle, actuel), appliquer });
      }
    };
    proposer('immatriculation', champs.immatriculation, immatriculation, '', () => setImmatriculation(champs.immatriculation));
    if (type === 'VISITE_TECHNIQUE') {
      if (champs.dateValidite && dateEffet && champs.dateValidite < dateEffet) {
        bilan.alertes.push(`Visite technique échue le ${formatDate(champs.dateValidite)}, avant la date d'effet`);
      }
      return bilan;
    }
    proposer('chassis', champs.chassis, numeroChassis, '', () => setNumeroChassis(champs.chassis));
    proposer('marque', champs.marque, marqueVehicule, depart.marqueVehicule, () => {
      setMarqueVehicule(champs.marque.libelle);
      setMarqueId(champs.marque.id);
    });
    proposer('modele', champs.modele, modeleVehicule, '', () => setModeleVehicule(champs.modele));
    proposer('genre', champs.genre, genreVehicule, depart.genreVehicule, () => {
      setGenreVehicule(champs.genre.libelle);
      setGenreId(champs.genre.id);
    });
    proposer('energie', champs.energie, energie, depart.energie, () => {
      setEnergie(champs.energie);
      setEnergieId({ Essence: 1, Diesel: 2, Électrique: 3, Hybride: 4 }[champs.energie] || 1);
    });
    proposer('puissance', champs.puissance, puissanceFiscale, depart.puissanceFiscale, () => setPuissanceFiscale(champs.puissance));
    proposer('places', champs.places, nombrePlace, depart.nombrePlace, () => setNombrePlace(champs.places));
    proposer('chargeUtile', champs.chargeUtile, chargeUtile, depart.chargeUtile, () => setChargeUtile(champs.chargeUtile));
    proposer('dateMec', champs.dateMec, dateMec, depart.dateMec, () => { mecSaisieRef.current = true; setDateMec(champs.dateMec); });
    if (lecture?.infos?.marqueLue) bilan.alertes.push(`Marque lue absente de la liste : ${lecture.infos.marqueLue}`);
    return bilan;
  };

  // Mise en circulation saisie à l'écran Véhicule : NSIA Auto Plus cochée ou décochée d'office selon l'âge
  // (pas au chargement d'un devis, qui garde son choix ; délai : la date se tape chiffre par chiffre)
  const mecSaisieRef = useRef(false);
  useEffect(() => {
    if (!mecSaisieRef.current) return undefined;
    const minuterie = setTimeout(() => {
      mecSaisieRef.current = false;
      const age = ageVehiculeAns(dateMec, dateEffet);
      if (!isNsiaCompany || age === null) return;
      const doffice = autoPlusDOffice({ dateMec, idTarif: idTarifCalcul });
      if (doffice === Boolean(nsiaAutoPlus)) return;
      setNsiaAutoPlus(doffice);
      info(doffice
        ? `Véhicule de ${age} ans : NSIA Auto Plus ajoutée d'office (NSIA, véhicules de ${ageAdmisGarantie(compagnieId, ID_SOUS_GARANTIE_NSIA_AUTO_PLUS)?.replace(/^de /, '') || '5 ans et plus'}). Décochez-la à l'écran Contrat si besoin.`
        : `Véhicule de ${age} an${age > 1 ? 's' : ''} : NSIA Auto Plus retirée (hors de l'âge admis par NSIA).`);
    }, 700);
    return () => clearTimeout(minuterie);
  }, [dateMec]); // eslint-disable-line react-hooks/exhaustive-deps
  // Garanties d'un véhicule de flotte telles qu'elles seront enregistrées : personnalisées, estimées
  // (barème selon l'âge du véhicule) ou enregistrées
  const garantiesConnuesFlotte = (v) => garantiesPersonnalisees(v)?.garanties
    || (vehiculeAEnvoyer(v) ? estimationVehicule(v)?.garanties : v.garantiesEnregistrees) || [];

  // Incorporation dans une flotte : une date d'incorporation par véhicule (la date du devis par défaut, vide)
  const datesParVehicule = typeContrat === 'FLOTTE' && Boolean(incorporation?.IdContrat);
  const colonnesFlotte = datesParVehicule ? 9 : 8;
  // Garanties personnalisées du véhicule (import Excel, « Garanties de l'offre ») suivies à sa nouvelle date : affaire forfaitaire,
  // gardées (pas de prorata) ; au prorata, recalculées au barème de la date avec les mêmes garanties retenues ; primes saisies à
  // la main : à revoir dans « Garanties de l'offre »
  const dateGarantiesRef = useRef({});
  const changerDateIncorporation = async (idx, valeur) => {
    const avant = flotteVehicules[idx];
    if (!valeur || !avant) return;
    const dateIncorporation = valeur === dateEffet ? '' : valeur;
    setFlotteVehicules((prev) => prev.map((x, i) => (i === idx ? { ...x, dateIncorporation } : x)));
    const perso = garantiesPersonnalisees(avant);
    if (!perso) return;
    const vehicule = { ...(editingFlotteIndex === idx ? { ...avant, ...instantaneVehicule() } : avant), dateIncorporation };
    const cle = avant.cle;
    if (forfaitIncorporation) {
      setGarantiesFlotte((prev) => (prev[cle]?.garanties ? { ...prev, [cle]: { ...prev[cle], signature: signatureTarif(vehicule) } } : prev));
      return;
    }
    const saisies = perso.garanties.some((g) => g.is_new_garantie || g.primeSaisie || (g.primeNetteRef !== undefined && !g.primeAvantRegle
      && (Number(g.primeNette) !== Number(g.primeNetteRef) || Number(g.primeAnnuelle) !== Number(g.primeAnnuelleRef))));
    if (saisies) return;
    const demande = (dateGarantiesRef.current[cle] || 0) + 1;
    dateGarantiesRef.current[cle] = demande;
    try {
      const bareme = await chargerBaremeVehicule(vehicule);
      if (dateGarantiesRef.current[cle] !== demande) return;
      const retenues = new Set(perso.garanties.filter((g) => g.acquise).map((g) => Number(g.id_garantie)));
      setGarantiesFlotte((prev) => (prev[cle]?.garanties ? {
        ...prev,
        [cle]: { garanties: bareme.map((g) => ({ ...g, acquise: retenues.has(Number(g.id_garantie)) })), signature: signatureTarif(vehicule) },
      } : prev));
    } catch (e) {
      if (dateGarantiesRef.current[cle] === demande) {
        toastError(`Garanties du véhicule ${avant.immatriculation} non recalculées à sa date : ${e.message}. Ouvrez « Garanties de l'offre ».`);
      }
    }
  };

  // Véhicule à (r)envoyer à sp_creation_devis : nouveau, modifié, en-tête du devis modifié
  // (enteteModifiee, calculé plus bas avec le souscripteur) ou garanties remises au barème
  const vehiculeAEnvoyer = (v) => !v.enregistre || enteteModifiee || empreinteVehicule(v) !== v.origine
    || Boolean(garantiesFlotte[v.cle]?.bareme);

  // Nouvelle saisie de véhicule de flotte (demande du 2026-12-17 : « pour chaque ajout de véhicule vide les champs remplis par le
  // chargement de la carte grise ») : immatriculation, châssis, marque, modèle, genre, énergie, puissance, places, charge utile et
  // mise en circulation repartent à vide ; les paramètres tarifaires (catégorie, usage, offre...) et les valeurs restent
  const viderSaisieVehicule = () => {
    departFlotteRef.current = {};
    setImmatriculation('');
    setNumeroCarteBrune('');
    setNumeroChassis('');
    setNumeroMoteur('');
    setMarqueVehicule('');
    setMarqueId(0);
    setModeleVehicule('');
    setGenreVehicule('');
    setGenreId(0);
    setEnergie('');
    setEnergieId(0);
    setPuissanceFiscale('');
    setNombrePlace('');
    setChargeUtile('');
    setDateMec('');
    oublierGarantiesVehicule(CLE_SAISIE);
  };

  // Champs de la carte grise à remplir avant d'ajouter un nouveau véhicule de flotte (vidés à chaque ajout)
  const champsVehiculeManquants = () => [
    [!marqueVehicule, 'la marque'],
    [!genreVehicule, 'le genre'],
    [!energie, "l'énergie"],
    [!(Number(puissanceFiscale) > 0), codeCategorieTarif === '205' ? 'la cylindrée' : 'la puissance fiscale'],
    [chargeUtileRequise && !(Number(chargeUtile) > 0), 'la charge utile'],
    [!(Number(nombrePlace) > 0), 'le nombre de places'],
    [!dateMec, 'la date de 1re mise en circulation'],
  ].filter(([manque]) => manque).map(([, libelle]) => libelle);

  // Manuel NSIA v4 : RC selon la charge utile ou celle du tracteur routier ; utilitaire en catégorie de tourisme à confirmer
  const MESSAGE_CHARGE_UTILE = 'Renseignez la charge utile du véhicule : la RC de cette catégorie en dépend.';
  const MESSAGE_TRACTEUR = 'Tracteur routier : choisissez un usage « tracteur routier » pour lui appliquer la RC du tracteur.';
  const confirmerCategorieUtilitaire = async () => !utilitaireEnTourisme || confirmer({
    ton: 'attention',
    titre: `Véhicule utilitaire en catégorie ${codeCategorieTarif} ?`,
    message: `${Number(chargeUtile) > 0 ? `Charge utile de ${Number(chargeUtile).toLocaleString('fr-FR')} kg` : `Genre « ${genreVehicule} »`} : `
      + `la catégorie ${codeCategorieTarif} est tarifée à la puissance, comme un véhicule de tourisme.`,
    consequences: "Un véhicule de transport de marchandises relève de la catégorie 202 (biens de l'assuré) ou 203 (biens de tiers), "
      + 'dont la RC suit la charge utile.',
    confirmer: 'Garder la catégorie',
    annuler: 'Changer de catégorie',
  });

  const handleAjouterOuMajVehicule = async () => {
    const v = instantaneVehicule();
    if (!v.immatriculation) {
      toastError('Saisissez l\'immatriculation du véhicule.');
      return;
    }
    const manquants = editingFlotteIndex === null ? champsVehiculeManquants() : [];
    if (manquants.length) {
      toastError(`Renseignez ${manquants.join(', ').replace(/, ([^,]*)$/, ' et $1')} du véhicule ${v.immatriculation}.`);
      return;
    }
    if (tracteurSansUsage) {
      toastError(`${v.immatriculation} : ${MESSAGE_TRACTEUR}`);
      return;
    }
    if (editingFlotteIndex === null && !(await confirmerCategorieUtilitaire())) return;
    if (flotteVehicules.some((x, i) => i !== editingFlotteIndex && x.immatriculation === v.immatriculation)) {
      toastError(`Le véhicule ${v.immatriculation} est déjà dans la flotte.`);
      return;
    }
    if (flotteAssuree.some((x) => cleImmatriculation(x.immatriculation) === cleImmatriculation(v.immatriculation))) {
      toastError(`Le véhicule ${v.immatriculation} est déjà assuré par la flotte.`);
      return;
    }
    if (editingFlotteIndex !== null) {
      setFlotteVehicules((prev) => prev.map((x, i) => (i === editingFlotteIndex ? { ...x, ...v } : x)));
      setEditingFlotteIndex(null);
      success(`Véhicule ${v.immatriculation} mis à jour dans la flotte.`);
    } else {
      // Clé de la saisie : les pièces choisies pendant la saisie suivent le véhicule
      const cle = clePiecesSaisie;
      setClePiecesSaisie(nouvelleCleVehicule());
      setFlotteVehicules((prev) => [...prev, { ...v, cle, idDevisDetail: null, enregistre: false, origine: null }]);
      // Les garanties personnalisées pendant la saisie suivent le véhicule ajouté
      setGarantiesFlotte((prev) => {
        if (!prev[CLE_SAISIE]) return prev;
        const { [CLE_SAISIE]: saisie, ...reste } = prev;
        return { ...reste, [cle]: saisie };
      });
      success(`Véhicule ${v.immatriculation} ajouté à la flotte.`);
    }
    viderSaisieVehicule();
  };

  // Le véhicule en cours de modification prend ce qui est saisi à l'écran avant de passer à un
  // autre véhicule ou à une nouvelle saisie : sans ça, ses corrections étaient perdues sans
  // avertissement et le véhicule repartait à l'enregistrement avec ses anciennes valeurs.
  // Renvoie false si la saisie ne peut pas être reportée (immatriculation vide ou en double).
  const reporterVehiculeEnCours = () => {
    if (editingFlotteIndex === null) return true;
    const v = instantaneVehicule();
    if (!v.immatriculation) {
      toastError('Saisissez l\'immatriculation du véhicule en cours de modification.');
      return false;
    }
    if (flotteVehicules.some((x, i) => i !== editingFlotteIndex && x.immatriculation === v.immatriculation)) {
      toastError(`Le véhicule ${v.immatriculation} est déjà dans la flotte.`);
      return false;
    }
    if (flotteAssuree.some((x) => cleImmatriculation(x.immatriculation) === cleImmatriculation(v.immatriculation))) {
      toastError(`Le véhicule ${v.immatriculation} est déjà assuré par la flotte.`);
      return false;
    }
    setFlotteVehicules((prev) => prev.map((x, i) => (i === editingFlotteIndex ? { ...x, ...v } : x)));
    return true;
  };

  const handleModifierVehicule = (idx) => {
    if (idx === editingFlotteIndex || !reporterVehiculeEnCours()) return;
    chargerVehicule(flotteVehicules[idx]);
    setEditingFlotteIndex(idx);
    // La saisie d'un nouveau véhicule est abandonnée, ses garanties personnalisées aussi
    oublierGarantiesVehicule(CLE_SAISIE);
  };

  const handleNouveauVehicule = () => {
    if (!reporterVehiculeEnCours()) return;
    setEditingFlotteIndex(null);
    viderSaisieVehicule();
  };

  const handleAnnulerModificationVehicule = () => {
    setEditingFlotteIndex(null);
    viderSaisieVehicule();
  };

  const handleRetirerVehicule = async (idx) => {
    const veh = flotteVehicules[idx];
    if (!veh || !(await confirmer({
      ton: 'attention',
      titre: `Retirer le véhicule ${veh.immatriculation} ?`,
      message: 'Le véhicule sera retiré de la flotte de ce devis.',
      consequences: veh.enregistre ? "Le retrait sera pris en compte à l'enregistrement du devis." : undefined,
      confirmer: 'Retirer le véhicule',
    }))) return;
    if (veh.enregistre && veh.idDevisDetail) {
      setVehiculesRetires((prev) => [...prev, { idDevisDetail: veh.idDevisDetail, immatriculation: veh.immatriculation }]);
    }
    setFlotteVehicules((prev) => prev.filter((_, i) => i !== idx));
    oublierGarantiesVehicule(veh.cle);
    setPiecesFlotte((prev) => { const { [veh.cle]: _retirees, ...reste } = prev; return reste; });
    if (editingFlotteIndex === idx) handleAnnulerModificationVehicule();
    else if (editingFlotteIndex !== null && editingFlotteIndex > idx) setEditingFlotteIndex(editingFlotteIndex - 1);
    info(veh.enregistre
      ? `Véhicule ${veh.immatriculation} retiré : il sera supprimé du devis à l'enregistrement.`
      : `Véhicule ${veh.immatriculation} retiré de la flotte.`);
  };

  // Véhicules lus dans un fichier Excel (ImportFlotteModal) : ajoutés à la liste comme une saisie à la
  // main (mêmes champs, enregistrés avec le devis). Les garanties de l'offre marquées « Non » dans le
  // fichier sont retirées du véhicule, comme avec « Garanties de l'offre » (barème moins ces garanties).
  const [importFlotteOuvert, setImportFlotteOuvert] = useState(false);
  // Questionnaire prospect (?questionnaire=) : fiche de tarification du client, reprise par l'import des véhicules
  const qd = useQuestionnaireDevis();
  const [fichierQuestionnaire, setFichierQuestionnaire] = useState(null);
  const [repriseQuestionnaire, setRepriseQuestionnaire] = useState(false);
  const reprendreVehiculesQuestionnaire = async () => {
    if (!compagnieId) {
      toastError("Choisissez d'abord la compagnie et la catégorie (écran Contrat), puis reprenez les véhicules.");
      setStep(1);
      return;
    }
    setRepriseQuestionnaire(true);
    try {
      setFichierQuestionnaire(await qd.fichier());
      setImportFlotteOuvert(true);
    } catch {
      toastError('Fichier du questionnaire non téléchargé.');
    } finally {
      setRepriseQuestionnaire(false);
    }
  };
  useEffect(() => {
    if (createdQuote && qd.actif) qd.devisEtabli(createdQuote.numerodevis || createdQuote.numero_devis || '');
  }, [createdQuote]); // eslint-disable-line react-hooks/exhaustive-deps
  // Champs du véhicule que les fichiers ne donnent pas
  const defautsImport = () => ({
    codeAlarme: Number(systemeSecuriteId) || 0,
    systemeSecurite,
    dateMec,
    remorqueAttelee: false,
    numeroCarteBrune: '',
    numeroChassis: '',
    numeroMoteur: '',
    carburantAutreMatiere: false,
    transportEleves: false,
    transportEmployes: false,
    transportPassagerSupplementaire: false,
    // Case « NSIA Auto Plus » de l'écran Contrat : elle vaut pour toute la flotte
    nsiaAutoPlus: Boolean(nsiaAutoPlus),
  });
  // Formulaire assurance auto d'OREOLE (compte rendu du 12-10-2026) : le même fichier sert au devis mono
  // (un véhicule, repris dans l'écran Véhicule) et au devis flotte (plusieurs véhicules)
  const importerFichierVehicules = async (lignes, options = {}) => {
    if (options.format === 'formulaire' && lignes.length === 1 && !flotteVehicules.length) {
      setTypeContrat('MONO');
      const vehicule = { ...defautsImport(), ...lignes[0].Vehicule };
      chargerVehicule({ ...vehicule, nsiaAutoPlus: vehicule.nsiaAutoPlus || (Boolean(lignes[0].Vehicule?.dateMec) && autoPlusDOffice(vehicule)) });
      setValeurVenaleSaisie(!enRenouvellement && Number(lignes[0].Fichier?.ValeurVenale) > 0);
      success(`Véhicule ${lignes[0].Vehicule.immatriculation} repris du formulaire (devis mono) : vérifiez-le à l'écran Véhicule.`);
      return;
    }
    if (typeContrat !== 'FLOTTE') setTypeContrat('FLOTTE');
    await importerVehiculesFlotte(lignes, options);
  };
  // { remplacer: true } : le fichier remplace la flotte (choix par défaut de la fenêtre d'import) ; les
  // véhicules déjà enregistrés sont supprimés du devis à l'enregistrement, comme avec « Retirer »
  const importerVehiculesFlotte = async (lignes, { remplacer = false } = {}) => {
    const defauts = defautsImport();
    let ajouts = lignes.map((l) => ({
      ...defauts,
      ...l.Vehicule,
      // NSIA Auto Plus : case de l'écran Contrat, sinon d'office selon l'âge du véhicule (date du fichier)
      nsiaAutoPlus: defauts.nsiaAutoPlus || (Boolean(l.Vehicule?.dateMec) && autoPlusDOffice({ ...defauts, ...l.Vehicule })),
      cle: nouvelleCleVehicule(),
      idDevisDetail: null,
      enregistre: false,
      origine: null,
      importe: { ligne: l.Ligne, primeNetteFichier: l.Fichier?.PrimeNette ?? null },
    }));
    // Renouvellement : valeurs vénales du tableau de dépréciation, celles du fichier restant aux véhicules qu'il ne couvre pas
    if (enRenouvellement) {
      try {
        const venales = await quoteApi.calculerValeursVenales(ajouts.map(demandeVenale), dateEffet);
        ajouts = ajouts.map((v, i) => (venales[i] && venales[i].ValeurVenale !== null ? { ...v, valeurVenale: venales[i].ValeurVenale } : v));
      } catch (e) {
        toastError(`Tableau de dépréciation non appliqué, valeurs vénales du fichier gardées : ${messageEnregistrement(e)}.`);
      }
    }
    const retirees = new Map(lignes.map((l, i) => [ajouts[i].cle, new Set((l.GarantiesRetirees || []).map(Number))]));
    // Incorporation dans une affaire à tarif forfaitaire : la prime nette du fichier est celle du véhicule, sans
    // prorata (répartie sur ses garanties) ; sinon le fichier n'est qu'indicatif et le barème s'applique
    const primeFichier = (v) => (forfaitIncorporation ? Number(v.importe?.primeNetteFichier) || 0 : 0);
    const personnalisees = {};
    const echecs = [];
    const aPersonnaliser = ajouts.filter((v) => retirees.get(v.cle).size || primeFichier(v) > 0);
    for (let i = 0; i < aPersonnaliser.length; i += 4) {
      // eslint-disable-next-line no-await-in-loop
      await Promise.all(aPersonnaliser.slice(i, i + 4).map(async (v) => {
        try {
          const bareme = await chargerBaremeVehicule(v);
          const sans = retirees.get(v.cle);
          const garanties = bareme.map((g) => (sans.has(Number(g.id_garantie)) ? { ...g, acquise: false } : g));
          personnalisees[v.cle] = {
            garanties: primeFichier(v) > 0 ? ventilerPrimeFichier(garanties, primeFichier(v)) : garanties,
            signature: signatureTarif(v),
          };
        } catch {
          echecs.push(v.immatriculation);
        }
      }));
    }
    if (remplacer) {
      const enregistres = flotteVehicules.filter((v) => v.enregistre && v.idDevisDetail);
      setVehiculesRetires((prev) => [
        ...prev,
        ...enregistres
          .filter((v) => !prev.some((r) => r.idDevisDetail === v.idDevisDetail))
          .map((v) => ({ idDevisDetail: v.idDevisDetail, immatriculation: v.immatriculation })),
      ]);
      // Véhicule de la liste en cours de modification : il n'existe plus
      if (editingFlotteIndex !== null) handleAnnulerModificationVehicule();
      setFlotteVehicules(ajouts);
      setGarantiesFlotte((prev) => ({ ...(prev[CLE_SAISIE] && editingFlotteIndex === null ? { [CLE_SAISIE]: prev[CLE_SAISIE] } : {}), ...personnalisees }));
      success(`Flotte remplacée par les ${ajouts.length} véhicule${ajouts.length > 1 ? 's' : ''} du fichier`
        + (enregistres.length ? ` ; ${enregistres.length} véhicule${enregistres.length > 1 ? 's' : ''} déjà enregistré${enregistres.length > 1 ? 's' : ''} supprimé${enregistres.length > 1 ? 's' : ''} du devis à l'enregistrement.` : '.')
        + ' Enregistrez le devis pour les tarifer définitivement.');
    } else {
      setFlotteVehicules((prev) => [...prev, ...ajouts]);
      setGarantiesFlotte((prev) => ({ ...prev, ...personnalisees }));
      success(`${ajouts.length} véhicule${ajouts.length > 1 ? 's' : ''} ajouté${ajouts.length > 1 ? 's' : ''} à la flotte : enregistrez le devis pour les tarifer définitivement.`);
    }
    if (echecs.length) {
      toastError(forfaitIncorporation
        ? `Garanties « Non » ou prime du fichier non appliquées pour ${echecs.join(', ')} : ajustez-les avec « Garanties de l'offre ».`
        : `Garanties « Non » du fichier non retirées pour ${echecs.join(', ')} : ajustez-les avec « Garanties de l'offre ».`);
    }
    if (forfaitIncorporation) {
      const sansPrime = ajouts.filter((v) => !(primeFichier(v) > 0)).map((v) => v.immatriculation);
      if (sansPrime.length) {
        info(`Affaire forfaitaire : aucune prime nette dans le fichier pour ${sansPrime.join(', ')} ; prime annuelle du barème, sans prorata.`);
      }
    }
  };

  // Estimation du moteur pour le véhicule tel qu'il est saisi (celle d'avant une modification est ignorée)
  const estimationVehicule = (v) => {
    const estimation = estimationsFlotte[v.cle];
    return estimation?.empreinte === `${empreinteVehicule(v)}|${enteteDevis}` ? estimation : null;
  };

  // Primes par véhicule : celles de ses garanties personnalisées, celles enregistrées pour un
  // véhicule inchangé, sinon l'estimation du moteur
  const primesVehicule = (v) => {
    const perso = garantiesPersonnalisees(v);
    if (perso && !garantiesAReviser(v)) return calculerTotauxDevisAuto({ garanties: perso.garanties });
    return vehiculeAEnvoyer(v) ? estimationVehicule(v)?.totaux || null : v.primesEnregistrees || null;
  };

  // Véhicule désigné par sa clé tel qu'il sera enregistré (celui en cours de saisie ou de
  // modification tel qu'affiché à l'écran Véhicule)
  const vehiculeParCle = (cle) => (cle === CLE_SAISIE
    ? { ...instantaneVehicule(), cle: CLE_SAISIE }
    : flotteEffective().find((x) => x.cle === cle) || null);
  // Clé du véhicule affiché à l'écran Véhicule
  const cleVehiculeAffiche = () => (editingFlotteIndex !== null ? flotteVehicules[editingFlotteIndex]?.cle : CLE_SAISIE);

  // Garanties montrées à l'ouverture de « Garanties de l'offre » pour un véhicule
  const garantiesInitiales = (v) => {
    const perso = garantiesPersonnalisees(v);
    if (perso) return { origine: garantiesAReviser(v) ? 'perimees' : 'personnalisees', garanties: perso.garanties };
    if (!vehiculeAEnvoyer(v) && v.garantiesEnregistrees?.length) return { origine: 'enregistrees', garanties: v.garantiesEnregistrees };
    return { origine: 'bareme' };
  };

  // Résultat de « Garanties de l'offre » : null = barème, undefined = inchangé, liste = personnalisées
  const appliquerGarantiesVehicule = (cle, resultat) => {
    const v = vehiculeParCle(cle);
    setGarantiesOuvertes(null);
    if (!v || resultat === undefined) return;
    const nom = v.immatriculation || 'en saisie';
    if (resultat === null) {
      // Un véhicule enregistré repart au barème en étant renvoyé à sp_creation_devis
      setGarantiesFlotte((prev) => {
        const { [cle]: _ancien, ...reste } = prev;
        return v.enregistre && v.garantiesEnregistrees ? { ...reste, [cle]: { bareme: true } } : reste;
      });
      info(`Véhicule ${nom} : garanties du barème de l'offre.`);
      return;
    }
    setGarantiesFlotte((prev) => ({ ...prev, [cle]: { garanties: resultat, signature: signatureTarif(v) } }));
    success(`Garanties du véhicule ${nom} personnalisées : elles seront enregistrées avec le devis.`);
  };

  // Garanties de l'offre d'un véhicule calculées par le moteur CIMA (fn_garantie_offre) ; celles que
  // la compagnie n'admet pas pour l'âge du véhicule ne sont pas accordées d'office
  const baremeSelonAge = (lignes, v) => avecReglesGaranties(
    sansGarantiesNonAdmises(garantiesDepuisMoteur(lignes, v.nombrePlace), retireeDOffice(v)), v, true,
  );
  const chargerBaremeVehicule = async (v) => {
    try {
      const res = await quoteApi.calculateOffreGarantie(payloadMoteur(v));
      return await avecFormuleSecurite(baremeSelonAge(res?.data, v), v);
    } catch (e) {
      throw new Error(messageEnregistrement(e));
    }
  };

  const ouvrirGarantiesVehicule = (cle) => {
    if (!vehiculeParCle(cle)) return;
    if (!tauxTaxesAuto) {
      quoteApi.getTauxTaxesGaranties()
        .then((lignesTaux) => {
          const dateReference = dateEffet || new Date().toISOString().slice(0, 10);
          setTauxTaxesAuto(new Map((lignesTaux || [])
            .filter((t) => Number(t.produit) === 1 && t.debutvalidite <= dateReference && dateReference <= t.finvalidite)
            .map((t) => [Number(t.garantie), Number(t.tauxtaxe) || 0])));
        })
        .catch((e) => console.warn('Taux de taxe des garanties indisponibles : taxes estimées au prorata', e));
    }
    setGarantiesOuvertes({ cle });
  };

  // Liste de la flotte telle qu'elle sera enregistrée : le véhicule en cours de modification
  // est pris tel qu'affiché à l'écran Véhicule
  const flotteEffective = () => (editingFlotteIndex === null
    ? flotteVehicules
    : flotteVehicules.map((x, i) => (i === editingFlotteIndex ? { ...x, ...instantaneVehicule() } : x)));

  // À l'écran des primes d'une flotte : estimation des véhicules nouveaux ou modifiés (dont ceux
  // dont les garanties viennent d'être remises au barème)
  useEffect(() => {
    if (step === 3 && typeContrat === 'FLOTTE') estimerFlotte();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [step, typeContrat, garantiesFlotte]);

  const estimerFlotte = async (forcer = false) => {
    const aEstimer = flotteEffective().filter((v) => vehiculeAEnvoyer(v) && (forcer || !primesVehicule(v)));
    if (!aEstimer.length) return;
    setEstimationFlotteEnCours(true);
    try {
      const resultats = await Promise.all(aEstimer.map(async (v) => {
        const empreinte = `${empreinteVehicule(v)}|${enteteDevis}`;
        try {
          const res = await quoteApi.calculateOffreGarantie(payloadMoteur(v));
          const garantiesVehicule = await avecFormuleSecurite(baremeSelonAge(res?.data, v), v);
          // Offre sans garantie paramétrée pour cette compagnie : pas de prime à afficher (0 F tromperait)
          return [v.cle, {
            empreinte,
            totaux: garantiesVehicule.length ? calculerTotauxDevisAuto({ garanties: garantiesVehicule }) : null,
            sansGarantie: garantiesVehicule.length === 0,
            garanties: garantiesVehicule,
          }];
        } catch (e) {
          // Motif du refus conservé (ex. valeur accessoire supérieure à la valeur vénale), que
          // l'enregistrement opposerait aussi : il est affiché sur la ligne du véhicule
          return [v.cle, { empreinte, totaux: null, erreur: messageEnregistrement(e) }];
        }
      }));
      setEstimationsFlotte((prev) => ({ ...prev, ...Object.fromEntries(resultats) }));
      const echecs = aEstimer
        .map((v, i) => [v, resultats[i][1]])
        .filter(([, r]) => r.erreur)
        .map(([v, r]) => `${v.immatriculation} (${r.erreur})`);
      if (echecs.length) {
        toastError(`Primes non estimées pour ${echecs.join(', ')}. Corrigez le véhicule à l'écran Véhicule.`);
      }
    } finally {
      setEstimationFlotteEnCours(false);
    }
  };

  // ----------------------------------------------------
  // ÉCRAN 4 : CLIENT ASSURÉ
  // ----------------------------------------------------
  const [souscripteurId, setSouscripteurId] = useState(() => clients[0]?.id || 1);
  const [searchSouscripteur, setSearchSouscripteur] = useState('');
  const [nomAssure, setNomAssure] = useState('');
  // Assuré différent du souscripteur (devis rouvert) ; null = l'assuré est le souscripteur
  const [assureId, setAssureId] = useState(null);
  // Souscripteur retenu par l'utilisateur (devis rouvert, choix, création, recherche) : le premier client de la liste,
  // proposé d'office, ne donne pas le BNS
  const [souscripteurChoisi, setSouscripteurChoisi] = useState(false);
  // BNS de l'assuré selon son ancienneté sans sinistre (GET /api/auto/bns/) : { Annee, LibelleAnnee, Taux, AuChoix, Bareme }
  const [bnsInfo, setBnsInfo] = useState(null);
  const [telephoneClient, setTelephoneClient] = useState('+225 ');
  const [nomConducteur, setNomConducteur] = useState('');
  const [adresseConducteur, setAdresseConducteur] = useState('');
  const [categoriePermis, setCategoriePermis] = useState('INFO NON DISPONIBLE');
  const [numeroPermis, setNumeroPermis] = useState('');
  const [lieuHabitation, setLieuHabitation] = useState('');
  const [numeroConducteur, setNumeroConducteur] = useState('+225 ');

  // En-tête du devis flotte : s'il change (dates, compagnie, réduction, client…), tous les
  // véhicules sont recalculés à l'enregistrement
  const enteteDevis = JSON.stringify([
    Number(compagnieId), dateEmission, dateEffet, effectiveDateExpiration, Number(dureeId), Number(termeId),
    Number(reductionCommerciale) || 0, Number(bonusMalus) || 0, numeroPoliceCompagnie || '',
    classeSocio, sinistresResponsables, sinistresPartages, coefficientPrecedent, flotteVehiculesMoyen, flotteSinistres, flotteSp,
    Number(souscripteurId), Number(assureId) || 0,
  ]);
  const [enteteOrigine, setEnteteOrigine] = useState(null);
  const enteteModifiee = Boolean(enteteOrigine) && (enteteOrigine !== enteteDevis || reductionsAuDela);

  // BNS selon l'ancienneté sans sinistre de l'assuré à la date d'effet (production/bns_auto.py) : barème en liste les
  // premières années (choix de l'utilisateur), taux de l'année imposé ensuite. Sans souscripteur retenu (nouveau devis
  // avant l'écran Client) : barème en liste.
  const clientBns = souscripteurChoisi || step === ETAPE_CLIENT ? Number(assureId || souscripteurId) || 0 : 0;
  useEffect(() => {
    let actif = true;
    quoteApi.bnsAuto({ assure: clientBns, dateEffet })
      .then((r) => { if (actif) setBnsInfo(r); })
      .catch(() => { if (actif) setBnsInfo(null); });
    return () => { actif = false; };
  }, [clientBns, dateEffet]);
  useEffect(() => {
    if (!bnsInfo) return;
    const taux = Number(bonusMalus) || 0;
    if (!bnsInfo.AuChoix) {
      if (taux !== Number(bnsInfo.Taux)) setBonusMalus(Number(bnsInfo.Taux));
    } else if (!(bnsInfo.Bareme || []).some((l) => Number(l.Taux) === taux)) {
      setBonusMalus(Number(bnsInfo.Taux));
    }
  }, [bnsInfo, bonusMalus]);
  // Champ BNS (écran Contrat, après le choix du client) : barème en liste les années au choix, taux de l'année sinon
  const champBns = (style = {}) => (
    <div className="form-group" style={style}>
      <label className="form-label">
        {declarationBns.taux !== null
          ? (declarationBns.taux < 0 ? 'Malus' : typeContrat === 'FLOTTE' ? 'Bonus de la flotte' : 'BNS')
          : bnsInfo?.Malus != null ? 'Malus en cours'
            : clientBns && bnsInfo ? `BNS : ${bnsInfo.LibelleAnnee} sans sinistre` : 'BNS'}
      </label>
      {declarationBns.taux !== null || bnsInfo?.Malus != null ? (
        <input type="text" className="form-control" readOnly value={`${String(Math.abs(bnsEffectif)).replace('.', ',')} %`} />
      ) : bnsInfo?.AuChoix ? (
        <select className="form-control" value={String(Number(bonusMalus) || 0)} onChange={(e) => setBonusMalus(Number(e.target.value))}>
          {(bnsInfo.Bareme || []).map((l) => <option key={l.Annee} value={String(Number(l.Taux))}>{l.Libelle}</option>)}
        </select>
      ) : (
        <input type="text" className="form-control" readOnly value={`${String(Number(bonusMalus) || 0).replace('.', ',')} %`} />
      )}
    </div>
  );

  // NSIA (manuel tarifaire v4) : statut socioprofessionnel du conducteur habituel ; sinistres de l'année écoulée pour le
  // malus (mono) ou le bonus-malus de la flotte. Champs vides : BNS selon l'ancienneté sans sinistre
  const champNombre = (label, value, onChange, props = {}) => (
    <div className="form-group">
      <label className="form-label">{label}</label>
      <input
        type="number"
        min="0"
        className="form-control"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        {...props}
      />
    </div>
  );
  const champsReductionsNsia = () => {
    if (!reductionsNsia) return null;
    const vehicules = Number(flotteVehiculesMoyen) || 0;
    return (
      <>
        <div className="form-group">
          <label className="form-label">Statut socioprofessionnel du conducteur habituel</label>
          <select className="form-control" value={classeSocio} onChange={(e) => setClasseSocio(e.target.value)}>
            <option value="">-- Aucune réduction --</option>
            {CLASSES_SOCIOPROFESSIONNELLES.map((c) => (
              <option key={c.classe} value={c.classe}>{`${c.classe} - ${c.libelle} : ${tauxClasse(c.classe)} %`}</option>
            ))}
          </select>
        </div>
        {typeContrat === 'FLOTTE' ? (
          <>
            {champNombre('Nombre moyen de véhicules de l\'année écoulée', flotteVehiculesMoyen, setFlotteVehiculesMoyen, { step: '1' })}
            {vehicules > 0 && vehicules <= 10 && champNombre('Sinistres responsables de la flotte', flotteSinistres, setFlotteSinistres, { step: '1' })}
            {vehicules > 10 && champNombre('S/P de l\'année écoulée (%)', flotteSp, setFlotteSp, { step: '0.01' })}
          </>
        ) : (
          <>
            {champNombre('Sinistres responsables de l\'année écoulée', sinistresResponsables, setSinistresResponsables, { step: '1' })}
            {champNombre('Sinistres à responsabilité partagée', sinistresPartages, setSinistresPartages, { step: '1' })}
            {champNombre('Coefficient de l\'année précédente', coefficientPrecedent, setCoefficientPrecedent, {
              min: '1', max: '1.52', step: '0.01', placeholder: '1,00',
            })}
          </>
        )}
        {declarationBns.erreur && (
          <div className="form-group" style={{ color: 'var(--danger, #dc2626)', fontSize: '0.8rem', alignSelf: 'end' }}>
            {declarationBns.erreur}
          </div>
        )}
      </>
    );
  };

  // NSIA tarifie les véhicules de tourisme des sociétés en catégorie 212 (RC majorée de 5 %)
  const souscripteurSelectionne = clients.find((c) => String(c.id) === String(souscripteurId));
  const societeEnCategorie201 = souscripteurSelectionne?.typeclient === 'Entreprise'
    && categorieSelectionnee?.code === '201' && Boolean(categoriePersonneMorale);
  const passerEnCategoriePersonneMorale = () => {
    setCategorieId(categoriePersonneMorale.id);
    setCategorieContrat(categoriePersonneMorale.libelle);
    offreASuivreCategorieRef.current = true;
  };
  // Montré sous le souscripteur (écran Client) et sous la catégorie (écran Contrat, choisie après le client)
  const avertissementSociete = societeEnCategorie201 && (
    <div style={{ marginTop: '0.5rem', padding: '0.6rem 0.75rem', borderRadius: '8px', background: 'rgba(245, 158, 11, 0.12)', border: '1px solid rgba(245, 158, 11, 0.4)', color: '#f59e0b', fontSize: '0.8rem' }}>
      Ce souscripteur est une société : NSIA tarifie ses véhicules de tourisme en
      catégorie 212 (personnes morales, RC majorée de 5 %), pas en 201.
      <button
        type="button"
        className="btn btn-secondary"
        onClick={passerEnCategoriePersonneMorale}
        style={{ marginTop: '0.4rem', padding: '0.35rem 0.75rem', fontSize: '0.8rem', fontWeight: 700, borderRadius: '6px', display: 'block' }}
      >
        Passer en « {categoriePersonneMorale.libelle} »
      </button>
    </div>
  );

  // ----------------------------------------------------
  // MODE ÉDITION : préremplissage depuis un devis existant
  // (bouton « Modifier » du Registre des Devis, /user/quotes/auto?edit=<iddevis>)
  // ----------------------------------------------------
  const editIddevisParam = searchParams.get('edit');
  // Devis de renouvellement (page Renouvellement) : véhicules retarifés à l'enregistrement (âge, valeurs vénales)
  const renouvellementParam = searchParams.get('renouvellement') === '1';
  const [editIddevis, setEditIddevis] = useState(null);
  const [editIdDevisDetail, setEditIdDevisDetail] = useState(null);
  const [editIdAvenant, setEditIdAvenant] = useState(null);
  const [editNumeroDevis, setEditNumeroDevis] = useState('');
  const enRenouvellement = renouvellementParam || editIdAvenant === ID_AVENANT_RENOUVELLEMENT;
  const [isLoadingEdit, setIsLoadingEdit] = useState(Boolean(editIddevisParam));

  // Cotation NSIA EVO : devis mono d'une affaire nouvelle chez NSIA (ni reprise, ni renouvellement, ni incorporation)
  const vehiculeNsia = useMemo(() => ({
    immatriculation, idgenre: genreId, idenergie: energieId, idmarque: marqueId, puissance: puissanceFiscale, nombrePlace,
    valeurNeuf, valeurDeclaree: valeurVenale, valeurAccessoires: valeurAccessoire, dateCirculation: dateMec,
    remorque: remorqueAttelee, chargeUtile,
  }), [immatriculation, genreId, energieId, marqueId, puissanceFiscale, nombrePlace, valeurNeuf, valeurVenale, valeurAccessoire,
    dateMec, remorqueAttelee, chargeUtile]);
  const periodeNsia = useMemo(() => ({ dateEffet, dateExpiration: effectiveDateExpiration, dureeId: Number(dureeId) }),
    [dateEffet, effectiveDateExpiration, dureeId]);
  const nsia = useCotationNsia({
    concerne: typeContrat === 'MONO' && Boolean(isNsiaCompany) && !enIncorporation && !enRenouvellement
      && (!editIdAvenant || Number(editIdAvenant) === 1),
    categorie: codeCategorieTarif,
    idclient: souscripteurChoisi ? souscripteurId : null,
    idmarque: marqueId,
    iddevis: editIddevis,
    vehicule: vehiculeNsia,
    periode: periodeNsia,
    nsiaAutoPlus,
    modeleOreole: modeleVehicule,
    offreOreole: offreSelectionneeObj?.libelle,
    // Même parcours que LE PHARE : les choix NSIA suivent les formules, le système de sécurité et les garanties cochées
    formuleSecurite: formulesSecurite.find((f) => f.code === formuleSecuriteCode)?.libelle || '',
    assistance: formulesAssistance.find((f) => Number(f.id) === Number(formuleAssistanceId))?.libelle || '',
    systemeSecurite: systemesSecurite.find((s) => Number(s.id) === Number(systemeSecuriteId))?.libelle || '',
    garantiesLePhare: garanties,
    baremeOreole: baremeOreoleTtc,
  });
  const montantsNsiaCotes = JSON.stringify(nsia.montants);
  useEffect(() => { setMontantsNsia(nsia.montants); }, [montantsNsiaCotes]); // eslint-disable-line react-hooks/exhaustive-deps

  // Cotation NSIA d'une flotte d'affaire nouvelle chez NSIA (nsia/CotationFlotteNsia.jsx) : tous les véhicules dans une
  // même cotation, mêmes choix proposés qu'en mono d'après la saisie LE PHARE ; le serveur impose le prix au devis
  const vehiculesFlotteNsiaListe = typeContrat === 'FLOTTE' && isNsiaCompany ? flotteEffective().map((v) => ({
    cle: String(v.immatriculation || '').toUpperCase().replace(/[^A-Z0-9]/g, ''),
    immatriculation: String(v.immatriculation || '').trim().toUpperCase(),
    categorie: categories.find((cat) => Number(cat.id) === Number(v.idTarif))?.code || '',
    idmarque: Number(v.idMarque) || 0,
    vehicule: {
      immatriculation: v.immatriculation, idgenre: v.idGenreVehicule, idenergie: v.codeCarburant, idmarque: v.idMarque,
      puissance: v.puissanceFiscale, nombrePlace: v.nombrePlace, valeurNeuf: v.valeurNeuf, valeurDeclaree: v.valeurVenale,
      valeurAccessoires: v.valeurAccessoire, dateCirculation: v.dateMec, remorque: v.remorqueAttelee, chargeUtile: v.chargeUtile,
    },
    offreOreole: offresList.find((o) => Number(o.id) === Number(v.idOffre))?.libelle || '',
    modeleOreole: v.modeleVehicule || '',
    formuleSecurite: formulesSecurite.find((fs) => fs.code === v.codeFormuleSecuriteRoutiere)?.libelle || '',
    assistance: formulesAssistance.find((fa) => Number(fa.id) === Number(v.idOptionAssistance))?.libelle || '',
    systemeSecurite: systemesSecurite.find((s) => Number(s.id) === Number(v.codeAlarme))?.libelle || '',
    nsiaAutoPlus: Boolean(v.nsiaAutoPlus),
    garantiesLePhare: garantiesConnuesFlotte(v).map((g) => ({ nom: g.nom, acquise: Boolean(g.acquise) })),
  })) : [];
  const signatureFlotteNsia = JSON.stringify(vehiculesFlotteNsiaListe);
  const vehiculesFlotteNsia = useMemo(() => vehiculesFlotteNsiaListe, [signatureFlotteNsia]); // eslint-disable-line react-hooks/exhaustive-deps
  const flotteNsia = useCotationFlotteNsia({
    concerne: typeContrat === 'FLOTTE' && Boolean(isNsiaCompany) && !enIncorporation && !enRenouvellement
      && (!editIdAvenant || Number(editIdAvenant) === 1),
    idclient: souscripteurChoisi ? souscripteurId : null,
    iddevis: editIddevis,
    vehicules: vehiculesFlotteNsia,
    periode: periodeNsia,
  });
  // Devis repris d'URANUS sans véhicule en base
  const [avertissementReprise, setAvertissementReprise] = useState('');

  // ----------------------------------------------------
  // BROUILLON : saisie non terminée enregistrée en base (/api/brouillons/) pour être reprise
  // plus tard depuis n'importe quel poste (registre des devis > Brouillons en cours,
  // /user/quotes/auto?brouillon=<id>)
  // ----------------------------------------------------
  const brouillonParam = searchParams.get('brouillon');
  const [brouillonId, setBrouillonId] = useState(null);
  const [enregistrementBrouillon, setEnregistrementBrouillon] = useState(false);
  // Champs du formulaire conservés dans le brouillon : [valeur courante, setter]
  const champsBrouillon = {
    typeContrat: [typeContrat, setTypeContrat],
    numeroPoliceCompagnie: [numeroPoliceCompagnie, setNumeroPoliceCompagnie],
    compagnieId: [compagnieId, setCompagnieId],
    compagnie: [compagnie, setCompagnie],
    categorieId: [categorieId, setCategorieId],
    categorieContrat: [categorieContrat, setCategorieContrat],
    usageId: [usageId, setUsageId],
    usageVehicule: [usageVehicule, setUsageVehicule],
    carrosserieId: [carrosserieId, setCarrosserieId],
    carrosserie: [carrosserie, setCarrosserie],
    reductionCommerciale: [reductionCommerciale, setReductionCommerciale],
    bonusMalus: [bonusMalus, setBonusMalus],
    classeSocio: [classeSocio, setClasseSocio],
    sinistresResponsables: [sinistresResponsables, setSinistresResponsables],
    sinistresPartages: [sinistresPartages, setSinistresPartages],
    coefficientPrecedent: [coefficientPrecedent, setCoefficientPrecedent],
    flotteVehiculesMoyen: [flotteVehiculesMoyen, setFlotteVehiculesMoyen],
    flotteSinistres: [flotteSinistres, setFlotteSinistres],
    flotteSp: [flotteSp, setFlotteSp],
    termeContrat: [termeContrat, setTermeContrat],
    termeId: [termeId, setTermeId],
    dateEffet: [dateEffet, setDateEffet],
    dureeId: [dureeId, setDureeId],
    dureeContrat: [dureeContrat, setDureeContrat],
    customDateExpiration: [customDateExpiration, setCustomDateExpiration],
    energieId: [energieId, setEnergieId],
    energie: [energie, setEnergie],
    systemeSecuriteId: [systemeSecuriteId, setSystemeSecuriteId],
    systemeSecurite: [systemeSecurite, setSystemeSecurite],
    formuleSecuriteCode: [formuleSecuriteCode, setFormuleSecuriteCode],
    formuleAssistanceId: [formuleAssistanceId, setFormuleAssistanceId],
    marqueId: [marqueId, setMarqueId],
    marqueVehicule: [marqueVehicule, setMarqueVehicule],
    genreId: [genreId, setGenreId],
    genreVehicule: [genreVehicule, setGenreVehicule],
    typeCommercial: [typeCommercial, setTypeCommercial],
    remorqueAttelee: [remorqueAttelee, setRemorqueAttelee],
    modeleVehicule: [modeleVehicule, setModeleVehicule],
    puissanceFiscale: [puissanceFiscale, setPuissanceFiscale],
    chargeUtile: [chargeUtile, setChargeUtile],
    nombrePlace: [nombrePlace, setNombrePlace],
    valeurNeuf: [valeurNeuf, setValeurNeuf],
    valeurVenale: [valeurVenale, setValeurVenale],
    valeurAccessoire: [valeurAccessoire, setValeurAccessoire],
    immatriculation: [immatriculation, setImmatriculation],
    numeroCarteBrune: [numeroCarteBrune, setNumeroCarteBrune],
    numeroChassis: [numeroChassis, setNumeroChassis],
    numeroMoteur: [numeroMoteur, setNumeroMoteur],
    dateMec: [dateMec, setDateMec],
    carburantAutreMatiere: [carburantAutreMatiere, setCarburantAutreMatiere],
    transportEleves: [transportEleves, setTransportEleves],
    transportEmployes: [transportEmployes, setTransportEmployes],
    transportPassagerSupplementaire: [transportPassagerSupplementaire, setTransportPassagerSupplementaire],
    nsiaAutoPlus: [nsiaAutoPlus, setNsiaAutoPlus],
    flotteVehicules: [flotteVehicules, setFlotteVehicules],
    garantiesFlotte: [garantiesFlotte, setGarantiesFlotte],
    vehiculesRetires: [vehiculesRetires, setVehiculesRetires],
    editingFlotteIndex: [editingFlotteIndex, setEditingFlotteIndex],
    enteteOrigine: [enteteOrigine, setEnteteOrigine],
    offreId: [offreId, setOffreId],
    offreSelectionnee: [offreSelectionnee, setOffreSelectionnee],
    isEditingPrimes: [isEditingPrimes, setIsEditingPrimes],
    primesImposees: [primesImposees, setPrimesImposees],
    deletedGaranties: [deletedGaranties, setDeletedGaranties],
    garanties: [garanties, setGaranties],
    editedExtras: [editedExtras, setEditedExtras],
    ligneCumul: [ligneCumul, setLigneCumul],
    souscripteurId: [souscripteurId, setSouscripteurId],
    searchSouscripteur: [searchSouscripteur, setSearchSouscripteur],
    nomAssure: [nomAssure, setNomAssure],
    assureId: [assureId, setAssureId],
    souscripteurChoisi: [souscripteurChoisi, setSouscripteurChoisi],
    telephoneClient: [telephoneClient, setTelephoneClient],
    nomConducteur: [nomConducteur, setNomConducteur],
    adresseConducteur: [adresseConducteur, setAdresseConducteur],
    categoriePermis: [categoriePermis, setCategoriePermis],
    numeroPermis: [numeroPermis, setNumeroPermis],
    lieuHabitation: [lieuHabitation, setLieuHabitation],
    numeroConducteur: [numeroConducteur, setNumeroConducteur],
    editIddevis: [editIddevis, setEditIddevis],
    editIdDevisDetail: [editIdDevisDetail, setEditIdDevisDetail],
    editIdAvenant: [editIdAvenant, setEditIdAvenant],
  };

  const handleSaveDraft = async () => {
    setEnregistrementBrouillon(true);
    const donnees = Object.fromEntries(Object.entries(champsBrouillon).map(([cle, [valeur]]) => [cle, valeur]));
    const client = clients.find((c) => String(c.id) === String(souscripteurId));
    const vehicule = [marqueVehicule, immatriculation].filter(Boolean).join(' ');
    const libelle = [client?.nomcomplet || nomAssure, vehicule].filter(Boolean).join(' - ') || 'Devis automobile sans client';
    const charge = { type_brouillon: 'DEVIS_AUTO', libelle, etape: step, donnees, iddevis: editIddevis || null };
    try {
      const res = brouillonId ? await brouillonApi.update(brouillonId, charge) : await brouillonApi.create(charge);
      setBrouillonId(res.data.id);
      success('Brouillon enregistré : vous pourrez le reprendre depuis le registre des devis (Brouillons en cours).');
    } catch (e) {
      console.error('Enregistrement du brouillon impossible', e);
      toastError(`Le brouillon n'a pas été enregistré : ${e?.response?.data?.detail || e.message}.`);
    } finally {
      setEnregistrementBrouillon(false);
    }
  };

  // Reprise d'un brouillon : restaure tout le formulaire et l'étape où la saisie s'était arrêtée
  useEffect(() => {
    if (!brouillonParam) return undefined;
    let actif = true;
    (async () => {
      try {
        const brouillon = await brouillonApi.get(brouillonParam);
        if (!actif || !brouillon) return;
        const donnees = brouillon.donnees || {};
        Object.entries(champsBrouillon).forEach(([cle, [, setter]]) => {
          if (Object.prototype.hasOwnProperty.call(donnees, cle)) setter(donnees[cle]);
        });
        // Garanties et primes du brouillon conservées telles quelles (comme un devis rouvert) :
        // le bouton « Recalculer CIMA » reste disponible pour repartir du barème
        garantiesChargeesDuDevisRef.current = Array.isArray(donnees.garanties) && donnees.garanties.length > 0;
        setBrouillonId(brouillon.id);
        setStep(Number(brouillon.etape) || 1);
        info(`Brouillon « ${brouillon.libelle || brouillon.id} » repris.`);
      } catch (e) {
        console.error('Reprise du brouillon impossible', e);
        toastError('Impossible de reprendre ce brouillon.');
      }
    })();
    return () => { actif = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [brouillonParam]);

  // Chargement automatique des garanties réellement liées à l'offre (stdoffregarantie),
  // relancé à chaque changement d'une donnée d'entrée du moteur (calculPayload), sans
  // attendre un clic manuel. calculPayload dépend aussi de offresList via idTarifCalcul :
  // la liste réelle (avec le vrai idTarif de chaque offre) arrive souvent APRÈS le
  // chargement du devis en édition.
  useEffect(() => {
    // Pendant le chargement d'un devis existant, on attend que ses garanties
    // réellement enregistrées soient chargées avant d'envisager un recalcul -
    // sinon un appel lancé avec les valeurs par défaut (avant l'arrivée des
    // vraies données) pourrait, selon le timing réseau, écraser ces garanties.
    // En mode "Imposer la prime" (en cours ou enregistré), on ne réécrase pas non plus les primes saisies.
    if (isLoadingEdit || garantiesChargeesDuDevisRef.current || impositionActive) return undefined;
    if (!(offreId && categorieId && compagnieId)) return undefined;
    if (typeContrat === 'FLOTTE' && !dateMec) return undefined;
    const timer = setTimeout(() => handleRecalculateApi(true), 400);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [calculPayload, categorieId, isLoadingEdit, impositionActive, relanceCalcul]);

  // Renouvellement d'une flotte : date d'effet modifiée, la valeur vénale des véhicules qui suivent le tableau de dépréciation est
  // recalculée (une autre valeur saisie dans le devis est gardée)
  const dateVenalesRef = useRef('');
  useEffect(() => {
    if (!enRenouvellement || isLoadingEdit || typeContrat !== 'FLOTTE' || !dateEffet || dateVenalesRef.current === dateEffet) return undefined;
    if (!dateVenalesRef.current) {
      dateVenalesRef.current = dateEffet;
      return undefined;
    }
    let actif = true;
    const minuterie = setTimeout(async () => {
      try {
        const demandes = flotteVehicules.map(demandeVenale);
        const [avant, apres] = await Promise.all([dateVenalesRef.current, dateEffet].map((date) => quoteApi.calculerValeursVenales(demandes, date)));
        if (!actif) return;
        dateVenalesRef.current = dateEffet;
        const nouvelles = new Map(flotteVehicules
          .map((v, i) => [v.cle, avant[i]?.ValeurVenale === Number(v.valeurVenale) ? apres[i]?.ValeurVenale : null])
          .filter(([, valeur]) => valeur !== null && valeur !== undefined));
        setFlotteVehicules((prev) => prev.map((v) => (nouvelles.has(v.cle) ? { ...v, valeurVenale: nouvelles.get(v.cle) } : v)));
      } catch (e) {
        if (actif) toastError(`Valeurs vénales de la flotte non recalculées : ${messageEnregistrement(e)}.`);
      }
    }, 400);
    return () => { actif = false; clearTimeout(minuterie); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [dateEffet, enRenouvellement, isLoadingEdit, typeContrat]);

  // Garde la catégorie sélectionnée cohérente avec la liste filtrée par branche :
  // aligne le libellé sur l'id (ex: devis rechargé en édition), sinon bascule sur la 1re catégorie disponible
  useEffect(() => {
    if (categories.length === 0) return;
    const byId = categories.find((cat) => Number(cat.id) === Number(categorieId));
    if (byId) {
      if (byId.libelle !== categorieContrat) setCategorieContrat(byId.libelle);
      return;
    }
    const byLibelle = categories.find((cat) => cat.libelle === categorieContrat);
    if (byLibelle) {
      setCategorieId(byLibelle.id);
      return;
    }
    if (!editIddevisParam && !brouillonParam) {
      const premiere = categories.find((cat) => !estTarifSpecifique(cat)) || categories[0];
      setCategorieId(premiere.id);
      setCategorieContrat(premiere.libelle);
    }
  }, [categories, categorieId, categorieContrat, editIddevisParam, brouillonParam]);

  // Carrosseries filtrées selon l'usage sélectionné (liaison stdcarrosserie_Usages).
  // Si aucune carrosserie n'est paramétrée pour cet usage, toutes restent proposées.
  const carrosseriesFiltrees = useMemo(() => {
    const liees = carrosseries.filter((car) => (car.usages || []).includes(Number(usageId)));
    return liees.length > 0 ? liees : carrosseries;
  }, [carrosseries, usageId]);

  // Même logique de cohérence que pour la catégorie : la carrosserie choisie doit appartenir à la liste filtrée
  useEffect(() => {
    if (carrosseriesFiltrees.length === 0) return;
    const byId = carrosseriesFiltrees.find((car) => Number(car.id) === Number(carrosserieId));
    if (byId) {
      if (byId.libelle !== carrosserie) setCarrosserie(byId.libelle);
      return;
    }
    const byLibelle = carrosseriesFiltrees.find((car) => car.libelle === carrosserie);
    if (byLibelle) {
      setCarrosserieId(byLibelle.id);
      return;
    }
    if (!editIddevisParam && !brouillonParam) {
      setCarrosserieId(carrosseriesFiltrees[0].id);
      setCarrosserie(carrosseriesFiltrees[0].libelle);
    }
  }, [carrosseriesFiltrees, carrosserieId, carrosserie, editIddevisParam, brouillonParam]);

  // Date AAAA-MM-JJ d'une valeur API : la partie date est reprise telle quelle, sans passer par
  // new Date() qui la décalait d'un jour selon le fuseau horaire du poste.
  const toIsoDate = (v) => {
    if (!v) return '';
    const iso = String(v).match(/^(\d{4}-\d{2}-\d{2})/);
    if (iso) return iso[1];
    const d = new Date(v);
    return isNaN(d.getTime()) ? '' : d.toISOString().split('T')[0];
  };

  useEffect(() => {
    if (!editIddevisParam || clients.length === 0) return;
    let isMounted = true;
    (async () => {
      try {
        // Devis repris d'URANUS sans véhicule en base : /devisdetail répond 404, l'en-tête
        // (stddevis) est alors relu seul pour garder dates, client, compagnie et montants
        const lignes = await quoteApi.getDevisDetailsAuto(editIddevisParam).catch((e) => {
          if (e?.response?.status === 404) return [];
          throw e;
        });
        const dd = lignes[0] || {};
        const d = dd.iddevis || (lignes.length ? {} : (await quoteApi.getQuote(editIddevisParam))?.raw || {});
        // Réduction socioprofessionnelle et sinistres déclarés (NSIA) : la réduction enregistrée les combine
        const reductionsEnregistrees = lignes.length
          ? ((await quoteApi.reductionsAuto(editIddevisParam).catch(() => null))?.Vehicules || [])[0] || null
          : null;
        if (!isMounted) return;
        if (!d.iddevis) throw new Error('devis introuvable');
        setAvertissementReprise(lignes.length ? '' : (
          'Aucun véhicule ni aucune garantie n\'est enregistré pour ce devis : seuls l\'en-tête et les montants sont disponibles. '
          + 'Complétez le véhicule puis « Recalculer CIMA » avant d\'enregistrer.'
        ));

        if (d.confirme) {
          toastError('Ce devis est déjà confirmé (converti en police) : il ne peut plus être modifié ici.');
          navigate('/user/quotes');
          return;
        }

        setEditIddevis(d.iddevis || Number(editIddevisParam));
        setEditIdDevisDetail(dd.iddevisdetail || null);
        setEditIdAvenant(Number(d.avenant?.IdAvenant ?? d.avenant) || null);
        setEditNumeroDevis(d.numerodevis || '');

        // Contrat & tarification
        setTypeContrat(d.flotte ? 'FLOTTE' : 'MONO');
        // Flotte : la case « NSIA Auto Plus » vaut pour tous les véhicules ; cochée si un véhicule au moins a
        // la garantie (un véhicule trop récent ne l'a pas, même case cochée)
        const autoPlusFlotte = lignes.some((l) => (l.garanties_enregistrees || []).some(
          (g) => Number(g.IdGarantie) === ID_SOUS_GARANTIE_NSIA_AUTO_PLUS && g.Acquise,
        ));
        if (d.flotte) {
          // Chaque véhicule enregistré, avec ses garanties : inchangé, il ne sera pas renvoyé
          // (ses primes enregistrées sont conservées) ; modifié ou retiré, il le sera à l'enregistrement
          const vehicules = lignes.map((l) => {
            // Montants stockés sur le véhicule, ceux que sp_finalisation_devis additionne
            // (stddevisdetail.primenette = somme des garanties, CEDEAO comprise, FGA non compris)
            const cedeao = (l.garanties_enregistrees || [])
              .filter((g) => Number(g.IdGarantie) === ID_SOUS_GARANTIE_CEDEAO)
              .reduce((s, g) => s + (Number(g.PrimeNette) || 0), 0);
            const v = {
              ...vehiculeDepuisDetail(l),
              nsiaAutoPlus: autoPlusFlotte,
              cle: `d${l.iddevisdetail}`,
              idDevisDetail: l.iddevisdetail,
              enregistre: true,
              // Immatriculation en base : ses pièces y sont rattachées (corrigée, elle les emporte à l'enregistrement)
              immatEnregistree: l.matricule,
              // Garanties du véhicule en base, montrées par « Garanties de l'offre » tant qu'il est
              // inchangé ; dans l'ordre du barème (RC en tête), rendu par le serveur
              garantiesEnregistrees: garantiesDepuisDevis(l.garanties_enregistrees, Number(l.nombreplace) || 5),
              primesEnregistrees: {
                pa: Number(l.primeannuelle) || 0,
                pn: (Number(l.primenette) || 0) - cedeao,
                taxe: Number(l.taxeenregistrement) || 0,
                fga: Number(l.fga) || 0,
                cedeao,
              },
            };
            // Renouvellement : aucun véhicule n'est « inchangé », tous repartent au barème à l'enregistrement
            return { ...v, origine: renouvellementParam ? null : empreinteVehicule(v) };
          });
          setFlotteVehicules(vehicules);
          setVehiculesRetires([]);
          setGarantiesFlotte({});
          setPiecesFlotte({});
          // L'écran Véhicule montre le premier véhicule, en modification
          if (vehicules.length) setEditingFlotteIndex(0);
        }
        setNumeroPoliceCompagnie(d.numero_police_compagnie || '');
        // d.compagnie peut être soit un id simple, soit l'objet compagnie complet
        // selon le point d'API - gérer les deux pour ne jamais obtenir NaN
        // (NaN est falsy et empêcherait silencieusement le calcul des garanties).
        const compagnieIdFromDevis = d.compagnie?.IdCompagnie ?? d.compagnie;
        if (compagnieIdFromDevis !== undefined && compagnieIdFromDevis !== null) {
          setCompagnieId(Number(compagnieIdFromDevis));
        }
        setReductionCommerciale(Number(reductionsEnregistrees?.TauxReductionCommerciale ?? dd.taux_reduction ?? 0));
        setBonusMalus(Number(dd.bns || d.bonus_malus || 0));
        setReductionsAuDela(lignes.some((l) => Math.max(0, Number(l.bns) || 0) + (Number(l.taux_reduction) || 0)
          > plafonnerReductions({ bns: 0 }).total + 0.005));
        const champ = (v) => (v === null || v === undefined ? '' : String(v));
        setClasseSocio(reductionsEnregistrees?.ClasseSocioprofessionnelle || '');
        setSinistresResponsables(champ(reductionsEnregistrees?.SinistresResponsables));
        setSinistresPartages(champ(reductionsEnregistrees?.SinistresPartages));
        setCoefficientPrecedent(champ(reductionsEnregistrees?.CoefficientPrecedent));
        setFlotteVehiculesMoyen(champ(reductionsEnregistrees?.FlotteVehiculesMoyen));
        setFlotteSinistres(champ(reductionsEnregistrees?.FlotteSinistres));
        setFlotteSp(champ(reductionsEnregistrees?.FlotteSp));
        // Les menus Durée et Terme affichent le libellé : il doit suivre l'id enregistré
        // Durée libre et terme « Autre » vont ensemble (anciens devis « Divers » compris)
        const charge = termeEtDureeEnregistres(d.idterme, d.idduree);
        setDureeId(charge.dureeId);
        setDureeContrat(libelleDuree(charge.dureeId));
        setTermeId(charge.termeId);
        setTermeContrat(libelleTerme(charge.termeId));
        setDateEffet(toIsoDate(d.dateeffet) || dateEffet);
        setCustomDateExpiration(toIsoDate(d.dateexpiration));
        setDateExpirationIncorporation(toIsoDate(d.dateexpiration));

        // Véhicule (le premier pour une flotte) ; devis sans véhicule en base : seule l'offre
        // de l'en-tête est reprise, le reste de l'écran Véhicule est à compléter
        if (lignes.length) chargerVehicule(d.flotte ? { ...vehiculeDepuisDetail(dd), nsiaAutoPlus: autoPlusFlotte } : vehiculeDepuisDetail(dd));
        const idOffreDevis = dd.idoffre || d.offre?.IdOffre || d.offre;
        if (idOffreDevis) setOffreId(Number(idOffreDevis));

        // Garanties réellement enregistrées pour ce devis (stddevisdetgarantie) : sans
        // ça, l'écran ne peut qu'afficher les 6 garanties par défaut ou recalculer à
        // neuf via le moteur CIMA, écrasant silencieusement primes imposées/acquises
        // telles qu'elles ont été réellement enregistrées à la création du devis.
        // Devis sans véhicule en base : aucune garantie, mais les montants de l'en-tête restent
        // affichés et le recalcul automatique (sur un véhicule vide) est bloqué.
        const garantiesDevis = Array.isArray(dd.garanties_enregistrees) ? dd.garanties_enregistrees : [];
        if (garantiesDevis.length > 0 || lignes.length === 0) {
          const garantiesEnregistrees = garantiesDepuisDevis(garantiesDevis, Number(dd.nombreplace) || 5);
          garantiesEnregistreesRef.current = garantiesEnregistrees;
          setGaranties(garantiesEnregistrees);
          garantiesChargeesDuDevisRef.current = true;
          // Devis à primes imposées (stddevis.primeimposee) : l'imposition reste active, pour
          // que l'enregistrement repasse ces primes au lieu de les recalculer au barème. Pas en
          // flotte : sp_correction_devis appliquerait les garanties d'un véhicule à tous les autres
          // (les véhicules inchangés d'une flotte gardent de toute façon leurs primes enregistrées).
          setPrimesImposees(!d.flotte && Boolean(d.prime_imposee) && !renouvellementParam);
          // Renouvellement : garanties recalculées par le moteur (nouvelles dates, valeur vénale selon l'âge)
          if (renouvellementParam) garantiesChargeesDuDevisRef.current = false;

          // Totaux de l'en-tête (stddevis). stddevis.primenette inclut le FGA, et la CEDEAO pour un
          // devis calculé (TTC = prime nette + accessoire + taxe) ; un devis à primes imposées
          // (sp_maj_manuelle_primes) l'enregistre sans la CEDEAO. L'écran manipule la prime nette
          // hors FGA et hors CEDEAO : la CEDEAO n'y est ajoutée qu'une fois.
          const fgaEnregistre = Number(d.fga || 0);
          const cedeaoEnregistree = Number(d.cedeao || 0);
          const pnHorsFga = Number(d.primenette || 0) - fgaEnregistre;
          const pnInclutCedeao = cedeaoDansPrimeNette({
            primenette: d.primenette,
            accessoire: d.accessoire,
            taxe: d.taxe,
            cedeao: d.cedeao,
            primettc: d.primettc,
            primeImposee: Boolean(d.prime_imposee),
            arrondiNsia: Number(d.compagnie?.IdCompagnie ?? d.compagnie) === 1,
          });
          setTotauxEnregistres({
            pa: Number(d.primeannuelle || 0),
            pn: pnInclutCedeao ? pnHorsFga - cedeaoEnregistree : pnHorsFga,
            taxe: Number(d.taxe || 0),
            fga: fgaEnregistre,
            accessoire: Number(d.accessoire || 0),
            cedeao: Number(d.cedeao || 0),
            ttc: Number(d.primettc || 0),
          });
          devisRouvertRef.current = { numero: d.numerodevis, primeImposee: Boolean(d.prime_imposee) };
        }

        // Souscripteur / conducteur - d.client peut être un id simple ou l'objet
        // client complet ({IdClient, Nom, ...}) selon le point d'API : gérer les
        // deux, sinon la comparaison vaut "[object Object]" et ne matche jamais,
        // laissant le client du devis sur la valeur par défaut au lieu de la vraie.
        const idClientDevis = d.client?.IdClient ?? d.client;
        const client = clients.find((c) => String(c.id) === String(idClientDevis));
        if (client) {
          setSouscripteurId(client.id);
          setSouscripteurChoisi(true);
          setSearchSouscripteur(client.nomcomplet || '');
          setTelephoneClient(client.telephone || '+225 ');
          // Client déjà connu : le devis rouvert s'ouvre sur l'écran Contrat
          setStep((etape) => (etape === ETAPE_CLIENT ? 1 : etape));
        }
        // Assuré distinct du souscripteur (devis repris d'URANUS) : conservé tel quel
        const idAssureDevis = d.assure?.IdClient ?? d.assure;
        setAssureId(idAssureDevis && String(idAssureDevis) !== String(idClientDevis) ? Number(idAssureDevis) : null);
        setNomConducteur(dd.conducteur || '');
        setAdresseConducteur(dd.adressecnd || '');
        setNumeroPermis(dd.permis || '');

        success(`Devis ${d.numerodevis} chargé pour ajustement.`);
      } catch (err) {
        console.error('Erreur chargement devis pour édition:', err);
        toastError("Impossible de charger ce devis pour le modifier.");
        navigate('/user/quotes');
      } finally {
        if (isMounted) setIsLoadingEdit(false);
      }
    })();
    return () => { isMounted = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [editIddevisParam, clients]);

  // En-tête du devis rouvert, tel que chargé : sa modification fera recalculer tous les véhicules
  useEffect(() => {
    if (editIddevis && !isLoadingEdit && enteteOrigine === null) setEnteteOrigine(enteteDevis);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [editIddevis, isLoadingEdit]);

  // Réduction commerciale ramenée à ce que laisse le BNS (client choisi après la saisie, devis rouvert, renouvellement), une
  // fois le BNS du client connu ; les garanties d'un devis rouvert sont alors recalculées
  useEffect(() => {
    if (isLoadingEdit || !(Number(reductionCommerciale) > reductionCommercialeMax)) return undefined;
    const minuterie = setTimeout(() => {
      garantiesChargeesDuDevisRef.current = false;
      setReductionCommerciale(reductionCommercialeMax);
      setRelanceCalcul((n) => n + 1);
      warning(`Réduction commerciale ramenée à ${String(reductionCommercialeMax).replace('.', ',')} % : ${plafondReductions.total} % de réductions au plus, BNS compris.`);
    }, 600);
    return () => clearTimeout(minuterie);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isLoadingEdit, reductionCommerciale, reductionCommercialeMax]);

  // Chargement des données réelles Django au montage
  useEffect(() => {
    let isMounted = true;
    const fetchApiData = async () => {
      try {
        const [cls, cies, gnrs, mrqs, crs, usgs, cats, secr, prms, ofrs, sgs, tvs] = await Promise.all([
          customerApi.getClients({ leger: 1 }).catch(() => []), // liste de choix : sans l'activité de chaque client
          settingsApi.getCompanies().catch(() => []),
          settingsApi.getGenres().catch(() => []),
          settingsApi.getMarques().catch(() => []),
          settingsApi.getCarrosseries().catch(() => []),
          settingsApi.getUsages().catch(() => []),
          settingsApi.getTarifs().catch(() => []),
          settingsApi.getSystemesSecurite().catch(() => []),
          settingsApi.getCategoriesPermis().catch(() => []),
          settingsApi.getOffres().catch(() => []),
          quoteApi.getSousGaranties().catch(() => []),
          settingsApi.getTypesVehicule().catch(() => []),
        ]);

        if (isMounted) {
          if (cls && cls.length > 0) {
            setClients(cls);
            setSouscripteurId(cls[0].id);
            setTelephoneClient(cls[0].telephone || cls[0].mobile || '+225 ');
            setNomAssure(cls[0].nomcomplet || '');
            setNomConducteur(cls[0].nomcomplet || '');
          }
          if (cies && cies.length > 0) {
            const mappedCies = cies.map((c) => ({ id: c.id || c.IdCompagnie, nom: c.RaisonSociale || c.nom }));
            setCompanies(mappedCies);
            // La compagnie déjà retenue est conservée si elle est dans la liste : NSIA (id 1) par
            // défaut comme pour les autres devis, ou celle du devis rouvert / du brouillon. Prendre
            // la première de la liste (AXA, sans aucune offre Auto paramétrée) laissait l'écran
            // Offre sans garantie ; le libellé suit l'id (effet plus bas).
            setCompagnieId((actuelle) => (mappedCies.some((c) => Number(c.id) === Number(actuelle))
              ? actuelle
              : mappedCies[0].id));
          }
          if (gnrs && gnrs.length > 0) {
            setGenres(gnrs.map((g) => ({ id: g.id || g.IdGenre || g.IdGenreVehicule, libelle: g.LibelleGenre || g.libelle_genre || g.libelle })));
          }
          if (mrqs && mrqs.length > 0) {
            setMarques(mrqs.map((m) => ({ id: m.id || m.IdMarque, libelle: m.LibelleMarque || m.libelle })));
          }
          if (crs && crs.length > 0) {
            setCarrosseries(crs.map((c) => ({ id: c.id || c.IdCarrosserie, libelle: c.LibelleCarrosserie || c.libelle, usages: (c.Usages || []).map(Number) })));
          }
          if (usgs && usgs.length > 0) {
            setUsages(usgs.map((u) => ({ id: u.id || u.IdUsage, code: u.CodeUsage || '', libelle: u.LibelleUsage || u.libelle })));
          }
          if (cats && cats.length > 0) {
            // Ce menu doit lister les vraies grilles tarifaires (stdtarif), pas les
            // catégories CIMA génériques (stdcategorie, seulement 13 lignes) : Uranus
            // y affiche aussi les tarifs commerciaux nommés (TARIF TECK, ACCACIA,
            // BAOBAB, EBENE, EBENE PRISME, VTC...) absents de stdcategorie. On garde
            // "categorieId" = IdTarif, exactement l'id attendu par le calcul CIMA.
            const mappedCats = cats
              .map((t) => ({
                id: t.id || t.IdTarif, code: t.CodeCategorie || '', libelle: t.Libelle || t.libelle,
                critereRc: t.CritereRc || '', moteur: t.MoteurCalcul || '',
              }))
              .filter((t) => !t.code || t.code.startsWith(BRANCHE_AUTOMOBILE[0]));
            if (mappedCats.length > 0) setCategories(mappedCats);
          }
          if (secr && secr.length > 0) {
            setSystemesSecurite(secr.map((s) => ({ id: s.id || s.IdSystemeSecurite, libelle: s.LibelleSystemeSecurite || s.libelle })));
          }
          if (prms && prms.length > 0) {
            setCategoriesPermis(prms.map((p) => ({ id: p.id || p.IdCategoriePermis, code: p.code || p.CodeCategoriePermis || '', libelle: p.libelle || p.LibelleCategoriePermis || p.libelle_type || p.code })));
          }
          if (ofrs && ofrs.length > 0) {
            const mappedOffres = ofrs.map((o) => ({ id: o.id || o.IdOffre, code: o.CodeOffre || '', libelle: o.LibelleOffre || o.libelle, idTarif: o.TarifOffre || null, nbGaranties: o.NbGaranties ?? null }));
            setOffresList(mappedOffres);
            // Filet de sécurité : sur une nouvelle offre (pas en édition), si l'id par
            // défaut ne correspond pas réellement au libellé affiché dans le menu
            // (décalage id/libellé codé en dur), on recale sur le vrai id - sinon le
            // calcul partirait silencieusement sur une offre inexistante ou différente.
            if (!editIddevisParam && !brouillonParam) {
              const matching = mappedOffres.find((o) => o.libelle === offreSelectionnee);
              if (matching && matching.id !== offreId) {
                setOffreId(matching.id);
              }
            }
          }
          if (sgs && sgs.length > 0) {
            setSousGarantiesAll(sgs);
          }
          if (tvs && tvs.length > 0) {
            setTypesVehicules(tvs.map((tv) => ({ id: tv.id || tv.IdTypeVehicule || tv.IdType, libelle: tv.libelle_type || tv.LibelleType || tv.LibelleTypeVehicule || tv.libelle })));
          }
        }
      } catch (err) {
        console.warn('Fallback catalogue auto actif', err);
      }
    };
    fetchApiData();
    return () => {
      isMounted = false;
    };
  }, []);

  // Chargement dynamique Assistance et Sécurité Routière selon la Compagnie
  useEffect(() => {
    let isCurrent = true;
    const fetchCompanyAddons = async () => {
      if (!compagnieId) return;
      try {
        const [assistRes, secRes] = await Promise.all([
          quoteApi.getAssistanceAuto(compagnieId),
          quoteApi.getSecuriteRoutiere(compagnieId),
        ]);
        if (isCurrent) {
          if (assistRes && assistRes.length > 0) {
            setFormulesAssistance([
              { id: 0, libelle: 'AUCUNE OPTION' },
              ...assistRes.map((a) => ({
                id: a.id_option ?? a.IdOptionAssistance ?? a.id,
                libelle:
                  a.libelle_option ||
                  a.LibelleOption ||
                  a.LibelleAssistance ||
                  `Assistance ${a.id_option ?? a.id}`,
              })),
            ]);
          }
          if (secRes && secRes.length > 0) {
            setFormulesSecurite([
              { code: 'AUCUNE', libelle: 'AUCUNE FORMULE' },
              ...secRes.map((s) => ({
                code: s.codeformule || s.CodeFormuleSecuriteRoutiere || s.code,
                libelle:
                  s.libellelongformule ||
                  s.LibelleFormuleSecuriteRoutiere ||
                  s.libelle,
              })),
            ]);
          }
        }
      } catch (_) {}
    };
    fetchCompanyAddons();
    return () => {
      isCurrent = false;
    };
  }, [compagnieId]);

  // Synchronisation du client sélectionné
  useEffect(() => {
    const sc = clients.find((c) => String(c.id) === String(souscripteurId));
    if (sc) {
      const assure = assureId ? clients.find((c) => String(c.id) === String(assureId)) : null;
      setTelephoneClient(sc.telephone || sc.mobile || '+225 ');
      setNomAssure((assure || sc).nomcomplet || '');
      setNomConducteur((prev) => prev || sc.nomcomplet || '');
      setAdresseConducteur((prev) => prev || sc.adresse || '');
      setLieuHabitation((prev) => prev || sc.ville || 'Abidjan');
      setNumeroConducteur((prev) => (prev && prev !== '+225 ' ? prev : sc.telephone || '+225 '));
    }
  }, [souscripteurId, clients, assureId]);

  // Les menus Compagnie et Offre affichent le libellé : il doit suivre l'id (devis rouvert,
  // brouillon), y compris quand la liste réelle arrive après le chargement du devis.
  useEffect(() => {
    const cie = companies.find((c) => Number(c.id) === Number(compagnieId));
    if (cie && cie.nom !== compagnie) setCompagnie(cie.nom);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [companies, compagnieId]);

  useEffect(() => {
    if (offresList === DEFAULT_OFFRES) return;
    const offre = offresList.find((o) => Number(o.id) === Number(offreId));
    if (offre && offre.libelle !== offreSelectionnee) setOffreSelectionnee(offre.libelle);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [offresList, offreId]);

  // Offres de la catégorie du véhicule (les vraies grilles stdtarif, pas les catégories par défaut)
  useEffect(() => {
    if (categories === DEFAULT_CATEGORIES || !categorieId) return undefined;
    let actif = true;
    const idTarif = Number(categorieId);
    quoteApi.getOffresAutoParCategorie(idTarif)
      .then((lignes) => {
        if (!actif) return;
        const liste = (Array.isArray(lignes) ? lignes : []).map((o) => ({ id: Number(o.IdOffre), libelle: o.LibelleOffre }));
        setOffresCategorie({ idTarif, liste });
      })
      .catch((e) => {
        console.warn(`Offres de la catégorie ${idTarif} indisponibles : offres Automobile proposées`, e);
        if (actif) setOffresCategorie(null);
      });
    return () => { actif = false; };
  }, [categorieId, categories]);

  // Offres paramétrées pour la compagnie (une offre sans garantie pour elle ne tarifie rien)
  useEffect(() => {
    if (!compagnieId) return undefined;
    let actif = true;
    settingsApi.getOffres(compagnieId)
      .then((lignes) => {
        if (actif) setOffresCompagnie(new Map((lignes || []).map((o) => [Number(o.IdOffre ?? o.id), Number(o.NbGaranties) || 0])));
      })
      .catch(() => { if (actif) setOffresCompagnie(null); });
    return () => { actif = false; };
  }, [compagnieId]);

  const offreParametree = (id) => !offresCompagnie || (offresCompagnie.get(Number(id)) || 0) > 0;
  // Offres de la catégorie affichée, une fois chargées pour elle ; sinon les offres Automobile
  const listeOffresCategorie = offresCategorie && offresCategorie.idTarif === Number(categorieId)
    ? offresCategorie.liste
    : null;

  // Menu des offres : celles de la catégorie, paramétrées pour la compagnie d'abord ; l'offre en
  // place reste affichée même hors de la liste (devis ancien), sans être changée d'office
  const offresProposees = useMemo(() => {
    const auto = categories !== DEFAULT_CATEGORIES
      ? offresList.filter((o) => categories.some((cat) => Number(cat.id) === Number(o.idTarif)))
      : offresList;
    const liste = trierParLibelle(listeOffresCategorie ?? auto, (o) => o.libelle)
      .map((o) => ({ id: Number(o.id), libelle: o.libelle, parametree: offreParametree(o.id), horsCategorie: false }))
      .sort((a, b) => Number(b.parametree) - Number(a.parametree));
    if (offreId && !liste.some((o) => o.id === Number(offreId))) {
      const courante = offresList.find((o) => Number(o.id) === Number(offreId));
      liste.unshift({
        id: Number(offreId),
        libelle: courante?.libelle || offreSelectionnee || `Offre n° ${offreId}`,
        parametree: offreParametree(offreId),
        horsCategorie: Boolean(listeOffresCategorie),
      });
    }
    return liste;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [listeOffresCategorie, offresList, offresCompagnie, categories, offreId, offreSelectionnee]);

  const libelleOptionOffre = (o) => `${o.libelle}${o.horsCategorie ? ' - hors de cette catégorie' : ''}`
    + `${o.parametree ? '' : ` - non paramétrée pour ${compagnie || 'cette compagnie'}`}`;

  const choisirOffre = (id) => {
    const offre = offresProposees.find((o) => o.id === Number(id));
    setOffreId(Number(id));
    if (offre) setOffreSelectionnee(offre.libelle);
  };

  // Offre retenue dans la catégorie affichée, pour la reprendre si l'utilisateur y revient
  useEffect(() => {
    if (listeOffresCategorie?.some((o) => o.id === Number(offreId))) {
      offreParCategorieRef.current.set(Number(categorieId), Number(offreId));
    }
  }, [listeOffresCategorie, offreId, categorieId]);

  // Catégorie changée par l'utilisateur : si l'offre n'en fait plus partie, l'offre équivalente de
  // la nouvelle catégorie (« TOUS RISQUES » → « TOUS RISQUES (CAT 212) »), sinon celle déjà
  // choisie dans cette catégorie, sinon la première paramétrée pour la compagnie
  useEffect(() => {
    if (!offreASuivreCategorieRef.current || !listeOffresCategorie) return;
    offreASuivreCategorieRef.current = false;
    if (listeOffresCategorie.some((o) => o.id === Number(offreId))) return;
    const base = (libelle) => String(libelle || '').replace(/\s*(\(CAT[^)]*\)|CAT[EÉ]GORIE\s*\d+)\s*$/i, '').trim().toUpperCase();
    const candidates = trierParLibelle(listeOffresCategorie, (o) => o.libelle);
    const dejaChoisie = offreParCategorieRef.current.get(Number(categorieId));
    const equivalente = candidates.find((o) => base(o.libelle) === base(offreSelectionnee) && offreParametree(o.id))
      || candidates.find((o) => o.id === dejaChoisie)
      || candidates.find((o) => offreParametree(o.id))
      || candidates[0];
    if (equivalente) {
      setOffreId(equivalente.id);
      setOffreSelectionnee(equivalente.libelle);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [listeOffresCategorie]);

  // Filtrage clients
  const filteredClients = useMemo(() => {
    if (!searchSouscripteur.trim()) return clients;
    const q = searchSouscripteur.toLowerCase();
    return clients.filter(
      (c) =>
        (c.nomcomplet && c.nomcomplet.toLowerCase().includes(q)) ||
        (c.codeclient && c.codeclient.toLowerCase().includes(q)) ||
        (c.telephone && c.telephone.includes(q))
    );
  }, [clients, searchSouscripteur]);
  const clientsProposes = useMemo(
    () => trierParLibelle(filteredClients, (c) => `${c.nomcomplet} (${c.codeclient})`),
    [filteredClients],
  );

  // Le menu ne propose que les clients qui correspondent à la recherche. Si le souscripteur
  // retenu n'y figure plus, le navigateur affiche le premier client proposé alors que l'ancien
  // restait celui du devis : le souscripteur suit donc ce que le menu affiche.
  useEffect(() => {
    if (!clients.length || clientsProposes.some((c) => String(c.id) === String(souscripteurId))) return;
    setSouscripteurId(clientsProposes[0]?.id ?? null);
    if (searchSouscripteur.trim()) setSouscripteurChoisi(true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [clientsProposes]);

  // Actions de modification / suppression de garanties
  const handleDeleteGarantie = async (idx) => {
    const target = garanties[idx];
    if (!target) return;
    if (estGarantieRc(target)) {
      toastError('La Responsabilité Civile (RC) est légalement obligatoire selon le Code CIMA et ne peut être supprimée.');
      return;
    }
    if (target.obligatoire) {
      toastError(`« ${target.nom} » est une garantie obligatoire : elle ne peut pas être retirée.`);
      return;
    }
    if (await confirmer({
      ton: 'attention',
      titre: `Retirer la garantie « ${target.nom} » ?`,
      message: 'La garantie sera retirée du devis et les totaux seront recalculés.',
      confirmer: 'Retirer la garantie',
    })) {
      setDeletedGaranties((prev) => [...prev, target.id_garantie]);
      // Sécurité routière ajoutée par la formule : retirée avec elle, sinon le calcul suivant la remettrait
      if (target.ajoutFormule) setFormuleSecuriteCode('AUCUNE');
      setGaranties((prev) => avecReglesGaranties(prev.filter((_, i) => i !== idx), instantaneVehicule()));
      libererTotauxDependants();
      info(`Garantie "${target.nom}" supprimée.`);
    }
  };

  const handleToggleGarantie = (idx) => {
    const target = garanties[idx];
    if (estGarantieRc(target)) return; // RC toujours obligatoire
    // Règles entre garanties : obligatoire, ou bloquée (non commercialisée, exige / exclue une autre garantie)
    if (target.obligatoire || (target.bloquee && !target.acquise)) {
      if (target.motifRegle || target.obligatoire) info(`« ${target.nom} » : ${target.motifRegle || 'garantie obligatoire'}.`);
      return;
    }
    // Garantie non admise pour l'âge du véhicule : le choix de l'utilisateur survit aux recalculs
    if (nonAdmisePour(instantaneVehicule())(target.id_garantie)) {
      if (target.acquise) garantiesAccordeesRef.current.delete(Number(target.id_garantie));
      else garantiesAccordeesRef.current.add(Number(target.id_garantie));
    }
    setGaranties((prev) => avecReglesGaranties(
      prev.map((g, i) => (i === idx ? { ...g, acquise: !g.acquise } : g)), instantaneVehicule(), false, target.id_garantie,
    ));
    libererTotauxDependants();
  };

  const handleUpdateGarantieField = (idx, field, val) => {
    const prime = field === 'primeAnnuelle' || field === 'primeNette';
    setGaranties((prev) =>
      prev.map((g, i) => (i === idx ? { ...g, [field]: val, ...(prime ? { primeSaisie: true, primeAvantRegle: undefined } : {}) } : g))
    );
    if (field === 'primeAnnuelle' || field === 'primeNette') libererTotauxDependants();
  };

  // Garantie choisie : ses primes pour le véhicule saisi (moteur CIMA) pré-remplissent la saisie, modifiable
  const choisirGarantieAjoutee = async (idSousGarantie) => {
    setSelectedSousGarantieId(idSousGarantie);
    setNewGarantieForm(FORMULAIRE_GARANTIE_VIDE);
    const numero = ++dernierCalculGarantieRef.current;
    if (!idSousGarantie) {
      setCalculGarantieAjoutee(null);
      return;
    }
    setCalculGarantieAjoutee({ enCours: true });
    try {
      const r = await quoteApi.calculerPrimeGarantieAuto(calculPayload, idSousGarantie);
      if (numero !== dernierCalculGarantieRef.current) return;
      const montant = (x) => String(Math.round(Number(x) || 0));
      setNewGarantieForm({
        ...FORMULAIRE_GARANTIE_VIDE,
        taux_taxe: Number(r?.TauxTaxe) || 0,
        ...(r?.Trouvee ? {
          capital: montant(r.Capital),
          prime_annuelle: montant(r.PrimeAnnuelle),
          prime_nette: montant(r.PrimeNette),
          franchise_minimum: montant(r.FranchiseMinimum),
          franchise_maximum: montant(r.FranchiseMaximum),
          taux_franchise: String(Number(r.TauxFranchise) || 0),
          texte_franchise: r.TexteFranchise && r.TexteFranchise.toUpperCase() !== 'NEANT' ? r.TexteFranchise : '',
        } : {}),
      });
      setCalculGarantieAjoutee({ note: noteCalculGarantie(r) });
    } catch (e) {
      if (numero === dernierCalculGarantieRef.current) {
        setCalculGarantieAjoutee({ note: `Primes non calculées (${e?.response?.data?.error || e.message}) : saisissez-les.` });
      }
    }
  };

  // Ajout d'une nouvelle garantie personnalisée
  const handleAddNewGarantie = () => {
    if (!selectedSousGarantieId) {
      toastError('Veuillez sélectionner une sous-garantie dans la liste.');
      return;
    }
    const alreadyExists = garanties.some(
      (g) => String(g.id_garantie) === String(selectedSousGarantieId)
    );
    if (alreadyExists) {
      toastError('Cette garantie est déjà présente dans la liste.');
      return;
    }

    const sgMeta = sousGarantiesAll.find(
      (s) => String(s.IdSousGarantie || s.IdGarantie || s.id) === String(selectedSousGarantieId)
    );
    const libelle = sgMeta?.LibelleSousGarantie || `Garantie Optionnelle ${selectedSousGarantieId}`;

    const capital = Number(String(newGarantieForm.capital).replace(/[^0-9]/g, ''));
    const chiffres = (texte) => Number(String(texte).replace(/[^0-9]/g, '')) || 0;
    const montantFranchise = chiffres(newGarantieForm.montant_franchise);
    const franchiseSaisie = texteFranchise({
      taux: Number(newGarantieForm.taux_franchise) || 0,
      minimum: chiffres(newGarantieForm.franchise_minimum),
      maximum: chiffres(newGarantieForm.franchise_maximum),
    });
    const primeNette = Number(newGarantieForm.prime_nette) || 0;
    const newG = {
      id_garantie: Number(selectedSousGarantieId),
      code: `GAR_${selectedSousGarantieId}`,
      nom: libelle,
      acquise: Boolean(newGarantieForm.acquise),
      capital: capital > 0 ? `${capital.toLocaleString('fr-FR')} F` : (newGarantieForm.capital || 'Valeur Vénale'),
      franchise: montantFranchise > 0 ? `${montantFranchise.toLocaleString('fr-FR')} F` : (franchiseSaisie || newGarantieForm.texte_franchise || 'Néant'),
      formule: 'Complémentaire',
      place: nombrePlace || 5,
      primeAnnuelle: Number(newGarantieForm.prime_annuelle) || 0,
      primeNette,
      // Taxe au taux de la garantie ; suit la prime nette si elle est modifiée ensuite (taxeGarantie)
      taxe: newGarantieForm.taux_taxe ? Math.round((primeNette * newGarantieForm.taux_taxe) / 100) : 0,
      primeNetteOrigine: primeNette,
      is_new_garantie: true,
    };

    const avecAjout = avecReglesGaranties([...garanties, newG], instantaneVehicule(), false, newG.id_garantie);
    setGaranties(avecAjout);
    // Garantie ajoutée mais refusée par une règle (non commercialisée, exige le vol, se vend avec l'incendie…) : on le dit
    const ajoutee = avecAjout.find((g) => String(g.id_garantie) === String(selectedSousGarantieId));
    if (newG.acquise && ajoutee && !ajoutee.acquise && ajoutee.motifRegle) info(`« ${libelle} » ajoutée mais non cochée : ${ajoutee.motifRegle}.`);
    libererTotauxDependants();
    setIsAddGarantieModalOpen(false);
    setSelectedSousGarantieId('');
    setNewGarantieForm(FORMULAIRE_GARANTIE_VIDE);
    setCalculGarantieAjoutee(null);
    success(`Garantie "${libelle}" ajoutée avec succès !`);
  };

  // Ajout inline d'une nouvelle marque
  const handleCreateMarque = async () => {
    if (!newMarqueInput.trim()) {
      toastError('Veuillez saisir un nom de marque valide.');
      return;
    }
    const brandName = newMarqueInput.trim().toUpperCase();
    // Identifiant réel de la marque enregistrée : un identifiant local (Date.now()) faisait ensuite
    // échouer l'enregistrement du devis (marque inexistante en base)
    let idMarqueApi = null;
    try {
      const res = await settingsApi.createMarque({ LibelleMarque: brandName });
      idMarqueApi = res?.data?.IdMarque ?? res?.data?.id ?? null;
    } catch (e) {
      console.error('Création de la marque impossible', e);
    }
    if (!idMarqueApi) {
      toastError(`La marque "${brandName}" n'a pas pu être enregistrée. Réessayez ou choisissez une marque existante.`);
      return;
    }

    const newBrandObj = { id: idMarqueApi, libelle: brandName };
    setMarques((prev) => [newBrandObj, ...prev]);
    setMarqueVehicule(brandName);
    setMarqueId(newBrandObj.id);
    setIsAddMarqueModalOpen(false);
    setNewMarqueInput('');
    success(`Marque "${brandName}" ajoutée avec succès !`);
  };

  // Totaux d'une flotte à recalculer (sp_finalisation_devis) : reste vrai si la totalisation a
  // échoué après l'enregistrement des véhicules, pour qu'un nouvel essai la relance
  const [finalisationFlotteEnAttente, setFinalisationFlotteEnAttente] = useState(false);

  // Incorporation, véhicules datés autrement que le devis affiché (demande du 2026-12-22) : chacun est enregistré dans le devis
  // d'incorporation en cours à sa date, créé au besoin avec le même mode de tarification, avec ses garanties personnalisées et ses
  // pièces, puis ce devis est totalisé. Un véhicule déjà enregistré dans le devis affiché en est d'abord retiré.
  // Rend { ok, deplaces : clés des véhicules passés à un autre devis, maj : véhicules retirés du devis affiché, retiresDuDevis }.
  const deplacerVersAutresDates = async (newQuote, selectedClient, aDeplacer, selonAge, idDevisCourant) => {
    const deplaces = new Set();
    const maj = {};
    let retiresDuDevis = false;
    let erreur = '';
    let enCours = [];
    try {
      enCours = (await contractApi.preparerIncorporation(idContratIncorporation))?.DevisEnCours || [];
    } catch (e) {
      toastError(`Devis d'incorporation en cours de la police non lus : ${messageEnregistrement(e)}.`);
      return { ok: false, deplaces, maj, retiresDuDevis };
    }
    const annonces = [];
    for (const date of [...new Set(aDeplacer.map((v) => v.dateIncorporation))].sort()) {
      let cible = enCours.find((d) => d.DateEffet === date && Number(d.IdDevis) !== Number(idDevisCourant));
      if (!cible) {
        try {
          // eslint-disable-next-line no-await-in-loop
          cible = await contractApi.creerIncorporation(idContratIncorporation, { DateEffet: date, Forfaitaire: forfaitIncorporation });
        } catch (e) {
          erreur = `Devis d'incorporation au ${dateFrIso(date)} non créé : ${messageEnregistrement(e)}.`;
          break;
        }
      }
      const idCible = Number(cible.IdDevis);
      const numero = String(cible.NumeroDevis || '').trim();
      const groupe = [];
      for (const depart of aDeplacer.filter((x) => x.dateIncorporation === date)) {
        let v = depart;
        if (v.enregistre && v.idDevisDetail) {
          try {
            // eslint-disable-next-line no-await-in-loop
            const res = await quoteApi.deleteFlotteVehicle(v.idDevisDetail);
            const message = (Array.isArray(res?.data) ? res.data[0]?.OutputMessage : res?.data?.OutputMessage) || '';
            if (!/supprim/i.test(message)) throw new Error(message || 'réponse inattendue du serveur');
          } catch (e) {
            erreur = `Le véhicule ${v.immatriculation} n'a pas pu quitter ce devis pour celui du ${dateFrIso(date)} : ${messageEnregistrement(e)}.`;
            break;
          }
          retiresDuDevis = true;
          v = { ...v, enregistre: false, idDevisDetail: null, origine: null, immatDeplacee: v.immatEnregistree || v.immatriculation };
          maj[v.cle] = v;
        }
        let obj = null;
        let refus = '';
        try {
          // eslint-disable-next-line no-await-in-loop
          const res = await quoteApi.createAutoQuote({
            ...newQuote,
            id: idCible,
            date_effet: date,
            details: {
              ...newQuote.details,
              ...v,
              idTypeVehicule: typesVehicules.find((tv) => tv.libelle === v.typeCommercial)?.id ?? v.idTypeVehicule,
              dateEffet: date,
              idDevis: idCible,
              idDevisDetail: 0,
            },
          });
          obj = Array.isArray(res?.data) ? res.data[0] : res?.data;
          if (!obj?.IdDevis) refus = sansContexteSql(obj?.OutputMessage) || 'réponse inattendue du serveur';
        } catch (e) {
          refus = messageEnregistrement(e);
        }
        if (refus) {
          erreur = `Véhicule ${v.immatriculation} non enregistré dans le devis d'incorporation ${numero} du ${dateFrIso(date)} : ${refus}.`;
          break;
        }
        deplaces.add(v.cle);
        groupe.push({ ...v, idDevisDetail: obj.IdDevisDetail });
      }
      if (groupe.length) {
        // Véhicules enregistrés dans le devis de leur date : ce qui suit ne les ramène plus ici, un échec est signalé à reprendre
        // dans ce devis
        const reserves = [];
        for (const v of groupe) {
          const perso = garantiesPersonnalisees(v) || selonAge[v.cle];
          if (perso) {
            try {
              // eslint-disable-next-line no-await-in-loop
              await quoteApi.appliquerGarantiesVehiculeFlotte({
                id_devis: idCible,
                id_devis_detail: Number(v.idDevisDetail),
                liste_garantie: listeGarantiesVehicule(perso.garanties),
              });
            } catch (e) {
              reserves.push(`garanties personnalisées du véhicule ${v.immatriculation} (${messageEnregistrement(e)})`);
            }
          }
          if (v.immatDeplacee && piecesFlotteEnregistrees.some((d) => d.Vehicule === cleImmatriculation(v.immatDeplacee))) {
            try {
              // eslint-disable-next-line no-await-in-loop
              await documentsAutoApi.deplacerVehicule(idDevisCourant, v.immatDeplacee, v.immatriculation, idCible);
            } catch (e) {
              reserves.push(`pièces du véhicule ${v.immatriculation} restées dans ce devis (${messageEnregistrement(e)})`);
            }
          }
          const pieces = piecesFlotte[v.cle] || [];
          if (pieces.length) {
            // eslint-disable-next-line no-await-in-loop
            const echecs = await envoyerPiecesEnAttente({ devis: idCible, vehicule: cleImmatriculation(v.immatriculation) }, pieces);
            if (echecs.length) reserves.push(`pièces du véhicule ${v.immatriculation} non jointes (${echecs[0].erreur})`);
          }
        }
        try {
          // eslint-disable-next-line no-await-in-loop
          await quoteApi.finalizeFlotteQuote({
            IdDevis: idCible,
            IdClient: Number(selectedClient?.id || 1),
            IdAssure: Number(assureId || selectedClient?.id || 1),
            Flotte: true,
          });
        } catch (e) {
          reserves.push(`totaux non calculés, ouvrez-le et enregistrez-le (${messageEnregistrement(e)})`);
        }
        annonces.push(`${groupe.map((v) => v.immatriculation).join(', ')} au ${dateFrIso(date)}, devis ${numero}`);
        if (reserves.length) warning(`Devis d'incorporation ${numero} : ${reserves.join(' ; ')}.`);
      }
      if (erreur) break;
    }
    if (deplaces.size) {
      const cles = [...deplaces];
      cles.forEach((cle) => oublierGarantiesVehicule(cle));
      setPiecesFlotte((prev) => {
        const suite = { ...prev };
        cles.forEach((cle) => { delete suite[cle]; });
        return suite;
      });
      success(`${deplaces.size > 1 ? 'Véhicules enregistrés' : 'Véhicule enregistré'} dans le devis d'incorporation de ${deplaces.size > 1 ? 'leur' : 'sa'} date : ${annonces.join(' ; ')}.`);
    }
    await chargerDevisAutresDates();
    if (erreur) toastError(erreur);
    return { ok: !erreur, deplaces, maj, retiresDuDevis };
  };

  // Enregistrement d'une flotte comme URANUS : un sp_creation_devis par véhicule nouveau ou
  // modifié (le premier crée le devis), suppression des véhicules retirés, puis
  // sp_finalisation_devis qui totalise le devis. Renvoie l'id du devis, ou null en cas d'échec.
  const enregistrerFlotte = async (newQuote, selectedClient) => {
    // Le véhicule en cours de modification est pris tel qu'affiché à l'écran
    const saisie = instantaneVehicule();
    let vehicules = flotteEffective();
    if (editingFlotteIndex !== null) {
      if (!saisie.immatriculation) {
        toastError('Saisissez l\'immatriculation du véhicule en cours de modification.');
        setStep(2);
        return null;
      }
    } else if (saisie.immatriculation && !vehicules.some((x) => x.immatriculation === saisie.immatriculation)) {
      toastError(`Le véhicule ${saisie.immatriculation} saisi n'a pas été ajouté à la flotte : ajoutez-le ou videz son immatriculation.`);
      setStep(2);
      return null;
    }
    if (!vehicules.length) {
      toastError('Ajoutez au moins un véhicule à la flotte.');
      setStep(2);
      return null;
    }
    const doublon = vehicules.find((x, i) => vehicules.findIndex((y) => y.immatriculation === x.immatriculation) !== i);
    if (doublon) {
      toastError(`Le véhicule ${doublon.immatriculation} figure deux fois dans la flotte.`);
      setStep(2);
      return null;
    }
    // Garanties personnalisées établies pour d'autres données de tarification : leurs primes ne
    // correspondent plus au véhicule, l'utilisateur doit les confirmer ou revenir au barème
    const aReviser = vehicules.filter(garantiesAReviser);
    if (aReviser.length) {
      toastError(
        `Garanties personnalisées à revoir pour ${aReviser.map((v) => v.immatriculation).join(', ')} : le véhicule a changé depuis. `
        + 'Ouvrez « Garanties de l\'offre » pour les appliquer de nouveau ou revenir au barème.',
      );
      setStep(3);
      return null;
    }

    let idDevis = editIddevis || 0;
    let aFinaliser = finalisationFlotteEnAttente;

    // Véhicule nouveau à l'écran mais dont l'immatriculation est déjà en base dans ce devis (flotte remplacée par
    // un fichier, véhicule retiré puis ressaisi, ou enregistré lors d'un essai interrompu) : il reprend la ligne
    // existante, mise à jour au lieu d'un second ajout que sp_enregistrement_vehicule refuse (« Ce vehicule est
    // déjà enregistré dans ce devis! ») ; cette ligne n'est alors plus à supprimer
    let retires = vehiculesRetires;
    if (idDevis && vehicules.some((v) => !v.enregistre)) {
      const lignesEnBase = await quoteApi.getDevisDetailsAuto(idDevis).catch(() => []);
      const cleImmat = (texte) => String(texte || '').replace(/\s+/g, '').toUpperCase();
      const enBase = new Map(lignesEnBase.map((l) => [cleImmat(l.matricule), Number(l.iddevisdetail)]));
      const prises = new Set(vehicules.filter((v) => v.enregistre && v.idDevisDetail).map((v) => Number(v.idDevisDetail)));
      let repris = 0;
      vehicules = vehicules.map((v) => {
        const id = v.enregistre ? 0 : enBase.get(cleImmat(v.immatriculation));
        if (!id || prises.has(id)) return v;
        prises.add(id);
        repris += 1;
        retires = retires.filter((r) => Number(r.idDevisDetail) !== id);
        return { ...v, idDevisDetail: id, enregistre: true, origine: null, immatEnregistree: v.immatriculation };
      });
      // Gardé tout de suite : un essai interrompu ne doit plus supprimer la ligne reprise
      if (repris) {
        setFlotteVehicules(vehicules);
        setVehiculesRetires(retires);
      }
    }
    // Incorporation : véhicules datés autrement que ce devis, enregistrés plus bas dans le devis d'incorporation de leur date
    const listeComplete = vehicules;
    const aDeplacer = datesParVehicule ? vehicules.filter((v) => v.dateIncorporation && v.dateIncorporation !== dateEffet) : [];
    if (aDeplacer.length) {
      if (aDeplacer.length === vehicules.length) {
        toastError(`Aucun véhicule n'est au ${dateFrIso(dateEffet)}, date d'incorporation de ce devis : gardez-y au moins un véhicule ou changez la date du devis à l'écran Contrat.`);
        setStep(2);
        return null;
      }
      const deplacer = new Set(aDeplacer.map((v) => v.cle));
      vehicules = vehicules.filter((v) => !deplacer.has(v.cle));
    }
    // Mises à jour avant les ajouts : une immatriculation libérée par un véhicule modifié peut être reprise
    const aEnvoyer = [...vehicules.filter((v) => v.enregistre), ...vehicules.filter((v) => !v.enregistre)].filter(vehiculeAEnvoyer);

    // Garanties non admises pour l'âge d'un véhicule tarifé au barème : sp_creation_devis les accorde,
    // elles sont retirées ensuite comme des garanties personnalisées ; Sécurité routière d'une formule choisie
    // hors de l'offre : ajoutée de même. Gardées dans l'état pour qu'un
    // nouvel essai les retire encore d'un véhicule enregistré avant l'échec.
    const selonAge = {};
    for (const v of [...aEnvoyer, ...aDeplacer]) {
      if (garantiesPersonnalisees(v)) continue;
      if (!ageRestreintGaranties(contexteAge(v)) && sansFormuleSecurite(v.codeFormuleSecuriteRoutiere)) continue;
      let garantiesVehicule;
      try {
        // eslint-disable-next-line no-await-in-loop
        garantiesVehicule = estimationVehicule(v)?.garanties || await chargerBaremeVehicule(v);
      } catch (e) {
        toastError(`Garanties du véhicule ${v.immatriculation} non calculées : ${e.message}.`);
        return null;
      }
      if (garantiesVehicule.some((g) => (g.acquiseBareme && !g.acquise) || (g.ajoutFormule && g.acquise))) {
        selonAge[v.cle] = { garanties: garantiesVehicule, signature: signatureTarif(v) };
      }
    }
    if (Object.keys(selonAge).length) setGarantiesFlotte((prev) => ({ ...prev, ...selonAge }));

    if (aDeplacer.length) {
      const deplacement = await deplacerVersAutresDates(newQuote, selectedClient, aDeplacer, selonAge, idDevis);
      if (deplacement.retiresDuDevis) aFinaliser = true;
      if (!deplacement.ok) {
        // Véhicules restés à l'écran : ceux qui n'ont pas changé de devis, retirés de ce devis s'ils l'ont quitté
        setFlotteVehicules(listeComplete.filter((v) => !deplacement.deplaces.has(v.cle)).map((v) => deplacement.maj[v.cle] || v));
        if (aFinaliser) setFinalisationFlotteEnAttente(true);
        return null;
      }
    }

    let enregistres = 0;
    for (const v of aEnvoyer) {
      let obj = null;
      let erreur = '';
      try {
        const res = await quoteApi.createAutoQuote({
          ...newQuote,
          id: idDevis || undefined,
          details: {
            ...newQuote.details,
            ...v,
            idTypeVehicule: typesVehicules.find((tv) => tv.libelle === v.typeCommercial)?.id ?? v.idTypeVehicule,
            idDevis,
            idDevisDetail: v.enregistre ? v.idDevisDetail : 0,
          },
        });
        obj = Array.isArray(res?.data) ? res.data[0] : res?.data;
        if (!obj?.IdDevis) erreur = sansContexteSql(obj?.OutputMessage) || 'réponse inattendue du serveur';
      } catch (e) {
        erreur = messageEnregistrement(e);
      }
      if (erreur) {
        console.error(`Enregistrement du véhicule ${v.immatriculation} impossible : ${erreur}`);
        toastError(
          `Véhicule ${v.immatriculation} non enregistré : ${erreur}.`
          + (enregistres ? ` ${enregistres} véhicule(s) enregistré(s) avant lui : corrigez puis enregistrez à nouveau, seuls les véhicules restants seront envoyés.` : ''),
        );
        setFlotteVehicules(vehicules);
        if (aFinaliser) setFinalisationFlotteEnAttente(true);
        return null;
      }
      enregistres += 1;
      aFinaliser = true;
      if (!idDevis) {
        // Devis créé par le premier véhicule : un nouvel essai le complète au lieu d'en créer un autre
        idDevis = obj.IdDevis;
        setEditIddevis(idDevis);
      }
      const maj = { ...v, idDevisDetail: obj.IdDevisDetail || v.idDevisDetail, enregistre: true, immatEnregistree: v.immatriculation };
      maj.origine = empreinteVehicule(maj);
      vehicules = vehicules.map((x) => (x.cle === v.cle ? maj : x));
      // Immatriculation corrigée d'un véhicule déjà enregistré : ses pièces la suivent (sans bloquer l'enregistrement)
      if (v.enregistre && v.immatEnregistree && cleImmatriculation(v.immatEnregistree) !== cleImmatriculation(v.immatriculation)) {
        try {
          // eslint-disable-next-line no-await-in-loop
          await documentsAutoApi.renommerVehicule(idDevis, v.immatEnregistree, v.immatriculation);
        } catch (e) {
          warning(`Pièces du véhicule ${v.immatriculation} restées sous son ancienne immatriculation ${v.immatEnregistree} : ${messageEnregistrement(e)}.`);
        }
      }
    }
    setFlotteVehicules(vehicules);

    // Véhicules retirés de la liste (sp_suppression_vehicule)
    const nonSupprimes = [];
    for (const r of retires) {
      try {
        const res = await quoteApi.deleteFlotteVehicle(r.idDevisDetail);
        const message = (Array.isArray(res?.data) ? res.data[0]?.OutputMessage : res?.data?.OutputMessage) || '';
        if (!/supprim/i.test(message)) throw new Error(message || 'réponse inattendue du serveur');
        aFinaliser = true;
      } catch (e) {
        nonSupprimes.push(r);
        toastError(`Le véhicule ${r.immatriculation} n'a pas pu être retiré du devis : ${messageEnregistrement(e)}.`);
      }
    }
    setVehiculesRetires(nonSupprimes);
    if (nonSupprimes.length) {
      if (aFinaliser) setFinalisationFlotteEnAttente(true);
      return null;
    }

    // Garanties personnalisées (« Garanties de l'offre ») : appliquées à leur seul véhicule, une
    // fois celui-ci enregistré (son enregistrement les remet au barème). Elles restent en attente
    // jusqu'à la fin de l'enregistrement : un nouvel essai les réapplique (sans effet si déjà faites).
    // Même chose pour les garanties retirées selon l'âge du véhicule.
    for (const v of vehicules) {
      const perso = garantiesPersonnalisees(v) || selonAge[v.cle];
      if (!perso) continue;
      try {
        const res = await quoteApi.appliquerGarantiesVehiculeFlotte({
          id_devis: Number(idDevis),
          id_devis_detail: Number(v.idDevisDetail),
          liste_garantie: listeGarantiesVehicule(perso.garanties),
        });
        const primes = res?.data?.vehicule || {};
        const cedeao = perso.garanties
          .filter((g) => g.acquise && Number(g.id_garantie) === ID_SOUS_GARANTIE_CEDEAO)
          .reduce((s, g) => s + (Number(g.primeNette) || 0), 0);
        const maj = {
          ...v,
          garantiesEnregistrees: perso.garanties.filter((g) => g.acquise),
          primesEnregistrees: {
            pa: Number(primes.prime_annuelle) || 0,
            pn: (Number(primes.prime_nette) || 0) - cedeao,
            taxe: Number(primes.taxe) || 0,
            fga: Number(primes.fga) || 0,
            cedeao,
          },
        };
        vehicules = vehicules.map((x) => (x.cle === v.cle ? maj : x));
        aFinaliser = true;
      } catch (e) {
        setFlotteVehicules(vehicules);
        if (aFinaliser) setFinalisationFlotteEnAttente(true);
        toastError(`Véhicule ${v.immatriculation} enregistré, mais ses garanties personnalisées ne l'ont pas été : ${messageEnregistrement(e)}. Enregistrez à nouveau.`);
        return null;
      }
    }
    setFlotteVehicules(vehicules);

    // Totaux du devis. Rien n'a changé : le devis enregistré est gardé, sauf si sa taxe ou sa TTC ne suit pas la règle
    // actuelle (taxe = (prime nette + accessoire) × 14,5 %, TTC = somme des montants) : il y est remis à l'édition
    const t = totauxEnregistres;
    const taxeRegle = t ? taxeAuto(t.pn, t.accessoire, tauxTaxe) : 0;
    const horsRegle = Boolean(editIddevis && t && devisRouvertRef.current) && (
      Math.round(t.taxe) !== taxeRegle || Math.round(t.ttc) !== Math.round(t.pn + t.cedeao + t.fga + t.accessoire + t.taxe)
    );
    // Devis calculé dont les lignes des véhicules retombent sur l'en-tête : la base le retotalise (sp_finalisation_devis).
    // Sinon (récapitulatif imposé, ou devis URANUS aux lignes vides) : la retotalisation effacerait ses montants
    const pnVehicules = vehicules.reduce((s, v) => s + (Number(v.primesEnregistrees?.pn) || 0), 0);
    const retotalisable = !devisRouvertRef.current?.primeImposee && pnVehicules > 0 && Math.abs(pnVehicules - (t?.pn || 0)) <= 1
      && vehicules.every((v) => v.enregistre && v.primesEnregistrees);
    if (!aFinaliser && horsRegle && !retotalisable) {
      // Primes, accessoire, FGA et CEDEAO de l'en-tête gardés, taxe et TTC remises à la règle par le serveur
      try {
        await quoteApi.updateQuotePrimes({
          iddevis: Number(idDevis),
          numero_devis: devisRouvertRef.current.numero,
          prime_annuelle: t.pa,
          prime_nette: t.pn + t.cedeao,
          accessoire: t.accessoire,
          taxe: taxeRegle,
          fga: t.fga,
          cedeao: t.cedeao,
          prime_ttc: t.pn + t.cedeao + t.fga + t.accessoire + taxeRegle,
        });
      } catch (e) {
        toastError(`La taxe et la prime TTC du devis n'ont pas pu être remises à la règle de calcul : ${messageEnregistrement(e)}.`);
        return null;
      }
    } else if (aFinaliser || horsRegle) {
      try {
        await quoteApi.finalizeFlotteQuote({
          IdDevis: Number(idDevis),
          IdClient: Number(selectedClient?.id || 1),
          IdAssure: Number(assureId || selectedClient?.id || 1),
          Flotte: true,
        });
      } catch (e) {
        setFinalisationFlotteEnAttente(true);
        toastError(`Véhicules enregistrés, mais le calcul des totaux du devis a échoué : ${messageEnregistrement(e)}. Enregistrez à nouveau.`);
        return null;
      }
    } else {
      info('Aucune modification de la flotte à enregistrer.');
    }
    setFinalisationFlotteEnAttente(false);
    setEnteteOrigine(enteteDevis);
    setReductionsAuDela(false);
    // Tout est enregistré : seules restent les garanties d'un véhicule saisi hors de la liste
    setGarantiesFlotte((prev) => (prev[CLE_SAISIE] ? { [CLE_SAISIE]: prev[CLE_SAISIE] } : {}));
    await joindrePiecesFlotte(idDevis, vehicules);
    return idDevis;
  };

  // Pièces des véhicules de la flotte (carte grise, visite technique, preuve de paiement) choisies avant leur enregistrement :
  // jointes à chaque véhicule par son immatriculation, sans bloquer le devis ; une pièce refusée reste en attente
  const chargerPiecesFlotte = async (idDevis) => {
    if (!idDevis) { setPiecesFlotteEnregistrees([]); return; }
    try {
      setPiecesFlotteEnregistrees((await documentsAutoApi.lister({ devis: idDevis })).Documents || []);
    } catch {
      setPiecesFlotteEnregistrees([]);
    }
  };
  const joindrePiecesFlotte = async (idDevis, vehicules) => {
    const restes = {};
    let nonJointes = 0;
    let erreur = '';
    for (const v of vehicules) {
      const pieces = piecesFlotte[v.cle] || [];
      if (!pieces.length) continue;
      // eslint-disable-next-line no-await-in-loop
      const echecs = await envoyerPiecesEnAttente({ devis: idDevis, vehicule: cleImmatriculation(v.immatriculation) }, pieces);
      restes[v.cle] = { envoyees: new Set(pieces.map((p) => p.cle)), echecs };
      nonJointes += echecs.length;
      erreur = erreur || echecs[0]?.erreur || '';
    }
    if (Object.keys(restes).length) {
      setPiecesFlotte((prev) => {
        const suite = { ...prev };
        for (const [cle, { envoyees, echecs }] of Object.entries(restes)) {
          suite[cle] = [...echecs, ...(prev[cle] || []).filter((p) => !envoyees.has(p.cle))];
          if (!suite[cle].length) delete suite[cle];
        }
        return suite;
      });
      if (nonJointes) {
        warning(`Devis enregistré sans ${nonJointes > 1 ? `${nonJointes} pièces` : 'une pièce'} des véhicules (${erreur}) : à joindre depuis le devis.`);
      }
    }
    await chargerPiecesFlotte(idDevis);
  };
  useEffect(() => {
    if (typeContrat === 'FLOTTE' && editIddevis) chargerPiecesFlotte(editIddevis);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [typeContrat, editIddevis]);

  // ----------------------------------------------------
  // ENREGISTREMENT & VALIDATION DU DEVIS AUTOMOBILE
  // ----------------------------------------------------
  const handleFinalSubmit = async () => {
    const selectedClient = clients.find((c) => String(c.id) === String(souscripteurId));
    if (!selectedClient) {
      toastError('Choisissez le souscripteur dans la liste des clients.');
      setStep(ETAPE_CLIENT);
      return;
    }
    // NSIA fait la loi : pas d'enregistrement avant son prix ; passerelle en panne : barème OREOLE, signalé
    if (nsia.actif && typeContrat !== 'FLOTTE') {
      // Client par défaut jamais choisi : le prix NSIA est demandé pour lui avant l'enregistrement
      if (nsia.applicable && !nsia.idclient) {
        setSouscripteurChoisi(true);
        warning('Cotation NSIA en cours : patientez quelques secondes.');
        return;
      }
      if (nsia.attente) {
        warning('Cotation NSIA en cours : patientez quelques secondes.');
        return;
      }
      if (nsia.bloquant) {
        toastError(nsia.bloquant);
        setStep(3);
        return;
      }
      if (nsia.panne) warning('Passerelle NSIA indisponible : devis enregistré au barème OREOLE.');
    }
    if (flotteNsia.actif && typeContrat === 'FLOTTE') {
      if (flotteNsia.applicable && !flotteNsia.idclient) {
        setSouscripteurChoisi(true);
        warning('Cotation NSIA en cours : patientez quelques secondes.');
        return;
      }
      if (flotteNsia.attente) {
        warning('Cotation NSIA en cours : patientez quelques secondes.');
        return;
      }
      if (flotteNsia.bloquant) {
        toastError(flotteNsia.bloquant);
        setStep(3);
        return;
      }
      if (flotteNsia.panne) warning('Cotation NSIA non disponible : flotte enregistrée au barème OREOLE.');
    }
    // Sécurité routière facturée sans formule : ses sommes ne figureraient pas sur les Conditions Particulières
    if (typeContrat !== 'FLOTTE' && sansFormuleSecurite(formuleSecuriteCode) && formulesSecurite.length > 1
      && garanties.some((g) => g.acquise && estSecuriteRoutiere(g) && Number(g.primeNette) > 0 && !aDesSommes(g))) {
      toastError('Choisissez la formule de sécurité routière du véhicule.');
      setStep(2);
      return;
    }
    // Manuel NSIA v4 : RC selon la charge utile, ou celle du tracteur routier à son usage
    if (typeContrat !== 'FLOTTE' && ((chargeUtileRequise && !(Number(chargeUtile) > 0)) || tracteurSansUsage)) {
      toastError(tracteurSansUsage ? MESSAGE_TRACTEUR : MESSAGE_CHARGE_UTILE);
      setStep(2);
      return;
    }
    const needsDerogation = reductionCommercialeRetenue > 0;

    const newQuote = {
      // En mode édition (Modifier), on repasse le vrai id du devis existant : save_quotation
      // (Django) le détecte et met à jour ce devis/véhicule au lieu d'en créer un nouveau.
      id: editIddevis || undefined,
      client_nom: selectedClient?.nomcomplet || nomAssure || 'Assuré',
      client_id: selectedClient?.id,
      produit: typeContrat === 'FLOTTE'
        ? `Flotte Automobile (${flotteVehicules.length} Véhicules)`
        : `Automobile (${marqueVehicule} ${modeleVehicule || 'Standard'})`,
      branche: 'Auto',
      type_contrat: typeContrat,
      flotte: typeContrat === 'FLOTTE',
      nombre_vehicules: typeContrat === 'FLOTTE' ? flotteVehicules.length : 1,
      compagnie,
      compagnie_id: Number(compagnieId),
      prime_brute: calculFinancier.primeAnnuelle,
      taux_remise: reductionCommercialeRetenue,
      montant_remise: Math.round(calculFinancier.primeAnnuelle * (reductionCommercialeRetenue / 100)),
      prime_nette: calculFinancier.primeNette,
      accessoires: calculFinancier.accessoire,
      taxes: calculFinancier.taxeEnregistrement,
      fga: calculFinancier.fga,
      cedeao: calculFinancier.cedeao,
      prime_totale: calculFinancier.primeTtc,
      commission_estimee: Math.round(calculFinancier.primeNette * 0.10),
      taux_commission: '10%',
      date_emission: dateEmission,
      date_effet: dateEffet,
      date_expiration: effectiveDateExpiration,
      validite_jours: 30,
      statut: needsDerogation ? 'En attente approbation' : 'En attente',
      statut_badge: needsDerogation ? 'purple' : 'amber',
      numero_police_compagnie: numeroPoliceCompagnie || 'RAS',
      details: {
        typeContrat,
        numeroPoliceCompagnie,
        idCompagnie: Number(compagnieId),
        compagnie,
        idTarif: Number(categorieId),
        categorieContrat,
        codeUsage: Number(usageId),
        usageVehicule,
        idCarrosserie: Number(carrosserieId),
        carrosserie,
        reductionCommerciale: reductionCommercialeRetenue,
        bonusMalus,
        reductionsNsia: saisieReductionsNsia,
        idTerme: Number(termeId),
        termeContrat,
        idDuree: Number(dureeId),
        dureeContrat,
        dateEmission,
        dateEffet,
        dateExpiration: effectiveDateExpiration,
        codeCarburant: Number(energieId),
        energie,
        codeAlarme: Number(systemeSecuriteId),
        systemeSecurite,
        codeFormuleSecuriteRoutiere: formuleSecuriteCode,
        idOptionAssistance: Number(formuleAssistanceId),
        idMarque: Number(marqueId),
        marqueVehicule,
        idGenreVehicule: Number(genreId),
        genreVehicule,
        typeCommercial,
        remorqueAttelee: Boolean(remorqueAttelee) && !tracteurSansSurprimeRemorque(genreVehicule),
        modeleVehicule,
        puissanceFiscale,
        chargeUtile,
        nombrePlace,
        valeurNeuf,
        valeurVenale,
        valeurAccessoire,
        immatriculation: typeContrat === 'FLOTTE' ? `${flotteVehicules.length} Véhicules` : immatriculation,
        numeroCarteBrune,
        numeroChassis,
        numeroMoteur,
        dateMec,
        carburantAutreMatiere,
        transportEleves,
        transportEmployes,
        transportPassagerSupplementaire,
        nsiaAutoPlus,
        flotteVehicules: typeContrat === 'FLOTTE' ? flotteVehicules : null,
        idOffre: Number(offreId),
        // Création : IdDevis 0 et avenant 1 (affaire nouvelle) ; modification : le devis réel et son avenant
        idDevis: editIddevis || 0,
        idAvenant: editIdAvenant || 1,
        idTypeVehicule: typesVehicules.find((tv) => tv.libelle === typeCommercial)?.id,
        offreSelectionnee,
        idAssure: assureId || undefined,
        primeImposeeActive: impositionActive,
        garanties,
        nomAssure,
        telephoneClient,
        nomConducteur,
        adresseConducteur,
        categoriePermis,
        numeroPermis,
        lieuHabitation,
        numeroConducteur,
        idDevisDetail: editIdDevisDetail || undefined,
      },
    };

    // 1. Enregistrement en base : POST /api/enregistrementdevis (sp_creation_devis). Le devis complet
    // est transmis tel quel : le faire passer d'abord par dataStore.saveQuote perdait la compagnie, les
    // dates et la réduction, et son identifiant local faisait répondre « Devis inexistant ».
    // Flotte : un appel par véhicule (voir enregistrerFlotte).
    let devisApiId = null;
    if (typeContrat === 'FLOTTE') {
      devisApiId = await enregistrerFlotte(newQuote, selectedClient);
      if (!devisApiId) return;
      // Prix NSIA imposé au devis par le serveur, véhicule par véhicule, avant de relire le devis
      if (flotteNsia.active) {
        try {
          await flotteNsia.rattacher(devisApiId);
        } catch (e) {
          toastError(`Flotte enregistrée au barème OREOLE, prix NSIA non appliqué : ${messageEnregistrement(e)}.`);
        }
      }
    } else {
      try {
        const apiRes = await quoteApi.createAutoQuote(newQuote);
        const obj = Array.isArray(apiRes?.data) ? apiRes.data[0] : apiRes?.data;
        devisApiId = obj?.IdDevis || null;
        if (!devisApiId) throw new Error(obj?.OutputMessage || 'réponse inattendue du serveur');
      } catch (e) {
        console.error('Enregistrement du devis impossible', e);
        toastError(`Le devis n'a pas été enregistré : ${messageEnregistrement(e)}.`);
        return;
      }
    }

    // Pièces du véhicule choisies avant l'enregistrement : jointes maintenant, sans bloquer le devis
    if (typeContrat === 'MONO' && piecesEnAttente.length) {
      const nonJointes = await envoyerPiecesEnAttente({ devis: devisApiId }, piecesEnAttente);
      setPiecesEnAttente(nonJointes);
      if (nonJointes.length) {
        warning(`Devis enregistré sans ${nonJointes.length > 1 ? `${nonJointes.length} pièces` : 'la pièce'} du véhicule (${nonJointes[0].erreur}) : à joindre depuis le devis.`);
      }
    }

    // Relecture du devis enregistré (vrai numéro de devis) puis copie locale pour le registre
    let devisEnregistre = null;
    try {
      devisEnregistre = await quoteApi.getQuote(devisApiId);
    } catch (e) {
      console.warn('Relecture du devis enregistré impossible', e);
    }
    // Flotte : les montants sont ceux totalisés par sp_finalisation_devis, pas une estimation
    const montantsServeur = typeContrat === 'FLOTTE' && devisEnregistre
      ? {
        prime_nette: devisEnregistre.prime_nette,
        taxes: devisEnregistre.taxes,
        accessoires: devisEnregistre.accessoires,
        fga: devisEnregistre.fga,
        cedeao: devisEnregistre.cedeao,
        prime_totale: devisEnregistre.prime_totale,
      }
      : {};
    const saved = dataStore.saveQuote({ ...newQuote, ...montantsServeur, id: devisApiId, numerodevis: devisEnregistre?.numerodevis });

    // Le devis est enregistré : son brouillon éventuel n'a plus lieu d'être
    if (brouillonId) {
      brouillonApi.remove(brouillonId).catch((e) => console.warn('Suppression du brouillon impossible', e));
      setBrouillonId(null);
    }

    // 3. Si des primes ont été modifiées/imposées ou des garanties ajoutées/supprimées/décochées, appeler /api/correctiondevis/.
    // Jamais pour une flotte : sp_correction_devis appliquerait cette liste de garanties à tous ses véhicules.
    // Une garantie du barème décochée (âge du véhicule, choix de l'utilisateur) a été accordée par sp_creation_devis.
    const garantiesDecochees = garanties.some((g) => g.acquiseBareme && !g.acquise);
    // Tarif à lecture directe ou prix NSIA appliqué : ses montants remplacent ceux du barème, comme des primes imposées
    if (typeContrat !== 'FLOTTE' && (impositionActive || tarifDirectActif || nsiaApplique || deletedGaranties.length > 0 || garantiesDecochees || garanties.some((g) => g.is_new_garantie))) {
      try {
        const correctionPayload = {
          id_devis: Number(devisApiId),
          prime_annuelle: calculFinancier.primeAnnuelle,
          // CEDEAO comprise, comme l'envoie URANUS : sp_correction_devis la retire lui-même avant
          // sp_maj_manuelle_primes (envoyée hors CEDEAO, elle était retirée deux fois)
          prime_nette: calculFinancier.primeNette + calculFinancier.cedeao,
          taxe: calculFinancier.taxeEnregistrement,
          accessoire: calculFinancier.accessoire,
          cedeao: calculFinancier.cedeao,
          fga: calculFinancier.fga,
          prime_ttc: calculFinancier.primeTtc,
          date_emission: toDmy(dateEmission),
          date_effet: toDmy(dateEffet),
          date_expiration: toDmy(effectiveDateExpiration),
          numero_police: numeroPoliceCompagnie || `POL-${Date.now()}`,
          reduction_commerciale: reductionEffective,
          reduction_bns: bnsEffectif,
          reduction_flotte: typeContrat === 'FLOTTE' ? 5.0 : 0.0,
          // Une garantie décochée est omise, donc supprimée : le serveur additionne toutes les lignes
          // d'un véhicule, acquises ou non
          // Capitaux décès, IPT et FT à 0 : non indiqués, le serveur garde ceux de la formule (production/sommes_garanties.py)
          liste_garantie: garanties.filter((g) => g.acquise).map((g) => [g, decomposerFranchise(g.franchise)]).map(([g, franchise]) => ({
            id_garantie: Number(g.id_garantie) || 1,
            id_devis_detail: null,
            acquise: Boolean(g.acquise),
            souscrite: Boolean(g.acquise),
            capital: Number(String(g.capital).replace(/[^0-9]/g, '')) || 0,
            prime_annuelle: Number(g.primeAnnuelle) || 0,
            prime_nette: Number(g.primeNette) || 0,
            montant_franchise: franchise.taux,
            taux_franchise: franchise.taux,
            franchise_minimum: franchise.minimum,
            franchise_maximum: franchise.maximum,
            capital_deces: 0,
            capital_ipp: 0,
            capital_ft: 0,
            reduction_commerciale: 0,
            reduction_bns: 0,
            is_new_garantie: Boolean(g.is_new_garantie),
          })),
          supprimer_garanties_manquantes: true,
          garanties_supprimees: deletedGaranties,
        };
        await quoteApi.correctQuote(correctionPayload);
      } catch (err) {
        console.error('Correction du devis impossible', err);
        toastError(`Devis ${saved.numerodevis} enregistré, mais les primes imposées ou les garanties modifiées n'ont pas pu être appliquées.`);
      }
    }
    // Cotation NSIA rattachée au devis : ses recalculs modifieront le même devis NSIA
    if (nsiaApplique && typeContrat !== 'FLOTTE') await nsia.rattacher(devisApiId);

    if (needsDerogation) {
      success(`Devis ${saved.numerodevis} enregistré et transmis pour approbation de dérogation commerciale (${reductionCommercialeRetenue}%) !`);
    } else {
      success(`Devis Automobile ${saved.numerodevis} ${editIddevis ? 'mis à jour' : 'créé'} avec succès !`);
    }

    if (!editIddevis) {
      try {
        await telechargerDemandeEditionAttestationAuto(devisApiId);
      } catch (e) {
        console.error('Téléchargement de la demande d’édition d’attestation impossible', e);
        toastError(`Devis créé, mais le modèle de demande d’attestation n’a pas pu être généré : ${await messageErreurDemandeEditionAttestation(e)}.`);
      }
    }

    setCreatedQuote(devisEnregistre || saved);
  };

  const handleConvertToContract = async (quoteToConvert) => {
    let idContrat;
    try {
      const res = await contractApi.createContractFromQuote(quoteToConvert.id);
      idContrat = Number(res?.data?.[0]?.ObjectId);
      if (!Number.isInteger(idContrat) || idContrat <= 0) {
        throw new Error('Le serveur n’a pas retourné l’identifiant du contrat créé.');
      }
    } catch (e) {
      console.error('Conversion du devis automobile en contrat impossible', e);
      toastError(e.response?.data?.detail || e.response?.data?.message || e.message || 'Le contrat n’a pas pu être créé.');
      return;
    }
    try {
      await telechargerDemandeEditionAttestationAuto(quoteToConvert.id);
    } catch (e) {
      console.error('Téléchargement de la demande d’édition d’attestation impossible', e);
      toastError(`Contrat créé, mais le modèle de demande d’attestation n’a pas pu être généré : ${await messageErreurDemandeEditionAttestation(e)}.`);
    }
    const newContract = dataStore.convertQuoteToContract(quoteToConvert);
    success(`Devis ${quoteToConvert.numerodevis} converti en Contrat sous le numéro ${newContract.numeropolice} !`);
    setCreatedQuote(null);
    navigate(`/user/contracts/${idContrat}`);
  };

  if (isLoadingEdit) {
    return (
      <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', padding: '4rem', gap: '1rem', color: 'var(--text-muted)' }}>
        <Car size={32} color="#3b82f6" />
        <span>Chargement du devis à modifier…</span>
      </div>
    );
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem', maxWidth: '1240px', margin: '0 auto', paddingBottom: '3rem' }}>
      {/* Header avec lien Annuler et Stepper visuel */}
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: '1rem' }}>
        <div>
          <button
            type="button"
            className="btn btn-link"
            onClick={() => navigate('/user/quotes')}
            style={{ color: '#ef4444', fontWeight: 600, padding: 0, marginBottom: '0.5rem', display: 'flex', alignItems: 'center', gap: '0.35rem' }}
          >
            ← Annuler
          </button>
          <h1 className="title-xl" style={{ display: 'flex', alignItems: 'center', gap: '0.65rem' }}>
            <Car size={26} color="#3b82f6" />
            {editIddevis ? `Modifier le Devis Automobile [${editNumeroDevis || editIddevis}]` : 'Nouveau Devis Automobile'}
          </h1>
          {enIncorporation && (
            <p role="note" style={{ marginTop: '0.5rem', padding: '0.6rem 0.75rem', borderRadius: '8px', background: 'rgba(37, 99, 235, 0.1)', border: '1px solid rgba(37, 99, 235, 0.35)', color: 'var(--text-secondary)', fontSize: '0.85rem', maxWidth: '760px', lineHeight: 1.55 }}>
              <strong>Incorporation{incorporation?.NumeroPolice ? ` dans la police ${incorporation.NumeroPolice}` : ''}</strong>
              {incorporation && ` : du ${dateFrIso(dateEffet)} à l'échéance inchangée du ${dateFrIso(incorporation.DateExpiration)} (${joursCouverts} jours). La date d'émission n'est pas imprimée sur les documents.`}
              {' '}
              {forfaitIncorporation
                ? "Affaire à tarif forfaitaire : aucun prorata. Les véhicules importés d'un fichier Excel gardent la prime nette du fichier, les autres la prime annuelle du barème."
                : incorporation && `Prime du véhicule : prime annuelle du tarif × ${joursCouverts}/${joursAnneeCouverte} (${(prorataIncorporation * 100).toLocaleString('fr-FR', { maximumFractionDigits: 2 })} %).`}
              {devisAutresDates.length > 0 && (
                <span style={{ display: 'block', marginTop: '0.35rem' }}>
                  Autre{devisAutresDates.length > 1 ? 's' : ''} devis d'incorporation en cours :{' '}
                  {devisAutresDates.map((d, i) => (
                    <React.Fragment key={d.IdDevis}>
                      {i > 0 && ' ; '}
                      <a href={`/user/quotes/auto?edit=${d.IdDevis}&incorporation=1`} style={{ color: '#38bdf8', fontWeight: 700 }}>
                        {String(d.NumeroDevis || '').trim()}
                      </a>
                      {` au ${dateFrIso(d.DateEffet)}, ${Number(d.Objets) || 0} véhicule${Number(d.Objets) > 1 ? 's' : ''}`}
                    </React.Fragment>
                  ))}
                </span>
              )}
            </p>
          )}
          {avertissementReprise && (
            <p style={{ marginTop: '0.5rem', padding: '0.6rem 0.75rem', borderRadius: '8px', background: 'rgba(245, 158, 11, 0.12)', border: '1px solid rgba(245, 158, 11, 0.4)', color: '#f59e0b', fontSize: '0.85rem', maxWidth: '760px' }}>
              {avertissementReprise}
            </p>
          )}
        </div>

        {/* Stepper à 4 onglets : le client d'abord (BNS selon son ancienneté, prix NSIA demandé pour lui), l'enregistrement au
            décompte. Les numéros internes des écrans restent ceux d'origine (brouillons, contrôles de l'enregistrement). */}
        <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap' }}>
          {ORDRE_ETAPES.map((item, rang) => ({ ...item, label: `${rang + 1}. ${item.label}` })).map((item) => (
            <button
              key={item.stepNum}
              type="button"
              onClick={() => setStep(item.stepNum)}
              style={{
                padding: '0.45rem 0.85rem',
                borderRadius: '6px',
                fontSize: '0.8rem',
                fontWeight: 700,
                cursor: 'pointer',
                border: step === item.stepNum ? '2px solid #2563eb' : '1px solid var(--border-subtle)',
                background: step === item.stepNum ? 'rgba(37, 99, 235, 0.2)' : 'rgba(255, 255, 255, 0.03)',
                color: step === item.stepNum ? '#60a5fa' : 'var(--text-muted)',
                transition: 'all 0.15s ease',
              }}
            >
              {item.label}
            </button>
          ))}
          <button
            type="button"
            className="btn btn-secondary"
            onClick={handleSaveDraft}
            disabled={enregistrementBrouillon}
            title="Enregistrer la saisie en cours pour la reprendre plus tard (registre des devis > Brouillons en cours)"
            style={{ padding: '0.45rem 0.85rem', borderRadius: '6px', fontSize: '0.8rem', fontWeight: 700, display: 'flex', alignItems: 'center', gap: '0.35rem' }}
          >
            <Save size={14} />
            {enregistrementBrouillon ? 'Enregistrement…' : (brouillonId ? 'Mettre à jour le brouillon' : 'Enregistrer le brouillon')}
          </button>
        </div>
      </div>

      <BandeauQuestionnaire
        qd={qd}
        onChercherClient={(nom) => { setSearchSouscripteur(nom); setStep(4); }}
        onCreerClient={() => setIsQuickAddClientOpen(true)}
        actions={qd.devis?.genre === 'auto' && qd.devis.vehicules ? [{
          libelle: `Reprendre ${qd.devis.vehicules > 1 ? `les ${qd.devis.vehicules} véhicules` : 'le véhicule'}`,
          icone: FileSpreadsheet,
          principal: true,
          occupe: repriseQuestionnaire,
          disabled: repriseQuestionnaire,
          titre: compagnieId ? 'Véhicules de la fiche de tarification du client (un véhicule : devis mono, plusieurs : flotte)' : "Choisissez d'abord la compagnie et la catégorie",
          onClick: reprendreVehiculesQuestionnaire,
        }] : []}
      />

      {/* =========================================================================
          ÉCRAN 1 : CONTRAT
          ========================================================================= */}
      {step === 1 && (
        <div className="glass-panel" style={{ padding: '2rem', borderRadius: '12px' }}>
          <h3 style={{ color: '#3b82f6', fontWeight: 800, textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: '1.5rem', fontSize: '1.05rem' }}>
            CONTRAT
          </h3>

          {/* TYPE DE CONTRAT SELECT */}
          <div style={{ maxWidth: '280px', marginBottom: '1.75rem' }}>
            <label className="form-label" style={{ fontWeight: 700, fontSize: '0.8rem', color: '#94a3b8' }}>
              TYPE DE CONTRAT
            </label>
            <select
              className="form-control"
              value={typeContrat}
              onChange={(e) => setTypeContrat(e.target.value)}
              style={{ fontWeight: 700, borderColor: '#3b82f6', background: 'rgba(59, 130, 246, 0.08)' }}
            >
              <option value="FLOTTE">FLOTTE</option>
              <option value="MONO">MONO-VÉHICULE</option>
            </select>
            {aLeDroit('imports.excel') && (
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => setImportFlotteOuvert(true)}
                disabled={!compagnieId}
                title="Formulaire assurance auto rempli par le client : un véhicule (devis mono) ou plusieurs (devis flotte). Choisissez d'abord la compagnie et la catégorie."
                style={{ marginTop: '0.6rem', fontSize: '0.82rem', padding: '0.45rem 0.8rem', display: 'flex', alignItems: 'center', gap: '0.4rem' }}
              >
                <FileSpreadsheet size={15} /> Importer le formulaire auto (Excel)
              </button>
            )}
          </div>

          {/* Ligne 1 : Numéro police compagnie | Compagnie d'Assurance | (Catégorie & Usage uniquement si MONO) */}
          <div className="responsive-form-row" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '1.25rem', marginBottom: '1.25rem' }}>
            <div className="form-group">
              <label className="form-label">Numéro de police compagnie</label>
              <input
                type="text"
                className="form-control"
                placeholder="Ex: POL-AXA-2026-09"
                value={numeroPoliceCompagnie}
                onChange={(e) => setNumeroPoliceCompagnie(e.target.value)}
              />
            </div>

            <div className="form-group">
              <label className="form-label">Compagnie d'Assurance</label>
              <select
                className="form-control"
                value={compagnie}
                onChange={(e) => {
                  setCompagnie(e.target.value);
                  const selectedCie = companies.find((c) => c.nom === e.target.value);
                  if (selectedCie) setCompagnieId(selectedCie.id);
                }}
              >
                {sortUniqueBy(companies, (c) => c.nom).map((c) => (
                  <option key={c.id || c.nom} value={c.nom}>
                    {c.nom}
                  </option>
                ))}
              </select>
            </div>

            {/* En mode MONO : Catégorie & Usage sont au niveau du contrat. En mode FLOTTE : ils sont définis par véhicule dans l'étape 2 (conforme OREOLE) */}
            {typeContrat === 'MONO' && (
              <>
                <div className="form-group">
                  <label className="form-label">Catégorie (* requis)</label>
                  <select
                    className="form-control"
                    value={categorieCimaChoisie?.id ?? ''}
                    onChange={(e) => choisirGrille(categoriesCima.find((cat) => Number(cat.id) === Number(e.target.value)))}
                  >
                    {sortUniqueBy(categoriesCima, (cat) => cat.libelle).map((cat) => (
                      <option key={cat.id} value={cat.id}>
                        {cat.libelle}
                      </option>
                    ))}
                  </select>
                  {avertissementSociete}
                </div>

                {isNsiaCompany && (
                  <div className="form-group">
                    <label className="form-label" htmlFor="tarif-specifique-mono">Formules NSIA</label>
                    <select
                      id="tarif-specifique-mono"
                      className="form-control"
                      value={tarifSpecifiqueChoisi?.id ?? ''}
                      disabled={tarifsSpecifiques.length === 0}
                      onChange={(e) => choisirGrille(e.target.value
                        ? tarifsSpecifiques.find((t) => Number(t.id) === Number(e.target.value))
                        : categorieCimaChoisie)}
                    >
                      <option value="">{tarifsSpecifiques.length > 0 ? 'Aucune' : 'Aucune formule NSIA pour cette catégorie'}</option>
                      {trierParLibelle(tarifsSpecifiques, (t) => t.libelle).map((t) => (
                        <option key={t.id} value={t.id}>
                          {t.libelle}
                        </option>
                      ))}
                    </select>
                  </div>
                )}

                <div className="form-group">
                  <label className="form-label" style={{ background: 'rgba(59, 130, 246, 0.2)', padding: '0.1rem 0.4rem', borderRadius: '4px', width: 'fit-content' }}>
                    Usage Véhicule
                  </label>
                  <select
                    className="form-control"
                    value={usageVehicule}
                    onChange={(e) => {
                      setUsageVehicule(e.target.value);
                      const u = usages.find((usg) => usg.libelle === e.target.value);
                      if (u) setUsageId(u.id);
                    }}
                  >
                    {sortUniqueBy(usages, (u) => u.libelle).map((u) => (
                      <option key={u.id} value={u.libelle}>
                        {u.libelle}
                      </option>
                    ))}
                  </select>
                </div>
              </>
            )}
          </div>

          {/* Ligne 2 : (Carrosseries si MONO) | Reduction commerciale (* requis) | BNS | Terme du contrat */}
          <div className="responsive-form-row" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '1.25rem', marginBottom: '1.25rem' }}>
            {typeContrat === 'MONO' && (
              <div className="form-group">
                <label className="form-label">Carrosseries</label>
                <select
                  className="form-control"
                  value={carrosserie}
                  onChange={(e) => {
                    setCarrosserie(e.target.value);
                    const car = carrosseriesFiltrees.find((c) => c.libelle === e.target.value);
                    if (car) setCarrosserieId(car.id);
                  }}
                >
                  {sortUniqueBy(carrosseriesFiltrees, (car) => car.libelle).map((car) => (
                    <option key={car.id} value={car.libelle}>
                      {car.libelle}
                    </option>
                  ))}
                </select>
              </div>
            )}

            <div className="form-group">
              <label className="form-label">Réduction commerciale (%)</label>
              <input
                type="number"
                min="0"
                max={reductionCommercialeMax}
                className="form-control"
                value={reductionCommerciale}
                onChange={(e) => {
                  const raw = e.target.value;
                  if (raw === '') {
                    setReductionCommerciale('');
                    return;
                  }
                  const saisie = Math.max(0, Math.min(reductionMaxAuto, Number(raw)));
                  setReductionCommerciale(saisie);
                }}
              />
            </div>

            {champBns()}

            {champsReductionsNsia()}

            <div className="form-group">
              <label className="form-label">Terme du contrat</label>
              <TermeContratSelect
                value={termeId}
                onChange={(id) => {
                  setTermeId(id);
                  setTermeContrat(libelleTerme(id));
                  // « Autre » ouvre la durée libre (date d'expiration saisie)
                  const duree = dureeSelonTerme(id, dureeId);
                  setDureeId(duree);
                  setDureeContrat(libelleDuree(duree));
                }}
              />
            </div>
          </div>

          {/* Option Spécifique Compagnie NSIA (conforme OREOLE Step 1) */}
          {isNsiaCompany && (
            <div style={{ marginBottom: '1.25rem', padding: '0.75rem 1rem', background: 'rgba(59, 130, 246, 0.08)', borderRadius: '8px', border: '1px solid rgba(59, 130, 246, 0.2)' }}>
              <label style={{ display: 'flex', alignItems: 'center', gap: '0.6rem', fontSize: '0.9rem', color: '#60a5fa', fontWeight: 700, cursor: 'pointer' }}>
                <input
                  type="checkbox"
                  checked={nsiaAutoPlus}
                  onChange={(e) => {
                    const coche = e.target.checked;
                    setNsiaAutoPlus(coche);
                    // Flotte : la case vaut pour tous les véhicules, retarifés à l'enregistrement
                    const aChanger = typeContrat === 'FLOTTE' ? flotteVehicules.filter((v) => Boolean(v.nsiaAutoPlus) !== coche).length : 0;
                    if (aChanger) {
                      setFlotteVehicules((prev) => prev.map((v) => ({ ...v, nsiaAutoPlus: coche })));
                      info(`NSIA Auto Plus ${coche ? 'demandé' : 'retiré'} pour ${aChanger} véhicule${aChanger > 1 ? 's' : ''} de la flotte : garanties recalculées.`);
                    }
                  }}
                  style={{ width: '16px', height: '16px', accentColor: '#2563eb' }}
                />
                NSIA Auto Plus
              </label>
              {ageAdmisGarantie(compagnieId, ID_SOUS_GARANTIE_NSIA_AUTO_PLUS) && (
                <div style={{ fontSize: '0.76rem', color: 'var(--text-muted)', marginTop: 4 }}>
                  Admise pour les véhicules {ageAdmisGarantie(compagnieId, ID_SOUS_GARANTIE_NSIA_AUTO_PLUS)} : cochée d'office quand la mise en circulation saisie à l'écran Véhicule donne 5 ans et plus.
                  {typeContrat === 'FLOTTE' && ' Cochée, elle est demandée pour tous les véhicules de la flotte.'}
                  {nsiaAutoPlus && typeContrat === 'MONO' && nonAdmisePour(instantaneVehicule())(ID_SOUS_GARANTIE_NSIA_AUTO_PLUS) && (
                    <span style={{ color: '#f59e0b', display: 'block' }}>
                      {nonAdmisePour(instantaneVehicule())(ID_SOUS_GARANTIE_NSIA_AUTO_PLUS)} : {garanties.some((g) => Number(g.id_garantie) === ID_SOUS_GARANTIE_NSIA_AUTO_PLUS && g.acquise)
                        ? 'accordée quand même (case cochée)' : 'non retenue par le tarif NSIA'}
                    </span>
                  )}
                </div>
              )}
            </div>
          )}

          {/* Ligne 3 : Date d'emission | Date d'effet (* requis) | Durée du contrat | Date d'expiration (* requis) */}
          <div className="responsive-form-row" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '1.25rem', marginBottom: '2rem' }}>
            <div className="form-group">
              <label className="form-label">Date d'émission</label>
              <input
                type="date"
                className="form-control"
                value={dateEmission}
                readOnly
                disabled
                title="Date du jour, non modifiable"
              />
            </div>

            <div className="form-group">
              <label className="form-label">{enIncorporation ? "Date d'incorporation" : "Date d'effet (* requis)"}</label>
              <input
                type="date"
                className="form-control"
                value={dateEffet}
                onChange={(e) => setDateEffet(e.target.value)}
                min={enIncorporation ? incorporation?.DateEffetContrat : undefined}
                max={enIncorporation ? effectiveDateExpiration : undefined}
              />
            </div>

            <div className="form-group">
              <label className="form-label">Durée du contrat</label>
              {enIncorporation ? (
                <div className="form-control" aria-readonly="true">
                  {incorporation ? `${joursCouverts} jours jusqu'à l'échéance` : "Durée restante jusqu'à l'échéance initiale"}
                </div>
              ) : (
                <DureeContratSelect
                  value={dureeId}
                  onChange={(id) => {
                    setDureeId(id);
                    setDureeContrat(libelleDuree(id));
                  }}
                />
              )}
            </div>

            <div className="form-group">
              <label className="form-label">{enIncorporation ? 'Échéance du contrat principal (inchangée)' : "Date d'expiration (* requis)"}</label>
              {enIncorporation ? (
                <input type="date" className="form-control" value={effectiveDateExpiration} readOnly disabled />
              ) : Number(dureeId) === 5 ? (
                <input
                  type="date"
                  className="form-control"
                  value={customDateExpiration}
                  onChange={(e) => setCustomDateExpiration(e.target.value)}
                />
              ) : (
                <div style={{ fontSize: '1.1rem', fontWeight: 800, color: 'var(--primary-500)', padding: '0.6rem 0' }}>
                  {effectiveDateExpiration}
                </div>
              )}
            </div>
          </div>

          {/* Boutons Précédent (écran Client) & Suivant */}
          <div style={{ display: 'flex', gap: '1rem', alignItems: 'center', justifyContent: 'flex-start' }}>
            <button
              type="button"
              className="btn btn-link"
              onClick={() => setStep(ETAPE_CLIENT)}
              style={{ color: '#ef4444', fontWeight: 600, padding: 0 }}
            >
              ← Précédent
            </button>
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => setStep(2)}
              style={{ padding: '0.65rem 1.75rem', fontWeight: 700, borderRadius: '8px', background: '#2563eb' }}
            >
              Suivant →
            </button>
          </div>
        </div>
      )}

      {/* =========================================================================
          ÉCRAN 2 : VÉHICULE & GESTION PARC FLOTTE
          ========================================================================= */}
      {step === 2 && (
        <div className="glass-panel" style={{ padding: '2rem', borderRadius: '12px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1.5rem', flexWrap: 'wrap', gap: '1rem' }}>
            <h3 style={{ color: '#3b82f6', fontWeight: 800, textTransform: 'uppercase', letterSpacing: '0.05em', fontSize: '1.05rem' }}>
              VÉHICULE {typeContrat === 'FLOTTE' && `(PARC FLOTTE : ${flotteVehicules.length} VÉHICULES)`}
            </h3>
            {typeContrat === 'FLOTTE' && (
              <div style={{ display: 'flex', gap: '0.5rem', alignItems: 'center', flexWrap: 'wrap' }}>
                {editingFlotteIndex !== null && (
                  <span style={{ fontSize: '0.8rem', color: '#f59e0b', fontWeight: 700 }}>
                    Modification du véhicule {flotteVehicules[editingFlotteIndex]?.immatriculation}
                  </span>
                )}
                <button
                  type="button"
                  className="btn btn-secondary"
                  onClick={handleAjouterOuMajVehicule}
                  style={{ fontSize: '0.85rem', padding: '0.45rem 0.9rem', display: 'flex', alignItems: 'center', gap: '0.4rem' }}
                >
                  {editingFlotteIndex !== null
                    ? <><Save size={16} /> Mettre à jour ce véhicule</>
                    : <><Plus size={16} /> Ajouter le véhicule courant à la flotte</>}
                </button>
                {editingFlotteIndex !== null && (
                  <button
                    type="button"
                    className="btn btn-link"
                    onClick={handleNouveauVehicule}
                    style={{ fontSize: '0.85rem', color: 'var(--text-muted)' }}
                  >
                    Nouveau véhicule
                  </button>
                )}
              </div>
            )}
          </div>

          {/* Si Type Contrat === 'FLOTTE' : Le choix Catégorie, Usage, Carrosserie et Offre se fait individuellement par véhicule (conforme OREOLE) */}
          {typeContrat === 'FLOTTE' && (
            <div style={{ background: 'rgba(59, 130, 246, 0.04)', border: '1px solid rgba(59, 130, 246, 0.2)', padding: '1.25rem', borderRadius: '8px', marginBottom: '1.5rem' }}>
              <h4 style={{ fontSize: '0.85rem', fontWeight: 800, color: '#60a5fa', textTransform: 'uppercase', marginBottom: '1rem', letterSpacing: '0.05em' }}>
                PARAMÈTRES TARIFAIRES DU VÉHICULE (CONTRAT FLOTTE)
              </h4>
              <div className="responsive-form-row" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '1.25rem' }}>
                <div className="form-group">
                  <label className="form-label">Catégorie CIMA (* requis)</label>
                  <select
                    className="form-control"
                    value={categorieCimaChoisie?.id ?? ''}
                    onChange={(e) => choisirGrille(categoriesCima.find((cat) => Number(cat.id) === Number(e.target.value)))}
                  >
                    {trierParLibelle(categoriesCima, (cat) => cat.libelle).map((cat) => (
                      <option key={cat.id} value={cat.id}>
                        {cat.libelle}
                      </option>
                    ))}
                  </select>
                </div>

                {isNsiaCompany && (
                  <div className="form-group">
                    <label className="form-label" htmlFor="tarif-specifique-flotte">Formules NSIA</label>
                    <select
                      id="tarif-specifique-flotte"
                      className="form-control"
                      value={tarifSpecifiqueChoisi?.id ?? ''}
                      disabled={tarifsSpecifiques.length === 0}
                      onChange={(e) => choisirGrille(e.target.value
                        ? tarifsSpecifiques.find((t) => Number(t.id) === Number(e.target.value))
                        : categorieCimaChoisie)}
                    >
                      <option value="">{tarifsSpecifiques.length > 0 ? 'Aucune' : 'Aucune formule NSIA pour cette catégorie'}</option>
                      {trierParLibelle(tarifsSpecifiques, (t) => t.libelle).map((t) => (
                        <option key={t.id} value={t.id}>
                          {t.libelle}
                        </option>
                      ))}
                    </select>
                  </div>
                )}

                <div className="form-group">
                  <label className="form-label">Usage Véhicule (* requis)</label>
                  <select
                    className="form-control"
                    value={usageVehicule}
                    onChange={(e) => {
                      setUsageVehicule(e.target.value);
                      const u = usages.find((usg) => usg.libelle === e.target.value);
                      if (u) setUsageId(u.id);
                    }}
                  >
                    {trierParLibelle(usages, (u) => u.libelle).map((u) => (
                      <option key={u.id} value={u.libelle}>
                        {u.libelle}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="form-group">
                  <label className="form-label">Carrosserie (* requis)</label>
                  <select
                    className="form-control"
                    value={carrosserie}
                    onChange={(e) => {
                      setCarrosserie(e.target.value);
                      const car = carrosseriesFiltrees.find((c) => c.libelle === e.target.value);
                      if (car) setCarrosserieId(car.id);
                    }}
                  >
                    {trierParLibelle(carrosseriesFiltrees, (car) => car.libelle).map((car) => (
                      <option key={car.id} value={car.libelle}>
                        {car.libelle}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="form-group">
                  <label className="form-label" htmlFor="offre-vehicule-flotte">Formule d'Offre pour ce véhicule</label>
                  {categorieSelectionnee?.code === '204' && idOffrePool > 0 && (
                <div style={{ display: 'flex', gap: '1rem', flexWrap: 'wrap', alignItems: 'center', marginBottom: '0.5rem', fontSize: '0.86rem' }}>
                  <span style={{ fontWeight: 700 }}>Transport public de voyageurs :</span>
                  <label style={{ display: 'flex', gap: '0.35rem', alignItems: 'center', cursor: 'pointer' }}>
                    <input type="radio" name="tarif-tpv" checked={Number(offreId) === idOffrePool} onChange={() => choisirOffre(idOffrePool)} />
                    Pool TPV (tarif du Pool, RC + Recours dus au Pool)
                  </label>
                  <label style={{ display: 'flex', gap: '0.35rem', alignItems: 'center', cursor: 'pointer' }}>
                    <input type="radio" name="tarif-tpv" checked={Number(offreId) !== idOffrePool}
                      onChange={() => { const autre = offresProposees.find((o) => Number(o.id) !== idOffrePool); if (autre) choisirOffre(autre.id); }} />
                    Assureur (primes de la compagnie, à imposer)
                  </label>
                </div>
              )}
              <select
                    id="offre-vehicule-flotte"
                    className="form-control"
                    value={Number(offreId) || ''}
                    onChange={(e) => choisirOffre(e.target.value)}
                  >
                    {offresProposees.map((o) => (
                      <option key={o.id} value={o.id}>
                        {libelleOptionOffre(o)}
                      </option>
                    ))}
                  </select>
                  {refusOffre && (
                    <p role="alert" className="da-refus">{refusOffre}</p>
                  )}
                  {listeOffresCategorie && listeOffresCategorie.length === 0 && (
                    <div style={{ marginTop: '0.35rem', fontSize: '0.75rem', color: '#f59e0b' }}>
                      Aucune offre active pour la catégorie « {categorieContrat} ».
                    </div>
                  )}
                  {offreId && !offreParametree(offreId) && (
                    <div style={{ marginTop: '0.35rem', fontSize: '0.75rem', color: '#f59e0b' }}>
                      Offre non paramétrée pour {compagnie || 'cette compagnie'} : aucune garantie ne sera calculée.
                    </div>
                  )}
                  {(() => {
                    const cle = cleVehiculeAffiche();
                    const v = vehiculeParCle(cle);
                    const perso = v && garantiesPersonnalisees(v);
                    const etat = !v ? null
                      : garantiesAReviser(v) ? { texte: 'Garanties personnalisées à revoir : le véhicule a changé', couleur: '#f59e0b' }
                        : perso ? {
                          texte: `Garanties personnalisées : ${perso.garanties.filter((g) => g.acquise).length} garanties, prime nette ${calculerTotauxDevisAuto({ garanties: perso.garanties }).pn.toLocaleString('fr-FR')} F`,
                          couleur: '#60a5fa',
                        }
                          : garantiesFlotte[cle]?.bareme ? { texte: 'Garanties remises au barème à l\'enregistrement', couleur: 'var(--text-muted)' }
                            : null;
                    return (
                      <>
                        <button
                          type="button"
                          className="btn btn-secondary"
                          onClick={() => ouvrirGarantiesVehicule(cle)}
                          title="Voir les garanties de l'offre pour ce véhicule, en retirer, en ajouter ou imposer leurs primes"
                          style={{ marginTop: '0.5rem', width: '100%', display: 'flex', alignItems: 'center', justifyContent: 'center', gap: '0.4rem', fontWeight: 700, fontSize: '0.82rem', padding: '0.45rem 0.75rem' }}
                        >
                          <Shield size={15} /> Garanties de l'offre
                        </button>
                        {etat && <div style={{ marginTop: '0.35rem', fontSize: '0.75rem', color: etat.couleur }}>{etat.texte}</div>}
                      </>
                    );
                  })()}
                </div>
              </div>
            </div>
          )}

          {typeContrat === 'MONO' && (
            <PiecesVehiculeAuto
              cible={editIddevis ? { devis: editIddevis } : null}
              enAttente={piecesEnAttente}
              setEnAttente={setPiecesEnAttente}
              listes={{ marques, genres }}
              onLecture={appliquerLecturePiece}
              dateReference={dateEffet}
            />
          )}

          {/* Flotte : pièces du véhicule saisi ou modifié, rattachées à son immatriculation */}
          {typeContrat === 'FLOTTE' && (() => {
            const vehiculeEdite = editingFlotteIndex !== null ? flotteVehicules[editingFlotteIndex] : null;
            const cle = vehiculeEdite?.cle || clePiecesSaisie;
            const cible = editIddevis && vehiculeEdite?.enregistre && vehiculeEdite.immatEnregistree
              ? { devis: editIddevis, vehicule: cleImmatriculation(vehiculeEdite.immatEnregistree) }
              : null;
            clePiecesAfficheeRef.current = cle;
            const immat = String(immatriculation || '').trim().toUpperCase();
            return (
              <PiecesVehiculeAuto
                key={cle}
                cible={cible}
                enAttente={piecesFlotte[cle] || []}
                setEnAttente={(maj) => setPiecesFlotte((prev) => {
                  const liste = typeof maj === 'function' ? maj(prev[cle] || []) : maj;
                  const suite = { ...prev, [cle]: liste };
                  if (!liste.length) delete suite[cle];
                  return suite;
                })}
                listes={{ marques, genres }}
                onLecture={(type, lecture) => (clePiecesAfficheeRef.current === cle ? appliquerLecturePiece(type, lecture) : null)}
                onModification={() => chargerPiecesFlotte(editIddevis)}
                dateReference={dateEffet}
                titre={`Pièces du véhicule${immat ? ` ${immat}` : ''}`}
              />
            );
          })()}

          {/* Ligne 1 : Énergie du véhicule (* requis) | Système de sécurité (* requis) | Formule de sécurité | Formule d'assistance */}
          <div className="responsive-form-row" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '1.25rem', marginBottom: '1.25rem' }}>
            <div className="form-group">
              <label className="form-label">Énergie du véhicule (* requis)</label>
              <select
                className="form-control"
                value={energie}
                onChange={(e) => {
                  setEnergie(e.target.value);
                  const mapEnergie = { Essence: 1, Diesel: 2, Électrique: 3, Hybride: 4 };
                  setEnergieId(mapEnergie[e.target.value] || 1);
                }}
              >
                {!energie && <option value="">-- Sélectionner --</option>}
                <option value="Diesel">Diesel</option>
                <option value="Électrique">Électrique</option>
                <option value="Essence">Essence</option>
                <option value="Hybride">Hybride</option>
              </select>
            </div>

            <div className="form-group">
              <label className="form-label">Système de sécurité (* requis)</label>
              <select
                className="form-control"
                value={systemeSecurite}
                onChange={(e) => {
                  setSystemeSecurite(e.target.value);
                  const s = systemesSecurite.find((sec) => sec.libelle === e.target.value);
                  if (s) setSystemeSecuriteId(s.id);
                }}
              >
                {sortUniqueBy(systemesSecurite, (s) => s.libelle).map((s) => (
                  <option key={s.id} value={s.libelle}>
                    {s.libelle}
                  </option>
                ))}
              </select>
            </div>

            <div className="form-group">
              <label className="form-label">Formule de sécurité routière</label>
              <select
                className="form-control"
                value={formuleSecuriteCode}
                onChange={(e) => choisirFormuleSecurite(e.target.value)}
              >
                {/* Une option par code : seul le code est enregistré (sp_creation_devis), les
                    variantes d'une même formule (SUNU : FORMULE 1 à FT différents) sont indiscernables */}
                {sortUniqueBy(formulesSecurite, (f) => f.code).map((f) => (
                  <option key={f.code} value={f.code}>
                    {f.libelle}
                  </option>
                ))}
              </select>
              {!sansFormuleSecurite(formuleSecuriteCode) && garanties.length > 0 && !loadingCalculation
                && !garanties.some((g) => estSecuriteRoutiere(g) && (aDesSommes(g) || Number(g.primeNette) > 0)) && (
                <div style={{ color: '#f59e0b', fontSize: '0.75rem', marginTop: '0.3rem' }}>
                  Non accordée : sans tarif {compagnie} pour ce véhicule.
                </div>
              )}
            </div>

            <div className="form-group">
              <label className="form-label">Formule d'assistance automobile</label>
              <select
                className="form-control"
                value={assistanceExclue ? 0 : formuleAssistanceId}
                onChange={(e) => setFormuleAssistanceId(Number(e.target.value))}
                disabled={assistanceExclue}
                title={assistanceExclue ? `Assist'Car : charge utile jusqu'à ${chargeUtileMaxAssistance.toLocaleString('fr-FR')} kg` : undefined}
              >
                {sortUniqueBy(formulesAssistance, (a) => a.libelle).map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.libelle}
                  </option>
                ))}
              </select>
            </div>
          </div>

          {/* Ligne 2 : Marque du véhicule (avec bouton +) | Genre de véhicule | Type commercial du véhicule | Remorque Attelée */}
          <div className="responsive-form-row" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '1.25rem', marginBottom: '1.25rem', alignItems: 'center' }}>
            <div className="form-group">
              <label className="form-label">Marque du véhicule</label>
              <div style={{ display: 'flex', gap: '0.4rem', alignItems: 'center' }}>
                <select
                  className="form-control"
                  value={marqueVehicule}
                  onChange={(e) => {
                    setMarqueVehicule(e.target.value);
                    const m = marques.find((mrq) => mrq.libelle === e.target.value);
                    if (m) setMarqueId(m.id);
                  }}
                  style={{ flex: 1 }}
                >
                  {!marqueVehicule && <option value="">-- Sélectionner --</option>}
                  {sortUniqueBy(marques, (m) => m.libelle).map((m) => (
                    <option key={m.id} value={m.libelle}>
                      {m.libelle}
                    </option>
                  ))}
                </select>
                <button
                  type="button"
                  className="btn btn-secondary"
                  onClick={() => setIsAddMarqueModalOpen(true)}
                  style={{ padding: '0.6rem 0.75rem', borderRadius: '8px', color: '#2563eb' }}
                  title="Ajouter une marque"
                >
                  <Plus size={16} />
                </button>
              </div>
            </div>

            <div className="form-group">
              <label className="form-label">Genre de véhicule</label>
              <select
                className="form-control"
                value={genreVehicule}
                onChange={(e) => {
                  setGenreVehicule(e.target.value);
                  const g = genres.find((gnr) => gnr.libelle === e.target.value);
                  if (g) setGenreId(g.id);
                }}
              >
                {!genreVehicule && <option value="">-- Sélectionner --</option>}
                {sortUniqueBy(genres, (g) => g.libelle).map((g) => (
                  <option key={g.id} value={g.libelle}>
                    {g.libelle}
                  </option>
                ))}
              </select>
            </div>

            <div className="form-group">
              <label className="form-label">Type commercial du véhicule</label>
              <select className="form-control" value={typeCommercial} onChange={(e) => setTypeCommercial(e.target.value)}>
                {sortUniqueBy(typesVehicules, (tc) => tc.libelle).map((tc) => (
                  <option key={tc.id || tc.libelle} value={tc.libelle}>
                    {tc.libelle}
                  </option>
                ))}
              </select>
            </div>

            <div className="form-group" style={{ display: 'flex', alignItems: 'center', gap: '0.75rem', paddingTop: '1.2rem' }}
              title={tracteurSansSurprimeRemorque(genreVehicule) ? 'Tracteur routier : pas de surprime remorque (tarif NSIA, catégories 2 et 3)' : undefined}>
              <label className="switch" style={{ position: 'relative', display: 'inline-block', width: '48px', height: '26px', opacity: tracteurSansSurprimeRemorque(genreVehicule) ? 0.5 : 1 }}>
                <input
                  type="checkbox"
                  checked={remorqueAttelee && !tracteurSansSurprimeRemorque(genreVehicule)}
                  disabled={tracteurSansSurprimeRemorque(genreVehicule)}
                  onChange={(e) => setRemorqueAttelee(e.target.checked)}
                  style={{ opacity: 0, width: 0, height: 0 }}
                />
                <span
                  style={{
                    position: 'absolute',
                    cursor: tracteurSansSurprimeRemorque(genreVehicule) ? 'not-allowed' : 'pointer',
                    top: 0,
                    left: 0,
                    right: 0,
                    bottom: 0,
                    backgroundColor: remorqueAttelee && !tracteurSansSurprimeRemorque(genreVehicule) ? '#2563eb' : '#475569',
                    borderRadius: '34px',
                    transition: '0.3s',
                  }}
                >
                  <span
                    style={{
                      position: 'absolute',
                      height: '20px',
                      width: '20px',
                      left: remorqueAttelee && !tracteurSansSurprimeRemorque(genreVehicule) ? '24px' : '3px',
                      bottom: '3px',
                      backgroundColor: 'white',
                      borderRadius: '50%',
                      transition: '0.3s',
                    }}
                  />
                </span>
              </label>
              <span style={{ fontWeight: 700, fontSize: '0.9rem', color: '#fff' }}>
                Remorque Attelée
                {tracteurSansSurprimeRemorque(genreVehicule) && (
                  <span style={{ display: 'block', fontWeight: 500, fontSize: '0.74rem', color: 'var(--text-muted)' }}>Tracteur routier : sans surprime</span>
                )}
              </span>
            </div>
          </div>

          {/* Ligne 3 : Modèle véhicule | Puissance fiscale (* requis) | Charge utile (kg) (* requis) | Nombre de place */}
          <div className="responsive-form-row" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '1.25rem', marginBottom: '1.25rem' }}>
            <div className="form-group">
              <label className="form-label">Modèle véhicule</label>
              <input
                type="text"
                className="form-control"
                placeholder="Modèle de véhicule"
                maxLength={50}
                value={modeleVehicule}
                onChange={(e) => setModeleVehicule(e.target.value)}
              />
            </div>

            <div className="form-group">
              <label className="form-label">{codeCategorieTarif === '205' ? 'Cylindrée (cm³)' : 'Puissance fiscale (CV)'} (* requis)</label>
              <input
                type="number"
                min="1"
                className="form-control"
                value={puissanceFiscale}
                onChange={(e) => setPuissanceFiscale(parseInt(e.target.value) || 0)}
              />
            </div>

            <div className="form-group">
              <label className="form-label">Charge utile (kg){chargeUtileRequise ? ' (* requis)' : ''}</label>
              <input
                type="number"
                min="0"
                className="form-control"
                value={chargeUtile}
                onChange={(e) => setChargeUtile(parseInt(e.target.value) || 0)}
              />
            </div>

            <div className="form-group">
              <label className="form-label">Nombre de places (* requis)</label>
              <input
                type="number"
                min="1"
                className="form-control"
                value={nombrePlace}
                onChange={(e) => setNombrePlace(parseInt(e.target.value) || 1)}
              />
            </div>
          </div>

          {/* Ligne 4 : Valeur à neuf | Valeur vénale | Valeur Accessoire | Immatriculation du véhicule */}
          <div className="responsive-form-row" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '1.25rem', marginBottom: '1.25rem' }}>
            <div className="form-group">
              <label className="form-label">Valeur à neuf</label>
              <AmountInput value={valeurNeuf} onChange={setValeurNeuf} />
            </div>

            <div className="form-group">
              <label className="form-label">Valeur vénale</label>
              <AmountInput value={valeurVenale} onChange={(v) => { setValeurVenale(v); setValeurVenaleSaisie(true); }} />
              {valeurVenaleTableau && (
                <span style={{ fontSize: '0.72rem', color: valeurVenaleTableau.ValeurVenale !== null && Number(valeurVenaleTableau.ValeurVenale) !== Number(valeurVenale) ? '#b45309' : 'var(--text-muted)', display: 'block', marginTop: 4 }}>
                  {valeurVenaleTableau.ValeurVenale === null
                    ? valeurVenaleTableau.Explication
                    : <>Tableau de dépréciation : {Number(valeurVenaleTableau.ValeurVenale).toLocaleString('fr-FR')} F ({valeurVenaleTableau.Explication}, {valeurVenaleTableau.AgeMois} mois)</>}
                  {valeurVenaleTableau.ValeurVenale !== null && Number(valeurVenaleTableau.ValeurVenale) !== Number(valeurVenale) && (
                    <button type="button" className="btn btn-secondary" onClick={() => { setValeurVenale(valeurVenaleTableau.ValeurVenale); setValeurVenaleSaisie(false); }}
                      style={{ marginLeft: 6, padding: '0.1rem 0.45rem', fontSize: '0.7rem' }}>Appliquer</button>
                  )}
                </span>
              )}
            </div>

            <div className="form-group">
              <label className="form-label">Valeur Accessoire</label>
              <AmountInput value={valeurAccessoire} onChange={setValeurAccessoire} />
            </div>

            <div className="form-group">
              <label className="form-label">Immatriculation du véhicule</label>
              <input
                type="text"
                className="form-control"
                placeholder="Ex: 1234 AB 01"
                maxLength={20}
                value={immatriculation}
                onChange={(e) => setImmatriculation(e.target.value.toUpperCase())}
              />
            </div>
          </div>

          {/* Ligne 5 : Numero carte brune physique | Numéro chassis | Numéro moteur | 1ère mise en circulation */}
          <div className="responsive-form-row" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '1.25rem', marginBottom: '1.5rem' }}>
            <div className="form-group">
              <label className="form-label">Numéro carte brune physique</label>
              <input
                type="text"
                className="form-control"
                placeholder="Numéro carte brune physique"
                maxLength={50}
                value={numeroCarteBrune}
                onChange={(e) => setNumeroCarteBrune(e.target.value)}
              />
            </div>

            <div className="form-group">
              <label className="form-label">Numéro chassis</label>
              <input
                type="text"
                className="form-control"
                placeholder="Numéro du chassis"
                maxLength={50}
                value={numeroChassis}
                onChange={(e) => setNumeroChassis(e.target.value)}
              />
            </div>

            <div className="form-group">
              <label className="form-label">Numéro moteur</label>
              <input
                type="text"
                className="form-control"
                placeholder="Numéro du moteur"
                maxLength={50}
                value={numeroMoteur}
                onChange={(e) => setNumeroMoteur(e.target.value)}
              />
            </div>

            <div className="form-group">
              <label className="form-label">1ère mise en circulation</label>
              <input
                type="date"
                className="form-control"
                value={dateMec}
                onChange={(e) => { mecSaisieRef.current = true; setDateMec(e.target.value); }}
              />
            </div>
          </div>

          {/* Options de transport spécifiques OREOLE (conditionnelles selon Catégorie / Tarif CIMA) */}
          {showTransportOptions && (
            <div style={{ background: 'rgba(255, 255, 255, 0.02)', padding: '1rem 1.25rem', borderRadius: '8px', border: '1px solid var(--border-subtle)', marginBottom: '2rem' }}>
              <h4 style={{ fontSize: '0.85rem', fontWeight: 700, color: '#94a3b8', textTransform: 'uppercase', marginBottom: '0.75rem' }}>
                Options Spécifiques de Transport (Tarif CIMA Déclaré)
              </h4>
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '1rem' }}>
                <label style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', fontSize: '0.85rem', color: '#e2e8f0', cursor: 'pointer' }}>
                  <input
                    type="checkbox"
                    checked={carburantAutreMatiere}
                    onChange={(e) => setCarburantAutreMatiere(e.target.checked)}
                  />
                  {isNsiaCompany ? 'Matières inflammables, explosives ou hydrocarbures' : 'Carburant Autre Matière'}
                </label>

                {surprimesParPersonne && (
                  <>
                    <label style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', fontSize: '0.85rem', color: '#e2e8f0', cursor: 'pointer' }}>
                      <input
                        type="checkbox"
                        checked={transportEleves}
                        onChange={(e) => setTransportEleves(e.target.checked)}
                      />
                      Transport d'Élèves
                    </label>

                    <label style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', fontSize: '0.85rem', color: '#e2e8f0', cursor: 'pointer' }}>
                      <input
                        type="checkbox"
                        checked={transportEmployes}
                        onChange={(e) => setTransportEmployes(e.target.checked)}
                      />
                      Transport d'Employés
                    </label>

                    <label style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', fontSize: '0.85rem', color: '#e2e8f0', cursor: 'pointer' }}>
                      <input
                        type="checkbox"
                        checked={transportPassagerSupplementaire}
                        onChange={(e) => setTransportPassagerSupplementaire(e.target.checked)}
                      />
                      {isNsiaCompany ? 'Passagers supplémentaires hors cabine' : 'Passager Supplémentaire'}
                    </label>
                  </>
                )}
              </div>
            </div>
          )}

          {/* Tableau Flotte si Type Contrat === 'FLOTTE' */}
          {typeContrat === 'FLOTTE' && (
            <div style={{ marginBottom: '2rem', background: 'rgba(30, 41, 59, 0.4)', padding: '1.25rem', borderRadius: '8px', border: '1px solid var(--border-subtle)' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
                <h4 style={{ fontSize: '0.9rem', fontWeight: 800, color: '#38bdf8' }}>
                  LISTE DES VÉHICULES DU PARC FLOTTE ({flotteAssuree.length + flotteVehicules.length})
                </h4>
                {aLeDroit('imports.excel') && (
                  <button
                    type="button"
                    className="btn btn-secondary"
                    onClick={() => setImportFlotteOuvert(true)}
                    disabled={!compagnieId}
                    title="Importer la liste des véhicules depuis un fichier Excel (modèle « Liste des véhicules en Automobile »)"
                    style={{ fontSize: '0.85rem', padding: '0.45rem 0.9rem', display: 'flex', alignItems: 'center', gap: '0.4rem' }}
                  >
                    <FileSpreadsheet size={16} /> Importer un fichier Excel
                  </button>
                )}
              </div>

              <div style={{ overflowX: 'auto' }}>
                <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.85rem' }}>
                  <thead>
                    <tr style={{ background: 'rgba(15, 23, 42, 0.8)', color: '#94a3b8', textTransform: 'uppercase', fontSize: '0.75rem' }}>
                      <th style={{ padding: '0.6rem 0.8rem', textAlign: 'left' }}>Immatriculation</th>
                      <th style={{ padding: '0.6rem 0.8rem', textAlign: 'left' }}>Marque & Modèle</th>
                      <th style={{ padding: '0.6rem 0.8rem', textAlign: 'left' }}>Genre</th>
                      <th style={{ padding: '0.6rem 0.8rem', textAlign: 'left' }}>Offre</th>
                      <th style={{ padding: '0.6rem 0.8rem', textAlign: 'center' }}>Puissance, charge utile</th>
                      <th style={{ padding: '0.6rem 0.8rem', textAlign: 'right' }}>Valeur Vénale</th>
                      {datesParVehicule && <th style={{ padding: '0.6rem 0.8rem', textAlign: 'center' }}>Date d'incorporation</th>}
                      <th style={{ padding: '0.6rem 0.8rem', textAlign: 'center' }}>État</th>
                      <th style={{ padding: '0.6rem 0.8rem', textAlign: 'center' }}>Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {/* Incorporation : la flotte déjà assurée, puis le ou les véhicules incorporés par ce devis */}
                    {flotteAssuree.length > 0 && (
                      <tr>
                        <td colSpan={colonnesFlotte} style={{ padding: '0.45rem 0.8rem', fontSize: '0.72rem', fontWeight: 700, color: '#e2e8f0', textTransform: 'uppercase', background: 'rgba(15, 23, 42, 0.45)' }}>
                          Déjà assurés par la police ({flotteAssuree.length})
                        </td>
                      </tr>
                    )}
                    {flotteAssuree.map((veh) => (
                      <tr key={`assure-${veh.id}`} style={{ borderTop: '1px solid var(--border-subtle)' }}>
                        <td style={{ padding: '0.65rem 0.8rem', fontWeight: 700, color: '#94a3b8' }}>{veh.immatriculation}</td>
                        <td style={{ padding: '0.65rem 0.8rem', color: '#cbd5e1' }}>{[veh.marque, veh.modele].filter(Boolean).join(' ')}</td>
                        <td style={{ padding: '0.65rem 0.8rem', color: '#94a3b8' }}>{String(veh.type_vehicule || '').replace(/\s*\(.*$/, '')}</td>
                        <td style={{ padding: '0.65rem 0.8rem', color: '#94a3b8' }}>{String(veh.offre || veh.tarif || '').replace(/\s*\(.*$/, '')}</td>
                        <td style={{ padding: '0.65rem 0.8rem', textAlign: 'center', color: '#94a3b8' }}>{veh.puissance ? `${veh.puissance} CV` : '-'}</td>
                        <td style={{ padding: '0.65rem 0.8rem', textAlign: 'right', fontFamily: 'var(--font-mono)', color: '#cbd5e1' }}>
                          {Number(veh.valeur_venale || 0).toLocaleString('fr-FR')} F
                        </td>
                        {datesParVehicule && <td style={{ padding: '0.65rem 0.8rem', textAlign: 'center', color: 'var(--text-muted)' }}>-</td>}
                        <td style={{ padding: '0.65rem 0.8rem', textAlign: 'center' }}>
                          <StatusBadge label="Assuré" color="slate" />
                        </td>
                        <td style={{ padding: '0.65rem 0.8rem', textAlign: 'center', color: 'var(--text-muted)' }}>-</td>
                      </tr>
                    ))}
                    {flotteAssuree.length > 0 && (
                      <tr>
                        <td colSpan={colonnesFlotte} style={{ padding: '0.45rem 0.8rem', fontSize: '0.72rem', fontWeight: 700, color: '#38bdf8', textTransform: 'uppercase', background: 'rgba(15, 23, 42, 0.45)', borderTop: '1px solid var(--border-subtle)' }}>
                          Incorporé{flotteVehicules.length > 1 ? 's' : ''} par ce devis ({flotteVehicules.length})
                        </td>
                      </tr>
                    )}
                    {flotteVehicules.length === 0 && (
                      <tr>
                        <td colSpan={colonnesFlotte} style={{ padding: '1rem 0.8rem', textAlign: 'center', color: 'var(--text-muted)' }}>
                          {enIncorporation
                            ? 'Saisissez le véhicule à incorporer ci-dessus puis « Ajouter le véhicule courant à la flotte », ou importez-le d\'un fichier Excel.'
                            : <>Aucun véhicule : saisissez un véhicule ci-dessus puis « Ajouter le véhicule courant à la flotte »,
                              ou importez la liste des véhicules d'un fichier Excel.</>}
                        </td>
                      </tr>
                    )}
                    {flotteVehicules.map((veh, idx) => {
                      const etat = !veh.enregistre ? 'Nouveau' : vehiculeAEnvoyer(veh) ? 'Modifié' : 'Enregistré';
                      const garantiesARevoir = garantiesAReviser(editingFlotteIndex === idx ? { ...veh, ...instantaneVehicule() } : veh);
                      return (
                        <tr
                          key={veh.cle || idx}
                          style={{ borderTop: '1px solid var(--border-subtle)', background: editingFlotteIndex === idx ? 'rgba(245, 158, 11, 0.08)' : 'transparent' }}
                        >
                          <td style={{ padding: '0.65rem 0.8rem', fontWeight: 700, color: '#38bdf8' }}>
                            {veh.immatriculation}
                            {(() => {
                              const cleEnBase = veh.immatEnregistree ? cleImmatriculation(veh.immatEnregistree) : '';
                              const nombre = (cleEnBase ? piecesFlotteEnregistrees.filter((d) => d.Vehicule === cleEnBase).length : 0)
                                + (piecesFlotte[veh.cle]?.length || 0);
                              return nombre > 0 && (
                                <div>
                                  <button type="button" className="pieces-flotte-lien" title={`Consulter les pièces du véhicule ${veh.immatriculation}`}
                                    onClick={() => setPiecesVehiculeVues({ cle: veh.cle, immat: veh.immatriculation,
                                      cible: editIddevis && cleEnBase ? { devis: editIddevis, vehicule: cleEnBase } : null })}>
                                    <Paperclip size={11} aria-hidden="true" /> {nombre} pièce{nombre > 1 ? 's' : ''}
                                  </button>
                                </div>
                              );
                            })()}
                          </td>
                          <td style={{ padding: '0.65rem 0.8rem', color: '#fff' }}>{veh.marqueVehicule} {veh.modeleVehicule}</td>
                          <td style={{ padding: '0.65rem 0.8rem', color: '#cbd5e1' }}>{veh.genreVehicule}</td>
                          <td style={{ padding: '0.65rem 0.8rem', color: '#cbd5e1' }}>
                            {offresList.find((o) => Number(o.id) === Number(veh.idOffre))?.libelle || veh.offreSelectionnee || `Offre n° ${veh.idOffre}`}
                            {veh.importe && (
                              <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>
                                Importé (ligne {veh.importe.ligne})
                                {veh.importe.primeNetteFichier != null && ` - PN du fichier : ${Number(veh.importe.primeNetteFichier).toLocaleString('fr-FR')} F`}
                              </div>
                            )}
                            {garantiesPersonnalisees(veh) && (
                              <div style={{ marginTop: '0.25rem' }}>
                                <StatusBadge label={garantiesARevoir ? 'Garanties à revoir' : 'Garanties personnalisées'} color={garantiesARevoir ? 'amber' : 'blue'} />
                              </div>
                            )}
                          </td>
                          <td style={{ padding: '0.65rem 0.8rem', textAlign: 'center', color: '#cbd5e1' }}>{veh.puissanceFiscale} CV{Number(veh.chargeUtile) > 0 ? ` · ${Number(veh.chargeUtile).toLocaleString('fr-FR')} kg` : ''}</td>
                          <td style={{ padding: '0.65rem 0.8rem', textAlign: 'right', fontFamily: 'var(--font-mono)', color: '#fff' }}>
                            {Number(veh.valeurVenale || 0).toLocaleString('fr-FR')} F
                          </td>
                          {datesParVehicule && (
                            <td style={{ padding: '0.4rem 0.6rem', textAlign: 'center' }}>
                              <input
                                type="date"
                                className="form-control"
                                aria-label={`Date d'incorporation du véhicule ${veh.immatriculation}`}
                                value={veh.dateIncorporation || dateEffet}
                                min={incorporation?.DateEffetContrat || undefined}
                                max={effectiveDateExpiration || undefined}
                                onChange={(e) => changerDateIncorporation(idx, e.target.value)}
                                style={{ minWidth: 140, padding: '0.3rem 0.45rem', fontSize: '0.8rem' }}
                              />
                            </td>
                          )}
                          <td style={{ padding: '0.65rem 0.8rem', textAlign: 'center' }}>
                            <StatusBadge label={etat} color={etat === 'Enregistré' ? 'emerald' : etat === 'Modifié' ? 'amber' : 'blue'} />
                          </td>
                          <td style={{ padding: '0.65rem 0.8rem', textAlign: 'center' }}>
                            <div style={{ display: 'flex', gap: '0.35rem', justifyContent: 'center' }}>
                              <button
                                type="button"
                                onClick={() => ouvrirGarantiesVehicule(veh.cle)}
                                className="btn btn-secondary"
                                style={{ padding: '0.3rem 0.6rem', fontSize: '0.75rem', borderRadius: '4px' }}
                                title="Garanties de l'offre de ce véhicule"
                                aria-label={`Garanties de l'offre du véhicule ${veh.immatriculation}`}
                              >
                                <Shield size={13} />
                              </button>
                              <button
                                type="button"
                                onClick={() => handleModifierVehicule(idx)}
                                className="btn btn-secondary"
                                style={{ padding: '0.3rem 0.6rem', fontSize: '0.75rem', borderRadius: '4px' }}
                                title="Modifier ce véhicule (repris dans la saisie ci-dessus)"
                              >
                                <Edit3 size={13} />
                              </button>
                              <button
                                type="button"
                                onClick={() => handleRetirerVehicule(idx)}
                                className="btn btn-danger"
                                style={{ padding: '0.3rem 0.6rem', fontSize: '0.75rem', borderRadius: '4px' }}
                                title="Retirer ce véhicule de la flotte"
                              >
                                <Trash2 size={13} />
                              </button>
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
              {vehiculesRetires.length > 0 && (
                <p style={{ marginTop: '0.75rem', fontSize: '0.8rem', color: '#f59e0b' }}>
                  Supprimé{vehiculesRetires.length > 1 ? 's' : ''} du devis à l'enregistrement :{' '}
                  {vehiculesRetires.map((r) => r.immatriculation).join(', ')}
                </p>
              )}
            </div>
          )}

          {/* Boutons Précédent & Suivant */}
          <div style={{ display: 'flex', gap: '1rem', alignItems: 'center' }}>
            <button
              type="button"
              className="btn btn-link"
              onClick={() => setStep(1)}
              style={{ color: '#ef4444', fontWeight: 600, padding: 0 }}
            >
              ← Précédent
            </button>
            <button
              type="button"
              className="btn btn-primary"
              onClick={async () => {
                // Véhicule unique : RC selon la charge utile ou celle du tracteur ; utilitaire en catégorie de tourisme confirmé
                if (typeContrat !== 'FLOTTE') {
                  if (chargeUtileRequise && !(Number(chargeUtile) > 0)) { toastError(MESSAGE_CHARGE_UTILE); return; }
                  if (tracteurSansUsage) { toastError(MESSAGE_TRACTEUR); return; }
                  if (!(await confirmerCategorieUtilitaire())) { setStep(1); return; }
                }
                setStep(3);
              }}
              style={{ padding: '0.65rem 1.75rem', fontWeight: 700, borderRadius: '8px', background: '#2563eb' }}
            >
              Suivant →
            </button>
          </div>
        </div>
      )}

      {/* =========================================================================
          ÉCRAN 3 (FLOTTE) : PRIMES VÉHICULE PAR VÉHICULE
          Chaque véhicule est tarifé par la base à l'enregistrement puis le devis est totalisé
          (sp_finalisation_devis). Les garanties d'un véhicule se personnalisent dans « Garanties
          de l'offre » (garanties retirées, ajoutées, primes imposées), appliquées à ce seul véhicule.
          ========================================================================= */}
      {step === 3 && typeContrat === 'FLOTTE' && (() => {
        const vehiculesRecap = flotteEffective();
        const lignesRecap = vehiculesRecap.map((v) => ({ v, primes: primesVehicule(v) }));
        const flotteInchangee = Boolean(editIddevis) && !finalisationFlotteEnAttente && vehiculesRetires.length === 0
          && vehiculesRecap.every((v) => !vehiculeAEnvoyer(v) && !garantiesPersonnalisees(v));
        const somme = (champ) => (lignesRecap.every((l) => l.primes)
          ? lignesRecap.reduce((s, l) => s + (Number(l.primes[champ]) || 0), 0)
          : null);
        const montant = (valeur) => (valeur === null || valeur === undefined ? '…' : `${Math.round(valeur).toLocaleString('fr-FR')} F`);
        return (
          <div className="glass-panel" style={{ padding: '2rem', borderRadius: '12px' }}>
            <PanneauCotationFlotteNsia nsia={flotteNsia} onChoisirClient={() => setStep(ETAPE_CLIENT)} />
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '1rem', marginBottom: '0.75rem' }}>
              <h3 style={{ color: '#3b82f6', fontWeight: 800, textTransform: 'uppercase', letterSpacing: '0.05em', fontSize: '1.05rem' }}>
                PRIMES DE LA FLOTTE ({vehiculesRecap.length} VÉHICULE{vehiculesRecap.length > 1 ? 'S' : ''})
              </h3>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => estimerFlotte(true)}
                disabled={estimationFlotteEnCours}
                style={{ padding: '0.55rem 1.1rem', fontWeight: 700, borderRadius: '8px', display: 'flex', alignItems: 'center', gap: '0.4rem' }}
              >
                <RotateCcw size={16} className={estimationFlotteEnCours ? 'spin' : ''} />
                {estimationFlotteEnCours ? 'Estimation en cours...' : 'Recalculer les estimations'}
              </button>
            </div>
            <p style={{ color: 'var(--text-secondary)', fontSize: '0.85rem', marginBottom: '1.25rem', maxWidth: '900px' }}>
              Chaque véhicule est tarifé par la base à l'enregistrement, puis le devis est totalisé.
              Le bouton « Garanties » d'un véhicule montre les garanties de son offre et permet d'en retirer,
              d'en ajouter ou d'imposer leurs primes. L'accessoire et la prime TTC définitifs sont calculés
              à l'enregistrement.
            </p>

            <div style={{ overflowX: 'auto', marginBottom: '1.5rem', border: '1px solid var(--border-subtle)', borderRadius: '8px' }}>
              <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.85rem' }}>
                <thead>
                  <tr style={{ background: 'rgba(30, 41, 59, 0.9)', color: '#94a3b8', textTransform: 'uppercase', fontSize: '0.75rem', letterSpacing: '0.05em' }}>
                    <th style={{ padding: '0.75rem 1rem', textAlign: 'left' }}>Véhicule</th>
                    <th style={{ padding: '0.75rem 1rem', textAlign: 'left' }}>Offre</th>
                    <th style={{ padding: '0.75rem 1rem', textAlign: 'center' }}>Primes</th>
                    <th style={{ padding: '0.75rem 1rem', textAlign: 'right' }}>Prime annuelle</th>
                    <th style={{ padding: '0.75rem 1rem', textAlign: 'right' }}>Prime nette</th>
                    <th style={{ padding: '0.75rem 1rem', textAlign: 'right' }}>Taxes</th>
                    <th style={{ padding: '0.75rem 1rem', textAlign: 'right' }}>FGA</th>
                    <th style={{ padding: '0.75rem 1rem', textAlign: 'center' }}>Garanties</th>
                  </tr>
                </thead>
                <tbody>
                  {lignesRecap.length === 0 && (
                    <tr>
                      <td colSpan={8} style={{ padding: '1.25rem 1rem', textAlign: 'center', color: 'var(--text-muted)' }}>
                        Aucun véhicule dans la flotte : ajoutez-les à l'écran Véhicule.
                      </td>
                    </tr>
                  )}
                  {lignesRecap.map(({ v, primes }) => (
                    <tr key={v.cle} style={{ borderTop: '1px solid var(--border-subtle)' }}>
                      <td style={{ padding: '0.75rem 1rem', fontWeight: 700, color: '#38bdf8' }}>
                        {v.immatriculation}
                        <div style={{ fontSize: '0.75rem', fontWeight: 400, color: 'var(--text-muted)' }}>{v.marqueVehicule} {v.modeleVehicule}</div>
                      </td>
                      <td style={{ padding: '0.75rem 1rem', color: '#cbd5e1' }}>
                        {offresList.find((o) => Number(o.id) === Number(v.idOffre))?.libelle || `Offre n° ${v.idOffre}`}
                        {(() => {
                          // Garanties non admises pour l'âge du véhicule : non accordées d'office, ou cochées par l'utilisateur
                          const motif = nonAdmisePour(v);
                          const concernees = garantiesConnuesFlotte(v).filter((g) => !estGarantieRc(g) && motif(g.id_garantie));
                          if (!concernees.length) return null;
                          const age = ageVehiculeAns(v.dateMec, dateEffet);
                          const duree = `${age} an${age > 1 ? 's' : ''}`;
                          const retirees = concernees.filter((g) => !g.acquise);
                          const accordees = concernees.filter((g) => g.acquise);
                          const accord = (liste) => (liste.length > 1 ? 'es' : 'e');
                          return (
                            <div style={{ fontSize: '0.72rem' }}>
                              {retirees.length > 0 && (
                                <div style={{ color: 'var(--text-muted)' }}>
                                  {retirees.map((g) => g.nom).join(', ')} non accordé{accord(retirees)} d'office (véhicule de {duree})
                                </div>
                              )}
                              {accordees.length > 0 && (
                                <div style={{ color: '#f59e0b' }}>
                                  {accordees.map((g) => g.nom).join(', ')} accordé{accord(accordees)} malgré l'âge du véhicule ({duree})
                                </div>
                              )}
                            </div>
                          );
                        })()}
                      </td>
                      <td style={{ padding: '0.75rem 1rem', textAlign: 'center' }}>
                        {garantiesAReviser(v) ? <StatusBadge label="Garanties à revoir" color="amber" />
                          : garantiesPersonnalisees(v) ? <StatusBadge label="Personnalisées" color="blue" />
                          : !vehiculeAEnvoyer(v) ? <StatusBadge label="Enregistrées" color="emerald" />
                          : estimationVehicule(v)?.erreur ? (
                            <>
                              <StatusBadge label="Estimation impossible" color="rose" />
                              <div style={{ fontSize: '0.75rem', color: '#f43f5e', marginTop: '0.3rem' }}>{estimationVehicule(v).erreur}</div>
                            </>
                          )
                            : estimationVehicule(v)?.sansGarantie ? <StatusBadge label="Offre sans garantie" color="rose" />
                              : <StatusBadge label="Estimées" color="amber" />}
                      </td>
                      <td style={{ padding: '0.75rem 1rem', textAlign: 'right', fontFamily: 'var(--font-mono)' }}>{montant(primes?.pa)}</td>
                      <td style={{ padding: '0.75rem 1rem', textAlign: 'right', fontFamily: 'var(--font-mono)', fontWeight: 700, color: '#60a5fa' }}>
                        {/* Prime nette de toutes les garanties du véhicule, CEDEAO comprise */}
                        {montant(primes?.pn == null ? null : primes.pn + (Number(primes.cedeao) || 0))}
                      </td>
                      <td style={{ padding: '0.75rem 1rem', textAlign: 'right', fontFamily: 'var(--font-mono)' }}>{montant(primes?.taxe)}</td>
                      <td style={{ padding: '0.75rem 1rem', textAlign: 'right', fontFamily: 'var(--font-mono)' }}>{montant(primes?.fga)}</td>
                      <td style={{ padding: '0.75rem 1rem', textAlign: 'center' }}>
                        <button
                          type="button"
                          className="btn btn-secondary"
                          onClick={() => ouvrirGarantiesVehicule(v.cle)}
                          title="Garanties de l'offre de ce véhicule : retirer, ajouter, imposer les primes"
                          aria-label={`Garanties de l'offre du véhicule ${v.immatriculation}`}
                          style={{ padding: '0.3rem 0.6rem', fontSize: '0.75rem', borderRadius: '4px', display: 'inline-flex', alignItems: 'center', gap: '0.3rem' }}
                        >
                          <Shield size={13} /> Garanties
                        </button>
                      </td>
                    </tr>
                  ))}
                  {lignesRecap.length > 0 && (
                    <tr style={{ borderTop: '2px solid var(--border-subtle)', fontWeight: 800 }}>
                      <td colSpan={3} style={{ padding: '0.75rem 1rem', color: '#fff' }}>TOTAL VÉHICULES</td>
                      <td style={{ padding: '0.75rem 1rem', textAlign: 'right', fontFamily: 'var(--font-mono)' }}>{montant(somme('pa'))}</td>
                      <td style={{ padding: '0.75rem 1rem', textAlign: 'right', fontFamily: 'var(--font-mono)', color: '#60a5fa' }}>{montant(somme('pn'))}</td>
                      <td style={{ padding: '0.75rem 1rem', textAlign: 'right', fontFamily: 'var(--font-mono)' }}>{montant(somme('taxe'))}</td>
                      <td style={{ padding: '0.75rem 1rem', textAlign: 'right', fontFamily: 'var(--font-mono)' }}>{montant(somme('fga'))}</td>
                      <td style={{ padding: '0.75rem 1rem', textAlign: 'right', fontFamily: 'var(--font-mono)' }}>{montant(somme('cedeao'))}</td>
                      <td />
                    </tr>
                  )}
                </tbody>
              </table>
            </div>

            {flotteInchangee && totauxEnregistres && (
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: '1rem', marginBottom: '1.5rem' }}>
                {[
                  ['Prime nette', totauxEnregistres.pn],
                  ['Taxes', totauxEnregistres.taxe],
                  ['FGA', totauxEnregistres.fga],
                  ['Accessoire', totauxEnregistres.accessoire],
                  ['CEDEAO', totauxEnregistres.cedeao],
                  ['Prime TTC', totauxEnregistres.ttc],
                ].map(([libelle, valeur]) => (
                  <div key={libelle} style={{ background: 'rgba(30, 41, 59, 0.5)', padding: '1rem', borderRadius: '10px', border: '1px solid var(--border-subtle)' }}>
                    <div style={{ color: '#94a3b8', fontSize: '0.72rem', fontWeight: 700, textTransform: 'uppercase' }}>{libelle} (enregistré)</div>
                    <div style={{ fontSize: '1.3rem', fontWeight: 800, color: libelle === 'Prime TTC' ? '#38bdf8' : '#fff', fontFamily: 'var(--font-mono)', marginTop: '0.35rem' }}>
                      {Math.round(valeur || 0).toLocaleString('fr-FR')} FCFA
                    </div>
                  </div>
                ))}
              </div>
            )}

            <div style={{ display: 'flex', gap: '1rem', alignItems: 'center' }}>
              <button type="button" className="btn btn-link" onClick={() => setStep(2)} style={{ color: '#ef4444', fontWeight: 600, padding: 0 }}>
                ← Précédent
              </button>
              <button
                type="button"
                className="btn btn-primary"
                onClick={handleFinalSubmit}
                style={{ padding: '0.75rem 2.5rem', fontWeight: 800, borderRadius: '8px', background: '#2563eb', boxShadow: '0 4px 14px rgba(37, 99, 235, 0.4)', display: 'flex', alignItems: 'center', gap: '0.5rem' }}
              >
                <CheckCircle2 size={18} />
                Enregistrer le Devis
              </button>
            </div>
          </div>
        );
      })()}

      {/* =========================================================================
          ÉCRAN 3 : OFFRE, GARANTIES & DÉCOMPTE (AVEC IMPOSITION DE PRIME COMPLÈTE)
          ========================================================================= */}
      {step === 3 && typeContrat !== 'FLOTTE' && (
        <div className="glass-panel" style={{ padding: '2rem', borderRadius: '12px' }}>
          {/* Barre d'outils Offre : Bouton Imposer la prime + Bouton Ajouter Garantie + Bouton Recalcul CIMA */}
          <div style={{ marginBottom: '1.5rem', display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: '1rem' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem', flexWrap: 'wrap' }}>
              <button
                type="button"
                className="btn btn-primary"
                disabled={nsiaApplique}
                title={nsiaApplique ? 'Prix NSIA appliqué' : undefined}
                onClick={() => {
                  if (isEditingPrimes) {
                    setIsEditingPrimes(false);
                    setPrimesImposees(true);
                    success('Primes imposées enregistrées : elles seront reprises à l\'enregistrement du devis.');
                    return;
                  }
                  // Nouvelle imposition : les tuiles partent des totaux calculés et les suivent
                  // en temps réel ; une imposition déjà enregistrée garde ses montants saisis.
                  if (!primesImposees) setEditedExtras(TUILES_NON_IMPOSEES);
                  setIsEditingPrimes(true);
                }}
                style={{
                  background: isEditingPrimes ? '#059669' : '#2563eb',
                  padding: '0.65rem 1.5rem',
                  fontWeight: 700,
                  borderRadius: '8px',
                  display: 'flex',
                  alignItems: 'center',
                  gap: '0.4rem',
                }}
              >
                {isEditingPrimes ? <Save size={16} /> : <Edit3 size={16} />}
                {isEditingPrimes ? 'Enregistrer' : 'Imposer la prime'}
              </button>

              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => {
                  // Saisie vide : des primes calculées pour un véhicule modifié depuis ne doivent pas resservir
                  setSelectedSousGarantieId('');
                  setNewGarantieForm(FORMULAIRE_GARANTIE_VIDE);
                  setCalculGarantieAjoutee(null);
                  setIsAddGarantieModalOpen(true);
                }}
                style={{
                  padding: '0.65rem 1.25rem',
                  fontWeight: 700,
                  borderRadius: '8px',
                  display: 'flex',
                  alignItems: 'center',
                  gap: '0.4rem',
                }}
              >
                <Plus size={16} /> Ajouter une garantie
              </button>

              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => handleRecalculateApi(false)}
                disabled={loadingCalculation}
                style={{
                  padding: '0.65rem 1.25rem',
                  fontWeight: 700,
                  borderRadius: '8px',
                  display: 'flex',
                  alignItems: 'center',
                  gap: '0.4rem',
                }}
                title="Recalculer les garanties via l'API CIMA"
              >
                <RotateCcw size={16} className={loadingCalculation ? 'spin' : ''} />
                {loadingCalculation ? 'Calcul en cours...' : 'Recalculer CIMA'}
              </button>
            </div>

            {isEditingPrimes && (
              <span className="badge badge-emerald" style={{ padding: '0.4rem 0.8rem', fontSize: '0.8rem', fontWeight: 700 }}>
                Édition libre des primes et garanties
              </span>
            )}
            {!isEditingPrimes && primesImposees && (
              <span className="badge badge-emerald" style={{ padding: '0.4rem 0.8rem', fontSize: '0.8rem', fontWeight: 700 }}>
                Primes imposées (« Recalculer CIMA » pour revenir au barème)
              </span>
            )}
          </div>

          {nsia.actif && <div style={{ marginBottom: '1.25rem' }}><PanneauCotationNsia nsia={nsia} onChoisirClient={() => setStep(ETAPE_CLIENT)} /></div>}

          {/* Tarif à lecture directe de la compagnie (grille réglée dans l'admin) */}
          {tarifDirect && (
            <div className="page-transition" role="status" style={{
              display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '0.75rem', flexWrap: 'wrap',
              padding: '0.75rem 1rem', marginBottom: '1.25rem', borderRadius: '10px', fontSize: '0.86rem',
              border: `1px solid ${tarifDirectActif ? 'rgba(16, 185, 129, 0.45)' : 'rgba(245, 158, 11, 0.45)'}`,
              background: tarifDirectActif ? 'rgba(16, 185, 129, 0.08)' : 'rgba(245, 158, 11, 0.08)',
            }}>
              <div style={{ display: 'flex', alignItems: 'flex-start', gap: '0.55rem' }}>
                {tarifDirectActif ? <CheckCircle2 size={18} color="#059669" style={{ flexShrink: 0, marginTop: 1 }} /> : <AlertCircle size={18} color="#d97706" style={{ flexShrink: 0, marginTop: 1 }} />}
                <div>
                  <div style={{ fontWeight: 700 }}>{tarifDirect.Message}</div>
                  <div style={{ color: 'var(--text-muted)', marginTop: '0.15rem' }}>
                    {tarifDirectActif
                      ? `Appliqué : prime nette ${Math.round(tarifDirect.PrimeNette).toLocaleString('fr-FR')} F, accessoires ${Math.round(tarifDirect.Accessoire).toLocaleString('fr-FR')} F, taxes ${Math.round(tarifDirect.Taxe).toLocaleString('fr-FR')} F, FGA ${Math.round(tarifDirect.Fga).toLocaleString('fr-FR')} F, CEDEAO ${Math.round(tarifDirect.Cedeao).toLocaleString('fr-FR')} F, TTC ${Math.round(tarifDirect.PrimeTtc).toLocaleString('fr-FR')} F.`
                      : choixTarifDirect.idLigne === tarifDirect.IdLigne && choixTarifDirect.suspendu
                        ? 'Suspendu : les garanties ont été modifiées, le devis est calculé au barème.'
                        : `Non appliqué : le devis est calculé au barème${tarifDirectParDefaut ? '' : ' (devis rouvert : montants enregistrés conservés)'}.`}
                  </div>
                </div>
              </div>
              <button type="button" className="btn btn-secondary" onClick={() => choisirTarifDirect(!tarifDirectActif)}
                style={{ padding: '0.45rem 0.9rem', fontWeight: 700, borderRadius: '8px', whiteSpace: 'nowrap' }}>
                {tarifDirectActif ? 'Calculer au barème' : 'Appliquer le tarif'}
              </button>
            </div>
          )}

          <h3 style={{ color: '#3b82f6', fontWeight: 800, textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: '0.75rem', fontSize: '1.05rem' }}>
            OFFRE D'ASSURANCE
          </h3>

          {/* Sélection de l'offre */}
          <div style={{ maxWidth: '640px', marginBottom: '1.75rem' }}>
            {categorieSelectionnee?.code === '204' && idOffrePool > 0 && (
            <div style={{ display: 'flex', gap: '1rem', flexWrap: 'wrap', alignItems: 'center', marginBottom: '0.5rem', fontSize: '0.86rem' }}>
            <span style={{ fontWeight: 700 }}>Transport public de voyageurs :</span>
            <label style={{ display: 'flex', gap: '0.35rem', alignItems: 'center', cursor: 'pointer' }}>
              <input type="radio" name="tarif-tpv" checked={Number(offreId) === idOffrePool} onChange={() => choisirOffre(idOffrePool)} />
              Pool TPV (tarif du Pool, RC + Recours dus au Pool)
            </label>
            <label style={{ display: 'flex', gap: '0.35rem', alignItems: 'center', cursor: 'pointer' }}>
              <input type="radio" name="tarif-tpv" checked={Number(offreId) !== idOffrePool}
                onChange={() => { const autre = offresProposees.find((o) => Number(o.id) !== idOffrePool); if (autre) choisirOffre(autre.id); }} />
              Assureur (primes de la compagnie, à imposer)
            </label>
            </div>
            )}
            <select
              className="form-control"
              value={Number(offreId) || ''}
              onChange={(e) => choisirOffre(e.target.value)}
              style={{ fontWeight: 700, fontSize: '0.9rem' }}
            >
              {offresProposees.map((o) => (
                <option key={o.id} value={o.id}>
                  {libelleOptionOffre(o)}
                </option>
              ))}
            </select>
            {refusOffre && (
              <p role="alert" className="da-refus">{refusOffre}</p>
            )}
            {listeOffresCategorie && listeOffresCategorie.length === 0 && (
              <p style={{ color: '#f59e0b', fontSize: '0.8rem', marginTop: '0.4rem' }}>
                ⚠ Aucune offre active pour la catégorie « {categorieContrat} ».
              </p>
            )}
            {offreId && !offreParametree(offreId) && (
              <p style={{ color: '#f59e0b', fontSize: '0.8rem', marginTop: '0.4rem' }}>
                ⚠ Cette offre n'a aucune garantie paramétrée pour {compagnie || 'cette compagnie'} (table Offres &amp; Garanties à compléter par un administrateur).
              </p>
            )}
            {categorieSelectionnee && grilleOffre && grilleOffre.id !== categorieSelectionnee.id && (
              <p style={{ color: '#94a3b8', fontSize: '0.8rem', marginTop: '0.4rem' }}>
                Offre paramétrée sur la grille « {grilleOffre.libelle} » : les primes sont calculées
                avec la catégorie choisie « {categorieSelectionnee.libelle} ».
              </p>
            )}
          </div>

          {Number(offreId) === idOffrePool && idOffrePool > 0 && (
            <div style={{ marginBottom: '0.75rem', padding: '0.6rem 0.9rem', borderRadius: 8, border: '1px solid rgba(59,130,246,0.3)', background: 'rgba(59,130,246,0.07)', fontSize: '0.84rem' }}>
              Pool TPV : RC et Recours au tarif du Pool (selon les places et la durée), accessoire du Pool. Part due au Pool :{' '}
              <strong>{Math.round(garanties.filter((g) => g.acquise && [1, 4].includes(Number(g.id_garantie))).reduce((s, g) => s + (Number(g.primeNette) || 0), 0)).toLocaleString('fr-FR')} F</strong> (RC + Recours, hors taxes).
            </div>
          )}

          {/* Tableau des Garanties : GARANTIE | ACQUISE | CAPITAL | FRANCHISE | FORMULE | PLACE | PRIME ANNUELLE | PRIME NETTE | ACTIONS */}
          <div style={{ overflowX: 'auto', marginBottom: '2rem', border: '1px solid var(--border-subtle)', borderRadius: '8px' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.85rem' }}>
              <thead>
                <tr style={{ background: 'rgba(30, 41, 59, 0.9)', color: '#94a3b8', textTransform: 'uppercase', fontSize: '0.75rem', letterSpacing: '0.05em' }}>
                  <th style={{ padding: '0.75rem 1rem', textAlign: 'left' }}>GARANTIE</th>
                  <th style={{ padding: '0.75rem 0.5rem', textAlign: 'center' }}>ACQUISE</th>
                  <th style={{ padding: '0.75rem 1rem', textAlign: 'left' }}>CAPITAL</th>
                  <th style={{ padding: '0.75rem 1rem', textAlign: 'left' }}>FRANCHISE</th>
                  <th style={{ padding: '0.75rem 1rem', textAlign: 'right' }}>PRIME ANNUELLE</th>
                  <th style={{ padding: '0.75rem 1rem', textAlign: 'right' }}>PRIME NETTE</th>
                  {isEditingPrimes && <th style={{ padding: '0.75rem 0.5rem', textAlign: 'center' }}>ACTIONS</th>}
                </tr>
              </thead>
              <tbody>
                {garanties.length === 0 && (
                  <tr>
                    <td colSpan={isEditingPrimes ? 7 : 6} style={{ padding: '1.25rem 1rem', textAlign: 'center', color: 'var(--text-muted)' }}>
                      {refusOffre ? 'Aucune prime calculée.' : 'Aucune garantie configurée pour cette offre avec cette compagnie. Paramétrez-la dans « Offres & Garanties ».'}
                    </td>
                  </tr>
                )}
                {garanties.map((g, idx) => {
                  // Règles entre garanties : obligatoire (aussi pour un devis rouvert), bloquée, offerte
                  const obligatoire = estGarantieRc(g) || g.obligatoire || reglesGarantiesEcran.some((r) => r.Type === 'OBLIGATOIRE' && Number(r.IdSousGarantie) === Number(g.id_garantie));
                  const verrouillee = obligatoire || (g.bloquee && !g.acquise);
                  return (
                  <tr key={g.code || idx} style={{ borderTop: '1px solid var(--border-subtle)', background: idx % 2 === 0 ? 'rgba(255,255,255,0.01)' : 'transparent' }}>
                    <td style={{ padding: '0.85rem 1rem', fontWeight: 600, color: '#fff' }}>
                      {g.nom}
                      {g.is_new_garantie && (
                        <span className="badge badge-blue" style={{ marginLeft: '0.5rem', fontSize: '0.65rem' }}>
                          Ajoutée
                        </span>
                      )}
                      {/* Garantie non admise pour l'âge du véhicule : non cochée d'office, l'utilisateur peut l'accorder */}
                      {!estGarantieRc(g) && nonAdmisePour(instantaneVehicule())(g.id_garantie) && (
                        <div style={{ fontSize: '0.72rem', fontWeight: 500, color: g.acquise ? '#f59e0b' : 'var(--text-muted)' }}>
                          {nonAdmisePour(instantaneVehicule())(g.id_garantie)} : {g.acquise ? 'accordée quand même' : 'non cochée d\'office'}
                        </div>
                      )}
                      {g.motifRegle && (
                        <div style={{ fontSize: '0.72rem', fontWeight: 500, color: g.offerte ? '#10b981' : (g.bloquee || !g.acquise ? '#f59e0b' : '#93c5fd') }}>
                          {g.offerte && <span className="badge badge-emerald" style={{ fontSize: '0.62rem', marginRight: '0.35rem' }}>Offerte</span>}
                          {g.motifRegle}
                        </div>
                      )}
                      {obligatoire && !estGarantieRc(g) && !g.motifRegle && (
                        <div style={{ fontSize: '0.72rem', fontWeight: 500, color: 'var(--text-muted)' }}>Garantie obligatoire</div>
                      )}
                    </td>

                    <td style={{ padding: '0.85rem 0.5rem', textAlign: 'center' }}>
                      <input
                        type="checkbox"
                        checked={g.acquise}
                        disabled={verrouillee}
                        title={verrouillee ? (g.motifRegle || 'Garantie obligatoire') : undefined}
                        onChange={() => handleToggleGarantie(idx)}
                        style={{ width: '16px', height: '16px', cursor: verrouillee ? 'not-allowed' : 'pointer' }}
                      />
                    </td>

                    <td style={{ padding: '0.85rem 1rem', color: '#cbd5e1' }}>
                      {isEditingPrimes && !aDesSommes(g) ? (
                        <input
                          type="text"
                          className="form-control"
                          style={{ padding: '0.3rem 0.5rem', fontSize: '0.8rem', width: '130px' }}
                          value={g.capital}
                          onChange={(e) => handleUpdateGarantieField(idx, 'capital', e.target.value)}
                        />
                      ) : (
                        texteSommesGarantie(g) || g.capital
                      )}
                    </td>

                    <td style={{ padding: '0.85rem 1rem', color: '#cbd5e1' }}>
                      {isEditingPrimes ? (
                        <input
                          type="text"
                          className="form-control"
                          style={{ padding: '0.3rem 0.5rem', fontSize: '0.8rem', width: '130px' }}
                          value={g.franchise}
                          onChange={(e) => handleUpdateGarantieField(idx, 'franchise', e.target.value)}
                        />
                      ) : (
                        g.franchise
                      )}
                    </td>


                    <td style={{ padding: '0.85rem 1rem', textAlign: 'right', fontFamily: 'var(--font-mono)', color: '#fff' }}>
                      {isEditingPrimes ? (
                        <input
                          type="number"
                          className="form-control"
                          style={{ padding: '0.3rem 0.5rem', fontSize: '0.8rem', width: '110px', textAlign: 'right' }}
                          value={g.primeAnnuelle}
                          onChange={(e) => handleUpdateGarantieField(idx, 'primeAnnuelle', Number(e.target.value) || 0)}
                        />
                      ) : (
                        `${(g.acquise ? Number(g.primeAnnuelle) : 0).toLocaleString('fr-FR')} F`
                      )}
                    </td>

                    <td style={{ padding: '0.85rem 1rem', textAlign: 'right', fontFamily: 'var(--font-mono)', fontWeight: 700, color: '#60a5fa' }}>
                      {isEditingPrimes ? (
                        <input
                          type="number"
                          className="form-control"
                          style={{ padding: '0.3rem 0.5rem', fontSize: '0.8rem', width: '110px', textAlign: 'right', color: '#60a5fa', fontWeight: 700 }}
                          value={g.primeNette}
                          onChange={(e) => handleUpdateGarantieField(idx, 'primeNette', Number(e.target.value) || 0)}
                        />
                      ) : (
                        `${(g.acquise ? Number(g.primeNette) : 0).toLocaleString('fr-FR')} F`
                      )}
                    </td>

                    {isEditingPrimes && (
                      <td style={{ padding: '0.85rem 0.5rem', textAlign: 'center' }}>
                        {g.code !== 'RC' && !obligatoire && (
                          <button
                            type="button"
                            onClick={() => handleDeleteGarantie(idx)}
                            className="btn btn-danger"
                            style={{ padding: '0.3rem 0.5rem', borderRadius: '4px' }}
                            title="Supprimer cette garantie"
                          >
                            <Trash2 size={13} />
                          </button>
                        )}
                      </td>
                    )}
                  </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          {/* Les Tuiles financières (Taxe, FGA, Accessoire, Prime Annuelle, Prime Nette, Prime TTC) */}
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(240px, 1fr))', gap: '1.25rem', marginBottom: '2rem' }}>
            {/* Tuile 1 : TAXE D'ENREGISTREMENT */}
            <div style={{ background: 'rgba(30, 41, 59, 0.5)', padding: '1.25rem', borderRadius: '12px', border: '1px solid var(--border-subtle)' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', color: '#94a3b8', fontSize: '0.75rem', fontWeight: 700, textTransform: 'uppercase' }}>
                <FileText size={15} color="#60a5fa" />
                TAXE D'ENREGISTREMENT ({tauxTaxe.toLocaleString('fr-FR')} %)
              </div>
              {/* Jamais saisie : (prime nette hors CEDEAO + accessoire) × taux, recalculée à chaque modification */}
              <div style={{ fontSize: '1.65rem', fontWeight: 800, color: '#fff', marginTop: '0.5rem', fontFamily: 'var(--font-mono)' }}>
                {calculFinancier.taxeEnregistrement.toLocaleString('fr-FR')} FCFA
              </div>
            </div>

            {/* Tuile 2 : FGA */}
            <div style={{ background: 'rgba(30, 41, 59, 0.5)', padding: '1.25rem', borderRadius: '12px', border: '1px solid var(--border-subtle)' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', color: '#94a3b8', fontSize: '0.75rem', fontWeight: 700, textTransform: 'uppercase' }}>
                <Shield size={15} color="#fbbf24" />
                FGA (FONDS DE GARANTIE)
              </div>
              {isEditingPrimes ? (
                <input
                  type="number"
                  className="form-control"
                  style={{ marginTop: '0.5rem', fontWeight: 800, fontSize: '1.25rem' }}
                  value={valeurTuile('fga', calculFinancier.fga)}
                  onChange={(e) => handleTuileChange('fga', e.target.value)}
                />
              ) : (
                <div style={{ fontSize: '1.65rem', fontWeight: 800, color: '#fff', marginTop: '0.5rem', fontFamily: 'var(--font-mono)' }}>
                  {calculFinancier.fga.toLocaleString('fr-FR')} FCFA
                </div>
              )}
            </div>

            {/* Tuile 3 : ACCESSOIRE */}
            <div style={{ background: 'rgba(30, 41, 59, 0.5)', padding: '1.25rem', borderRadius: '12px', border: '1px solid var(--border-subtle)' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', color: '#94a3b8', fontSize: '0.75rem', fontWeight: 700, textTransform: 'uppercase' }}>
                <Layers size={15} color="#34d399" />
                ACCESSOIRE
                <DetailAccessoire retenu={calculFinancier.accessoire}
                  detail={typeContrat === 'FLOTTE' ? null : tarifDirectActif ? tarifDirect.DetailAccessoire : accessoireGaranties?.detail} />
              </div>
              {isEditingPrimes ? (
                <input
                  type="number"
                  className="form-control"
                  style={{ marginTop: '0.5rem', fontWeight: 800, fontSize: '1.25rem' }}
                  value={valeurTuile('accessoire', calculFinancier.accessoire)}
                  onChange={(e) => handleTuileChange('accessoire', e.target.value)}
                />
              ) : (
                <div style={{ fontSize: '1.65rem', fontWeight: 800, color: '#fff', marginTop: '0.5rem', fontFamily: 'var(--font-mono)' }}>
                  {calculFinancier.accessoire.toLocaleString('fr-FR')} FCFA
                </div>
              )}
            </div>

            {/* Tuile 4 : TOTAL PRIME ANNUELLE */}
            <div style={{ background: 'rgba(30, 41, 59, 0.5)', padding: '1.25rem', borderRadius: '12px', border: '1px solid var(--border-subtle)' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', color: '#94a3b8', fontSize: '0.75rem', fontWeight: 700, textTransform: 'uppercase' }}>
                <Clock size={15} color="#a78bfa" />
                TOTAL PRIME ANNUELLE
              </div>
              {isEditingPrimes ? (
                <input
                  type="number"
                  className="form-control"
                  style={{ marginTop: '0.5rem', fontWeight: 800, fontSize: '1.25rem' }}
                  value={valeurTuile('pa', calculFinancier.primeAnnuelle)}
                  onChange={(e) => handleTuileChange('pa', e.target.value)}
                />
              ) : (
                <div style={{ fontSize: '1.65rem', fontWeight: 800, color: '#fff', marginTop: '0.5rem', fontFamily: 'var(--font-mono)' }}>
                  {calculFinancier.primeAnnuelle.toLocaleString('fr-FR')} FCFA
                </div>
              )}
            </div>

            {/* Tuile 5 : TOTAL PRIME NETTE - toutes les garanties de la liste, CEDEAO comprise
                (elle n'a plus de tuile à part : prime nette + taxe + FGA + accessoire = TTC) */}
            <div style={{ background: 'rgba(30, 41, 59, 0.5)', padding: '1.25rem', borderRadius: '12px', border: '1px solid var(--border-subtle)' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', color: '#94a3b8', fontSize: '0.75rem', fontWeight: 700, textTransform: 'uppercase' }}>
                <Plus size={15} color="#38bdf8" />
                TOTAL PRIME NETTE
              </div>
              {isEditingPrimes ? (
                <input
                  type="number"
                  className="form-control"
                  style={{ marginTop: '0.5rem', fontWeight: 800, fontSize: '1.25rem', color: '#60a5fa' }}
                  value={editedExtras.pn != null && editedExtras.pn !== ''
                    ? String(Number(editedExtras.pn) + calculFinancier.cedeao)
                    : String(calculFinancier.primeNetteGaranties)}
                  // La saisie inclut la CEDEAO ; la prime nette transmise reste hors CEDEAO
                  onChange={(e) => handleTuileChange('pn', e.target.value === ''
                    ? ''
                    : String(Number(e.target.value) - calculFinancier.cedeao))}
                />
              ) : (
                <div style={{ fontSize: '1.65rem', fontWeight: 800, color: '#60a5fa', marginTop: '0.5rem', fontFamily: 'var(--font-mono)' }}>
                  {calculFinancier.primeNetteGaranties.toLocaleString('fr-FR')} FCFA
                </div>
              )}
            </div>

            {/* Tuile 6 : PRIME TTC */}
            <div style={{ background: 'rgba(37, 99, 235, 0.12)', padding: '1.25rem', borderRadius: '12px', border: '1.5px solid #2563eb' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <span style={{ color: '#60a5fa', fontSize: '0.75rem', fontWeight: 800, textTransform: 'uppercase' }}>PRIME TTC</span>
                <span className="badge badge-blue" style={{ fontSize: '0.65rem' }}>{impositionActive ? 'Imposée' : 'Calculé'}</span>
              </div>
              {isEditingPrimes ? (
                <input
                  type="number"
                  className="form-control"
                  style={{ marginTop: '0.5rem', fontWeight: 900, fontSize: '1.35rem', color: '#38bdf8' }}
                  value={valeurTuile('ttc', calculFinancier.primeTtc)}
                  onChange={(e) => handleTuileChange('ttc', e.target.value)}
                  onBlur={figerPrimeNetteDeLaTtc}
                />
              ) : (
                <div style={{ fontSize: '1.85rem', fontWeight: 900, color: '#38bdf8', marginTop: '0.5rem', fontFamily: 'var(--font-mono)' }}>
                  {calculFinancier.primeTtc.toLocaleString('fr-FR')} FCFA
                </div>
              )}
            </div>
          </div>

          {/* Boutons Précédent & Enregistrer le devis (dernier écran : le client est choisi au premier) */}
          <div style={{ display: 'flex', gap: '1rem', alignItems: 'center' }}>
            <button
              type="button"
              className="btn btn-link"
              onClick={() => setStep(2)}
              style={{ color: '#ef4444', fontWeight: 600, padding: 0 }}
            >
              ← Précédent
            </button>
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => (refusOffre ? toastError(refusOffre) : handleFinalSubmit())}
              style={{ padding: '0.75rem 2.5rem', fontWeight: 800, borderRadius: '8px', background: '#2563eb', boxShadow: '0 4px 14px rgba(37, 99, 235, 0.4)', display: 'flex', alignItems: 'center', gap: '0.5rem' }}
            >
              <CheckCircle2 size={18} />
              Enregistrer le Devis
            </button>
          </div>
        </div>
      )}

      {/* =========================================================================
          ÉCRAN 4 : CLIENT ASSURÉ
          ========================================================================= */}
      {step === 4 && (
        <div className="glass-panel" style={{ padding: '2rem', borderRadius: '12px' }}>
          <h3 style={{ color: '#3b82f6', fontWeight: 800, textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: '1.5rem', fontSize: '1.05rem' }}>
            CLIENT ASSURÉ
          </h3>

          {/* Ligne 1 : Nom du souscripteur (avec search et bouton +) | Nom de l'assuré | Numéro de téléphone */}
          <div className="responsive-form-row" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: '1.25rem', marginBottom: '1.25rem' }}>
            <div className="form-group">
              <label className="form-label">Nom du souscripteur</label>
              <input
                type="text"
                className="form-control"
                placeholder="Rechercher un client..."
                data-recherche="non" // choix d'une personne du formulaire, jamais remis au retour sur la page
                value={searchSouscripteur}
                onChange={(e) => {
                  setSearchSouscripteur(e.target.value);
                  // Client trouvé par la recherche : choisi, même s'il était déjà celui affiché par défaut
                  if (e.target.value.trim()) setSouscripteurChoisi(true);
                }}
                style={{ marginBottom: '0.4rem' }}
              />
              <div style={{ display: 'flex', gap: '0.5rem', alignItems: 'center' }}>
                <select
                  className="form-control"
                  value={souscripteurId ?? ''}
                  onChange={(e) => {
                    setSouscripteurId(parseInt(e.target.value));
                    setSouscripteurChoisi(true);
                  }}
                  style={{ flex: 1 }}
                >
                  {clientsProposes.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.nomcomplet} - {c.codeclient}
                    </option>
                  ))}
                </select>
                <button
                  type="button"
                  className="btn btn-primary"
                  onClick={() => setIsQuickAddClientOpen(true)}
                  style={{
                    padding: '0.6rem 0.85rem',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    gap: '0.35rem',
                    background: '#2563eb',
                    borderRadius: '8px',
                    fontWeight: 700,
                  }}
                  title="Créer un nouveau client"
                >
                  <Plus size={18} />
                </button>
              </div>
              {clients.length > 0 && clientsProposes.length === 0 && (
                <div style={{ marginTop: '0.4rem', color: '#ef4444', fontSize: '0.8rem' }}>
                  Aucun client ne correspond à « {searchSouscripteur.trim()} ». Créez-le avec le bouton +.
                </div>
              )}
              {avertissementSociete}
            </div>

            <div className="form-group">
              <label className="form-label">Nom de l'assuré</label>
              <input
                type="text"
                className="form-control"
                value={nomAssure}
                onChange={(e) => setNomAssure(e.target.value)}
                placeholder="Nom complet de l'assuré"
                style={{ marginTop: '2rem' }}
              />
            </div>

            <div className="form-group">
              <label className="form-label">Numéro de téléphone</label>
              <div style={{ display: 'flex', alignItems: 'center', marginTop: '2rem' }}>
                <span style={{ padding: '0.6rem 0.75rem', background: 'rgba(255,255,255,0.05)', border: '1px solid var(--border-subtle)', borderRight: 'none', borderRadius: '8px 0 0 8px', color: '#94a3b8', fontSize: '0.85rem' }}>
                  +225
                </span>
                <input
                  type="text"
                  className="form-control"
                  placeholder="Entrez le numéro"
                  value={telephoneClient.replace(/^\+225\s*/, '')}
                  onChange={(e) => setTelephoneClient(`+225 ${e.target.value}`)}
                  style={{ borderRadius: '0 8px 8px 0' }}
                />
              </div>
            </div>
          </div>

          {/* Ligne 2 : Nom du conducteur | Adresse du conducteur | Catégorie de permis */}
          <div className="responsive-form-row" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: '1.25rem', marginBottom: '1.25rem' }}>
            <div className="form-group">
              <label className="form-label">Nom du conducteur</label>
              <input
                type="text"
                className="form-control"
                placeholder="Nom complet du conducteur principal"
                value={nomConducteur}
                onChange={(e) => setNomConducteur(e.target.value)}
              />
            </div>

            <div className="form-group">
              <label className="form-label">Adresse du conducteur</label>
              <input
                type="text"
                className="form-control"
                placeholder="Adresse du conducteur"
                value={adresseConducteur}
                onChange={(e) => setAdresseConducteur(e.target.value)}
              />
            </div>

            <div className="form-group">
              <label className="form-label">Catégorie de permis</label>
              <select className="form-control" value={categoriePermis} onChange={(e) => setCategoriePermis(e.target.value)}>
                {sortUniqueBy(categoriesPermis, (cp) => cp.libelle).map((cp) => (
                  <option key={cp.id} value={cp.libelle}>
                    {cp.libelle}
                  </option>
                ))}
              </select>
            </div>
          </div>

          {/* Ligne 3 : Numéro du permis | Lieu d'habitation | Numéro du conducteur */}
          <div className="responsive-form-row" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: '1.25rem', marginBottom: '2rem' }}>
            <div className="form-group">
              <label className="form-label">Numéro du permis</label>
              <input
                type="text"
                className="form-control"
                placeholder="Numéro du permis"
                value={numeroPermis}
                onChange={(e) => setNumeroPermis(e.target.value)}
              />
            </div>

            <div className="form-group">
              <label className="form-label">Lieu d'habitation</label>
              <input
                type="text"
                className="form-control"
                placeholder="Lieu d'habitation (ex: Cocody, Plateau)"
                value={lieuHabitation}
                onChange={(e) => setLieuHabitation(e.target.value)}
              />
            </div>

            <div className="form-group">
              <label className="form-label">Numéro du conducteur</label>
              <div style={{ display: 'flex', alignItems: 'center' }}>
                <span style={{ padding: '0.6rem 0.75rem', background: 'rgba(255,255,255,0.05)', border: '1px solid var(--border-subtle)', borderRight: 'none', borderRadius: '8px 0 0 8px', color: '#94a3b8', fontSize: '0.85rem' }}>
                  +225
                </span>
                <input
                  type="text"
                  className="form-control"
                  placeholder="Numéro direct"
                  value={numeroConducteur.replace(/^\+225\s*/, '')}
                  onChange={(e) => setNumeroConducteur(`+225 ${e.target.value}`)}
                  style={{ borderRadius: '0 8px 8px 0' }}
                />
              </div>
            </div>
          </div>

          {/* Civilité exigée par NSIA : demandée ici, avec le souscripteur, plutôt qu'au décompte */}
          {nsia.actif && nsia.civiliteManquante && typeContrat !== 'FLOTTE' && <div style={{ marginBottom: '1.25rem' }}><EtatCotationNsia nsia={nsia} /></div>}

          {/* Premier écran : Suivant (Contrat), le client affiché devient le souscripteur retenu */}
          <div style={{ display: 'flex', gap: '1rem', alignItems: 'center' }}>
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => {
                if (!clients.some((c) => String(c.id) === String(souscripteurId))) {
                  toastError('Choisissez le souscripteur dans la liste des clients.');
                  return;
                }
                setSouscripteurChoisi(true);
                setStep(1);
              }}
              style={{ padding: '0.65rem 1.75rem', fontWeight: 700, borderRadius: '8px', background: '#2563eb' }}
            >
              Suivant →
            </button>
          </div>
        </div>
      )}

      {/* Modal Ajout Marque */}
      {isAddMarqueModalOpen && (
        <div className="modal-backdrop" style={{ zIndex: 9999 }}>
          <div className="modal-content glass-panel" style={{ maxWidth: '420px', padding: '1.75rem' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1.25rem' }}>
              <h3 style={{ fontSize: '1.1rem', fontWeight: 800, color: '#3b82f6' }}>Nouvelle Marque de Véhicule</h3>
              <button
                type="button"
                className="btn btn-link"
                onClick={() => setIsAddMarqueModalOpen(false)}
                style={{ color: '#94a3b8', padding: 0 }}
              >
                <X size={18} />
              </button>
            </div>
            <div className="form-group" style={{ marginBottom: '1.5rem' }}>
              <label className="form-label">Libellé de la Marque</label>
              <input
                type="text"
                className="form-control"
                placeholder="Ex: SUZUKI, AUDI, MAZDA..."
                value={newMarqueInput}
                onChange={(e) => setNewMarqueInput(e.target.value)}
                autoFocus
              />
            </div>
            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '0.75rem' }}>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => setIsAddMarqueModalOpen(false)}
              >
                Annuler
              </button>
              <button
                type="button"
                className="btn btn-primary"
                onClick={handleCreateMarque}
              >
                Enregistrer
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Modal Ajouter une Garantie (Drawer / Popup OREOLE) */}
      {isAddGarantieModalOpen && (
        <div className="modal-backdrop" style={{ zIndex: 9999 }}>
          <div className="modal-content glass-panel" style={{ maxWidth: '640px', padding: '1.75rem', maxHeight: '90vh', overflowY: 'auto' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1.25rem' }}>
              <h3 style={{ fontSize: '1.1rem', fontWeight: 800, color: '#3b82f6', display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
                <Shield size={20} color="#3b82f6" />
                Ajouter une garantie automobile
              </h3>
              <button
                type="button"
                className="btn btn-link"
                onClick={() => setIsAddGarantieModalOpen(false)}
                style={{ color: '#94a3b8', padding: 0 }}
              >
                <X size={18} />
              </button>
            </div>

            <div className="form-group" style={{ marginBottom: '1.25rem' }}>
              <label className="form-label">Sélectionner la sous-garantie (* requis)</label>
              <select
                className="form-control"
                value={selectedSousGarantieId}
                onChange={(e) => choisirGarantieAjoutee(e.target.value)}
                style={{ fontWeight: 600 }}
              >
                <option value="">-- Choisir une garantie disponible --</option>
                {garantiesAjoutables.length > 0 ? (
                  trierParLibelle(garantiesAjoutables, (sg) => sg.LibelleSousGarantie || sg.libelle).map((sg) => (
                    <option key={sg.IdSousGarantie || sg.id} value={sg.IdSousGarantie || sg.id}>
                      {sg.LibelleSousGarantie || sg.libelle}
                    </option>
                  ))
                ) : (
                  <>
                    <option value="11">VOL ACCESSOIRES & OBJETS</option>
                    <option value="12">VANDALISME & ÉVÉNEMENTS SOCIAUX</option>
                    <option value="13">CATASTROPHES NATURELLES</option>
                    <option value="14">SÉCURITÉ ROUTIÈRE RENFORCÉE</option>
                    <option value="15">INDIVIDUELLE CHAUFFEUR</option>
                  </>
                )}
              </select>
              {calculGarantieAjoutee && (
                <p style={{ margin: '0.4rem 0 0', fontSize: '0.78rem', color: 'var(--text-muted)' }}>
                  {calculGarantieAjoutee.enCours ? 'Calcul des primes de la garantie pour ce véhicule…' : calculGarantieAjoutee.note}
                </p>
              )}
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '1rem', marginBottom: '1rem' }}>
              <div className="form-group">
                <label className="form-label">Capital garanti (FCFA)</label>
                <input
                  type="text"
                  className="form-control"
                  placeholder="0"
                  value={newGarantieForm.capital}
                  onChange={(e) => setNewGarantieForm({ ...newGarantieForm, capital: e.target.value })}
                />
              </div>

              <div className="form-group">
                <label className="form-label">Prime Annuelle (FCFA)</label>
                <input
                  type="number"
                  className="form-control"
                  placeholder="0"
                  value={newGarantieForm.prime_annuelle}
                  onChange={(e) => setNewGarantieForm({ ...newGarantieForm, prime_annuelle: e.target.value })}
                />
              </div>
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '1rem', marginBottom: '1rem' }}>
              <div className="form-group">
                <label className="form-label">Prime Nette (FCFA)</label>
                <input
                  type="number"
                  className="form-control"
                  placeholder="0"
                  value={newGarantieForm.prime_nette}
                  onChange={(e) => setNewGarantieForm({ ...newGarantieForm, prime_nette: e.target.value })}
                />
              </div>

              <div className="form-group">
                <label className="form-label">Montant franchise (FCFA)</label>
                <input
                  type="text"
                  className="form-control"
                  placeholder="0"
                  value={newGarantieForm.montant_franchise}
                  onChange={(e) => setNewGarantieForm({ ...newGarantieForm, montant_franchise: e.target.value })}
                />
              </div>
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '1rem', marginBottom: '1.5rem' }}>
              <div className="form-group">
                <label className="form-label">Franchise min</label>
                <input
                  type="text"
                  className="form-control"
                  placeholder="0"
                  value={newGarantieForm.franchise_minimum}
                  onChange={(e) => setNewGarantieForm({ ...newGarantieForm, franchise_minimum: e.target.value })}
                />
              </div>

              <div className="form-group">
                <label className="form-label">Franchise max</label>
                <input
                  type="text"
                  className="form-control"
                  placeholder="0"
                  value={newGarantieForm.franchise_maximum}
                  onChange={(e) => setNewGarantieForm({ ...newGarantieForm, franchise_maximum: e.target.value })}
                />
              </div>
            </div>

            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '0.75rem' }}>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => setIsAddGarantieModalOpen(false)}
              >
                Annuler
              </button>
              <button
                type="button"
                className="btn btn-primary"
                onClick={handleAddNewGarantie}
                style={{ background: '#2563eb' }}
              >
                Ajouter la garantie
              </button>
            </div>
          </div>
        </div>
      )}

      {/* « Garanties de l'offre » d'un véhicule de flotte */}
      {garantiesOuvertes && (() => {
        const v = vehiculeParCle(garantiesOuvertes.cle);
        if (!v) return null;
        return (
          <GarantiesVehiculeFlotteModal
            isOpen
            onClose={() => setGarantiesOuvertes(null)}
            vehicule={v.immatriculation}
            libelleOffre={offresList.find((o) => Number(o.id) === Number(v.idOffre))?.libelle || v.offreSelectionnee}
            initial={garantiesInitiales(v)}
            chargerBareme={() => chargerBaremeVehicule(v)}
            sousGaranties={sousGarantiesAll.filter((sg) => !reglesGarantiesPour(v).some((r) => (
              r.Type === 'NON_PROPOSEE' && Number(r.IdSousGarantie) === Number(sg.IdSousGarantie || sg.id)
              && String(r.Categories || '').split(',').includes(String(contexteAge(v).codeCategorie))
            )))}
            tauxTaxes={tauxTaxesAuto}
            nonAdmise={nonAdmisePour(v)}
            appliquerRegles={(liste, { basculee } = {}) => avecReglesGaranties(liste, v, false, basculee)}
            calculerGarantie={(idSousGarantie) => quoteApi.calculerPrimeGarantieAuto(payloadMoteur(v), idSousGarantie)}
            onAppliquer={(resultat) => appliquerGarantiesVehicule(garantiesOuvertes.cle, resultat)}
          />
        );
      })()}

      {/* Pièces d'un véhicule de la flotte, en consultation : enregistrées et en attente de l'enregistrement */}
      <Modal isOpen={Boolean(piecesVehiculeVues)} onClose={() => setPiecesVehiculeVues(null)}
        title={`Pièces du véhicule ${piecesVehiculeVues?.immat || ''}`.trim()} maxWidth="min(1000px, 96vw)">
        {piecesVehiculeVues && (
          <PiecesVehiculeAuto key={piecesVehiculeVues.cle} cible={piecesVehiculeVues.cible}
            enAttente={piecesFlotte[piecesVehiculeVues.cle] || []} titre="" lectureSeule />
        )}
      </Modal>

      {/* Import Excel des véhicules d'une flotte */}
      <ImportFlotteModal
        isOpen={importFlotteOuvert}
        onClose={() => { setImportFlotteOuvert(false); setFichierQuestionnaire(null); }}
        fichierInitial={fichierQuestionnaire}
        idCompagnie={compagnieId}
        nomCompagnie={compagnie}
        idTarif={categorieId}
        idOffre={offreId}
        marques={marques}
        vehiculesFlotte={flotteVehicules}
        dateEffet={dateEffet}
        onImporter={importerFichierVehicules}
      />

      {/* Modal de visualisation après création */}
      {createdQuote && (
        <ViewQuoteModal
          isOpen={Boolean(createdQuote)}
          quote={createdQuote}
          onClose={() => {
            setCreatedQuote(null);
            navigate('/user/quotes');
          }}
          onConvertToContract={handleConvertToContract}
        />
      )}

      {/* Modal d'ajout rapide complet de client */}
      <QuickAddClientModal
        isOpen={isQuickAddClientOpen}
        onClose={() => setIsQuickAddClientOpen(false)}
        valeursInitiales={qd.client}
        onClientCreated={(newClient) => {
          setClients((prev) => [newClient, ...prev]);
          setSouscripteurId(newClient.id || newClient.IdClient);
          setSouscripteurChoisi(true);
          setSearchSouscripteur(newClient.nomcomplet || '');
          setTelephoneClient(newClient.telephone || newClient.mobile || '+225 ');
          setNomAssure(newClient.nomcomplet || '');
          setNomConducteur(newClient.nomcomplet || '');
        }}
      />
    </div>
  );
};

export default NewAutoQuotePage;
