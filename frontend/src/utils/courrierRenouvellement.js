/* =========================================================================
   COURRIERS DE RENOUVELLEMENT au modèle OREOLE (« COURRIER DE RENOUVELLEMENT 2027 », modèles reçus le 2026-12-01) :
   Oreole Santé (impressionsOreole.js), MINENE (impressionsSante.js) et plusieurs contrats d'un même client (fiche client,
   avec l'avis d'échéance en annexe). Textes réglables dans l'administration (production/courrier_renouvellement.py) :
   un paragraphe par ligne, **texte** imprimé en gras, champs entre accolades remplis ici.
   Dates calculées en UTC : une date ISO « aaaa-mm-jj » reste le même jour quel que soit le fuseau du poste.
   ========================================================================= */
import { imageSignatureCabinet, logoCabinetEntete, logoCabinetPied, nomCabinet, parametre, villeSignature } from './parametrage';

const echapper = (x) => String(x ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const absolue = (chemin) => { try { return new URL(chemin, window.location.origin).href; } catch { return chemin; } };
const montant = (x) => Math.round(Number(x) || 0).toLocaleString('fr-FR').replace(/[   ]/g, ' ');
// Valeur d'un champ du client : les valeurs de remplissage des fiches (« - », « NA ») ne sont pas imprimées
const renseigne = (x) => {
  const v = String(x ?? '').trim();
  return /^(-+|NA|N\/A|NEANT|NÉANT|\.)$/i.test(v) ? '' : v;
};

const MOIS = ['janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre', 'octobre', 'novembre', 'décembre'];
const JOURS = ['dimanche', 'lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi'];
const dateUtc = (iso) => { const [a, m, j] = String(iso).slice(0, 10).split('-').map(Number); return new Date(Date.UTC(a, m - 1, j)); };
const plusJours = (date, n) => new Date(date.getTime() + n * 86400000);
const deuxChiffres = (n) => String(n).padStart(2, '0');
const jourMois = (date, zero = false) => `${date.getUTCDate() === 1 ? '1er' : (zero ? deuxChiffres(date.getUTCDate()) : date.getUTCDate())} ${MOIS[date.getUTCMonth()]}`;
export const dateLongue = (date) => `${jourMois(date)} ${date.getUTCFullYear()}`;
const dateCourte = (iso) => (iso ? String(iso).slice(0, 10).split('-').reverse().join('/') : '');
const aujourdhuiUtc = () => { const a = new Date(); return new Date(Date.UTC(a.getFullYear(), a.getMonth(), a.getDate())); };

/**
 * Champs des textes pour un renouvellement à `dateEffet` (ISO) :
 * échéance = veille du renouvellement ; réouverture = premier jour ouvré après le renouvellement ; consommations arrêtées à la
 * fin du mois situé `delai` mois avant celui du courrier (1 : courrier de novembre, 31 octobre) ; mois de dépenses : `moisDepenses`
 * (réglage), sinon comptés depuis le début de la période qui s'achève (un an avant le renouvellement).
 */
export const champsCourrier = ({ dateEffet, delai = 0, moisDepenses = null, souscripteur, dateCourrier = aujourdhuiUtc() }) => {
  const renouvellement = dateUtc(dateEffet);
  const echeance = plusJours(renouvellement, -1);
  let reouverture = plusJours(renouvellement, 1);
  while ([0, 6].includes(reouverture.getUTCDay())) reouverture = plusJours(reouverture, 1);
  const consommations = new Date(Date.UTC(dateCourrier.getUTCFullYear(), dateCourrier.getUTCMonth() - (Number(delai) || 0) + 1, 0));
  const debutPeriode = new Date(Date.UTC(renouvellement.getUTCFullYear() - 1, renouvellement.getUTCMonth(), renouvellement.getUTCDate()));
  const lendemain = plusJours(consommations, 1);
  const mois = (lendemain.getUTCFullYear() - debutPeriode.getUTCFullYear()) * 12 + lendemain.getUTCMonth() - debutPeriode.getUTCMonth()
    - (lendemain.getUTCDate() < debutPeriode.getUTCDate() ? 1 : 0);
  const s = souscripteur || {};
  const appellation = s.Morale ? 'Monsieur le Directeur Général'
    : (['Monsieur', 'Madame', 'Mademoiselle'].includes(s.Civilite) ? s.Civilite : 'Madame, Monsieur');
  return {
    echeance: dateLongue(echeance), jour_echeance: JOURS[echeance.getUTCDay()],
    renouvellement: dateLongue(renouvellement), jour_renouvellement: JOURS[renouvellement.getUTCDay()],
    // « lundi 04 janvier 2027 », comme dans le modèle
    reouverture: `${JOURS[reouverture.getUTCDay()]} ${jourMois(reouverture, true)} ${reouverture.getUTCFullYear()}`,
    annee: String(renouvellement.getUTCFullYear()), annee_echeance: String(echeance.getUTCFullYear()),
    // Mois de dépenses fixés dans les réglages (Oreole Santé 10, MINENE 9 : règle du 2026-12-01), calculés à défaut
    mois_consommations: String(Number(moisDepenses) > 0 ? Number(moisDepenses) : Math.min(12, Math.max(0, mois))),
    date_consommations: `${deuxChiffres(consommations.getUTCDate())}-${deuxChiffres(consommations.getUTCMonth() + 1)}-${consommations.getUTCFullYear()}`,
    appellation,
    dateCourrier,
  };
};

// Aide des réglages (Administration) : champs remplacés à l'impression ; `consommations` : courriers Santé (Oreole, MINENE)
export const aideTextesCourrier = (consommations = true) => `Un paragraphe par ligne ; **texte** est imprimé en gras. Champs remplacés à l'impression : {echeance}, {jour_echeance}, {renouvellement}, {jour_renouvellement}, {reouverture}, {annee}, {annee_echeance}${consommations ? ', {mois_consommations}, {date_consommations}' : ''}, {appellation}.`;

// Champs connus remplacés, les autres laissés tels quels (une accolade mal tapée reste visible à l'impression)
const remplir = (texte, champs) => String(texte || '').replace(/\{(\w+)\}/g, (tout, cle) => (cle in champs && cle !== 'dateCourrier' ? champs[cle] : tout));
const lignes = (texte, champs) => remplir(texte, champs).split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
const gras = (l) => echapper(l).replace(/\*\*(.+?)\*\*/g, '<b>$1</b>');
const paragraphes = (texte, champs) => lignes(texte, champs).map((l) => `<p>${gras(l)}</p>`).join('');

const STYLES = `
  @page { size: A4 portrait; margin: 10mm 16mm 8mm; }
  * { box-sizing: border-box; }
  body { font-family: 'Arial Narrow', Arial, sans-serif; font-size: 11pt; color: #111; margin: 0 auto; max-width: 178mm; }
  .logo { height: 62px; margin-bottom: 12px; }
  .pied { margin-top: 18px; display: flex; gap: 10px; align-items: center; font-size: 6.8pt; color: #333; border-top: 1px solid #999; padding-top: 4px; }
  .pied img { height: 22px; }
  table { width: 100%; border-collapse: collapse; }
  p { margin: 0 0 10px; line-height: 1.4; text-align: justify; }
  .cr-haut, .cr-haut td, .cr-objet, .cr-objet td, .cr-pj, .cr-pj td, .cr-signe, .cr-signe td { border: 0; padding: 0; font-size: 11pt; }
  .cr-haut td:first-child, .cr-signe td:first-child { width: 50%; }
  .cr-date { margin: 6px 0 26px; text-align: left; }
  .cr-dest { text-align: left; line-height: 1.4; margin-bottom: 22px; }
  .cr-dest .nom { font-size: 12.5pt; }
  .cr-dest .ville { font-size: 12pt; }
  .cr-objet { margin: 6px 0 18px; }
  .cr-objet td { vertical-align: top; }
  .cr-objet td.l { width: 15mm; text-decoration: underline; font-weight: 700; }
  .cr-objet td.s { width: 5mm; }
  .cr-appel { margin: 0 0 12px; }
  .cr-pj { margin-top: 12px; }
  .cr-pj td { vertical-align: top; font-weight: 700; }
  .cr-pj td.l { width: 14mm; text-decoration: underline; }
  .cr-signe { margin-top: 18px; page-break-inside: avoid; }
  .cr-signe td { text-align: center; }
  .cr-signe .pour { font-size: 12pt; text-decoration: underline; margin-bottom: 4mm; }
  .cr-signe .nom-signataire { font-weight: 700; }
  .saut { page-break-before: always; }
  .av-titre { text-align: center; font-size: 15pt; font-weight: 700; letter-spacing: 0.04em; margin: 4mm 0 2mm; }
  .av-sous-titre { text-align: center; margin: 0 0 6mm; }
  .av-dest { margin: 0 0 5mm; line-height: 1.4; }
  .av-table th, .av-table td { border: 1px solid #555; padding: 2mm 2.4mm; font-size: 10pt; vertical-align: top; text-align: left; }
  .av-table th { background: #1e3a5f; color: #fff; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
  .av-table td.m, .av-table th.m { text-align: right; white-space: nowrap; font-variant-numeric: tabular-nums; }
  .av-table tr.total td { font-weight: 700; background: #e5edf6; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
`;

// Logo en tête et mentions légales en pied de chaque page (courrier, puis avis d'échéance sur sa propre page)
const entete = () => `<img class="logo" src="${absolue(logoCabinetEntete())}" alt="${echapper(nomCabinet())}" />`;
const pied = () => `<div class="pied"><img src="${absolue(logoCabinetPied())}" alt="" /><div>${echapper(parametre('documents.mentions_legales', ''))}</div></div>`;

const documentHtml = (titre, corps) => `<!DOCTYPE html><html lang="fr"><head><meta charset="UTF-8" /><title>${echapper(titre)}</title><style>${STYLES}</style></head><body>
${entete()}
${corps}
${pied()}
<script>window.onload = function () { setTimeout(function () { window.print(); }, 400); };</script></body></html>`;

/**
 * Courrier complet (HTML) : en-tête du cabinet, date, destinataire, objet, textes, pièces jointes, signature, puis `annexes`.
 * textes : { Objet, Introduction, Corps, FinAnnee, Conclusion, Politesse, Pieces, Signataire } ; pourCompte : ligne « P/C ».
 */
export const courrierHtml = ({ titre, textes = {}, champs, souscripteur, nomRepli = '', pourCompte = '', annexes = '' }) => {
  const s = souscripteur || {};
  const nom = s.Nom || nomRepli;
  const civilite = !s.Morale && ['Monsieur', 'Madame', 'Mademoiselle'].includes(s.Civilite) ? `${s.Civilite} ` : '';
  const destinataire = [
    `<b class="nom">${echapper(`${civilite}${nom}`)}</b>`,
    s.Morale && renseigne(s.Responsable) && `À l'attention de ${echapper(s.Responsable)}`,
    renseigne(s.Adresse) && echapper(s.Adresse),
    renseigne(s.Ville) && `<b class="ville">${echapper(s.Ville.toUpperCase())}</b>`,
  ].filter(Boolean).join('<br />');
  // Fermeture des fêtes : seulement quand le contrat se renouvelle un 1er janvier
  const finAnnee = champs.renouvellement.startsWith('1er janvier') ? paragraphes(textes.FinAnnee, champs) : '';
  const pieces = lignes(textes.Pieces, champs);
  // Signataire : sa fonction au-dessus de la signature et du cachet, son nom (dernière ligne) en dessous, en gras
  const signataire = lignes(textes.Signataire, champs);
  const auDessus = signataire.length > 1 ? signataire.slice(0, -1) : signataire;
  const enDessous = signataire.length > 1 ? signataire.slice(-1) : [];
  return documentHtml(titre, `
  <table class="cr-haut"><tr><td></td><td>
    <p class="cr-date">${echapper(villeSignature().toUpperCase())}, le ${dateLongue(champs.dateCourrier)}</p>
    <p class="cr-dest">${destinataire}</p>
  </td></tr></table>
  <table class="cr-objet"><tr><td class="l">OBJET</td><td class="s">:</td><td>${gras(remplir(textes.Objet, champs))}${pourCompte ? `<br />P/C ${echapper(pourCompte)}` : ''}</td></tr></table>
  <p class="cr-appel">${echapper(champs.appellation)} ;</p>
  ${paragraphes(textes.Introduction, champs)}
  ${paragraphes(textes.Corps, champs)}
  ${finAnnee}
  ${paragraphes(textes.Conclusion, champs)}
  ${paragraphes(textes.Politesse, champs)}
  ${pieces.length ? `<table class="cr-pj"><tr><td class="l">P.J. :</td><td>${pieces.map((p) => `- ${gras(p)}`).join('<br />')}</td></tr></table>` : ''}
  <table class="cr-signe"><tr><td></td><td>
    <div class="pour">Pour ${echapper(nomCabinet())}</div>
    ${auDessus.map((l) => `<div>${gras(l)}</div>`).join('')}
    ${imageSignatureCabinet({ hauteur: '26mm' })}
    ${enDessous.map((l) => `<div class="nom-signataire">${gras(l)}</div>`).join('')}
  </td></tr></table>
  ${annexes ? `${pied()}${annexes}` : ''}
`);
};

/**
 * Avis d'échéance joint au courrier des autres branches : contrats en cours du client (règle du 2026-12-01 : ni devis, ni prime
 * de renouvellement), une ligne par police avec sa période et sa prime TTC. Titre et sous-titre réglables (textes AvisTitre,
 * AvisIntroduction).
 */
export const avisEcheanceHtml = ({ contrats, textes = {}, champs, souscripteur, nomRepli = '' }) => {
  const total = contrats.reduce((t, c) => t + (Number(c.PrimeTtc) || 0), 0);
  const s = souscripteur || {};
  return `<div class="saut">
    ${entete()}
    <div class="av-titre">${gras(remplir(textes.AvisTitre || "AVIS D'ÉCHÉANCE", champs))}</div>
    ${textes.AvisIntroduction ? `<div class="av-sous-titre">${gras(remplir(textes.AvisIntroduction, champs))}</div>` : ''}
    <div class="av-dest"><b>Souscripteur :</b> ${echapper(s.Nom || nomRepli)}${renseigne(s.Adresse) ? `, ${echapper(s.Adresse)}` : ''}${renseigne(s.Ville) ? `, ${echapper(s.Ville.toUpperCase())}` : ''}</div>
    <table class="av-table">
      <tr><th>N° police</th><th>Branche</th><th>Compagnie</th><th>Assuré</th><th>Période en cours</th><th class="m">Prime TTC</th></tr>
      ${contrats.map((c) => `<tr><td>${echapper(c.NumeroPolice)}</td><td>${echapper(c.Branche)}</td><td>${echapper(c.Compagnie)}</td>
        <td>${echapper(c.Assure)}</td><td>${dateCourte(c.DateEffet)} au ${dateCourte(c.DateExpiration)}</td><td class="m">${montant(c.PrimeTtc)}</td></tr>`).join('')}
      <tr class="total"><td colspan="5">Total</td><td class="m">${montant(total)} F CFA</td></tr>
    </table>
  </div>`;
};
