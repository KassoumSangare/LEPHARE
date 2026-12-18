import React, { useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { ChevronDown, ChevronLeft, ChevronRight, FileUp, Home, Loader2, Search, UserCheck, UserMinus, UserPlus, Users } from 'lucide-react';
import { rafasApi } from '../../../api/endpoints';
import { useToast } from '../../../context/ToastContext';
import { aLeDroit } from '../../../utils/droits';
import { messageErreurApi } from '../../../utils/financeUtils';
import { BarresClassees, Jauge, Pyramide } from '../sante/consommations/graphiques';
import { Badge, Carte, Tableau, Tiroir, Tuile, dateFr, entier, francs, francsCourts, pct } from './rafasCommun';
import StatistiquesEffectif from './StatistiquesEffectif';

/* Effectif de la période (effectif du gestionnaire retenu pour la fin de période) : mouvements sur un an, personnes par collège et
   catégorie, âges, statuts, zones de concentration ; liste des bénéficiaires et fiche de chaque famille (consommation de l'exercice face au
   plafond annuel). L'effectif se met à jour par incorporation ou retrait de familles (onglet Fonds, avenant) ou par un nouvel effectif du
   gestionnaire (onglet Fichiers du gestionnaire). */

// Personnes par collège et catégorie, ou par zone de concentration et catégorie (demande du 2026-12-10, feuille « REPARTION » d'OREOLE) :
// assurés (A), conjoints (C), enfants (E), total et part
const RepartitionPersonnes = ({ r }) => {
  const [vue, setVue] = useState('college');
  if (!r || !r.Colleges?.length) return null;
  const cats = r.Categories;
  const autres = r.Colleges.some((l) => l.Autres > 0);
  const classe = (niveau) => (niveau === 'total' ? 'rafas-ligne-total' : niveau === 'categorie' ? 'rafas-ligne-categorie' : undefined);
  return (
    <Carte titre="Personnes par collège et catégorie" sousTitre="Effectif retenu : A assurés, C conjoints, E enfants."
      actions={(
        <div className="rafas-repartition-bascule" role="group" aria-label="Regroupement">
          {[['college', 'Par collège'], ['zone', 'Par zone']].map(([cle, libelle]) => (
            <button key={cle} type="button" aria-pressed={vue === cle} onClick={() => setVue(cle)}>{libelle}</button>
          ))}
        </div>
      )}>
      <div className="table-wrapper rafas-tableau compact rafas-repartition">
        {vue === 'college' ? (
          <table className="data-table">
            <thead>
              <tr>
                <th>Collège</th><th>Catégorie</th><th className="cs-nombre" title="Assurés">A</th><th className="cs-nombre" title="Conjoints">C</th>
                <th className="cs-nombre" title="Enfants">E</th>{autres && <th className="cs-nombre">Autres</th>}<th className="cs-nombre">Personnes</th>
                <th className="cs-nombre">Familles</th><th className="cs-nombre">%</th>
              </tr>
            </thead>
            <tbody>
              {r.Colleges.map((l) => (
                <tr key={l.Code} className={classe(l.Niveau)}>
                  <td>{l.Libelle}</td><td>{l.Niveau === 'college' ? l.Categorie : ''}</td>
                  <td className="cs-nombre">{entier(l.A)}</td><td className="cs-nombre">{entier(l.C)}</td><td className="cs-nombre">{entier(l.E)}</td>
                  {autres && <td className="cs-nombre">{entier(l.Autres)}</td>}
                  <td className="cs-nombre"><strong>{entier(l.Total)}</strong></td><td className="cs-nombre">{entier(l.Familles)}</td>
                  <td className="cs-nombre">{pct(l.Part, 1)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <table className="data-table">
            <thead>
              <tr>
                <th rowSpan={2}>Zone de concentration</th>
                {cats.map((c) => <th key={c} colSpan={5} className="rafas-groupe">{c}</th>)}
                <th colSpan={2} className="rafas-groupe">Total général</th>
              </tr>
              <tr>
                {cats.map((c) => (
                  <React.Fragment key={c}>
                    <th className="cs-nombre rafas-groupe" title="Assurés">A</th><th className="cs-nombre" title="Conjoints">C</th>
                    <th className="cs-nombre" title="Enfants">E</th><th className="cs-nombre">Nombre</th><th className="cs-nombre">%</th>
                  </React.Fragment>
                ))}
                <th className="cs-nombre rafas-groupe">Nombre</th><th className="cs-nombre">%</th>
              </tr>
            </thead>
            <tbody>
              {r.Zones.map((z) => (
                <tr key={z.Zone} className={classe(z.Niveau)}>
                  <td>{z.Zone}</td>
                  {cats.map((c) => {
                    const x = z.ParCategorie[c] || {};
                    return (
                      <React.Fragment key={c}>
                        <td className="cs-nombre rafas-groupe">{entier(x.A)}</td><td className="cs-nombre">{entier(x.C)}</td><td className="cs-nombre">{entier(x.E)}</td>
                        <td className="cs-nombre"><strong>{entier(x.Total)}</strong></td><td className="cs-nombre">{pct(x.Part, 1)}</td>
                      </React.Fragment>
                    );
                  })}
                  <td className="cs-nombre rafas-groupe"><strong>{entier(z.Total)}</strong></td><td className="cs-nombre">{pct(z.Part, 1)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </Carte>
  );
};

// Mise à jour de l'effectif : incorporation ou retrait de familles en cours de période (avenant, onglet Fonds) ; nouvel effectif du gestionnaire
const MiseAJourEffectif = () => {
  const [, setParams] = useSearchParams();
  const gerer = aLeDroit('rafas.manage');
  const importer = aLeDroit('rafas.import');
  if (!gerer && !importer) return null;
  const aller = (onglet, mouvement) => setParams((p) => {
    const n = new URLSearchParams(p);
    n.set('onglet', onglet);
    if (mouvement) n.set('mouvement', mouvement);
    return n;
  }, { replace: true });
  return (
    <div className="rafas-maj-effectif">
      {gerer && <button type="button" className="btn btn-primary rafas-bouton" onClick={() => aller('fonds', 'INCORPORATION')}><UserPlus size={15} /> Incorporer des familles</button>}
      {gerer && <button type="button" className="btn btn-secondary rafas-bouton" onClick={() => aller('fonds', 'RETRAIT')}><UserMinus size={15} /> Retirer des familles</button>}
      {importer && <button type="button" className="btn btn-secondary rafas-bouton" onClick={() => aller('imports')}><FileUp size={15} /> Importer un nouvel effectif</button>}
    </div>
  );
};

export const FicheFamille = ({ id, matricule, onFermer }) => {
  const { error: toastError } = useToast();
  const [f, setF] = useState(null);
  useEffect(() => {
    setF(null);
    if (!matricule) return;
    rafasApi.famille(id, matricule).then(setF).catch((err) => toastError(messageErreurApi(err)));
  }, [id, matricule, toastError]);
  const ton = f?.Taux > 1 ? 'critique' : f?.Taux >= 0.8 ? 'attention' : 'normal';
  return (
    <Tiroir ouvert={Boolean(matricule)} onFermer={onFermer} icone={Users} titre={f ? f.Adherent || `Famille ${matricule}` : 'Famille'}
      sousTitre={f ? `Matricule adhérent ${matricule} - ${f.College} - exercice du ${dateFr(f.Exercice.Du)} au ${dateFr(f.Exercice.Au).slice(3)}` : 'Chargement…'}>
      {!f ? <div className="rafas-chargement"><Loader2 size={20} className="spin" /> Chargement…</div> : (
        <>
          <div className="cs-tiroir-bloc">
            <h3>Plafond annuel de la famille</h3>
            <div className="cs-heros-ligne"><span><strong>{francs(f.Consomme)}</strong> remboursés sur l'exercice</span><span className="cs-muet">{f.Plafond ? `plafond ${francs(f.Plafond)}` : 'plafond non fixé'}</span></div>
            {f.Plafond && <Jauge taux={f.Taux} ton={ton} libelle={`${pct(f.Taux)} du plafond annuel consommé`} />}
          </div>
          <div className="cs-tiroir-bloc">
            <h3>{`Membres de la famille (${f.Membres.length})`}</h3>
            <Tableau compact vide="Famille absente du dernier effectif du gestionnaire." colonnes={[
              { cle: 'Nom', libelle: 'Bénéficiaire' }, { cle: 'Statut', libelle: 'Statut' }, { cle: 'Age', libelle: 'Âge', nombre: true },
              { cle: 'Entree', libelle: 'Entrée', rendu: (m) => dateFr(m.Entree) }, { cle: 'Actes', libelle: 'Actes', nombre: true },
              { cle: 'Depenses', libelle: 'Remboursé', nombre: true, rendu: (m) => francs(m.Depenses) },
            ]} lignes={f.Membres} />
          </div>
          {f.Familles.length > 0 && (
            <div className="cs-tiroir-bloc">
              <h3>Par famille de prestation</h3>
              <BarresClassees lignes={f.Familles.map((x) => ({ cle: x.Famille, libelle: x.Famille || 'Non renseignée', valeur: x.Depenses, annexes: [entier(x.Actes)] }))} colonnes={['Actes']} />
            </div>
          )}
          <div className="cs-tiroir-bloc">
            <h3>{`Prestations de l'exercice (${f.Prestations.length}${f.Prestations.length === 200 ? ' dernières' : ''})`}</h3>
            <Tableau compact max={25} colonnes={[
              { cle: 'Date', libelle: 'Soins', rendu: (p) => dateFr(p.Date) }, { cle: 'Patient', libelle: 'Patient' }, { cle: 'Acte', libelle: 'Acte' },
              { cle: 'Centre', libelle: 'Centre exécutant' }, { cle: 'Rembourse', libelle: 'Remboursé', nombre: true, rendu: (p) => francs(p.Rembourse) },
            ]} lignes={f.Prestations} />
          </div>
        </>
      )}
    </Tiroir>
  );
};

const ListeBeneficiaires = ({ id, donnees, onFamille }) => {
  const { error: toastError } = useToast();
  const [filtres, setFiltres] = useState({ q: '', entreprise: '', categorie: '', lien: '', zone: '', page: 1 });
  const [saisie, setSaisie] = useState('');
  const [liste, setListe] = useState(null);
  const situation = donnees.Situation?.IdImport;
  useEffect(() => {
    const minuterie = setTimeout(() => setFiltres((f) => (f.q === saisie ? f : { ...f, q: saisie, page: 1 })), 300);
    return () => clearTimeout(minuterie);
  }, [saisie]);
  useEffect(() => {
    let annule = false;
    rafasApi.effectif(id, { ...filtres, situation }).then((r) => { if (!annule) setListe(r); }).catch((err) => toastError(messageErreurApi(err)));
    return () => { annule = true; };
  }, [id, filtres, situation, toastError]);
  const pages = liste ? Math.max(1, Math.ceil(liste.Total / liste.Taille)) : 1;
  const champ = (cle) => (e) => setFiltres((f) => ({ ...f, [cle]: e.target.value, page: 1 }));
  return (
    <Carte titre="Bénéficiaires" sousTitre={liste ? `${entier(liste.Total)} bénéficiaires dans l'effectif du ${dateFr(liste.Situation)} ; cliquez une ligne pour ouvrir la fiche de la famille.` : ''}>
      <div className="rafas-filtres-liste">
        <label className="rafas-recherche"><Search size={15} aria-hidden="true" /><input className="form-control" placeholder="Nom, adhérent ou matricule" value={saisie} onChange={(e) => setSaisie(e.target.value)} aria-label="Rechercher un bénéficiaire" /></label>
        {(liste?.Entreprises || []).length > 1 && (
          <select className="form-control" value={filtres.entreprise} onChange={champ('entreprise')} aria-label="Entreprise">
            <option value="">Toutes les entreprises</option>
            {liste.Entreprises.map((x) => <option key={x} value={x}>{x}</option>)}
          </select>
        )}
        <select className="form-control" value={filtres.categorie} onChange={champ('categorie')} aria-label="Collège">
          <option value="">Tous les collèges</option>
          {(liste?.Categories || ['CADRES', 'AM/O']).map((x) => <option key={x} value={x}>{x}</option>)}
        </select>
        <select className="form-control" value={filtres.lien} onChange={champ('lien')} aria-label="Statut">
          <option value="">Tous les statuts</option><option value="A">Assurés</option><option value="C">Conjoint(e)s</option><option value="E">Enfants</option>
        </select>
        <select className="form-control" value={filtres.zone} onChange={champ('zone')} aria-label="Zone">
          <option value="">Toutes les zones</option>
          {(liste?.Zones || []).map((z) => <option key={z} value={z}>{z}</option>)}
        </select>
      </div>
      {!liste ? <div className="rafas-chargement"><Loader2 size={20} className="spin" /></div> : (
        <>
          <Tableau compact cle={(b, i) => b.Matricule ?? `${b.Nom}-${b.Naissance}-${i}`} vide="Aucun bénéficiaire ne correspond." colonnes={[
            { cle: 'Matricule', libelle: 'Matricule', rendu: (b) => (b.Matricule ? String(b.Matricule) : <Badge ton="attention" titre="Personne de la liste d'OREOLE introuvable dans les fichiers du gestionnaire">Non retrouvé</Badge>) }, { cle: 'Nom', libelle: 'Bénéficiaire' }, { cle: 'Statut', libelle: 'Statut' },
            { cle: 'Sexe', libelle: 'Sexe' }, { cle: 'Age', libelle: 'Âge', nombre: true }, { cle: 'Entreprise', libelle: 'Entreprise' }, { cle: 'Categorie', libelle: 'Collège' },
            { cle: 'Zone', libelle: 'Zone' },
            { cle: 'Entree', libelle: 'Entrée', rendu: (b) => dateFr(b.Entree) }, { cle: 'Sortie', libelle: 'Sortie', rendu: (b) => (b.Sortie ? dateFr(b.Sortie) : '') },
          ]} lignes={liste.Lignes} onLigne={(b) => { const m = b.MatriculeAdherent || (b.Matricule ? Math.floor(b.Matricule / 100) : null); if (m) onFamille(m); }} />
          <div className="rafas-pagination">
            <button type="button" className="rafas-icone-bouton" disabled={filtres.page <= 1} onClick={() => setFiltres((f) => ({ ...f, page: f.page - 1 }))} aria-label="Page précédente"><ChevronLeft size={16} /></button>
            <span>{`Page ${filtres.page} sur ${pages}`}</span>
            <button type="button" className="rafas-icone-bouton" disabled={filtres.page >= pages} onClick={() => setFiltres((f) => ({ ...f, page: f.page + 1 }))} aria-label="Page suivante"><ChevronRight size={16} /></button>
          </div>
        </>
      )}
    </Carte>
  );
};

const OngletEffectif = ({ id, donnees: a }) => {
  const e = a.Effectifs;
  const [famille, setFamille] = useState(null);
  const [complements, setComplements] = useState(false);
  const total = e.Mouvements.length ? e.Mouvements[e.Mouvements.length - 1] : null;
  const categories = e.Categories;
  // Entreprise choisie dans la barre de filtres (collèges d'une seule entreprise) : affichée d'office dans les statistiques
  const entites = [...new Set((a.Colleges || []).filter((c) => (a.Selection || []).includes(c.Code)).map((c) => c.Entite))];
  // Tableaux de l'étude par collège, âge, zone et statut : repris en détail par entreprise dans les statistiques, donc repliés d'office
  const ouverts = complements || !a.Situation;
  return (
    <div className="cs-pile">
      <div className="cs-tuiles larges">
        <Tuile libelle="Bénéficiaires" icone={Users} valeur={entier(e.Total)} detail={`Effectif du ${dateFr(a.Situation?.Date)}`} />
        <Tuile libelle="Familles" icone={Home} valeur={entier(a.Synthese.Familles)} />
        {total && <Tuile libelle="Nouveaux en un an" icone={UserPlus} ton="bon" valeur={entier(total.Nouveaux)} detail={`Taux d'adhésion ${pct(total.TauxAdhesion)}`} />}
        {total && <Tuile libelle="Sortis en un an" icone={UserMinus} valeur={entier(total.Sortis)} detail={`Taux de sortie ${pct(total.TauxSortie)}`} />}
        {total && <Tuile libelle="Présents les deux années" icone={UserCheck} valeur={entier(total.Presents)} detail={`Taux de maintien ${pct(total.TauxMaintien)}`} />}
      </div>
      <MiseAJourEffectif />
      {a.Situation && <StatistiquesEffectif id={id} situation={a.Situation.IdImport} entrepriseFiltre={entites.length === 1 ? entites[0] : ''} />}
      <ListeBeneficiaires id={id} donnees={a} onFamille={setFamille} />
      {a.Situation && (
        <button type="button" className="glass-panel rafas-complements" aria-expanded={ouverts} onClick={() => setComplements((v) => !v)}>
          <ChevronDown size={18} aria-hidden="true" />
          <span><strong>Autres tableaux de l'effectif</strong><small>Collèges, catégories, pyramide des âges, zones, statuts et genres, toutes entreprises</small></span>
        </button>
      )}
      {ouverts && (
        <div className="cs-pile rafas-complements-corps">
          {total ? (
            <Carte titre="Effectif consolidé par collège" sousTitre={`Comparé à l'effectif du ${dateFr(a.Reference?.Date)} : présents les deux années, nouveaux et sortis.`}>
              <Tableau colonnes={[
                { cle: 'Libelle', libelle: 'Collège' }, { cle: 'Presents', libelle: 'Présents les deux années', nombre: true }, { cle: 'TotalRef', libelle: 'Total un an plus tôt', nombre: true },
                { cle: 'Nouveaux', libelle: 'Nouveaux', nombre: true }, { cle: 'Sortis', libelle: 'Sortis', nombre: true }, { cle: 'Total', libelle: 'Total à date', nombre: true },
                { cle: 'TauxMaintien', libelle: 'Maintien', nombre: true, rendu: (l) => pct(l.TauxMaintien) }, { cle: 'TauxSortie', libelle: 'Sortie', nombre: true, rendu: (l) => pct(l.TauxSortie) },
                { cle: 'TauxAdhesion', libelle: 'Adhésion', nombre: true, rendu: (l) => pct(l.TauxAdhesion) },
              ]} lignes={e.Mouvements.slice(0, -1)} pied={total} />
            </Carte>
          ) : (
            <Carte titre="Effectif par collège" sousTitre="Importez l'effectif de l'année précédente pour compter les nouveaux et les sortis.">
              <Tableau colonnes={[{ cle: 'Libelle', libelle: 'Collège' }, { cle: 'F', libelle: 'Femmes', nombre: true }, { cle: 'M', libelle: 'Hommes', nombre: true },
                { cle: 'Total', libelle: 'Total', nombre: true }, { cle: 'Part', libelle: '%', nombre: true, rendu: (l) => pct(l.Part) }]} lignes={e.ParCollege.slice(0, -1)} pied={e.ParCollege[e.ParCollege.length - 1]} />
            </Carte>
          )}
          <RepartitionPersonnes r={e.Repartition} />
          <div className="cs-deux">
            <Carte titre="Pyramide des âges" sousTitre={`Âge au ${a.Periode.AgeAu}, femmes et hommes.`}>
              <Pyramide libelleGauche="Femmes" libelleDroite="Hommes"
                lignes={[...e.ParTranche].reverse().map((t) => ({ cle: t.Tranche, libelle: t.Tranche, gauche: categories.reduce((s, c) => s + (t[c]?.F || 0), 0), droite: categories.reduce((s, c) => s + (t[c]?.M || 0), 0) }))} />
            </Carte>
            <Carte titre="Zones de concentration" sousTitre="Bénéficiaires par zone et par catégorie de collège.">
              <BarresClassees format={entier} libelleValeur="Bénéficiaires" colonnes={categories}
                lignes={e.ParZone.map((z) => ({ cle: z.Zone, libelle: z.Zone, valeur: z.Total, valeurAffichee: `${entier(z.Total)} - ${pct(z.Part, 0)}`, annexes: categories.map((c) => entier(z[c]?.Total)) }))} />
            </Carte>
          </div>
          {e.ParStatut.length > 0 && (
            <Carte titre="Statuts et genres" sousTitre={a.Reference ? "Effectif retenu et effectif de l'année précédente." : 'Effectif retenu.'}>
              <Tableau compact colonnes={[
                { cle: 'Statut', libelle: 'Statut' }, { cle: 'Genre', libelle: 'Genre', rendu: (l) => ({ F: 'Femmes', M: 'Hommes' }[l.Genre] || 'Total') },
                ...(a.Reference ? [{ cle: 'Ref', libelle: 'Un an plus tôt', nombre: true }] : []), { cle: 'Nombre', libelle: 'À date', nombre: true },
                { cle: 'Part', libelle: '%', nombre: true, rendu: (l) => pct(l.Part) },
                ...(a.Reference ? [{ cle: 'Ecart', libelle: 'Écart', nombre: true }, { cle: 'Evolution', libelle: 'Évolution', nombre: true, rendu: (l) => pct(l.Evolution) }] : []),
              ]} lignes={e.ParStatut} />
            </Carte>
          )}
        </div>
      )}
      <FicheFamille id={id} matricule={famille} onFermer={() => setFamille(null)} />
      <p className="cs-note">{`Coût moyen par bénéficiaire sur la période : ${francsCourts(a.Synthese.CoutParBeneficiaire)}.`}</p>
    </div>
  );
};

export default OngletEffectif;
