import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle, Check, CheckCircle2, ChevronDown, ExternalLink, FileSpreadsheet, Loader2, RefreshCw, RotateCcw, Search, Upload, UserCheck, UserX, Users, X,
} from 'lucide-react';
import { consommationsApi } from '../../../../api/endpoints';
import { useToast } from '../../../../context/ToastContext';
import { confirmer } from '../../../../utils/dialogue';
import { dateFr, messageErreurApi } from '../../../../utils/financeUtils';
import { entier, francs } from './graphiques';

/* =========================================================================
   MINENE Santé : reconnaissance des assurés d'un fichier du gestionnaire avant son import (demande du 2026-12-14), calculée par
   sante/consommations_identification.py.
   - ImportMinene : fichier déposé, lu aussitôt ; assurés reconnus, personnes à vérifier, montants contrôlés ; l'import reste fermé tant
     qu'une personne est à vérifier ;
   - AssuresImportes : la même lecture sur les relevés déjà importés ;
   - Reconnaissance : l'écran commun. Une décision (assuré désigné, absente du contrat) est gardée pour les imports suivants, et se retire.
   ========================================================================= */

const LIENS = { A: 'Assuré principal', C: 'Conjoint', E: 'Enfant' };
const pluriel = (n, mot, mots) => `${entier(n)} ${Number(n) > 1 ? mots || `${mot}s` : mot}`;
const sansAccent = (t) => String(t || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toUpperCase();
const valeurEcart = (v) => (/^\d{4}-\d{2}-\d{2}/.test(String(v ?? '')) ? dateFr(v) : v || '-');
const naissance = (p) => (p.Naissance ? `naissance le ${dateFr(p.Naissance)}` : 'date de naissance absente');
const formule = (f) => [f.Formule, f.TauxExterne && `${Math.round(Number(f.TauxExterne))} %`].filter(Boolean).join(' ');

// ------------------------------------------------------------------ choix d'un assuré du contrat
const ListeAssures = ({ personne, assures, occupe, onChoisir }) => {
  const [texte, setTexte] = useState('');
  const recherche = sansAccent(texte.trim());
  const famille = personne.FamilleReconnue?.IdAdherent;
  const trouves = useMemo(() => {
    const rang = (a) => (famille && a.IdAdherent === famille ? 0 : sansAccent(a.Souscripteur) === sansAccent(personne.Entreprise) ? 1 : 2);
    return assures
      .filter((a) => !recherche || sansAccent(`${a.Nom} ${a.Principal} ${a.Police} ${a.Souscripteur}`).includes(recherche))
      .map((a, i) => [rang(a), i, a]).sort((x, y) => x[0] - y[0] || x[1] - y[1]).map((x) => x[2]);
  }, [assures, recherche, famille, personne.Entreprise]);
  return (
    <div className="rec-choix">
      <label className="rec-recherche">
        <Search size={15} aria-hidden="true" />
        <input className="form-control" value={texte} onChange={(e) => setTexte(e.target.value)} placeholder="Nom, famille ou police" aria-label="Rechercher un assuré du contrat" />
      </label>
      <ul>
        {trouves.slice(0, 8).map((a) => (
          <li key={a.IdAffilie}>
            <button type="button" disabled={occupe} onClick={() => onChoisir(a)}>
              <strong>{a.Nom}</strong>
              <span>{[LIENS[a.Lien], naissance(a), a.Lien !== 'A' && `famille de ${a.Principal}`, a.Souscripteur].filter(Boolean).join(', ')}</span>
            </button>
          </li>
        ))}
        {!trouves.length && <li className="rec-vide">Aucun assuré ne correspond.</li>}
      </ul>
      {trouves.length > 8 && <p className="rec-muet">{`${pluriel(trouves.length - 8, 'autre assuré', 'autres assurés')} : précisez le nom.`}</p>}
    </div>
  );
};

// ------------------------------------------------------------------ personne à vérifier
const AVerifier = ({ personne: p, assures, occupe, enregistrable, onDesigner, onAbsente }) => {
  const propositions = p.Propositions || [];
  const [choix, setChoix] = useState(false);
  const bloque = occupe || !enregistrable;
  return (
    <article className="rec-carte">
      <div className="rec-cote">
        <span className="rec-etiquette">Dans le fichier</span>
        <strong className="rec-nom">{p.Nom || `Matricule ${p.Matricule}`}</strong>
        <span>{[LIENS[p.Lien], naissance(p)].filter(Boolean).join(', ')}</span>
        {p.Lien !== 'A' && p.Assure && <span>{`Famille de ${p.Assure}`}</span>}
        <span>{p.Entreprise}</span>
        <span className="rec-chiffres">{`${pluriel(p.Prestations, 'prestation')}, ${francs(p.Rembourse)}`}</span>
      </div>
      <div className="rec-cote contrat">
        <span className="rec-etiquette">Dans le contrat</span>
        {propositions.map((m) => {
          const meme = p.Naissance && m.Naissance === p.Naissance;
          return (
            <div key={m.IdAffilie} className="rec-proposition">
              <div>
                <strong className="rec-nom">{m.Nom}</strong>
                <span>{[LIENS[m.Lien], m.Lien !== 'A' && `famille de ${m.Principal}`].filter(Boolean).join(', ')}</span>
                <span className={meme ? 'rec-bon' : 'rec-different'}>{naissance(m)}</span>
                <span>{[m.Souscripteur, m.Formule, m.Police].filter(Boolean).join(', ')}</span>
              </div>
              <button type="button" className="btn btn-primary rec-bouton" disabled={bloque} onClick={() => onDesigner(p, m)}>
                <Check size={16} aria-hidden="true" /> C'est cette personne
              </button>
            </div>
          );
        })}
        {!propositions.length && (
          <p className="rec-aucune">
            {p.AutreContrat ? `Assuré du contrat ${p.AutreContrat.Programme} ${p.AutreContrat.Police}, pas d'un contrat MINENE.`
              : p.FamilleReconnue ? `La famille de ${p.FamilleReconnue.Principal} est au contrat, pas cette personne.` : 'Aucun assuré à ce nom ni à cette date de naissance.'}
          </p>
        )}
        {choix && <ListeAssures personne={p} assures={assures} occupe={bloque} onChoisir={(a) => onDesigner(p, a)} />}
        <div className={`rec-actions${propositions.length ? '' : ' larges'}`}>
          <button type="button" className={propositions.length ? 'rec-lien' : 'btn btn-secondary rec-bouton'} aria-expanded={choix} onClick={() => setChoix((o) => !o)}>
            <Search size={15} aria-hidden="true" /> {propositions.length ? 'Choisir un autre assuré' : 'Choisir un assuré'}
          </button>
          <button type="button" className={propositions.length ? 'rec-lien' : 'btn btn-secondary rec-bouton'} disabled={bloque} onClick={() => onAbsente(p)}>
            <UserX size={15} aria-hidden="true" /> Absente du contrat
          </button>
        </div>
      </div>
    </article>
  );
};

// ------------------------------------------------------------------ familles reconnues
const Ecarts = ({ ecarts, hors }) => ((ecarts?.length || hors) ? (
  <ul className="rec-ecarts">
    {(ecarts || []).map((e) => (
      <li key={e.Libelle}><strong>{e.Libelle}</strong>{` : ${valeurEcart(e.Fichier)} dans le fichier, ${valeurEcart(e.Contrat)} au contrat`}</li>
    ))}
    {hors && <li><strong>Hors couverture</strong>{` : ${pluriel(hors.Prestations, 'prestation')}, ${francs(hors.Rembourse)}`}</li>}
  </ul>
) : null);

const PersonneReconnue = ({ personne: p, famille, assures, occupe, enregistrable, onDesigner, onAbsente, onRetirer }) => {
  const [choix, setChoix] = useState(false);
  const decidee = p.Mode === 'VERIFIE' || p.Statut === 'ABSENTE';
  const enAttente = p.Statut === 'A_VERIFIER' || p.Statut === 'NON_RECONNUE';
  const cible = { ...p, Entreprise: famille.Entreprise, FamilleReconnue: famille.Reconnue ? { IdAdherent: Number(famille.Cle) } : null };
  return (
    <li className="rec-personne">
      <div className="rec-personne-ligne">
        <div className="rec-identite">
          <strong>{p.Nom}</strong>
          <span>{[LIENS[p.Lien], naissance(p)].filter(Boolean).join(', ')}</span>
        </div>
        <span className={`rec-mode ${enAttente ? 'attente' : p.Statut === 'ABSENTE' ? 'absente' : 'bon'}`}>
          {enAttente ? 'À vérifier' : p.Statut === 'ABSENTE' ? 'Absente du contrat' : p.LibelleMode}
        </span>
        <span className="rec-chiffres">{`${pluriel(p.Prestations, 'prestation')}, ${francs(p.Rembourse)}`}</span>
        {enregistrable && !enAttente && (decidee ? (
          <button type="button" className="rec-lien" disabled={occupe} onClick={() => onRetirer(p)}><RotateCcw size={14} aria-hidden="true" /> Annuler la décision</button>
        ) : (
          <button type="button" className="rec-lien" aria-expanded={choix} onClick={() => setChoix((o) => !o)}>{choix ? 'Fermer' : 'Corriger'}</button>
        ))}
      </div>
      <Ecarts ecarts={p.Ecarts} hors={p.HorsCouverture} />
      {choix && (
        <>
          <ListeAssures personne={cible} assures={assures} occupe={occupe} onChoisir={(a) => onDesigner(cible, a)} />
          <div className="rec-actions">
            <button type="button" className="rec-lien" disabled={occupe} onClick={() => onAbsente(cible)}><UserX size={15} aria-hidden="true" /> Absente du contrat</button>
          </div>
        </>
      )}
    </li>
  );
};

const Famille = ({ famille: f, ...actions }) => {
  const [ouverte, setOuverte] = useState(false);
  const ton = f.AVerifier ? 'attente' : f.NombreEcarts ? 'ecart' : f.Reconnue ? 'bon' : 'attente';
  return (
    <li className={`rec-famille${ouverte ? ' ouverte' : ''}`}>
      <button type="button" className="rec-famille-tete" aria-expanded={ouverte} onClick={() => setOuverte((o) => !o)}>
        <span className={`rec-pastille ${ton}`} aria-hidden="true">{ton === 'bon' ? <Check size={14} /> : <AlertTriangle size={13} />}</span>
        <span className="rec-identite">
          <strong>{f.Assure}</strong>
          <span>{f.Reconnue ? [formule(f), f.Police, f.EnVigueur === false && 'contrat échu ou sorti'].filter(Boolean).join(', ') : f.AVerifier ? 'Contrat à confirmer' : 'Famille sans contrat MINENE'}</span>
        </span>
        <span className="rec-famille-etat">
          {f.AVerifier ? pluriel(f.AVerifier, 'personne à vérifier', 'personnes à vérifier') : f.NombreEcarts ? pluriel(f.NombreEcarts, 'écart') : pluriel(f.Personnes.length, 'personne')}
        </span>
        <span className="rec-chiffres">{francs(f.Rembourse)}</span>
        <ChevronDown size={17} className="rec-fleche" aria-hidden="true" />
      </button>
      {ouverte && (
        <div className="rec-famille-corps">
          <Ecarts ecarts={f.Ecarts} />
          <ul>{f.Personnes.map((p) => <PersonneReconnue key={p.Matricule} personne={p} famille={f} {...actions} />)}</ul>
          {f.IdContrat && (
            <a className="rec-lien" href={`/user/contracts/${f.IdContrat}`} target="_blank" rel="noreferrer"><ExternalLink size={14} aria-hidden="true" /> Ouvrir le contrat</a>
          )}
        </div>
      )}
    </li>
  );
};

// ------------------------------------------------------------------ écran commun
export const Reconnaissance = ({ donnees, occupe, onDecision, onRetirer }) => {
  const r = donnees.Resume;
  const [ecartsSeuls, setEcartsSeuls] = useState(false);
  const enregistrable = donnees.Memorisable;
  const entreprises = useMemo(() => {
    const groupes = new Map();
    donnees.Familles.filter((f) => !ecartsSeuls || f.NombreEcarts || f.AVerifier).forEach((f) => {
      if (!groupes.has(f.Entreprise)) groupes.set(f.Entreprise, []);
      groupes.get(f.Entreprise).push(f);
    });
    return [...groupes];
  }, [donnees, ecartsSeuls]);
  const montants = donnees.Montants;
  const designer = (p, m) => onDecision(p, m);
  const absente = async (p) => {
    if (!(await confirmer({
      titre: 'Absente du contrat',
      message: `${p.Nom} n'est pas dans le contrat MINENE. Sa consommation de ${francs(p.Rembourse)} reste comptée avec sa famille.`,
      confirmer: 'Absente du contrat',
      ton: 'attention',
    }))) return;
    onDecision(p, null);
  };
  const actions = { assures: donnees.Assures, occupe, enregistrable, onDesigner: designer, onAbsente: absente, onRetirer };
  const part = r.Personnes ? (r.Reconnues / r.Personnes) * 100 : 0;
  return (
    <div className={`rec${occupe ? ' occupe' : ''}`} aria-busy={occupe}>
      <div className="rec-bilan">
        <div className="rec-bilan-principal">
          <strong>{entier(r.Reconnues)}<small>{` / ${entier(r.Personnes)}`}</small></strong>
          <span>{r.Personnes > 1 ? 'assurés reconnus' : 'assuré reconnu'}</span>
          <div className="rec-barre" aria-hidden="true">
            <span className="bon" style={{ width: `${part}%` }} />
            <span className="absente" style={{ width: `${r.Personnes ? (r.Absentes / r.Personnes) * 100 : 0}%` }} />
            <span className="attente" style={{ width: `${r.Personnes ? (r.AVerifier / r.Personnes) * 100 : 0}%` }} />
          </div>
        </div>
        <ul className="rec-bilan-liste">
          <li className={r.AVerifier ? 'attente' : 'bon'}>
            {r.AVerifier ? <AlertTriangle size={16} aria-hidden="true" /> : <CheckCircle2 size={16} aria-hidden="true" />}
            {r.AVerifier ? pluriel(r.AVerifier, 'personne à vérifier', 'personnes à vérifier') : 'Aucune personne à vérifier'}
          </li>
          <li className={r.FamillesReconnues === r.Familles ? 'bon' : 'attente'}>
            <Users size={16} aria-hidden="true" /> {`${entier(r.FamillesReconnues)} ${r.Familles > 1 ? 'familles' : 'famille'} sur ${entier(r.Familles)}, ${pluriel(r.Entreprises, 'entreprise')}`}
          </li>
          <li className={montants.Ecarts.length ? 'ecart' : 'bon'}>
            {montants.Ecarts.length ? <AlertTriangle size={16} aria-hidden="true" /> : <CheckCircle2 size={16} aria-hidden="true" />}
            {`${entier(montants.Conformes)} montants conformes sur ${entier(montants.Controlees)}`}
          </li>
        </ul>
      </div>

      {donnees.AVerifier.length > 0 && (
        <section className="rec-bloc">
          <h3>À vérifier</h3>
          {!enregistrable && <p className="rec-alerte"><AlertTriangle size={15} aria-hidden="true" /> Mise à jour de la base à appliquer avant de confirmer un assuré (migration production 0256).</p>}
          <div className="rec-cartes">
            {donnees.AVerifier.map((p) => (
              <AVerifier key={p.Matricule} personne={p} assures={donnees.Assures} occupe={occupe} enregistrable={enregistrable} onDesigner={designer} onAbsente={absente} />
            ))}
          </div>
        </section>
      )}

      {montants.Ecarts.length > 0 && (
        <section className="rec-bloc">
          <h3>Montants différents du contrat</h3>
          <div className="table-wrapper">
            <table className="data-table rec-table">
              <thead><tr><th>Assuré</th><th>Soins</th><th className="cs-nombre">Réclamé</th><th className="cs-nombre">Taux du contrat</th><th className="cs-nombre">Attendu</th><th className="cs-nombre">Remboursé</th><th className="cs-nombre">Écart</th></tr></thead>
              <tbody>
                {montants.Ecarts.map((m) => (
                  <tr key={m.NumeroPrest}>
                    <td>{m.Nom}<span className="cs-sous-texte">{m.Entreprise}</span></td>
                    <td>{dateFr(m.Soins)}<span className="cs-sous-texte">{m.Poste}</span></td>
                    <td className="cs-nombre">{francs(m.Reclame)}</td><td className="cs-nombre">{`${Math.round(Number(m.Taux))} %`}</td>
                    <td className="cs-nombre">{francs(m.Attendu)}</td><td className="cs-nombre">{francs(m.Rembourse)}</td>
                    <td className="cs-nombre"><strong className="rec-different">{`${Number(m.Ecart) > 0 ? '+' : ''}${francs(m.Ecart)}`}</strong></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      <section className="rec-bloc">
        <div className="rec-bloc-tete">
          <h3>Assurés par entreprise</h3>
          {r.Ecarts > 0 && (
            <button type="button" className={`cs-pastille${ecartsSeuls ? ' active' : ''}`} aria-pressed={ecartsSeuls} onClick={() => setEcartsSeuls((v) => !v)}>
              {`Avec écarts (${entier(r.Ecarts)})`}
            </button>
          )}
        </div>
        {entreprises.map(([nom, familles]) => (
          <div key={nom || '-'} className="rec-entreprise">
            <h4>{nom || 'Sans entreprise'}<span>{`${pluriel(familles.length, 'famille')}, ${francs(familles.reduce((s, f) => s + Number(f.Rembourse || 0), 0))}`}</span></h4>
            <ul>{familles.map((f) => <Famille key={f.Cle} famille={f} {...actions} />)}</ul>
          </div>
        ))}
      </section>
    </div>
  );
};

// Décision enregistrée puis écran relu : commune au fichier déposé et aux relevés déjà importés
const useDecisions = (relire, onChange) => {
  const { success, error: toastError } = useToast();
  const [occupe, setOccupe] = useState(false);
  const executer = async (action, message) => {
    setOccupe(true);
    try {
      await action();
      success(message);
      await relire();
      onChange?.();
    } catch (err) {
      toastError(messageErreurApi(err));
    } finally {
      setOccupe(false);
    }
  };
  const decider = (p, membre) => executer(
    () => consommationsApi.confirmerRattachement({ MatriculeBeneficiaire: p.Matricule, MatriculeAssure: p.Famille || Math.floor(p.Matricule / 100), Nom: p.Nom, IdAffilie: membre?.IdAffilie || null }),
    membre ? `${p.Nom} : assuré retenu.` : `${p.Nom} : absente du contrat.`,
  );
  const retirer = (p) => executer(() => consommationsApi.retirerRattachement(p.Matricule), `${p.Nom} : décision annulée.`);
  return [occupe, decider, retirer];
};

// ------------------------------------------------------------------ import d'un fichier
export const ImportMinene = ({ onImporte }) => {
  const { success, error: toastError } = useToast();
  const [fichier, setFichier] = useState(null);
  const [analyse, setAnalyse] = useState(null);
  const [etape, setEtape] = useState(''); // lecture, import
  const [survol, setSurvol] = useState(false);
  const champ = useRef(null);

  const lire = async (f) => setAnalyse(await consommationsApi.analyser(f, undefined, 'minene'));
  const deposer = async (f) => {
    if (!f) return;
    setFichier(f);
    setAnalyse(null);
    setEtape('lecture');
    try {
      await lire(f);
    } catch (err) {
      setFichier(null);
      toastError(messageErreurApi(err));
    } finally {
      setEtape('');
      if (champ.current) champ.current.value = '';
    }
  };
  const fermer = () => { setFichier(null); setAnalyse(null); };
  const [occupe, decider, retirer] = useDecisions(() => lire(fichier), onImporte);

  const importer = async () => {
    setEtape('import');
    try {
      const r = await consommationsApi.importer(fichier, undefined, undefined, 'minene');
      success(`Relevé importé : ${pluriel(r.Nouvelles, 'prestation nouvelle', 'prestations nouvelles')}${r.CloturesCompletees ? `, ${pluriel(r.CloturesCompletees, 'date de clôture complétée', 'dates de clôture complétées')}` : ''}.`);
      fermer();
      onImporte?.();
    } catch (err) {
      toastError(messageErreurApi(err));
    } finally {
      setEtape('');
    }
  };

  const reconnaissance = analyse?.Reconnaissance;
  const restantes = reconnaissance?.Memorisable ? reconnaissance.Resume.AVerifier : 0;
  const faits = analyse ? [
    `${pluriel(analyse.Nouvelles, 'prestation nouvelle', 'prestations nouvelles')}`,
    analyse.Connues > 0 && `${entier(analyse.Connues)} déjà importées`,
    `${francs(analyse.Rembourse)} remboursés`,
    analyse.ClotureDu && (analyse.ClotureDu === analyse.ClotureAu ? `clôture du ${dateFr(analyse.ClotureDu)}` : `clôtures du ${dateFr(analyse.ClotureDu)} au ${dateFr(analyse.ClotureAu)}`),
    analyse.MontantsChanges > 0 && `${pluriel(analyse.MontantsChanges, 'montant changé', 'montants changés')}, non réécrits`,
    analyse.DatesCorrigees > 0 && pluriel(analyse.DatesCorrigees, 'date corrigée', 'dates corrigées'),
    analyse.CloturesCompletees > 0 && pluriel(analyse.CloturesCompletees, 'clôture à compléter', 'clôtures à compléter'),
  ].filter(Boolean) : [];

  return (
    <section className="glass-panel rec-panneau">
      <h2>Importer un relevé MINENE</h2>
      <input ref={champ} id="imp-fichier" type="file" accept=".xlsx,.xls" className="rec-fichier-cache" aria-label="Relevé MINENE au format Excel" onChange={(e) => deposer(e.target.files?.[0])} />
      {!analyse && (
        <button type="button" className={`rec-depot${survol ? ' survol' : ''}`} disabled={etape === 'lecture'} aria-busy={etape === 'lecture'} onClick={() => champ.current?.click()}
          onDragOver={(e) => { e.preventDefault(); setSurvol(true); }} onDragLeave={() => setSurvol(false)}
          onDrop={(e) => { e.preventDefault(); setSurvol(false); deposer(e.dataTransfer.files?.[0]); }}>
          {etape === 'lecture' ? <Loader2 size={30} className="spin" aria-hidden="true" /> : <FileSpreadsheet size={30} aria-hidden="true" />}
          <strong>{etape === 'lecture' ? 'Recherche des assurés…' : 'Déposez le fichier Excel'}</strong>
          <span>{etape === 'lecture' ? fichier?.name : 'ou cliquez pour le choisir'}</span>
        </button>
      )}
      {analyse && (
        <>
          <div className="rec-fichier">
            <FileSpreadsheet size={22} aria-hidden="true" />
            <div><strong>{fichier?.name}</strong><span>{faits.join(', ')}</span></div>
            <button type="button" className="rec-lien" disabled={!!etape || occupe} onClick={() => deposer(fichier)}><RefreshCw size={14} aria-hidden="true" /> Relire</button>
            <button type="button" className="rec-lien" disabled={!!etape || occupe} onClick={fermer}><X size={15} aria-hidden="true" /> Changer de fichier</button>
          </div>
          {analyse.ColonnesManquantes?.length > 0 && <p className="rec-alerte"><AlertTriangle size={15} aria-hidden="true" /> {`Feuilles écartées, colonnes absentes : ${analyse.ColonnesManquantes.join(' ; ')}`}</p>}
          {analyse.RienANouveau && (
            <p className="rec-alerte"><AlertTriangle size={15} aria-hidden="true" />
              {`Fichier déjà importé${analyse.DejaImporte?.length ? ` (${analyse.DejaImporte.map((o) => `« ${o.Fichier} »${o.Date ? ` du ${dateFr(o.Date)}` : ''}`).join(', ')})` : ''} : rien de nouveau à enregistrer.`}
            </p>
          )}
          {reconnaissance && <Reconnaissance donnees={reconnaissance} occupe={occupe || !!etape} onDecision={decider} onRetirer={retirer} />}
          {!analyse.RienANouveau && (
            <div className="rec-pied">
              <button type="button" className="btn btn-primary rec-bouton" disabled={!!etape || occupe || restantes > 0} aria-busy={etape === 'import'} onClick={importer}>
                {etape === 'import' ? <Loader2 size={16} className="spin" aria-hidden="true" /> : <Upload size={16} aria-hidden="true" />} {`Importer ${pluriel(analyse.Nouvelles, 'prestation')}`}
              </button>
              <span className={restantes ? 'attente' : 'bon'}>
                {restantes ? <AlertTriangle size={17} aria-hidden="true" /> : <UserCheck size={17} aria-hidden="true" />}
                {restantes ? `${pluriel(restantes, 'personne à vérifier', 'personnes à vérifier')} avant l'import` : 'Prêt à importer'}
              </span>
            </div>
          )}
        </>
      )}
    </section>
  );
};

// ------------------------------------------------------------------ relevés déjà importés
export const AssuresImportes = ({ version, onChange }) => {
  const { error: toastError } = useToast();
  const [donnees, setDonnees] = useState(null);
  const [ouvert, setOuvert] = useState(false);
  const lire = useCallback(async () => setDonnees(await consommationsApi.rattachements()), []);
  useEffect(() => {
    let annule = false;
    consommationsApi.rattachements().then((d) => { if (!annule) setDonnees(d); })
      .catch((err) => { if (!annule) toastError(`Assurés des relevés indisponibles : ${messageErreurApi(err)}`); });
    return () => { annule = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [version]);
  const [occupe, decider, retirer] = useDecisions(lire, onChange);
  if (!donnees?.Resume.Personnes) return null;
  const { AVerifier: restantes, Reconnues, Personnes } = donnees.Resume;
  return (
    <section className="glass-panel rec-panneau">
      <button type="button" className="rec-panneau-tete" aria-expanded={ouvert} onClick={() => setOuvert((o) => !o)}>
        <h2>{`Assurés des relevés importés en ${String(donnees.Arrete).slice(0, 4)}`}</h2>
        <span className={restantes ? 'attente' : 'bon'}>
          {restantes ? <AlertTriangle size={16} aria-hidden="true" /> : <CheckCircle2 size={16} aria-hidden="true" />}
          {restantes ? `${entier(restantes)} à vérifier` : `${entier(Reconnues)} reconnus sur ${entier(Personnes)}`}
        </span>
        <ChevronDown size={18} className="rec-fleche" aria-hidden="true" />
      </button>
      {ouvert && <Reconnaissance donnees={donnees} occupe={occupe} onDecision={decider} onRetirer={retirer} />}
    </section>
  );
};
