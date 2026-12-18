import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Building2, CalendarPlus, Check, HeartPulse, ListChecks, Loader2, Pencil, Printer, RefreshCw, Trash2, UserRound, X } from 'lucide-react';
import { rafasApi } from '../../../api/endpoints';
import { useToast } from '../../../context/ToastContext';
import { aLeDroit } from '../../../utils/droits';
import { confirmer } from '../../../utils/dialogue';
import { messageErreurApi } from '../../../utils/financeUtils';
import { imprimerConditions } from '../../../utils/impressionsRafas';
import Modal from '../../../components/common/Modal';
import SuppressionConvention from './SuppressionConvention';
import {
  Badge, Carte, Champ, ChampMontant, EditeurBareme, EditeurColleges, MONTANT_APPEL_FONDS, SEUIL_ALERTE_FONDS, budgetColleges, dateFr, entier, francs, libelleRang,
  memeNom, montantsFonds, nombre, periode, taux,
} from './rafasCommun';

/* Convention : souscripteur, gestionnaire, règles de couverture et de famille ; exercices (convention de base puis avenants de
   renouvellement) avec leurs collèges, cotisations, familles, barèmes, honoraires et commission ; renouvellement et conditions particulières. */

// Champs de la convention par bloc : [clé, libellé, type, unité affichée en lecture]
const GROUPES = [
  { titre: 'Souscripteur', icone: UserRound, champs: [
    ['souscripteur', 'Souscripteur', 'texte'], ['representant', 'Représentant', 'texte'], ['adresse', 'Adresse postale', 'texte'], ['contact', 'Contact', 'texte'],
  ] },
  { titre: 'Gestionnaire', icone: Building2, champs: [
    ['gestionnaire', 'Gestionnaire', 'texte'], ['polices', 'Polices du gestionnaire', 'texte'], ['numero_client', 'N° client chez le gestionnaire', 'texte'],
    ['code_garant', 'Code dans les fichiers (CodGar)', 'texte'], ['nature_risque', 'Nature du risque', 'texte'], ['territoire', 'Territoire', 'texte'],
  ] },
  { titre: 'Couverture et famille', icone: HeartPulse, champs: [
    ['taux_soins', 'Taux soins externes (%)', 'nombre', ' %'], ['taux_hospitalisation', 'Taux hospitalisation (%)', 'nombre', ' %'],
    ['composition_famille', 'Composition de la famille', 'texte'], ['enfants_max', 'Enfants au plus', 'nombre'], ['age_adulte', 'Âge limite des adultes', 'nombre', ' ans'],
    ['age_enfant', 'Âge limite des enfants', 'nombre', ' ans'], ['age_etudiant', "Étudiants jusqu'à (âge)", 'nombre', ' ans'], ['preavis_mois', 'Préavis (mois)', 'nombre', ' mois'],
    ['delai_remboursement_mois', 'Délai de présentation des demandes (mois)', 'nombre', ' mois'], ['delai_contestation_jours', 'Délai de contestation (jours)', 'nombre', ' jours'],
  ] },
];
// En lecture, le libellé perd son unité entre parenthèses : l'unité suit la valeur
const sansUnite = (libelle) => libelle.replace(/\s*\((%|âge|mois|jours)\)$/, '');
const valeurChamp = (v, unite) => (v === '' || v === null || v === undefined ? '-' : `${String(v)}${unite || ''}`);

/* Seuil d'alerte et appel de fonds : ceux de l'exercice, ou ceux de chaque entreprise d'un groupe (2026-12-14 : CLUB SAINT MICHEL, seuil
   1 500 000 F, appel saisi à chaque fois) ; le seuil de l'exercice suit alors celui du souscripteur */
const MontantsEntreprises = ({ lignes, onChange }) => {
  const changer = (i, champ, v) => onChange(lignes.map((x, j) => (j === i ? { ...x, [champ]: v } : x)));
  return (
    <div className="table-wrapper" style={{ marginTop: '0.6rem' }}>
      <table className="data-table" style={{ fontSize: '0.85rem' }}>
        <thead><tr><th>Entreprise</th><th>Seuil d'alerte du fonds (F)</th><th>Montant d'un appel de fonds (F)</th></tr></thead>
        <tbody>
          {lignes.map((x, i) => (
            <tr key={x.Entite}>
              <td><strong>{x.Entite}</strong></td>
              <td style={{ minWidth: 170 }}><ChampMontant valeur={x.Seuil} onChange={(v) => changer(i, 'Seuil', v)} aria-label={`Seuil d'alerte, ${x.Entite}`} /></td>
              <td style={{ minWidth: 260 }}>
                <div className="rafas-actions-ligne">
                  {!x.AppelSaisi && <ChampMontant valeur={x.Appel} onChange={(v) => changer(i, 'Appel', v)} aria-label={`Montant d'un appel, ${x.Entite}`} />}
                  <label className="cs-filtre en-ligne">
                    <input type="checkbox" checked={Boolean(x.AppelSaisi)} onChange={(ev) => changer(i, 'AppelSaisi', ev.target.checked)} />
                    <span>Saisi à chaque appel</span>
                  </label>
                </div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
};

const EditeurExercice = ({ exercice, convention, souscripteur, onFermer, onEnregistre, familiesReelles }) => {
  const { success, error: toastError } = useToast();
  const [e, setE] = useState(null);
  const [envoi, setEnvoi] = useState(false);
  useEffect(() => {
    if (!exercice) { setE(null); return; }
    const m = montantsFonds(exercice);
    setE({ ...exercice, seuil_alerte_montant: m.seuil, montant_appel: m.appel, MontantsEntites: (exercice.MontantsEntites || []).map((x) => ({ ...x })),
      colleges: exercice.colleges.map((c) => ({ ...c })) });
  }, [exercice]);
  if (!e) return null;
  const b = budgetColleges(e.colleges, e.taux_honoraires, e.taux_commission);
  const parEntreprise = e.MontantsEntites.length > 1;
  const vide = (v) => v === '' || v === null || v === undefined;
  const enregistrer = async () => {
    if (parEntreprise ? e.MontantsEntites.some((x) => vide(x.Seuil) || (!x.AppelSaisi && vide(x.Appel))) : vide(e.seuil_alerte_montant) || vide(e.montant_appel)) {
      toastError(parEntreprise ? "Indiquez le seuil d'alerte et l'appel de fonds de chaque entreprise." : "Indiquez le seuil d'alerte et le montant d'un appel de fonds.");
      return;
    }
    const principale = parEntreprise ? e.MontantsEntites.find((x) => memeNom(x.Entite, souscripteur)) || e.MontantsEntites[0] : null;
    setEnvoi(true);
    try {
      const donnees = { date_effet: e.date_effet, date_echeance: e.date_echeance, date_signature: e.date_signature || null, taux_honoraires: e.taux_honoraires,
        taux_commission: e.taux_commission, observations: e.observations || '', colleges: e.colleges,
        seuil_alerte_montant: principale ? principale.Seuil : e.seuil_alerte_montant,
        montant_appel: principale ? (principale.AppelSaisi ? 0 : principale.Appel) : e.montant_appel,
        ...(parEntreprise ? { montants_entites: e.MontantsEntites.map((x) => ({ Entite: x.Entite, Seuil: x.Seuil, Appel: x.AppelSaisi ? 0 : x.Appel, AppelSaisi: Boolean(x.AppelSaisi) })) } : {}) };
      const r = e.idexercice ? await rafasApi.modifierExercice(convention, e.idexercice, donnees) : await rafasApi.ajouterExercice(convention, donnees);
      success('Exercice enregistré.');
      onEnregistre(r);
    } catch (err) {
      toastError(messageErreurApi(err));
    } finally {
      setEnvoi(false);
    }
  };
  const champ = (cle, conv) => (ev) => setE({ ...e, [cle]: conv ? conv(ev.target.value) : ev.target.value });
  return (
    <Modal isOpen onClose={onFermer} title={e.idexercice ? `${libelleRang(e.rang)} : période et collèges` : 'Nouvel exercice'} subtitle="Cotisation annuelle par famille, familles et barème de chaque collège" maxWidth="1000px">
      <div className="rafas-grille-4">
        <Champ libelle="Date d'effet" requis><input type="date" className="form-control" value={e.date_effet || ''} onChange={champ('date_effet')} /></Champ>
        <Champ libelle="Date d'échéance" requis><input type="date" className="form-control" value={e.date_echeance || ''} onChange={champ('date_echeance')} /></Champ>
        <Champ libelle="Date de signature"><input type="date" className="form-control" value={e.date_signature || ''} onChange={champ('date_signature')} /></Champ>
        <Champ libelle="Honoraires du gestionnaire (%)"><input className="form-control rafas-nombre" value={e.taux_honoraires ?? ''} onChange={champ('taux_honoraires', nombre)} /></Champ>
        <Champ libelle="Commission de courtage (%)"><input className="form-control rafas-nombre" value={e.taux_commission ?? ''} onChange={champ('taux_commission', nombre)} /></Champ>
        {!parEntreprise && <Champ libelle="Seuil d'alerte du fonds (F)" requis><ChampMontant valeur={e.seuil_alerte_montant} onChange={(v) => setE({ ...e, seuil_alerte_montant: v })} /></Champ>}
        {!parEntreprise && <Champ libelle="Montant d'un appel de fonds (F)" requis><ChampMontant valeur={e.montant_appel} onChange={(v) => setE({ ...e, montant_appel: v })} /></Champ>}
      </div>
      {parEntreprise && <MontantsEntreprises lignes={e.MontantsEntites} onChange={(MontantsEntites) => setE({ ...e, MontantsEntites })} />}
      <h3 className="rafas-sous-titre">Collèges</h3>
      <EditeurColleges colleges={e.colleges} onChange={(colleges) => setE({ ...e, colleges })} familiesReelles={familiesReelles} />
      <div className="rafas-recap-ligne">
        <span>{`Cotisations ${francs(b.Cotisations)}`}</span><span>{`Honoraires ${francs(b.Honoraires)}`}</span>
        <span>{`Commission ${francs(b.Commission)}`}</span><strong>{`Enveloppe des sinistres ${francs(b.Enveloppe)}`}</strong>
      </div>
      <div className="rafas-pied-assistant">
        <button type="button" className="btn btn-secondary" onClick={onFermer}>Annuler</button>
        <button type="button" className="btn btn-primary rafas-bouton" disabled={envoi} onClick={enregistrer}>{envoi ? <Loader2 size={15} className="spin" /> : <Check size={15} />} Enregistrer</button>
      </div>
    </Modal>
  );
};

const OngletConvention = ({ id, convention, onModifie }) => {
  const { success, error: toastError } = useToast();
  const [edition, setEdition] = useState(null);
  const [exercice, setExercice] = useState(null);
  const [bareme, setBareme] = useState(null);
  const [envoi, setEnvoi] = useState(false);
  const [suppression, setSuppression] = useState(false);
  const navigate = useNavigate();
  const peut = aLeDroit('rafas.manage');
  const peutSupprimer = aLeDroit('rafas.delete');
  const c = convention.Convention;
  const familles = convention.Fonds ? Object.fromEntries(convention.Fonds.Colleges.filter((x) => x.FamillesReelles !== null).map((x) => [x.Code, x.FamillesReelles])) : null;

  const executer = async (fonction, message) => {
    setEnvoi(true);
    try {
      const r = await fonction();
      onModifie(r);
      success(message);
      return true;
    } catch (err) {
      toastError(messageErreurApi(err));
      return false;
    } finally {
      setEnvoi(false);
    }
  };
  const renouveler = async () => {
    const dernier = convention.Exercices[convention.Exercices.length - 1];
    const effectif = convention.Fonds?.BudgetReel;
    const choix = await confirmer({
      titre: `Avenant n°${dernier.rang + 1} de renouvellement`,
      message: `Nouvel exercice de 12 mois à la suite du ${dateFr(dernier.date_echeance)}, avec les mêmes collèges, cotisations et barèmes.`,
      consequences: effectif ? `Familles reprises de l'effectif du gestionnaire (${entier(convention.Fonds.Colleges.reduce((s, x) => s + (x.FamillesReelles || 0), 0))} familles) ; modifiables ensuite.`
        : "Familles de l'exercice précédent reprises ; modifiables ensuite.",
      confirmer: 'Renouveler',
    });
    if (choix) executer(() => rafasApi.renouveler(id, effectif ? 'effectif' : 'convention'), 'Avenant de renouvellement créé.');
  };
  const supprimer = async (e) => {
    if (await confirmer({ titre: 'Supprimer cet exercice', message: `${libelleRang(e.rang)} ${periode(e)}`, confirmer: 'Supprimer', ton: 'danger' })) {
      executer(() => rafasApi.supprimerExercice(id, e.idexercice), 'Exercice supprimé.');
    }
  };
  const enregistrerConvention = () => executer(() => rafasApi.modifier(id, edition), 'Convention enregistrée.').then((ok) => ok && setEdition(null));

  return (
    <div className="cs-pile">
      <Carte titre="Convention" sousTitre="Souscripteur, gestionnaire, couverture et règles de la famille."
        actions={(peut || peutSupprimer) && (edition ? (
          <>
            <button type="button" className="btn btn-secondary rafas-bouton" onClick={() => setEdition(null)}><X size={15} /> Annuler</button>
            <button type="button" className="btn btn-primary rafas-bouton" disabled={envoi} onClick={enregistrerConvention}><Check size={15} /> Enregistrer</button>
          </>
        ) : (
          <>
            {peutSupprimer && <button type="button" className="btn btn-secondary rafas-bouton rafas-supprimer" onClick={() => setSuppression(true)}><Trash2 size={15} /> Supprimer</button>}
            {peut && <button type="button" className="btn btn-secondary rafas-bouton" onClick={() => setEdition({ ...c })}><Pencil size={15} /> Modifier</button>}
          </>
        ))}>
        {edition ? (
          <div className="rafas-grille-4">
            {GROUPES.map((g) => (
              <React.Fragment key={g.titre}>
                <h3 className="rafas-sous-titre rafas-grille-titre"><g.icone size={15} aria-hidden="true" />{g.titre}</h3>
                {g.champs.map(([cle, libelle, type]) => (
                  <Champ key={cle} libelle={libelle}>
                    <input className={`form-control${type === 'nombre' ? ' rafas-nombre' : ''}`} value={edition[cle] ?? ''} onChange={(e) => setEdition({ ...edition, [cle]: type === 'nombre' ? nombre(e.target.value) : e.target.value })} />
                  </Champ>
                ))}
              </React.Fragment>
            ))}
            <h3 className="rafas-sous-titre rafas-grille-titre">Suivi</h3>
            <Champ libelle="Statut">
              <select className="form-control" value={edition.statut} onChange={(e) => setEdition({ ...edition, statut: e.target.value })}>
                <option value="EN_VIGUEUR">En vigueur</option><option value="RESILIEE">Résiliée</option>
              </select>
            </Champ>
            <Champ libelle="Observations" large><textarea className="form-control" rows={2} value={edition.observations || ''} onChange={(e) => setEdition({ ...edition, observations: e.target.value })} /></Champ>
          </div>
        ) : (
          <div className="rafas-fiche-blocs">
            {GROUPES.map((g, i) => (
              <section key={g.titre} className="rafas-fiche-bloc">
                <h3><span className="rafas-fiche-icone" aria-hidden="true"><g.icone size={15} /></span>{g.titre}</h3>
                <dl>
                  {g.champs.map(([cle, libelle, , unite]) => <div key={cle}><dt>{sansUnite(libelle)}</dt><dd>{valeurChamp(c[cle], unite)}</dd></div>)}
                  {i === 0 && convention.Client && <div><dt>Client du portefeuille</dt><dd>{convention.Client.nom}</dd></div>}
                </dl>
              </section>
            ))}
          </div>
        )}
      </Carte>

      <Carte titre="Exercices" sousTitre="Convention de base puis avenants de renouvellement : une période de 12 mois, tacitement reconduite."
        actions={peut && <>
          <button type="button" className="btn btn-secondary rafas-bouton" onClick={() => setExercice({ rang: null, date_effet: '', date_echeance: '', taux_honoraires: 8.5, taux_commission: 6.5, seuil_alerte_montant: SEUIL_ALERTE_FONDS, montant_appel: MONTANT_APPEL_FONDS, colleges: convention.Exercices.length ? convention.Exercices[convention.Exercices.length - 1].colleges : [], MontantsEntites: convention.Exercices.length ? convention.Exercices[convention.Exercices.length - 1].MontantsEntites : [] })}>
            <CalendarPlus size={15} /> Exercice antérieur
          </button>
          <button type="button" className="btn btn-primary rafas-bouton" disabled={envoi} onClick={renouveler}><RefreshCw size={15} /> Renouveler</button>
        </>}>
        <ol className="rafas-frise">
          {[...convention.Exercices].reverse().map((e) => (
            <li key={e.idexercice} className={e.idexercice === convention.ExerciceCourant ? 'courant' : ''}>
              <div className="rafas-frise-tete">
                <div>
                  <strong>{libelleRang(e.rang)}</strong>
                  <span>{periode(e)}</span>
                </div>
                <div className="rafas-actions">
                  {e.idexercice === convention.ExerciceCourant && <Badge ton="info">En cours</Badge>}
                  <button type="button" className="rafas-icone-bouton" title="Imprimer les conditions particulières" onClick={() => imprimerConditions(c, e)}><Printer size={15} /></button>
                  {peut && <button type="button" className="rafas-icone-bouton" title="Modifier" onClick={() => setExercice(e)}><Pencil size={15} /></button>}
                  {peut && convention.Exercices.length > 1 && <button type="button" className="rafas-icone-bouton danger" title="Supprimer" onClick={() => supprimer(e)}><Trash2 size={15} /></button>}
                </div>
              </div>
              <dl className="rafas-frise-chiffres">
                <div><dt>Cotisations</dt><dd>{francs(e.budget.Cotisations)}</dd></div>
                <div><dt>{`Honoraires ${taux(e.taux_honoraires)}`}</dt><dd>{francs(e.budget.Honoraires)}</dd></div>
                <div><dt>{`Commission ${taux(e.taux_commission)}`}</dt><dd>{francs(e.budget.Commission)}</dd></div>
                <div className="accent"><dt>Enveloppe des sinistres</dt><dd>{francs(e.budget.Enveloppe)}</dd></div>
                <div><dt>Seuil d'alerte</dt><dd>{francs(montantsFonds(e).seuil)}</dd></div>
                <div><dt>Appel de fonds</dt><dd>{francs(montantsFonds(e).appel)}</dd></div>
              </dl>
              <div className="table-wrapper rafas-tableau compact">
                <table className="data-table">
                  <thead><tr><th>Collège</th><th>Catégorie</th><th className="cs-nombre">Cotisation par famille</th><th className="cs-nombre">Familles</th><th className="cs-nombre">Cotisations</th><th className="cs-nombre">Plafond annuel</th><th>Barème</th></tr></thead>
                  <tbody>{e.colleges.map((x) => (
                    <tr key={x.code}>
                      <td>{x.libelle}</td><td>{x.categorie}</td><td className="cs-nombre">{francs(x.cotisation)}</td><td className="cs-nombre">{entier(x.familles)}</td>
                      <td className="cs-nombre">{francs(x.cotisation * x.familles)}</td><td className="cs-nombre">{x.plafond_famille ? francs(x.plafond_famille) : '-'}</td>
                      <td><button type="button" className="btn btn-link" style={{ padding: 0 }} onClick={() => setBareme(x)}><ListChecks size={14} style={{ verticalAlign: -2 }} /> {`${x.bareme.length} lignes`}</button></td>
                    </tr>
                  ))}</tbody>
                  {e.colleges.length > 1 && (
                    <tfoot><tr>
                      <td colSpan={3}>Total</td><td className="cs-nombre">{entier(e.colleges.reduce((s, x) => s + Number(x.familles || 0), 0))}</td>
                      <td className="cs-nombre">{francs(e.budget.Cotisations)}</td><td colSpan={2} />
                    </tr></tfoot>
                  )}
                </table>
              </div>
            </li>
          ))}
        </ol>
      </Carte>

      {exercice && <EditeurExercice exercice={exercice} convention={id} souscripteur={c.souscripteur} familiesReelles={familles} onFermer={() => setExercice(null)} onEnregistre={(r) => { setExercice(null); onModifie(r); }} />}
      <EditeurBareme college={bareme} lecture onFermer={() => setBareme(null)} onChange={() => {}} />
      <SuppressionConvention isOpen={suppression} id={id} onClose={() => setSuppression(false)} onSupprime={() => navigate('/user/rafas')} />
    </div>
  );
};

export default OngletConvention;
