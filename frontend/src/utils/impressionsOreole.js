/* =========================================================================
   ORÉOLE SANTÉ : documents du package (sante/oreole.py). Mise en page des imprimés MINENE, chiffres et barème des fichiers
   tarifs, tous réglés dans l'administration ; convention d'assurances au modèle OREOLE « TYM MEDICAL 2026 ».
   Conditions particulières, convention, barème de soins, liste des adhérents, quittance et facture du package, état des cotisations.
   ========================================================================= */
import { oreoleApi } from '../api/endpoints';
import { espaceSignatureClient, espaceSignatureManuscrite, logoCabinetEntete, logoCabinetPied, nomCabinet, parametre, villeSignature } from './parametrage';
import { ouvrirApercuImpression } from './apercuImpression';
import { numberToFrenchWords } from './exportUtils';
import { documentFactureHtml, valeurRenseignee } from './impressionsSante';
import { assuresFamilles } from './assuresDocument';
import { champsCourrier, courrierHtml } from './courrierRenouvellement';

const echapper = (x) => String(x ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const montant = (x) => Math.round(Number(x) || 0).toLocaleString('fr-FR').replace(/[   ]/g, ' ');
const dateFr = (x) => (x ? String(x).slice(0, 10).split('-').reverse().join('/') : '');
const absolue = (chemin) => { try { return new URL(chemin, window.location.origin).href; } catch { return chemin; } };

const STYLES = `
  @page { size: A4 portrait; margin: 10mm 14mm 8mm; }
  * { box-sizing: border-box; }
  body { font-family: 'Arial Narrow', Arial, sans-serif; font-size: 9.5pt; color: #111; margin: 0 auto; max-width: 182mm; }
  .logo { height: 46px; margin-bottom: 12px; }
  .pied { margin-top: 18px; display: flex; gap: 10px; align-items: center; font-size: 6.8pt; color: #333; border-top: 1px solid #999; padding-top: 4px; }
  .pied img { height: 22px; }
  h1 { background: #1e3a5f; color: #fff; text-align: center; font-size: 12pt; padding: 5px 0; margin: 0 0 10px; }
  h2 { font-size: 10pt; margin: 14px 0 6px; text-decoration: underline; }
  table { width: 100%; border-collapse: collapse; }
  td, th { border: 1px solid #666; padding: 3px 6px; font-size: 9pt; vertical-align: top; }
  th { background: #e5edf6; text-align: left; }
  td.m, th.m { text-align: right; white-space: nowrap; font-variant-numeric: tabular-nums; }
  tr.total td { background: #1e3a5f; color: #fff; font-weight: 700; }
  .entete td { border: 1px solid #666; width: 50%; }
  p { margin: 5px 0; text-align: justify; line-height: 1.35; }
  .signatures { display: flex; justify-content: space-between; margin-top: 40px; font-weight: 700; text-decoration: underline; }
  .saut { page-break-before: always; }
`;
const PAYSAGE = `@page { size: A4 landscape; margin: 9mm 10mm 8mm; } body { max-width: 277mm; } td, th { font-size: 8pt; padding: 2px 4px; }`;

const documentHtml = (titre, corps, styles = '') => `<!DOCTYPE html><html lang="fr"><head><meta charset="UTF-8" /><title>${echapper(titre)}</title><style>${STYLES}${styles}</style></head><body>
<img class="logo" src="${absolue(logoCabinetEntete())}" alt="${echapper(nomCabinet())}" />
${corps}
<div class="pied"><img src="${absolue(logoCabinetPied())}" alt="" /><div>${echapper(parametre('documents.mentions_legales', ''))}</div></div>
<script>window.onload = function () { setTimeout(function () { window.print(); }, 400); };</script></body></html>`;

const enTete = (d) => `<table class="entete">
  <tr><td><b>Souscripteur :</b> ${echapper(d.Client)}</td><td><b>Police Santé :</b> ${echapper(d.Produits.Sante.NumeroPolice || `Devis ${d.NumeroDevis}`)}</td></tr>
  <tr><td><b>Période :</b> du ${dateFr(d.DateEffet)} au ${dateFr(d.DateExpiration)}</td><td><b>Familles :</b> ${d.Adherents.length}</td></tr>
</table>`;

const CARENCES = (r) => `<table>
  <tr><td>Maladie et soins dentaires</td><td class="m">${r.Carences.Maladie} mois</td></tr>
  <tr><td>Grossesse et accouchement</td><td class="m">${r.Carences.Maternite} mois</td></tr>
  <tr><td>Prothèses dentaires</td><td class="m">${r.Carences.Protheses} mois</td></tr>
  <tr><td>Lunetterie et optique médicale</td><td class="m">${r.Carences.Optique} mois</td></tr>
  <tr><td>Maladie chronique, si elle survient pour la première fois pendant la période de garantie</td><td class="m">${r.Carences.Chronique} mois</td></tr>
</table>`;

// Familles du contrat couvertes par ce barème (demande du 2026-12-02)
const famillesDuBareme = (d, o) => {
  const n = (d.Adherents || []).filter((a) => a.IdOffre === o.IdOffre).length;
  return `${n} famille${n > 1 ? 's' : ''}`;
};

const bareme = (o, r, d) => `<h2>Barème : cotisation de ${montant(o.Cotisation)} F</h2><table>
  <tr><td><b>Familles concernées par ce barème</b></td><td><b>${famillesDuBareme(d, o)}</b></td></tr>
  <tr><td>Taux de couverture assurance maladie</td><td>${o.SoinsExternes} % soins externes et ${o.Hospitalisation} % frais d'hospitalisation</td></tr>
  ${o.CapitalIA ? `<tr><td>Capital Individuelle Accidents, décès et invalidité permanente totale</td><td>${montant(o.CapitalIA)} F CFA</td></tr>` : ''}
  ${o.CapitalAFA ? `<tr><td>Capital Assistance funéraire</td><td>${montant(o.CapitalAFA)} F CFA</td></tr>` : ''}
  <tr><td>Étendue territoriale</td><td>Côte d'Ivoire exclusivement</td></tr>
  <tr><th colspan="2">Plafonds de remboursement</th></tr>
  <tr><td>Frais de chambre en hospitalisation</td><td>${montant(o.Chambre)} F CFA par jour</td></tr>
  <tr><td>Frais de transport en ambulance ou SAMU</td><td>${montant(o.Ambulance)} F CFA par cas sur accord préalable</td></tr>
  <tr><td>Frais d'accouchement simple normal</td><td>${montant(o.AccouchementSimple)} F CFA par cas</td></tr>
  <tr><td>Frais d'accouchement gémellaire normal</td><td>${montant(o.AccouchementGemellaire)} F CFA par cas</td></tr>
  <tr><td>Frais d'accouchement par voie chirurgicale</td><td>${montant(o.AccouchementChirurgical)} F CFA par cas</td></tr>
  <tr><td>Forfait accouchement hors structure privée</td><td>${montant(o.AccouchementHorsStructure)} F CFA par cas</td></tr>
  <tr><td>Frais d'optique</td><td>${montant(o.OptiqueAdulte)} F CFA par adulte et ${montant(o.OptiqueEnfant)} F CFA par enfant, tous les 2 ans</td></tr>
  <tr><td>Frais de soins et de prothèse dentaire</td><td>${montant(o.Dentaire)} F CFA par an et par personne, avec accord pour les prothèses</td></tr>
  <tr><td><b>Plafond annuel</b>, par famille, toutes prestations confondues</td><td><b>${montant(o.Plafond)} F CFA</b></td></tr>
  <tr><td>Quota d'alerte automatique</td><td>À partir du ${r.AlerteBons}e bon de prise en charge ; à partir de ${montant(r.AlertePharmacie)} F CFA de frais pharmaceutiques</td></tr>
</table>`;

const offresDu = (d, offres) => {
  const ids = [...new Set(d.Adherents.map((a) => a.IdOffre))];
  return ids.map((id) => offres.find((o) => o.IdOffre === id)).filter(Boolean);
};

// Clause réglable de la convention (Réglages Oreole Santé, onglet « Conditions particulières ») : un paragraphe par ligne
const clause = (texte, style = '') => String(texte || '').split(/\r?\n/).map((l) => l.trim()).filter(Boolean)
  .map((l, i) => `<p${style && i === 0 ? ` style="${style}"` : ''}>${echapper(l)}</p>`).join('');

// Contrat à plusieurs formules : familles, personnes et cotisation de chacune (demande du 2026-11-30)
const formulesDuContrat = (d, offres) => {
  const parOffre = new Map();
  d.Adherents.forEach((a) => {
    const f = parOffre.get(a.IdOffre) || { familles: 0, personnes: 0, cotisation: 0, libelle: a.Offre };
    f.familles += 1;
    f.personnes += Number(a.Personnes) || 1 + (a.Ayants || []).length;
    f.cotisation += Number(a.Cotisation) || 0;
    parOffre.set(a.IdOffre, f);
  });
  if (parOffre.size < 2) return '';
  const lignes = [...parOffre.entries()].map(([id, f]) => ({ ...f, offre: offres.find((o) => o.IdOffre === id) }))
    .sort((a, b) => (Number(a.offre?.Cotisation) || 0) - (Number(b.offre?.Cotisation) || 0));
  const libelle = (l) => (l.offre
    ? `Cotisation de ${montant(l.offre.Cotisation)} F : ${l.offre.SoinsExternes} % soins externes, ${l.offre.Hospitalisation} % hospitalisation`
    : echapper(l.libelle));
  const total = (cle) => lignes.reduce((s, l) => s + l[cle], 0);
  return `<h2>Formules du contrat</h2>
  <table>
    <tr><th>Formule</th><th class="m">Familles</th><th class="m">Personnes</th><th class="m">Cotisation annuelle</th></tr>
    ${lignes.map((l) => `<tr><td>${libelle(l)}</td><td class="m">${l.familles}</td><td class="m">${l.personnes}</td><td class="m">${montant(l.cotisation)}</td></tr>`).join('')}
    <tr class="total"><td>Total</td><td class="m">${total('familles')}</td><td class="m">${total('personnes')}</td><td class="m">${montant(total('cotisation'))}</td></tr>
  </table>`;
};

const documentCP = (d, offres, r) => documentHtml('Conditions particulières Oreole Santé', `
  <h1>CONDITIONS PARTICULIÈRES : OREOLE SANTÉ</h1>
  ${enTete(d)}
  <h2>Contenu du package</h2>
  <table>
    <tr><th>Assurance</th><th>Compagnie</th><th>Police</th><th class="m">Cotisation TTC</th></tr>
    <tr><td>Santé, gestionnaire ${echapper(r.Gestionnaire)}</td><td>${echapper(d.Produits.Sante.Compagnie)}</td><td>${echapper(d.Produits.Sante.NumeroPolice || '-')}</td><td class="m">${montant(d.Totaux.PartSante)}</td></tr>
    ${d.Produits.IA ? `<tr><td>Individuelle Accidents</td><td>${echapper(d.Produits.IA.Compagnie)}</td><td>${echapper(d.Produits.IA.NumeroPolice || '-')}</td><td class="m">${montant(d.Totaux.PartIA)}</td></tr>` : ''}
    ${d.Produits.AFA ? `<tr><td>Assistance funéraire</td><td>${echapper(d.Produits.AFA.Compagnie)}</td><td>${echapper(d.Produits.AFA.NumeroPolice || '-')}</td><td class="m">${montant(d.Totaux.PartAFA)}</td></tr>` : ''}
    <tr class="total"><td colspan="3">Cotisation totale</td><td class="m">${montant(d.Totaux.Cotisation)}</td></tr>
  </table>
  ${formulesDuContrat(d, offres)}
  ${clause(r.TexteCouverture)}
  ${clause(r.TexteReserve)}
  <h2>Délais de carence</h2>
  ${CARENCES(r)}
  ${offresDu(d, offres).map((o, i) => `<div class="${i === 0 ? 'saut' : ''}">${bareme(o, r, d)}</div>`).join('')}
  ${clause(r.TexteAnnexes, 'margin-top:14px')}
  <p>Fait à ${echapper(villeSignature())}, le ${dateFr(d.DateEmission)}</p>
  <div class="signatures"><span>Le Souscripteur${espaceSignatureClient({ nom: d.Client })}</span><span>Pour ${echapper(nomCabinet())}${espaceSignatureManuscrite()}</span></div>
`);

const documentBareme = (d, offres, r) => documentHtml('Barème de soins Oreole Santé', `
  <h1>BARÈME DE SOINS : OREOLE SANTÉ</h1>
  ${enTete(d)}
  ${offresDu(d, offres).map((o) => bareme(o, r, d)).join('')}
  <h2>Délais de carence</h2>
  ${CARENCES(r)}
`);

const documentListe = (d) => documentHtml('Liste des adhérents Oreole Santé', `
  <h1>LISTE DES ADHÉRENTS : OREOLE SANTÉ</h1>
  ${enTete(d)}
  <table style="margin-top:8px">
    <tr><th>N°</th><th>Matricule</th><th>Noms et prénoms</th><th>Date de naissance</th><th class="m">Prime</th></tr>
    ${d.Adherents.map((a, i) => `<tr><td>${i + 1}</td><td>${echapper(a.Matricule)}</td><td>${echapper(`${a.Nom} ${a.Prenoms}`.trim())}${(a.Ayants || []).map((x) => `<br /><small>${x.Lien === 'C' ? 'Conjoint' : 'Enfant'} : ${echapper(`${x.Nom} ${x.Prenoms}`.trim())}${x.DateNaissance ? `, ${dateFr(x.DateNaissance)}` : ''}</small>`).join('')}</td><td>${dateFr(a.DateNaissance)}</td><td class="m">${montant(a.Cotisation)}</td></tr>`).join('')}
    <tr class="total"><td colspan="4">Total : ${d.Adherents.length} adhérent${d.Adherents.length > 1 ? 's' : ''}</td><td class="m">${montant(d.Adherents.reduce((t, a) => t + (a.Cotisation || 0), 0))}</td></tr>
  </table>
`);

const lignesPackage = (d) => `
    <tr><th>Désignation</th><th>Compagnie</th><th>Police ou devis</th><th class="m">Montant TTC</th></tr>
    <tr><td>Cotisation Santé</td><td>${echapper(d.Produits.Sante.Compagnie)}</td><td>${echapper(d.Produits.Sante.NumeroPolice || d.Produits.Sante.NumeroDevis)}</td><td class="m">${montant(d.Totaux.PartSante)}</td></tr>
    ${d.Produits.IA ? `<tr><td>Individuelle Accidents</td><td>${echapper(d.Produits.IA.Compagnie)}</td><td>${echapper(d.Produits.IA.NumeroPolice || d.Produits.IA.NumeroDevis)}</td><td class="m">${montant(d.Totaux.PartIA)}</td></tr>` : ''}
    ${d.Produits.AFA ? `<tr><td>Assistance funéraire</td><td>${echapper(d.Produits.AFA.Compagnie)}</td><td>${echapper(d.Produits.AFA.NumeroPolice || d.Produits.AFA.NumeroDevis)}</td><td class="m">${montant(d.Totaux.PartAFA)}</td></tr>` : ''}`;

// Une seule quittance pour le client, au numéro de la police Santé : le règlement commun solde les trois polices
const documentQuittance = (d) => {
  const encaisse = ['Sante', 'IA', 'AFA'].reduce((total, p) => total + (d.Produits[p]?.Encaisse || 0), 0);
  return documentHtml('Quittance Oreole Santé', `
  <h1>QUITTANCE DE PRIME N° ${echapper(d.Produits.Sante.NumeroQuittance)} : OREOLE SANTÉ</h1>
  ${enTete(d)}
  <table style="margin-top:8px">
    ${lignesPackage(d)}
    <tr class="total"><td colspan="3">Prime totale</td><td class="m">${montant(d.Totaux.Cotisation)} F CFA</td></tr>
    <tr><td colspan="3">Déjà encaissé</td><td class="m">${montant(encaisse)} F CFA</td></tr>
    <tr class="total"><td colspan="3">Reste à payer</td><td class="m">${montant(d.Totaux.ResteAEncaisser)} F CFA</td></tr>
  </table>
  <p style="margin-top:10px">Arrêtée la présente quittance à la somme de <b>${echapper(numberToFrenchWords(Math.round(d.Totaux.Cotisation)))} francs CFA</b>.</p>
  <p>Fait à ${echapper(villeSignature())}, le ${dateFr(d.DateEmission)}</p>
  <div class="signatures"><span></span><span>Pour ${echapper(nomCabinet())}${espaceSignatureManuscrite()}</span></div>
`);
};

// Facture du package au modèle de la facture MINENE (demande du 2026-11-30) : souscripteur et assuré principal, polices des
// trois assurances, effectif, primes par assurance, encaissement, solde et montant en lettres.
const coordonnees = (c) => {
  if (!c) return '';
  const telephones = [valeurRenseignee(c.Mobile), valeurRenseignee(c.Telephone)].filter(Boolean).filter((t, i, l) => l.indexOf(t) === i).join(' / ');
  // Pas de profession, comme sur le modèle de facture MINENE (« AUTRE PROFESSION », valeur de remplissage des fiches, retirée le 2026-11-30)
  return [
    c.Nom && `<b>${echapper(c.Nom)}</b>`,
    valeurRenseignee(c.Adresse) && echapper(c.Adresse),
    telephones && `Tél. : ${echapper(telephones)}`,
    valeurRenseignee(c.Email) && echapper(c.Email),
  ].filter(Boolean).join('<br/>');
};
const enumeration = (l) => (l.length > 1 ? `${l.slice(0, -1).join(', ')} ET ${l[l.length - 1]}` : l[0]);

const documentFacture = (d, offres, r) => {
  const f = d.Facture || {};
  const { Sante: sante, IA: ia, AFA: afa } = d.Produits;
  const contrat = Boolean(sante.NumeroPolice);
  const total = Number(d.Totaux.Cotisation) || 0;
  const encaisse = contrat ? Number(f.Encaisse) || 0 : 0;
  const solde = contrat ? Number(d.Totaux.ResteAEncaisser) || 0 : total;
  // Familles facturées par ce devis, d'après leur complément : cotisation entière d'une nouvelle famille ; supplément d'enfants
  // et cartes (part Santé seule) d'un ajout d'ayants droit ; 0 pour une famille recopiée par une incorporation
  const facturees = d.Adherents.filter((a) => Number(a.Complement) > 0).map((a) => {
    const entiere = Math.abs(Number(a.Complement) - Number(a.Cotisation)) < 1;
    return {
      nom: `${a.Nom} ${a.Prenoms || ''}`.trim(), personnes: Number(a.Personnes) || 1 + (a.Ayants || []).length, total: Number(a.Complement),
      sante: entiere ? a.PartSante : a.Complement, ia: entiere ? a.PartIA : 0, afa: entiere ? a.PartAFA : 0,
    };
  });
  const familles = facturees.length && Math.abs(facturees.reduce((s, x) => s + x.total, 0) - total) < facturees.length ? facturees : null;
  const adherents = familles ? familles.length : d.Adherents.length;
  const personnes = familles ? familles.reduce((s, x) => s + x.personnes, 0) : d.Adherents.reduce((s, a) => s + (Number(a.Personnes) || 1), 0);
  const souscripteur = coordonnees(f.Souscripteur) || `<b>${echapper(d.Client)}</b>`;
  // Assuré de l'en-tête, sinon les familles facturées quand elles ne sont pas celle du souscripteur (contrat de groupe)
  const couverts = f.Assure ? null : assuresFamilles(familles
    ? familles.map((x) => ({ nom: x.nom, personnes: x.personnes }))
    : d.Adherents.map((a) => ({ nom: `${a.Nom} ${a.Prenoms || ''}`.trim(), personnes: Number(a.Personnes) || 1 })), d.Client || f.Souscripteur?.Nom);
  const assure = coordonnees(f.Assure)
    || (couverts ? [`<b>${echapper(couverts.nom)}</b>`, couverts.detail && echapper(couverts.detail)].filter(Boolean).join('<br/>') : souscripteur);
  const numero = f.Numero || sante.NumeroPolice || d.NumeroDevis;
  const police = (produit) => (!produit ? 'Non souscrite' : echapper(produit.NumeroPolice || 'À émettre'));
  const effectif = `${adherents} adhérent${adherents > 1 ? 's' : ''}, ${personnes} assuré${personnes > 1 ? 's' : ''}`;
  const tableFamilles = familles && familles.length > 1 ? `
    <table class="fm-familles">
      <tr><th>Adhérent</th><th>Assurés</th><th>Prime TTC Santé</th>${ia ? '<th>Prime TTC IA</th>' : ''}${afa ? '<th>Prime TTC AFA</th>' : ''}<th>Prime totale TTC</th></tr>
      ${familles.map((x) => `<tr><td>${echapper(x.nom)}</td><td class="m">${x.personnes}</td><td class="m">${montant(x.sante)}</td>
        ${ia ? `<td class="m">${montant(x.ia)}</td>` : ''}${afa ? `<td class="m">${montant(x.afa)}</td>` : ''}<td class="m"><b>${montant(x.total)}</b></td></tr>`).join('')}
    </table>` : '';
  return documentFactureHtml(`Facture Oreole Santé ${numero}`, `
    <div class="fm-titre">FACTURE OREOLE SANTÉ N° ${echapper(numero)}</div>
    <div class="fm-objet">OREOLE SANTÉ : ${enumeration(['SANTÉ', ia && 'INDIVIDUELLE ACCIDENTS', afa && 'ASSISTANCE FUNÉRAIRE'].filter(Boolean))}</div>
    ${contrat ? '' : `<div class="fm-proforma">Facture proforma du devis N° ${echapper(d.NumeroDevis)}, non encore confirmé en contrat</div>`}
    ${contrat && d.Acte === 'INC' ? `<div class="fm-proforma">Avenant d'incorporation à effet du ${dateFr(d.DateEffet)}</div>` : ''}
    <table class="fm-table">
      <colgroup><col style="width:20%"/><col style="width:16%"/><col style="width:16%"/><col style="width:16%"/><col style="width:16%"/><col style="width:16%"/></colgroup>
      <tr><td class="cie" colspan="6">Gestionnaire Santé : <b>${echapper(r?.Gestionnaire || sante.Compagnie)}</b>${ia ? ` &nbsp;·&nbsp; IA : <b>${echapper(ia.Compagnie)}</b>` : ''}${afa ? ` &nbsp;·&nbsp; AFA : <b>${echapper(afa.Compagnie)}</b>` : ''} &nbsp;·&nbsp; Intermédiaire : <b>${echapper(nomCabinet())}</b></td></tr>
      <tr><th colspan="3">SOUSCRIPTEUR</th><th colspan="3">${couverts?.groupe ? 'ASSURÉS' : 'ASSURÉ PRINCIPAL'}</th></tr>
      <tr><td class="pers" colspan="3">${souscripteur}</td><td class="pers" colspan="3">${assure}</td></tr>
      <tr><th>${contrat ? 'Police Santé' : 'Devis Santé'}</th><th>Police IA</th><th>Police AFA</th><th>Effet</th><th>Échéance</th><th>Effectif</th></tr>
      <tr><td class="v">${echapper(sante.NumeroPolice || d.NumeroDevis)}</td><td class="v">${police(ia)}</td><td class="v">${police(afa)}</td>
        <td class="v">${dateFr(d.DateEffet)}</td><td class="v">${dateFr(d.DateExpiration)}</td><td class="v">${adherents} adh. / ${personnes} ass.</td></tr>
    </table>
    ${tableFamilles}
    <table class="fm-recap">
      <tr class="titre"><td colspan="2">OREOLE SANTÉ : ${effectif}</td></tr>
      <tr><td>Prime TTC Santé</td><td class="m">${montant(d.Totaux.PartSante)}</td></tr>
      ${ia ? `<tr><td>Prime TTC Individuelle Accidents</td><td class="m">${montant(d.Totaux.PartIA)}</td></tr>` : ''}
      ${afa ? `<tr><td>Prime TTC Assistance funéraire</td><td class="m">${montant(d.Totaux.PartAFA)}</td></tr>` : ''}
      <tr class="titre"><td>PRIME TOTALE TTC</td><td class="m">${montant(total)}</td></tr>
      <tr><td>Encaissement</td><td class="m">${montant(encaisse)}</td></tr>
      <tr class="solde"><td>Solde à payer</td><td class="m">${montant(solde)}</td></tr>
    </table>
    <div class="fm-texte">Arrêtée la présente facture à la somme de <b>${echapper(numberToFrenchWords(Math.round(total)))} FRANCS CFA</b> (${montant(total)} F CFA)${solde > 0 && solde !== total ? `, dont <b>${montant(solde)} F CFA</b> restant à régler` : solde <= 0 ? ', entièrement réglée' : ''}.</div>
    ${f.Nature ? `<div class="fm-texte">Encaissements : ${echapper(f.Nature)}.</div>` : ''}
    <div class="fm-cima">Conformément à l'article 13 du Code CIMA, la prise d'effet des garanties est subordonnée au paiement intégral de la prime.</div>
    <div class="fm-texte">Dans cette attente, nous vous prions d'agréer, nos distinguées salutations.</div>
    <div class="fm-fait">Fait à ${echapper(villeSignature())}, le ${dateFr(f.DateEmission || d.DateEmission) || new Date().toLocaleDateString('fr-FR')}</div>
    <div class="fm-signe">Pour la société${espaceSignatureManuscrite()}</div>`);
};

const documentCotisations = (d) => documentHtml('État des cotisations Oreole Santé', `
  <h1>ÉTAT DES COTISATIONS : OREOLE SANTÉ</h1>
  ${enTete(d)}
  <table style="margin-top:8px">
    <tr><th>N°</th><th>Matricule</th><th>Noms et prénoms</th><th>Naissance</th><th class="m">Cotisation</th><th class="m">Part Santé</th><th class="m">IA</th><th class="m">AFA</th><th class="m">Prime HT</th><th class="m">Accessoires</th><th class="m">Chargement sinistres</th></tr>
    ${d.Adherents.map((a, i) => `<tr><td>${i + 1}</td><td>${echapper(a.Matricule)}</td><td>${echapper(`${a.Nom} ${a.Prenoms}`.trim())}</td><td>${dateFr(a.DateNaissance)}</td><td class="m">${montant(a.Cotisation)}</td><td class="m">${montant(a.PartSante)}</td><td class="m">${montant(a.PartIA)}</td><td class="m">${montant(a.PartAFA)}</td><td class="m">${montant(a.PrimeHt)}</td><td class="m">${montant(a.Accessoires)}</td><td class="m">${montant(a.FraisCourtiers)}</td></tr>`).join('')}
    <tr class="total"><td colspan="4">Total : ${d.Adherents.length} familles</td>${['Cotisation', 'PartSante', 'PartIA', 'PartAFA', 'PrimeHt', 'Accessoires', 'FraisCourtiers'].map((c) => `<td class="m">${montant(d.Adherents.reduce((t, a) => t + (a[c] || 0), 0))}</td>`).join('')}</tr>
  </table>
  <p style="margin-top:8px">Commission OREOLE ${d.TauxHonoraires.Cabinet} % : <b>${montant(d.Totaux.HonoraireCabinet)} F</b>. Honoraires MCI ${d.TauxHonoraires.Gestionnaire} % : <b>${montant(d.Totaux.HonoraireGestionnaire)} F</b>.${d.Totaux.Apporteurs ? ` Apporteurs d'affaires : <b>${montant(d.Totaux.Apporteurs)} F</b>.` : ''} Provision pour dépenses de santé : <b>${montant(d.Totaux.Provision)} F</b>.</p>
`, PAYSAGE);

// Courrier de renouvellement joint au devis REN (modèle OREOLE « COURRIER DE RENOUVELLEMENT 2027 », revu le 2026-12-01) :
// mise en page commune aux courriers MINENE et « plusieurs contrats » (courrierRenouvellement.js), textes réglables
// (Réglages Oreole Santé, onglet « Courrier de renouvellement ») renvoyés par les référentiels.
const documentCourrier = (d, offres, r) => {
  const textes = r.Courrier || {};
  const souscripteur = d.Facture?.Souscripteur || null;
  const champs = champsCourrier({ dateEffet: d.DateEffet, delai: textes.DelaiConsommations, moisDepenses: textes.MoisDepenses, souscripteur });
  const familles = d.Adherents || [];
  const pourCompte = familles.length === 1 ? `Famille ${`${familles[0].Nom} ${familles[0].Prenoms || ''}`.trim()}` : `${familles.length} familles`;
  return courrierHtml({ titre: `Courrier de renouvellement Oreole Santé ${champs.annee}`, textes, champs, souscripteur, nomRepli: d.Client, pourCompte });
};

// Convention d'assurances au modèle OREOLE « TYM MEDICAL 2026 » (déposé le 2026-12-03) : contrat de base, clauses (réglables :
// Réglages Oreole Santé, onglet « Convention d'assurances »), prime annuelle, annexe I barème de soins, annexe II clause
// d'ajustement S/P (barème des statistiques de renouvellement), annexe III liste des assurés. Période, carences, effectif,
// surprimes d'âge et prime sont calculés ; la décomposition de la prime reprend les montants enregistrés des trois polices
// (Santé : cotisation sans taxe ; IA et AFA : accessoires et taxes de leur devis).
const STYLES_CONVENTION = `
  h1.convention { font-size: 13pt; letter-spacing: 0.04em; }
  .produits { text-align: center; font-weight: 700; font-size: 9.5pt; margin: -4px 0 12px; color: #1e3a5f; }
  h2.clause { text-decoration: none; text-transform: uppercase; color: #1e3a5f; border-bottom: 1px solid #1e3a5f; padding-bottom: 2px; }
  ul { margin: 3px 0 6px 18px; padding: 0; } li { margin: 2px 0; text-align: justify; line-height: 1.35; }
  .base td { width: auto; }
  td.c, th.c { text-align: center; }
  .annexe { page-break-before: always; }
`;
const LIENS = { A: 'Assuré', C: 'Conjoint(e)', E: 'Enfant' };
const remplirChamps = (texte, champs) => String(texte || '').replace(/\{(\w+)\}/g, (m, cle) => (cle in champs ? champs[cle] : m));
const texteClause = (texte, champs) => {
  const lignes = String(texte || '').split(/\r?\n/).map((l) => l.trim()).filter(Boolean)
    // Ligne citant une police absente du package (IA ou AFA non souscrite) : retirée
    .filter((l) => !(l.match(/\{compagnie_(ia|afa)\}/g) || []).some((c) => !champs[c.slice(1, -1)]));
  let html = '';
  let puces = [];
  const fermer = () => { if (puces.length) { html += `<ul>${puces.join('')}</ul>`; puces = []; } };
  lignes.forEach((l) => {
    const t = echapper(remplirChamps(l, champs));
    if (/^- /.test(l)) puces.push(`<li>${t.replace(/^- /, '')}</li>`);
    else { fermer(); html += `<p>${t}</p>`; }
  });
  fermer();
  return html;
};
const moisEntre = (debut, fin) => {
  if (!debut || !fin) return 12;
  const a = new Date(`${String(debut).slice(0, 10)}T00:00:00`);
  const b = new Date(`${String(fin).slice(0, 10)}T00:00:00`);
  b.setDate(b.getDate() + 1);
  return Math.max(1, Math.round((b.getFullYear() - a.getFullYear()) * 12 + b.getMonth() - a.getMonth() + (b.getDate() - a.getDate()) / 30));
};

const documentConvention = (d, offres, r) => {
  const { Sante: sante, IA: ia, AFA: afa } = d.Produits;
  const clauses = Object.fromEntries((r.Convention || []).map((c) => [c.Cle, c]));
  const champs = { cabinet: nomCabinet(), gestionnaire: r.Gestionnaire || sante.Compagnie, compagnie_ia: ia?.Compagnie || '', compagnie_afa: afa?.Compagnie || '' };
  const section = (cle, titre, avant = '', apres = '') => {
    const c = clauses[cle];
    return `<h2 class="clause">${echapper(titre || c?.Titre || '')}</h2>${avant}${c ? texteClause(c.Texte, champs) : ''}${apres}`;
  };
  const annee = String(d.DateEffet || '').slice(0, 4) || new Date().getFullYear();
  const personnes = d.Adherents.reduce((s, a) => s + (Number(a.Personnes) || 1 + (a.Ayants || []).length), 0);
  const formules = offresDu(d, offres);
  const souscripteur = d.Facture?.Souscripteur || {};
  // Décomposition de la prime : accessoires et taxes des polices IA et AFA, le reste en prime nette
  const accessoires = [ia, afa].reduce((s, p) => s + (Number(p?.Accessoire) || 0), 0);
  const taxe = [ia, afa].reduce((s, p) => s + (Number(p?.Taxe) || 0), 0);
  const ttc = Number(d.Totaux.Cotisation) || 0;
  const tablePrime = `<table style="margin-top:6px"><tr><th class="c">PRIME NETTE</th><th class="c">ACCESSOIRES</th><th class="c">TAXES</th><th class="c">PRIME TTC</th></tr>
    <tr><td class="c">${montant(ttc - accessoires - taxe)}</td><td class="c">${montant(accessoires)}</td><td class="c">${montant(taxe)}</td><td class="c"><b>${montant(ttc)}</b></td></tr></table>`;
  const carences = `<ul>
    <li>${r.Carences.Maladie} mois pour la maladie et les soins dentaires ;</li>
    <li>${r.Carences.Maternite} mois pour les frais de grossesse et d'accouchement ;</li>
    <li>${r.Carences.Protheses} mois pour les frais de prothèses dentaires ;</li>
    <li>${r.Carences.Optique} mois pour les frais de lunetterie et d'optique médicale ;</li>
    <li>${r.Carences.Chronique} mois pour toute maladie chronique, si elle survient pour la première fois pendant la période de garantie.</li></ul>`;
  const surprimesAge = `<p>À titre exceptionnel, et sous réserve des informations fournies dans le bulletin d'adhésion, les personnes âgées de ${r.Age1Debut} ans et plus pourraient bénéficier d'une couverture maladie moyennant une surprime d'âge définie comme suit :</p>
    <ul><li>de ${r.Age1Debut} à ${Number(r.Age2Debut) - 1} ans : ${r.Age1Taux} % de surprime d'âge ;</li><li>de ${r.Age2Debut} à ${r.AgeMax} ans : ${r.Age2Taux} % de surprime d'âge.</li></ul>`;
  const tranchesSP = (r.BaremeAjustement || []).map((t) => `<tr><td>${t.A === null ? `au-delà de ${t.De} %` : `de ${t.De} à ${t.A} %`}</td><td>${Number(t.Taux) ? `${t.Taux} % de majoration` : 'Maintien de la prime'}</td></tr>`).join('');
  const cotisationFormule = (id) => { const o = offres.find((x) => x.IdOffre === id); return o ? montant(o.Cotisation) : ''; };
  const assures = d.Adherents.flatMap((a) => [
    { code: a.Matricule, matricule: a.Matricule, nom: a.Nom, prenoms: a.Prenoms, sexe: a.Sexe, lien: 'A', naissance: a.DateNaissance, formule: cotisationFormule(a.IdOffre) },
    ...(a.Ayants || []).map((x) => ({ code: a.Matricule, matricule: x.Matricule, nom: x.Nom, prenoms: x.Prenoms, sexe: x.Sexe, lien: x.Lien, naissance: x.DateNaissance, formule: cotisationFormule(a.IdOffre) })),
  ]);

  return documentHtml(`Convention d'assurances Oreole Santé ${annee}`, `
  <h1 class="convention">CONVENTION D'ASSURANCES ${echapper(annee)}</h1>
  <div class="produits">${['SANTÉ', ia && 'INDIVIDUELLE ACCIDENTS GROUPE', afa && 'ASSISTANCE FUNÉRAIRES'].filter(Boolean).join(' · ')}</div>
  <h2 class="clause">Contrat de base</h2>
  <table class="base">
    <tr><th>Souscripteur</th><td>${echapper(d.Client)}</td><th>Période de couverture</th><td>du ${dateFr(d.DateEffet)} au ${dateFr(d.DateExpiration)}</td></tr>
    <tr><th>Adresse postale</th><td>${echapper(valeurRenseignee(souscripteur.Adresse) || '')}</td><th>Intermédiaire</th><td>${d.IdApporteur ? "Apporteur d'affaires" : 'Direct'}</td></tr>
    <tr><th>N° client</th><td>${echapper(d.IdClient)}</td><th>Formule${formules.length > 1 ? 's' : ''}</th><td>${formules.map((o) => `Cotisation de ${montant(o.Cotisation)} F`).join('<br/>')}</td></tr>
    <tr><th>Nature du risque</th><td>Micro-assurance</td><th>Taux de couverture</th><td>${formules.map((o) => `${o.SoinsExternes} % soins externes et ${o.Hospitalisation} % hospitalisation`).join('<br/>')}</td></tr>
    <tr><th>Numéro de police</th><td colspan="3">${echapper(sante.NumeroPolice || `Devis ${d.NumeroDevis}`)}${ia?.NumeroPolice ? ` · IA ${echapper(ia.NumeroPolice)}` : ''}${afa?.NumeroPolice ? ` · AFA ${echapper(afa.NumeroPolice)}` : ''}</td></tr>
  </table>
  ${tablePrime}
  ${section('objet')}
  ${section('duree', '', `<p>Le présent contrat est souscrit pour une période de ${moisEntre(d.DateEffet, d.DateExpiration)} mois allant du ${dateFr(d.DateEffet)} au ${dateFr(d.DateExpiration)} à minuit (heure GMT).</p>`)}
  ${section('gestion')}
  ${section('carence', '', `<p>À la souscription du contrat, dans le cadre de la surveillance du portefeuille, il sera appliqué un délai de carence selon les informations ci-après :</p>${carences}`)}
  ${section('etendue')}
  <h2 class="clause">Taux, plafond et base de remboursement</h2><p>Voir annexe I.</p>
  ${section('effectif', '', `<p>Les bénéficiaires des garanties du contrat sont nommément désignés sur les états exhaustifs joints (annexe III). À la date de souscription du contrat, l'effectif assuré est de ${d.Adherents.length} famille${d.Adherents.length > 1 ? 's' : ''}${personnes > d.Adherents.length ? ` et ${personnes} personnes` : ''}.</p>`, surprimesAge)}
  ${['tiers_payant', 'mouvements', 'accouchement', 'entente', 'exclusion', 'presentation', 'contestation', 'renouvellement', 'suspension', 'suppression', 'desistement'].map((cle) => section(cle)).join('')}
  <h2 class="clause">Prime annuelle F CFA TTC</h2>
  <p>Les garanties du présent contrat sont accordées moyennant le paiement de la prime annuelle forfaitaire totale de <b>${montant(ttc)} F CFA TTC</b> (${echapper(numberToFrenchWords(Math.round(ttc)))} francs CFA), selon le détail ci-après :</p>
  ${tablePrime}
  ${section('reglement')}
  <p style="margin-top:12px">Fait à ${echapper(villeSignature())}, le ${dateFr(d.DateEmission) || new Date().toLocaleDateString('fr-FR')}</p>
  <div class="signatures"><span>Le Souscripteur${espaceSignatureClient({ nom: d.Client })}</span><span>Pour ${echapper(nomCabinet())}${espaceSignatureManuscrite()}</span></div>

  <div class="annexe"><h1>ANNEXE I : TAUX, PLAFOND ET BASE DE REMBOURSEMENT</h1>
  ${formules.map((o) => bareme(o, r, d)).join('')}
  <h2>Délais de carence</h2>${CARENCES(r)}</div>

  <div class="annexe"><h1>ANNEXE II : CLAUSE D'AJUSTEMENT APPLICABLE AUX CONTRATS MICRO-ASSURANCE</h1>
  ${clauses.ajustement ? texteClause(clauses.ajustement.Texte, champs) : ''}
  <p>Cet ajustement est effectué sur les bases suivantes :</p>
  <table style="margin:6px 0 8px"><tr><th>Rapport S/P</th><th>Pourcentage d'ajustement</th></tr>${tranchesSP}</table>
  ${clauses.ajustement_suite ? texteClause(clauses.ajustement_suite.Texte, champs) : ''}</div>

  <div class="annexe"><h1>ANNEXE III : LISTE DES ASSURÉS</h1>
  <table><tr><th>Code famille</th><th>Matricule</th><th>Noms</th><th>Prénoms</th><th class="c">Sexe</th><th>Parenté</th><th>Date de naissance</th><th class="m">Formule</th></tr>
  ${assures.map((x) => `<tr><td>${echapper(x.code)}</td><td>${echapper(x.matricule)}</td><td>${echapper(x.nom)}</td><td>${echapper(x.prenoms)}</td><td class="c">${echapper(x.sexe || '')}</td><td>${LIENS[x.lien] || echapper(x.lien)}</td><td>${dateFr(x.naissance)}</td><td class="m">${x.formule}</td></tr>`).join('')}
  <tr class="total"><td colspan="8">Total : ${d.Adherents.length} famille${d.Adherents.length > 1 ? 's' : ''}, ${assures.length} assuré${assures.length > 1 ? 's' : ''}</td></tr></table></div>
`, STYLES_CONVENTION);
};

const GENERATEURS = {
  cp: documentCP, convention: documentConvention, bareme: documentBareme, liste: documentListe, facture: documentFacture, quittance: documentQuittance, cotisations: documentCotisations, courrier: documentCourrier,
};

export const imprimerOreole = async (type, idDevis, fenetre = ouvrirApercuImpression()) => {
  fenetre.document.open();
  fenetre.document.write('Préparation du document…');
  fenetre.document.close();
  try {
    const [donnees, referentiels] = await Promise.all([oreoleApi.lire(idDevis), oreoleApi.referentiels()]);
    fenetre.document.open();
    fenetre.document.write(GENERATEURS[type](donnees, referentiels.Offres, referentiels.Reglages));
    fenetre.document.close();
  } catch (err) {
    fenetre.document.open();
    fenetre.document.write(`Document indisponible : ${echapper(err?.response?.data?.error || err?.message || 'erreur inconnue')}`);
    fenetre.document.close();
  }
};
