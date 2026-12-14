import React, { useEffect, useMemo, useState } from 'react';
import { AlertTriangle, ChevronLeft, ChevronRight, FileSpreadsheet, Loader2, RotateCcw, Search } from 'lucide-react';
import { consommationsApi } from '../../../../api/endpoints';
import { useToast } from '../../../../context/ToastContext';
import { downloadBlob } from '../../../../utils/exportUtils';
import { dateFr, messageErreurApi } from '../../../../utils/financeUtils';
import { entier, francs, pct } from './graphiques';

/* =========================================================================
   MINENE Santé : état détaillé des consommations de chaque souscripteur, famille par famille, au modèle du fichier statistique
   Oreole Santé (demande du 2026-12-08), calculé par sante/consommations_statistiques_minene.py selon les conditions particulières :
   S/P sur la prime nette (hors taxes et frais), taux provisoire de la clause d'ajustement selon le S/P de chaque famille, taux à titre
   commercial (par défaut celui de la famille, modifiable ici et repris dans l'export), prime de l'exercice suivant (santé TTC, IA, RC),
   observations (plafond annuel, quotas d'alerte, résiliation pour ordre). Société (entreprise) ou particulier (personne physique).
   ========================================================================= */

const NATURES = [['', 'Toutes'], ['ENTREPRISE', 'Entreprises'], ['PARTICULIER', 'Particuliers']];
const LIBELLE_NATURE = { ENTREPRISE: 'Entreprise', PARTICULIER: 'Particulier' };
const MOIS = ['janv.', 'févr.', 'mars', 'avr.', 'mai', 'juin', 'juil.', 'août', 'sept.', 'oct.', 'nov.', 'déc.'];
const ACTES = { AFN: 'affaire nouvelle', REN: 'renouvellement', RPP: 'reprise', TRP: 'transfert', MOD: 'modification', INC: 'incorporation' };
const sansAccent = (t) => String(t || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toUpperCase();
const tauxEnTexte = (t) => (t === null || t === undefined ? '' : String(Math.round(t * 10000) / 100).replace('.', ','));
const tauxSaisi = (saisies, cle) => {
  const s = saisies[cle];
  if (s === undefined || s === '') return null;
  const v = Number(String(s).replace(/\s/g, '').replace(',', '.'));
  return Number.isFinite(v) && v >= -100 && v <= 1000 ? v / 100 : null;
};

// Tranche de la clause pour un S/P, le pourcentage arrondi à l'unité (comme tranche_clause côté serveur)
const trancheDe = (sp, clause) => {
  if (sp === null || sp === undefined) return null;
  const p = Math.round(sp * 100);
  return (clause || []).find((t) => (t.Min === null || p >= t.Min) && (t.Max === null || p <= t.Max)) || null;
};
const estResiliation = (tranche) => !!tranche && tranche.Taux === null;
const texteTranche = (tranche) => (estResiliation(tranche)
  ? (sansAccent(tranche.Libelle).includes('RESILIATION') ? 'Résiliation' : tranche.Libelle)
  : pct(tranche ? tranche.Taux : 0, 2));
const tonTranche = (sp, tranche) => {
  if (sp === null || sp === undefined) return 'neutre';
  if (!tranche) return 'bon';
  if (tranche.Taux === null) return 'critique';
  if (tranche.Taux < 0) return 'bon';
  if (tranche.Taux === 0) return 'neutre';
  return tranche.Taux <= 0.2 ? 'attention' : tranche.Taux <= 0.35 ? 'serieux' : 'critique';
};

// Au franc, comme le serveur : une demie s'éloigne de zéro, pour une majoration comme pour une réduction
const auFranc = (v) => Math.sign(v) * Math.round(Math.abs(v) + 1e-6);

// Lignes et totaux d'un état avec les taux saisis : même calcul que appliquer() côté serveur
const calculerEtat = (etat, saisies) => {
  const lignes = etat.Lignes.map((l) => {
    if (l.HorsContrat) return { ...l, Taux: null, MontantCalcule: null, Suivante: null, SanteTtc: null, Total: null };
    const saisi = tauxSaisi(saisies, l.Cle);
    const taux = saisi === null ? l.TauxCommercial : saisi;
    const montant = auFranc(l.Prime * taux);
    const sante = auFranc((auFranc(l.Prime + montant) + l.Accessoire) * (1 + l.TauxTaxe / 100));
    return { ...l, Taux: taux, MontantCalcule: montant, Suivante: l.Prime + montant, SanteTtc: sante, Total: sante + l.IA + l.RC };
  });
  const somme = (cle) => lignes.reduce((s, l) => s + (Number(l[cle]) || 0), 0);
  return {
    lignes,
    totaux: { ...etat.Totaux, Montant: somme('MontantCalcule'), PrimeSuivante: somme('Suivante'), PrimeSanteSuivante: somme('SanteTtc'), TotalSuivant: somme('Total') },
  };
};

// Mois de la période jusqu'à l'arrêté, puis ceux des relevés importés après lui (arrêté au 30 septembre : octobre et suivants),
// marqués « apres » : leurs dépenses ne comptent pas dans le S/P de l'arrêté
const moisDeLaPeriode = (du, au, releves, apres = []) => {
  if (!du || !au) return [];
  const presents = Object.fromEntries([...(releves || []), ...(apres || [])].map((r) => [r.Mois, r]));
  const liste = [];
  const moisArrete = au.slice(0, 7);
  let [a, m] = du.slice(0, 7).split('-').map(Number);
  const [af, mf] = [moisArrete, ...(apres || []).map((r) => r.Mois)].sort().at(-1).split('-').map(Number);
  while (a < af || (a === af && m <= mf)) {
    const cle = `${a}-${String(m).padStart(2, '0')}`;
    liste.push({ cle, libelle: `${MOIS[m - 1]} ${a}`, releve: presents[cle], apres: cle > moisArrete });
    m += 1;
    if (m > 12) { m = 1; a += 1; }
  }
  return liste;
};

const Tuile = ({ libelle, valeur, detail }) => (
  <div className="cs-tuile">
    <span className="cs-tuile-libelle">{libelle}</span>
    <span className="cs-tuile-valeur">{valeur}</span>
    {detail && <span className="cs-tuile-detail">{detail}</span>}
  </div>
);

const SP = ({ valeur, tranche }) => (valeur === null || valeur === undefined
  ? <span className="cs-muet">-</span>
  : <span className={`cs-st-sp ton-${tonTranche(valeur, tranche)}`}>{pct(valeur, 2)}</span>);

const Observations = ({ notes }) => (notes?.length
  ? <ul className="cs-st-obs">{notes.map((n) => <li key={n}>{n}</li>)}</ul>
  : null);

const TauxCommercial = ({ ligne, saisies, onSaisir }) => {
  if (ligne.HorsContrat) return <span className="cs-muet">-</span>;
  const valeur = saisies[ligne.Cle] ?? tauxEnTexte(ligne.TauxCommercial);
  return (
    <span className="cs-st-taux-zone">
      <input className="form-control cs-st-taux" inputMode="decimal" value={valeur} aria-label={`Taux à titre commercial de ${ligne.Assure}, en pourcentage`}
        onChange={(e) => onSaisir(ligne.Cle, e.target.value)} />
      <span aria-hidden="true">%</span>
    </span>
  );
};

const libellePolice = (p) => [p.Police, ACTES[p.Acte] || p.Acte, `du ${dateFr(p.Effet)} au ${dateFr(p.Echeance)}`,
  ...p.Mouvements.map((m) => ACTES[m] || m)].join(' - ');

// Prime émise d'une affaire nouvelle qui n'est pas la somme de ses familles : surprime ou tarif absent du contrat
const texteEcart = (p) => `Prime émise ${francs(p.PrimeNette)}, familles ${francs(p.PrimeFamilles)} : écart de ${francs(p.EcartEmission)}`;

// ------------------------------------------------------------------ état détaillé d'un souscripteur
const EtatMinene = ({ etat, calcul, arrete, saisies, onSaisir, onRetablir, onExporter, exportEnCours, onRetour }) => {
  const societe = etat.Nature !== 'PARTICULIER';
  const an = etat.Annee;
  const au = dateFr(arrete);
  const du = etat.Debut ? dateFr(etat.Debut).slice(0, 5).replace('/', '-') : '01-01';
  const { lignes, totaux } = calcul;
  const modifie = etat.Lignes.some((l) => saisies[l.Cle] !== undefined);
  const plusieursPolices = etat.Polices.length > 1;
  const colonnes = societe ? 20 : 18;
  const moisEtat = Math.max(0, ...lignes.map((l) => Number(l.Mois) || 0));
  return (
    <section className="glass-panel cs-carte">
      <header className="cs-carte-entete">
        <div>
          <button type="button" className="btn btn-ghost cs-filtre-bouton" onClick={onRetour}><ChevronLeft size={15} aria-hidden="true" /> Tous les souscripteurs</button>
          <h2 className="cs-st-titre">{`ETAT DETAILLE DES CONSOMMATIONS AU ${au} ${societe ? 'P/C' : '/'} ${etat.Nom}`}</h2>
          {etat.Polices.map((p) => (
            <React.Fragment key={p.Police}>
              <p style={{ margin: 0 }}>{`${LIBELLE_NATURE[etat.Nature]} - ${libellePolice(p)}`}</p>
              {Number(p.EcartEmission) !== 0 && <p className="cs-st-ecart"><AlertTriangle size={14} aria-hidden="true" /> {texteEcart(p)}</p>}
            </React.Fragment>
          ))}
        </div>
        <div className="cs-st-actions">
          {modifie && (
            <button type="button" className="btn btn-secondary cs-filtre-bouton" onClick={() => onRetablir(etat)}>
              <RotateCcw size={14} aria-hidden="true" /> Taux de la clause
            </button>
          )}
          <button type="button" className="btn btn-primary cs-filtre-bouton" disabled={!!exportEnCours} aria-busy={exportEnCours === etat.Cle}
            onClick={() => onExporter([etat.Cle], etat.Cle)}>
            {exportEnCours === etat.Cle ? <Loader2 size={14} className="spin" aria-hidden="true" /> : <FileSpreadsheet size={14} aria-hidden="true" />} Exporter cet état
          </button>
        </div>
      </header>

      <div className="cs-tuiles larges">
        <Tuile libelle="Prime totale santé" valeur={francs(totaux.PrimeSante)} />
        <Tuile libelle={`Prime de la période du ${du} au ${au}`} valeur={francs(totaux.PrimeSantePeriode)} />
        <Tuile libelle="Dépenses totales de la période" valeur={francs(totaux.Depenses)} />
        <Tuile libelle="S/P du contrat" valeur={<SP valeur={totaux.SP} tranche={totaux.Tranche} />}
          detail={totaux.SP === null ? null : totaux.Mesure} />
        <Tuile libelle={`Prime MINENE ${an + 1}`} valeur={francs(totaux.TotalSuivant)}
          detail={`santé ${francs(totaux.PrimeSanteSuivante)}, IA et RC ${francs((totaux.IA || 0) + (totaux.RC || 0))}`} />
      </div>

      <div className="table-wrapper cs-st-table">
        <table className="data-table">
          <thead>
            <tr>
              <th className="cs-st-num">N°</th><th className="cs-st-nom">Assurés</th><th className="cs-nombre">Bénéf.</th><th>Option</th>
              {societe && <><th className="cs-nombre">Prime de base</th><th className="cs-nombre">Ajustement ou surprime</th></>}
              <th className="cs-nombre">{`Prime HT ${an}`}</th><th className="cs-nombre">{`Prime TTC santé ${an}`}</th>
              <th className="cs-nombre">{`Prime santé au ${au}`}</th><th className="cs-nombre">{`Dépenses au ${au}`}</th>
              <th className="cs-nombre">{`S/P au ${au}`}</th><th className="cs-nombre">Taux provisoire à appliquer</th>
              <th className="cs-nombre">Taux à titre commercial</th><th className="cs-nombre">Montant de la majoration / réduction</th>
              <th className="cs-nombre">{`Prime ${an + 1}`}</th><th className="cs-nombre">{`Prime MINENE santé TTC ${an + 1}`}</th>
              <th className="cs-nombre">Prime individuelle accidents</th><th className="cs-nombre">Prime RC chef de famille</th>
              <th className="cs-nombre">{`Prime MINENE ${an + 1}`}</th><th>Observations</th>
            </tr>
          </thead>
          <tbody>
            {lignes.map((l, i) => (
              <tr key={l.Cle} className={l.HorsContrat ? 'cs-st-ligne-hors' : ''}>
                <td className="cs-st-num">{i + 1}</td>
                <td className="cs-st-nom">
                  {l.Assure}
                  <span className="cs-sous-texte">
                    {[l.Matricule && `matricule ${l.Matricule}`, plusieursPolices && l.Police].filter(Boolean).join(' - ')}
                  </span>
                </td>
                <td className="cs-nombre">{entier(l.Beneficiaires)}</td>
                <td>{l.Option || '-'}</td>
                {societe && <><td className="cs-nombre">{francs(l.PrimeBase)}</td><td className="cs-nombre">{francs(l.Majoration)}</td></>}
                <td className="cs-nombre">{francs(l.Prime)}</td>
                <td className="cs-nombre">{francs(l.PrimeTtcSante)}</td>
                <td className="cs-nombre">
                  {francs(l.PrimeSantePeriode)}
                  {l.Mois !== null && l.Mois < moisEtat && <span className="cs-sous-texte">{`${String(l.Mois).replace('.', ',')} mois`}</span>}
                </td>
                <td className="cs-nombre">{francs(l.Depenses)}</td>
                <td className="cs-nombre"><SP valeur={l.SP} tranche={l.Tranche} /></td>
                <td className="cs-nombre">{l.HorsContrat || l.SP === null ? '-' : texteTranche(l.Tranche)}</td>
                <td className="cs-nombre"><TauxCommercial ligne={l} saisies={saisies} onSaisir={onSaisir} /></td>
                <td className="cs-nombre">{l.MontantCalcule === null ? '-' : francs(l.MontantCalcule)}</td>
                <td className="cs-nombre">{l.Suivante === null ? '-' : francs(l.Suivante)}</td>
                <td className="cs-nombre">{l.SanteTtc === null ? '-' : francs(l.SanteTtc)}</td>
                <td className="cs-nombre">{francs(l.IA)}</td>
                <td className="cs-nombre">{francs(l.RC)}</td>
                <td className="cs-nombre"><strong>{l.Total === null ? '-' : francs(l.Total)}</strong></td>
                <td><Observations notes={l.Observations} /></td>
              </tr>
            ))}
            {!lignes.length && <tr><td colSpan={colonnes} className="cs-vide">Aucune famille.</td></tr>}
          </tbody>
          <tfoot>
            <tr>
              <td className="cs-st-num" /><td className="cs-st-nom">TOTAL</td>
              <td className="cs-nombre">{entier(totaux.Beneficiaires)}</td><td />
              {societe && <><td className="cs-nombre">{francs(totaux.PrimeBase)}</td><td className="cs-nombre">{francs(totaux.Majoration)}</td></>}
              <td className="cs-nombre">{francs(totaux.Prime)}</td><td className="cs-nombre">{francs(totaux.PrimeTtcSante)}</td>
              <td className="cs-nombre">{francs(totaux.PrimeSantePeriode)}</td><td className="cs-nombre">{francs(totaux.Depenses)}</td>
              <td className="cs-nombre"><SP valeur={totaux.SP} tranche={totaux.Tranche} /></td>
              <td /><td />
              <td className="cs-nombre">{francs(totaux.Montant)}</td><td className="cs-nombre">{francs(totaux.PrimeSuivante)}</td>
              <td className="cs-nombre">{francs(totaux.PrimeSanteSuivante)}</td><td className="cs-nombre">{francs(totaux.IA)}</td>
              <td className="cs-nombre">{francs(totaux.RC)}</td><td className="cs-nombre">{francs(totaux.TotalSuivant)}</td>
              <td><Observations notes={totaux.Mesure ? [totaux.Mesure] : []} /></td>
            </tr>
          </tfoot>
        </table>
      </div>
    </section>
  );
};

// ------------------------------------------------------------------ onglet
export const StatistiquesMinene = ({ onVerifier }) => {
  const { success, error: toastError } = useToast();
  const [arrete, setArrete] = useState('');
  const [etat, setEtat] = useState({ donnees: null, chargement: true });
  const [nature, setNature] = useState('');
  const [texte, setTexte] = useState('');
  const [ouvert, setOuvert] = useState(null);
  const [saisies, setSaisies] = useState({});
  const [exportEnCours, setExportEnCours] = useState('');

  useEffect(() => {
    let annule = false;
    setEtat((e) => ({ ...e, chargement: true }));
    consommationsApi.statistiquesMinene({ arrete })
      .then((donnees) => { if (!annule) setEtat({ donnees, chargement: false }); })
      .catch((err) => {
        if (annule) return;
        setEtat((e) => ({ ...e, chargement: false }));
        toastError(`Statistiques indisponibles : ${messageErreurApi(err)}`);
      });
    return () => { annule = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [arrete]);

  const { donnees, chargement } = etat;
  const etats = useMemo(() => (donnees?.Etats || []).map((e) => ({ ...e, calcul: calculerEtat(e, saisies) })), [donnees, saisies]);
  const recherche = sansAccent(texte.trim());
  const visibles = etats.filter((e) => (!nature || e.Nature === nature)
    && (!recherche || sansAccent(`${e.Nom} ${e.Polices.map((p) => p.Police).join(' ')} ${e.Lignes.map((l) => l.Assure).join(' ')}`).includes(recherche)));
  const detail = ouvert && etats.find((e) => e.Cle === ouvert);
  const mois = useMemo(() => moisDeLaPeriode(donnees?.Du, donnees?.Arrete, donnees?.Releves, donnees?.RelevesApres), [donnees]);
  const somme = (cle) => visibles.reduce((s, e) => s + (Number(e.calcul.totaux[cle]) || 0), 0);
  const periode = somme('PrimeSantePeriode');
  const depenses = somme('Depenses');
  const anterieures = somme('Anterieures');
  const spGlobal = periode ? depenses / periode : null;
  const trancheGlobale = trancheDe(spGlobal, donnees?.Clause);
  const anSuivant = Number((donnees?.Arrete || '').slice(0, 4)) + 1 || '';

  const saisir = (cle, valeur) => setSaisies((s) => ({ ...s, [cle]: valeur }));
  const retablir = (e) => setSaisies((s) => Object.fromEntries(Object.entries(s).filter(([cle]) => !e.Lignes.some((l) => l.Cle === cle))));

  const exporter = async (cles, cle) => {
    setExportEnCours(cle);
    try {
      const taux = {};
      etats.filter((e) => cles.includes(e.Cle)).forEach((e) => e.Lignes.forEach((l) => {
        const t = tauxSaisi(saisies, l.Cle);
        if (t !== null) taux[l.Cle] = t;
      }));
      const reponse = await consommationsApi.exporterStatistiquesMinene({ Arrete: donnees?.Arrete, Nature: nature, Cles: cles, Taux: taux });
      const entete = reponse.headers?.['content-disposition'] || '';
      const nom = decodeURIComponent((entete.match(/filename="?([^";]+)"?/) || [])[1] || `STATISTIQUES MINENE SANTE AU ${dateFr(donnees?.Arrete).replace(/\//g, '-')}.xlsx`);
      downloadBlob(reponse.data, nom);
      success('Fichier statistique exporté.');
    } catch (err) {
      let message = messageErreurApi(err);
      if (err?.response?.data instanceof Blob) {
        try { message = JSON.parse(await err.response.data.text()).error || message; } catch { /* message par défaut */ }
      }
      toastError(`Fichier statistique non produit : ${message}`);
    } finally {
      setExportEnCours('');
    }
  };

  return (
    <div className="cs-pile">
      <div className="glass-panel cs-filtres">
        <label className="cs-filtre">
          <span>Date d'arrêté</span>
          <input type="date" className="form-control" value={arrete || donnees?.Arrete || ''} onChange={(e) => { setArrete(e.target.value); setOuvert(null); }} />
        </label>
        <div className="cs-filtre">
          <span>Souscripteurs</span>
          <div className="cs-st-natures" role="group" aria-label="Nature du souscripteur">
            {NATURES.map(([code, libelle]) => (
              <button key={code || 'toutes'} type="button" aria-pressed={nature === code} className={`cs-st-nature${nature === code ? ' actif' : ''}`}
                onClick={() => { setNature(code); setOuvert(null); }}>
                {libelle}
              </button>
            ))}
          </div>
        </div>
        <label className="cs-filtre large">
          <span>Rechercher</span>
          <span className="cs-st-recherche">
            <Search size={14} aria-hidden="true" />
            <input className="form-control" value={texte} onChange={(e) => { setTexte(e.target.value); setOuvert(null); }} placeholder="Souscripteur, police ou assuré" />
          </span>
        </label>
        <button type="button" className="btn btn-primary cs-filtre-bouton cs-st-export" disabled={!visibles.length || !!exportEnCours || chargement}
          aria-busy={exportEnCours === 'liste'} onClick={() => exporter(visibles.map((e) => e.Cle), 'liste')}>
          {exportEnCours === 'liste' ? <Loader2 size={14} className="spin" aria-hidden="true" /> : <FileSpreadsheet size={14} aria-hidden="true" />}
          Exporter le fichier statistique
        </button>
        {mois.length > 0 && (
          <div className="cs-st-releves">
            <span>Relevés MINENE</span>
            {mois.map((m) => (
              <span key={m.cle} className={`cs-st-mois${m.releve ? ' present' : ''}${m.apres ? ' apres' : ''}`}
                title={[m.releve ? `${entier(m.releve.Prestations)} prestations, ${francs(m.releve.Depenses)}` : 'Aucun relevé importé',
                  m.apres && `après la date d'arrêté du ${dateFr(donnees.Arrete)}, hors S/P`].filter(Boolean).join(' : ')}>
                {m.libelle}
              </span>
            ))}
          </div>
        )}
      </div>

      {chargement && !donnees && <p className="cs-vide"><Loader2 size={14} className="spin" aria-hidden="true" /> Lecture…</p>}

      {donnees?.PersonnesAVerifier > 0 && (
        <div className="cs-st-averifier">
          <AlertTriangle size={17} aria-hidden="true" />
          <span>{donnees.PersonnesAVerifier > 1 ? `${entier(donnees.PersonnesAVerifier)} personnes des relevés à vérifier` : '1 personne des relevés à vérifier'}</span>
          {onVerifier && <button type="button" className="btn btn-secondary cs-filtre-bouton" onClick={onVerifier}>Vérifier</button>}
        </div>
      )}

      {donnees && detail && (
        <div className={chargement ? 'cs-rechargement' : ''}>
          <EtatMinene etat={detail} calcul={detail.calcul} arrete={donnees.Arrete} saisies={saisies} onSaisir={saisir} onRetablir={retablir}
            onExporter={exporter} exportEnCours={exportEnCours} onRetour={() => setOuvert(null)} />
        </div>
      )}

      {donnees && !detail && (
        <div className={`cs-pile${chargement ? ' cs-rechargement' : ''}`}>
          <div className="cs-tuiles larges">
            <Tuile libelle="Souscripteurs" valeur={entier(visibles.length)} detail={`${entier(visibles.reduce((s, e) => s + e.Totaux.Familles, 0))} familles`} />
            <Tuile libelle="Prime santé de la période" valeur={francs(periode)} detail={`prime nette annuelle ${francs(somme('PrimeSante'))}`} />
            <Tuile libelle="Dépenses de la période" valeur={francs(depenses)}
              detail={anterieures ? `hors ${francs(anterieures)} de soins antérieurs à l'entrée des familles` : null} />
            <Tuile libelle="S/P" valeur={<SP valeur={spGlobal} tranche={trancheGlobale} />} />
            <Tuile libelle={`Primes MINENE ${anSuivant}`} valeur={francs(somme('TotalSuivant'))}
              detail={`santé ${francs(somme('PrimeSanteSuivante'))}, IA et RC ${francs(somme('IA') + somme('RC'))}`} />
          </div>

          <section className="glass-panel cs-carte">
            <div className="table-wrapper cs-st-table">
              <table className="data-table">
                <thead>
                  <tr>
                    <th className="cs-st-nom">Souscripteur</th><th className="cs-nombre">Familles</th><th className="cs-nombre">Prime nette</th>
                    <th className="cs-nombre">Prime santé de la période</th><th className="cs-nombre">Dépenses</th><th className="cs-nombre">S/P</th>
                    <th className="cs-nombre">Majoration / réduction</th><th className="cs-nombre">{`Primes MINENE ${anSuivant}`}</th><th aria-label="Ouvrir" />
                  </tr>
                </thead>
                <tbody>
                  {visibles.map((e) => {
                    const t = e.calcul.totaux;
                    return (
                      <tr key={e.Cle} className="cs-ligne-cliquable" onClick={() => setOuvert(e.Cle)}>
                        <td className="cs-st-nom">
                          <button type="button" className="cs-lien-ligne" onClick={(ev) => { ev.stopPropagation(); setOuvert(e.Cle); }}>{e.Nom}</button>
                          <span className="cs-sous-texte">{[LIBELLE_NATURE[e.Nature], ...e.Polices.map((p) => p.Police)].join(' - ')}</span>
                        </td>
                        <td className="cs-nombre">
                          {entier(t.Familles)}
                          {(t.Alertes > 0 || t.HorsContrat > 0) && (
                            <span className="cs-sous-texte">{[t.Alertes && `${t.Alertes} à surveiller`, t.HorsContrat && `${t.HorsContrat} hors contrat`].filter(Boolean).join(', ')}</span>
                          )}
                        </td>
                        <td className="cs-nombre">{francs(t.Prime)}</td>
                        <td className="cs-nombre">{francs(t.PrimeSantePeriode)}</td>
                        <td className="cs-nombre">{francs(t.Depenses)}</td>
                        <td className="cs-nombre"><SP valeur={t.SP} tranche={t.Tranche} /></td>
                        <td className="cs-nombre">{t.SP === null ? '-' : francs(t.Montant)}</td>
                        <td className="cs-nombre">{francs(t.TotalSuivant)}</td>
                        <td className="cs-nombre"><ChevronRight size={16} className="cs-muet" aria-hidden="true" /></td>
                      </tr>
                    );
                  })}
                  {!visibles.length && (
                    <tr><td colSpan={9} className="cs-vide">{etats.length ? 'Aucun souscripteur ne correspond.' : `Aucune police MINENE Santé en vigueur au ${dateFr(donnees.Arrete)}.`}</td></tr>
                  )}
                </tbody>
              </table>
            </div>
          </section>

          {donnees.NonRattachees?.length > 0 && !nature && !recherche && (
            <section className="glass-panel cs-carte">
              <header className="cs-carte-entete"><div><h2>Dépenses sans contrat MINENE en vigueur</h2></div></header>
              <div className="table-wrapper">
                <table className="data-table">
                  <thead>
                    <tr><th>Souscripteur du relevé</th><th>Police du gestionnaire</th><th className="cs-nombre">Familles</th><th className="cs-nombre">Prestations</th><th className="cs-nombre">Dépenses</th></tr>
                  </thead>
                  <tbody>
                    {donnees.NonRattachees.map((n) => (
                      <tr key={`${n.Souscripteur}-${n.Police}`}>
                        <td>{n.Souscripteur || '-'}</td><td>{n.Police || '-'}</td><td className="cs-nombre">{entier(n.Familles)}</td>
                        <td className="cs-nombre">{entier(n.Prestations)}</td><td className="cs-nombre">{francs(n.Depenses)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}
        </div>
      )}
    </div>
  );
};

export default StatistiquesMinene;
