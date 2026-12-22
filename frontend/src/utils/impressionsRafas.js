/* =========================================================================
   RAFAS : imprimés de la branche (sante/rafas.py). Mise en page des documents OREOLE de la convention RAFAS EXAT AGRICULTURE
   (conditions particulières, effectif assuré, cotisation annuelle par collège, honoraires, barème en annexe), lettre d'appel de fonds et
   facture de commission ou d'honoraires. Aperçu dans l'application (apercuImpression.js).
   ========================================================================= */
import { espaceSignatureClient, espaceSignatureManuscrite, imageSignatureCabinet, logoCabinetEntete, logoCabinetPied, nomCabinet, parametre, villeSignature } from './parametrage';
import { ouvrirApercuImpression } from './apercuImpression';
import { numberToFrenchWords } from './exportUtils';

const echapper = (x) => String(x ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const montant = (x) => Math.round(Number(x) || 0).toLocaleString('fr-FR').replace(/[  ]/g, ' ');
const dateFr = (x) => (x ? String(x).slice(0, 10).split('-').reverse().join('/') : '');
const absolue = (chemin) => { try { return new URL(chemin, window.location.origin).href; } catch { return chemin; } };
const taux = (x) => `${String(Number(x) || 0).replace('.', ',')} %`;
const aujourdhui = () => new Date().toISOString().slice(0, 10);

const STYLES = `
  @page { size: A4 portrait; margin: 12mm 15mm 10mm; }
  * { box-sizing: border-box; }
  body { font-family: 'Arial Narrow', Arial, sans-serif; font-size: 10pt; color: #111; margin: 0 auto; max-width: 180mm; }
  .logo { height: 48px; margin-bottom: 12px; }
  .pied { margin-top: 18px; display: flex; gap: 10px; align-items: center; font-size: 6.8pt; color: #333; border-top: 1px solid #999; padding-top: 4px; }
  .pied img { height: 22px; }
  .titre { border: 2px solid #1e3a5f; border-radius: 14px; padding: 16px; text-align: center; margin: 14px 0; }
  .titre h1 { margin: 0; font-size: 15pt; color: #1e3a5f; }
  .titre .sous { margin-top: 6px; font-size: 13pt; font-weight: 700; color: #2f7d32; }
  h2 { font-size: 10.5pt; margin: 14px 0 6px; text-decoration: underline; text-transform: uppercase; }
  table { width: 100%; border-collapse: collapse; margin: 4px 0 8px; }
  td, th { border: 1px solid #555; padding: 3px 6px; font-size: 9.5pt; vertical-align: middle; }
  th { background: #dce6f1; text-align: center; }
  td.m, th.m { text-align: right; white-space: nowrap; font-variant-numeric: tabular-nums; }
  td.c { text-align: center; }
  tr.total td { background: #dce6f1; font-weight: 700; }
  tr.rubrique td { background: #365f91; color: #fff; font-weight: 700; }
  p { margin: 5px 0; text-align: justify; line-height: 1.35; }
  ul { margin: 4px 0 6px 18px; padding: 0; }
  .signatures { display: flex; justify-content: space-between; margin-top: 34px; font-weight: 700; }
  .signatures div { width: 45%; text-align: center; text-decoration: underline; }
  .saut { page-break-before: always; }
  .encadre { border: 1px solid #1e3a5f; background: #f3f7fb; padding: 8px 10px; margin: 8px 0; }
  .grand { font-size: 13pt; font-weight: 700; }
  /* courrier d'appel à provision, facture et relevé de compte au modèle d'OREOLE */
  .destinataire { margin: 6px 0 18px 48%; font-size: 11pt; }
  .destinataire .lieu { margin-bottom: 14px; }
  .destinataire .nom { font-size: 19pt; font-weight: 700; margin-bottom: 8px; }
  .destinataire .adresse { font-weight: 700; white-space: pre-line; }
  .destinataire .attention { font-weight: 700; text-decoration: underline; margin-top: 12px; }
  table.objet { width: auto; margin: 8px 0 10px 4mm; }
  table.objet td { border: none; padding: 0 4px; font-size: 11pt; vertical-align: top; }
  table.objet td.libelle { font-weight: 700; text-decoration: underline; }
  .courrier p { font-size: 11pt; margin: 7px 0; }
  table.provision th { background: #fff; font-weight: 700; }
  table.provision td { font-size: 10.5pt; }
  .signataire { margin: 16px 0 0 50%; text-align: center; font-weight: 700; font-size: 11pt; }
  .signataire .pour { text-decoration: underline; }
  .facture-tete { display: flex; align-items: center; gap: 14px; margin: 22px 0 18px; }
  .facture-tete .numero { font-weight: 700; font-size: 12pt; flex: 1; }
  .facture-tete .doit { border: 1px solid #111; padding: 6px 18px; font-size: 12pt; min-width: 62mm; }
  table.facture td, table.facture th { font-size: 11pt; padding: 9px 8px; text-align: center; font-style: italic; font-weight: 700; }
  table.facture th { background: #fff; }
  table.facture td.texte { font-style: normal; text-align: left; font-size: 12pt; background: #e9e7f3; }
  table.releve td, table.releve th { font-size: 8pt; padding: 2px 4px; }
  table.releve th { background: #fff; }
  table.releve th.ombre, table.releve td.ombre { background: #dce6f1; }
  table.releve td.mois { border-left: 1px solid #555; border-right: none; border-top: none; border-bottom: 1px dotted #999; }
  table.releve tr.mois td.m { border-top: none; border-bottom: 1px dotted #999; }
  table.releve td.rouge { color: #c00000; font-weight: 700; text-align: center; }
`;

const documentHtml = (titre, corps) => `<!DOCTYPE html><html lang="fr"><head><meta charset="UTF-8" /><title>${echapper(titre)}</title><style>${STYLES}</style></head><body>
<img class="logo" src="${absolue(logoCabinetEntete())}" alt="${echapper(nomCabinet())}" />
${corps}
<div class="pied"><img src="${absolue(logoCabinetPied())}" alt="" /><div>${echapper(parametre('documents.mentions_legales', ''))}</div></div>
</body></html>`;

const imprimer = (titre, corps) => {
  const fenetre = ouvrirApercuImpression();
  fenetre.document.open();
  fenetre.document.write(documentHtml(titre, corps));
  fenetre.document.close();
};

const cotisationsParCollege = (colleges) => {
  const total = colleges.reduce((s, c) => s + (Number(c.cotisation) || 0) * (Number(c.familles) || 0), 0);
  return { total, familles: colleges.reduce((s, c) => s + (Number(c.familles) || 0), 0) };
};

const bareme = (c) => {
  let rubrique = '';
  const lignes = (c.bareme || []).map((l) => {
    const entete = l.Rubrique !== rubrique ? `<tr class="rubrique"><td>${echapper(l.Rubrique)}</td><td class="c">${l.Taux ? `${l.Taux} %` : ''}</td><td>Plafonds et observations</td></tr>` : '';
    rubrique = l.Rubrique;
    const plafond = [l.Plafond ? `Plafond ${montant(l.Plafond)} F CFA` : '', l.Observation].filter(Boolean).join(' - ');
    return `${entete}<tr><td>${echapper(l.Prestation)}</td><td class="c">${l.Garanti && l.Taux ? `${l.Taux} %` : ''}</td><td>${echapper(plafond || (l.Garanti ? '' : 'Non garanti'))}${l.Accord ? ' (accord préalable)' : ''}</td></tr>`;
  }).join('');
  return `<h2>Barème de prestations : ${echapper(c.libelle)}</h2>
  <table><tr><th>Nature des prestations</th><th>Taux</th><th>Plafonds et observations</th></tr>${lignes}
  <tr class="total"><td>Plafond annuel de remboursement par famille</td><td></td><td>${c.plafond_famille ? `${montant(c.plafond_famille)} F CFA` : 'Non fixé'}</td></tr></table>`;
};

/** Conditions particulières de la convention (rang 0) ou de l'avenant de renouvellement, avec le barème de chaque collège en annexe. */
export const imprimerConditions = (convention, exercice) => {
  const avenant = Number(exercice.rang) > 0;
  const { total, familles } = cotisationsParCollege(exercice.colleges);
  const cabinet = nomCabinet();
  const corps = `
  <div class="titre"><h1>${avenant ? `AVENANT N°${exercice.rang} DE RENOUVELLEMENT - ` : ''}CONVENTION RÉGIME AUTOFINANCÉ ASSURANCE SANTÉ (RAFAS)</h1>
    <div class="sous">P/C ${echapper(convention.souscripteur)}</div><div>Exercice du ${dateFr(exercice.date_effet)} au ${dateFr(exercice.date_echeance)}</div></div>
  <h2>Conditions particulières${avenant ? ` : avenant de renouvellement n°${exercice.rang}` : ' : contrat de base'}</h2>
  <table>
    <tr><th>Souscripteur</th><td>${echapper(convention.souscripteur)}</td><th>Effet</th><th>Échéance</th></tr>
    <tr><th>Adresse postale</th><td>${echapper(convention.adresse)}</td><td class="c" rowspan="4">${dateFr(exercice.date_effet)}</td><td class="c" rowspan="4">${dateFr(exercice.date_echeance)}</td></tr>
    <tr><th>Contact</th><td>${echapper(convention.contact)}</td></tr>
    <tr><th>N° client</th><td>${echapper(convention.numero_client)}</td></tr>
    <tr><th>N° police</th><td>${echapper(convention.polices)}</td></tr>
    <tr><th>Nature du risque</th><td>${echapper(convention.nature_risque)}</td><th>Taux de couverture</th><td>${convention.taux_soins} % soins externes et ${convention.taux_hospitalisation} % hospitalisations</td></tr>
    <tr><th>Gestionnaire</th><td>${echapper(convention.gestionnaire)}</td><th>Collèges</th><td>${echapper(exercice.colleges.map((c) => c.libelle).join(', '))}</td></tr>
  </table>
  ${avenant ? `<p>À la demande du souscripteur, et d'accord parties, les garanties du présent contrat sont renouvelées dans tous leurs effets pour une durée ferme d'un an à compter du ${dateFr(exercice.date_effet)}. Il n'est dérogé aux autres clauses et conditions du contrat.</p>` : ''}
  <h2>Objet</h2>
  <p>La présente ${avenant ? 'convention, renouvelée par avenant,' : 'convention'} a pour objet de garantir la mise en place de la procédure visant à la bonne gestion du Régime Autofinancé d'Assurance Santé (RAFAS) de ${echapper(convention.souscripteur)}.</p>
  <h2>Effet et durée</h2>
  <p>Période de 12 mois allant du ${dateFr(exercice.date_effet)} au ${dateFr(exercice.date_echeance)} à minuit (heure GMT). À l'échéance, la convention se renouvelle d'année en année par tacite reconduction, sauf dénonciation par l'une des parties par lettre recommandée ou contresignée moyennant un préavis de ${convention.preavis_mois} mois au moins avant l'échéance.</p>
  <h2>Gestion du contrat</h2>
  <p>La gestion est confiée à ${echapper(convention.gestionnaire)} : gestion des bénéficiaires, traitement et remboursement des sinistres, cartes d'accès au réseau de soins, accords en ligne, états statistiques. ${echapper(cabinet)} reste le courtier et le conseil en assurance chargé de veiller à la bonne gestion du contrat et à l'analyse des dépenses.</p>
  <h2>Effectif assuré</h2>
  <table><tr><th>Souscripteur</th><th>Collège</th><th>Nombre de familles</th></tr>
    ${exercice.colleges.map((c, i) => `<tr>${i === 0 ? `<td rowspan="${exercice.colleges.length}" class="c">${echapper(convention.souscripteur)}</td>` : ''}<td>Collège ${echapper(c.libelle)}</td><td class="m">${montant(c.familles)}</td></tr>`).join('')}
    <tr class="total"><td colspan="2">TOTAL</td><td class="m">${montant(familles)}</td></tr></table>
  <p>La famille est composée de ${echapper(convention.composition_famille)}. Ne bénéficient plus des garanties au 31 janvier de l'année d'assurance au cours de laquelle les événements se réalisent : les adultes qui ont atteint ${convention.age_adulte} ans, les enfants qui ont atteint ${convention.age_enfant} ans. Sur présentation d'un certificat de fréquentation, la couverture est prorogée jusqu'à ${convention.age_etudiant} ans pour l'enfant qui poursuit des études et reste à la charge du parent assuré.</p>
  <h2>Cotisation annuelle par collège</h2>
  <table><tr><th>Collège</th><th>Cotisation par famille (F CFA)</th><th>Familles</th><th>Cotisations (F CFA)</th></tr>
    ${exercice.colleges.map((c) => `<tr><td>Collège ${echapper(c.libelle)}</td><td class="m">${montant(c.cotisation)}</td><td class="m">${montant(c.familles)}</td><td class="m">${montant((Number(c.cotisation) || 0) * (Number(c.familles) || 0))}</td></tr>`).join('')}
    <tr class="total"><td colspan="2">TOTAL</td><td class="m">${montant(familles)}</td><td class="m">${montant(total)}</td></tr></table>
  <p>Les cotisations ci-dessus permettent de régler les sinistres et les honoraires de gestion. Par appel de fonds, il faut entendre la provision que ${echapper(convention.souscripteur)} met à la disposition de ${echapper(cabinet)} pour faire face aux dépenses de santé : demandée en début d'année, elle est ajustée au fur et à mesure de l'évolution des dépenses.</p>
  <h2>Honoraires de gestion</h2>
  <ul><li>Pour ${echapper(convention.gestionnaire)} : ${taux(exercice.taux_honoraires)} des cotisations ci-dessus sur l'ensemble des familles bénéficiant des prestations.</li>
    <li>Pour ${echapper(cabinet)} : commission de courtage de ${taux(exercice.taux_commission)} des cotisations ci-dessus sur l'ensemble des familles bénéficiant des prestations.</li></ul>
  <p style="text-align:right">Fait à ${echapper(villeSignature())}, le ${dateFr(exercice.date_signature || exercice.date_effet)}</p>
  <div class="signatures"><div>Pour ${echapper(convention.souscripteur)}${espaceSignatureClient()}</div><div>Pour ${echapper(cabinet)}${espaceSignatureManuscrite()}</div></div>
  ${exercice.colleges.map((c) => `<div class="saut"></div>${bareme(c)}`).join('')}`;
  imprimer(`${avenant ? `Avenant ${exercice.rang}` : 'Convention'} RAFAS ${convention.souscripteur}`, corps);
};

const MOIS = ['janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre', 'octobre', 'novembre', 'décembre'];
const moisLettre = (iso) => { const [a, m] = String(iso || '').slice(0, 7).split('-').map(Number); return a && m ? `${MOIS[m - 1]} ${a}` : ''; };
const rangAppel = (n) => (n === 1 ? '1er' : `${n}ème`);
const jourDe = (x) => String(x || '').slice(0, 10);
// Entité d'un collège, comme sante/rafas.py (entite_college) : libellé « ENTITÉ - CATÉGORIE », sinon le souscripteur
const entiteCollege = (libelle, souscripteur) => { const m = String(libelle || '').trim().split(/\s+-\s+/); return m.length > 1 ? m.slice(0, -1).join(' - ').trim() : String(souscripteur || '').trim(); };
const memeNom = (a, b) => String(a || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toUpperCase().trim() === String(b || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toUpperCase().trim();

const MOIS_COURTS = ['janv', 'févr', 'mars', 'avr', 'mai', 'juin', 'juil', 'août', 'sept', 'oct', 'nov', 'déc'];
const moisCourt = (iso) => { const [a, m] = String(iso || '').slice(0, 7).split('-').map(Number); return a && m ? `${MOIS_COURTS[m - 1]}-${String(a).slice(2)}` : ''; };
const dateLongue = (iso) => { const [a, m, j] = String(iso || '').slice(0, 10).split('-').map(Number); return a ? `${j === 1 ? '1er' : j} ${MOIS[m - 1]} ${a}` : ''; };
const finDeMois = (iso) => { const [a, m] = String(iso || '').slice(0, 7).split('-').map(Number); return a ? dateFr(new Date(Date.UTC(a, m, 0)).toISOString()) : ''; };
const majuscules = (x) => String(x || '').toUpperCase();
// Formule d'appel tirée du représentant de la convention : « Monsieur Louis BOSSON, Directeur des Ressources Humaines Groupe » ->
// « Monsieur le Directeur des Ressources Humaines Groupe » (courriers d'OREOLE) ; sans fonction : « Madame, Monsieur »
const appellation = (representant) => {
  const [nom, ...reste] = String(representant || '').split(',');
  const fonction = reste.join(',').trim();
  if (!fonction) return 'Madame, Monsieur';
  return `${/^\s*(madame|mme)\b/i.test(nom) ? 'Madame la' : 'Monsieur le'} ${fonction}`;
};
// Libellé d'un collège sans son entité : « EXAT AGRICULTURE - CADRES » -> « CADRES »
const collegeSansEntite = (libelle, entite) => {
  const t = String(libelle || '').trim();
  return entite && memeNom(t.slice(0, entite.length), entite) && t.length > entite.length ? t.slice(entite.length).replace(/^\s*-\s*/, '') : t;
};
const natureEncaissement = (v) => `${majuscules(v.Banque || ({ VIREMENT: 'Virement', CHEQUE: 'Chèque', ESPECES: 'Espèces', MOBILE: 'Mobile money', COMPENSATION: 'Compensation' }[v.Mode] || v.Mode))}${v.Reference ? ` N° ${v.Reference}` : ''} du ${dateFr(v.Date)}`;

/** Courrier d'appel à provision au souscripteur, au modèle d'OREOLE (dossier OREOLE ASSURANCE\RAFAS : « COURRIER N°3 APPEL A PROVISION 2026_EXAT »,
    décharge du courrier n°1) : destinataire, objet, tableau ENTITE / ACTES / Nème APPEL A PROVISION (sinistres à payer, honoraires facturés le
    même jour, report à nouveau du dépassement de l'exercice précédent), factures en stock, relevé joint, formules de politesse et signature
    du directeur général ; puis la facture de chaque appel (« FACTURE N°03-REM-MUC/APPRORAFAS-026 », DOIT : entité, collèges, effectif,
    cotisation par famille, total, appel à provision) et le relevé de compte de l'entité (règlements, dépenses de chaque collège mois par
    mois, provision disponible, coût moyen des dépenses mensuelles). Une lettre par entreprise : l'appel de fonds est séparé pour chacune. */
export const imprimerAppel = (convention, fonds, appel) => {
  const cabinet = nomCabinet();
  const jour = jourDe(appel.date_appel) || aujourdhui();
  const nom = (a) => a.entite || convention.souscripteur;
  // Appel de fonds séparé pour chaque entreprise : la lettre ne reprend que les appels de l'entreprise de cet appel
  const lot = (fonds.Appels || []).filter((a) => jourDe(a.date_appel) === jour && memeNom(nom(a), nom(appel)));
  const appels = lot.length ? lot : [appel];
  const rangDe = (a) => Number(a.rang || a.base?.Rang) || 1;
  const rangs = [...new Set(appels.map(rangDe))];
  const rangCommun = rangs.length === 1 ? rangs[0] : null;
  const annee = jourDe(fonds.Exercice.date_effet).slice(0, 4);
  const stock = appels.map((a) => a.base || {}).find((b) => Number(b.FacturesEnStock) > 0);
  // Honoraires et commission facturés à part au souscripteur le jour de l'appel (colonne HONORAIRES du courrier n°1)
  const honorairesDe = (a) => (fonds.Honoraires || []).filter((h) => jourDe(h.date_emission) === jour && h.sur_fonds === false && (!a.entite || memeNom(h.entite, a.entite)))
    .reduce((s, h) => s + (Number(h.montant) || 0), 0);
  const avecHonoraires = appels.some((a) => honorairesDe(a) > 0);
  const lignes = (a) => [
    { actes: `${rangCommun ? '' : `${rangAppel(rangDe(a))} appel : `}${a.base?.Actes || a.objet || 'Sinistres à payer'}`, montant: Number(a.montant) || 0 },
    ...(a.base?.Report ? [{ actes: `Report à nouveau DÉPENSES ${annee} / <b>Solde à fin ${echapper(moisLettre(a.base.Report.Au))}</b> en notre faveur`, montant: Number(a.base.Report.Montant) || 0, html: true }] : []),
  ];
  const totalSinistres = appels.reduce((s, a) => s + lignes(a).reduce((t, l) => t + l.montant, 0), 0);
  const totalHonoraires = appels.reduce((s, a) => s + honorairesDe(a), 0);
  const tableau = `
  <table class="provision">
    <tr><th rowspan="2">ENTITE</th><th rowspan="2">ACTES</th><th colspan="${avecHonoraires ? 2 : 1}">${rangCommun ? `${rangAppel(rangCommun)} ` : ''}APPEL A PROVISION</th></tr>
    <tr><th>SINISTRES A PAYER</th>${avecHonoraires ? '<th>HONORAIRES</th>' : ''}</tr>
    ${appels.map((a) => lignes(a).map((l, i) => `<tr>${i === 0 ? `<td class="c" rowspan="${lignes(a).length}">${echapper(majuscules(nom(a)))}</td>` : ''}
      <td class="c">${l.html ? l.actes : echapper(l.actes)}</td><td class="m c">${montant(l.montant)}</td>
      ${avecHonoraires && i === 0 ? `<td class="m c" rowspan="${lignes(a).length}">${honorairesDe(a) ? montant(honorairesDe(a)) : ''}</td>` : ''}</tr>`).join('')).join('')}
    <tr class="total"><td colspan="2" class="c">TOTAL</td><td class="m c">${montant(totalSinistres)}</td>${avecHonoraires ? `<td class="m c">${montant(totalHonoraires)}</td>` : ''}</tr>
  </table>`;
  const reports = appels.filter((a) => a.base?.Report);
  const paragrapheReport = reports.map((a) => {
    const r = a.base.Report;
    return `<p>Comme vous le constatez, nous sollicitons également la somme de <b>FCFA ${montant(r.Montant)}</b> qui représente le report à nouveau du solde de votre compte${reports.length > 1 ? ` (${echapper(nom(a))})` : ''} dans nos livres à fin ${echapper(moisLettre(r.Au))}.</p>
  <p>En effet, les dépenses consolidées à fin ${echapper(moisLettre(r.Au))} (${dateLongue(r.Du)} au ${dateLongue(r.Au)}) s'élèvent à <b>FCFA ${montant(r.Depenses)}</b>. Nous avons reçu au total la somme de <b>FCFA ${montant(r.Versements)}</b>${r.Mois ? ` sur ${r.Mois} mois` : ''}.</p>
  <p>De ce qui précède, nous avons enregistré donc un dépassement de <b>FCFA ${montant(r.Montant)}</b> en faveur de <b>${echapper(cabinet)}</b>.</p>`;
  }).join('');
  const releves = appels.filter((a) => a.base && a.base.Depenses !== undefined && ((a.base.ReleveColleges || []).length || (a.base.Releve || []).length));
  const signataire = String(parametre('finance.courrier_signataire', 'Yvette DA') || '');
  const fonction = String(parametre('finance.courrier_fonction', 'LE DIRECTEUR GENERAL') || '');
  const formule = appellation(convention.representant);
  const entites = [...new Set(appels.map((a) => majuscules(nom(a))))].join(' ET ');
  const attention = convention.representant ? echapper(convention.representant).replace(',', ',<br/>') : '';
  const lettre = `
  <div class="destinataire">
    <div class="lieu">${echapper(majuscules(villeSignature()))}, le ${dateLongue(jour)}</div>
    <div class="nom">${echapper(majuscules(convention.souscripteur))}</div>
    ${convention.adresse ? `<div class="adresse">${echapper(majuscules(convention.adresse))}</div>` : ''}
    ${attention ? `<div class="attention">A l'attention de ${attention}</div>` : ''}
  </div>
  <table class="objet"><tr><td class="libelle">OBJET</td><td>:</td><td>TRANSMISSION DE FACTURE - ${rangCommun ? `${rangAppel(rangCommun)} ` : ''}APPEL DE PROVISION POUR<br/>SINISTRE À PAYER &amp; HONORAIRES DE GESTION/ <b>RAFAS ${annee}</b><br/>P/C <b>${echapper(entites)}</b></td></tr></table>
  <div class="courrier">
  <p>${echapper(formule)}${formule.includes(',') ? '' : ' ;'}</p>
  <p>Nous vous remercions pour votre confiance placée en la société de courtage en assurances <b>${echapper(majuscules(cabinet))}</b>.</p>
  <p>Nous vous transmettons en annexe de la présente, ${appels.length > 1 ? 'les factures représentant' : 'la facture représentant'} le ${rangCommun ? rangAppel(rangCommun) : ''} acompte des appels à provision en vue du règlement des sinistres et honoraires de gestion du <b>Régime Auto Financé Assurance Santé (RAFAS)</b> au titre de l'exercice <b>${annee}</b> (${dateLongue(fonds.Exercice.date_effet)} au ${dateLongue(fonds.Exercice.date_echeance)}) selon le tableau ci-dessous.</p>
  ${tableau}
  ${paragrapheReport}
  ${stock ? `<p>Nous avons en stock des factures à solder dont le cumul est évalué à <b>FCFA ${montant(stock.FacturesEnStock)}${stock.FacturesEnStockAu ? ` au ${dateLongue(stock.FacturesEnStockAu)}` : ''}</b>.</p>` : ''}
  ${rangCommun === 1 ? `<p>Par ailleurs, nous vous prions de noter que le montant de la provision pour sinistres à payer au titre de l'exercice ${annee} sera renouvelé au besoin selon les dépenses de santé enregistrées.</p>` : ''}
  ${avecHonoraires ? "<p>La facture d'honoraires pourrait également donner lieu à une régularisation car elle est basée sur l'effectif des travailleurs à date.</p>" : ''}
  ${releves.length ? '<p>Nous joignons en annexe le relevé détaillé des dépenses sur la base des provisions déjà reçues.</p>' : ''}
  <p>Nous vous remercions pour toutes les dispositions qui seront prises et pour la célérité dont vous ferez preuve dans le règlement des factures. Celui-ci pourra se faire par tout moyen à votre convenance.</p>
  <p>Nous vous souhaitons bonne réception de la présente et profitons de cette correspondance pour vous réaffirmer notre engagement à toujours vous servir.</p>
  <p>Veuillez agréer, ${echapper(formule)}, nos cordiales salutations.</p>
  <p>PJ : ci-dessus citées</p>
  </div>
  <div class="signataire"><div class="pour">Pour ${echapper(majuscules(cabinet))}</div><div>${echapper(fonction)}</div>${imageSignatureCabinet({ hauteur: '24mm' })}<div>${echapper(signataire)}</div></div>`;
  // Facture de chaque appel, au modèle d'OREOLE : collèges de l'entité, effectif, cotisation annuelle par famille, total, appel à provision
  const facture = (a) => {
    const colleges = a.base?.Colleges?.length ? a.base.Colleges
      : (fonds.Colleges || []).filter((c) => !a.entite || memeNom(c.Entite || entiteCollege(c.Libelle, convention.souscripteur), a.entite))
        .map((c) => ({ Libelle: c.Libelle, Cotisation: c.Cotisation, Familles: c.FamillesApresMouvements ?? c.Familles }));
    const familles = colleges.reduce((s, c) => s + (Number(c.Familles) || 0), 0);
    const prime = (c) => (Number(c.Cotisation) || 0) * (Number(c.Familles) || 0);
    const enfants = Number(convention.enfants_max ?? fonds.Convention?.enfants_max);
    const n = Math.max(colleges.length, 1);
    return `<div class="saut"></div>
  <div class="facture-tete"><div class="numero">FACTURE N°${echapper(a.numero_facture || a.base?.NumeroFacture || a.numero)}</div><div class="doit">DOIT : <b>${echapper(majuscules(nom(a)))}</b></div></div>
  <table class="facture">
    <tr><th style="font-style:normal">DESCRIPTION</th>${colleges.map((c) => `<th>COLLEGE ${echapper(majuscules(collegeSansEntite(c.Libelle, nom(a))))}</th>`).join('')}</tr>
    <tr><td>EFFECTIF</td>${colleges.map((c) => `<td>${montant(c.Familles)}</td>`).join('')}</tr>
    <tr><td>COTISATION ANNUELLE FCFA TTC / FAMILLE${enfants ? ` (M + Mme + ${enfants} Enfants)` : ''}</td>${colleges.map((c) => `<td>${montant(c.Cotisation)}</td>`).join('')}</tr>
    <tr><td>TOTAL PRIME/COLLEGE</td>${colleges.map((c) => `<td>${montant(prime(c))}</td>`).join('')}</tr>
    <tr><td>TOTAL GENERAL TOUT COLLEGE CONFONDU</td><td colspan="${n}" style="font-style:normal">${montant(colleges.reduce((s, c) => s + prime(c), 0))}</td></tr>
    <tr><td class="texte" colspan="${n}"><b>${rangAppel(rangDe(a))} APPEL À PROVISION DU REGIME AUTO FINANCÉ ASSURANCE SANTÉ (RAFAS) ${annee} P/C ${montant(familles)} FAMILLES</b></td><td>${montant(a.montant)}</td></tr>
  </table>
  <div class="courrier">
  <p style="margin-top:22px">En votre règlement par chèque à l'ordre de <b>${echapper(majuscules(cabinet))}</b> de la somme de <b>${echapper(majuscules(numberToFrenchWords(Math.round(Number(a.montant) || 0))))} FRANCS FCFA.</b></p>
  <p>Dans cette attente, nous vous prions d'agréer nos distinguées salutations.</p>
  <p style="text-align:right;margin-top:18px">Fait à ${echapper(villeSignature())}, le ${dateLongue(jour)}</p>
  </div>
  <div class="signataire"><div class="pour">Pour la société</div>${espaceSignatureManuscrite()}</div>`;
  };
  // Relevé de compte de l'entité joint à l'appel, au modèle d'OREOLE (situation arrêtée au jour de l'appel, base gardée avec lui)
  const releveModele = (a) => {
    const b = a.base;
    const reglements = b.Reglements || [];
    const au = b.DernierMois ? finDeMois(b.DernierMois) : dateFr(jour);
    const totalAppels = reglements.reduce((s, r) => s + (Number(r.Montant) || 0), 0);
    const totalEncaisse = reglements.reduce((s, r) => s + (Number(r.Encaisse) || 0), 0);
    const collegesMois = (b.ReleveColleges || []).map((c) => `
    <tr><td class="ombre" colspan="2"><b>${echapper(majuscules(c.Libelle))}</b></td><td colspan="5"></td><td></td></tr>
    ${c.Mois.map((m) => `<tr class="mois"><td class="mois" colspan="7"><i>${moisCourt(m.Mois)}</i></td><td class="m">${b.DernierMois && String(m.Mois) > String(b.DernierMois) ? '' : montant(m.Depenses || 0)}</td></tr>`).join('')}
    <tr class="total"><td colspan="7">TOTAL COLLEGE ${echapper(majuscules(c.Libelle))}</td><td class="m">${montant(c.Total)}</td></tr>`).join('');
    return `<div class="saut"></div>
  <table class="releve">
    <tr><th colspan="8">${echapper(majuscules(nom(a)))}</th></tr>
    <tr><th colspan="8">REGLEMENTS</th></tr>
    <tr><th>LIBELLE</th><th>ENTITE</th><th>N° FACTURE</th><th>Montant de l'appel de fonds</th><th class="ombre">Encaissements</th><th>Nature de l'encaissement</th><th class="ombre">SOLDE</th><th>DEPENSES AU ${au} (Montant remboursé)</th></tr>
    ${reglements.map((r) => `<tr><td class="c"><b>${rangAppel(Number(r.Rang) || 1)} APPEL DE FONDS ${annee}</b></td><td class="c">${echapper(majuscules(r.Entite || nom(a)))}</td><td class="c">${echapper(r.NumeroFacture || r.Numero)}</td>
      <td class="m c">${montant(r.Montant)}</td><td class="m c">${Number(r.Encaisse) ? montant(r.Encaisse) : ''}</td><td class="c">${(r.Versements || []).map((v) => echapper(natureEncaissement(v))).join('<br/>')}</td>
      <td class="m c">${montant((Number(r.Montant) || 0) - (Number(r.Encaisse) || 0))}</td><td></td></tr>`).join('')}
    <tr><th colspan="8">DEPENSES au ${au}</th></tr>
    ${collegesMois}
    <tr class="total"><td colspan="3" class="c">TOTAL GENERAL</td><td class="m">${montant(totalAppels)}</td><td class="m">${montant(totalEncaisse)}</td><td></td><td class="m">${montant(totalAppels - totalEncaisse)}</td><td class="m">${montant(b.Depenses)}</td></tr>
    ${Number(b.HonorairesRegles) ? `<tr><td colspan="4" class="c">HONORAIRES PRÉLEVÉS SUR LA PROVISION</td><td colspan="4" class="m c">${montant(b.HonorairesRegles)}</td></tr>` : ''}
    <tr><td colspan="4" class="rouge">PROVISION DISPONIBLE AU ${au}</td><td colspan="4" class="rouge">${montant(b.Solde)}</td></tr>
    ${b.Rythme ? `<tr><td colspan="4" class="c"><b>NB : Coût moyen des dépenses mensuelles</b><br/>${echapper(moisLettre(b.PremierMois))} à ${echapper(moisLettre(b.DernierMois))}</td><td colspan="4" class="c"><b>${montant(b.Rythme)}</b></td></tr>` : ''}
  </table>
  <div class="signataire">${imageSignatureCabinet({ hauteur: '22mm' })}</div>`;
  };
  // Appel enregistré avant l'évolution du 2026-12-07 : relevé mois par mois des dépenses face aux provisions reçues
  const releve = (a) => (a.base.ReleveColleges ? releveModele(a) : `<div class="saut"></div>
  <h2>Relevé des dépenses sur la base des provisions reçues : ${echapper(nom(a))}</h2>
  <p>Exercice du ${dateFr(fonds.Exercice.date_effet)} au ${dateFr(fonds.Exercice.date_echeance)}, situation au ${dateFr(jour)}.</p>
  <table>
    <tr><th>Mois</th><th>Dépenses du mois</th><th>Dépenses cumulées</th><th>Provisions reçues cumulées</th><th>Honoraires réglés cumulés</th><th>Provision disponible</th></tr>
    ${a.base.Releve.map((m) => `<tr><td>${echapper(m.Libelle)}</td><td class="m">${m.DepensesMois === null ? '-' : montant(m.DepensesMois)}</td><td class="m">${m.Depenses === null ? '-' : montant(m.Depenses)}</td><td class="m">${montant(m.Verse)}</td><td class="m">${montant(m.HonorairesRegles)}</td><td class="m">${montant(m.Provision)}</td></tr>`).join('')}
  </table>`);
  imprimer(`Appel de fonds ${appels.map((a) => a.numero_facture || a.numero).join(' ')}`, `${lettre}${appels.map(facture).join('')}${releves.map(releve).join('')}`);
};

/** Avenant d'incorporation ou de retrait de familles (demande du 2026-11-20) : collège, familles, adhérents et cotisations ajustées. */
export const imprimerMouvement = (convention, fonds, m) => {
  const cabinet = nomCabinet();
  const incorporation = m.Nature === 'INCORPORATION';
  const adherents = (m.Adherents || []).length ? `
  <table>
    <tr><th>Adhérent</th><th>Matricule</th><th>Personnes</th></tr>
    ${m.Adherents.map((a) => `<tr><td>${echapper(a.Nom)}</td><td class="c">${echapper(a.Matricule || '-')}</td><td class="c">${a.Personnes || '-'}</td></tr>`).join('')}
  </table>` : '';
  const corps = `
  <p style="text-align:right">${echapper(villeSignature())}, le ${dateFr(aujourdhui())}</p>
  <p><b>${echapper(convention.souscripteur)}</b><br/>${echapper(convention.adresse)}${convention.representant ? `<br/>À l'attention de ${echapper(convention.representant)}` : ''}</p>
  <div class="titre"><h1>AVENANT ${incorporation ? "D'INCORPORATION" : 'DE RETRAIT'} N° ${echapper(m.Numero)}</h1><div class="sous">Régime autofinancé d'assurance santé (RAFAS)</div>
    <div>Exercice du ${dateFr(fonds.Exercice.date_effet)} au ${dateFr(fonds.Exercice.date_echeance)}</div></div>
  <p>Le présent avenant ${incorporation ? 'incorpore au' : 'retire du'} régime, à compter du <b>${dateFr(m.DateEffet)}</b>, ${m.Familles} famille${m.Familles > 1 ? 's' : ''}${m.Personnes ? ` (${m.Personnes} personne${m.Personnes > 1 ? 's' : ''})` : ''} du collège <b>${echapper(m.College)}</b>. Les prestations sont gérées par ${echapper(convention.gestionnaire)}.</p>
  ${adherents}
  <table>
    <tr><td>Cotisation annuelle par famille</td><td class="m">${montant(m.Cotisation)} F</td></tr>
    <tr><td>Familles ${incorporation ? 'incorporées' : 'retirées'}</td><td class="m">${m.Familles}</td></tr>
    <tr><td>${m.Prorata ? `Part de l'exercice restant à courir` : 'Cotisation annuelle entière'}</td><td class="m">${m.Prorata ? `${(Number(m.Fraction) * 100).toLocaleString('fr-FR', { maximumFractionDigits: 2 })} %` : '100 %'}</td></tr>
    <tr class="total"><td>Cotisations ${incorporation ? 'ajoutées' : 'retirées'}</td><td class="m">${montant(Math.abs(Number(m.Montant)))} F</td></tr>
  </table>
  ${m.Motif ? `<p>Motif : ${echapper(m.Motif)}</p>` : ''}
  <p>Les autres conditions de la convention restent inchangées.</p>
  <div class="signatures"><div>Le souscripteur${espaceSignatureClient({ nom: convention.souscripteur })}</div><div>Pour ${echapper(cabinet)}${espaceSignatureManuscrite()}</div></div>`;
  imprimer(`Avenant ${m.Numero}`, corps);
};

/** Facture de commission de courtage (chiffre d'affaires du cabinet) ou relevé d'honoraires du gestionnaire. */
export const imprimerFacture = (convention, exercice, h) => {
  const cabinet = nomCabinet();
  const courtier = h.beneficiaire === 'COURTIER';
  const corps = `
  <p style="text-align:right">${echapper(villeSignature())}, le ${dateFr(h.date_emission)}</p>
  <p><b>${echapper(convention.souscripteur)}</b><br/>${echapper(convention.adresse)}</p>
  <div class="titre"><h1>${courtier ? 'FACTURE DE COMMISSION DE COURTAGE' : 'HONORAIRES DE GESTION'} N° ${echapper(h.numero)}</h1>
    <div class="sous">Régime autofinancé d'assurance santé (RAFAS)</div><div>${courtier ? echapper(cabinet) : echapper(convention.gestionnaire)}</div></div>
  <table>
    <tr><th>Désignation</th><th>Période</th><th>Base : cotisations</th><th>Taux</th><th>Montant (F CFA)</th></tr>
    <tr><td>${courtier ? 'Commission de courtage' : 'Honoraires de gestion'} sur les cotisations du régime, exercice du ${dateFr(exercice.date_effet)} au ${dateFr(exercice.date_echeance)}</td>
      <td class="c">du ${dateFr(h.periode_du)} au ${dateFr(h.periode_au)}</td><td class="m">${montant(h.base)}</td><td class="c">${taux(h.taux)}</td><td class="m">${montant(h.montant)}</td></tr>
    <tr class="total"><td colspan="4">TOTAL</td><td class="m">${montant(h.montant)}</td></tr>
  </table>
  <p>Arrêté${courtier ? 'e' : 's'} à la somme de ${echapper(numberToFrenchWords(Math.round(Number(h.montant) || 0)))} francs CFA.</p>
  <p>Base : cotisations annuelles par famille de chaque collège de la convention, sur l'ensemble des familles bénéficiant des prestations.</p>
  ${h.date_paiement ? `<p><b>Réglé le ${dateFr(h.date_paiement)}</b>${h.mode ? ` par ${echapper(h.mode.toLowerCase())}` : ''}${h.reference ? `, référence ${echapper(h.reference)}` : ''}.</p>` : ''}
  <div class="signatures"><div></div><div>Pour ${echapper(courtier ? cabinet : convention.gestionnaire)}${courtier ? espaceSignatureManuscrite() : ''}</div></div>`;
  imprimer(`${courtier ? 'Facture de commission' : 'Honoraires'} ${h.numero}`, corps);
};
