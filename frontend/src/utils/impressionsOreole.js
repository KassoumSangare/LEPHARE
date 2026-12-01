/* =========================================================================
   ORÉOLE SANTÉ : documents du package (sante/oreole.py). Aucun modèle OREOLE propre à cette branche n'a été fourni :
   mise en page des imprimés MINENE, chiffres et barème des fichiers tarifs, tous réglés dans l'administration.
   Conditions particulières, barème de soins, liste des adhérents, quittance et facture du package, état des cotisations.
   ========================================================================= */
import { oreoleApi } from '../api/endpoints';
import { imageSignatureCabinet, logoCabinetEntete, logoCabinetPied, nomCabinet, parametre, villeSignature } from './parametrage';
import { ouvrirApercuImpression } from './apercuImpression';
import { numberToFrenchWords } from './exportUtils';
import { documentFactureHtml, valeurRenseignee } from './impressionsSante';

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

const bareme = (o, r) => `<h2>Barème : cotisation de ${montant(o.Cotisation)} F</h2><table>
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
  ${offresDu(d, offres).map((o, i) => `<div class="${i === 0 ? 'saut' : ''}">${bareme(o, r)}</div>`).join('')}
  ${clause(r.TexteAnnexes, 'margin-top:14px')}
  <p>Fait à ${echapper(villeSignature())}, le ${dateFr(d.DateEmission)}</p>
  <div class="signatures"><span>Le Souscripteur</span><span>Pour ${echapper(nomCabinet())}${imageSignatureCabinet()}</span></div>
`);

const documentBareme = (d, offres, r) => documentHtml('Barème de soins Oreole Santé', `
  <h1>BARÈME DE SOINS : OREOLE SANTÉ</h1>
  ${enTete(d)}
  ${offresDu(d, offres).map((o) => bareme(o, r)).join('')}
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
  <div class="signatures"><span></span><span>Pour ${echapper(nomCabinet())}${imageSignatureCabinet()}</span></div>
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
  const assure = coordonnees(f.Assure) || souscripteur;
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
      <tr><th colspan="3">SOUSCRIPTEUR</th><th colspan="3">ASSURÉ PRINCIPAL</th></tr>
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
    <div class="fm-signe">Pour la société${imageSignatureCabinet({ position: 'droite' })}</div>`);
};

const documentCotisations = (d) => documentHtml('État des cotisations Oreole Santé', `
  <h1>ÉTAT DES COTISATIONS : OREOLE SANTÉ</h1>
  ${enTete(d)}
  <table style="margin-top:8px">
    <tr><th>N°</th><th>Matricule</th><th>Noms et prénoms</th><th>Naissance</th><th class="m">Cotisation</th><th class="m">Part Santé</th><th class="m">IA</th><th class="m">AFA</th><th class="m">Prime HT</th><th class="m">Accessoires</th><th class="m">Chargement sinistres</th></tr>
    ${d.Adherents.map((a, i) => `<tr><td>${i + 1}</td><td>${echapper(a.Matricule)}</td><td>${echapper(`${a.Nom} ${a.Prenoms}`.trim())}</td><td>${dateFr(a.DateNaissance)}</td><td class="m">${montant(a.Cotisation)}</td><td class="m">${montant(a.PartSante)}</td><td class="m">${montant(a.PartIA)}</td><td class="m">${montant(a.PartAFA)}</td><td class="m">${montant(a.PrimeHt)}</td><td class="m">${montant(a.Accessoires)}</td><td class="m">${montant(a.FraisCourtiers)}</td></tr>`).join('')}
    <tr class="total"><td colspan="4">Total : ${d.Adherents.length} familles</td>${['Cotisation', 'PartSante', 'PartIA', 'PartAFA', 'PrimeHt', 'Accessoires', 'FraisCourtiers'].map((c) => `<td class="m">${montant(d.Adherents.reduce((t, a) => t + (a[c] || 0), 0))}</td>`).join('')}</tr>
  </table>
  <p style="margin-top:8px">Part de MCI : <b>${montant(d.Totaux.PartMCI)} F</b>. Honoraires OREOLE ${d.TauxHonoraires.Cabinet} % : <b>${montant(d.Totaux.HonoraireCabinet)} F</b>. Honoraires MCI ${d.TauxHonoraires.Gestionnaire} % : <b>${montant(d.Totaux.HonoraireGestionnaire)} F</b>.</p>
`, PAYSAGE);

// Courrier de renouvellement joint au devis REN (demande du 2026-12-01, modèle OREOLE « COURRIER DE RENOUVELLEMENT 2027 ») :
// textes réglables (Réglages Oreole Santé, onglet « Courrier de renouvellement ») dont les champs entre accolades viennent du devis.
// Dates calculées en UTC : une date ISO « aaaa-mm-jj » reste le même jour quel que soit le fuseau du poste.
const MOIS = ['janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre', 'octobre', 'novembre', 'décembre'];
const JOURS = ['dimanche', 'lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi'];
const dateUtc = (iso) => { const [a, m, j] = String(iso).slice(0, 10).split('-').map(Number); return new Date(Date.UTC(a, m - 1, j)); };
const plusJours = (date, n) => new Date(date.getTime() + n * 86400000);
const jourMois = (date) => `${date.getUTCDate() === 1 ? '1er' : date.getUTCDate()} ${MOIS[date.getUTCMonth()]}`;
const dateLongue = (date) => `${jourMois(date)} ${date.getUTCFullYear()}`;
const deuxChiffres = (n) => String(n).padStart(2, '0');

const champsCourrier = (d, c, dateCourrier) => {
  const renouvellement = dateUtc(d.DateEffet);
  const echeance = plusJours(renouvellement, -1);
  let reouverture = plusJours(renouvellement, 1);
  while ([0, 6].includes(reouverture.getUTCDay())) reouverture = plusJours(reouverture, 1);
  // Consommations arrêtées à la fin du mois, « DelaiConsommations » mois avant celui du courrier (2 : novembre → 30 septembre)
  const consommations = new Date(Date.UTC(dateCourrier.getUTCFullYear(), dateCourrier.getUTCMonth() - (Number(c.DelaiConsommations) || 0) + 1, 0));
  const debutPeriode = new Date(Date.UTC(renouvellement.getUTCFullYear() - 1, renouvellement.getUTCMonth(), renouvellement.getUTCDate()));
  const lendemain = plusJours(consommations, 1);
  const mois = (lendemain.getUTCFullYear() - debutPeriode.getUTCFullYear()) * 12 + lendemain.getUTCMonth() - debutPeriode.getUTCMonth()
    - (lendemain.getUTCDate() < debutPeriode.getUTCDate() ? 1 : 0);
  const s = d.Facture?.Souscripteur;
  const appellation = s?.Morale ? 'Monsieur le Directeur Général'
    : (['Monsieur', 'Madame', 'Mademoiselle'].includes(s?.Civilite) ? s.Civilite : 'Madame, Monsieur');
  return {
    echeance: dateLongue(echeance), jour_echeance: JOURS[echeance.getUTCDay()],
    renouvellement: dateLongue(renouvellement), jour_renouvellement: JOURS[renouvellement.getUTCDay()],
    reouverture: `${JOURS[reouverture.getUTCDay()]} ${jourMois(reouverture)}`,
    annee: String(renouvellement.getUTCFullYear()), annee_echeance: String(echeance.getUTCFullYear()),
    mois_consommations: String(Math.min(12, Math.max(0, mois))),
    date_consommations: `${deuxChiffres(consommations.getUTCDate())}-${deuxChiffres(consommations.getUTCMonth() + 1)}-${consommations.getUTCFullYear()}`,
    appellation,
  };
};
const remplir = (texte, champs) => String(texte || '').replace(/\{(\w+)\}/g, (tout, cle) => (cle in champs ? champs[cle] : tout));
const lignesTexte = (texte, champs) => remplir(texte, champs).split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
const paragraphes = (texte, champs, classe = '') => lignesTexte(texte, champs).map((l) => `<p${classe ? ` class="${classe}"` : ''}>${echapper(l)}</p>`).join('');

const COURRIER = `
  body { font-size: 11pt; }
  .logo { height: 62px; }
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
  p { margin: 0 0 10px; line-height: 1.4; }
  p.g { font-weight: 700; }
  .cr-pj { margin-top: 12px; }
  .cr-pj td { vertical-align: top; font-weight: 700; }
  .cr-pj td.l { width: 14mm; text-decoration: underline; }
  .cr-signe { margin-top: 18px; page-break-inside: avoid; }
  .cr-signe td { text-align: center; }
  .cr-signe .pour { font-size: 12pt; text-decoration: underline; }
`;

const documentCourrier = (d, offres, r) => {
  const c = r.Courrier || {};
  const aujourdhui = new Date();
  const dateCourrier = new Date(Date.UTC(aujourdhui.getFullYear(), aujourdhui.getMonth(), aujourdhui.getDate()));
  const champs = champsCourrier(d, c, dateCourrier);
  const s = d.Facture?.Souscripteur || {};
  const nom = s.Nom || d.Client;
  const civilite = !s.Morale && ['Monsieur', 'Madame', 'Mademoiselle'].includes(s.Civilite) ? `${s.Civilite} ` : '';
  const destinataire = [
    `<b class="nom">${echapper(`${civilite}${nom}`)}</b>`,
    s.Morale && valeurRenseignee(s.Responsable) && `À l'attention de ${echapper(s.Responsable)}`,
    valeurRenseignee(s.Adresse) && echapper(s.Adresse),
    valeurRenseignee(s.Ville) && `<b class="ville">${echapper(s.Ville.toUpperCase())}</b>`,
  ].filter(Boolean).join('<br />');
  const familles = d.Adherents || [];
  const pourCompte = familles.length === 1 ? `Famille ${`${familles[0].Nom} ${familles[0].Prenoms || ''}`.trim()}` : `${familles.length} familles`;
  // Fermeture des fêtes : seulement quand le contrat se renouvelle un 1er janvier
  const finAnnee = String(d.DateEffet || '').slice(5, 10) === '01-01' ? paragraphes(c.FinAnnee, champs, 'g') : '';
  const pieces = lignesTexte(c.Pieces, champs);
  return documentHtml(`Courrier de renouvellement Oreole Santé ${champs.annee}`, `
  <table class="cr-haut"><tr><td></td><td>
    <p class="cr-date">${echapper(villeSignature().toUpperCase())}, le ${dateLongue(dateCourrier)}</p>
    <p class="cr-dest">${destinataire}</p>
  </td></tr></table>
  <table class="cr-objet"><tr><td class="l">OBJET</td><td class="s">:</td><td><b>RENOUVELLEMENT ASSURANCES ${champs.annee}</b><br />P/C ${echapper(pourCompte)}</td></tr></table>
  <p class="cr-appel">${echapper(champs.appellation)} ;</p>
  ${paragraphes(c.Introduction, champs)}
  ${paragraphes(c.Corps, champs, 'g')}
  ${finAnnee}
  ${paragraphes(c.Conclusion, champs, 'g')}
  ${paragraphes(c.Politesse, champs)}
  ${pieces.length ? `<table class="cr-pj"><tr><td class="l">P.J. :</td><td>${pieces.map((p) => `- ${echapper(p)}`).join('<br />')}</td></tr></table>` : ''}
  <table class="cr-signe"><tr><td></td><td>
    <div class="pour">Pour ${echapper(nomCabinet())}</div>
    ${imageSignatureCabinet({ hauteur: '26mm' })}
    ${lignesTexte(c.Signataire, champs).map((l) => `<div>${echapper(l)}</div>`).join('')}
  </td></tr></table>
`, COURRIER);
};

const GENERATEURS = {
  cp: documentCP, bareme: documentBareme, liste: documentListe, facture: documentFacture, quittance: documentQuittance, cotisations: documentCotisations, courrier: documentCourrier,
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
