import React, { useEffect, useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  AlertTriangle, Ban, ClipboardList, Copy, History, PencilLine, Repeat, RotateCcw, Trash2, Undo2,
} from 'lucide-react';
import { DataTable } from '../common/DataTable';
import { StatusBadge } from '../common/StatusBadge';
import { Modal } from '../common/Modal';
import { AmountInput } from '../common/AmountInput';
import { ChoixBanque } from './BanqueModal';
import { ImagesCheque } from './ImagesCheque';
import { cashApi } from '../../api/endpoints';
import { useToast } from '../../context/ToastContext';
import { formatDate } from '../../utils/dateUtils';

/* =========================================================================
   Gestion des chèques utilisés (demande du 2026-12-17 : « après annulation et/ou définitif d'un chèque on doit décider du sort de ce
   chèque, le supprimer du système ou autre cas, c'est-à-dire prévoir les différents cas d'erreur » ; « fais une partie dédiée à la
   gestion des chèques utilisés »).
   - ChequesUtilises : onglet du Portefeuille des règlements, chèques qui ont servi ou ont été annulés ; « À traiter » = annulés dont
     les quittances attendent encore d'être réglées.
   - FicheCheque : historique du chèque et cas d'erreur qui valent pour son statut. Le serveur (production/gestion_cheques.py) dit
     lesquels sont permis et pourquoi les autres ne le sont pas ; l'écran ne refait pas ces règles.
   ========================================================================= */

const fcfa = (v) => `${Math.round(Number(v) || 0).toLocaleString('fr-FR')} F`;
const aujourdhui = () => {
  const d = new Date();
  const pad = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
};
const joursDepuis = (iso) => (iso ? Math.max(0, Math.floor((Date.now() - new Date(`${String(iso).slice(0, 10)}T00:00:00`).getTime()) / 86400000)) : null);

const messageErreur = (err, defaut) => {
  const d = err.response?.data;
  if (d?.erreur) return d.erreur;
  if (d?.detail) return d.detail;
  return defaut;
};

const STATUTS = {
  A_DEPOSER: { libelle: 'À déposer', couleur: 'blue' },
  ENCAISSE: { libelle: 'En service', couleur: 'emerald' },
  IMPAYE: { libelle: 'Annulé', couleur: 'rose' },
  REENCAISSE: { libelle: 'Réencaissé', couleur: 'amber' },
  ANNULE: { libelle: 'Annulé définitivement', couleur: 'slate' },
};

// Ce qui s'est passé : titre de chaque cas d'erreur
const CAS = {
  REJETE: { titre: 'Rejeté par la banque', icone: AlertTriangle },
  REGULARISATION: { titre: 'Le client régularise', icone: RotateCcw },
  ERREUR_AFFECTATION: { titre: 'Mauvais client, quittance ou montant', icone: Repeat },
  ERREUR_REFERENCE: { titre: 'Numéro, banque ou montant mal saisis', icone: PencilLine },
  ANNULATION_ERRONEE: { titre: 'Annulé par erreur', icone: Undo2 },
  RENDU: { titre: 'Rendu au client, perdu ou volé', icone: Ban },
  INEXISTANT: { titre: 'Saisi par erreur ou en double', icone: Trash2, danger: true },
};

// Ce que fait l'action proposée
const EFFETS = {
  ANNULER_A_REENCAISSER: 'Ses encaissements sont annulés ; le chèque attend sa régularisation.',
  ANNULER_PUIS_REUTILISER: 'Ses encaissements sont annulés, puis il repart à la caisse pour les bonnes quittances.',
  REENCAISSER: 'Chèque représenté, nouveau chèque, virement ou espèces.',
  REENCAISSER_MEME_CHEQUE: 'Le chèque était bon : il règle de nouveau ses quittances.',
  REUTILISER: 'Il repart à la caisse pour régler les bonnes quittances.',
  CORRIGER: 'Le chèque est corrigé, ses quittances restent réglées.',
  RETABLIR: 'Il retrouve son état d\'avant l\'annulation définitive.',
  ANNULER_DEFINITIVEMENT: 'Gardé pour mémoire : refusé s\'il est présenté de nouveau.',
  SUPPRIMER: 'Il n\'existe pas : retiré du système, la trace reste au journal.',
};

const EXEMPLES = {
  REJETE: 'Ex. : rejet pour provision insuffisante, avis de la banque du …',
  ERREUR_AFFECTATION: 'Ex. : chèque affecté au mauvais client',
  ERREUR_REFERENCE: 'Ex. : numéro mal recopié',
  ANNULATION_ERRONEE: 'Ex. : annulé à la place d\'un autre chèque',
  RENDU: 'Ex. : chèque rendu au client le …',
  INEXISTANT: 'Ex. : chèque saisi deux fois',
};

const ANNULATIONS = { ANNULER_A_REENCAISSER: false, ANNULER_PUIS_REUTILISER: false, ANNULER_DEFINITIVEMENT: true };

// Chèque qui a servi : une pièce, ou annulé
export const estUtilise = (c) => Number(c.nombre_operations) > 0 || ['IMPAYE', 'REENCAISSE', 'ANNULE'].includes(c.statut);
const resteAReencaisser = (c) => Math.max((Number(c.montant_impaye) || 0) - (Number(c.montant_reencaisse) || 0), 0);
const aTraiter = (c) => c.statut === 'IMPAYE' && resteAReencaisser(c) > 0;

const FILTRES = [
  { code: 'A_TRAITER', libelle: 'À traiter', garde: aTraiter },
  { code: 'EN_SERVICE', libelle: 'En service', garde: (c) => c.statut === 'ENCAISSE' },
  { code: 'REENCAISSE', libelle: 'Réencaissés', garde: (c) => c.statut === 'REENCAISSE' },
  { code: 'ANNULE', libelle: 'Annulés définitivement', garde: (c) => c.statut === 'ANNULE' },
  { code: 'TOUS', libelle: 'Tous', garde: () => true },
];

/* ------------------------------------------------------------------ onglet */
export const ChequesUtilises = ({ cheques = [], loading = false, onGerer }) => {
  const utilises = useMemo(() => cheques.filter(estUtilise), [cheques]);
  const [filtre, setFiltre] = useState(null);
  const actif = filtre || (utilises.some(aTraiter) ? 'A_TRAITER' : 'TOUS');
  const garde = FILTRES.find((f) => f.code === actif).garde;
  const lignes = utilises.filter(garde);

  const colonnes = [
    { header: 'N° Chèque', accessor: 'numero_cheque', render: (row) => <strong style={{ fontFamily: 'var(--font-mono)' }}>{row.numero_cheque}</strong> },
    { header: 'Banque', accessor: 'nom_banque' },
    { header: 'Client', accessor: 'client_nom' },
    { header: 'Montant', sortAccessor: (row) => row.montant, render: (row) => <strong>{fcfa(row.montant)}</strong> },
    {
      header: 'Situation',
      sortAccessor: (row) => row.statut,
      render: (row) => {
        const s = STATUTS[row.statut] || STATUTS.ENCAISSE;
        const jours = joursDepuis(row.date_decaissement);
        return (
          <div className="gc-situation">
            <StatusBadge label={s.libelle} color={s.couleur} />
            {row.statut === 'IMPAYE' && (
              <span>
                Le {formatDate(row.date_decaissement)}{jours !== null ? ` · depuis ${jours} j` : ''}
                {resteAReencaisser(row) > 0 && <> · reste <strong>{fcfa(resteAReencaisser(row))}</strong></>}
              </span>
            )}
            {row.statut === 'ENCAISSE' && <span>Affecté {fcfa(row.affecte)} · solde {fcfa(row.solde)}</span>}
            {row.statut === 'REENCAISSE' && <span>Réencaissé {fcfa(row.montant_reencaisse)}</span>}
            {row.statut === 'ANNULE' && row.date_decaissement && <span>Le {formatDate(row.date_decaissement)}</span>}
          </div>
        );
      },
    },
    { header: 'Quittance(s)', accessor: 'quittances_reglees', render: (row) => <span style={{ fontFamily: 'var(--font-mono)' }}>{row.quittances_reglees || '-'}</span> },
    {
      header: '',
      render: (row) => (
        <button type="button" className="btn btn-primary" style={{ padding: '0.3rem 0.65rem', fontSize: '0.78rem' }} onClick={() => onGerer(row)}>
          <ClipboardList size={13} /> Gérer
        </button>
      ),
    },
  ];

  return (
    <div className="glass-panel" style={{ padding: '1.5rem' }}>
      <h2 className="gc-titre"><ClipboardList size={20} /> Gestion des chèques utilisés</h2>
      <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap', margin: '0.9rem 0 1rem' }}>
        {FILTRES.map((f) => (
          <button key={f.code} type="button" className={`btn ${actif === f.code ? 'btn-primary' : 'btn-secondary'}`}
            style={{ padding: '0.35rem 0.75rem', fontSize: '0.8rem' }} onClick={() => setFiltre(f.code)}>
            {f.libelle} ({utilises.filter(f.garde).length})
          </button>
        ))}
      </div>
      <DataTable columns={colonnes} data={lignes} loading={loading} texteRecherche={(row) => row.recherche}
        searchPlaceholder="N° de chèque, banque, client, quittance ou montant" />
    </div>
  );
};

/* ------------------------------------------------------------------ fiche */
const formulaireVide = (fiche) => ({
  motif: '',
  date: aujourdhui(),
  numero: fiche?.Cheque?.Numero || '',
  idBanque: String(fiche?.Cheque?.IdBanque || ''),
  montant: Math.round(fiche?.Cheque?.Montant || 0),
});

export const FicheCheque = ({ idCheque, onFermer, onModifie, onReencaisser, banques = [], onBanqueCreee }) => {
  const navigate = useNavigate();
  const { success, error: toastError } = useToast();
  const [fiche, setFiche] = useState(null);
  const [chargement, setChargement] = useState(false);
  const [choix, setChoix] = useState(null); // cas choisi : { Code, Action, Raison }
  const [saisie, setSaisie] = useState(formulaireVide(null));
  const [envoi, setEnvoi] = useState(false);

  const charger = async () => {
    setChargement(true);
    try {
      const donnees = await cashApi.getGestionCheque(idCheque);
      setFiche(donnees);
      setSaisie(formulaireVide(donnees));
      setChoix(null);
    } catch (err) {
      toastError(messageErreur(err, 'La fiche du chèque n\'a pas pu être chargée.'));
      onFermer();
    } finally {
      setChargement(false);
    }
  };

  useEffect(() => {
    if (idCheque) charger();
    else { setFiche(null); setChoix(null); }
  }, [idCheque]);

  const c = fiche?.Cheque;
  const piecesEnCours = (fiche?.Pieces || []).filter((p) => !p.Annulee);
  const quittancesEnCours = [...new Set(piecesEnCours.flatMap((p) => p.Quittances.split(',').map((q) => q.trim()).filter(Boolean)))];
  const champ = (nom, valeur) => setSaisie((prev) => ({ ...prev, [nom]: valeur }));
  // Raison qui bloque plusieurs cas (prime reversée, droit manquant) : dite une fois au-dessus des cas
  const raisonsCommunes = useMemo(() => {
    const compte = {};
    (fiche?.Cas || []).forEach((cas) => { if (cas.Raison) compte[cas.Raison] = (compte[cas.Raison] || 0) + 1; });
    return Object.keys(compte).filter((raison) => compte[raison] > 1);
  }, [fiche]);

  const choisir = (cas) => {
    if (cas.Raison) return;
    // Sans saisie : réencaissement (fenêtre du portefeuille) ou caisse
    if (cas.Action === 'REENCAISSER' || cas.Action === 'REENCAISSER_MEME_CHEQUE') {
      onReencaisser(c.Id, { memeCheque: cas.Action === 'REENCAISSER_MEME_CHEQUE' });
      return;
    }
    if (cas.Action === 'REUTILISER') {
      navigate(`/user/cash?cheque=${c.Id}`);
      return;
    }
    setSaisie(formulaireVide(fiche));
    setChoix(cas);
  };

  const valider = async (e) => {
    e.preventDefault();
    if (envoi || !choix) return;
    const motif = saisie.motif.trim();
    setEnvoi(true);
    try {
      if (choix.Action in ANNULATIONS) {
        const res = await cashApi.decaisserCheque(c.Id, { motif, date_decaissement: saisie.date, definitif: ANNULATIONS[choix.Action] });
        success(res.data?.message || 'Chèque annulé.');
        onModifie();
        if (choix.Action === 'ANNULER_PUIS_REUTILISER') {
          navigate(`/user/cash?cheque=${c.Id}`);
          return;
        }
      } else if (choix.Action === 'CORRIGER') {
        const res = await cashApi.corrigerCheque(c.Id, { motif, numero: saisie.numero.trim(), id_banque: Number(saisie.idBanque), montant_initial: Number(saisie.montant) });
        success(res.Message || 'Chèque corrigé.');
        onModifie();
      } else if (choix.Action === 'RETABLIR') {
        const res = await cashApi.retablirCheque(c.Id, motif);
        success(res.message || 'Chèque rétabli.');
        onModifie();
      } else if (choix.Action === 'SUPPRIMER') {
        const res = await cashApi.supprimerChequeDuSysteme(c.Id, { motif, date_annulation: saisie.date });
        success(res.Message || 'Chèque supprimé du système.');
        onModifie();
        onFermer();
        return;
      }
      await charger();
    } catch (err) {
      toastError(messageErreur(err, 'L\'opération n\'a pas pu être enregistrée.'));
    } finally {
      setEnvoi(false);
    }
  };

  const s = c ? (STATUTS[c.Statut] || STATUTS.ENCAISSE) : null;
  const libelleBouton = {
    ANNULER_A_REENCAISSER: 'Annuler le chèque',
    ANNULER_PUIS_REUTILISER: 'Annuler puis réutiliser',
    ANNULER_DEFINITIVEMENT: 'Annuler définitivement',
    CORRIGER: 'Enregistrer la correction',
    RETABLIR: 'Rétablir le chèque',
    SUPPRIMER: 'Supprimer du système',
  };
  const rouge = choix && ['ANNULER_A_REENCAISSER', 'ANNULER_PUIS_REUTILISER', 'ANNULER_DEFINITIVEMENT', 'SUPPRIMER'].includes(choix.Action);
  const avecDate = choix && (choix.Action in ANNULATIONS || (choix.Action === 'SUPPRIMER' && piecesEnCours.length > 0));
  const correctionValide = choix?.Action !== 'CORRIGER' || (saisie.numero.trim() && Number(saisie.idBanque) > 1 && Number(saisie.montant) > 0);

  return (
    <Modal isOpen={Boolean(idCheque)} onClose={onFermer} size="large"
      title={c ? `Chèque n° ${c.Numero}` : 'Chèque'} subtitle={c ? `${c.Banque} · ${fcfa(c.Montant)}` : undefined}>
      {chargement && !fiche && <p style={{ color: 'var(--text-muted)' }}>Chargement…</p>}
      {c && (
        <div className="gc-fiche">
          <div className="gc-resume">
            <div><span>Statut</span><StatusBadge label={s.libelle} color={s.couleur} /></div>
            <div><span>Client</span><strong>{c.Client || '-'}</strong></div>
            {c.Statut === 'ENCAISSE' && <div><span>Affecté / solde</span><strong>{fcfa(c.Affecte)} / {fcfa(c.Solde)}</strong></div>}
            {c.Statut === 'A_DEPOSER' && <div><span>Dépôt prévu</span><strong>{formatDate(c.DepotPrevuLe)}</strong></div>}
            {c.AnnuleLe && ['IMPAYE', 'REENCAISSE', 'ANNULE'].includes(c.Statut) && (
              <div><span>Annulé le</span><strong>{formatDate(c.AnnuleLe)}</strong>{c.Motif && <em>« {c.Motif} »</em>}</div>
            )}
            {c.Statut === 'IMPAYE' && <div><span>Reste à réencaisser</span><strong>{fcfa(c.ResteAReencaisser)}</strong></div>}
          </div>

          {fiche.Doublons.length > 0 && (
            <p className="correction-note gc-doublons">
              <Copy size={14} /> Même numéro au portefeuille :{' '}
              {fiche.Doublons.map((d) => `n° ${d.Numero}, ${d.Banque}, ${d.Statut.toLowerCase()}, ${fcfa(d.Montant)}`).join(' ; ')}
            </p>
          )}

          <ImagesCheque origine="prime" idObjet={idCheque} />

          <div className="form-group" style={{ marginBottom: 0 }}>
            <span className="form-label" id="gc-cas">Que s'est-il passé ?</span>
            {raisonsCommunes.map((raison) => (
              <p key={raison} className="correction-alerte gc-commune"><AlertTriangle size={16} /> {raison}</p>
            ))}
            <div className="correction-cas" role="radiogroup" aria-labelledby="gc-cas">
              {fiche.Cas.map((cas) => {
                const def = CAS[cas.Code];
                const Icone = def.icone;
                return (
                  <button key={cas.Code} type="button" role="radio" aria-checked={choix?.Code === cas.Code} disabled={Boolean(cas.Raison) || envoi}
                    title={cas.Raison || undefined}
                    className={`correction-carte${choix?.Code === cas.Code ? ' choisie' : ''}${def.danger ? ' danger' : ''}`} onClick={() => choisir(cas)}>
                    <Icone size={18} />
                    <span className="correction-carte-titre">{def.titre}</span>
                    <span className="correction-carte-texte">{EFFETS[cas.Action]}</span>
                    {cas.Raison && !raisonsCommunes.includes(cas.Raison) && <span className="gc-raison">{cas.Raison}</span>}
                  </button>
                );
              })}
            </div>
          </div>

          {choix && (
            <form key={choix.Code} className="correction-volet gc-volet" onSubmit={valider}>
              {(choix.Action in ANNULATIONS || choix.Action === 'SUPPRIMER') && quittancesEnCours.length > 0 && (
                <p className="correction-alerte" style={{ margin: 0 }}>
                  <AlertTriangle size={16} />
                  {quittancesEnCours.length === 1 ? 'La quittance' : 'Les quittances'} {quittancesEnCours.join(', ')}{' '}
                  {quittancesEnCours.length === 1 ? 'redevient' : 'redeviennent'} à encaisser.
                </p>
              )}
              {choix.Action === 'CORRIGER' && (
                <div className="correction-grille">
                  <div className="form-group">
                    <label className="form-label" htmlFor="gc-numero">N° du chèque</label>
                    <input id="gc-numero" type="text" className="form-control" required maxLength={50} value={saisie.numero}
                      onChange={(e) => champ('numero', e.target.value.replace(/[^\p{L}\p{N} \-/.]/gu, '').toUpperCase())} />
                  </div>
                  <div className="form-group">
                    <label className="form-label" htmlFor="gc-banque">Banque</label>
                    <ChoixBanque id="gc-banque" banques={banques} value={saisie.idBanque} required onChange={(id) => champ('idBanque', String(id))}
                      onBanqueCreee={onBanqueCreee} />
                  </div>
                  <div className="form-group">
                    <label className="form-label" htmlFor="gc-montant">Montant du chèque</label>
                    <AmountInput id="gc-montant" value={saisie.montant} required onChange={(v) => champ('montant', v)} />
                  </div>
                </div>
              )}
              <div className={avecDate ? 'correction-grille' : undefined}>
                <div className="form-group">
                  <label className="form-label" htmlFor="gc-motif">Motif (* requis)</label>
                  <textarea id="gc-motif" className="form-control" required rows={2} minLength={5} maxLength={200} value={saisie.motif}
                    placeholder={EXEMPLES[choix.Code]} onChange={(e) => champ('motif', e.target.value)} />
                </div>
                {avecDate && (
                  <div className="form-group">
                    <label className="form-label" htmlFor="gc-date">Date de l'annulation</label>
                    <input id="gc-date" type="date" className="form-control" required max={aujourdhui()} value={saisie.date}
                      onChange={(e) => champ('date', e.target.value)} />
                  </div>
                )}
              </div>
              <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '0.75rem' }}>
                <button type="button" className="btn btn-secondary" onClick={() => setChoix(null)}>Retour</button>
                <button type="submit" className="btn btn-primary" disabled={envoi || saisie.motif.trim().length < 5 || !correctionValide}
                  style={rouge ? { background: '#dc2626', borderColor: '#dc2626' } : undefined}>
                  {envoi ? 'Enregistrement…' : libelleBouton[choix.Action]}
                </button>
              </div>
            </form>
          )}

          <details className="correction-historique">
            <summary><History size={14} /> Historique : {fiche.Pieces.length} pièce(s), {fiche.Reencaissements.length} réencaissement(s)</summary>
            {fiche.Pieces.length > 0 && (
              <ul className="correction-pieces gc-liste">
                {fiche.Pieces.map((p) => (
                  <li key={p.IdEncaissement} className={p.Annulee ? 'annulee' : undefined}>
                    <span style={{ fontFamily: 'var(--font-mono)' }}>{p.NumeroPiece}</span>
                    <span>
                      {formatDate(p.Date)} · {p.Quittances || '-'}{p.Clients ? ` · ${p.Clients}` : ''}
                      {p.Annulee ? ' · annulée' : ''}{p.Reverse ? ' · reversée' : ''}
                    </span>
                    <strong>{fcfa(p.Montant)}</strong>
                  </li>
                ))}
              </ul>
            )}
            {fiche.Reencaissements.length > 0 && (
              <ul className="correction-pieces gc-liste">
                {fiche.Reencaissements.map((r) => (
                  <li key={r.IdEncaissement} className={r.Annulee ? 'annulee' : undefined}>
                    <span style={{ fontFamily: 'var(--font-mono)' }}>{r.NumeroPiece}</span>
                    <span>Réencaissé le {formatDate(r.Date)} · {r.Mode}{r.Reference ? ` ${r.Reference}` : ''}{r.Annulee ? ' · annulé' : ''}</span>
                    <strong>{fcfa(r.Montant)}</strong>
                  </li>
                ))}
              </ul>
            )}
            {fiche.Journal.length > 0 && (
              <ul>
                {fiche.Journal.map((j) => (
                  <li key={`${j.Date}-${j.Description}`}>
                    {formatDate(j.Date)} · {j.Description}{j.Motif ? ` (« ${j.Motif} »)` : ''}{j.Auteur ? ` - ${j.Auteur}` : ''}
                  </li>
                ))}
              </ul>
            )}
            {c.Observation && <p className="gc-observation">{c.Observation}</p>}
          </details>
        </div>
      )}
    </Modal>
  );
};

export default ChequesUtilises;
