import React, { useEffect, useId, useRef, useState } from 'react';
import ReactDOM from 'react-dom';
import { ArrowLeft, CircleAlert, CircleCheck, Info, ListChecks, Plus, Trash2, TriangleAlert, X } from 'lucide-react';
import { Anime } from '../../../components/common/Cockpit';
import { decimal, entier, francs, francsCourts, pct } from '../sante/consommations/graphiques';

/* =========================================================================
   RAFAS (régime autofinancé d'assurance santé) : briques communes aux écrans de la branche. Styles des consommations santé (cs-*, palette
   validée en clair et en sombre) et compléments rafas-* en fin d'index.css.
   ========================================================================= */

export { decimal, entier, francs, francsCourts, pct };

export const dateFr = (iso) => (iso ? String(iso).slice(0, 10).split('-').reverse().join('/') : '-');
export const moisFr = (iso) => {
  if (!iso) return '-';
  const [a, m] = String(iso).slice(0, 7).split('-');
  return `${['Janvier', 'Février', 'Mars', 'Avril', 'Mai', 'Juin', 'Juillet', 'Août', 'Septembre', 'Octobre', 'Novembre', 'Décembre'][Number(m) - 1]} ${a}`;
};
export const libelleRang = (rang) => (Number(rang) === 0 ? 'Convention de base' : `Avenant n°${rang} de renouvellement`);
export const periode = (e) => (e ? `du ${dateFr(e.date_effet)} au ${dateFr(e.date_echeance)}` : '');
export const taux = (v) => `${String(Number(v) || 0).replace('.', ',')} %`;
export const nombre = (v) => (v === '' || v === null || v === undefined ? '' : Number(String(v).replace(/[\s  ]/g, '').replace(',', '.')));

/* Fonds : seuil d'alerte et montant d'un appel de fonds en francs (règle du 2026-12-09, migration production 0250), valeurs d'un exercice
   qui ne les porte pas encore */
export const SEUIL_ALERTE_FONDS = 15000000;
export const MONTANT_APPEL_FONDS = 40000000;
export const montantsFonds = (e) => ({
  seuil: e?.seuil_alerte_montant ?? SEUIL_ALERTE_FONDS,
  appel: e?.montant_appel ?? MONTANT_APPEL_FONDS,
});
/* Seuil d'alerte lisible : un groupe d'entités au même seuil le dit « par entité », à des seuils différents (2026-12-14 : CLUB SAINT MICHEL
   à 1 500 000 F) celui de chacune, plutôt que d'afficher la somme */
export const seuilFonds = (fonds) => {
  const entites = fonds?.ParEntite || [];
  const seuils = [...new Set(entites.map((e) => e.Seuil))];
  if (entites.length > 1) return seuils.length === 1 ? `${francs(seuils[0])} par entité` : entites.map((e) => `${francs(e.Seuil)} pour ${e.Entite}`).join(', ');
  return francs(fonds?.Seuil);
};

/* Entité d'un collège, règle du serveur (sante/rafas.py entite_de) : celle de sa police pour un collège repris du fichier du gestionnaire,
   sinon la partie du libellé avant le dernier « - » (« EXAT AGRICULTURE - CADRES »), sinon le souscripteur */
const majuscules = (t) => String(t || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toUpperCase().trim();
export const entiteCollege = (c, souscripteur = '') => {
  if (c.entite) return c.entite;
  const n = majuscules(c.libelle);
  if (/^(COLLEGE|EMPLOYES)\b/.test(n) || n.includes('%')) return String(souscripteur || '').trim();
  const morceaux = String(c.libelle || '').trim().split(/\s+-\s+/);
  return morceaux.length > 1 ? morceaux.slice(0, -1).join(' - ').trim() : String(souscripteur || '').trim();
};
export const memeNom = (a, b) => majuscules(a) === majuscules(b);

/* Sommaire d'un long écran : puces qui mènent aux sections (id des cartes) et suivent la section lue */
export const Sommaire = ({ sections }) => {
  const [actif, setActif] = useState(sections[0]?.id);
  const cles = sections.map((s) => s.id).join('|');
  useEffect(() => {
    if (typeof IntersectionObserver === 'undefined') return undefined;
    const observateur = new IntersectionObserver((entrees) => {
      const visibles = entrees.filter((e) => e.isIntersecting).sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top);
      if (visibles.length) setActif(visibles[0].target.id);
    }, { rootMargin: '-140px 0px -55% 0px' });
    cles.split('|').forEach((id) => { const el = document.getElementById(id); if (el) observateur.observe(el); });
    return () => observateur.disconnect();
  }, [cles]);
  const aller = (id) => {
    const el = document.getElementById(id);
    if (!el) return;
    setActif(id);
    const reduit = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
    window.scrollTo({ top: el.getBoundingClientRect().top + window.scrollY - 128, behavior: reduit ? 'auto' : 'smooth' });
  };
  return (
    <nav className="rafas-sommaire" aria-label="Sections de l'écran">
      {sections.map((s) => (
        <button key={s.id} type="button" className={`rafas-sommaire-lien${actif === s.id ? ' actif' : ''}`} aria-current={actif === s.id ? 'true' : undefined} onClick={() => aller(s.id)}>
          {s.icone && <s.icone size={14} aria-hidden="true" />}
          {s.libelle}
          {s.compte ? <span className={`rafas-sommaire-compte${s.ton ? ` ton-${s.ton}` : ''}`}>{s.compte}</span> : null}
        </button>
      ))}
    </nav>
  );
};

/* Montant en francs saisi avec ses milliers séparés (« 1 250 000 », demande du 2026-11-17) : la valeur transmise reste un nombre ; une case
   vidée transmet « vide » ('' ou null selon le champ : un plafond vide veut dire sans plafond, jamais 0) */
const milliers = (v) => (v === '' || v === null || v === undefined || Number.isNaN(Number(v)) ? '' : entier(v));
export const ChampMontant = ({ valeur, onChange, vide = '', className = '', ...autres }) => (
  <input
    {...autres}
    type="text"
    inputMode="numeric"
    className={`form-control rafas-nombre ${className}`.trim()}
    value={milliers(valeur)}
    onChange={(e) => {
      const chiffres = e.target.value.replace(/\D/g, '');
      onChange(chiffres === '' ? vide : Number(chiffres));
    }}
  />
);

export const TONS = {
  critique: { icone: CircleAlert, libelle: 'À traiter en priorité' },
  attention: { icone: TriangleAlert, libelle: 'À vérifier' },
  info: { icone: Info, libelle: 'Pour information' },
  bon: { icone: CircleCheck, libelle: 'Normal' },
};

export const Carte = ({ titre, sousTitre, actions, children, className = '', id }) => (
  <section className={`glass-panel cs-carte ${className}`} id={id}>
    {(titre || actions) && (
      <header className="cs-carte-entete">
        <div>
          {titre && <h2>{titre}</h2>}
          {sousTitre && <p>{sousTitre}</p>}
        </div>
        {actions && <div className="rafas-actions">{actions}</div>}
      </header>
    )}
    {children}
  </section>
);

/* En-tête d'un écran RAFAS : bandeau à fond dégradé, surtitre, pastille d'icône, titre, texte ou badges (children), actions à droite ;
   retour : { libelle, onClick } pour revenir au portefeuille */
export const Entete = ({ surtitre, icone: Icone, titre, children, actions, retour }) => (
  <header className="rafas-entete">
    <div className="rafas-entete-corps">
      {retour && <button type="button" className="rafas-entete-retour" onClick={retour.onClick}><ArrowLeft size={14} aria-hidden="true" />{retour.libelle}</button>}
      {surtitre && !retour && <span className="rafas-surtitre">{surtitre}</span>}
      <div className="rafas-entete-titre">
        {Icone && <span className="rafas-entete-icone" aria-hidden="true"><Icone size={22} /></span>}
        <h1 className="title-xl">{titre}</h1>
      </div>
      {children}
    </div>
    {actions && <div className="rafas-actions">{actions}</div>}
  </header>
);

/* Tuile d'indicateur : pastille d'icône, filet de teinte (ton : accent, bon, attention, critique), valeur, détail.
   nombre + format : le chiffre défile jusqu'à sa valeur (valeur exacte lue par les lecteurs d'écran). */
export const Tuile = ({ libelle, valeur, detail, ton, icone: Icone, nombre: montant, format = entier }) => (
  <div className={`cs-tuile rafas-tuile${ton ? ` rafas-tuile-${ton}` : ''}`}>
    <div className="rafas-tuile-tete">
      {Icone && <span className="rafas-tuile-icone" aria-hidden="true"><Icone size={16} /></span>}
      <span className="cs-tuile-libelle">{libelle}</span>
    </div>
    <div className="cs-tuile-corps">
      <div className="cs-tuile-valeur" title={typeof valeur === 'string' ? valeur : undefined}>
        {montant !== undefined && montant !== null ? <Anime valeur={montant} format={format} /> : valeur}
      </div>
    </div>
    {detail && <div className="cs-tuile-detail">{detail}</div>}
  </div>
);

export const Badge = ({ ton = 'neutre', icone: Icone, children, titre }) => (
  <span className={`cs-etat ton-${ton}`} title={titre}>{Icone && <Icone size={13} aria-hidden="true" />}{children}</span>
);

export const Vide = ({ texte, action }) => (
  <div className="rafas-vide etat-anime">
    <span className="rafas-vide-icone" aria-hidden="true"><ListChecks size={24} /></span>
    <p>{texte}</p>
    {action}
  </div>
);

export const Constats = ({ constats = [] }) => (
  <ul className="cs-constats en-grille">
    {constats.map((c) => {
      const Icone = (TONS[c.Ton] || TONS.info).icone;
      return (
        <li key={`${c.Titre}-${c.Texte.slice(0, 16)}`} className={`ton-${c.Ton}`}>
          <Icone size={16} aria-hidden="true" />
          <div><strong>{c.Titre}</strong><p>{c.Texte}</p></div>
        </li>
      );
    })}
  </ul>
);

/* Tableau de données : colonnes [{ cle, libelle, nombre, rendu(ligne) }], pied : ligne de total (objet), lignes cliquables avec onLigne */
export const Tableau = ({ colonnes, lignes, pied, vide = 'Aucune ligne.', onLigne, cle = (l, i) => i, compact, max }) => {
  const [tout, setTout] = useState(false);
  const affichees = max && !tout ? lignes.slice(0, max) : lignes;
  if (!lignes.length) return <p className="cs-vide">{vide}</p>;
  const cellule = (c, l) => (c.rendu ? c.rendu(l) : c.nombre && typeof l[c.cle] === 'number' ? entier(l[c.cle]) : l[c.cle] ?? '');
  return (
    <>
      <div className={`table-wrapper rafas-tableau${compact ? ' compact' : ''}`}>
        <table className="data-table">
          <thead><tr>{colonnes.map((c) => <th key={c.cle || c.libelle} className={c.nombre ? 'cs-nombre' : undefined}>{c.libelle}</th>)}</tr></thead>
          <tbody>
            {affichees.map((l, i) => (
              <tr key={cle(l, i)} className={onLigne ? 'rafas-cliquable' : undefined} onClick={onLigne ? () => onLigne(l) : undefined}
                tabIndex={onLigne ? 0 : undefined} onKeyDown={onLigne ? (e) => { if (e.key === 'Enter') onLigne(l); } : undefined}>
                {colonnes.map((c) => <td key={c.cle || c.libelle} className={c.nombre ? 'cs-nombre' : undefined}>{cellule(c, l)}</td>)}
              </tr>
            ))}
          </tbody>
          {pied && <tfoot><tr>{colonnes.map((c) => <td key={c.cle || c.libelle} className={c.nombre ? 'cs-nombre' : undefined}>{cellule(c, pied)}</td>)}</tr></tfoot>}
        </table>
      </div>
      {max && lignes.length > max && (
        <button type="button" className="cs-bouton-chiffres cs-plus" onClick={() => setTout((t) => !t)} aria-expanded={tout}>
          {tout ? 'Réduire' : `Voir les ${lignes.length - max} autres lignes`}
        </button>
      )}
    </>
  );
};

/* Effectif d'un fichier par entreprise et par collège AM/O ou CADRES (règle du 2026-12-10 : « EXAT et CLUB SAINT sont des entreprises, le
   collège est AM/O et CADRES »), filtrable par entreprise et par collège : lignes = Repartition de la lecture du fichier. */
export const RepartitionEffectif = ({ lignes = [] }) => {
  const [entreprise, setEntreprise] = useState('');
  const [college, setCollege] = useState('');
  if (!lignes.length) return null;
  const entreprises = [...new Set(lignes.map((l) => l.Entreprise))];
  const colleges = [...new Set(lignes.map((l) => l.College))];
  const gardees = lignes.filter((l) => (!entreprise || l.Entreprise === entreprise) && (!college || l.College === college));
  const somme = (cle) => gardees.reduce((s, l) => s + (Number(l[cle]) || 0), 0);
  const pied = { Entreprise: 'Total', College: '', Familles: somme('Familles'), A: somme('A'), C: somme('C'), E: somme('E'), Personnes: somme('Personnes') };
  return (
    <div className="rafas-repartition-effectif">
      {(entreprises.length > 1 || colleges.length > 1) && (
        <div className="rafas-filtres-liste">
          {entreprises.length > 1 && (
            <select className="form-control" value={entreprise} onChange={(e) => setEntreprise(e.target.value)} aria-label="Entreprise">
              <option value="">Toutes les entreprises</option>
              {entreprises.map((x) => <option key={x} value={x}>{x}</option>)}
            </select>
          )}
          {colleges.length > 1 && (
            <select className="form-control" value={college} onChange={(e) => setCollege(e.target.value)} aria-label="Collège">
              <option value="">Tous les collèges</option>
              {colleges.map((x) => <option key={x} value={x}>{x}</option>)}
            </select>
          )}
        </div>
      )}
      <Tableau compact cle={(l) => `${l.Entreprise}-${l.College}`} vide="Personne pour ce choix." pied={gardees.length > 1 ? pied : null} lignes={gardees} colonnes={[
        { cle: 'Entreprise', libelle: 'Entreprise' }, { cle: 'College', libelle: 'Collège' }, { cle: 'Familles', libelle: 'Familles', nombre: true },
        { cle: 'A', libelle: 'Assurés', nombre: true }, { cle: 'C', libelle: 'Conjoints', nombre: true }, { cle: 'E', libelle: 'Enfants', nombre: true },
        { cle: 'Personnes', libelle: 'Personnes', nombre: true },
      ]} />
    </div>
  );
};

export const Tiroir = ({ ouvert, onFermer, titre, sousTitre, icone: Icone = Info, children, large }) => {
  const id = useId();
  const fermer = useRef(null);
  const surFermeture = useRef(onFermer);
  surFermeture.current = onFermer;
  useEffect(() => {
    if (!ouvert) return undefined;
    const precedent = document.activeElement;
    fermer.current?.focus();
    const touche = (e) => { if (e.key === 'Escape') surFermeture.current(); };
    document.addEventListener('keydown', touche);
    const debordement = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => {
      document.removeEventListener('keydown', touche);
      document.body.style.overflow = debordement;
      precedent?.focus?.();
    };
  }, [ouvert]);
  if (!ouvert) return null;
  return ReactDOM.createPortal(
    <div className="cs-tiroir-fond" onMouseDown={(e) => { if (e.target === e.currentTarget) onFermer(); }}>
      <aside className={`cs-tiroir${large ? ' rafas-tiroir-large' : ''}`} role="dialog" aria-modal="true" aria-labelledby={id}>
        <header className="cs-tiroir-entete">
          <div>
            <h2 id={id}><Icone size={18} aria-hidden="true" />{titre}</h2>
            {sousTitre && <p>{sousTitre}</p>}
          </div>
          <button ref={fermer} type="button" className="cs-tiroir-fermer" onClick={onFermer} aria-label="Fermer"><X size={18} /></button>
        </header>
        <div className="cs-tiroir-corps">{children}</div>
      </aside>
    </div>,
    document.body,
  );
};

export const Champ = ({ libelle, aide, children, large, requis }) => (
  <label className={`form-group rafas-champ${large ? ' large' : ''}`}>
    <span className="form-label">{libelle}{requis && <span style={{ color: 'var(--accent-rose)' }} aria-hidden="true"> *</span>}</span>
    {children}
    {aide && <span className="champ-message aide">{aide}</span>}
  </label>
);

export const telecharger = (blob, nom) => {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = nom;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
};

export const nomFichier = (reponse, defaut) => {
  const entete = reponse?.headers?.['content-disposition'] || '';
  const m = /filename="?([^"]+)"?/.exec(entete);
  return m ? m[1] : defaut;
};

// ------------------------------------------------------------------ collèges et barème
export const budgetColleges = (colleges, tauxHonoraires, tauxCommission) => {
  const cotisations = colleges.reduce((s, c) => s + (Number(c.cotisation) || 0) * (Number(c.familles) || 0), 0);
  const honoraires = Math.round((cotisations * (Number(tauxHonoraires) || 0)) / 100);
  const commission = Math.round((cotisations * (Number(tauxCommission) || 0)) / 100);
  return { Cotisations: cotisations, Honoraires: honoraires, Commission: commission, Enveloppe: cotisations - honoraires - commission };
};

const RUBRIQUES = ['Soins ambulatoires', "Frais d'hospitalisation", 'Maternité et accouchement', 'Extension de couverture'];

export const EditeurBareme = ({ college, onChange, onFermer, lecture }) => {
  const lignes = college?.bareme || [];
  const modifier = (i, champ, valeur) => onChange(lignes.map((l, j) => (j === i ? { ...l, [champ]: valeur } : l)));
  return (
    <Tiroir ouvert={Boolean(college)} onFermer={onFermer} icone={ListChecks} large titre={`Barème de prise en charge : ${college?.libelle || ''}`}
      sousTitre="Taux, plafonds et observations du barème annexé à la convention ; les plafonds marqués servent aux contrôles (optique, dentaire).">
      <div className="table-wrapper rafas-tableau compact">
        <table className="data-table">
          <thead><tr><th>Rubrique</th><th>Prestation</th><th className="cs-nombre">Taux %</th><th className="cs-nombre">Plafond F</th><th>Observation</th><th>Garanti</th><th>Accord</th>{!lecture && <th aria-label="Retirer" />}</tr></thead>
          <tbody>
            {lignes.map((l, i) => (
              <tr key={i}>
                <td>{lecture ? l.Rubrique : <select className="form-control" value={l.Rubrique} onChange={(e) => modifier(i, 'Rubrique', e.target.value)}>{RUBRIQUES.map((r) => <option key={r}>{r}</option>)}</select>}</td>
                <td style={{ minWidth: 220 }}>{lecture ? l.Prestation : <input className="form-control" value={l.Prestation} onChange={(e) => modifier(i, 'Prestation', e.target.value)} />}</td>
                <td className="cs-nombre">{lecture ? (l.Taux ?? '') : <input className="form-control rafas-nombre" inputMode="decimal" value={l.Taux ?? ''} onChange={(e) => modifier(i, 'Taux', e.target.value === '' ? null : nombre(e.target.value))} />}</td>
                <td className="cs-nombre">{lecture ? (l.Plafond ? entier(l.Plafond) : '') : <ChampMontant valeur={l.Plafond} vide={null} aria-label="Plafond en francs" onChange={(v) => modifier(i, 'Plafond', v)} />}</td>
                <td>{lecture ? l.Observation : <input className="form-control" value={l.Observation} onChange={(e) => modifier(i, 'Observation', e.target.value)} />}</td>
                <td>{lecture ? (l.Garanti ? 'Oui' : 'Non') : <input type="checkbox" checked={!!l.Garanti} onChange={(e) => modifier(i, 'Garanti', e.target.checked)} aria-label="Garanti" />}</td>
                <td>{lecture ? (l.Accord ? 'Oui' : '') : <input type="checkbox" checked={!!l.Accord} onChange={(e) => modifier(i, 'Accord', e.target.checked)} aria-label="Accord préalable" />}</td>
                {!lecture && <td><button type="button" className="rafas-icone-bouton" onClick={() => onChange(lignes.filter((_, j) => j !== i))} aria-label="Retirer la ligne"><Trash2 size={15} /></button></td>}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {!lecture && (
        <button type="button" className="btn btn-secondary rafas-bouton" onClick={() => onChange([...lignes, { Rubrique: RUBRIQUES[0], Prestation: '', Taux: 80, Plafond: null, Observation: '', Garanti: true, Accord: false, Controle: '' }])}>
          <Plus size={15} /> Ajouter une prestation
        </button>
      )}
    </Tiroir>
  );
};

/* Collèges d'un exercice : libellé, catégorie, cotisation annuelle par famille, familles, plafond annuel par famille, barème.
   modeles : collèges types (barème de l'annexe I, plafond) par catégorie. */
export const EditeurColleges = ({ colleges, onChange, modeles, familiesReelles, exigerCotisation }) => {
  const [bareme, setBareme] = useState(null);
  const modifier = (i, champ, valeur) => onChange(colleges.map((c, j) => (j === i ? { ...c, [champ]: valeur } : c)));
  const ajouter = (categorie) => onChange([...colleges, { ...(modeles?.[categorie] || {}), code: '', libelle: '', categorie, cotisation: '', familles: '' }]);
  // Collèges repris du fichier : une cotisation saisie se reporte sur les collèges de la même catégorie encore sans cotisation
  const sansCotisation = (c) => colleges.filter((x) => x !== c && x.categorie === c.categorie && !Number(x.cotisation)).length;
  const reporter = (c) => onChange(colleges.map((x) => (x !== c && x.categorie === c.categorie && !Number(x.cotisation) ? { ...x, cotisation: c.cotisation } : x)));
  return (
    <div className="rafas-colleges">
      {colleges.length === 0 && <p className="cs-muet">Ajoutez les collèges de la convention : chacun a sa cotisation annuelle par famille et son barème.</p>}
      {colleges.map((c, i) => {
        const aSaisir = exigerCotisation && !Number(c.cotisation);
        const aide = familiesReelles?.[c.code] !== undefined ? `${entier(familiesReelles[c.code])} dans l'effectif`
          : c.beneficiaires ? `Fichier : ${entier(c.beneficiaires)} bénéficiaires` : undefined;
        return (
          <div key={c.code || `n${i}`} className={`rafas-college${aSaisir ? ' a-saisir' : ''}`}>
            <Champ libelle="Collège" requis>
              <input className="form-control" value={c.libelle} placeholder="Ex. EXAT AGRICULTURE - CADRES" onChange={(e) => modifier(i, 'libelle', e.target.value)} />
            </Champ>
            <Champ libelle="Catégorie">
              <select className="form-control" value={c.categorie} onChange={(e) => modifier(i, 'categorie', e.target.value)} title="AM/O : agents de maîtrise et ouvriers">
                <option value="AM/O">AM/O</option>
                <option value="CADRES">CADRES</option>
              </select>
            </Champ>
            <Champ libelle="Familles" aide={aide}>
              <input className="form-control rafas-nombre" inputMode="numeric" value={c.familles} onChange={(e) => modifier(i, 'familles', nombre(e.target.value))} />
            </Champ>
            <Champ libelle="Cotisation par famille (F)" requis
              aide={aSaisir ? 'Convention ou dernier avenant' : { convention: 'Cotisation de la convention', precedente: 'Convention précédente' }[c.cotisation_source]}>
              <ChampMontant className={aSaisir ? 'rafas-a-saisir' : ''} valeur={c.cotisation}
                autoFocus={exigerCotisation && i === colleges.findIndex((x) => !Number(x.cotisation))}
                onChange={(v) => onChange(colleges.map((x, j) => (j === i ? { ...x, cotisation: v, cotisation_source: '' } : x)))} />
            </Champ>
            <Champ libelle="Plafond annuel (F)">
              <ChampMontant valeur={c.plafond_famille} vide={null} onChange={(v) => modifier(i, 'plafond_famille', v)} />
            </Champ>
            <div className="rafas-college-budget">
              <span>Cotisations</span>
              <strong>{francs((Number(c.cotisation) || 0) * (Number(c.familles) || 0))}</strong>
              <button type="button" className="btn btn-link" style={{ padding: 0 }} onClick={() => setBareme(i)}>{`Barème : ${(c.bareme || []).length} lignes`}</button>
              {exigerCotisation && Number(c.cotisation) > 0 && sansCotisation(c) > 0 && (
                <button type="button" className="btn btn-link" style={{ padding: 0 }} onClick={() => reporter(c)}>
                  {`Même cotisation pour ${sansCotisation(c)} autre${sansCotisation(c) > 1 ? 's' : ''} ${c.categorie}`}
                </button>
              )}
            </div>
            <button type="button" className="rafas-icone-bouton rafas-college-retirer" onClick={() => onChange(colleges.filter((_, j) => j !== i))} aria-label={`Retirer le collège ${c.libelle}`}><Trash2 size={16} /></button>
          </div>
        );
      })}
      <div className="rafas-actions">
        <button type="button" className="btn btn-secondary rafas-bouton" onClick={() => ajouter('AM/O')}><Plus size={15} /> Collège AM/O</button>
        <button type="button" className="btn btn-secondary rafas-bouton" onClick={() => ajouter('CADRES')}><Plus size={15} /> Collège CADRES</button>
      </div>
      <EditeurBareme college={bareme === null ? null : colleges[bareme]} onFermer={() => setBareme(null)} onChange={(lignes) => modifier(bareme, 'bareme', lignes)} />
    </div>
  );
};
