import React, { useEffect, useRef, useState } from 'react';
import {
  ArrowLeft, ArrowRight, Check, ChevronDown, CircleCheck, FileSpreadsheet, FileUp, Loader2, SlidersHorizontal, TriangleAlert, Upload,
} from 'lucide-react';
import { rafasApi } from '../../../api/endpoints';
import { useToast } from '../../../context/ToastContext';
import { messageErreurApi } from '../../../utils/financeUtils';
import Modal from '../../../components/common/Modal';
import { envoyerImagesCheque, ImagesCheque } from '../../../components/cash/ImagesCheque';
import { RechercheClient } from '../../../components/common/RechercheClient';
import {
  Champ, ChampMontant, EditeurColleges, RepartitionEffectif, budgetColleges, dateFr, entier, entiteCollege, francs, libelleRang, memeNom, montantsFonds, nombre, periode, taux,
} from './rafasCommun';

/* =========================================================================
   RAFAS : création d'une convention (demandes du 2026-11-10 et du 2026-12-10).
   - L'effectif assuré d'abord : le fichier du gestionnaire doit contenir la liste de l'effectif ; il donne le souscripteur, son code et son
     n° client, les polices, la période et le rang de l'avenant, les collèges avec leurs familles, le rattachement des collèges du
     gestionnaire et les zones (POST /api/rafas/conventions/proposition/, sans écriture) ; le client du portefeuille est retrouvé ; une
     convention existante du même souscripteur est signalée.
   - Cotisations par famille : celles de la convention existante du même souscripteur, sinon celles que fixe la convention RAFAS
     (« Cotisation annuelle par collège ») pour l'entité et la catégorie ; seules les manquantes restent à saisir.
   - Premier versement du souscripteur, par entité du groupe : les honoraires de gestion (honoraires du gestionnaire et commission de
     courtage, aux taux de l'exercice sur les cotisations) se prélèvent dessus ; le reste forme le fonds des sinistres, que débitent
     ensuite les relevés du gestionnaire (alerte sous le seuil, appel de fonds conseillé).
   - Conditions types (couverture, famille, âges, préavis, délais, taux, barèmes) : celles de la dernière convention, repliées.
   - À la fin : la convention est créée avec son premier versement, puis l'effectif importé (et le relevé du même fichier, au choix).
   ========================================================================= */

const ETAPES = ['Effectif assuré', 'Souscripteur et période', 'Cotisations', 'Premier versement', 'Récapitulatif'];
const MODES = [['VIREMENT', 'Virement'], ['CHEQUE', 'Chèque'], ['ESPECES', 'Espèces'], ['MOBILE', 'Mobile money'], ['COMPENSATION', 'Compensation']];
const aujourdhui = () => new Date().toISOString().slice(0, 10);

const ajouterUnAn = (iso) => {
  if (!iso) return '';
  const d = new Date(`${iso}T00:00:00`);
  d.setFullYear(d.getFullYear() + 1);
  d.setDate(d.getDate() - 1);
  return d.toISOString().slice(0, 10);
};

// Entités du groupe souscripteur, dans l'ordre des collèges (règle du serveur) ; une seule : le souscripteur
const entitesDe = (colleges, souscripteur) => {
  const vues = [];
  colleges.forEach((x) => {
    const nom = entiteCollege(x, souscripteur);
    if (nom && !vues.some((v) => memeNom(v, nom))) vues.push(nom);
  });
  return vues.length ? vues : [String(souscripteur || '').trim()];
};

const Repris = ({ visible }) => (visible ? <span className="rafas-repris" title="Valeur reprise du fichier du gestionnaire"><CircleCheck size={11} aria-hidden="true" />Fichier</span> : null);

const ChampTexte = ({ libelle, valeur, onChange, repris, requis, aide, placeholder }) => (
  <Champ libelle={<>{libelle} <Repris visible={repris && Boolean(valeur)} /></>} requis={requis} aide={aide}>
    <input className="form-control" value={valeur ?? ''} placeholder={placeholder} onChange={(e) => onChange(e.target.value)} />
  </Champ>
);

// Conditions de la convention : résumé en une ligne, champs dépliés sur demande
const Conditions = ({ c, setC, e, setE, source }) => {
  const [ouvert, setOuvert] = useState(false);
  const nb = (cle, setter) => (ev) => setter((x) => ({ ...x, [cle]: nombre(ev.target.value) }));
  const tx = (cle, setter) => (ev) => setter((x) => ({ ...x, [cle]: ev.target.value }));
  const resume = [
    `${taux(c.taux_soins)} soins externes, ${taux(c.taux_hospitalisation)} hospitalisation`,
    `honoraires du gestionnaire ${taux(e.taux_honoraires)}, commission de courtage ${taux(e.taux_commission)}`,
    `famille ${c.composition_famille}`, `âges ${c.age_adulte} ans, enfants ${c.age_enfant} ans, étudiants ${c.age_etudiant} ans`,
    `préavis ${c.preavis_mois} mois`, `alerte du fonds ${francs(montantsFonds(e).seuil)}, appel de fonds ${francs(montantsFonds(e).appel)}`,
  ];
  const montant = (cle) => (v) => setE((x) => ({ ...x, [cle]: v }));
  return (
    <div className={`rafas-conditions${ouvert ? ' ouvert' : ''}`}>
      <button type="button" className="rafas-conditions-tete" onClick={() => setOuvert((o) => !o)} aria-expanded={ouvert}>
        <SlidersHorizontal size={16} aria-hidden="true" />
        <span>
          <strong>{source ? `Conditions reprises de la convention ${source}` : 'Conditions types d\'une convention RAFAS'}</strong>
          <span>{resume.join(' ; ')}.</span>
        </span>
        <ChevronDown size={16} className="rafas-controle-chevron" aria-hidden="true" />
      </button>
      {ouvert && (
        <div className="rafas-conditions-corps">
          <div className="rafas-grille-4">
            <Champ libelle="Gestionnaire"><input className="form-control" value={c.gestionnaire || ''} onChange={tx('gestionnaire', setC)} /></Champ>
            <Champ libelle="Taux soins externes (%)"><input className="form-control rafas-nombre" value={c.taux_soins ?? ''} onChange={nb('taux_soins', setC)} /></Champ>
            <Champ libelle="Taux hospitalisation (%)"><input className="form-control rafas-nombre" value={c.taux_hospitalisation ?? ''} onChange={nb('taux_hospitalisation', setC)} /></Champ>
            <Champ libelle="Territoire"><input className="form-control" value={c.territoire || ''} onChange={tx('territoire', setC)} /></Champ>
            <Champ libelle="Honoraires du gestionnaire (%)"><input className="form-control rafas-nombre" value={e.taux_honoraires ?? ''} onChange={nb('taux_honoraires', setE)} /></Champ>
            <Champ libelle="Commission de courtage (%)" aide="Chiffre d'affaires du cabinet."><input className="form-control rafas-nombre" value={e.taux_commission ?? ''} onChange={nb('taux_commission', setE)} /></Champ>
            <Champ libelle="Seuil d'alerte du fonds (F)"><ChampMontant valeur={montantsFonds(e).seuil} vide={0} onChange={montant('seuil_alerte_montant')} /></Champ>
            <Champ libelle="Montant d'un appel de fonds (F)"><ChampMontant valeur={montantsFonds(e).appel} vide={0} onChange={montant('montant_appel')} /></Champ>
            <Champ libelle="Composition de la famille"><input className="form-control" value={c.composition_famille || ''} onChange={tx('composition_famille', setC)} /></Champ>
            <Champ libelle="Enfants au plus"><input className="form-control rafas-nombre" value={c.enfants_max ?? ''} onChange={nb('enfants_max', setC)} /></Champ>
            <Champ libelle="Âge limite des adultes"><input className="form-control rafas-nombre" value={c.age_adulte ?? ''} onChange={nb('age_adulte', setC)} /></Champ>
            <Champ libelle="Âge limite des enfants"><input className="form-control rafas-nombre" value={c.age_enfant ?? ''} onChange={nb('age_enfant', setC)} /></Champ>
            <Champ libelle="Étudiants jusqu'à (âge)"><input className="form-control rafas-nombre" value={c.age_etudiant ?? ''} onChange={nb('age_etudiant', setC)} /></Champ>
            <Champ libelle="Préavis de dénonciation (mois)"><input className="form-control rafas-nombre" value={c.preavis_mois ?? ''} onChange={nb('preavis_mois', setC)} /></Champ>
            <Champ libelle="Présentation des demandes (mois)"><input className="form-control rafas-nombre" value={c.delai_remboursement_mois ?? ''} onChange={nb('delai_remboursement_mois', setC)} /></Champ>
            <Champ libelle="Contestation (jours)"><input className="form-control rafas-nombre" value={c.delai_contestation_jours ?? ''} onChange={nb('delai_contestation_jours', setC)} /></Champ>
          </div>
        </div>
      )}
    </div>
  );
};

const PointDeDepart = ({ proposition, lecture, onFichier, onOuvrirExistante }) => {
  const entree = useRef(null);
  const [survol, setSurvol] = useState(false);
  const p = proposition;
  return (
    <div className="rafas-depart">
      {!p && (
        <div className={`rafas-depot${survol ? ' survol' : ''}`} onDragOver={(ev) => { ev.preventDefault(); setSurvol(true); }} onDragLeave={() => setSurvol(false)}
          onDrop={(ev) => { ev.preventDefault(); setSurvol(false); onFichier(ev.dataTransfer.files?.[0]); }}>
          {lecture ? <><Loader2 size={26} className="spin" aria-hidden="true" /><p>{`Lecture de ${lecture}…`}</p></> : (
            <>
              <Upload size={26} aria-hidden="true" />
              <p><strong>La convention commence par l'effectif assuré.</strong></p>
              <p className="cs-note">Choisissez la liste de l'effectif reçue du gestionnaire : souscripteur, polices, période, collèges et familles en sont repris.</p>
              <button type="button" className="btn btn-primary rafas-bouton" onClick={() => entree.current?.click()}><FileUp size={15} /> Choisir l'effectif</button>
              <input ref={entree} type="file" accept=".xlsx,.xlsm" hidden onChange={(ev) => { onFichier(ev.target.files?.[0]); ev.target.value = ''; }} />
            </>
          )}
        </div>
      )}
      {p && (
        <div className="rafas-repris-liste">
          <div className="rafas-analyse-tete">
            <FileSpreadsheet size={20} aria-hidden="true" />
            <div><strong>{p.Fichier}</strong><span>Repris du fichier ; tout reste modifiable aux étapes suivantes.</span></div>
          </div>
          {p.Existante && (
            <div className="rafas-avertissement">
              <TriangleAlert size={15} aria-hidden="true" />
              <span>{p.Existante.motif === 'code'
                ? `Le code ${p.Convention.code_garant} de ce fichier est déjà celui de la convention « ${p.Existante.souscripteur} » : pour une nouvelle année, renouvelez-la ; s'il s'agit d'une erreur de saisie, corrigez son souscripteur.`
                : `Une convention existe déjà pour ${p.Existante.souscripteur} : pour une nouvelle année, renouvelez-la plutôt que d'en créer une seconde.`}</span>
              <button type="button" className="btn btn-secondary rafas-bouton" onClick={() => onOuvrirExistante(p.Existante.idconvention)}>Ouvrir la convention</button>
            </div>
          )}
          <ul>
            <li><CircleCheck size={15} aria-hidden="true" /><span>Effectif assuré</span><strong>{`${entier(p.Familles)} familles, ${entier(p.Beneficiaires)} bénéficiaires au ${dateFr(p.Situation)}`}</strong></li>
            <li><CircleCheck size={15} aria-hidden="true" /><span>Souscripteur</span><strong>{`${p.Convention.souscripteur}${p.Convention.code_garant ? ` (code ${p.Convention.code_garant}${p.Convention.numero_client ? `, client n°${p.Convention.numero_client}` : ''})` : ''}`}</strong></li>
            {p.Client && <li><CircleCheck size={15} aria-hidden="true" /><span>Client du portefeuille</span><strong>{p.Client.nom}</strong></li>}
            <li><CircleCheck size={15} aria-hidden="true" /><span>Polices</span><strong>{p.Convention.polices || p.Polices.map((x) => x.Libelle).join(', ')}</strong></li>
            {p.Exercice.date_effet ? (
              <li><CircleCheck size={15} aria-hidden="true" /><span>Période</span><strong>{`${libelleRang(p.Exercice.rang)} ${periode(p.Exercice)}${p.Exercice.rang ? `, convention depuis le ${dateFr(p.Exercice.debut_convention)}` : ''}`}</strong></li>
            ) : <li className="manque"><TriangleAlert size={15} aria-hidden="true" /><span>Période</span><strong>Absente du fichier : à indiquer à l'étape suivante</strong></li>}
            <li><CircleCheck size={15} aria-hidden="true" /><span>Collèges</span><strong>{`${p.Colleges.length} : ${p.Colleges.map((x) => x.libelle).join(', ')}`}</strong></li>
            {p.Prestations > 0 && <li><CircleCheck size={15} aria-hidden="true" /><span>Relevé</span><strong>{`${entier(p.Prestations)} prestations de ${p.MoisReleves[0].toLowerCase()} à ${p.MoisReleves[1].toLowerCase()}`}</strong></li>}
            <li><CircleCheck size={15} aria-hidden="true" /><span>Zones</span><strong>{`${new Set(p.Liens.map((l) => l.zone)).size} zones de concentration`}</strong></li>
          </ul>
          <RepartitionEffectif lignes={p.Repartition} />
        </div>
      )}
    </div>
  );
};

// Premier versement d'une entité : montant reçu (par défaut le montant de son appel de fonds, comme le 1er appel des courriers d'OREOLE :
// 40 000 000 F pour EXAT AGRICULTURE, 1 200 000 F pour CLUB SAINT MICHEL ; sans montant fixé, ses cotisations annuelles), date, mode,
// référence ; honoraires de gestion prélevés et fonds des sinistres qui en reste, face au seuil d'alerte de l'entité
const PremierVersement = ({ v, b, defaut, seuil, appel, prelever, plusieurs, onChange, onImages }) => {
  const frais = prelever ? b.Honoraires + b.Commission : 0;
  const fonds = (Number(v.montant ?? defaut) || 0) - frais;
  return (
    <div className={`rafas-versement${v.recu ? '' : ' inactif'}`}>
      <div className="rafas-versement-tete">
        <span><strong>{v.entite}</strong><small>{`Cotisations annuelles ${francs(b.Cotisations)}`}</small></span>
        <label><input type="checkbox" checked={v.recu} onChange={(ev) => onChange({ recu: ev.target.checked })} /> Versement reçu</label>
      </div>
      {v.recu && (
        <>
          <div className="rafas-grille-4">
            <Champ libelle="Montant versé (F)" requis><ChampMontant valeur={v.montant ?? defaut} onChange={(x) => onChange({ montant: x })} aria-label={`Montant versé, ${v.entite}`} /></Champ>
            <Champ libelle="Date du versement" requis><input type="date" className="form-control" value={v.date_versement || ''} onChange={(ev) => onChange({ date_versement: ev.target.value })} /></Champ>
            <Champ libelle="Mode"><select className="form-control" value={v.mode} onChange={(ev) => onChange({ mode: ev.target.value })}>{MODES.map(([x, l]) => <option key={x} value={x}>{l}</option>)}</select></Champ>
            <Champ libelle="Référence"><input className="form-control" value={v.reference || ''} placeholder="N° de virement ou de chèque" onChange={(ev) => onChange({ reference: ev.target.value })} /></Champ>
          </div>
          {v.mode === 'CHEQUE' && <ImagesCheque origine="rafas" enAttente={v.images || []} setEnAttente={onImages} />}
          <dl className="rafas-versement-calcul">
            <div><dt>Honoraires du gestionnaire</dt><dd>{prelever ? `- ${francs(b.Honoraires)}` : '-'}</dd></div>
            <div><dt>Commission de courtage</dt><dd>{prelever ? `- ${francs(b.Commission)}` : '-'}</dd></div>
            <div><dt>Honoraires de gestion prélevés</dt><dd>{prelever ? `- ${francs(frais)}` : '-'}</dd></div>
            <div className={`fonds${fonds < seuil ? ' sous-seuil' : ''}`}><dt>{`Fonds des sinistres${plusieurs ? `, ${v.entite}` : ''}`}</dt><dd>{francs(fonds)}</dd></div>
          </dl>
          {fonds < seuil && (
            <p className="rafas-avertissement"><TriangleAlert size={15} aria-hidden="true" />
              <span>{`Sous le seuil d'alerte de ${francs(seuil)} : un appel de fonds${appel > 0 ? ` de ${francs(appel)}` : ''} sera conseillé.`}</span></p>
          )}
        </>
      )}
    </div>
  );
};

const AssistantConvention = ({ ouvert, onFermer, modeles, onCree, onOuvrirExistante }) => {
  const { success, warning, error: toastError } = useToast();
  const [etape, setEtape] = useState(0);
  const [envoi, setEnvoi] = useState('');
  const [fichier, setFichier] = useState(null);
  const [lecture, setLecture] = useState('');
  const [proposition, setProposition] = useState(null);
  const [importerReleve, setImporterReleve] = useState(true);
  const [client, setClient] = useState(null);
  const [c, setC] = useState({});
  const [e, setE] = useState({});
  const [colleges, setColleges] = useState([]);
  const [versements, setVersements] = useState([]);
  const [prelever, setPrelever] = useState(true);

  useEffect(() => {
    if (!ouvert || !modeles) return;
    setEtape(0);
    setFichier(null);
    setProposition(null);
    setImporterReleve(true);
    setC({ ...modeles.Convention, souscripteur: '', adresse: '', contact: '', representant: '', code_garant: '', numero_client: '', polices: '' });
    setE({ ...modeles.Exercice, date_effet: '', date_echeance: '', date_signature: '', rang: 0 });
    setColleges([]);
    setClient(null);
    setVersements([]);
    setPrelever(true);
  }, [ouvert, modeles]);

  const lire = async (f) => {
    if (!f) return;
    setLecture(f.name);
    try {
      const p = await rafasApi.proposerConvention(f);
      setFichier(f);
      setProposition(p);
      setC({ ...p.Convention, representant: '' });
      setE({ ...p.Exercice, date_signature: '' });
      setColleges(p.Colleges.map((x) => ({ ...x, code: '' })));
      setClient(p.Client ? { IdClient: p.Client.idclient, Nom: p.Client.nom, Telephone: p.Client.telephone, Adresse: p.Client.adresse } : null);
      setVersements([]);
    } catch (err) {
      toastError(messageErreurApi(err));
    } finally {
      setLecture('');
    }
  };

  // Premier versement : une ligne par entité, gardée quand on revient en arrière ; montant par défaut = appel de fonds de l'entité
  const entites = entitesDe(colleges, c.souscripteur);
  const budgetEntite = (nom) => budgetColleges(entites.length > 1 ? colleges.filter((x) => memeNom(entiteCollege(x, c.souscripteur), nom)) : colleges,
    e.taux_honoraires, e.taux_commission);
  // Seuil d'alerte et appel propres à une entreprise du groupe (réglage de l'administration : CLUB SAINT MICHEL 1 500 000 F et 1 200 000 F),
  // sinon ceux de l'exercice
  const montantsEntite = (nom) => {
    const propre = entites.length > 1 && (modeles?.MontantsEntites || []).find((x) => memeNom(x.Entite, nom));
    return propre ? { seuil: propre.Seuil, appel: propre.Appel } : montantsFonds(e);
  };
  const versementDefaut = (nom) => montantsEntite(nom).appel || budgetEntite(nom).Cotisations;
  useEffect(() => {
    if (etape !== 3) return;
    setVersements((avant) => entites.map((nom) => avant.find((v) => memeNom(v.entite, nom))
      || { entite: nom, recu: true, montant: null, date_versement: aujourdhui(), mode: 'VIREMENT', reference: '' }));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [etape]);
  const changerVersement = (i, champs) => setVersements((vs) => vs.map((v, j) => (j === i ? { ...v, ...champs } : v)));
  const changerImages = (i, f) => setVersements((vs) => vs.map((v, j) => (j === i ? { ...v, images: typeof f === 'function' ? f(v.images || []) : f } : v)));
  const verses = versements.filter((v) => v.recu).map((v) => ({ ...v, montant: v.montant ?? versementDefaut(v.entite) }));
  const totalVerse = verses.reduce((s, v) => s + (Number(v.montant) || 0), 0);
  const fraisPreleves = prelever ? verses.reduce((s, v) => { const x = budgetEntite(v.entite); return s + x.Honoraires + x.Commission; }, 0) : 0;
  const { seuil, appel } = montantsFonds(e);

  const b = budgetColleges(colleges, e.taux_honoraires, e.taux_commission);
  const manquantes = colleges.filter((x) => !Number(x.cotisation));
  const fixees = colleges.filter((x) => x.cotisation_source === 'convention').length;
  const incomplet = verses.find((v) => !(Number(v.montant) > 0) || !v.date_versement);
  const erreurs = [
    !proposition && "Choisissez la liste de l'effectif.",
    (!String(c.souscripteur || '').trim() && 'Indiquez le souscripteur.') || ((!e.date_effet || !e.date_echeance || e.date_echeance <= e.date_effet) && "Indiquez la période : l'échéance suit la date d'effet."),
    (!colleges.length && 'Ajoutez au moins un collège.') || (colleges.some((x) => !String(x.libelle || '').trim()) && 'Chaque collège a un libellé.')
      || (manquantes.length && `Cotisation par famille à indiquer : ${manquantes.map((x) => x.libelle).join(', ')}.`),
    incomplet && `Indiquez le montant et la date du premier versement de ${incomplet.entite}.`,
    null,
  ];
  const bloquant = erreurs[etape];
  const effectifs = (proposition?.Feuilles || []).filter((f) => f.Proposee && f.Nature === 'EFFECTIF');
  const releves = (proposition?.Feuilles || []).filter((f) => f.Proposee && f.Nature === 'SINISTRES');

  const enregistrer = async () => {
    const premiere = erreurs.find(Boolean);
    if (premiere) { toastError(premiere); return; }
    setEnvoi('creation');
    try {
      const liens = (proposition?.Liens || []).map((l) => ({ ...l, college_libelle: (colleges.find((x) => (x.codes || []).includes(l.code_college)) || {}).libelle || '' }));
      const r = await rafasApi.creer({
        Convention: { ...c, idclient: client?.IdClient || null },
        Exercice: { ...e, colleges: colleges.map(({ codes, beneficiaires, cotisation_source: source, entite, ...x }) => x) },
        Liens: liens,
        Versements: verses.map((v) => ({ entite: v.entite, montant: v.montant, date_versement: v.date_versement, mode: v.mode, reference: v.reference, prelever_frais: prelever })),
      });
      const id = r.Convention.idconvention;
      // Image du chèque de chaque premier versement, rattachée au versement créé ; un échec n'annule pas la convention
      for (const cree of r.PremiersVersements || []) {
        const v = verses.find((x) => (x.entite || '') === cree.Entite);
        if (v?.mode !== 'CHEQUE' || !v.images?.length) continue;
        const echecs = await envoyerImagesCheque('rafas', cree.IdVersement, v.images);
        if (echecs.length) toastError(`Image du chèque${verses.length > 1 ? ` de ${v.entite}` : ''} non enregistrée : ${echecs.map((x) => x.erreur).join(', ')}`);
      }
      // Effectif importé d'office (la convention commence par lui), relevé du même fichier au choix
      const feuilles = [...effectifs, ...(importerReleve ? releves : [])];
      let importe = false;
      if (fichier && feuilles.length) {
        setEnvoi('import');
        try {
          await rafasApi.importer(id, fichier, {
            feuilles: feuilles.map((f) => f.Feuille),
            situations: Object.fromEntries(effectifs.filter((f) => f.Situation).map((f) => [f.Feuille, f.Situation])),
          });
          importe = true;
        } catch (err) {
          toastError(`Convention créée, mais l'effectif n'a pas pu être importé : ${messageErreurApi(err)} Importez-le depuis l'onglet Fichiers du gestionnaire.`);
        }
      }
      success(`Convention RAFAS ${c.souscripteur} enregistrée${verses.length ? ' avec son premier versement' : ''}${importe ? ', effectif importé' : ''}.`);
      if (!verses.length) warning(`Aucun versement reçu : le fonds est vide, un appel de fonds de ${francs(appel)} est conseillé.`);
      onCree(id, importe);
    } catch (err) {
      toastError(messageErreurApi(err));
    } finally {
      setEnvoi('');
    }
  };

  const ch = (cle) => (v) => setC((x) => ({ ...x, [cle]: v }));
  const repris = Boolean(proposition);
  return (
    <Modal isOpen={ouvert} onClose={onFermer} title="Nouvelle convention RAFAS" subtitle="Régime autofinancé d'assurance santé géré pour le compte du souscripteur" maxWidth="1000px">
      <ol className="rafas-etapes" aria-label="Étapes">
        {ETAPES.map((libelle, i) => (
          <li key={libelle} className={i === etape ? 'actif' : i < etape ? 'fait' : ''} aria-current={i === etape ? 'step' : undefined}>
            <span>{i < etape ? <Check size={13} /> : i + 1}</span>{libelle}
          </li>
        ))}
      </ol>
      <div className="rafas-etape" key={etape}>
        {etape === 0 && <PointDeDepart proposition={proposition} lecture={lecture} onFichier={lire} onOuvrirExistante={onOuvrirExistante} />}
        {etape === 1 && (
          <>
            <div className="rafas-grille-2">
              <div style={{ gridColumn: '1 / -1' }}>
                <RechercheClient label="Client du portefeuille (facultatif)" personne={client}
                  onChoisir={(p) => { setClient(p); setC((x) => ({ ...x, souscripteur: x.souscripteur || p.Nom, adresse: x.adresse || p.Adresse, contact: x.contact || p.Telephone })); }} />
              </div>
              <ChampTexte libelle="Souscripteur" requis valeur={c.souscripteur} onChange={ch('souscripteur')} repris={repris} placeholder="Ex. EXAT AGRICULTURE" />
              <ChampTexte libelle="Représentant" valeur={c.representant} onChange={ch('representant')} placeholder="Nom et fonction" />
              <ChampTexte libelle="Adresse postale" valeur={c.adresse} onChange={ch('adresse')} repris={repris && Boolean(proposition?.Client)} />
              <ChampTexte libelle="Contact" valeur={c.contact} onChange={ch('contact')} repris={repris && Boolean(proposition?.Client)} />
              <ChampTexte libelle="Polices du gestionnaire" valeur={c.polices} onChange={ch('polices')} repris={repris} aide="Numéros séparés par une barre oblique." />
              <ChampTexte libelle="Code du souscripteur dans les fichiers" valeur={c.code_garant} onChange={(v) => setC((x) => ({ ...x, code_garant: v.toUpperCase() }))} repris={repris} />
              <ChampTexte libelle="N° client chez le gestionnaire" valeur={c.numero_client} onChange={ch('numero_client')} repris={repris} />
              <ChampTexte libelle="Gestionnaire" valeur={c.gestionnaire} onChange={ch('gestionnaire')} />
            </div>
            <h3 className="rafas-sous-titre">Période</h3>
            <div className="rafas-grille-4">
              <Champ libelle={<>Date d'effet <Repris visible={repris && Boolean(e.date_effet)} /></>} requis>
                <input type="date" className="form-control" value={e.date_effet || ''} onChange={(ev) => setE((x) => ({ ...x, date_effet: ev.target.value, date_echeance: x.date_echeance || ajouterUnAn(ev.target.value) }))} />
              </Champ>
              <Champ libelle={<>Date d'échéance <Repris visible={repris && Boolean(e.date_echeance)} /></>} requis>
                <input type="date" className="form-control" value={e.date_echeance || ''} onChange={(ev) => setE((x) => ({ ...x, date_echeance: ev.target.value }))} />
              </Champ>
              <Champ libelle={<>Exercice <Repris visible={repris && e.rang !== undefined && Boolean(e.date_effet)} /></>} aide={e.rang ? `Convention depuis le ${dateFr(e.debut_convention || '')}` : undefined}>
                <select className="form-control" value={e.rang ?? 0} onChange={(ev) => setE((x) => ({ ...x, rang: Number(ev.target.value) }))}>
                  {[0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10].map((r) => <option key={r} value={r}>{libelleRang(r)}</option>)}
                </select>
              </Champ>
              <Champ libelle="Date de signature"><input type="date" className="form-control" value={e.date_signature || ''} onChange={(ev) => setE((x) => ({ ...x, date_signature: ev.target.value }))} /></Champ>
            </div>
          </>
        )}
        {etape === 2 && (
          <>
            <p className="rafas-consigne">
              {`${colleges.length} collèges repris de l'effectif, avec leurs familles.`}
              {fixees ? ` Cotisation annuelle par famille reprise de la convention pour ${fixees === colleges.length ? 'tous' : `${fixees} d'entre eux`}.` : ''}
              {manquantes.length ? ` Indiquez la cotisation par famille des ${manquantes.length === colleges.length ? 'collèges' : `${manquantes.length} autres`}, telle qu'elle figure à la convention ou au dernier avenant.` : ''}
            </p>
            <EditeurColleges colleges={colleges} onChange={setColleges} modeles={modeles?.Colleges} exigerCotisation />
          </>
        )}
        {etape === 3 && (
          <div className="rafas-versements">
            <p className="rafas-consigne">Provision versée par le souscripteur en début d'exercice. Les honoraires de gestion se prélèvent dessus ; le reste forme le fonds des sinistres.</p>
            <label className="rafas-importer-aussi">
              <input type="checkbox" checked={prelever} onChange={(ev) => setPrelever(ev.target.checked)} />
              <span>
                <strong>Prélever les honoraires de gestion sur ce versement</strong>
                <span>{`Honoraires du gestionnaire ${taux(e.taux_honoraires)} et commission de courtage ${taux(e.taux_commission)} des cotisations de l'exercice.`}</span>
              </span>
            </label>
            {versements.map((v, i) => (
              <PremierVersement key={v.entite} v={v} b={budgetEntite(v.entite)} defaut={versementDefaut(v.entite)} seuil={montantsEntite(v.entite).seuil}
                appel={montantsEntite(v.entite).appel} prelever={prelever} plusieurs={versements.length > 1}
                onChange={(champs) => changerVersement(i, champs)} onImages={(f) => changerImages(i, f)} />
            ))}
          </div>
        )}
        {etape === 4 && (
          <div className="rafas-recap">
            <div className="cs-tuiles larges">
              <div className="cs-tuile"><div className="cs-tuile-libelle">Cotisations annuelles</div><div className="cs-tuile-valeur">{francs(b.Cotisations)}</div>
                <div className="cs-tuile-detail">{`${entier(colleges.reduce((s, x) => s + (Number(x.familles) || 0), 0))} familles, ${colleges.length} collèges`}</div></div>
              <div className="cs-tuile"><div className="cs-tuile-libelle">Honoraires du gestionnaire</div><div className="cs-tuile-valeur">{francs(b.Honoraires)}</div><div className="cs-tuile-detail">{`${taux(e.taux_honoraires)} des cotisations`}</div></div>
              <div className="cs-tuile rafas-tuile-accent"><div className="cs-tuile-libelle">Commission de courtage</div><div className="cs-tuile-valeur">{francs(b.Commission)}</div><div className="cs-tuile-detail">{`${taux(e.taux_commission)}, chiffre d'affaires`}</div></div>
              <div className="cs-tuile"><div className="cs-tuile-libelle">Premier versement</div><div className="cs-tuile-valeur">{verses.length ? francs(totalVerse) : 'Non reçu'}</div>
                <div className="cs-tuile-detail">{verses.length ? `Fonds des sinistres ${francs(totalVerse - fraisPreleves)}` : `Appel de fonds conseillé : ${francs(appel)}`}</div></div>
            </div>
            <dl className="cs-chiffres-cles">
              <div><dt>Souscripteur</dt><dd>{c.souscripteur || '-'}</dd></div>
              <div><dt>Gestionnaire</dt><dd>{c.gestionnaire}</dd></div>
              <div><dt>Exercice</dt><dd>{`${libelleRang(e.rang || 0)} ${periode(e)}`}</dd></div>
              <div><dt>Polices</dt><dd>{c.polices || '-'}</dd></div>
              {verses.map((v) => (
                <div key={v.entite}><dt>{`Versement${verses.length > 1 ? `, ${v.entite}` : ''}`}</dt><dd>{`${francs(v.montant)} le ${dateFr(v.date_versement)}`}</dd></div>
              ))}
              <div><dt>Honoraires de gestion prélevés</dt><dd>{prelever && verses.length ? francs(fraisPreleves) : 'Aucun'}</dd></div>
            </dl>
            <Conditions c={c} setC={setC} e={e} setE={setE} source={modeles?.Source} />
            {effectifs.length > 0 && (
              <p className="rafas-avertissement info"><CircleCheck size={15} aria-hidden="true" />
                <span>{`Effectif importé avec la convention : ${effectifs.map((f) => `${entier(f.Beneficiaires ?? f.Lignes)} bénéficiaires au ${dateFr(f.Situation)}`).join(' ; ')}.`}</span></p>
            )}
            {releves.length > 0 && (
              <label className="rafas-importer-aussi">
                <input type="checkbox" checked={importerReleve} onChange={(ev) => setImporterReleve(ev.target.checked)} />
                <span>
                  <strong>Importer aussi le relevé des prestations</strong>
                  <span>{releves.map((f) => `« ${f.Feuille} » : ${entier(f.Lignes)} prestations`).join(' ; ')}</span>
                </span>
              </label>
            )}
            {erreurs.filter(Boolean).map((m) => <p key={m} className="rafas-erreur">{m}</p>)}
          </div>
        )}
      </div>
      <div className="rafas-pied-assistant">
        <button type="button" className="btn btn-secondary rafas-bouton" onClick={() => (etape ? setEtape(etape - 1) : onFermer())}>
          <ArrowLeft size={15} /> {etape ? 'Précédent' : 'Annuler'}
        </button>
        {etape === 0 && !proposition ? null : etape < ETAPES.length - 1 ? (
          <button type="button" className="btn btn-primary rafas-bouton" disabled={Boolean(bloquant)} title={bloquant || undefined} onClick={() => setEtape(etape + 1)}>
            Suivant <ArrowRight size={15} />
          </button>
        ) : (
          <button type="button" className="btn btn-primary rafas-bouton" disabled={Boolean(envoi)} onClick={enregistrer}>
            {envoi ? <Loader2 size={15} className="spin" /> : <Check size={15} />}
            {envoi === 'import' ? " Import de l'effectif…" : envoi ? ' Création…' : ' Créer la convention'}
          </button>
        )}
      </div>
    </Modal>
  );
};

export default AssistantConvention;
