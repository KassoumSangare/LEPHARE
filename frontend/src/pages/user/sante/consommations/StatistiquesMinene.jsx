import React, { useEffect, useMemo, useState } from 'react';
import { ChevronLeft, ChevronRight, FileSpreadsheet, Loader2, RotateCcw, Search } from 'lucide-react';
import { consommationsApi } from '../../../../api/endpoints';
import { useToast } from '../../../../context/ToastContext';
import { downloadBlob } from '../../../../utils/exportUtils';
import { dateFr, messageErreurApi } from '../../../../utils/financeUtils';
import { entier, francs, pct } from './graphiques';

/* =========================================================================
   MINENE Santé : état détaillé des consommations de chaque souscripteur, au modèle du classeur d'OREOLE « ETAT DES CONSOMMATIONS 2026 -
   SOCIETE DE PETROLE ET DERIVES » (demande du 2026-12-02), calculé par sante/consommations_statistiques_minene.py : primes de l'exercice,
   dépenses des relevés, S/P, taux de la clause d'ajustement (modifiable ici), prime MINENE de l'exercice suivant, liste des assurés.
   ========================================================================= */

const MOIS = ['janv.', 'févr.', 'mars', 'avr.', 'mai', 'juin', 'juil.', 'août', 'sept.', 'oct.', 'nov.', 'déc.'];
const ACTES = { AFN: 'affaire nouvelle', REN: 'renouvellement', RPP: 'reprise', TRP: 'transfert', MOD: 'modification', INC: 'incorporation' };
const sansAccent = (t) => String(t || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toUpperCase();
const tauxEnTexte = (t) => (t === null || t === undefined ? '' : String(Math.round(t * 10000) / 100).replace('.', ','));
const tauxSaisi = (texte) => {
  if (texte === undefined || texte === '') return null;
  const v = Number(String(texte).replace(/\s/g, '').replace(',', '.'));
  return Number.isFinite(v) && v >= -100 && v <= 1000 ? v / 100 : null;
};
const tonTaux = (t) => (t === null || t === undefined ? 'neutre' : t < 0 ? 'bon' : t === 0 ? 'neutre' : t <= 0.2 ? 'attention' : t <= 0.35 ? 'serieux' : 'critique');

// Prime de l'exercice suivant avec le taux saisi : même calcul que appliquer() côté serveur
const calculerEtat = (e, saisie) => {
  const saisi = tauxSaisi(saisie);
  const taux = saisi === null ? e.TauxClause : saisi;
  const sante = Math.round((Math.round(e.PrimeHT * (1 + taux)) + e.Accessoire) * (1 + e.TauxTaxe / 100));
  return { taux, sante, total: sante + e.PrimeIA + e.PrimeRC };
};

// Tranche de la clause pour un S/P, le pourcentage arrondi à l'unité (comme tranche_clause côté serveur)
const trancheDe = (sp, clause) => {
  if (sp === null || sp === undefined) return null;
  const p = Math.round(sp * 100);
  return (clause || []).find((t) => (t.Min === null || p >= t.Min) && (t.Max === null || p <= t.Max)) || null;
};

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

const Tuile = ({ libelle, valeur, detail }) => (
  <div className="cs-tuile">
    <span className="cs-tuile-libelle">{libelle}</span>
    <span className="cs-tuile-valeur">{valeur}</span>
    {detail && <span className="cs-tuile-detail">{detail}</span>}
  </div>
);

const SP = ({ valeur, taux }) => (valeur === null || valeur === undefined
  ? <span className="cs-muet">-</span>
  : <span className={`cs-st-sp ton-${tonTaux(taux)}`}>{pct(valeur, 2)}</span>);

const libellePolice = (p) => [p.Police, ACTES[p.Acte] || p.Acte, `du ${dateFr(p.Effet)} au ${dateFr(p.Echeance)}`,
  ...p.Mouvements.map((m) => ACTES[m] || m)].join(' - ');

// ------------------------------------------------------------------ état d'un souscripteur
const EtatMinene = ({ etat, calcul, arrete, saisie, onSaisir, onRetablir, onExporter, exportEnCours, onRetour }) => {
  const an = etat.Annee;
  const au = dateFr(arrete);
  const mois = String(etat.Mois).replace('.', ',');
  return (
    <section className="glass-panel cs-carte">
      <header className="cs-carte-entete">
        <div>
          <button type="button" className="btn btn-ghost cs-filtre-bouton" onClick={onRetour}><ChevronLeft size={15} aria-hidden="true" /> Tous les souscripteurs</button>
          <h2 className="cs-st-titre">{`ETAT DETAILLE DES CONSOMMATIONS AU ${au} P/C ${etat.Nom}`}</h2>
          {etat.Polices.map((p) => <p key={p.Police} style={{ margin: 0 }}>{libellePolice(p)}</p>)}
        </div>
        <div className="cs-st-actions">
          {saisie !== undefined && (
            <button type="button" className="btn btn-secondary cs-filtre-bouton" onClick={() => onRetablir(etat.Cle)}>
              <RotateCcw size={14} aria-hidden="true" /> Taux de la clause
            </button>
          )}
          <button type="button" className="btn btn-primary cs-filtre-bouton" disabled={!!exportEnCours} aria-busy={exportEnCours === etat.Cle}
            onClick={() => onExporter([etat.Cle], etat.Cle)}>
            {exportEnCours === etat.Cle ? <Loader2 size={14} className="spin" aria-hidden="true" /> : <FileSpreadsheet size={14} aria-hidden="true" />} Exporter cet état
          </button>
        </div>
      </header>

      <div className="table-wrapper cs-st-table">
        <table className="data-table">
          <thead>
            <tr>
              <th className="cs-st-nom">Assurés</th><th className="cs-nombre">Nbre</th><th>Option</th><th className="cs-nombre">Prime de base</th>
              <th className="cs-nombre">Majoration pour pathologie antérieure</th><th className="cs-nombre">Surprime d'âge</th>
              <th className="cs-nombre">{`Prime HT santé ${an}`}</th><th className="cs-nombre">{`Prime santé TTC ${an}`}</th>
              <th className="cs-nombre">{`Prime santé au ${au}`}</th><th className="cs-nombre">{`Dépenses au ${au}`}</th>
              <th className="cs-nombre">{`S/P au ${au}`}</th><th className="cs-nombre">Taux d'ajustement à appliquer</th>
              <th className="cs-nombre">{`Prime MINENE santé ${an + 1}`}</th><th className="cs-nombre">Prime individuelle accidents</th>
              <th className="cs-nombre">Prime RC chef de famille</th><th className="cs-nombre">{`Total MINENE ${an + 1}`}</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td className="cs-st-nom"><strong>{etat.Nom}</strong></td>
              <td className="cs-nombre">{entier(etat.Nombre)}</td>
              <td>{etat.Option || '-'}</td>
              <td className="cs-nombre">{francs(etat.PrimeBase)}</td>
              <td className="cs-nombre">{francs(etat.Pathologie)}</td>
              <td className="cs-nombre">{francs(etat.SurprimeAge)}</td>
              <td className="cs-nombre">{francs(etat.PrimeHT)}</td>
              <td className="cs-nombre">{francs(etat.PrimeTTC)}</td>
              <td className="cs-nombre">{francs(etat.PrimePeriode)}<span className="cs-sous-texte">{`${mois} mois`}</span></td>
              <td className="cs-nombre">{francs(etat.Depenses)}</td>
              <td className="cs-nombre">
                <SP valeur={etat.SP} taux={etat.TauxClause} />
                {etat.Tranche && <span className="cs-sous-texte">{etat.Tranche.Libelle}</span>}
              </td>
              <td className="cs-nombre">
                <span className="cs-st-taux-zone">
                  <input className="form-control cs-st-taux" inputMode="decimal" value={saisie ?? tauxEnTexte(etat.TauxClause)}
                    aria-label={`Taux d'ajustement de ${etat.Nom}, en pourcentage`} onChange={(e) => onSaisir(etat.Cle, e.target.value)} />
                  <span aria-hidden="true">%</span>
                </span>
              </td>
              <td className="cs-nombre"><strong>{francs(calcul.sante)}</strong></td>
              <td className="cs-nombre">{francs(etat.PrimeIA)}</td>
              <td className="cs-nombre">{francs(etat.PrimeRC)}</td>
              <td className="cs-nombre"><strong>{francs(calcul.total)}</strong></td>
            </tr>
          </tbody>
        </table>
      </div>

      <h3 className="cs-st-titre">{`LISTE DES ASSURES - Police SANTE P/C ${etat.Nom}`}</h3>
      <div className="table-wrapper cs-st-table">
        <table className="data-table">
          <thead>
            <tr>
              <th className="cs-nombre">Code famille</th><th className="cs-nombre">Matricule</th><th>Noms</th><th>Prénoms</th>
              <th>Sexe</th><th>Parenté</th><th>Date de naissance</th><th>Police</th><th>Option</th><th className="cs-nombre">Personnes</th>
              <th className="cs-nombre">{`Dépenses au ${au}`}</th>
            </tr>
          </thead>
          <tbody>
            {etat.Familles.map((f) => (
              <tr key={f.Cle}>
                <td className="cs-nombre">{f.Code || '-'}</td><td className="cs-nombre">{f.Matricule || '-'}</td>
                <td><strong>{f.Nom}</strong></td><td>{f.Prenoms}</td><td>{f.Sexe || '-'}</td><td>{f.Parente}</td>
                <td>{dateFr(f.Naissance) || '-'}</td><td>{f.Police}</td><td>{f.Option || '-'}</td>
                <td className="cs-nombre">{entier(f.Personnes)}</td><td className="cs-nombre">{francs(f.Depenses)}</td>
              </tr>
            ))}
            {etat.NonAttribuees > 0 && (
              <tr className="cs-st-ligne-hors">
                <td /><td /><td>Dépenses non attribuées à une famille</td><td colSpan={7} />
                <td className="cs-nombre">{francs(etat.NonAttribuees)}</td>
              </tr>
            )}
            {!etat.Familles.length && <tr><td colSpan={11} className="cs-vide">Aucune famille.</td></tr>}
          </tbody>
          <tfoot>
            <tr>
              <td /><td /><td>TOTAL</td><td colSpan={6} />
              <td className="cs-nombre">{entier(etat.Familles.reduce((s, f) => s + f.Personnes, 0))}</td>
              <td className="cs-nombre">{francs(etat.Depenses)}</td>
            </tr>
          </tfoot>
        </table>
      </div>
    </section>
  );
};

// ------------------------------------------------------------------ onglet
export const StatistiquesMinene = () => {
  const { success, error: toastError } = useToast();
  const [arrete, setArrete] = useState('');
  const [etat, setEtat] = useState({ donnees: null, chargement: true });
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
  const etats = useMemo(() => (donnees?.Etats || []).map((e) => ({ ...e, calcul: calculerEtat(e, saisies[e.Cle]) })), [donnees, saisies]);
  const recherche = sansAccent(texte.trim());
  const visibles = etats.filter((e) => !recherche || sansAccent(`${e.Nom} ${e.Polices.map((p) => p.Police).join(' ')}`).includes(recherche));
  const detail = ouvert && etats.find((e) => e.Cle === ouvert);
  const mois = useMemo(() => moisDeLaPeriode(donnees?.Du, donnees?.Arrete, donnees?.Releves), [donnees]);
  const somme = (lire) => visibles.reduce((s, e) => s + (Number(lire(e)) || 0), 0);
  const periode = somme((e) => e.PrimePeriode);
  const depenses = somme((e) => e.Depenses);
  const spGlobal = periode ? depenses / periode : null;
  const trancheGlobale = trancheDe(spGlobal, donnees?.Clause);
  const anSuivant = Number((donnees?.Arrete || '').slice(0, 4)) + 1 || '';

  const saisir = (cle, valeur) => setSaisies((s) => ({ ...s, [cle]: valeur }));
  const retablir = (cle) => setSaisies((s) => Object.fromEntries(Object.entries(s).filter(([c]) => c !== cle)));

  const exporter = async (cles, cle) => {
    setExportEnCours(cle);
    try {
      const taux = {};
      cles.forEach((c) => {
        const t = tauxSaisi(saisies[c]);
        if (t !== null) taux[c] = t;
      });
      const reponse = await consommationsApi.exporterStatistiquesMinene({ Arrete: donnees?.Arrete, Cles: cles, Taux: taux });
      const entete = reponse.headers?.['content-disposition'] || '';
      const nom = decodeURIComponent((entete.match(/filename="?([^";]+)"?/) || [])[1] || `ETAT DES CONSOMMATIONS ${String(donnees?.Arrete || '').slice(0, 4)} - MINENE SANTE.xlsx`);
      downloadBlob(reponse.data, nom);
      success('État des consommations exporté.');
    } catch (err) {
      let message = messageErreurApi(err);
      if (err?.response?.data instanceof Blob) {
        try { message = JSON.parse(await err.response.data.text()).error || message; } catch { /* message par défaut */ }
      }
      toastError(`État des consommations non produit : ${message}`);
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
        <label className="cs-filtre large">
          <span>Rechercher</span>
          <span className="cs-st-recherche">
            <Search size={14} aria-hidden="true" />
            <input className="form-control" value={texte} onChange={(e) => { setTexte(e.target.value); setOuvert(null); }} placeholder="Souscripteur ou police" />
          </span>
        </label>
        <button type="button" className="btn btn-primary cs-filtre-bouton cs-st-export" disabled={!visibles.length || !!exportEnCours || chargement}
          aria-busy={exportEnCours === 'liste'} onClick={() => exporter(visibles.map((e) => e.Cle), 'liste')}>
          {exportEnCours === 'liste' ? <Loader2 size={14} className="spin" aria-hidden="true" /> : <FileSpreadsheet size={14} aria-hidden="true" />}
          Exporter l'état des consommations
        </button>
        {mois.length > 0 && (
          <div className="cs-st-releves">
            <span>Relevés MINENE</span>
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
          <EtatMinene etat={detail} calcul={detail.calcul} arrete={donnees.Arrete} saisie={saisies[detail.Cle]} onSaisir={saisir} onRetablir={retablir}
            onExporter={exporter} exportEnCours={exportEnCours} onRetour={() => setOuvert(null)} />
        </div>
      )}

      {donnees && !detail && (
        <div className={`cs-pile${chargement ? ' cs-rechargement' : ''}`}>
          <div className="cs-tuiles larges">
            <Tuile libelle="Souscripteurs" valeur={entier(visibles.length)} detail={`${entier(somme((e) => e.Nombre))} familles`} />
            <Tuile libelle={`Prime santé au ${dateFr(donnees.Arrete)}`} valeur={francs(periode)} detail={`prime santé TTC ${francs(somme((e) => e.PrimeTTC))}`} />
            <Tuile libelle="Dépenses" valeur={francs(depenses)} />
            <Tuile libelle="S/P" valeur={<SP valeur={spGlobal} taux={trancheGlobale?.Taux ?? null} />} detail={trancheGlobale?.Libelle} />
            <Tuile libelle={`Primes MINENE ${anSuivant}`} valeur={francs(somme((e) => e.calcul.total))}
              detail={`santé ${francs(somme((e) => e.calcul.sante))}, IA et RC ${francs(somme((e) => e.PrimeIA + e.PrimeRC))}`} />
          </div>

          <section className="glass-panel cs-carte">
            <div className="table-wrapper cs-st-table">
              <table className="data-table">
                <thead>
                  <tr>
                    <th className="cs-st-nom">Souscripteur</th><th className="cs-nombre">Familles</th><th className="cs-nombre">Prime HT santé</th>
                    <th className="cs-nombre">Prime santé TTC</th><th className="cs-nombre">{`Prime santé au ${dateFr(donnees.Arrete)}`}</th>
                    <th className="cs-nombre">Dépenses</th><th className="cs-nombre">S/P</th><th className="cs-nombre">Taux d'ajustement</th>
                    <th className="cs-nombre">{`Total MINENE ${anSuivant}`}</th><th aria-label="Ouvrir" />
                  </tr>
                </thead>
                <tbody>
                  {visibles.map((e) => (
                    <tr key={e.Cle} className="cs-ligne-cliquable" onClick={() => setOuvert(e.Cle)}>
                      <td className="cs-st-nom">
                        <button type="button" className="cs-lien-ligne" onClick={(ev) => { ev.stopPropagation(); setOuvert(e.Cle); }}>{e.Nom}</button>
                        <span className="cs-sous-texte">{e.Polices.map((p) => p.Police).join(', ')}</span>
                      </td>
                      <td className="cs-nombre">{entier(e.Nombre)}<span className="cs-sous-texte">{e.Option}</span></td>
                      <td className="cs-nombre">{francs(e.PrimeHT)}</td>
                      <td className="cs-nombre">{francs(e.PrimeTTC)}</td>
                      <td className="cs-nombre">{francs(e.PrimePeriode)}<span className="cs-sous-texte">{`${String(e.Mois).replace('.', ',')} mois`}</span></td>
                      <td className="cs-nombre">{francs(e.Depenses)}</td>
                      <td className="cs-nombre"><SP valeur={e.SP} taux={e.TauxClause} /></td>
                      <td className="cs-nombre">{pct(e.calcul.taux, 2)}</td>
                      <td className="cs-nombre">{francs(e.calcul.total)}</td>
                      <td className="cs-nombre"><ChevronRight size={16} className="cs-muet" aria-hidden="true" /></td>
                    </tr>
                  ))}
                  {!visibles.length && (
                    <tr><td colSpan={10} className="cs-vide">{etats.length ? 'Aucun souscripteur ne correspond.' : `Aucune police MINENE Santé en vigueur au ${dateFr(donnees.Arrete)}.`}</td></tr>
                  )}
                </tbody>
              </table>
            </div>
          </section>

          {donnees.NonRattachees?.length > 0 && !recherche && (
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
