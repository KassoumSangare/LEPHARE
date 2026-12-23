import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import {
  Ban, Banknote, Building2, Check, CircleAlert, Coins, HandCoins, LineChart, Loader2, Plus, Printer, ReceiptText, ShieldCheck, Trash2, TrendingUp, Undo2, UserMinus,
  UserPlus, Users, Wallet,
} from 'lucide-react';
import { rafasApi, settingsApi } from '../../../api/endpoints';
import { useToast } from '../../../context/ToastContext';
import { aLeDroit } from '../../../utils/droits';
import { confirmer, saisirTexte } from '../../../utils/dialogue';
import { messageErreurApi } from '../../../utils/financeUtils';
import { imprimerAppel, imprimerFacture, imprimerMouvement } from '../../../utils/impressionsRafas';
import Modal from '../../../components/common/Modal';
import { ChoixBanque } from '../../../components/cash/BanqueModal';
import { BoutonImagesCheque, envoyerImagesCheque, ImagesCheque, useComptesImagesCheque } from '../../../components/cash/ImagesCheque';
import { Cadre, ColonnesSignees, Courbes, Jauge } from '../sante/consommations/graphiques';
import {
  Badge, Carte, Champ, ChampMontant, Constats, Sommaire, Tableau, Tuile, dateFr, entier, francs, francsCourts, libelleRang, moisFr, pct, periode, seuilFonds,
  taux as tauxFr,
} from './rafasCommun';

/* Fonds du régime d'un exercice : budget (familles de la convention et effectif du gestionnaire), dépenses remboursées, appels de fonds et
   versements du souscripteur, solde et appel conseillé ; honoraires de gestion : honoraires du gestionnaire et commission de courtage
   (chiffre d'affaires du cabinet), prélevés sur le premier versement de chaque entité (demande du 2026-12-10). */

const MODES = [['VIREMENT', 'Virement'], ['CHEQUE', 'Chèque'], ['ESPECES', 'Espèces'], ['MOBILE', 'Mobile money'], ['COMPENSATION', 'Compensation']];
// Honoraires de gestion réglés sur la provision du souscripteur (sante/rafas.py MODE_PRELEVEMENT)
const PRELEVEMENT = ['PRELEVEMENT', 'Prélevé sur la provision'];
const libelleMode = (m) => ([...MODES, PRELEVEMENT].find((x) => x[0] === m) || [m, m || '-'])[1];
const aujourdhui = () => new Date().toISOString().slice(0, 10);
const joursEntre = (du, au) => Math.round((new Date(`${au}T00:00:00`) - new Date(`${du}T00:00:00`)) / 86400000) + 1;
const plusJours = (iso, n) => {
  if (!iso) return '';
  const x = new Date(`${iso}T00:00:00`);
  x.setDate(x.getDate() + n);
  return `${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, '0')}-${String(x.getDate()).padStart(2, '0')}`;
};
const jourSuivant = (iso) => plusJours(iso, 1);
// Délai de versement d'un appel de fonds rempli d'office (choix du 2026-12-18 : les courriers d'OREOLE n'en fixent pas), modifiable
const DELAI_VERSEMENT = 30;

/* Entités du groupe souscripteur (demande du 2026-12-07 : « les entités d'EXAT peuvent être séparées ») : le serveur les lit dans les libellés
   des collèges ; fonds.EntitesSeparables (migration 0248) et plusieurs entités : appels, versements et factures se rattachent à l'une d'elles. */
const plusieursEntites = (fonds) => Boolean(fonds.EntitesSeparables && (fonds.Entites || []).length > 1);
const MOIS = ['janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre', 'octobre', 'novembre', 'décembre'];
const moisSuivant = (iso) => { const [a, m] = String(iso).slice(0, 7).split('-').map(Number); return m === 12 ? `${a + 1}-01-01` : `${a}-${String(m + 1).padStart(2, '0')}-01`; };
// Sinistres que l'appel doit couvrir, comme le courrier d'OREOLE : du mois qui suit le dernier appel de l'entité au dernier mois connu du gestionnaire
const libelleSinistres = (debut, fin) => {
  if (!fin) return '';
  if (debut > String(fin).slice(0, 10)) return 'Sinistres à payer';
  const [a1, m1] = String(debut).slice(0, 7).split('-').map(Number);
  const [a2, m2] = String(fin).slice(0, 7).split('-').map(Number);
  if (a1 === a2 && m1 === m2) return `Sinistres de ${MOIS[m2 - 1]} ${a2}`;
  return `Sinistres de ${MOIS[m1 - 1]}${a1 === a2 ? '' : ` ${a1}`} à ${MOIS[m2 - 1]} ${a2}`;
};
const baseConnue = (x) => Boolean(x?.base && x.base.Depenses !== undefined);
// Seuil d'alerte en francs (règle du 2026-12-09 : 15 000 000 F, appel de 40 000 000 F) ; groupe : entités sous leur propre seuil
const texteSeuil = (fonds) => {
  const sous = (fonds.ParEntite || []).filter((e) => e.Alerte);
  if (sous.length) return `Sous le seuil d'alerte : ${sous.map((e) => `${e.Entite}, ${francs(e.Solde)} disponibles pour un seuil de ${francs(e.Seuil)}`).join(' ; ')}.`;
  return `${francs(fonds.Solde)} disponibles, sous le seuil d'alerte de ${seuilFonds(fonds)}${fonds.AppelSaisi ? '' : ` ; un appel de fonds est de ${francs(fonds.MontantAppel)}`}.`;
};
// Appel conseillé : montant fixé de l'exercice, ou seulement le manque quand le montant se saisit à chaque appel (2026-12-14 : CLUB SAINT MICHEL)
const texteAppel = (x) => (x.AppelSaisi ? `Appel de fonds à saisir : ${francs(x.AppelConseille)} au moins` : `Appel de fonds conseillé : ${francs(x.AppelConseille)}`);
// Migration 0249 appliquée : numéro de facture des appels, annulation avec motif, honoraires prélevés ou non sur la provision
const avecAnnulation = (fonds) => Boolean(fonds && fonds.ProchainesFactures);
const memeEntite = (a, b) => String(a || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toUpperCase().trim() === String(b || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toUpperCase().trim();
const rangLettre = (n) => (Number(n) === 1 ? '1er' : `${n}e`);
// Dépassement de l'exercice précédent d'une entité (report à nouveau), null sans dépassement
const reportEntite = (fonds, entite) => {
  const lignes = fonds.ReportANouveau?.ParEntite || [];
  const r = lignes.length === 1 && !plusieursEntites(fonds) ? lignes[0] : lignes.find((x) => memeEntite(x.Entite, entite));
  return r && r.Solde < 0 ? r : null;
};

// Appel de fonds d'UNE entreprise (consigne de l'utilisateur du 2026-12-18 : « l'appel de fonds est fait séparément pour les deux entreprises ») :
// dans la vue de tout le groupe, l'entreprise se choisit, d'office la première à qui un appel est conseillé
const FormulaireAppel = ({ fonds, ouvert, onFermer, onValider }) => {
  const [d, setD] = useState({});
  const [lignes, setLignes] = useState([]);
  const [choix, setChoix] = useState(0);
  const ex = fonds.Exercice;
  useEffect(() => {
    if (!ouvert) return;
    const jour = aujourdhui();
    setD({ date_appel: jour, objet: fonds.Appels.length ? 'Réapprovisionnement du fonds' : 'Provision initiale pour dépenses de santé',
      date_limite: plusJours(jour, DELAI_VERSEMENT), factures_stock: '', factures_stock_au: jour });
    // Vue d'ensemble d'un groupe : une ligne par entité, à son appel conseillé ; sinon l'entité affichée ou l'entité unique
    const sources = fonds.ParEntite || [{ Entite: fonds.Entite || (fonds.Entites || [])[0] || '', AppelConseille: fonds.AppelConseille, AppelSaisi: fonds.AppelSaisi, EnAttente: fonds.EnAttente, DernierMois: fonds.DernierMois }];
    const conseillee = sources.findIndex((e) => e.AppelConseille > 0);
    setChoix(conseillee >= 0 ? conseillee : 0);
    setLignes(sources.map((e) => {
      const siennes = fonds.Appels.filter((a) => !fonds.ParEntite || a.entite === e.Entite);
      const precedents = siennes.filter(baseConnue);
      const dernier = precedents.length ? precedents[precedents.length - 1].base.DernierMois : null;
      const report = reportEntite(fonds, e.Entite);
      return { entite: e.Entite, conseille: e.AppelConseille, saisi: Boolean(e.AppelSaisi), attente: e.EnAttente, montant: e.AppelSaisi ? '' : e.AppelConseille || '',
        actes: libelleSinistres(dernier ? moisSuivant(dernier) : ex.date_effet, e.DernierMois),
        numero_facture: fonds.ProchainesFactures?.[e.Entite] || '', reportMontant: report ? -report.Solde : 0, report: Boolean(report) && !siennes.length };
    }));
  }, [ouvert, fonds, ex.date_effet]);
  const changer = (i, champ, v) => setLignes((ls) => ls.map((l, j) => (j === i ? { ...l, [champ]: v } : l)));
  // Date limite et date d'évaluation des factures en stock suivent la date de l'appel tant qu'elles n'ont pas été changées
  const changerDate = (v) => setD((x) => ({ ...x, date_appel: v,
    date_limite: x.date_limite === plusJours(x.date_appel, DELAI_VERSEMENT) ? plusJours(v, DELAI_VERSEMENT) : x.date_limite,
    factures_stock_au: x.factures_stock_au === x.date_appel ? v : x.factures_stock_au }));
  const ligne = lignes[choix];
  const conseil = (l) => (l.conseille ? `${l.saisi ? 'Au moins' : 'Conseillé :'} ${francs(l.conseille)}` : l.attente ? `${francs(l.attente)} appelés restent à verser` : undefined);
  const groupe = lignes.length > 1;
  const factures = avecAnnulation(fonds);
  const pret = Boolean(ligne && Number(ligne.montant) > 0 && d.date_appel);
  const caseReport = (l, i) => (l.reportMontant > 0 ? (
    <label className="cs-filtre en-ligne">
      <input type="checkbox" checked={l.report} onChange={(e) => changer(i, 'report', e.target.checked)} />
      <span>{`Report à nouveau : ${francs(l.reportMontant)}`}</span>
    </label>
  ) : null);
  return (
    <Modal isOpen={ouvert} onClose={onFermer} title="Appel de fonds au souscripteur"
      subtitle="Provision mise à la disposition du cabinet pour faire face aux dépenses de santé">
      <div className="rafas-grille-2">
        {groupe && (
          <Champ libelle="Entreprise" requis large>
            <select className="form-control" value={choix} onChange={(e) => setChoix(Number(e.target.value))}>
              {lignes.map((l, i) => <option key={l.entite} value={i}>{l.entite}</option>)}
            </select>
          </Champ>
        )}
        <Champ libelle="Date de l'appel" requis><input type="date" className="form-control" value={d.date_appel || ''} onChange={(e) => changerDate(e.target.value)} /></Champ>
        <Champ libelle="À verser au plus tard"><input type="date" className="form-control" value={d.date_limite || ''} onChange={(e) => setD({ ...d, date_limite: e.target.value })} /></Champ>
        {ligne && (
          <>
            <Champ libelle="Montant (F)" requis aide={conseil(ligne)}><ChampMontant key={ligne.entite} valeur={ligne.montant} onChange={(v) => changer(choix, 'montant', v)} /></Champ>
            <Champ libelle="Sinistres à payer"><input className="form-control" maxLength={300} value={ligne.actes} onChange={(e) => changer(choix, 'actes', e.target.value)} /></Champ>
            {factures && <Champ libelle="N° de facture"><input className="form-control" value={ligne.numero_facture} readOnly /></Champ>}
          </>
        )}
        <Champ libelle="Objet"><input className="form-control" value={d.objet || ''} onChange={(e) => setD({ ...d, objet: e.target.value })} /></Champ>
        {ligne && caseReport(ligne, choix) && <div className="rafas-champ large">{caseReport(ligne, choix)}</div>}
        <Champ libelle="Factures en stock à solder (F)"><ChampMontant valeur={d.factures_stock} onChange={(v) => setD({ ...d, factures_stock: v })} /></Champ>
        {Number(d.factures_stock) > 0 && (
          <Champ libelle="Évaluées au"><input type="date" className="form-control" value={d.factures_stock_au || ''} onChange={(e) => setD({ ...d, factures_stock_au: e.target.value })} /></Champ>
        )}
      </div>
      <div className="rafas-pied-assistant">
        <button type="button" className="btn btn-secondary" onClick={onFermer}>Annuler</button>
        <button type="button" className="btn btn-primary rafas-bouton"
          disabled={!pret}
          onClick={() => onValider({ ...d, factures_stock_au: d.factures_stock ? d.factures_stock_au : '',
            lignes: [{ entite: ligne.entite, montant: ligne.montant, actes: ligne.actes, numero_facture: '',
              report: ligne.reportMontant > 0 && ligne.report }] })}>
          <Check size={15} /> {groupe && ligne ? `Émettre l'appel pour ${ligne.entite}` : "Émettre l'appel"}
        </button>
      </div>
    </Modal>
  );
};

// Entité d'un versement sans appel ou d'une facture : liste des entités du groupe, celle affichée par défaut
const ChoixEntite = ({ fonds, valeur, onChange, libelle = 'Entité' }) => (
  <Champ libelle={libelle} requis>
    <select className="form-control" value={valeur || ''} onChange={(e) => onChange(e.target.value)}>
      <option value="">Choisir l'entité</option>
      {fonds.Entites.map((e) => <option key={e} value={e}>{e}</option>)}
    </select>
  </Champ>
);

// Honoraires de gestion encore à prélever pour une entité : aucune facture du gestionnaire ni de commission sur l'exercice ; ses montants
// selon la convention (cotisations après incorporations et retraits) et ses versements déjà reçus
const fraisEntite = (fonds, entite) => {
  const x = (fonds.ParEntite && !fonds.Entite ? fonds.ParEntite.find((e) => memeEntite(e.Entite, entite)) : fonds) || null;
  if (!x) return null;
  const emis = (x.HonorairesEmis?.GESTIONNAIRE || 0) + (x.HonorairesEmis?.COURTIER || 0);
  const montant = (x.Budget?.Honoraires || 0) + (x.Budget?.Commission || 0);
  return emis || !montant ? null : { Honoraires: x.Budget.Honoraires, Commission: x.Budget.Commission, Total: montant, Versements: x.Versements || 0 };
};

// Banque choisie dans la liste du paramétrage (demande du 2026-12-18), pour les virements et les chèques ; le versement garde son nom
const AVEC_BANQUE = ['VIREMENT', 'CHEQUE'];
const nomBanque = (b) => String(b?.libelle || '').trim();

const FormulaireVersement = ({ fonds, appel, ouvert, onFermer, onValider }) => {
  const [d, setD] = useState({});
  const [banques, setBanques] = useState(null);
  const [images, setImages] = useState([]);
  useEffect(() => {
    if (ouvert) setD({ date_versement: aujourdhui(), montant: appel ? appel.reste : '', mode: null, reference: '', idbanque: null, idappel: appel?.idappel || '', entite: fonds.Entite || '', prelever: null });
    if (ouvert) setImages([]);
  }, [ouvert, appel, fonds.Entite]);
  useEffect(() => {
    if (!ouvert || banques) return;
    settingsApi.getBanques().then((l) => setBanques(Array.isArray(l) ? l : [])).catch(() => setBanques([]));
  }, [ouvert, banques]);
  const ouverts = fonds.Appels.filter((x) => x.reste > 0);
  const choixEntite = plusieursEntites(fonds) && !d.idappel;
  const appelChoisi = ouverts.find((o) => String(o.idappel) === String(d.idappel));
  const entite = appelChoisi ? appelChoisi.entite : (d.entite || fonds.Entite || (fonds.Entites || [])[0] || '');
  // Mode et banque repris du dernier versement de la même entreprise tant qu'ils ne sont pas changés (noms comparés sans accents ni casse)
  const entiteConnue = !plusieursEntites(fonds) || Boolean(appelChoisi || d.entite || fonds.Entite);
  const precedent = entiteConnue ? [...(fonds.ListeVersements || [])].reverse().find((v) => !v.annule && (!plusieursEntites(fonds) || memeEntite(v.entite, entite))) : null;
  const mode = d.mode ?? (precedent && MODES.some(([m]) => m === precedent.mode) ? precedent.mode : 'VIREMENT');
  const avecBanque = AVEC_BANQUE.includes(mode);
  const banqueReprise = precedent?.banque ? (banques || []).find((b) => memeEntite(nomBanque(b), precedent.banque)) : null;
  const idbanque = d.idbanque ?? (banqueReprise ? String(banqueReprise.idbanque) : '');
  const frais = plusieursEntites(fonds) && !entite ? null : fraisEntite(fonds, entite);
  // Premier versement de l'entité : prélèvement coché d'office ; une entité déjà approvisionnée sans honoraires facturés (réglés à part) : décoché
  const prelever = Boolean(frais) && (d.prelever ?? frais.Versements === 0);
  return (
    <Modal isOpen={ouvert} onClose={onFermer} title="Versement du souscripteur" subtitle="Somme reçue pour alimenter le fonds du régime">
      <div className="rafas-grille-2">
        <Champ libelle="Appel de fonds réglé">
          <select className="form-control" value={d.idappel || ''} onChange={(e) => { const x = ouverts.find((o) => String(o.idappel) === e.target.value); setD({ ...d, idappel: e.target.value, montant: x ? x.reste : d.montant }); }}>
            <option value="">Sans appel de fonds</option>
            {ouverts.map((x) => <option key={x.idappel} value={x.idappel}>{`${x.numero_facture || x.numero}${plusieursEntites(fonds) && x.entite ? ` - ${x.entite}` : ''} - reste ${francs(x.reste)}`}</option>)}
          </select>
        </Champ>
        {choixEntite && <ChoixEntite fonds={fonds} valeur={d.entite} onChange={(v) => setD({ ...d, entite: v })} />}
        <Champ libelle="Date du versement" requis><input type="date" className="form-control" value={d.date_versement || ''} onChange={(e) => setD({ ...d, date_versement: e.target.value })} /></Champ>
        <Champ libelle="Montant (F)" requis><ChampMontant valeur={d.montant} onChange={(v) => setD({ ...d, montant: v })} /></Champ>
        <Champ libelle="Mode"><select className="form-control" value={mode} onChange={(e) => setD({ ...d, mode: e.target.value })}>{MODES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></Champ>
        <Champ libelle="Référence"><input className="form-control" value={d.reference || ''} onChange={(e) => setD({ ...d, reference: e.target.value })} placeholder="N° de virement ou de chèque" /></Champ>
        {avecBanque && (
          <Champ libelle="Banque">
            <ChoixBanque banques={banques || []} value={idbanque} libelleVide={banques ? 'Choisir' : 'Chargement…'}
              onChange={(v) => setD({ ...d, idbanque: String(v) })} onBanqueCreee={(b) => setBanques((l) => [...(l || []), b])} />
          </Champ>
        )}
        {mode === 'CHEQUE' && <div style={{ gridColumn: '1 / -1' }}><ImagesCheque origine="rafas" enAttente={images} setEnAttente={setImages} /></div>}
        {frais && (
          <label className="rafas-importer-aussi" style={{ gridColumn: '1 / -1' }}>
            <input type="checkbox" checked={prelever} onChange={(e) => setD({ ...d, prelever: e.target.checked })} />
            <span>
              <strong>{`Prélever les honoraires de gestion sur ce versement : ${francs(frais.Total)}`}</strong>
              <span>{`Honoraires du gestionnaire ${francs(frais.Honoraires)} et commission de courtage ${francs(frais.Commission)}${plusieursEntites(fonds) ? `, ${entite}` : ''}.`}</span>
            </span>
          </label>
        )}
      </div>
      <div className="rafas-pied-assistant">
        <button type="button" className="btn btn-secondary" onClick={onFermer}>Annuler</button>
        <button type="button" className="btn btn-primary rafas-bouton" disabled={!d.montant || !d.date_versement || (choixEntite && !d.entite)}
          onClick={() => onValider({ date_versement: d.date_versement, montant: d.montant, mode, reference: d.reference,
            banque: avecBanque ? nomBanque((banques || []).find((b) => String(b.idbanque) === idbanque)) : '',
            idappel: d.idappel || null, entite: d.idappel ? '' : d.entite, prelever_frais: prelever }, mode === 'CHEQUE' ? images : [])}><Check size={15} /> Enregistrer</button>
      </div>
    </Modal>
  );
};

/* Facture d'honoraires ou de commission ; regularisation : écart de la régularisation de fin d'exercice (familles couvertes), montant et base
   repris de l'écart, entité imposée */
const FormulaireFacture = ({ fonds, beneficiaire, regularisation, ouvert, onFermer, onValider }) => {
  const [d, setD] = useState({});
  const ex = fonds.Exercice;
  const taux = Number(beneficiaire === 'COURTIER' ? ex.taux_commission : ex.taux_honoraires);
  const regul = regularisation || null;
  // Honoraires du gestionnaire prélevés sur la provision par défaut (règle d'origine du module) ; commission du cabinet facturée à part,
  // comme la facture normalisée EXAT 2026 (honoraires et commission réglés par le souscripteur, hors de la provision des sinistres)
  useEffect(() => {
    if (ouvert) setD({ periode_du: ex.date_effet, periode_au: ex.date_echeance, source: fonds.BudgetReel ? 'effectif' : 'convention', date_emission: aujourdhui(), numero: '', montant: null,
      entite: regul?.Entite || fonds.Entite || '', sur_fonds: beneficiaire !== 'COURTIER' });
  }, [ouvert, ex, fonds.BudgetReel, fonds.Entite, beneficiaire, regul]);
  // Groupe à plusieurs entités, vue d'ensemble : la facture porte sur l'entité choisie, base = ses cotisations
  const choixEntite = plusieursEntites(fonds) && !fonds.Entite && !regul;
  const budgets = (choixEntite && (fonds.ParEntite || []).find((e) => e.Entite === d.entite)) || fonds;
  const cotisations = (d.source === 'effectif' ? budgets.BudgetReel : budgets.Budget)?.Cotisations || 0;
  const base = regul ? Math.round((regul.Ecart * 100) / (taux || 1)) : d.periode_du && d.periode_au ? Math.round((cotisations * joursEntre(d.periode_du, d.periode_au)) / fonds.JoursExercice) : 0;
  const calcule = regul ? regul.Ecart : Math.round((base * taux) / 100);
  const montant = d.montant === null || d.montant === undefined || d.montant === '' ? calcule : d.montant;
  return (
    <Modal isOpen={ouvert} onClose={onFermer} title={`${regul ? 'Régularisation : ' : ''}${beneficiaire === 'COURTIER' ? 'facture de commission de courtage' : 'honoraires du gestionnaire'}`.replace(/^./, (x) => x.toUpperCase())}
      subtitle={beneficiaire === 'COURTIER' ? `${tauxFr(taux)} des cotisations : chiffre d'affaires du cabinet, compté au tableau de bord à la date d'émission` : `${tauxFr(taux)} des cotisations`}>
      <div className="rafas-grille-2">
        {choixEntite && <ChoixEntite fonds={fonds} valeur={d.entite} onChange={(v) => setD({ ...d, entite: v, montant: null })} />}
        <Champ libelle="Période du" requis><input type="date" className="form-control" value={d.periode_du || ''} onChange={(e) => setD({ ...d, periode_du: e.target.value, montant: null })} /></Champ>
        <Champ libelle="au" requis><input type="date" className="form-control" value={d.periode_au || ''} onChange={(e) => setD({ ...d, periode_au: e.target.value, montant: null })} /></Champ>
        {regul ? (
          <Champ libelle="Familles couvertes"><input className="form-control" value={`${regul.Entite ? `${regul.Entite} : ` : ''}${entier(regul.Familles)} (effectif du ${dateFr(regul.Situation)})`} readOnly /></Champ>
        ) : (
          <Champ libelle="Familles retenues" aide="La convention calcule les honoraires sur l'ensemble des familles bénéficiant des prestations.">
            <select className="form-control" value={d.source} onChange={(e) => setD({ ...d, source: e.target.value, montant: null })}>
              <option value="convention">{`Familles de la convention${budgets === fonds && fonds.BudgetInitial && fonds.BudgetInitial.Cotisations !== fonds.Budget.Cotisations ? ', après incorporations et retraits' : ''} : ${francs(budgets.Budget.Cotisations)} de cotisations`}</option>
              {budgets.BudgetReel && <option value="effectif">{`Familles de l'effectif du gestionnaire : ${francs(budgets.BudgetReel.Cotisations)}`}</option>}
            </select>
          </Champ>
        )}
        <Champ libelle="Date d'émission" requis><input type="date" className="form-control" value={d.date_emission || ''} onChange={(e) => setD({ ...d, date_emission: e.target.value })} /></Champ>
        <Champ libelle={regul ? 'Base : écart de cotisations' : 'Base : cotisations de la période'} aide={regul ? undefined : `${entier(d.periode_du && d.periode_au ? joursEntre(d.periode_du, d.periode_au) : 0)} jours sur ${entier(fonds.JoursExercice)}`}>
          <input className="form-control rafas-nombre" value={francs(base)} readOnly />
        </Champ>
        <Champ libelle="Montant (F)" aide={`Calculé : ${francs(calcule)} ; modifiable`}>
          <ChampMontant valeur={montant} onChange={(v) => setD({ ...d, montant: v })} />
        </Champ>
        {beneficiaire === 'GESTIONNAIRE' && <Champ libelle="N° de la facture du gestionnaire" aide="Vide : numéro attribué par LE PHARE."><input className="form-control" value={d.numero || ''} onChange={(e) => setD({ ...d, numero: e.target.value })} /></Champ>}
        {avecAnnulation(fonds) && (
          <Champ libelle="Règlement">
            <select className="form-control" value={d.sur_fonds ? 'fonds' : 'part'} onChange={(e) => setD({ ...d, sur_fonds: e.target.value === 'fonds' })}>
              <option value="part">Facturé à part au souscripteur</option>
              <option value="fonds">Prélevé sur la provision</option>
            </select>
          </Champ>
        )}
      </div>
      <div className="rafas-pied-assistant">
        <button type="button" className="btn btn-secondary" onClick={onFermer}>Annuler</button>
        <button type="button" className="btn btn-primary rafas-bouton" disabled={!d.periode_du || !d.periode_au || (choixEntite && !d.entite)}
          onClick={() => onValider({ beneficiaire, periode_du: d.periode_du, periode_au: d.periode_au, base, taux, montant, date_emission: d.date_emission, numero: d.numero, entite: d.entite,
            sur_fonds: d.sur_fonds, observations: regul ? `Régularisation sur ${entier(regul.Familles)} familles couvertes (effectif du ${dateFr(regul.Situation)})` : '' })}>
          <Check size={15} /> Enregistrer
        </button>
      </div>
    </Modal>
  );
};

const FormulaireReglement = ({ facture, onFermer, onValider }) => {
  const [d, setD] = useState({});
  const modes = facture?.sur_fonds ? [PRELEVEMENT, ...MODES] : MODES;
  useEffect(() => { if (facture) setD({ date_paiement: aujourdhui(), mode: facture.sur_fonds ? PRELEVEMENT[0] : 'VIREMENT', reference: '' }); }, [facture]);
  return (
    <Modal isOpen={Boolean(facture)} onClose={onFermer} title={`Règlement de ${facture?.numero || ''}`} subtitle={facture ? francs(facture.montant) : ''}>
      <div className="rafas-grille-2">
        <Champ libelle="Date du règlement" requis><input type="date" className="form-control" value={d.date_paiement || ''} onChange={(e) => setD({ ...d, date_paiement: e.target.value })} /></Champ>
        <Champ libelle="Mode"><select className="form-control" value={d.mode} onChange={(e) => setD({ ...d, mode: e.target.value })}>{modes.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></Champ>
        <Champ libelle="Référence" large><input className="form-control" value={d.reference || ''} onChange={(e) => setD({ ...d, reference: e.target.value })} /></Champ>
      </div>
      <div className="rafas-pied-assistant">
        <button type="button" className="btn btn-secondary" onClick={onFermer}>Annuler</button>
        <button type="button" className="btn btn-primary rafas-bouton" disabled={!d.date_paiement} onClick={() => onValider(d)}><Check size={15} /> Enregistrer le règlement</button>
      </div>
    </Modal>
  );
};

// Incorporation ou retrait de familles dans un collège de l'exercice (demande du 2026-11-20). Les familles se choisissent dans la liste du
// collège : pour un retrait, ses familles ; pour une incorporation, celles entrées dans l'effectif du gestionnaire depuis le début de
// l'exercice, plus les familles pas encore dans l'effectif, ajoutées une à une. Cotisation annuelle entière par défaut (tarif forfaitaire),
// au prorata des jours restants si la case est cochée.
const cleFamille = (f) => (f.Matricule ? `M${f.Matricule}` : `N${String(f.Nom || '').trim().toUpperCase()}`);

const ChoixFamilles = ({ titre, liste, choisies, onBasculer, raison, origine, avecEntree }) => {
  const [texte, setTexte] = useState('');
  const visibles = liste.filter((f) => !texte.trim() || `${f.Nom} ${f.Matricule}`.toLowerCase().includes(texte.trim().toLowerCase()));
  return (
    <div className="rafas-champ large">
      <span className="form-label">{`${titre} : ${entier(choisies.size)} cochée${choisies.size > 1 ? 's' : ''} sur ${entier(liste.filter((f) => !raison(f)).length)}`}</span>
      <input className="form-control" value={texte} onChange={(e) => setTexte(e.target.value)} placeholder="Rechercher un adhérent ou un matricule" aria-label="Rechercher une famille" />
      <div className="table-wrapper" style={{ maxHeight: 240, overflow: 'auto', marginTop: '0.4rem' }}>
        <table className="data-table" style={{ fontSize: '0.82rem' }}>
          <thead><tr><th aria-label="Choisir" /><th>Adhérent</th><th>Matricule</th><th className="rafas-nombre">Personnes</th>{avecEntree && <th>Entrée</th>}<th>Origine</th></tr></thead>
          <tbody>
            {visibles.map((f) => {
              const cle = cleFamille(f);
              const bloque = raison(f);
              return (
                <tr key={cle} style={bloque ? { opacity: 0.55 } : choisies.has(cle) ? { background: 'var(--primary-glow)' } : undefined}>
                  <td><input type="checkbox" checked={choisies.has(cle)} disabled={Boolean(bloque)} onChange={() => onBasculer(f)} aria-label={`Choisir la famille ${f.Nom}`} /></td>
                  <td>{f.Nom}</td>
                  <td>{f.Matricule || '-'}</td>
                  <td className="rafas-nombre">{f.Personnes ? entier(f.Personnes) : '-'}</td>
                  {avecEntree && <td>{f.Entree ? dateFr(f.Entree) : '-'}</td>}
                  <td>{bloque || origine(f)}</td>
                </tr>
              );
            })}
            {!visibles.length && <tr><td colSpan={avecEntree ? 6 : 5} className="cs-muet">{liste.length ? 'Aucune famille ne correspond.' : 'Aucune famille.'}</td></tr>}
          </tbody>
        </table>
      </div>
    </div>
  );
};

// Familles ajoutées une à une (pas encore dans l'effectif du gestionnaire) : adhérent, matricule, personnes
const AjoutFamilles = ({ titre, ajoutees, onChange }) => {
  const [f, setF] = useState({ Nom: '', Matricule: '', Personnes: '1' });
  const ajouter = () => {
    const nom = f.Nom.trim().toUpperCase();
    if (!nom) return;
    onChange([...ajoutees, { Nom: nom, Matricule: f.Matricule.trim(), Personnes: Number(f.Personnes) > 0 ? Number(f.Personnes) : null }]);
    setF({ Nom: '', Matricule: '', Personnes: '1' });
  };
  return (
    <div className="rafas-champ large">
      <span className="form-label">{titre}</span>
      <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 2fr) minmax(0, 1fr) 90px auto', gap: '0.4rem', alignItems: 'center' }}>
        <input className="form-control" value={f.Nom} onChange={(e) => setF({ ...f, Nom: e.target.value })} placeholder="Nom et prénoms de l'adhérent" aria-label="Nom de l'adhérent"
          onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); ajouter(); } }} />
        <input className="form-control" value={f.Matricule} onChange={(e) => setF({ ...f, Matricule: e.target.value })} placeholder="Matricule" aria-label="Matricule de l'adhérent" />
        <input type="number" min="1" max="30" className="form-control rafas-nombre" value={f.Personnes} onChange={(e) => setF({ ...f, Personnes: e.target.value })} aria-label="Nombre de personnes" title="Personnes de la famille" />
        <button type="button" className="btn btn-secondary rafas-bouton" disabled={!f.Nom.trim()} onClick={ajouter}><Plus size={15} /> Ajouter</button>
      </div>
      {ajoutees.length > 0 && (
        <ul style={{ listStyle: 'none', padding: 0, margin: '0.4rem 0 0', display: 'flex', flexWrap: 'wrap', gap: '0.35rem' }}>
          {ajoutees.map((a, i) => (
            <li key={`${a.Nom}-${i}`} className="cs-etat ton-neutre">
              {`${a.Nom}${a.Matricule ? `, ${a.Matricule}` : ''}${a.Personnes ? `, ${a.Personnes} pers.` : ''}`}
              <button type="button" className="rafas-icone-bouton" style={{ marginLeft: 4, width: 20, height: 20 }} title="Retirer de la liste" aria-label={`Retirer ${a.Nom} de la liste`}
                onClick={() => onChange(ajoutees.filter((_x, j) => j !== i))}><Trash2 size={12} /></button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
};

const FormulaireMouvement = ({ fonds, nature, ouvert, onFermer, onValider }) => {
  const ex = fonds.Exercice;
  const [d, setD] = useState({});
  const [liste, setListe] = useState(null);
  const [choisies, setChoisies] = useState(new Map());
  const [ajoutees, setAjoutees] = useState([]);
  const incorporation = nature === 'INCORPORATION';
  // Une incorporation se fait en cours de contrat : au plus tôt le lendemain du premier jour de l'exercice
  const debut = incorporation ? jourSuivant(ex.date_effet) : ex.date_effet;
  useEffect(() => {
    if (!ouvert) return;
    const jour = aujourdhui();
    setD({ code_college: fonds.Colleges[0]?.Code || '', date_effet: jour < debut ? debut : jour > ex.date_echeance ? ex.date_echeance : jour,
      familles: '', prorata: false, motif: '' });
  }, [ouvert, fonds, ex, debut]);
  // Familles du collège choisi (effectif du gestionnaire et avenants) ; situation : date de l'effectif importé, null sans effectif
  const [situation, setSituation] = useState(null);
  useEffect(() => {
    setChoisies(new Map());
    setAjoutees([]);
    setListe(null);
    setSituation(null);
    if (!ouvert || !d.code_college) return undefined;
    let annule = false;
    rafasApi.famillesCollege(ex.idexercice, d.code_college)
      .then((r) => { if (!annule) { setListe(r.Familles || []); setSituation(r.Situation || null); } })
      .catch(() => { if (!annule) setListe([]); });
    return () => { annule = true; };
  }, [ouvert, d.code_college, ex.idexercice]);
  const basculer = (f) => setChoisies((m) => { const n = new Map(m); const cle = cleFamille(f); if (n.has(cle)) n.delete(cle); else n.set(cle, f); return n; });

  // Incorporation : familles entrées dans l'effectif depuis le début de l'exercice ; retrait : toutes les familles du collège, sorties en tête
  const proposees = (liste || []).filter((f) => f.Source === 'EFFECTIF' && f.Nouvelle && !f.Retiree)
    .sort((a, b) => Boolean(a.Sortie) - Boolean(b.Sortie) || String(a.Nom).localeCompare(String(b.Nom), 'fr'));
  const avecEffectif = Boolean(situation);
  const choix = [...choisies.values()].map((f) => ({ Nom: f.Nom, Matricule: f.Matricule, Personnes: f.Personnes || null }));
  const adherents = [...choix, ...ajoutees];
  // Retrait sans effectif importé : les familles de la convention ne sont pas nommées, leur nombre peut se saisir seul
  const nombreLibre = !incorporation && liste !== null && !avecEffectif;
  const familles = adherents.length || (nombreLibre ? Number(d.familles) || 0 : 0);
  const college = fonds.Colleges.find((c) => c.Code === d.code_college);
  const fraction = d.prorata && d.date_effet ? Math.max(0, Math.min(1, joursEntre(d.date_effet, ex.date_echeance) / fonds.JoursExercice)) : 1;
  const montant = college ? Math.round(college.Cotisation * familles * fraction) : 0;
  const maximum = college?.FamillesApresMouvements ?? 0;
  const trop = !incorporation && familles > maximum;
  const raisonIncorporation = (f) => (f.Incorporee ? `Déjà incorporée, ${f.Incorporee}` : '');
  const raisonRetrait = (f) => (f.Retiree ? `Déjà retirée, ${f.Retiree}` : '');
  const sortie = (f) => (f.Sortie ? `Sortie ${f.Sortie > aujourdhui() ? 'prévue ' : ''}le ${dateFr(f.Sortie)}` : '');
  return (
    <Modal isOpen={ouvert} onClose={onFermer} size="large" title={incorporation ? 'Incorporer des familles' : 'Retirer des familles'}
      subtitle={`Exercice du ${dateFr(ex.date_effet)} au ${dateFr(ex.date_echeance)}`}>
      <div className="rafas-grille-2">
        <Champ libelle="Collège" requis>
          <select className="form-control" value={d.code_college || ''} onChange={(e) => setD({ ...d, code_college: e.target.value })}>
            {fonds.Colleges.map((c) => <option key={c.Code} value={c.Code}>{`${c.Libelle} - ${francs(c.Cotisation)} par famille, ${entier(c.FamillesApresMouvements)} familles`}</option>)}
          </select>
        </Champ>
        <Champ libelle="Date d'effet" requis>
          <input type="date" className="form-control" min={debut} max={ex.date_echeance} value={d.date_effet || ''} onChange={(e) => setD({ ...d, date_effet: e.target.value })} />
        </Champ>
        <Champ libelle="Nombre de familles" requis aide={trop ? `Le collège compte ${entier(maximum)} familles.` : undefined}>
          <input type="number" min="1" className="form-control rafas-nombre" disabled={!nombreLibre || adherents.length > 0}
            value={familles || d.familles || ''} onChange={(e) => setD({ ...d, familles: e.target.value })} />
        </Champ>
        <Champ libelle={incorporation ? 'Cotisations ajoutées' : 'Cotisations retirées'}>
          <input className="form-control rafas-nombre" value={francs(montant)} readOnly />
        </Champ>
        {liste === null && <p className="cs-muet rafas-champ large"><Loader2 size={14} className="spin" /> Familles du collège…</p>}
        {liste !== null && incorporation && (
          <>
            {avecEffectif && (
              <ChoixFamilles titre={`Familles entrées en cours de contrat, après le ${dateFr(ex.date_effet)}`} liste={proposees} choisies={choisies}
                onBasculer={basculer} raison={raisonIncorporation} origine={(f) => sortie(f) || 'Effectif du gestionnaire'} avecEntree />
            )}
            <AjoutFamilles titre={avecEffectif ? "Famille pas encore dans l'effectif du gestionnaire" : 'Familles à incorporer'} ajoutees={ajoutees} onChange={setAjoutees} />
          </>
        )}
        {!incorporation && liste !== null && liste.length > 0 && (
          <ChoixFamilles titre={avecEffectif ? 'Familles à retirer' : 'Familles incorporées par avenant'} liste={liste} choisies={choisies} onBasculer={basculer}
            raison={raisonRetrait} origine={(f) => sortie(f) || (f.Source === 'INCORPORATION' ? `Incorporée, ${f.Avenant}` : 'Effectif du gestionnaire')} />
        )}
        {nombreLibre && (
          <AjoutFamilles titre={liste.length ? 'Autres familles à retirer, ou leur nombre' : 'Familles à retirer, ou leur nombre'} ajoutees={ajoutees} onChange={setAjoutees} />
        )}
        <Champ libelle="Motif" large>
          <input className="form-control" maxLength={500} value={d.motif || ''} onChange={(e) => setD({ ...d, motif: e.target.value })}
            placeholder={incorporation ? 'Embauches, mutations…' : 'Départs, démissions…'} />
        </Champ>
      </div>
      <label className="cs-filtre en-ligne" style={{ marginTop: '0.6rem' }}>
        <input type="checkbox" checked={Boolean(d.prorata)} onChange={(e) => setD({ ...d, prorata: e.target.checked })} />
        <span>{`Au prorata des jours restants de l'exercice${d.prorata && d.date_effet ? ` : ${entier(joursEntre(d.date_effet, ex.date_echeance))} jours sur ${entier(fonds.JoursExercice)}` : ''}`}</span>
      </label>
      <div className="rafas-pied-assistant">
        <button type="button" className="btn btn-secondary" onClick={onFermer}>Annuler</button>
        <button type="button" className="btn btn-primary rafas-bouton" disabled={!college || !familles || !d.date_effet || d.date_effet < debut || d.date_effet > ex.date_echeance || trop}
          onClick={() => onValider({ nature, code_college: d.code_college, date_effet: d.date_effet, familles, adherents, prorata: Boolean(d.prorata), motif: d.motif })}>
          <Check size={15} /> {`${incorporation ? 'Incorporer' : 'Retirer'}${familles > 1 ? ` ${entier(familles)} familles` : familles === 1 ? ' la famille' : ''}`}
        </button>
      </div>
    </Modal>
  );
};

const OngletFonds = ({ id, convention, onModifie }) => {
  const { success, warning, error: toastError } = useToast();
  const [exercice, setExercice] = useState(convention.ExerciceCourant ? String(convention.ExerciceCourant) : '');
  const [entite, setEntite] = useState('');
  // Période affichée dans l'exercice (premier et dernier mois) : historique, graphiques, appels et versements ; vide : tout l'exercice
  const [du, setDu] = useState('');
  const [au, setAu] = useState('');
  const [fonds, setFonds] = useState(null);
  const [reel, setReel] = useState(true);
  const [fenetre, setFenetre] = useState(null);
  const [envoi, setEnvoi] = useState(false);
  const peut = aLeDroit('rafas.manage');
  const [params, setParams] = useSearchParams();
  const demande = params.get('mouvement');
  const charger = useCallback(() => rafasApi.fonds(id, exercice, entite).then(setFonds).catch((err) => toastError(messageErreurApi(err))), [id, exercice, entite, toastError]);
  useEffect(() => { charger(); }, [charger]);
  useEffect(() => {
    if (!fonds || !['INCORPORATION', 'RETRAIT'].includes(demande)) return;
    if (peut && fonds.Colleges.length) setFenetre({ type: 'mouvement', nature: demande });
    setParams((p) => { const n = new URLSearchParams(p); n.delete('mouvement'); return n; }, { replace: true });
    document.getElementById('fonds-mouvements')?.scrollIntoView({ block: 'start' });
  }, [fonds, demande, peut, setParams]);

  const action = async (fonction, message) => {
    setEnvoi(true);
    try {
      const r = await fonction();
      // Le serveur renvoie le fonds de tout l'exercice : une entité affichée se recharge seule
      if (entite) await charger();
      else setFonds((f) => ({ ...f, ...r }));
      setFenetre(null);
      if (message) success(message);
      // Dépassement de la provision causé par l'opération : signalé, la convention ne l'interdit pas
      if (r?.Avertissement) warning(r.Avertissement);
      onModifie?.();
      return r;
    } catch (err) {
      toastError(messageErreurApi(err));
      return null;
    } finally {
      setEnvoi(false);
    }
  };
  const supprimer = async (texte, fonction, message) => {
    if (await confirmer({ titre: 'Confirmer la suppression', message: texte, confirmer: 'Supprimer', ton: 'danger' })) action(fonction, message);
  };
  // Appel ou versement annulé avec motif (migration 0249) : il reste dans l'historique, hors des calculs du fonds
  const annuler = async (titre, texte, fonction, message) => {
    const motif = await saisirTexte({ titre, message: `${texte} Indiquez le motif.`, minimum: 5, maximum: 500, confirmer: 'Annuler', ton: 'danger' });
    if (motif) action(() => fonction(motif), message);
  };

  const dans = useCallback((iso) => {
    const m = String(iso || '').slice(0, 7);
    return (!du || m >= du.slice(0, 7)) && (!au || m <= au.slice(0, 7));
  }, [du, au]);
  const serie = useMemo(() => (fonds ? fonds.Mensuel.filter((m) => dans(m.Mois)) : []), [fonds, dans]);
  const mois = useMemo(() => (fonds?.Historique || []).filter((m) => dans(m.Mois)), [fonds, dans]);
  // Historique de la demande de fonds : mois connus (jusqu'au mois en cours ou au dernier mouvement)
  const historique = useMemo(() => mois.filter((m) => m.Appele !== null), [mois]);
  const idsChequesVerses = useMemo(() => (fonds?.ListeVersements || []).filter((v) => v.mode === 'CHEQUE').map((v) => v.idversement), [fonds?.ListeVersements]);
  const [comptesImages, rechargerComptesImages] = useComptesImagesCheque('rafas', idsChequesVerses);
  if (!fonds) return <div className="rafas-chargement"><Loader2 size={22} className="spin" /> Situation du fonds…</div>;
  const ex = fonds.Exercice;
  const budget = reel && fonds.BudgetReel ? fonds.BudgetReel : fonds.Budget;
  const taux = reel && fonds.BudgetReel ? fonds.TauxEnveloppeReel : fonds.TauxEnveloppe;
  const conv = convention.Convention;
  const exerciceComplet = convention.Exercices.find((e) => e.idexercice === ex.idexercice);
  const factures = (b) => fonds.Honoraires.filter((h) => h.beneficiaire === b);
  const actifs = (fonds.Mouvements || []).filter((m) => !m.Annule);
  const ajustement = (code) => actifs.filter((m) => m.CodeCollege === code).reduce((s, m) => s + Number(m.Montant), 0);
  const annulerMouvement = async (m) => {
    const motif = await saisirTexte({
      titre: `Annuler ${m.Numero}`, message: `${m.Libelle} de ${entier(m.Familles)} famille${m.Familles > 1 ? 's' : ''} : les cotisations de l'exercice seront rétablies. Indiquez le motif.`,
      minimum: 5, maximum: 500, confirmer: 'Annuler le mouvement', ton: 'danger',
    });
    if (motif) action(() => rafasApi.annulerMouvement(m.IdMouvement, motif), `${m.Numero} annulé.`);
  };
  const groupe = plusieursEntites(fonds);
  const vueEnsemble = groupe && !fonds.Entite;
  // Entité d'une ligne ; enregistrée avant la séparation des entités : à choisir (un versement rattaché à un appel suit l'appel)
  const celluleEntite = (nature, ident, valeur, modifiable) => {
    if (valeur) return valeur;
    if (!peut || !modifiable) return <span className="cs-muet">-</span>;
    return (
      <select className="form-control" style={{ minWidth: 150 }} value="" aria-label="Choisir l'entité"
        onChange={(e) => { if (e.target.value) action(() => rafasApi.affecterEntite(nature, ident, e.target.value), 'Entité enregistrée.'); }}>
        <option value="">À choisir</option>
        {fonds.Entites.map((e) => <option key={e} value={e}>{e}</option>)}
      </select>
    );
  };
  // Lettre d'appel : celle de l'entreprise de l'appel (un appel, une lettre par entreprise) ; une entité affichée relit l'exercice entier
  const imprimerLettre = async (x) => {
    if (!fonds.Entite) { imprimerAppel(conv, fonds, x); return; }
    try {
      const tout = await rafasApi.fonds(id, ex.idexercice);
      imprimerAppel(conv, tout, tout.Appels.find((a) => a.idappel === x.idappel) || x);
    } catch (err) {
      toastError(messageErreurApi(err));
    }
  };
  const nbMois = fonds.Mensuel.length || 1;
  const tauxEntite = (e) => (reel && e.BudgetReel ? e.TauxEnveloppeReel : e.TauxEnveloppe);
  const colonnesEntites = [
    { cle: 'Entite', libelle: 'Entité', rendu: (e) => (
      <span className="rafas-facture"><strong>{e.Entite}</strong><span>{`${entier(reel && e.BudgetReel && e.FamillesReelles !== null ? e.FamillesReelles : e.FamillesApresMouvements)} familles`}</span></span>
    ) },
    { cle: 'Cotisations', libelle: 'Cotisations', nombre: true, rendu: (e) => francs((reel && e.BudgetReel ? e.BudgetReel : e.Budget).Cotisations) },
    { cle: 'Depenses', libelle: 'Consommation', rendu: (e) => {
      const t = tauxEntite(e);
      const attendu = e.MoisAvecDonnees / nbMois;
      return (
        <div style={{ minWidth: 170 }}>
          <span className="rafas-facture"><strong>{francs(e.Depenses)}</strong>
            <span>{`${pct(t, 0)} de l'enveloppe${e.DernierMois ? `, jusqu'à fin ${moisFr(e.DernierMois).toLowerCase()}` : ''}`}</span></span>
          <Jauge fine taux={t} repere={e.MoisAvecDonnees ? attendu : null} ton={t > 1 ? 'critique' : e.MoisAvecDonnees && t > attendu ? 'attention' : 'normal'}
            libelle={`Consommation de l'enveloppe, ${e.Entite}`} />
        </div>
      );
    } },
    { cle: 'Appele', libelle: 'Appelé', nombre: true, rendu: (e) => francs(e.Appele) },
    { cle: 'Versements', libelle: 'Versé', nombre: true, rendu: (e) => (
      <span className="rafas-facture droite">{francs(e.Versements)}{e.Ecarts?.AppeleNonVerse > 0 && <span>{`${francsCourts(e.Ecarts.AppeleNonVerse)} à encaisser`}</span>}</span>
    ) },
    { cle: 'Solde', libelle: 'Provision disponible', nombre: true, rendu: (e) => <strong className={e.Solde < 0 ? 'rafas-negatif' : undefined}>{francs(e.Solde)}</strong> },
    { cle: 'Alertes', libelle: 'Contrôles', rendu: (e) => {
      const n = (niveau) => (e.Alertes || []).filter((a) => a.Niveau === niveau).length;
      if (!(e.Alertes || []).length) return <Badge ton="bon">Conforme</Badge>;
      return (
        <span className="rafas-actions-ligne">
          {n('critique') > 0 && <Badge ton="critique">{n('critique') > 1 ? `${n('critique')} dépassements` : 'Dépassement'}</Badge>}
          {n('attention') > 0 && <Badge ton="attention">{`${n('attention')} à vérifier`}</Badge>}
        </span>
      );
    } },
    { cle: 'AppelConseille', libelle: 'Appel conseillé', nombre: true, rendu: (e) => (
      <span className="rafas-facture droite"><strong>{e.AppelConseille ? francs(e.AppelConseille) : '-'}</strong>{e.AppelSaisi && e.AppelConseille > 0 && <span>au moins, montant à saisir</span>}{e.EnAttente > 0 && <span>{`${francsCourts(e.EnAttente)} appelés non versés`}</span>}</span>
    ) },
  ];
  const sansEntite = fonds.SansEntite ? fonds.SansEntite.Appels + fonds.SansEntite.Versements + fonds.SansEntite.Honoraires : 0;
  // Mois des appels de fonds : un point sur la courbe des appels cumulés
  const marquesAppels = Object.fromEntries(mois.map((m, i) => [i, m]).filter(([, m]) => m.Appels.length).map(([i]) => [i, { serie: 'appele' }]));
  const annulation = avecAnnulation(fonds);
  const filtre = Boolean(du || au);
  const appels = fonds.Appels.filter((a) => dans(a.date_appel));
  const versements = fonds.ListeVersements.filter((v) => dans(v.date_versement));
  const finPeriode = historique[historique.length - 1];
  const prelevesTotal = (x) => { const h = x.HonorairesPreleves || x.HonorairesRegles || {}; return (h.GESTIONNAIRE || 0) + (h.COURTIER || 0); };
  const ecarts = fonds.Ecarts || {};
  // Régularisation des honoraires sur les familles couvertes (réponse du 2026-12-14) : une ligne par entité et par poste
  const regularisations = (vueEnsemble ? (fonds.ParEntite || []).map((e) => [e.Entite, e.Regularisation]) : [[fonds.Entite || '', fonds.Regularisation]])
    .filter(([, g]) => g).flatMap(([entite, g]) => g.Lignes.map((l) => ({ ...l, Entite: vueEnsemble ? entite : fonds.Entite || '', Familles: g.Familles,
      FamillesConvention: g.FamillesConvention, Situation: g.Situation })));
  const alertes = fonds.Alertes || [];
  const report = fonds.ReportANouveau;
  const optionsMois = (fonds.Historique || []).map((m) => <option key={m.Mois} value={m.Mois}>{m.Libelle}</option>);
  const colonnesFactures = [
    { cle: 'numero', libelle: 'Facture', rendu: (h) => <span className="rafas-facture"><strong>{h.numero}</strong><span>{`émise le ${dateFr(h.date_emission)}`}</span></span> },
    ...(vueEnsemble ? [{ cle: 'entite', libelle: 'Entité', rendu: (h) => celluleEntite('honoraires', h.idhonoraire, h.entite, true) }] : []),
    { cle: 'periode', libelle: 'Période', rendu: (h) => <span className="rafas-facture"><span>{`du ${dateFr(h.periode_du)}`}</span><span>{`au ${dateFr(h.periode_au)}`}</span></span> },
    { cle: 'montant', libelle: 'Montant', nombre: true, rendu: (h) => <span className="rafas-facture droite"><strong>{francs(h.montant)}</strong><span>{`sur ${francsCourts(h.base)}`}</span></span> },
    { cle: 'statut', libelle: 'Règlement', rendu: (h) => (
      <span className="rafas-facture">
        {h.date_paiement ? <Badge ton="bon">{`Réglé le ${dateFr(h.date_paiement)}`}</Badge> : <Badge ton="attention">À régler</Badge>}
        {annulation && <span>{h.sur_fonds ? 'Prélevé sur la provision' : 'Facturé à part'}</span>}
      </span>
    ) },
    { cle: 'actions', libelle: '', rendu: (h) => (
      <div className="rafas-actions-ligne">
        <button type="button" className="rafas-icone-bouton" title="Imprimer" onClick={() => imprimerFacture(conv, exerciceComplet || ex, h)}><Printer size={15} /></button>
        {peut && !h.date_paiement && <button type="button" className="rafas-icone-bouton" title="Enregistrer le règlement" onClick={() => setFenetre({ type: 'reglement', facture: h })}><Banknote size={15} /></button>}
        {peut && h.date_paiement && <button type="button" className="rafas-icone-bouton" title="Annuler le règlement" onClick={() => action(() => rafasApi.reglerHonoraire(h.idhonoraire, {}), 'Règlement annulé.')}><Undo2 size={15} /></button>}
        {peut && !h.date_paiement && <button type="button" className="rafas-icone-bouton danger" title="Supprimer" onClick={() => supprimer(`Supprimer ${h.numero} ?`, () => rafasApi.supprimerHonoraire(h.idhonoraire), 'Facture supprimée.')}><Trash2 size={15} /></button>}
      </div>
    ) },
  ];
  const mouvementsActifs = (fonds.Mouvements || []).filter((m) => !m.Annule).length;
  const provisionVisible = historique.length > 0 && (fonds.Appels.length > 0 || fonds.Depenses > 0);
  const sections = [
    { id: 'fonds-solde', libelle: 'Solde et budget', icone: Wallet },
    ...(alertes.length ? [{ id: 'fonds-controles', libelle: 'Contrôles', icone: CircleAlert, compte: alertes.length, ton: alertes.some((a) => a.Niveau === 'critique') ? 'critique' : 'attention' }] : []),
    ...(fonds.ParEntite ? [{ id: 'fonds-entites', libelle: 'Par entité', icone: Building2, compte: fonds.ParEntite.length }] : []),
    { id: 'fonds-historique', libelle: 'Historique', icone: LineChart },
    { id: 'fonds-colleges', libelle: 'Collèges', icone: Users, compte: fonds.Colleges.length },
    { id: 'fonds-mouvements', libelle: 'Incorporations et retraits', icone: UserPlus, compte: mouvementsActifs },
    { id: 'fonds-appels', libelle: 'Appels et versements', icone: HandCoins, compte: appels.length },
    { id: 'fonds-factures', libelle: 'Honoraires de gestion', icone: ReceiptText, compte: factures('COURTIER').length + factures('GESTIONNAIRE').length },
  ];
  return (
    <div className="cs-pile">
      <div className="glass-panel cs-filtres rafas-filtres-statiques">
        <label className="cs-filtre large">
          <span>Exercice</span>
          <select className="form-control" value={String(ex.idexercice)} onChange={(e) => { setEntite(''); setDu(''); setAu(''); setExercice(e.target.value); }}>
            {fonds.ExercicesListe.map((e) => <option key={e.idexercice} value={e.idexercice}>{`${libelleRang(e.rang)} ${periode(e)}`}</option>)}
          </select>
        </label>
        {groupe && (
          <label className="cs-filtre">
            <span>Entité</span>
            <select className="form-control" value={fonds.Entite || ''} onChange={(e) => setEntite(e.target.value)}>
              <option value="">Toutes les entités</option>
              {fonds.Entites.map((e) => <option key={e} value={e}>{e}</option>)}
            </select>
          </label>
        )}
        <label className="cs-filtre">
          <span>Du mois</span>
          <select className="form-control" value={du} onChange={(e) => { setDu(e.target.value); if (au && e.target.value > au) setAu(''); }}>
            <option value="">Début de l'exercice</option>
            {optionsMois}
          </select>
        </label>
        <label className="cs-filtre">
          <span>Au mois</span>
          <select className="form-control" value={au} onChange={(e) => { setAu(e.target.value); if (du && e.target.value && e.target.value < du) setDu(''); }}>
            <option value="">Fin de l'exercice</option>
            {optionsMois}
          </select>
        </label>
        {fonds.BudgetReel && (
          <label className="cs-filtre en-ligne">
            <input type="checkbox" checked={reel} onChange={(e) => setReel(e.target.checked)} />
            <span>{`Budget sur l'effectif du gestionnaire du ${dateFr(fonds.SituationEffectif)}`}</span>
          </label>
        )}
        <p className="cs-filtres-note">{`Échéance le ${dateFr(fonds.Echeance)} ; préavis de dénonciation avant le ${dateFr(fonds.Preavis)}.`}</p>
      </div>
      <Sommaire sections={sections} />

      <div className="cs-une rafas-ancre" id="fonds-solde">
        <Carte className={`cs-heros rafas-solde ${fonds.Solde < 0 ? 'negatif' : ''}`}>
          <div className="cs-heros-libelle">{`Solde du fonds${fonds.Entite ? `, ${fonds.Entite}` : ''}`}</div>
          <div className={`cs-heros-valeur${fonds.Solde < 0 ? ' rafas-negatif' : ''}`}>{francsCourts(fonds.Solde)}</div>
          <div className="cs-heros-detail">{`Versements ${francs(fonds.Versements)} - dépenses ${francs(fonds.Depenses)}${prelevesTotal(fonds) ? ` - honoraires prélevés ${francs(prelevesTotal(fonds))}` : ''}`}</div>
          {fonds.Alerte ? (
            <div className="rafas-alerte">
              <Wallet size={18} aria-hidden="true" />
              <div>
                <strong>{!fonds.AppelConseille && fonds.EnAttente > 0 ? `${francs(fonds.EnAttente)} appelés restent à verser` : texteAppel(fonds)}</strong>
                <p>{texteSeuil(fonds)}</p>
              </div>
              {peut && <button type="button" className="btn btn-primary rafas-bouton" onClick={() => setFenetre({ type: 'appel' })}><HandCoins size={15} /> Préparer l'appel</button>}
            </div>
          ) : <Badge ton="bon">{`Fonds au-dessus du seuil d'alerte de ${seuilFonds(fonds)}`}</Badge>}
          {fonds.BesoinEcheance !== null && <p className="cs-note">{`Besoin estimé jusqu'à l'échéance : ${francs(fonds.BesoinEcheance)} (${fonds.MoisRestants} mois de dépenses au rythme moyen et honoraires restant dus).`}</p>}
          {report && report.Solde !== 0 && (
            <p className="cs-note">{`Exercice précédent, ${periode(report.Exercice)} : solde ${francs(report.Solde)}${report.Solde < 0 ? ', dépassement à reporter à nouveau' : ''}.`}</p>
          )}
        </Carte>
        <div className="cs-tuiles">
          <Tuile libelle="Cotisations de l'exercice" icone={Coins} valeur={francsCourts(budget.Cotisations)}
            detail={reel && fonds.BudgetReel ? "Sur l'effectif du gestionnaire" : actifs.length ? 'Familles de la convention, après incorporations et retraits' : 'Familles de la convention'} />
          <Tuile libelle="Enveloppe des sinistres" icone={ShieldCheck} valeur={francsCourts(budget.Enveloppe)} detail={`${pct(taux, 0)} consommés`} />
          <Tuile libelle="Projection à l'échéance" icone={TrendingUp} valeur={francsCourts(fonds.Projection)} detail={`Rythme ${francsCourts(fonds.Rythme)} par mois sur ${fonds.MoisAvecDonnees} mois`} />
          <Tuile libelle={`Honoraires du gestionnaire, ${tauxFr(ex.taux_honoraires)}`} icone={Building2} valeur={francsCourts(budget.Honoraires)} detail={`Émis ${francsCourts(fonds.HonorairesEmis.GESTIONNAIRE)}, réglés ${francsCourts(fonds.HonorairesRegles.GESTIONNAIRE)}`} />
          <Tuile libelle={`Commission de courtage, ${tauxFr(ex.taux_commission)}`} icone={HandCoins} valeur={francsCourts(budget.Commission)} ton="accent" detail={`Facturée ${francsCourts(fonds.HonorairesEmis.COURTIER)}, encaissée ${francsCourts(fonds.HonorairesRegles.COURTIER)}`} />
          <Tuile libelle="Versements du souscripteur" icone={Wallet} valeur={francsCourts(fonds.Versements)} detail={`${fonds.Appels.length} appel${fonds.Appels.length > 1 ? 's' : ''} de fonds`} />
        </div>
      </div>

      <Carte titre={`Demandé, approvisionné, dépensé${fonds.Entite ? `, ${fonds.Entite}` : ''}`} sousTitre="Écarts entre la provision appelée, la provision reçue et les dépenses remboursées sur l'exercice.">
        <div className="cs-tuiles rafas-tuiles-5">
          <Tuile libelle="Demandé" icone={HandCoins} valeur={francsCourts(fonds.Appele)} detail={`${entier(fonds.Appels.length)} appel${fonds.Appels.length > 1 ? 's' : ''} de fonds`} />
          <Tuile libelle="Approvisionné" icone={Wallet} valeur={francsCourts(fonds.Versements)}
            detail={fonds.Appele ? `${pct(fonds.Versements / fonds.Appele, 0)} du demandé${ecarts.VerseHorsAppel ? `, dont ${francsCourts(ecarts.VerseHorsAppel)} hors appel` : ''}` : undefined} />
          <Tuile libelle="Reste à encaisser" icone={Banknote} valeur={francsCourts(ecarts.AppeleNonVerse)} ton={ecarts.AppeleNonVerse > 0 ? 'attention' : undefined} detail="Appelé, pas encore versé" />
          <Tuile libelle="Dépensé" icone={TrendingUp} valeur={francsCourts(fonds.Depenses)}
            detail={fonds.TauxConsommationFonds !== null && fonds.TauxConsommationFonds !== undefined ? `${pct(fonds.TauxConsommationFonds, 0)} des fonds reçus` : 'Aucun fonds reçu'} />
          <Tuile libelle="Provision disponible" icone={ShieldCheck} valeur={francsCourts(fonds.Solde)} ton={fonds.Solde < 0 ? 'critique' : undefined}
            detail={fonds.Solde < 0 ? `Dépassement de ${francsCourts(-fonds.Solde)}` : `Reçu moins dépensé${prelevesTotal(fonds) ? ' et honoraires prélevés' : ''}`} />
        </div>
        {fonds.Versements > 0 && (
          <Jauge taux={fonds.TauxConsommationFonds} ton={fonds.TauxConsommationFonds > 1 ? 'critique' : fonds.Seuil !== null && fonds.Solde < fonds.Seuil ? 'attention' : 'normal'}
            libelle="Part des fonds reçus consommée" />
        )}
      </Carte>

      {alertes.length > 0 && (
        <Carte id="fonds-controles" className="rafas-ancre" titre="Contrôles du fonds" sousTitre="Dépassement, seuil d'alerte, consommation élevée et appels non versés : signalés, la convention ajuste la provision aux dépenses réelles.">
          <Constats constats={alertes.map((a) => ({ Ton: a.Niveau, Titre: a.Titre, Texte: a.Texte }))} />
        </Carte>
      )}

      {fonds.ParEntite && (
        <Carte id="fonds-entites" className="rafas-ancre" titre="Fonds par entité" sousTitre="Consommation, provision appelée et reçue de chaque entité du groupe ; une ligne ouvre le fonds de l'entité.">
          <Tableau colonnes={colonnesEntites} lignes={fonds.ParEntite} cle={(e) => e.Entite} onLigne={(e) => setEntite(e.Entite)}
            pied={{ ...fonds, Entite: 'Ensemble',
              FamillesApresMouvements: fonds.Colleges.reduce((s, c) => s + (c.FamillesApresMouvements || 0), 0),
              FamillesReelles: fonds.BudgetReel ? fonds.Colleges.reduce((s, c) => s + (c.FamillesReelles || 0), 0) : null,
              AppelConseille: fonds.ParEntite.reduce((s, e) => s + (e.AppelConseille || 0), 0), EnAttente: fonds.ParEntite.reduce((s, e) => s + (e.EnAttente || 0), 0),
              Alertes: alertes }} />
          {fonds.DepensesNonRattachees > 0 && <p className="cs-note">{`${francs(fonds.DepensesNonRattachees)} de dépenses relèvent de collèges du gestionnaire non rattachés : onglet Fichiers du gestionnaire.`}</p>}
          {sansEntite > 0 && <p className="cs-note">{`${entier(sansEntite)} ligne${sansEntite > 1 ? 's' : ''} enregistrée${sansEntite > 1 ? 's' : ''} sans entité : choisissez l'entité dans les appels de fonds, les versements ou les factures.`}</p>}
        </Carte>
      )}

      <Carte id="fonds-historique" className="rafas-ancre" titre={`Historique des appels de fonds${fonds.Entite ? `, ${fonds.Entite}` : ''}`}
        sousTitre="Provision appelée et reçue face aux dépenses remboursées, mois par mois ; un point marque chaque appel de fonds.">
        {fonds.Appels.length || fonds.Depenses ? (
          <Cadre legende={[{ libelle: 'Dépenses remboursées cumulées', couleur: 'var(--cs-viz-1)', forme: 'ligne' }, { libelle: 'Appels de fonds cumulés', couleur: 'var(--cs-viz-2)', forme: 'ligne' },
            { libelle: 'Versements reçus cumulés', couleur: 'var(--cs-viz-3)', forme: 'tirets' }]}
            note={filtre && historique.length ? `Du ${historique[0].Libelle} à ${finPeriode.Libelle} : ${francs(appels.reduce((s, a) => s + Number(a.montant), 0))} appelés, ${francs(versements.reduce((s, v) => s + Number(v.montant), 0))} versés, ${francs(historique.reduce((s, m) => s + (Number(m.DepensesMois) || 0), 0))} dépensés ; provision fin ${finPeriode.Libelle} : ${francs(finPeriode.Provision)}.` : undefined}
            tableau={{ entetes: ['Mois', 'Dépenses du mois', 'Dépenses cumulées', 'Appelé', 'Versé', 'Provision disponible', 'Appels émis'],
              lignes: historique.map((m) => [m.Libelle, francs(m.DepensesMois), francs(m.Depenses), francs(m.Appele), francs(m.Verse), francs(m.Provision),
                m.Appels.map((a) => `${a.Numero}${vueEnsemble && a.Entite ? `, ${a.Entite}` : ''} : ${francs(a.Montant)}`).join(' ; ') || '-']) }}>
            <Courbes etiquettes={mois.map((m) => ({ cle: m.Mois, libelle: m.Libelle, libelleCourt: m.LibelleCourt, libelleLong: m.Libelle }))}
              libelleAria="Historique des appels de fonds : dépenses remboursées, appels et versements cumulés" marques={marquesAppels}
              series={[
                { cle: 'depenses', libelle: 'Dépenses cumulées', valeurs: mois.map((m) => m.Depenses), couleur: 'var(--cs-viz-1)', style: 'plein', aire: true, libelleFin: 'dépenses' },
                { cle: 'appele', libelle: 'Appels cumulés', valeurs: mois.map((m) => m.Appele), couleur: 'var(--cs-viz-2)', style: 'plein', libelleFin: 'appelé' },
                { cle: 'verse', libelle: 'Versements cumulés', valeurs: mois.map((m) => m.Verse), couleur: 'var(--cs-viz-3)', style: 'tirets', libelleFin: 'versé' },
              ]}
              complementBulle={(i) => {
                const m = mois[i];
                if (!m || m.Appele === null) return [];
                return [{ libelle: 'Provision disponible', valeur: francs(m.Provision) },
                  ...m.Appels.map((a) => ({ libelle: `Appel ${a.Numero}${vueEnsemble && a.Entite ? `, ${a.Entite}` : ''}`, valeur: francs(a.Montant) }))];
              }} />
          </Cadre>
        ) : <p className="cs-vide">Aucun appel de fonds ni aucune dépense sur cet exercice.</p>}
      </Carte>

      <div className={provisionVisible ? 'cs-deux' : 'cs-pile'}>
        {provisionVisible && (
          <Carte titre={`Provision disponible, mois par mois${fonds.Entite ? `, ${fonds.Entite}` : ''}`}
            sousTitre="Versements cumulés moins dépenses cumulées et honoraires prélevés, en fin de mois ; sous zéro, les dépenses dépassent les fonds reçus.">
            <Cadre legende={[{ libelle: 'Provision disponible', couleur: 'var(--cs-viz-1)', forme: 'barre' }, { libelle: 'Dépassement', couleur: 'var(--cs-statut-critique)', forme: 'barre' }]}
              tableau={{ entetes: ['Mois', 'Versé cumulé', 'Dépenses cumulées', 'Honoraires prélevés', 'Provision disponible'],
                lignes: historique.map((m) => [m.Libelle, francs(m.Verse), francs(m.Depenses), francs(m.HonorairesRegles), francs(m.Provision)]) }}>
              <ColonnesSignees libelleAria="Provision disponible en fin de mois"
                points={mois.map((m) => ({ cle: m.Mois, libelle: m.Libelle, libelleCourt: m.LibelleCourt, valeur: m.Provision, futur: m.Appele === null }))}
                lignesBulle={(p) => {
                  const m = mois.find((x) => x.Mois === p.cle);
                  return [{ libelle: 'Provision disponible', valeur: francs(m.Provision), couleur: m.Provision < 0 ? 'var(--cs-statut-critique)' : 'var(--cs-viz-1)' },
                    { libelle: 'Versé cumulé', valeur: francs(m.Verse) }, { libelle: 'Dépenses cumulées', valeur: francs(m.Depenses) }];
                }} />
              </Cadre>
          </Carte>
        )}
        <Carte titre="Dépenses cumulées et enveloppe" sousTitre="Dépenses remboursées cumulées mois par mois, face à l'enveloppe des sinistres répartie sur l'exercice.">
          <Cadre legende={[{ libelle: 'Dépenses cumulées', couleur: 'var(--cs-viz-1)', forme: 'ligne' }, { libelle: 'Enveloppe au prorata', couleur: 'var(--cs-attenue)', forme: 'repere' }]}
            tableau={{ entetes: ['Mois', 'Dépenses', 'Cumul', 'Enveloppe au prorata'], lignes: serie.map((m) => [m.Libelle, francs(m.Depenses), francs(m.Cumul), francs(m.Prorata)]) }}>
            <Courbes etiquettes={serie.map((m) => ({ cle: m.Mois, libelle: m.Libelle, libelleCourt: m.LibelleCourt, libelleLong: m.Libelle }))} libelleAria="Dépenses cumulées et enveloppe au prorata"
              series={[{ cle: 'cumul', libelle: 'Dépenses cumulées', valeurs: serie.map((m) => m.Cumul), couleur: 'var(--cs-viz-1)', style: 'plein', aire: true },
                { cle: 'prorata', libelle: 'Enveloppe au prorata', valeurs: serie.map((m) => m.Prorata), couleur: 'var(--cs-attenue)', style: 'repere', libelleFin: 'enveloppe' }]} />
          </Cadre>
        </Carte>
      </div>
      <Carte id="fonds-colleges" className="rafas-ancre" titre="Cotisations par collège" sousTitre="Familles de la convention et familles de l'effectif du gestionnaire (adhérents distincts, sortis exclus).">
        <Tableau compact colonnes={[
          { cle: 'Libelle', libelle: 'Collège' },
          { cle: 'Cotisation', libelle: 'Par famille', nombre: true, rendu: (c) => francs(c.Cotisation) },
          { cle: 'Familles', libelle: 'Familles de la convention', nombre: true },
          ...(actifs.length ? [{ cle: 'FamillesApresMouvements', libelle: 'Après mouvements', nombre: true }] : []),
          { cle: 'FamillesReelles', libelle: 'Effectif du gestionnaire', nombre: true, rendu: (c) => (c.FamillesReelles === null ? '-' : entier(c.FamillesReelles)) },
          { cle: 'Budget', libelle: 'Cotisations', nombre: true, rendu: (c) => francs(reel && c.BudgetReel !== null ? c.BudgetReel : c.Budget + ajustement(c.Code)) },
        ]} lignes={fonds.Colleges}
          pied={{ Libelle: 'Total', Familles: fonds.Colleges.reduce((s, c) => s + c.Familles, 0),
            FamillesApresMouvements: fonds.Colleges.reduce((s, c) => s + (c.FamillesApresMouvements || 0), 0),
            FamillesReelles: fonds.BudgetReel ? fonds.Colleges.reduce((s, c) => s + (c.FamillesReelles || 0), 0) : null, Cotisation: null, Budget: budget.Cotisations, BudgetReel: budget.Cotisations, Code: '' }} />
        {fonds.FamillesNonRattachees > 0 && <p className="cs-note">{fonds.FamillesNonRattachees === 1 ? "1 famille de l'effectif relève d'un collège du gestionnaire non rattaché : onglet Fichiers du gestionnaire." : `${entier(fonds.FamillesNonRattachees)} familles de l'effectif relèvent de collèges du gestionnaire non rattachés : onglet Fichiers du gestionnaire.`}</p>}
      </Carte>

      <Carte id="fonds-mouvements" className="rafas-ancre" titre="Incorporations et retraits" sousTitre="Familles entrées dans un collège ou sorties en cours d'exercice : elles ajustent les cotisations, les honoraires et la commission."
        actions={peut && fonds.Colleges.length > 0 && <>
          <button type="button" className="btn btn-secondary rafas-bouton" onClick={() => setFenetre({ type: 'mouvement', nature: 'RETRAIT' })}><UserMinus size={15} /> Retirer des familles</button>
          <button type="button" className="btn btn-primary rafas-bouton" onClick={() => setFenetre({ type: 'mouvement', nature: 'INCORPORATION' })}><UserPlus size={15} /> Incorporer des familles</button>
        </>}>
        <Tableau vide="Aucune incorporation ni aucun retrait sur cet exercice." colonnes={[
          { cle: 'Numero', libelle: 'Avenant', rendu: (m) => <span className="rafas-facture"><strong>{m.Numero}</strong><span>{m.Operateur || ''}</span></span> },
          { cle: 'Nature', libelle: 'Mouvement', rendu: (m) => (
            <span className="rafas-facture">
              <Badge ton={m.Annule ? 'neutre' : m.Nature === 'INCORPORATION' ? 'bon' : 'attention'}>{m.Libelle}</Badge>
              {m.Annule && <span title={m.MotifAnnulation}>{`Annulé : ${m.MotifAnnulation}`}</span>}
            </span>
          ) },
          { cle: 'DateEffet', libelle: 'Effet', rendu: (m) => dateFr(m.DateEffet) },
          { cle: 'College', libelle: 'Collège' },
          { cle: 'Familles', libelle: 'Familles', nombre: true, rendu: (m) => <span className="rafas-facture droite"><strong>{entier(m.Familles)}</strong>{m.Personnes ? <span>{`${entier(m.Personnes)} personnes`}</span> : null}</span> },
          { cle: 'Adherents', libelle: 'Adhérents', rendu: (m) => (m.Adherents.length
            ? <span title={m.Adherents.map((a) => a.Nom).join(', ')}>{m.Adherents.slice(0, 3).map((a) => a.Nom).join(', ')}{m.Adherents.length > 3 ? `, et ${m.Adherents.length - 3} autres` : ''}</span>
            : <span className="cs-muet">-</span>) },
          { cle: 'Montant', libelle: 'Cotisations', nombre: true, rendu: (m) => (
            <span className={`rafas-facture droite${m.Annule ? ' cs-muet' : ''}`}>
              <strong>{`${Number(m.Montant) >= 0 ? '+' : '-'} ${francs(Math.abs(Number(m.Montant)))}`}</strong>
              <span>{m.Prorata ? `au prorata, ${pct(Number(m.Fraction), 0)}` : 'cotisation annuelle'}</span>
            </span>
          ) },
          { cle: 'actions', libelle: '', rendu: (m) => (
            <div className="rafas-actions-ligne">
              <button type="button" className="rafas-icone-bouton" title="Imprimer l'avenant" onClick={() => imprimerMouvement(conv, fonds, m)}><Printer size={15} /></button>
              {peut && !m.Annule && <button type="button" className="rafas-icone-bouton danger" title="Annuler" onClick={() => annulerMouvement(m)}><Ban size={15} /></button>}
            </div>
          ) },
        ]} lignes={fonds.Mouvements || []} />
      </Carte>

      <Carte id="fonds-appels" className="rafas-ancre" titre="Appels de fonds et versements" sousTitre="La provision demandée au souscripteur en début d'année, puis ajustée selon les dépenses."
        actions={peut && <>
          <button type="button" className="btn btn-secondary rafas-bouton" onClick={() => setFenetre({ type: 'versement' })}><Banknote size={15} /> Versement reçu</button>
          <button type="button" className="btn btn-primary rafas-bouton" onClick={() => setFenetre({ type: 'appel' })}><Plus size={15} /> Appel de fonds</button>
        </>}>
        <Tableau vide={filtre ? 'Aucun appel de fonds sur la période.' : 'Aucun appel de fonds sur cet exercice.'} colonnes={[
          { cle: 'numero', libelle: 'Appel', rendu: (x) => (
            <span className="rafas-facture souple">
              <strong>{x.numero_facture || x.numero}</strong>
              <span>{`${x.rang ? `${rangLettre(x.rang)} appel, ` : ''}le ${dateFr(x.date_appel)}${x.numero_facture ? `, ${x.numero}` : ''}`}</span>
            </span>
          ) },
          ...(vueEnsemble ? [{ cle: 'entite', libelle: 'Entité', rendu: (x) => celluleEntite('appels', x.idappel, x.entite, true) }] : []),
          { cle: 'objet', libelle: 'Objet', rendu: (x) => <span className="rafas-facture souple">{x.objet}{x.base?.Actes ? <span>{x.base.Actes}</span> : null}</span> },
          // Base de la demande, gardée avec l'appel : consommation connue et provision disponible au jour de l'appel
          { cle: 'base', libelle: "Consommation à l'appel", nombre: true, rendu: (x) => (baseConnue(x) ? (
            <span className="rafas-facture droite"><strong>{francs(x.base.Depenses)}</strong><span>{x.base.DernierMois ? `jusqu'à fin ${moisFr(x.base.DernierMois).toLowerCase()}` : 'aucun relevé'}</span></span>
          ) : <span className="cs-muet">-</span>) },
          { cle: 'provision', libelle: "Provision avant l'appel", nombre: true, rendu: (x) => (baseConnue(x)
            ? <span className={x.base.Solde < 0 ? 'rafas-negatif' : undefined}>{francs(x.base.Solde)}</span> : <span className="cs-muet">-</span>) },
          { cle: 'montant', libelle: 'Montant', nombre: true, rendu: (x) => <strong>{francs(x.montant)}</strong> },
          { cle: 'verse', libelle: 'Versé', nombre: true, rendu: (x) => (
            <span className="rafas-facture droite">{francs(x.verse)}{x.dernier_versement ? <span>{`le ${dateFr(x.dernier_versement)}`}</span> : null}</span>
          ) },
          { cle: 'reste', libelle: 'Reste', nombre: true, rendu: (x) => (x.reste > 0
            ? <span className="rafas-facture droite"><strong>{francs(x.reste)}</strong>{x.date_limite && <span className={x.date_limite < aujourdhui() ? 'rafas-negatif' : undefined}>{`au plus tard le ${dateFr(x.date_limite)}`}</span>}</span>
            : <Badge ton="bon">Soldé</Badge>) },
          { cle: 'actions', libelle: '', rendu: (x) => (
            <div className="rafas-actions-ligne">
              <button type="button" className="rafas-icone-bouton" title="Imprimer la lettre d'appel" onClick={() => imprimerLettre(x)}><Printer size={15} /></button>
              {peut && x.reste > 0 && <button type="button" className="rafas-icone-bouton" title="Enregistrer le versement" onClick={() => setFenetre({ type: 'versement', appel: x })}><Banknote size={15} /></button>}
              {peut && annulation && !Number(x.verse) && (
                <button type="button" className="rafas-icone-bouton danger" title="Annuler"
                  onClick={() => annuler(`Annuler l'appel ${x.numero_facture || x.numero}`, `${francs(x.montant)} appelés le ${dateFr(x.date_appel)} : l'appel restera dans l'historique, hors du fonds, et son numéro de facture redeviendra libre.`,
                    (motif) => rafasApi.annulerAppel(x.idappel, motif), 'Appel de fonds annulé.')}><Ban size={15} /></button>
              )}
              {peut && !annulation && !Number(x.verse) && <button type="button" className="rafas-icone-bouton danger" title="Supprimer" onClick={() => supprimer(`Supprimer l'appel ${x.numero} ?`, () => rafasApi.supprimerAppel(x.idappel), 'Appel de fonds supprimé.')}><Trash2 size={15} /></button>}
            </div>
          ) },
        ]} lignes={appels} />
        {versements.length > 0 && (
          <>
            <h3 className="rafas-sous-titre">Versements reçus</h3>
            <Tableau compact colonnes={[
              { cle: 'date_versement', libelle: 'Date', rendu: (v) => dateFr(v.date_versement) }, { cle: 'montant', libelle: 'Montant', nombre: true, rendu: (v) => francs(v.montant) },
              { cle: 'mode', libelle: 'Mode', rendu: (v) => libelleMode(v.mode) },
              { cle: 'reference', libelle: 'Référence', rendu: (v) => (v.mode === 'CHEQUE' ? (
                <span className="avec-images">{v.reference}<BoutonImagesCheque origine="rafas" idObjet={v.idversement} nombre={comptesImages[v.idversement]} onChange={rechargerComptesImages}
                  titre={`Chèque ${v.reference || ''}`.trim()} sousTitre={`${francs(v.montant)} reçus le ${dateFr(v.date_versement)}`} libelle="Image" /></span>
              ) : v.reference) },
              { cle: 'banque', libelle: 'Banque' },
              { cle: 'numero_appel', libelle: 'Appel', rendu: (v) => v.facture_appel || v.numero_appel || '-' },
              ...(vueEnsemble ? [{ cle: 'entite', libelle: 'Entité', rendu: (v) => celluleEntite('versements', v.idversement, v.entite, !v.idappel) }] : []),
              { cle: 'actions', libelle: '', rendu: (v) => peut && (annulation
                ? <button type="button" className="rafas-icone-bouton danger" title="Annuler" onClick={() => annuler('Annuler ce versement', `${francs(v.montant)} reçus le ${dateFr(v.date_versement)} : le versement restera dans l'historique, hors de la provision reçue.`, (motif) => rafasApi.annulerVersement(v.idversement, motif), 'Versement annulé.')}><Ban size={15} /></button>
                : <button type="button" className="rafas-icone-bouton danger" title="Supprimer" onClick={() => supprimer('Supprimer ce versement ?', () => rafasApi.supprimerVersement(v.idversement), 'Versement supprimé.')}><Trash2 size={15} /></button>) },
            ]} lignes={versements} />
          </>
        )}
        {((fonds.AppelsAnnules || []).length > 0 || (fonds.VersementsAnnules || []).length > 0) && (
          <>
            <h3 className="rafas-sous-titre">Annulations</h3>
            <Tableau compact colonnes={[
              { cle: 'quoi', libelle: 'Opération', rendu: (x) => (
                <span className="rafas-facture"><strong>{x.idappel && !x.idversement ? `Appel ${x.numero_facture || x.numero}` : 'Versement'}</strong>
                  <span>{x.idversement ? `reçu le ${dateFr(x.date_versement)}` : `du ${dateFr(x.date_appel)}`}</span></span>
              ) },
              ...(vueEnsemble ? [{ cle: 'entite', libelle: 'Entité', rendu: (x) => x.entite || '-' }] : []),
              { cle: 'montant', libelle: 'Montant', nombre: true, rendu: (x) => francs(x.montant) },
              { cle: 'motif', libelle: 'Motif', rendu: (x) => x.motif_annulation },
              { cle: 'date', libelle: 'Annulé', rendu: (x) => <span className="rafas-facture"><span>{`le ${dateFr(x.date_annulation)}`}</span>{x.operateur_annulation && <span>{x.operateur_annulation}</span>}</span> },
            ]} lignes={[...(fonds.AppelsAnnules || []), ...(fonds.VersementsAnnules || [])].sort((a, b) => String(b.date_annulation).localeCompare(String(a.date_annulation)))}
              cle={(x) => (x.idversement ? `v${x.idversement}` : `a${x.idappel}`)} />
          </>
        )}
      </Carte>

      {regularisations.length > 0 && (
        <Carte titre="Régularisation des honoraires" sousTitre={`Familles couvertes pendant l'exercice, effectif du gestionnaire du ${dateFr(regularisations[0].Situation)}.`}>
          <Tableau compact colonnes={[
            ...(regularisations.some((x) => x.Entite) ? [{ cle: 'Entite', libelle: 'Entité', rendu: (x) => x.Entite || '-' }] : []),
            { cle: 'Familles', libelle: 'Familles', rendu: (x) => <span className="rafas-facture"><strong>{`${entier(x.Familles)} couvertes`}</strong><span>{`${entier(x.FamillesConvention)} dans la convention`}</span></span> },
            { cle: 'Beneficiaire', libelle: 'Poste', rendu: (x) => (x.Beneficiaire === 'COURTIER' ? `Commission de courtage, ${tauxFr(x.Taux)}` : `Honoraires du gestionnaire, ${tauxFr(x.Taux)}`) },
            { cle: 'Du', libelle: 'Dû', nombre: true, rendu: (x) => francs(x.Du) },
            { cle: 'Facture', libelle: 'Facturé', nombre: true, rendu: (x) => francs(x.Facture) },
            { cle: 'Ecart', libelle: 'Écart', nombre: true, rendu: (x) => <strong className={x.Ecart < 0 ? 'rafas-negatif' : undefined}>{x.Ecart < 0 ? `${francs(x.Ecart)}, trop facturé` : francs(x.Ecart)}</strong> },
            { cle: 'actions', libelle: '', rendu: (x) => peut && x.Ecart > 0 && (
              <button type="button" className="btn btn-secondary rafas-bouton" onClick={() => setFenetre({ type: 'facture', beneficiaire: x.Beneficiaire, regularisation: x })}><ReceiptText size={15} /> Facturer l'écart</button>
            ) },
          ]} lignes={regularisations} cle={(x) => `${x.Entite}-${x.Beneficiaire}`} />
        </Carte>
      )}

      <div className="cs-deux rafas-ancre" id="fonds-factures">
        <Carte titre={`Commission de courtage, ${tauxFr(ex.taux_commission)}`} sousTitre="Chiffre d'affaires du cabinet : comptée au tableau de bord de la direction à la date d'émission, perçue à la date de règlement."
          actions={peut && <button type="button" className="btn btn-primary rafas-bouton" onClick={() => setFenetre({ type: 'facture', beneficiaire: 'COURTIER' })}><ReceiptText size={15} /> Facturer</button>}>
          <Tableau vide="Aucune facture de commission sur cet exercice." colonnes={colonnesFactures} lignes={factures('COURTIER')} />
        </Carte>
        <Carte titre={`Honoraires du gestionnaire, ${tauxFr(ex.taux_honoraires)}`} sousTitre={`${conv.gestionnaire} : honoraires de gestion réglés sur le fonds du régime.`}
          actions={peut && <button type="button" className="btn btn-secondary rafas-bouton" onClick={() => setFenetre({ type: 'facture', beneficiaire: 'GESTIONNAIRE' })}><Plus size={15} /> Enregistrer</button>}>
          <Tableau vide="Aucuns honoraires enregistrés sur cet exercice." colonnes={colonnesFactures} lignes={factures('GESTIONNAIRE')} />
        </Carte>
      </div>

      <FormulaireAppel fonds={fonds} ouvert={fenetre?.type === 'appel'} onFermer={() => setFenetre(null)}
        onValider={async (d) => {
          const r = await action(() => rafasApi.creerAppel(ex.idexercice, d), 'Appel de fonds émis.');
          // Lettre de l'appel créé, à son entreprise seule : le serveur renvoie le fonds de tout l'exercice
          const appel = r?.Numero ? r.Appels.find((x) => x.idappel === r.IdAppel) : null;
          if (appel) imprimerAppel(conv, r, appel);
        }} />
      <FormulaireVersement fonds={fonds} appel={fenetre?.appel} ouvert={fenetre?.type === 'versement'} onFermer={() => setFenetre(null)}
        onValider={async (d, images) => {
          const r = await action(() => rafasApi.creerVersement(ex.idexercice, d), null);
          if (!r) return;
          const preleves = (r.Preleves || []).reduce((t, h) => t + Number(h.Montant || 0), 0);
          success(preleves ? `Versement enregistré ; honoraires de gestion prélevés : ${francs(preleves)}.` : 'Versement enregistré.');
          if (images?.length && r.IdVersement) {
            const echecs = await envoyerImagesCheque('rafas', r.IdVersement, images);
            if (echecs.length) toastError(`Image du chèque non enregistrée : ${echecs.map((x) => x.erreur).join(', ')}`);
            rechargerComptesImages();
          }
        }} />
      <FormulaireFacture fonds={fonds} beneficiaire={fenetre?.beneficiaire} regularisation={fenetre?.regularisation} ouvert={fenetre?.type === 'facture'} onFermer={() => setFenetre(null)}
        onValider={(d) => action(() => rafasApi.creerHonoraire(ex.idexercice, d), d.beneficiaire === 'COURTIER' ? 'Facture de commission enregistrée.' : 'Honoraires enregistrés.')} />
      <FormulaireMouvement fonds={fonds} nature={fenetre?.nature} ouvert={fenetre?.type === 'mouvement'} onFermer={() => setFenetre(null)}
        onValider={async (d) => {
          const r = await action(() => rafasApi.creerMouvement(ex.idexercice, d), d.nature === 'INCORPORATION' ? 'Familles incorporées.' : 'Familles retirées.');
          const m = r?.Mouvements?.find((x) => x.IdMouvement === r.IdMouvement);
          if (m) imprimerMouvement(conv, r, m);
        }} />
      <FormulaireReglement facture={fenetre?.type === 'reglement' ? fenetre.facture : null} onFermer={() => setFenetre(null)}
        onValider={(d) => action(() => rafasApi.reglerHonoraire(fenetre.facture.idhonoraire, d), 'Règlement enregistré.')} />
      {envoi && <div className="rafas-voile" aria-live="polite"><Loader2 size={22} className="spin" /></div>}
    </div>
  );
};

export default OngletFonds;
