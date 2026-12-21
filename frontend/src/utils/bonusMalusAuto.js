// Réduction socioprofessionnelle et bonus-malus Automobile NSIA (manuel tarifaire v4). Mêmes règles que le serveur
// (production/bonus_malus_auto.py), qui recalcule à l'enregistrement : ici pour l'aperçu des primes à l'écran.
import { parametre } from './parametrage';

export const CLASSES_SOCIOPROFESSIONNELLES = [
  { classe: 'a', libelle: 'Salariés, employés de bureau, fonctionnaires', taux: 5 },
  { classe: 'b', libelle: 'Exploitants agricoles et professions connexes', taux: 5 },
  { classe: 'c', libelle: 'Artisans : sculpteur, menuisier, bijoutier', taux: 5 },
  { classe: 'd', libelle: 'Religieux : évêque, prêtre, pasteur, imam, sœur', taux: 10 },
  { classe: 'e', libelle: 'Retraités, conjoints au foyer, sans emploi', taux: 10 },
  { classe: 'f', libelle: 'Agents commerciaux, de recouvrement, VRP', taux: 0 },
];

const arrondi2 = (n) => Math.round((Number(n) + Number.EPSILON) * 100) / 100;
const vide = (v) => v === '' || v === null || v === undefined;

export const tauxClasse = (classe) => {
  const c = CLASSES_SOCIOPROFESSIONNELLES.find((l) => l.classe === classe);
  return c ? Number(parametre(`auto.socioprofessionnel.${c.classe}`, c.taux)) || 0 : 0;
};

// Réduction commerciale puis réduction socioprofessionnelle, en %
export const combinerReductions = (commercial, socio) => (
  arrondi2((1 - (1 - (Number(commercial) || 0) / 100) * (1 - (Number(socio) || 0) / 100)) * 100)
);

// Cumul des réductions : BNS + réduction commerciale (réduction socioprofessionnelle comprise) au plus égal au réglage
// auto.reduction_totale_max, 40 % (production/plafond_reductions.py, contrôlé aussi à l'enregistrement). Le BNS est retenu d'abord
// (malus : 0), puis la réduction socioprofessionnelle ; commercialeMax est ce qui reste à la réduction commerciale.
export const plafonnerReductions = ({ bns, socio = 0, commercialeMax = 100 }) => {
  const total = Number(parametre('auto.reduction_totale_max', 40));
  const reste = Math.max(0, arrondi2(total - Math.max(0, Number(bns) || 0)));
  const socioRetenu = Math.min(Number(socio) || 0, reste);
  return { total, socio: socioRetenu, commercialeMax: Math.min(Number(commercialeMax), arrondi2(reste - socioRetenu)) };
};

// Coefficient mono-véhicule après les sinistres de l'année écoulée (le bonus antérieur n'est pas repris)
export const coefficientMalus = (responsables, partages, precedent = 1) => {
  let coef = Math.max(1, Number(precedent) || 1);
  coef *= Number(parametre('auto.malus.sinistre_responsable', 1.15)) ** (Number(responsables) || 0);
  coef *= Number(parametre('auto.malus.sinistre_partage', 1.075)) ** (Number(partages) || 0);
  return Math.min(coef, Number(parametre('auto.malus.plafond', 1.52)));
};

// BNS signé d'un coefficient : 1,15 -> -15
export const tauxDuCoefficient = (coef) => arrondi2((1 - Number(coef)) * 100);

// { taux, erreur } d'une flotte : sinistres (2 à 10 véhicules) ou S/P (plus de 10) de l'année écoulée
export const tauxFlotte = (vehicules, sinistres, sp) => {
  const v = Number(vehicules) || 0;
  if (v <= 0) return { taux: null, erreur: 'Nombre moyen de véhicules de l\'année écoulée attendu.' };
  if (v <= 10) {
    if (vide(sinistres)) return { taux: null, erreur: 'Nombre de sinistres responsables de l\'année écoulée attendu.' };
    const ecart = v - 2 * (Number(sinistres) || 0);
    return { taux: arrondi2((ecart > 0 ? 0.2 : 0.45) * (ecart / v) * 100), erreur: '' };
  }
  if (vide(sp)) return { taux: null, erreur: 'S/P de l\'année écoulée attendu pour plus de 10 véhicules.' };
  const s = Number(sp);
  if (s < 33) return { taux: 20, erreur: '' };
  if (s < 70) return { taux: 0, erreur: '' };
  if (s <= 80) return { taux: -5, erreur: '' };
  if (s <= 100) return { taux: -15, erreur: '' };
  if (s <= 130) return { taux: -30, erreur: '' };
  if (s <= 160) return { taux: -45, erreur: '' };
  return { taux: null, erreur: 'S/P au-delà de 160 % : tarif du Bureau central de tarification, prime à imposer.' };
};

// BNS déclaré (malus mono ou taux de flotte) ou null : le BNS selon l'ancienneté s'applique alors
export const bnsDeclare = ({ flotte, responsables, partages, precedent, flotteVehicules, flotteSinistres, flotteSp }) => {
  if (flotte) {
    if (vide(flotteSinistres) && vide(flotteSp)) return { taux: null, erreur: '' };
    return tauxFlotte(flotteVehicules, flotteSinistres, flotteSp);
  }
  const sinistres = (Number(responsables) || 0) + (Number(partages) || 0);
  if (sinistres > 0) return { taux: tauxDuCoefficient(coefficientMalus(responsables, partages, precedent)), erreur: '' };
  if (!vide(precedent) && Number(precedent) > 1) {
    return { taux: tauxDuCoefficient(Math.min(Number(precedent), Number(parametre('auto.malus.plafond', 1.52)))), erreur: '' };
  }
  return { taux: null, erreur: '' };
};
