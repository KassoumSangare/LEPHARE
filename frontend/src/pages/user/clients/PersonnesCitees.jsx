import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { ArrowDown, ChevronDown, FileText, FolderOpen, Loader2, UserSearch } from 'lucide-react';
import { customerApi } from '../../../api/endpoints';
import { useAuth } from '../../../context/AuthContext';
import { dateFr } from '../../../utils/financeUtils';

/* Personnes nommées sur un contrat, un devis ou un certificat, clientes ou non (GET /api/client/personnes/,
   customer/personnes.py) : montrées sous le répertoire des clients et sous la recherche de la fiche client complète. */

const LETTRES_MINIMUM = 3;
const CITATIONS_VISIBLES = 3;
const VIDE = { chargement: false, erreur: '', total: 0, personnes: [] };
const COULEURS_STATUT = { 'En cours': 'badge-emerald', 'À venir': 'badge-blue', 'Devis': 'badge-amber', 'Résilié': 'badge-rose', 'Annulé': 'badge-rose' };

const pluriel = (n, mot) => `${n} ${mot}${n > 1 ? 's' : ''}`;

export const usePersonnesCitees = (terme) => {
  const [etat, setEtat] = useState(VIDE);
  useEffect(() => {
    const saisie = String(terme || '').trim();
    if ((saisie.match(/\p{L}/gu) || []).length < LETTRES_MINIMUM) { setEtat(VIDE); return undefined; }
    let actif = true;
    setEtat((e) => ({ ...e, chargement: true, erreur: '' }));
    const minuterie = setTimeout(async () => {
      try {
        const r = await customerApi.searchPersonnes(saisie);
        if (actif) setEtat({ chargement: false, erreur: '', total: r.Total || 0, personnes: r.Personnes || [] });
      } catch {
        if (actif) setEtat({ ...VIDE, erreur: 'La recherche dans les contrats et devis n’a pas abouti.' });
      }
    }, 350);
    return () => { actif = false; clearTimeout(minuterie); };
  }, [terme]);
  return etat;
};

// Compteur placé à côté de la recherche : amène à la liste des personnes, sous le tableau
export const RenvoiPersonnesCitees = ({ etat, cible }) => {
  if (etat.chargement && !etat.total) return <span className="pc-renvoi pc-attente" role="status"><Loader2 size={14} className="spin" aria-hidden="true" /> Contrats et devis</span>;
  if (!etat.total) return null;
  return (
    <button type="button" className="pc-renvoi" onClick={() => document.getElementById(cible)?.scrollIntoView({ behavior: 'smooth', block: 'start' })}>
      {pluriel(etat.total, 'personne')} sur les contrats et devis <ArrowDown size={14} aria-hidden="true" />
    </button>
  );
};

const Citation = ({ c, peutContrats, ouvrir }) => {
  const periode = c.Type === 'certificat' && c.DateEffet === c.DateExpiration
    ? dateFr(c.DateEffet)
    : [dateFr(c.DateEffet), dateFr(c.DateExpiration)].filter(Boolean).join(' au ');
  const numero = `${c.Type === 'devis' ? 'Devis ' : ''}${c.Numero || '-'}`;
  return (
    <li className="pc-citation">
      <span className="badge badge-blue pc-role">{c.Role}</span>
      <div className="pc-document">
        {c.Type === 'contrat' && peutContrats
          ? <button type="button" className="pc-lien pc-numero" onClick={() => ouvrir(`/user/contracts/${c.Id}`)}><FileText size={13} aria-hidden="true" /> {numero}</button>
          : <span className="pc-numero">{numero}</span>}
        <span className="pc-detail">{[c.Branche, c.Precision].filter(Boolean).join(' - ')}</span>
      </div>
      <div className="pc-souscripteur">
        <span className="pc-detail">Souscripteur</span>
        {c.IdSouscripteur
          ? <button type="button" className="pc-lien" onClick={() => ouvrir(`/user/clients/${c.IdSouscripteur}`)}>{c.Souscripteur || `Client n° ${c.IdSouscripteur}`}</button>
          : <span>{c.Souscripteur || '-'}</span>}
      </div>
      <div className="pc-periode">
        <span>{periode || '-'}</span>
        {c.Statut && <span className={`badge ${COULEURS_STATUT[c.Statut] || 'badge-slate'}`}>{c.Statut}</span>}
      </div>
    </li>
  );
};

const Personne = ({ p, peutContrats, ouvrir }) => {
  const [toutes, setToutes] = useState(false);
  const visibles = toutes ? p.Citations : p.Citations.slice(0, CITATIONS_VISIBLES);
  const reste = p.Citations.length - CITATIONS_VISIBLES;
  return (
    <article className="pc-personne">
      <header>
        <h3>{p.Nom}</h3>
        {p.DateNaissance && <span className="pc-detail">né(e) le {dateFr(p.DateNaissance)}</span>}
        <span className={`badge ${p.IdClient && !p.Archivee ? 'badge-emerald' : 'badge-slate'}`}>
          {!p.IdClient ? 'Sans fiche client' : p.Archivee ? 'Fiche archivée' : 'Fiche client'}
        </span>
        {p.IdClient && (
          <button type="button" className="btn btn-secondary pc-fiche" onClick={() => ouvrir(`/user/clients/${p.IdClient}`)}>
            <FolderOpen size={14} aria-hidden="true" /> Ouvrir la fiche
          </button>
        )}
      </header>
      {visibles.length > 0 && (
        <ul>{visibles.map((c, i) => <Citation key={`${c.Type}-${c.Id ?? c.Numero}-${c.Role}-${i}`} c={c} peutContrats={peutContrats} ouvrir={ouvrir} />)}</ul>
      )}
      {reste > 0 && (
        <button type="button" className={`pc-suite${toutes ? ' ouverte' : ''}`} aria-expanded={toutes} onClick={() => setToutes((v) => !v)}>
          <ChevronDown size={14} aria-hidden="true" /> {toutes ? 'Réduire' : `${pluriel(reste, 'autre')} ${reste > 1 ? 'documents' : 'document'}`}
        </button>
      )}
    </article>
  );
};

export const PersonnesCitees = ({ etat, id }) => {
  const navigate = useNavigate();
  const { peut } = useAuth();
  if (etat.erreur) return <p id={id} className="pc-erreur" role="alert">{etat.erreur}</p>;
  if (!etat.total) return null;
  const { personnes, total } = etat;
  return (
    <section id={id} className="glass-panel pc-section" aria-busy={etat.chargement} aria-label="Personnes citées sur les contrats et devis">
      <div className="pc-titre">
        <UserSearch size={20} aria-hidden="true" />
        <h2>Personnes citées sur les contrats et devis</h2>
        <span className="pc-detail" role="status">
          {total > personnes.length ? `${personnes.length} affichées sur ${total}, précisez le nom` : pluriel(total, 'personne')}
        </span>
      </div>
      <div className="pc-liste">
        {personnes.map((p, i) => (
          <Personne key={`${p.IdClient ?? ''}-${p.Nom}-${p.DateNaissance ?? i}`} p={p} peutContrats={peut('contrats.view')} ouvrir={navigate} />
        ))}
      </div>
    </section>
  );
};

export default PersonnesCitees;
