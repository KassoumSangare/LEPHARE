import React, { useEffect, useMemo, useState } from 'react';
import { ChevronLeft, ChevronRight, FileSpreadsheet, Loader2, RotateCcw, Search } from 'lucide-react';
import { consommationsApi } from '../../../../api/endpoints';
import { useToast } from '../../../../context/ToastContext';
import { downloadBlob } from '../../../../utils/exportUtils';
import { dateFr, messageErreurApi } from '../../../../utils/financeUtils';
import { entier, francs, pct } from './graphiques';

/* =========================================================================
   Oreole Santé : état détaillé des consommations de chaque souscripteur, famille par famille, au modèle des classeurs d'OREOLE
   (TRANSMISSION_STATISTIQUES 2026, demande du 2026-12-02), calculé par sante/consommations_statistiques.py.
   Société (entreprise ou CGA) : prime de base, majoration ou surprime et bloc global ; particulier : sa famille seule.
   Le taux à titre commercial se saisit ici et passe dans le fichier statistique Excel exporté, à côté du rapport Word.
   ========================================================================= */

const NATURES = [['', 'Toutes'], ['ENTREPRISE', 'Entreprises'], ['CGA', 'CGA'], ['PARTICULIER', 'Particuliers']];
const LIBELLE_NATURE = { ENTREPRISE: 'Entreprise', CGA: 'CGA', PARTICULIER: 'Particulier' };
const MOIS = ['janv.', 'févr.', 'mars', 'avr.', 'mai', 'juin', 'juil.', 'août', 'sept.', 'oct.', 'nov.', 'déc.'];
const tonBareme = (t) => (t === null || t === undefined ? 'neutre' : t <= 0 ? 'bon' : t <= 0.3 ? 'attention' : t <= 0.5 ? 'serieux' : 'critique');
const sansAccent = (t) => String(t || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toUpperCase();
const nombreSaisi = (texte) => {
  const v = Number(String(texte).replace(/\s/g, '').replace(',', '.'));
  return Number.isFinite(v) ? v : null;
};
const tauxEnTexte = (t) => (t === null || t === undefined ? '' : String(Math.round(t * 10000) / 100).replace('.', ','));
const tauxSaisi = (saisies, cle) => {
  const s = saisies[cle];
  if (s === undefined || s === '') return null;
  const v = nombreSaisi(s);
  return v === null ? null : v / 100;
};

// Lignes et totaux d'un état avec les taux saisis : même calcul que appliquer() côté serveur
const calculerEtat = (etat, saisies) => {
  const lignes = etat.Lignes.map((l) => {
    if (l.HorsContrat) return { ...l, Taux: null, Montant: null, Suivante: null };
    const saisi = tauxSaisi(saisies, l.Cle);
    const taux = saisi === null ? l.TauxCommercial : saisi;
    const montant = l.PrimeSuivante !== null && Math.abs(taux - l.TauxCommercial) < 1e-9
      ? l.PrimeSuivante - l.Prime : Math.round(l.Prime * taux * 100) / 100;
    return { ...l, Taux: taux, Montant: montant, Suivante: l.Sortie ? 0 : l.Prime + montant };
  });
  const somme = (cle) => lignes.reduce((s, l) => s + (Number(l[cle]) || 0), 0);
  return { lignes, totaux: { ...etat.Totaux, Montant: somme('Montant'), PrimeSuivante: somme('Suivante') } };
};

// Mois de la période, du début du plus ancien contrat à l'arrêté, avec ceux couverts par un relevé importé
const moisDeLaPeriode = (du, au, releves) => {
  if (!du || !au) return [];
  const presents = Object.fromEntries((releves || []).map((r) => [r.Mois, r]));
  const liste = [];
  let [a, m] = du.slice(0, 7).split('-').map(Number);
  const [af, mf] = au.slice(0, 7).split('-').map(Number);
  while (a < af || (a === af && m <= mf)) {
    const cle = `${a}-${String(m).padStart(2, '0')}`;
    liste.push({ cle, libelle: `${MOIS[m - 1]} ${a}`, releve: presents[cle] });
    m += 1;
    if (m > 12) { m = 1; a += 1; }
  }
  return liste;
};

const SP = ({ valeur, taux }) => (valeur === null || valeur === undefined
  ? <span className="cs-muet">-</span>
  : <span className={`cs-st-sp ton-${tonBareme(taux)}`}>{pct(valeur, 2)}</span>);

const Tuile = ({ libelle, valeur, detail }) => (
  <div className="cs-tuile">
    <span className="cs-tuile-libelle">{libelle}</span>
    <span className="cs-tuile-valeur">{valeur}</span>
    {detail && <span className="cs-tuile-detail">{detail}</span>}
  </div>
);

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

// ------------------------------------------------------------------ état détaillé d'un souscripteur
const EtatDetaille = ({ etat, calcul, arrete, saisies, onSaisir, onRetablir, onExporter, exportEnCours, onRetour }) => {
  const societe = etat.Nature !== 'PARTICULIER';
  const an = Number((etat.Debut || arrete || '').slice(0, 4)) || new Date().getFullYear();
  const au = dateFr(arrete);
  const du = etat.Debut ? dateFr(etat.Debut).slice(0, 5).replace('/', '-') : '01-01';
  const { lignes, totaux } = calcul;
  const modifie = etat.Lignes.some((l) => saisies[l.Cle] !== undefined);
  const colonnes = societe ? 16 : 13;
  // Mois couverts de l'état ; une famille entrée ou sortie en cours de période affiche les siens
  const moisEtat = Math.max(0, ...lignes.map((l) => Number(l.Mois) || 0));
  return (
    <section className="glass-panel cs-carte">
      <header className="cs-carte-entete">
        <div>
          <button type="button" className="btn btn-ghost cs-filtre-bouton" onClick={onRetour}><ChevronLeft size={15} aria-hidden="true" /> Tous les souscripteurs</button>
          <h2 className="cs-st-titre">{`ETAT DETAILLE DES CONSOMMATIONS AU ${au} ${societe ? 'P/C' : '/'} ${etat.Nom}`}</h2>
          <p>
            {[LIBELLE_NATURE[etat.Nature], etat.Emis ? `police ${etat.Police}` : `devis ${etat.NumeroDevis} non émis`,
              etat.Debut && `du ${dateFr(etat.Debut)} au ${dateFr(etat.Echeance)}`, etat.PoliceGestionnaire && `gestionnaire : ${etat.PoliceGestionnaire}`,
              etat.Renouvellement ? `renouvellement : devis ${etat.Renouvellement.Numero}` : 'sans devis de renouvellement'].filter(Boolean).join(' - ')}
          </p>
        </div>
        <div className="cs-st-actions">
          {modifie && (
            <button type="button" className="btn btn-secondary cs-filtre-bouton" onClick={() => onRetablir(etat)}>
              <RotateCcw size={14} aria-hidden="true" /> Taux d'origine
            </button>
          )}
          <button type="button" className="btn btn-primary cs-filtre-bouton" disabled={!!exportEnCours} aria-busy={exportEnCours === etat.Cle}
            onClick={() => onExporter([etat.Cle], etat.Cle)}>
            {exportEnCours === etat.Cle ? <Loader2 size={14} className="spin" aria-hidden="true" /> : <FileSpreadsheet size={14} aria-hidden="true" />} Exporter cet état
          </button>
        </div>
      </header>

      {societe && (
        <div className="cs-tuiles larges">
          <Tuile libelle="Prime totale santé" valeur={francs(totaux.PrimeSante)} />
          <Tuile libelle={`Prime de la période du ${du} au ${au}`} valeur={francs(totaux.PrimeSantePeriode)} />
          <Tuile libelle="Dépenses totales de la période" valeur={francs(totaux.Depenses)} />
          <Tuile libelle="S/P" valeur={<SP valeur={totaux.SP} taux={totaux.TauxBareme} />} detail={totaux.SP !== null ? `taux provisoire ${pct(totaux.TauxBareme, 0)}` : null} />
        </div>
      )}

      <div className="table-wrapper cs-st-table">
        <table className="data-table">
          <thead>
            <tr>
              <th className="cs-st-num">N°</th><th className="cs-st-nom">Assurés</th><th className="cs-nombre">Bénéf.</th><th>Option</th>
              {societe && <><th className="cs-nombre">Prime de base</th><th className="cs-nombre">Majoration ou surprime</th></>}
              <th className="cs-nombre">{societe ? `Prime ${an}` : `Nouvelle prime ${an}`}</th><th className="cs-nombre">Prime santé</th>
              <th className="cs-nombre">{`Prime santé au ${au}`}</th><th className="cs-nombre cs-st-depenses">{`Dépenses au ${au}`}</th>
              <th className="cs-nombre">{`S/P au ${au}`}</th><th className="cs-nombre">Taux provisoire à appliquer</th>
              <th className="cs-nombre">Taux à titre commercial</th><th className="cs-nombre">Montant de la majoration</th>
              <th className="cs-nombre">{`Prime ${an + 1}`}</th>{societe && <th>Observations</th>}
            </tr>
          </thead>
          <tbody>
            {lignes.map((l, i) => (
              <tr key={l.Cle} className={l.HorsContrat ? 'cs-st-ligne-hors' : l.Sortie ? 'cs-st-ligne-sortie' : ''}>
                <td className="cs-st-num">{i + 1}</td>
                <td className="cs-st-nom">
                  {l.Assure}
                  {l.MatriculeGestionnaire
                    ? <span className="cs-sous-texte" title="Matricule du contrat à corriger">{`matricule ${l.Matricule || '-'}, gestionnaire ${l.MatriculeGestionnaire}`}</span>
                    : l.Matricule && !(l.HorsContrat && l.Assure.startsWith('MATRICULE ')) && <span className="cs-sous-texte">{`matricule ${l.Matricule}`}</span>}
                </td>
                <td className="cs-nombre">{entier(l.Beneficiaires)}</td>
                <td>{l.Option || '-'}</td>
                {societe && <><td className="cs-nombre">{francs(l.PrimeBase)}</td><td className="cs-nombre">{francs(l.Majoration)}</td></>}
                <td className="cs-nombre">{francs(l.Prime)}</td>
                <td className="cs-nombre">{francs(l.PrimeSante)}</td>
                <td className="cs-nombre">
                  {francs(l.PrimeSantePeriode)}
                  {l.Mois !== null && l.Mois < moisEtat && <span className="cs-sous-texte">{`${String(l.Mois).replace('.', ',')} mois`}</span>}
                </td>
                <td className="cs-nombre">{francs(l.Depenses)}</td>
                <td className="cs-nombre"><SP valeur={l.SP} taux={l.TauxBareme} /></td>
                <td className="cs-nombre">{l.TauxBareme === null ? '-' : pct(l.TauxBareme, 0)}</td>
                <td className="cs-nombre"><TauxCommercial ligne={l} saisies={saisies} onSaisir={onSaisir} /></td>
                <td className="cs-nombre">{l.Montant === null ? '-' : francs(l.Montant)}</td>
                <td className="cs-nombre"><strong>{l.Suivante === null ? '-' : francs(l.Suivante)}</strong></td>
                {societe && <td>{l.HorsContrat ? 'Absente du contrat' : l.Sortie ? 'Sortie au renouvellement' : ''}</td>}
              </tr>
            ))}
            {!lignes.length && <tr><td colSpan={colonnes} className="cs-vide">Aucune famille.</td></tr>}
          </tbody>
          <tfoot>
            <tr>
              <td className="cs-st-num" /><td className="cs-st-nom">TOTAL</td>
              <td className="cs-nombre">{entier(totaux.Beneficiaires)}</td><td />
              {societe && <><td className="cs-nombre">{francs(totaux.PrimeBase)}</td><td className="cs-nombre">{francs(totaux.Majoration)}</td></>}
              <td className="cs-nombre">{francs(totaux.Prime)}</td><td className="cs-nombre">{francs(totaux.PrimeSante)}</td>
              <td className="cs-nombre">{francs(totaux.PrimeSantePeriode)}</td><td className="cs-nombre">{francs(totaux.Depenses)}</td>
              <td className="cs-nombre"><SP valeur={totaux.SP} taux={totaux.TauxBareme} /></td><td /><td />
              <td className="cs-nombre">{francs(totaux.Montant)}</td><td className="cs-nombre">{francs(totaux.PrimeSuivante)}</td>{societe && <td />}
            </tr>
          </tfoot>
        </table>
      </div>
    </section>
  );
};

// ------------------------------------------------------------------ onglet
export const StatistiquesConsommations = () => {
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
    consommationsApi.statistiques({ arrete })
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
    && (!recherche || sansAccent(`${e.Nom} ${e.Police} ${e.PoliceGestionnaire} ${e.NumeroDevis}`).includes(recherche)));
  const detail = ouvert && etats.find((e) => e.Cle === ouvert);
  const mois = useMemo(() => moisDeLaPeriode(donnees?.Du, donnees?.Arrete, donnees?.Releves), [donnees]);
  const somme = (cle) => visibles.reduce((s, e) => s + (Number(e.calcul.totaux[cle]) || 0), 0);
  const periode = somme('PrimeSantePeriode');
  const depenses = somme('Depenses');
  const spGlobal = periode ? depenses / periode : null;
  const bareme = donnees?.Bareme || [];
  const tauxGlobal = spGlobal === null ? null : (bareme.find((b) => b.Jusqua === null || spGlobal < b.Jusqua) || {}).Taux;
  const anSuivant = Number((donnees?.Du || donnees?.Arrete || '').slice(0, 4)) + 1 || '';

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
      const reponse = await consommationsApi.exporterStatistiques({ Arrete: donnees?.Arrete, Nature: nature, Cles: cles, Taux: taux });
      const entete = reponse.headers?.['content-disposition'] || '';
      const nom = decodeURIComponent((entete.match(/filename="?([^";]+)"?/) || [])[1] || `STATISTIQUES AU ${dateFr(donnees?.Arrete).replace(/\//g, '-')}.xlsx`);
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
          <input type="date" className="form-control" value={arrete || donnees?.Arrete || ''} onChange={(e) => setArrete(e.target.value)} />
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
            <input className="form-control" value={texte} onChange={(e) => { setTexte(e.target.value); setOuvert(null); }} placeholder="Souscripteur, police ou devis" />
          </span>
        </label>
        <button type="button" className="btn btn-primary cs-filtre-bouton cs-st-export" disabled={!visibles.length || !!exportEnCours || chargement}
          aria-busy={exportEnCours === 'liste'} onClick={() => exporter(visibles.map((e) => e.Cle), 'liste')}>
          {exportEnCours === 'liste' ? <Loader2 size={14} className="spin" aria-hidden="true" /> : <FileSpreadsheet size={14} aria-hidden="true" />}
          Exporter le fichier statistique
        </button>
        {mois.length > 0 && (
          <div className="cs-st-releves">
            <span>Relevés du gestionnaire</span>
            {mois.map((m) => (
              <span key={m.cle} className={`cs-st-mois${m.releve ? ' present' : ''}`}
                title={m.releve ? `${entier(m.releve.Prestations)} prestations, ${francs(m.releve.Depenses)}` : 'Aucun relevé importé'}>
                {m.libelle}
              </span>
            ))}
          </div>
        )}
      </div>

      {chargement && !donnees && <p className="cs-vide"><Loader2 size={14} className="spin" aria-hidden="true" /> Lecture…</p>}

      {donnees && detail && (
        <div className={chargement ? 'cs-rechargement' : ''}>
          <EtatDetaille etat={detail} calcul={detail.calcul} arrete={donnees.Arrete} saisies={saisies} onSaisir={saisir} onRetablir={retablir}
            onExporter={exporter} exportEnCours={exportEnCours} onRetour={() => setOuvert(null)} />
        </div>
      )}

      {donnees && !detail && (
        <div className={`cs-pile${chargement ? ' cs-rechargement' : ''}`}>
          <div className="cs-tuiles larges">
            <Tuile libelle="Souscripteurs" valeur={entier(visibles.length)} detail={`${entier(visibles.reduce((s, e) => s + e.Totaux.Familles, 0))} familles`} />
            <Tuile libelle="Prime santé de la période" valeur={francs(periode)} detail={`prime santé annuelle ${francs(somme('PrimeSante'))}`} />
            <Tuile libelle="Dépenses de la période" valeur={francs(depenses)} />
            <Tuile libelle="S/P" valeur={<SP valeur={spGlobal} taux={tauxGlobal} />} detail={spGlobal !== null ? `taux provisoire ${pct(tauxGlobal, 0)}` : null} />
            <Tuile libelle={`Primes ${anSuivant}`} valeur={francs(somme('PrimeSuivante'))} detail={`primes actuelles ${francs(somme('Prime'))}`} />
          </div>

          <section className="glass-panel cs-carte">
            <div className="table-wrapper cs-st-table">
              <table className="data-table">
                <thead>
                  <tr>
                    <th className="cs-st-nom">Souscripteur</th><th className="cs-nombre">Familles</th><th className="cs-nombre">Primes</th>
                    <th className="cs-nombre">Prime santé de la période</th><th className="cs-nombre">Dépenses</th><th className="cs-nombre">S/P</th>
                    <th className="cs-nombre">Taux provisoire</th><th className="cs-nombre">{`Primes ${anSuivant}`}</th><th aria-label="Ouvrir" />
                  </tr>
                </thead>
                <tbody>
                  {visibles.map((e) => {
                    const t = e.calcul.totaux;
                    return (
                      <tr key={e.Cle} className="cs-ligne-cliquable" onClick={() => setOuvert(e.Cle)}>
                        <td className="cs-st-nom">
                          <button type="button" className="cs-lien-ligne" onClick={(ev) => { ev.stopPropagation(); setOuvert(e.Cle); }}>{e.Nom}</button>
                          <span className="cs-sous-texte">
                            {[LIBELLE_NATURE[e.Nature], e.Emis ? e.Police : `devis ${e.NumeroDevis} non émis`, e.PoliceGestionnaire && e.PoliceGestionnaire !== e.Nom ? e.PoliceGestionnaire : '']
                              .filter(Boolean).join(' - ')}
                          </span>
                        </td>
                        <td className="cs-nombre">
                          {entier(t.Familles)}
                          {(t.Sorties > 0 || t.HorsContrat > 0) && (
                            <span className="cs-sous-texte">{[t.Sorties && `${t.Sorties} sortante${t.Sorties > 1 ? 's' : ''}`, t.HorsContrat && `${t.HorsContrat} hors contrat`].filter(Boolean).join(', ')}</span>
                          )}
                        </td>
                        <td className="cs-nombre">{francs(t.Prime)}</td>
                        <td className="cs-nombre">{francs(t.PrimeSantePeriode)}</td>
                        <td className="cs-nombre">{francs(t.Depenses)}</td>
                        <td className="cs-nombre"><SP valeur={t.SP} taux={t.TauxBareme} /></td>
                        <td className="cs-nombre">{t.TauxBareme === null ? '-' : pct(t.TauxBareme, 0)}</td>
                        <td className="cs-nombre">{francs(t.PrimeSuivante)}</td>
                        <td className="cs-nombre"><ChevronRight size={16} className="cs-muet" aria-hidden="true" /></td>
                      </tr>
                    );
                  })}
                  {!visibles.length && <tr><td colSpan={9} className="cs-vide">Aucun souscripteur ne correspond.</td></tr>}
                </tbody>
              </table>
            </div>
          </section>

          {donnees.NonRattachees?.length > 0 && !nature && !recherche && (
            <section className="glass-panel cs-carte">
              <header className="cs-carte-entete"><div><h2>Dépenses sans contrat Oreole Santé</h2></div></header>
              <div className="table-wrapper">
                <table className="data-table">
                  <thead><tr><th>Police du gestionnaire</th><th>Garant</th><th className="cs-nombre">Familles</th><th className="cs-nombre">Dépenses</th></tr></thead>
                  <tbody>
                    {donnees.NonRattachees.map((n) => (
                      <tr key={`${n.Garant}-${n.Police}`}>
                        <td>{n.Police || '-'}</td><td>{n.Garant}</td><td className="cs-nombre">{entier(n.Familles)}</td><td className="cs-nombre">{francs(n.Depenses)}</td>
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

export default StatistiquesConsommations;
