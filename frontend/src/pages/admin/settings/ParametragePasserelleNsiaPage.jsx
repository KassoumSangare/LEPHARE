import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import {
  Activity, BookOpen, Eye, EyeOff, KeyRound, Link2, PlugZap, RefreshCw, Save, ScrollText, Search, Wand2, X,
} from 'lucide-react';
import { EnTeteParametrage, SectionParametrage } from '../../../components/admin/EnTeteParametrage';
import { Interrupteur } from '../../../components/admin/Interrupteur';
import { DataTable } from '../../../components/common/DataTable';
import { Modal } from '../../../components/common/Modal';
import { nsiaApi } from '../../../api/endpoints';
import { useAuth } from '../../../context/AuthContext';
import { useToast } from '../../../context/ToastContext';
import { formatDateTime } from '../../../utils/dateUtils';
import { confirmer } from '../../../utils/dialogue';
import { messageErreurApi } from '../../../utils/financeUtils';

/* =========================================================================
   Administration > Passerelle NSIA (nsia/views.py) : socle de la connexion à NSIA EVO.
   État de la connexion, correspondances entre les listes OREOLE et les codes NSIA, référentiels NSIA lus (offres,
   formulaires, listes) et journal de chaque échange. Rien ici n'écrit chez NSIA : uniquement des lectures.
   ========================================================================= */
const DROIT_REGLAGE = 'nsia.manage';

const ONGLETS = [
  { id: 'etat', libelle: 'État', icone: Activity },
  { id: 'correspondances', libelle: 'Correspondances', icone: Link2 },
  { id: 'referentiels', libelle: 'Référentiels', icone: BookOpen },
  { id: 'echanges', libelle: 'Échanges', icone: ScrollText },
];

const RESULTATS = {
  succes: { libelle: 'Réussi', classe: 'badge-emerald' },
  refus: { libelle: 'Refusé par NSIA', classe: 'badge-amber' },
  indisponible: { libelle: 'NSIA indisponible', classe: 'badge-rose' },
  acces: { libelle: 'Accès refusé', classe: 'badge-rose' },
  bloque: { libelle: 'Non envoyé', classe: 'badge-slate' },
};

const ETATS_CORRESPONDANCE = {
  rapprochee: { libelle: 'Rapprochée', classe: 'badge-emerald' },
  a_faire: { libelle: 'À faire', classe: 'badge-amber' },
  code_inconnu: { libelle: 'Code inconnu', classe: 'badge-rose' },
};

const NOMS_LISTES = {
  'client.genre': 'Civilités', 'client.activite': 'Activités et professions', 'client.ville': 'Villes',
  'client.commune': 'Communes', 'client.paysResidence': 'Pays de résidence', 'client.villeResidence': 'Villes de résidence',
  'client.document': "Pièces d'identité", 'risque.genre': 'Genres de véhicules', 'risque.carrosserie': 'Carrosseries',
  'risque.couleur': 'Couleurs', 'risque.energie': 'Énergies', 'risque.marque': 'Marques', 'risque.modele': 'Modèles',
  'risque.remorque': 'Remorque', 'risque.optionPersonnesTransportee': 'Sécurité routière', 'risque.Assistance': 'Assistance',
  'risque.RecoursAnticipe': 'Recours anticipé', 'risque.Recoursexpress': 'Recours express',
  'risque.ProtectConduct': 'Protection du conducteur', 'risque.Alarme': 'Alarme', 'risque.Gps': 'GPS',
  'risque.nsiaautoplus': 'NSIA Auto +', 'risque.indivchauffeur': 'Individuelle chauffeur',
  'risque.typePieceVehicule': 'Pièce du véhicule', 'risque.typePieceIdentite': "Type de pièce d'identité",
};

const Badge = ({ classe, children }) => <span className={`badge ${classe}`}>{children}</span>;

const Champ = ({ libelle, children }) => (
  <div style={{ padding: '0.65rem 0.8rem', borderRadius: 8, background: 'var(--bg-secondary, rgba(148,163,184,0.06))', border: '1px solid var(--border-color, rgba(148,163,184,0.18))' }}>
    <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.04em', fontWeight: 700 }}>{libelle}</div>
    <div style={{ marginTop: '0.25rem', fontSize: '0.9rem', color: 'var(--text-primary)', fontWeight: 600 }}>{children}</div>
  </div>
);

const etatGeneral = (etat) => {
  const cfg = etat?.configuration || {};
  if (!cfg.configuree) return { libelle: 'Non réglée', classe: 'badge-slate' };
  if (!cfg.actif) return { libelle: 'Fermée', classe: 'badge-slate' };
  if (etat.disponible === null || etat.disponible === undefined) return { libelle: 'Jamais appelée', classe: 'badge-blue' };
  if (etat.disponible) return { libelle: 'Connectée', classe: 'badge-emerald' };
  return { libelle: `En panne depuis le ${formatDateTime(etat.panne_depuis)}`, classe: 'badge-rose' };
};

/* ------------------------------------------------------------------ État */
const FORMULAIRE_VIDE = { environnement: 'recette', url: '', identifiant: '', mot_de_passe: '', intermediaire: '', actif: false, ecritures: false };

const LigneAcces = ({ libelle, children }) => (
  <label style={{ display: 'flex', flexDirection: 'column', gap: '0.3rem', fontSize: '0.8rem', fontWeight: 600, color: 'var(--text-secondary)' }}>
    {libelle}
    {children}
  </label>
);

const AccesNsia = ({ onEnregistre }) => {
  const { success, error } = useToast();
  const [form, setForm] = useState(null);
  const [meta, setMeta] = useState({});
  const [voir, setVoir] = useState(false);
  const [enCours, setEnCours] = useState(false);

  const lire = (r) => {
    setForm({ environnement: r.environnement, url: r.url || '', identifiant: r.identifiant || '', mot_de_passe: '', intermediaire: r.intermediaire || '', actif: Boolean(r.actif), ecritures: Boolean(r.ecritures) });
    setMeta(r);
  };
  useEffect(() => {
    nsiaApi.reglage().then(lire).catch((e) => { setForm({ ...FORMULAIRE_VIDE }); error(messageErreurApi(e)); });
  }, [error]);

  const changer = (cle) => (valeur) => setForm((f) => ({ ...f, [cle]: valeur?.target ? valeur.target.value : valeur }));

  const basculerEcritures = async (valeur) => {
    if (valeur && !(await confirmer({
      ton: 'danger',
      titre: 'Permettre les écritures chez NSIA ?',
      message: form.environnement === 'production'
        ? 'En production, les cotations, polices et encaissements envoyés à NSIA seront réels.'
        : 'Les cotations et émissions envoyées à la recette NSIA y créeront des données d’essai.',
      confirmer: 'Permettre',
      annuler: 'Garder fermé',
    }))) return;
    changer('ecritures')(valeur);
  };

  const enregistrer = async (e) => {
    e.preventDefault();
    setEnCours(true);
    try {
      const r = await nsiaApi.enregistrerReglage(form);
      lire(r);
      if (r.actif && r.url && r.identifiant && r.mot_de_passe_enregistre) {
        try {
          const test = await nsiaApi.tester();
          success(`Connecté à NSIA : ${(test.produits || []).map((p) => p.libelle || p.code).join(', ') || 'aucun produit'}.`);
        } catch (erreurTest) {
          error(`Accès enregistrés, mais la connexion a échoué : ${messageErreurApi(erreurTest)}`);
        }
      } else {
        success('Accès enregistrés.');
      }
      onEnregistre();
    } catch (erreur) {
      error(messageErreurApi(erreur));
    } finally {
      setEnCours(false);
    }
  };

  if (!form) return <div className="glass-panel" style={{ padding: '1.25rem', marginBottom: '1.1rem' }}>Chargement…</div>;
  return (
    <SectionParametrage icone={KeyRound} titre="Accès à NSIA">
      <form onSubmit={enregistrer} autoComplete="off">
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(240px, 1fr))', gap: '0.8rem' }}>
          <LigneAcces libelle="Environnement">
            <select className="form-control" value={form.environnement} onChange={changer('environnement')}>
              <option value="recette">Recette</option>
              <option value="production">Production</option>
            </select>
          </LigneAcces>
          <LigneAcces libelle="Adresse de la passerelle">
            <input className="form-control" type="url" value={form.url} onChange={changer('url')} placeholder="https://" spellCheck={false} />
          </LigneAcces>
          <LigneAcces libelle="Identifiant">
            <input className="form-control" value={form.identifiant} onChange={changer('identifiant')} autoComplete="off" spellCheck={false} />
          </LigneAcces>
          <LigneAcces libelle="Mot de passe">
            <div style={{ position: 'relative' }}>
              <input className="form-control" type={voir ? 'text' : 'password'} value={form.mot_de_passe} onChange={changer('mot_de_passe')}
                autoComplete="new-password" style={{ paddingRight: 38 }}
                placeholder={meta.mot_de_passe_illisible ? 'Illisible : à ressaisir' : meta.mot_de_passe_enregistre ? 'Enregistré' : ''} />
              <button type="button" aria-label={voir ? 'Masquer' : 'Afficher'} onClick={() => setVoir((v) => !v)}
                style={{ position: 'absolute', right: 6, top: '50%', transform: 'translateY(-50%)', background: 'none', border: 'none', color: 'var(--text-muted)', cursor: 'pointer', padding: 4 }}>
                {voir ? <EyeOff size={15} /> : <Eye size={15} />}
              </button>
            </div>
          </LigneAcces>
          <LigneAcces libelle="Code intermédiaire NSIA">
            <input className="form-control" value={form.intermediaire} onChange={changer('intermediaire')} spellCheck={false}
              autoComplete="off" placeholder={meta.intermediaire_invalide ? 'Mot de passe saisi ici : à corriger' : ''} />
          </LigneAcces>
        </div>
        <div style={{ display: 'flex', gap: '1.5rem', flexWrap: 'wrap', alignItems: 'center', marginTop: '1rem' }}>
          <span style={{ display: 'flex', gap: '0.55rem', alignItems: 'center', fontSize: '0.85rem', fontWeight: 600 }}>
            <Interrupteur actif={form.actif} onChange={changer('actif')} libelle="Passerelle ouverte" /> Passerelle ouverte
          </span>
          <span style={{ display: 'flex', gap: '0.55rem', alignItems: 'center', fontSize: '0.85rem', fontWeight: 600 }}>
            <Interrupteur actif={form.ecritures} onChange={basculerEcritures} libelle="Écritures chez NSIA" /> Écritures chez NSIA
          </span>
          <button type="submit" className="btn btn-primary" disabled={enCours} style={{ marginLeft: 'auto' }}>
            <Save size={15} /> {enCours ? 'Enregistrement…' : 'Enregistrer'}
          </button>
        </div>
        {meta.source === 'ecran' && meta.date_maj && (
          <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)', marginTop: '0.6rem' }}>
            Modifié le {formatDateTime(meta.date_maj)}{meta.operateur ? ` par ${meta.operateur}` : ''}
          </div>
        )}
      </form>
    </SectionParametrage>
  );
};

const OngletEtat = ({ peutRegler }) => {
  const { success, error } = useToast();
  const [etat, setEtat] = useState(null);
  const [nonInstallee, setNonInstallee] = useState('');
  const [test, setTest] = useState(false);

  const charger = useCallback(() => nsiaApi.etat().then((r) => { setEtat(r); setNonInstallee(''); }).catch((e) => {
    if (e?.response?.data?.code === 'non_installee') setNonInstallee(e.response.data.error);
    else error(messageErreurApi(e));
  }), [error]);
  useEffect(() => { charger(); }, [charger]);

  const tester = async () => {
    setTest(true);
    try {
      const resultat = await nsiaApi.tester();
      success(`Connexion réussie : ${(resultat.produits || []).map((p) => p.libelle || p.code).join(', ') || 'aucun produit'}.`);
    } catch (e) {
      error(messageErreurApi(e));
    } finally {
      setTest(false);
      charger();
    }
  };

  if (nonInstallee) {
    return <div className="glass-panel" style={{ padding: '1.25rem', color: 'var(--text-secondary)' }}>{nonInstallee}</div>;
  }
  if (!etat) return <div className="glass-panel" style={{ padding: '1.25rem' }}>Chargement…</div>;
  const cfg = etat.configuration || {};
  const general = etatGeneral(etat);
  return (
    <>
      {peutRegler && <AccesNsia onEnregistre={charger} />}
      <SectionParametrage
        icone={PlugZap}
        titre="Connexion"
        actions={peutRegler && (
          <button type="button" className="btn btn-secondary" onClick={tester} disabled={test || !cfg.configuree || !cfg.actif}>
            <RefreshCw size={15} className={test ? 'spin' : ''} /> Tester la connexion
          </button>
        )}
      >
        <div style={{ marginBottom: '0.9rem' }}><Badge classe={general.classe}>{general.libelle}</Badge></div>
        {cfg.manques?.length > 0 && (
          <p style={{ fontSize: '0.85rem', color: 'var(--text-secondary)', margin: '0 0 0.9rem' }}>
            À renseigner : {cfg.manques.join(', ')}.
          </p>
        )}
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(220px, 1fr))', gap: '0.65rem' }}>
          <Champ libelle="Environnement">{cfg.environnement === 'production' ? 'Production' : 'Recette'}</Champ>
          <Champ libelle="Écritures chez NSIA">{cfg.ecritures ? 'Permises' : 'Non permises'}</Champ>
          <Champ libelle="Code intermédiaire">{cfg.intermediaire_renseigne ? 'Renseigné' : 'À renseigner'}</Champ>
          <Champ libelle="Dernier succès">{formatDateTime(etat.dernier_succes)}</Champ>
          <Champ libelle="Dernier échec">
            {etat.dernier_echec ? (
              <>
                {formatDateTime(etat.dernier_echec.date)}
                <div style={{ fontSize: '0.78rem', fontWeight: 500, color: 'var(--text-secondary)', marginTop: 2 }}>{etat.dernier_echec.message}</div>
              </>
            ) : '-'}
          </Champ>
          <Champ libelle="Référentiels lus">
            {etat.referentiels?.lus || 0}
            {etat.referentiels?.derniere_lecture && (
              <span style={{ fontWeight: 500, color: 'var(--text-secondary)' }}> le {formatDateTime(etat.referentiels.derniere_lecture)}</span>
            )}
          </Champ>
        </div>
      </SectionParametrage>
    </>
  );
};

/* ------------------------------------------------------------------ Correspondances */
const ChoixCode = ({ liste, ligne, onChoisi, onFermer }) => {
  const { error } = useToast();
  const [recherche, setRecherche] = useState(ligne?.libelle_oreole || '');
  const [options, setOptions] = useState([]);
  const [charge, setCharge] = useState(false);
  const minuteur = useRef(null);

  useEffect(() => {
    clearTimeout(minuteur.current);
    minuteur.current = setTimeout(() => {
      setCharge(true);
      nsiaApi.optionsListe(liste, recherche)
        .then((r) => setOptions(r.options || []))
        .catch((e) => error(messageErreurApi(e)))
        .finally(() => setCharge(false));
    }, 250);
    return () => clearTimeout(minuteur.current);
  }, [liste, recherche, error]);

  return (
    <Modal isOpen={Boolean(ligne)} onClose={onFermer} title={`Code NSIA pour ${ligne?.libelle_oreole || ''}`} size="medium">
      <div style={{ position: 'relative', marginBottom: '0.8rem' }}>
        <Search size={15} style={{ position: 'absolute', left: 10, top: '50%', transform: 'translateY(-50%)', color: 'var(--text-muted)' }} />
        <input className="form-control" style={{ paddingLeft: 32 }} value={recherche} autoFocus data-recherche="non"
          onChange={(e) => setRecherche(e.target.value)} placeholder="Code ou libellé NSIA" />
      </div>
      <div style={{ maxHeight: 380, overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: '0.35rem', opacity: charge ? 0.6 : 1, transition: 'opacity 150ms' }}>
        {options.map((o) => (
          <button key={o.code} type="button" className="btn btn-secondary" onClick={() => onChoisi(o)}
            style={{ justifyContent: 'space-between', textAlign: 'left', display: 'flex', gap: '0.75rem' }}>
            <span><strong>{o.libelle}</strong>{o.parents?.length > 0 && <span style={{ color: 'var(--text-muted)' }}> · {o.parents.join(', ')}</span>}</span>
            <span style={{ fontFamily: 'var(--font-mono)', fontSize: '0.75rem', color: 'var(--text-muted)' }}>{o.code}</span>
          </button>
        ))}
        {!charge && options.length === 0 && <p style={{ color: 'var(--text-secondary)', fontSize: '0.85rem' }}>Aucun code NSIA ne correspond.</p>}
      </div>
    </Modal>
  );
};

const OngletCorrespondances = ({ peutRegler }) => {
  const { success, error } = useToast();
  const [listes, setListes] = useState([]);
  const [liste, setListe] = useState('marque');
  const [tableau, setTableau] = useState(null);
  const [filtre, setFiltre] = useState('');
  const [choix, setChoix] = useState(null);
  const [occupe, setOccupe] = useState(false);

  const chargerListes = useCallback(() => nsiaApi.correspondances().then((r) => setListes(r.listes || [])).catch((e) => error(messageErreurApi(e))), [error]);
  const chargerTableau = useCallback(() => {
    setTableau(null);
    return nsiaApi.correspondancesListe(liste).then(setTableau).catch((e) => error(messageErreurApi(e)));
  }, [liste, error]);
  useEffect(() => { chargerListes(); }, [chargerListes]);
  useEffect(() => { chargerTableau(); }, [chargerTableau]);

  const rafraichir = () => Promise.all([chargerListes(), nsiaApi.correspondancesListe(liste).then(setTableau)]);

  const definir = async (ligne, option) => {
    try {
      await nsiaApi.definirCorrespondance(liste, ligne.valeur_oreole, option?.code || '');
      success(option ? `${ligne.libelle_oreole} : ${option.libelle}.` : `Correspondance de ${ligne.libelle_oreole} retirée.`);
      setChoix(null);
      rafraichir();
    } catch (e) {
      error(messageErreurApi(e));
    }
  };

  const proposer = async () => {
    setOccupe(true);
    try {
      const c = await nsiaApi.proposerCorrespondances(liste);
      success(`${c.rapprochees} rapprochées, ${c.ambigues} à choisir parmi plusieurs codes, ${c.sans_equivalent} sans équivalent.`);
      rafraichir();
    } catch (e) {
      error(messageErreurApi(e));
    } finally {
      setOccupe(false);
    }
  };

  const lignes = useMemo(() => (tableau?.lignes || []).filter((l) => !filtre || l.etat === filtre), [tableau, filtre]);
  const colonnes = [
    {
      header: 'Valeur OREOLE',
      render: (l) => (
        <div>
          <strong style={{ color: 'var(--text-primary)' }}>{l.libelle_oreole || '-'}</strong>
          {l.code_oreole && <span style={{ fontFamily: 'var(--font-mono)', fontSize: '0.75rem', color: 'var(--text-muted)', marginLeft: 6 }}>{l.code_oreole}</span>}
        </div>
      ),
    },
    {
      header: 'Code NSIA',
      render: (l) => (l.code_nsia ? (
        <div>
          <strong style={{ color: 'var(--text-primary)' }}>{l.libelle_nsia}</strong>
          <span style={{ fontFamily: 'var(--font-mono)', fontSize: '0.75rem', color: 'var(--text-muted)', marginLeft: 6 }}>{l.code_nsia}</span>
        </div>
      ) : '-'),
    },
    { header: 'État', render: (l) => <Badge classe={ETATS_CORRESPONDANCE[l.etat].classe}>{ETATS_CORRESPONDANCE[l.etat].libelle}</Badge> },
    { header: 'Origine', render: (l) => (l.origine === 'auto' ? 'Automatique' : l.origine === 'manuel' ? (l.operateur || 'Manuelle') : '-') },
    ...(peutRegler ? [{
      header: '',
      render: (l) => (
        <div style={{ display: 'flex', gap: '0.35rem', justifyContent: 'flex-end' }}>
          <button type="button" className="btn btn-secondary" style={{ padding: '0.25rem 0.6rem', fontSize: '0.78rem' }} onClick={() => setChoix(l)}>Choisir</button>
          {l.code_nsia && (
            <button type="button" className="btn btn-secondary" aria-label="Retirer" style={{ padding: '0.25rem 0.45rem', color: '#ef4444' }} onClick={() => definir(l, null)}>
              <X size={13} />
            </button>
          )}
        </div>
      ),
    }] : []),
  ];

  const compte = tableau?.compte;
  return (
    <>
      <div style={{ display: 'flex', gap: '0.4rem', flexWrap: 'wrap', marginBottom: '1rem' }}>
        {listes.map((l) => (
          <button key={l.liste} type="button" onClick={() => { setListe(l.liste); setFiltre(''); }}
            className={`btn ${liste === l.liste ? 'btn-primary' : 'btn-secondary'}`} style={{ fontSize: '0.82rem' }}>
            {l.libelle}
            <span style={{ opacity: 0.75, marginLeft: 6 }}>{l.rapprochees}/{l.total ?? '?'}</span>
          </button>
        ))}
      </div>
      <SectionParametrage
        icone={Link2}
        titre={tableau?.libelle || 'Correspondances'}
        actions={peutRegler && (
          <button type="button" className="btn btn-primary" onClick={proposer} disabled={occupe || !tableau?.options_lues}>
            <Wand2 size={15} /> Rapprocher automatiquement
          </button>
        )}
      >
        {tableau && !tableau.options_lues && (
          <p style={{ fontSize: '0.85rem', color: 'var(--text-secondary)', marginTop: 0 }}>Référentiels NSIA non lus : onglet Référentiels.</p>
        )}
        {compte && (
          <div style={{ display: 'flex', gap: '0.4rem', flexWrap: 'wrap', marginBottom: '0.8rem' }}>
            {[['', `Toutes ${compte.total}`], ['a_faire', `À faire ${compte.a_faire}`], ['rapprochee', `Rapprochées ${compte.rapprochee}`], ['code_inconnu', `Code inconnu ${compte.code_inconnu}`]]
              .map(([id, texte]) => (
                <button key={id || 'toutes'} type="button" onClick={() => setFiltre(id)}
                  className={`btn ${filtre === id ? 'btn-primary' : 'btn-secondary'}`} style={{ padding: '0.3rem 0.7rem', fontSize: '0.78rem' }}>
                  {texte}
                </button>
              ))}
          </div>
        )}
        <DataTable columns={colonnes} data={lignes} loading={!tableau} itemsPerPage={25}
          searchPlaceholder="Rechercher une valeur ou un code"
          texteRecherche={(l) => `${l.libelle_oreole} ${l.code_oreole} ${l.code_nsia} ${l.libelle_nsia}`} />
      </SectionParametrage>
      {choix && <ChoixCode liste={liste} ligne={choix} onChoisi={(o) => definir(choix, o)} onFermer={() => setChoix(null)} />}
    </>
  );
};

/* ------------------------------------------------------------------ Référentiels */
const OngletReferentiels = ({ peutRegler }) => {
  const { success, error } = useToast();
  const [donnees, setDonnees] = useState(null);
  const [avancement, setAvancement] = useState(null);
  const [offres, setOffres] = useState(null);

  const charger = useCallback(() => nsiaApi.referentiels().then(setDonnees).catch((e) => error(messageErreurApi(e))), [error]);
  useEffect(() => { charger(); }, [charger]);

  const relire = async () => {
    let lus = 0;
    let changes = 0;
    try {
      setAvancement({ fait: 0, total: 1, libelle: 'Produits et catégories' });
      const catalogue = await nsiaApi.actualiser('catalogue');
      lus += catalogue.rapport.lus;
      changes += catalogue.rapport.changes;
      const categories = catalogue.categories || [];
      const total = categories.length + 3;
      for (let i = 0; i < categories.length; i += 1) {
        const c = categories[i];
        setAvancement({ fait: i + 1, total, libelle: `${c.produit} ${c.categorie} ${c.libelle}` });
        // eslint-disable-next-line no-await-in-loop
        const r = await nsiaApi.actualiser('categorie', { produit: c.produit, categorie: c.categorie });
        lus += r.rapport.lus;
        changes += r.rapport.changes;
      }
      setAvancement({ fait: total - 2, total, libelle: 'Listes' });
      await nsiaApi.actualiser('listes');
      // Destinations et plans Voyage (service Voyage de la passerelle)
      setAvancement({ fait: total - 1, total, libelle: 'Voyage' });
      let erreursVoyage = [];
      try {
        const voyage = await nsiaApi.actualiser('voyage');
        lus += voyage.rapport.lus;
        changes += voyage.rapport.changes;
        erreursVoyage = voyage.rapport.erreurs || [];
      } catch (e) {
        erreursVoyage = [`Voyage : ${messageErreurApi(e)}`];
      }
      [...(catalogue.rapport.erreurs || []), ...erreursVoyage].forEach((m) => error(m));
      success(`${lus} lectures, ${changes} référentiels changés.`);
    } catch (e) {
      error(messageErreurApi(e));
    } finally {
      setAvancement(null);
      charger();
    }
  };

  const lignes = donnees?.lignes || [];
  const parCategorie = useMemo(() => (donnees?.categories || []).map((c) => {
    const lignesCat = lignes.filter((l) => l.produit === c.produit && l.categorie === c.categorie);
    const offre = lignesCat.find((l) => l.nature === 'offres');
    return {
      ...c, offres: offre?.nombre ?? null, formulaires: lignesCat.filter((l) => l.nature === 'formulaire').length,
      date: offre?.date_lecture, changement: offre?.date_changement,
    };
  }), [donnees, lignes]);
  const listes = useMemo(() => lignes.filter((l) => l.nature === 'liste'), [lignes]);

  const voirOffres = async (c) => {
    try {
      setOffres(await nsiaApi.offres(c.produit, c.categorie));
    } catch (e) {
      error(messageErreurApi(e));
    }
  };

  return (
    <>
      <SectionParametrage
        icone={BookOpen}
        titre="Catégories"
        actions={peutRegler && (
          <button type="button" className="btn btn-primary" onClick={relire} disabled={Boolean(avancement)}>
            <RefreshCw size={15} className={avancement ? 'spin' : ''} /> Relire les référentiels
          </button>
        )}
      >
        {avancement && (
          <div style={{ marginBottom: '1rem' }} role="status">
            <div style={{ fontSize: '0.82rem', color: 'var(--text-secondary)', marginBottom: 6 }}>
              {avancement.libelle} · {avancement.fait}/{avancement.total}
            </div>
            <div style={{ height: 6, borderRadius: 99, background: 'rgba(148,163,184,0.2)', overflow: 'hidden' }}>
              <div style={{ height: '100%', width: `${Math.round((avancement.fait / avancement.total) * 100)}%`, background: 'var(--primary-500)', transition: 'width 300ms ease-out' }} />
            </div>
          </div>
        )}
        <DataTable
          loading={!donnees}
          data={parCategorie}
          itemsPerPage={20}
          searchable={false}
          columns={[
            { header: 'Produit', accessor: 'produit' },
            { header: 'Catégorie', render: (c) => <span><strong>{c.categorie}</strong> {c.libelle}</span> },
            { header: 'Offres', render: (c) => (c.offres ?? '-'), align: 'right' },
            { header: 'Formulaires', render: (c) => `${c.formulaires}/4`, align: 'right' },
            { header: 'Lu le', render: (c) => formatDateTime(c.date) },
            { header: '', render: (c) => (c.offres ? (
              <button type="button" className="btn btn-secondary" style={{ padding: '0.25rem 0.6rem', fontSize: '0.78rem' }} onClick={() => voirOffres(c)}>
                <Eye size={13} /> Offres
              </button>
            ) : null) },
          ]}
        />
      </SectionParametrage>
      <SectionParametrage icone={BookOpen} titre="Listes">
        <DataTable
          loading={!donnees}
          data={listes}
          itemsPerPage={30}
          texteRecherche={(l) => `${NOMS_LISTES[l.nom] || l.nom} ${l.nom} ${l.produit}`}
          searchPlaceholder="Rechercher une liste"
          columns={[
            { header: 'Liste', render: (l) => <span>{NOMS_LISTES[l.nom] || l.nom} <span style={{ fontFamily: 'var(--font-mono)', fontSize: '0.72rem', color: 'var(--text-muted)' }}>{l.nom}</span></span> },
            { header: 'Produit', accessor: 'produit' },
            { header: 'Valeurs', accessor: 'nombre', align: 'right' },
            { header: 'Changée le', render: (l) => formatDateTime(l.date_changement) },
          ]}
        />
      </SectionParametrage>
      <Modal isOpen={Boolean(offres)} onClose={() => setOffres(null)} size="large"
        title={offres ? `Offres NSIA ${offres.produit} ${offres.categorie}` : ''}>
        <div style={{ display: 'flex', flexDirection: 'column', gap: '0.9rem' }}>
          {(offres?.offres || []).map((o) => (
            <div key={o.code} className="glass-panel" style={{ padding: '0.85rem 1rem' }}>
              <strong style={{ color: 'var(--text-primary)' }}>{o.libelle}</strong>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.35rem', marginTop: '0.55rem' }}>
                {(o.garanties || []).map((g) => (
                  <span key={g.code} className={`badge ${g.obligatoire ? 'badge-blue' : 'badge-slate'}`} title={g.obligatoire ? 'Comprise' : 'Au choix'}>
                    {g.code} {g.libelle}
                  </span>
                ))}
              </div>
            </div>
          ))}
        </div>
      </Modal>
    </>
  );
};

/* ------------------------------------------------------------------ Échanges */
const BlocJson = ({ titre, valeur }) => (
  <div>
    <div style={{ fontSize: '0.75rem', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', marginBottom: 4 }}>{titre}</div>
    <pre style={{ margin: 0, maxHeight: 260, overflow: 'auto', fontSize: '0.75rem', padding: '0.7rem', borderRadius: 8, background: 'rgba(15,23,42,0.6)', color: '#e2e8f0', whiteSpace: 'pre-wrap', wordBreak: 'break-word' }}>
      {valeur === null || valeur === undefined ? '-' : JSON.stringify(valeur, null, 2)}
    </pre>
  </div>
);

const OngletEchanges = () => {
  const { error } = useToast();
  const [filtres, setFiltres] = useState({ resultat: '', ecriture: '', q: '' });
  const [recherche, setRecherche] = useState('');
  const [page, setPage] = useState(1);
  const [donnees, setDonnees] = useState(null);
  const [detail, setDetail] = useState(null);

  useEffect(() => {
    const minuteur = setTimeout(() => { setPage(1); setFiltres((f) => ({ ...f, q: recherche })); }, 300);
    return () => clearTimeout(minuteur);
  }, [recherche]);

  useEffect(() => {
    setDonnees(null);
    nsiaApi.echanges({ ...filtres, page }).then(setDonnees).catch((e) => error(messageErreurApi(e)));
  }, [filtres, page, error]);

  const ouvrir = async (id) => {
    try {
      setDetail(await nsiaApi.echange(id));
    } catch (e) {
      error(messageErreurApi(e));
    }
  };

  const pages = donnees ? Math.max(1, Math.ceil(donnees.total / donnees.taille_page)) : 1;
  return (
    <SectionParametrage icone={ScrollText} titre="Journal des échanges">
      <div style={{ display: 'flex', gap: '0.6rem', flexWrap: 'wrap', marginBottom: '0.9rem', alignItems: 'center' }}>
        <div style={{ position: 'relative', flex: '1 1 260px' }}>
          <Search size={15} style={{ position: 'absolute', left: 10, top: '50%', transform: 'translateY(-50%)', color: 'var(--text-muted)' }} />
          <input className="form-control" style={{ paddingLeft: 32 }} value={recherche} onChange={(e) => setRecherche(e.target.value)}
            placeholder="Opération, message, référence, trace, opérateur" />
        </div>
        <select className="form-control" style={{ maxWidth: 220 }} value={filtres.resultat}
          onChange={(e) => { setPage(1); setFiltres((f) => ({ ...f, resultat: e.target.value })); }}>
          <option value="">Tous les résultats</option>
          {Object.entries(RESULTATS).map(([id, r]) => <option key={id} value={id}>{r.libelle}</option>)}
        </select>
        <label style={{ display: 'flex', gap: '0.4rem', alignItems: 'center', fontSize: '0.85rem', color: 'var(--text-secondary)' }}>
          <input type="checkbox" checked={filtres.ecriture === '1'}
            onChange={(e) => { setPage(1); setFiltres((f) => ({ ...f, ecriture: e.target.checked ? '1' : '' })); }} />
          Écritures seulement
        </label>
      </div>
      <DataTable
        loading={!donnees}
        data={donnees?.lignes || []}
        searchable={false}
        itemsPerPage={50}
        columns={[
          { header: 'Date', render: (e) => formatDateTime(e.date) },
          {
            header: 'Opération',
            render: (e) => (
              <div>
                <strong style={{ color: 'var(--text-primary)' }}>{e.operation}</strong>
                <div style={{ fontFamily: 'var(--font-mono)', fontSize: '0.7rem', color: 'var(--text-muted)' }}>{e.methode} {e.route}</div>
              </div>
            ),
          },
          { header: 'Résultat', render: (e) => <Badge classe={RESULTATS[e.resultat]?.classe || 'badge-slate'}>{RESULTATS[e.resultat]?.libelle || e.resultat}</Badge> },
          { header: 'HTTP', render: (e) => e.statut_http ?? '-', align: 'right' },
          { header: 'Durée', render: (e) => (e.duree_ms !== null && e.duree_ms !== undefined ? `${e.duree_ms} ms` : '-'), align: 'right' },
          { header: 'Message', render: (e) => <span style={{ fontSize: '0.8rem' }}>{e.message || '-'}</span> },
          { header: 'Par', render: (e) => e.operateur || '-' },
          {
            header: '',
            render: (e) => (
              <button type="button" className="btn btn-secondary" aria-label="Détail" style={{ padding: '0.25rem 0.45rem' }} onClick={() => ouvrir(e.id)}>
                <Eye size={13} />
              </button>
            ),
          },
        ]}
      />
      {donnees && donnees.total > donnees.taille_page && (
        <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '0.5rem', alignItems: 'center', marginTop: '0.8rem', fontSize: '0.85rem' }}>
          <button type="button" className="btn btn-secondary" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>Précédent</button>
          <span>Page {page} sur {pages}</span>
          <button type="button" className="btn btn-secondary" disabled={page >= pages} onClick={() => setPage((p) => p + 1)}>Suivant</button>
        </div>
      )}
      <Modal isOpen={Boolean(detail)} onClose={() => setDetail(null)} size="large" title={detail ? `${detail.operation} du ${formatDateTime(detail.date)}` : ''}>
        {detail && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '0.8rem' }}>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(200px, 1fr))', gap: '0.55rem' }}>
              <Champ libelle="Résultat">{RESULTATS[detail.resultat]?.libelle || detail.resultat}</Champ>
              <Champ libelle="Environnement">{detail.environnement === 'production' ? 'Production' : 'Recette'}</Champ>
              <Champ libelle="Code NSIA">{detail.code_nsia || '-'}</Champ>
              <Champ libelle="Référence envoyée">{detail.reference || '-'}</Champ>
              <Champ libelle="Référence NSIA">{detail.requete_nsia || '-'}</Champ>
              <Champ libelle="Trace NSIA">{detail.trace || '-'}</Champ>
            </div>
            {detail.message && <p style={{ margin: 0, fontSize: '0.85rem' }}>{detail.message}</p>}
            <BlocJson titre="Envoyé" valeur={detail.envoi} />
            <BlocJson titre="Reçu" valeur={detail.reponse} />
          </div>
        )}
      </Modal>
    </SectionParametrage>
  );
};

// Fenêtre « Connexion NSIA » de l'écran Gestion des Devis (pages/user/quotes/QuoteListPage.jsx) : accès et état
export const ConnexionNsia = () => {
  const { peut } = useAuth();
  return <OngletEtat peutRegler={peut(DROIT_REGLAGE)} />;
};

export const ParametragePasserelleNsiaPage = () => {
  const { peut } = useAuth();
  const [params, setParams] = useSearchParams();
  const onglet = ONGLETS.some((o) => o.id === params.get('onglet')) ? params.get('onglet') : 'etat';
  const peutRegler = peut(DROIT_REGLAGE);
  return (
    <div className="page-transition" style={{ padding: '1.5rem' }}>
      <EnTeteParametrage
        icone={PlugZap}
        titre="Passerelle NSIA"
        description="Connexion d'OREOLE à NSIA EVO : état, correspondances des listes, référentiels NSIA et journal des échanges."
      />
      <div role="tablist" style={{ display: 'flex', gap: '0.4rem', marginBottom: '1rem', flexWrap: 'wrap' }}>
        {ONGLETS.map(({ id, libelle, icone: Icone }) => (
          <button key={id} type="button" role="tab" aria-selected={onglet === id} onClick={() => setParams({ onglet: id })}
            className={`btn ${onglet === id ? 'btn-primary' : 'btn-secondary'}`} style={{ display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
            <Icone size={15} /> {libelle}
          </button>
        ))}
      </div>
      {onglet === 'etat' && <OngletEtat peutRegler={peutRegler} />}
      {onglet === 'correspondances' && <OngletCorrespondances peutRegler={peutRegler} />}
      {onglet === 'referentiels' && <OngletReferentiels peutRegler={peutRegler} />}
      {onglet === 'echanges' && <OngletEchanges />}
    </div>
  );
};

export default ParametragePasserelleNsiaPage;
