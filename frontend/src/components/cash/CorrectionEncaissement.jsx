import React, { useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle, ArrowLeftRight, ArrowRight, Ban, CheckCircle2, CopyX, History, Loader2, PencilLine, Printer, Repeat, Search, X,
} from 'lucide-react';
import { Modal } from '../common/Modal';
import { cashApi, contractApi, settingsApi } from '../../api/endpoints';
import { useToast } from '../../context/ToastContext';
import { confirmer } from '../../utils/dialogue';
import { messageErreurApi } from '../../utils/financeUtils';
import { resteAEncaisser } from '../../utils/resteEncaissement';
import { printRecuEncaissement, printRecuReglementCommun } from '../../utils/exportUtils';
import { ouvrirApercuImpression } from '../../utils/apercuImpression';
import { ChoixBanque } from './BanqueModal';
import { MontantSaisi } from '../common/MontantSaisi';
import { ChampsReglement, champsReglementApi, manquesReglement, modesProposes, reglementVide } from './ChampsReglement';

/* =========================================================================
   CORRECTION D'UN ENCAISSEMENT SAISI PAR ERREUR (production/corrections_encaissement.py)
   Cinq cas, choisis d'un clic (les deux derniers depuis le 2026-12-16 : « annuler complètement un chèque, pas forcément réutiliser
   ce chèque », « plusieurs possibilités pour la correction ») :
   - une référence (n° de chèque, banque, émetteur, dates…) : corrigée sur place, montant et quittances inchangés ;
   - le client, la quittance ou le montant (à la baisse comme à la hausse) : la pièce est annulée et le bon encaissement enregistré
     en une fois (tout ou rien), sur une ou plusieurs quittances, avec le même moyen de paiement ou un autre ;
   - une saisie en double : la pièce est annulée, sa quittance redevient à encaisser, rien n'est à réencaisser ;
   - le moyen de paiement : les mêmes quittances sont réglées autrement ; l'ancien chèque est annulé définitivement ou gardé ;
   - tout le chèque : rendu, perdu ou saisi par erreur, toutes ses pièces sont annulées et il ne sert plus.
   L'auteur corrige sa saisie le jour même ; ensuite, un responsable (droit « Annuler un encaissement »).
   casInitial (facultatif) : cas ouvert d'emblée (« references » depuis un bordereau dont la date du chèque est à vérifier).
   ========================================================================= */

const fcfa = (v) => Math.round(Number(v) || 0).toLocaleString('fr-FR');
// Libellés des références corrigées (récapitulatif avant l'enregistrement)
const LIBELLES = {
  id_banque: 'banque', numero: 'numéro', nom_emetteur: 'émetteur', montant_initial_cheque: 'montant initial du chèque',
  date_cheque: "date d'émission", date_reception_cheque: 'date de réception', numero_bordereau: 'n° de bordereau',
  numero_recu_operateur: "reçu de l'opérateur", reference_compensation: 'référence de la compensation',
  motif_compensation: 'motif de la compensation', ordre: "ordre du règlement",
};
const dateFr = (iso) => (iso ? String(iso).slice(0, 10).split('-').reverse().join('/') : '-');
const MOTIF_MIN = 5;

const pluriel = (n, mot) => `${n} ${mot}${n > 1 ? 's' : ''}`;

// Cas proposés pour cette pièce ; « tout le chèque » seulement pour un chèque du portefeuille
const casProposes = (f) => [
  { code: 'references', cle: 'References', icone: PencilLine, titre: 'Une référence est fausse',
    texte: 'N°, banque, émetteur, dates, ordre, bordereau, reçu. Le montant et la quittance restent.' },
  { code: 'reaffectation', cle: 'Reaffectation', icone: ArrowLeftRight, titre: 'Mauvais client, quittance ou montant',
    texte: 'La pièce est annulée et le bon encaissement enregistré en une seule fois.' },
  f.Cheque
    ? { code: 'remplacement', cle: 'Remplacement', icone: Repeat, titre: 'Chèque à remplacer',
      texte: 'Les mêmes quittances sont réglées par un autre chèque, un virement ou des espèces.' }
    : { code: 'remplacement', cle: 'Remplacement', icone: Repeat, titre: 'Mauvais moyen de paiement',
      texte: 'Les mêmes quittances sont réglées autrement, en une seule fois.' },
  { code: 'annulation', cle: 'Annulation', icone: CopyX, danger: true, titre: 'Saisie en double ou sans objet',
    texte: `La pièce est annulée et sa quittance redevient à encaisser.${f.Cheque ? ' Le chèque reste utilisable.' : ''}` },
  ...(f.Cheque ? [{ code: 'cheque', cle: 'Cheque', icone: Ban, danger: true, titre: 'Annuler tout le chèque',
    texte: `Rendu, perdu ou saisi par erreur : ${f.Cheque.Pieces.length > 1 ? `ses ${f.Cheque.Pieces.length} pièces sont annulées` : 'sa pièce est annulée'} et il ne servira plus.` }] : []),
];

// Références de la pièce, dans le format du formulaire
const referencesInitiales = (f) => ({
  id_banque: String(f.References.IdBanque || 1), numero: f.References.Numero || '', nom_emetteur: f.References.NomEmetteur || '',
  montant_initial_cheque: f.Cheque ? String(Math.round(f.Cheque.MontantInitial)) : '', date_cheque: f.References.DateCheque || '',
  date_reception_cheque: f.References.DateReceptionCheque || '', numero_bordereau: f.References.NumeroBordereau || '',
  numero_recu_operateur: f.References.NumeroRecuOperateur || '', reference_compensation: f.References.ReferenceCompensation || '',
  motif_compensation: f.References.MotifCompensation || '', ordre: f.References.Ordre || 'CABINET',
});

// Moyen de paiement de la pièce, au format de ChampsReglement (réaffectation avec un moyen de paiement à corriger aussi)
const reglementInitial = (f) => ({
  idMode: String(f.IdMode), idBanque: String(f.References.IdBanque || ''), numero: f.References.Numero || '',
  montantInitialCheque: f.Cheque ? String(Math.round(f.Cheque.MontantInitial)) : '', numeroBordereau: f.References.NumeroBordereau || '',
  numeroRecuOperateur: f.References.NumeroRecuOperateur || '', referenceCompensation: f.References.ReferenceCompensation || '',
  // Espèces : leur ordre (la compagnie) ne vaut pas pour un chèque ou un virement, il reste à choisir
  motifCompensation: f.References.MotifCompensation || '', ordre: f.CodeMode === 'ESP' ? '' : (f.References.Ordre || ''), dateCheque: f.References.DateCheque || '',
  dateReceptionCheque: f.References.DateReceptionCheque || '', nomEmetteur: f.References.NomEmetteur || '',
});

// Quittances de la pièce, une fois chacune : montant de la pièce, et jusqu'où il peut monter (le reste dû s'y ajoute)
const quittancesDeLaPiece = (f) => {
  const parNumero = new Map();
  f.Quittances.forEach((qt) => {
    const deja = parNumero.get(qt.Numero);
    if (deja) { deja.reglee += qt.Montant; deja.max += qt.Montant; } else {
      parNumero.set(qt.Numero, { numero: qt.Numero, police: qt.Police, client: qt.Client, reglee: qt.Montant, max: qt.Montant + (Number(qt.ResteDu) || 0), propre: true });
    }
  });
  return [...parNumero.values()];
};

const arrondi = (v) => Math.round((Number(v) || 0) * 100) / 100;

const Champ = ({ libelle, avant, modifie, children }) => (
  <div className="form-group" style={{ margin: 0 }}>
    <label className="form-label" style={{ display: 'flex', justifyContent: 'space-between', gap: '0.5rem' }}>
      <span>{libelle}</span>
      {modifie && <span style={{ color: 'var(--accent-amber)', fontWeight: 600, fontSize: '0.72rem' }}>avant : {avant || 'vide'}</span>}
    </label>
    {children}
  </div>
);

// Pièces réglées par le chèque, annulées avec lui
const ListePieces = ({ pieces }) => (
  <ul className="correction-pieces">
    {pieces.map((p) => (
      <li key={p.IdEncaissement}>
        <strong>{p.NumeroPiece}</strong>
        <span className="correction-muet">{[dateFr(p.Date), p.Clients].filter(Boolean).join(' - ')}</span>
        <strong>{fcfa(p.Montant)} F</strong>
      </li>
    ))}
  </ul>
);

export const CorrectionEncaissement = ({ idEncaissement, onClose, onCorrige, casInitial = '' }) => {
  const { success, error: toastError } = useToast();
  const [fiche, setFiche] = useState(null);
  const [erreur, setErreur] = useState('');
  const [cas, setCas] = useState('');
  const [motif, setMotif] = useState('');
  const [refs, setRefs] = useState(null);
  const [banques, setBanques] = useState([]);
  const [modes, setModes] = useState([]);
  const [contrats, setContrats] = useState(null);
  const [recherche, setRecherche] = useState('');
  // Bonnes quittances : [{ numero, police, client, max, propre, montant }], montant en chaîne (champ de saisie)
  const [choix, setChoix] = useState([]);
  const [autreMoyen, setAutreMoyen] = useState(false);
  const [reglement, setReglement] = useState(null);
  const [chequeSaisi, setChequeSaisi] = useState(null);
  // Sort de l'ancien chèque quand il est remplacé : '' (à choisir), ANNULER, GARDER
  const [ancienCheque, setAncienCheque] = useState('');
  const [envoi, setEnvoi] = useState(false);
  const [resultat, setResultat] = useState(null);

  useEffect(() => {
    if (!idEncaissement) return undefined;
    let actif = true;
    setFiche(null); setErreur(''); setCas(''); setMotif(''); setResultat(null);
    cashApi.ficheCorrection(idEncaissement)
      .then((f) => {
        if (!actif) return;
        setFiche(f);
        setRefs(referencesInitiales(f));
        const voulu = casProposes(f).find((c) => c.code === casInitial);
        ouvrirCas(voulu && !f.Refus[voulu.cle] ? voulu.code : '', f);
      })
      .catch((err) => { if (actif) setErreur(messageErreurApi(err)); });
    Promise.all([settingsApi.getBanques(), settingsApi.getModesEncaissement()])
      .then(([b, m]) => { if (actif) { setBanques(Array.isArray(b) ? b : []); setModes(modesProposes(m)); } })
      .catch(() => {});
    return () => { actif = false; };
  }, [idEncaissement]);

  // Quittances à encaisser, chargées au premier besoin (réaffectation) ; les quittances de la pièce d'abord (autre montant)
  useEffect(() => {
    if (cas !== 'reaffectation' || contrats) return;
    contractApi.getContracts({ a_encaisser: 1 })
      .then((liste) => setContrats(Array.isArray(liste) ? liste : []))
      .catch((err) => { setContrats([]); toastError(`Quittances à encaisser non chargées : ${messageErreurApi(err)}`); });
  }, [cas, contrats]); // eslint-disable-line react-hooks/exhaustive-deps

  const propositions = useMemo(() => {
    if (!fiche) return [];
    const propres = quittancesDeLaPiece(fiche);
    const vus = new Set(propres.map((p) => p.numero));
    const autres = (contrats || []).map((c) => {
      const numero = c.raw?.idquittance?.numeroquittance || '';
      const due = Number(c.raw?.idquittance?.primettc ?? c.prime_totale) || 0;
      return { numero, police: c.numeropolice, client: c.client_nom, max: resteAEncaisser(due, c.montant_encaisse), propre: false };
    }).filter((p) => p.numero && p.max > 0 && !vus.has(p.numero));
    const q = recherche.trim().toLowerCase();
    const trouve = (p) => !q || [p.numero, p.police, p.client].some((v) => String(v || '').toLowerCase().includes(q));
    const prises = new Set(choix.map((c) => c.numero));
    return [...propres.filter(trouve), ...(q.length >= 2 ? autres.filter(trouve).slice(0, 8) : [])].filter((p) => !prises.has(p.numero));
  }, [fiche, contrats, recherche, choix]);

  // Remplacement : le nouveau moyen de paiement part vide, rien de l'ancien n'est repris d'office
  function ouvrirCas(code, f = fiche) {
    setCas(code);
    setChoix([]);
    setRecherche('');
    setAutreMoyen(false);
    setAncienCheque('');
    setChequeSaisi(null);
    setReglement(code === 'remplacement' ? reglementVide(f.References.NomEmetteur || '') : reglementInitial(f));
  }

  // Quittance ajoutée : ce qui reste à répartir du montant de la pièce, sans dépasser ce qu'elle doit
  const ajouterQuittance = (p) => {
    const reparti = choix.reduce((s, c) => s + (Number(c.montant) || 0), 0);
    const montant = arrondi(Math.min(p.max, Math.max(fiche.Montant - reparti, 0)));
    setChoix((liste) => [...liste, { ...p, montant: montant > 0 ? String(montant) : '' }]);
    setRecherche('');
  };
  const changerMontant = (numero, n) => setChoix((liste) => liste.map((c) => (c.numero === numero ? { ...c, montant: n === null ? '' : String(n) } : c)));
  const erreurMontant = (c) => (!(Number(c.montant) > 0) ? 'Montant à saisir' : Number(c.montant) > c.max + 0.001 ? `Au plus ${fcfa(c.max)} F` : '');

  if (!idEncaissement) return null;
  const refus = fiche?.Refus || {};
  const motifValide = motif.trim().length >= MOTIF_MIN;
  const bancaire = fiche?.Bancaire;
  const cheque = fiche?.CodeMode === 'CHQ';
  const initiales = fiche ? referencesInitiales(fiche) : {};
  const modifies = refs ? Object.keys(refs).filter((k) => String(refs[k] ?? '') !== String(initiales[k] ?? '')) : [];
  const changer = (cle) => (e) => setRefs((r) => ({ ...r, [cle]: e.target.value }));
  const champ = (cle) => ({ value: refs?.[cle] ?? '', onChange: changer(cle), className: 'form-control' });
  const modeChoisi = modes.find((m) => String(m.idmodeencaissement) === String(reglement?.idMode));
  const pieces = fiche?.Cheque?.Pieces || [];
  // L'ancien chèque part avec toutes ses pièces : annulé en entier, ou remplacé et déclaré sans valeur
  const toutLeCheque = cas === 'cheque' || (cas === 'remplacement' && ancienCheque === 'ANNULER');
  const piecesAnnulees = toutLeCheque ? pieces : [];
  const totalPieces = piecesAnnulees.reduce((s, p) => s + p.Montant, 0);
  const totalChoix = arrondi(choix.reduce((s, c) => s + (Number(c.montant) || 0), 0));
  // Ce que le nouvel encaissement réglera
  const montantNouveau = cas === 'remplacement' ? (toutLeCheque ? totalPieces : fiche?.Montant || 0) : totalChoix;
  const libelleBanque = (id) => banques.find((b) => String(b.idbanque ?? b.IdBanque ?? b.id) === String(id))?.libelle || '';

  const terminer = (r, message) => {
    setResultat(r);
    success(message);
    onCorrige?.(r);
  };

  const corrigerReferences = async () => {
    setEnvoi(true);
    try {
      const donnees = { motif: motif.trim() };
      modifies.forEach((k) => { donnees[k] = refs[k]; });
      const r = await cashApi.corrigerReferences(fiche.IdEncaissement, donnees);
      terminer(r, r.Message);
    } catch (err) {
      toastError(messageErreurApi(err));
    } finally {
      setEnvoi(false);
    }
  };

  const annuler = async () => {
    const numeroCheque = fiche.Cheque?.Numero;
    const libelleMode = String(modeChoisi?.libellemodepaiement || '').trim().toLowerCase();
    const redeviennent = fiche.Quittances.length > 1 ? 'ses quittances redeviennent' : 'sa quittance redevient';
    const question = {
      reaffectation: {
        ton: 'attention', titre: `Annuler la pièce ${fiche.NumeroPiece} et la réaffecter ?`, confirmer: 'Annuler et réaffecter',
        message: `La pièce de ${fcfa(fiche.Montant)} F est contre-passée, puis ${fcfa(totalChoix)} F sont encaissés sur ${choix.map((c) => `la quittance ${c.numero} (${c.client || c.police})`).join(', ')}. Si ce nouvel encaissement est refusé, rien n'est annulé.`,
      },
      remplacement: {
        ton: 'attention', titre: numeroCheque ? `Remplacer le chèque n° ${numeroCheque} ?` : `Remplacer le règlement de la pièce ${fiche.NumeroPiece} ?`, confirmer: 'Remplacer',
        message: `${toutLeCheque && pieces.length > 1 ? `Ses ${pieces.length} pièces sont contre-passées` : `La pièce ${fiche.NumeroPiece} est contre-passée`}, puis ${fcfa(montantNouveau)} F sont encaissés par ${libelleMode}${toutLeCheque ? " ; l'ancien chèque ne servira plus" : ''}. Si ce nouvel encaissement est refusé, rien n'est annulé.`,
      },
      cheque: {
        ton: 'danger', titre: `Annuler définitivement le chèque n° ${numeroCheque} ?`, confirmer: 'Annuler tout le chèque',
        message: `${pieces.length > 1 ? `Ses ${pieces.length} pièces, ${fcfa(totalPieces)} F au total, sont contre-passées et leurs quittances redeviennent` : `Sa pièce de ${fcfa(totalPieces)} F est contre-passée et ${redeviennent}`} à encaisser. Le chèque ne servira plus.`,
      },
      annulation: {
        ton: 'danger', titre: `Annuler la pièce ${fiche.NumeroPiece} ?`, confirmer: 'Annuler la pièce',
        message: `La pièce de ${fcfa(fiche.Montant)} F est contre-passée et ${redeviennent} à encaisser${fiche.Cheque ? ' ; le chèque reste utilisable' : ''}.`,
      },
    }[cas];
    if (!(await confirmer(question))) return;
    setEnvoi(true);
    try {
      const donnees = { motif: motif.trim(), cas: cas.toUpperCase() };
      if (cas === 'reaffectation') {
        donnees.reaffectation = { liste_quittance: choix.map((c) => ({ numero_quittance: c.numero, montant_encaissement: Number(c.montant) })) };
        if (autreMoyen) donnees.reaffectation.instrument = champsReglementApi(reglement, modeChoisi);
      }
      if (cas === 'remplacement') {
        donnees.remplacement = { instrument: champsReglementApi(reglement, modeChoisi), ...(fiche.Cheque ? { ancien_cheque: ancienCheque } : {}) };
      }
      const r = await cashApi.annulerEncaissement(fiche.IdEncaissement, donnees);
      terminer(r, r.Message);
    } catch (err) {
      toastError(messageErreurApi(err));
    } finally {
      setEnvoi(false);
    }
  };

  const imprimerNouveauRecu = async () => {
    const fenetre = ouvrirApercuImpression();
    if (resultat.Nouveau.NombreQuittances > 1) await printRecuReglementCommun(resultat.Nouveau.IdEncaissement, fenetre);
    else await printRecuEncaissement(resultat.Nouveau.IdDetailEncaissement, fenetre);
  };

  // Mêmes quittances, mêmes montants, même moyen de paiement : la réaffectation ne changerait rien
  const propres = fiche ? quittancesDeLaPiece(fiche) : [];
  const sansEffet = cas === 'reaffectation' && !autreMoyen && choix.length > 0 && choix.length === propres.length
    && choix.every((c) => c.propre && arrondi(c.montant) === arrondi(c.reglee));
  // Même chèque : la pièce annulée lui rend son montant, qui s'ajoute à son solde
  const disponibleMemeCheque = cas === 'reaffectation' && !autreMoyen && fiche?.Cheque ? arrondi(fiche.Cheque.SoldeDisponible + fiche.Montant) : null;
  const chequeInsuffisant = disponibleMemeCheque !== null && totalChoix > disponibleMemeCheque + 0.001;
  const nouveauMoyen = cas === 'remplacement' || (cas === 'reaffectation' && autreMoyen);
  const manques = nouveauMoyen && reglement ? manquesReglement(reglement, modeChoisi, chequeSaisi, montantNouveau) : [];
  // La date d'émission figure sur le bordereau remis à la compagnie
  const dateManquante = cas === 'references' && cheque && !refs?.date_cheque && refs?.ordre === 'COMPAGNIE'
    && (modifies.includes('ordre') || modifies.includes('date_cheque'));
  const pret = motifValide && !envoi && manques.length === 0 && (
    (cas === 'references' && modifies.length > 0 && !dateManquante)
    || (cas === 'reaffectation' && choix.length > 0 && !choix.some(erreurMontant) && !sansEffet && !chequeInsuffisant)
    || (cas === 'remplacement' && (!fiche?.Cheque || Boolean(ancienCheque)))
    || cas === 'cheque' || cas === 'annulation');
  const bouton = {
    references: 'Enregistrer la correction', reaffectation: 'Annuler et réaffecter', remplacement: 'Remplacer le règlement', cheque: 'Annuler tout le chèque',
    annulation: 'Annuler la pièce',
  }[cas];

  return (
    <Modal isOpen={Boolean(idEncaissement)} onClose={onClose} title={fiche ? `Corriger la pièce ${fiche.NumeroPiece}` : "Corriger l'encaissement"}
      subtitle="Choisissez ce qui est faux : la correction est gardée au journal, avec son motif" maxWidth="860px">
      {erreur && <div className="correction-alerte"><AlertTriangle size={16} /> {erreur}</div>}
      {!fiche && !erreur && <div style={{ color: 'var(--text-muted)', display: 'flex', gap: 8 }}><Loader2 size={16} className="spin" /> Lecture de la pièce…</div>}

      {fiche && resultat && (
        <div className="correction-resultat">
          <CheckCircle2 size={34} color="var(--accent-emerald)" />
          <div style={{ fontWeight: 800 }}>{resultat.Message}</div>
          <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap', justifyContent: 'center' }}>
            {resultat.Nouveau && (
              <button type="button" className="btn btn-primary" onClick={imprimerNouveauRecu}><Printer size={15} /> Imprimer le nouveau reçu</button>
            )}
            {cas === 'references' && fiche.Quittances[0] && (
              <button type="button" className="btn btn-secondary"
                onClick={() => printRecuEncaissement(fiche.Quittances[0].IdDetailEncaissement, ouvrirApercuImpression())}>
                <Printer size={15} /> Réimprimer le reçu corrigé
              </button>
            )}
            <button type="button" className="btn btn-secondary" onClick={onClose}>Fermer</button>
          </div>
        </div>
      )}

      {fiche && !resultat && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
          {/* La pièce telle qu'enregistrée */}
          <div className="correction-piece">
            <div>
              <div className="correction-piece-montant">{fcfa(fiche.Montant)} F</div>
              <div>{fiche.Mode}{fiche.Reference ? ` - ${fiche.Reference}` : ''}{fiche.References.Banque && bancaire ? ` - ${fiche.References.Banque}` : ''}</div>
              <div className="correction-muet">
                Saisie le {dateFr(fiche.DateSaisie)}{fiche.Heure ? ` à ${fiche.Heure}` : ''}{fiche.Operateur ? ` par ${fiche.Operateur}` : ''}
              </div>
            </div>
            <div style={{ flex: '1 1 260px' }}>
              {fiche.Quittances.map((qt) => (
                <div key={qt.IdDetailEncaissement} className="correction-quittance">
                  <strong>{qt.Client || '-'}</strong>
                  <span className="correction-muet">Police {qt.Police} - quittance {qt.Numero}</span>
                  <span>{fcfa(qt.Montant)} F</span>
                </div>
              ))}
              {fiche.Cheque && (
                <div className="correction-muet" style={{ marginTop: 4 }}>
                  Chèque : montant initial {fcfa(fiche.Cheque.MontantInitial)} F, disponible {fcfa(fiche.Cheque.SoldeDisponible)} F
                  {fiche.Cheque.AutresPieces ? `, règle aussi ${pluriel(fiche.Cheque.AutresPieces, 'autre')} ${fiche.Cheque.AutresPieces > 1 ? 'pièces' : 'pièce'}` : ''}
                </div>
              )}
            </div>
          </div>

          {/* Que faut-il corriger ? */}
          <div className="correction-cas" role="radiogroup" aria-label="Que faut-il corriger ?">
            {casProposes(fiche).map((c) => {
              const raison = refus[c.cle];
              const Icone = c.icone;
              return (
                <button key={c.code} type="button" role="radio" aria-checked={cas === c.code} disabled={Boolean(raison)}
                  className={`correction-carte${cas === c.code ? ' choisie' : ''}${c.danger ? ' danger' : ''}`}
                  onClick={() => ouvrirCas(c.code)} title={raison || undefined}>
                  <Icone size={20} />
                  <span className="correction-carte-titre">{c.titre}</span>
                  <span className="correction-carte-texte">{raison || c.texte}</span>
                </button>
              );
            })}
          </div>

          {/* 1. Références */}
          {cas === 'references' && refs && (
            <div className="correction-volet">
              <div className="correction-grille">
                {bancaire && (
                  <Champ libelle="Banque" avant={fiche.References.Banque} modifie={modifies.includes('id_banque')}>
                    <ChoixBanque banques={banques} value={refs.id_banque} onChange={(v) => setRefs((r) => ({ ...r, id_banque: String(v?.target ? v.target.value : v) }))}
                      onBanqueCreee={(b) => setBanques((l) => [...l, b])} />
                  </Champ>
                )}
                {bancaire && (
                  <Champ libelle={cheque ? 'Numéro du chèque' : fiche.CodeMode === 'VIR' ? 'Numéro de virement' : 'Numéro de traite'}
                    avant={fiche.References.Numero} modifie={modifies.includes('numero')}>
                    <input {...champ('numero')} maxLength={50} />
                  </Champ>
                )}
                {cheque && fiche.Cheque && (
                  <Champ libelle="Montant initial du chèque" avant={fcfa(fiche.Cheque.MontantInitial)} modifie={modifies.includes('montant_initial_cheque')}>
                    <MontantSaisi suffixe="F" value={refs?.montant_initial_cheque ?? ''}
                      onChange={(n) => setRefs((r) => ({ ...r, montant_initial_cheque: n === null ? '' : String(n) }))} />
                  </Champ>
                )}
                {cheque && (
                  <Champ libelle="Date d'émission du chèque" avant={dateFr(fiche.References.DateCheque)} modifie={modifies.includes('date_cheque')}>
                    <input {...champ('date_cheque')} type="date" />
                  </Champ>
                )}
                {cheque && (
                  <Champ libelle="Date de réception du chèque" avant={dateFr(fiche.References.DateReceptionCheque)} modifie={modifies.includes('date_reception_cheque')}>
                    <input {...champ('date_reception_cheque')} type="date" max={fiche.DateSaisie} />
                  </Champ>
                )}
                {fiche.CodeMode === 'ESP' && (
                  <Champ libelle="Numéro de bordereau" avant={fiche.References.NumeroBordereau} modifie={modifies.includes('numero_bordereau')}>
                    <input {...champ('numero_bordereau')} maxLength={50} />
                  </Champ>
                )}
                {fiche.CodeMode === 'PYM' && (
                  <Champ libelle="Reçu de l'opérateur" avant={fiche.References.NumeroRecuOperateur} modifie={modifies.includes('numero_recu_operateur')}>
                    <input {...champ('numero_recu_operateur')} maxLength={50} />
                  </Champ>
                )}
                {fiche.Compensation && (
                  <>
                    <Champ libelle="Référence de la compensation" avant={fiche.References.ReferenceCompensation} modifie={modifies.includes('reference_compensation')}>
                      <input {...champ('reference_compensation')} maxLength={50} />
                    </Champ>
                    <Champ libelle="Motif de la compensation" avant={fiche.References.MotifCompensation} modifie={modifies.includes('motif_compensation')}>
                      <input {...champ('motif_compensation')} maxLength={255} />
                    </Champ>
                  </>
                )}
                {bancaire && !/^a la compagnie$/i.test(fiche.Mode.trim()) && (
                  <Champ libelle="À l'ordre de" avant={fiche.References.Ordre === 'COMPAGNIE' ? 'la compagnie' : 'du cabinet'} modifie={modifies.includes('ordre')}>
                    <select {...champ('ordre')}>
                      <option value="CABINET">Du cabinet</option>
                      <option value="COMPAGNIE">De la compagnie</option>
                    </select>
                  </Champ>
                )}
                <Champ libelle="Nom de l'émetteur" avant={fiche.References.NomEmetteur} modifie={modifies.includes('nom_emetteur')}>
                  <input {...champ('nom_emetteur')} maxLength={50} />
                </Champ>
              </div>
              {fiche.Cheque?.AutresPieces > 0 && ['numero', 'id_banque', 'date_cheque'].some((c) => modifies.includes(c)) && (
                <p className="correction-note">
                  N°, banque et date d'émission sont ceux du chèque : corrigés aussi sur {fiche.Cheque.AutresPieces > 1 ? `les ${fiche.Cheque.AutresPieces} autres pièces qu'il règle` : "l'autre pièce qu'il règle"}.
                </p>
              )}
              {dateManquante && <p className="correction-alerte" style={{ margin: 0 }}>Date d'émission du chèque à renseigner : elle figure sur le bordereau remis à la compagnie.</p>}
              {modifies.length > 0 && (
                <p className="correction-note">
                  {modifies.length} correction{modifies.length > 1 ? 's' : ''} : {modifies.map((k) => (k === 'id_banque' ? `banque ${libelleBanque(refs.id_banque)}` : LIBELLES[k] || k)).join(', ')}.
                </p>
              )}
            </div>
          )}

          {/* 2. Annuler et réaffecter */}
          {cas === 'reaffectation' && (
            <div className="correction-volet">
              {choix.length > 0 && (
                <>
                  <span className="form-label" style={{ margin: 0 }}>{choix.length > 1 ? 'Bonnes quittances' : 'Bonne quittance'}</span>
                  <ul className="correction-choisies">
                    {choix.map((c) => {
                      const probleme = erreurMontant(c);
                      return (
                        <li key={c.numero} className={`correction-choisie${probleme ? ' en-erreur' : ''}`}>
                          <div>
                            <strong>{c.client || '-'}</strong>
                            <span className="correction-muet">Police {c.police} - quittance {c.numero} - jusqu'à {fcfa(c.max)} F</span>
                          </div>
                          <div className="champ-montant">
                            <MontantSaisi suffixe="F" value={c.montant} aria-label={`Montant à encaisser sur la quittance ${c.numero}`} aria-invalid={Boolean(probleme) || undefined}
                              onChange={(n) => changerMontant(c.numero, n)} />
                          </div>
                          <button type="button" className="correction-retirer" aria-label={`Retirer la quittance ${c.numero}`} title="Retirer"
                            onClick={() => setChoix((liste) => liste.filter((x) => x.numero !== c.numero))}><X size={16} /></button>
                          {probleme && <span className="erreur">{probleme}</span>}
                        </li>
                      );
                    })}
                  </ul>
                </>
              )}
              <label className="form-label" htmlFor="correction-recherche">{choix.length ? 'Ajouter une quittance' : 'Bonne quittance'}</label>
              <div style={{ position: 'relative' }}>
                <Search size={15} style={{ position: 'absolute', left: 10, top: '50%', transform: 'translateY(-50%)', color: 'var(--text-muted)' }} />
                <input id="correction-recherche" className="form-control" style={{ paddingLeft: '2rem' }} value={recherche} autoFocus
                  onChange={(e) => setRecherche(e.target.value)} placeholder="Client, police ou n° de quittance à encaisser" />
              </div>
              {contrats === null && <div className="correction-muet"><Loader2 size={13} className="spin" /> Chargement des quittances à encaisser…</div>}
              <div className="correction-propositions">
                {propositions.map((p) => (
                  <button key={p.numero} type="button" className="correction-proposition" onClick={() => ajouterQuittance(p)}>
                    <strong>{p.client || '-'}</strong>
                    <span className="correction-muet">Police {p.police} - quittance {p.numero}{p.propre ? ' - même quittance, autre montant' : ''}</span>
                    <span>{p.propre ? `jusqu'à ${fcfa(p.max)} F` : `reste ${fcfa(p.max)} F`}</span>
                  </button>
                ))}
                {recherche.trim().length >= 2 && contrats && !propositions.some((p) => !p.propre) && (
                  <div className="correction-muet">Aucune quittance à encaisser ne correspond.</div>
                )}
              </div>
              {choix.length > 0 && (
                <>
                  {sansEffet && (
                    <p className="correction-note">Même quittance, même montant : choisissez une autre quittance, changez le montant ou corrigez le moyen de paiement.</p>
                  )}
                  {chequeInsuffisant && (
                    <p className="correction-alerte" style={{ margin: 0 }}>Le chèque ne couvre pas ce total : {fcfa(disponibleMemeCheque)} F disponibles pour {fcfa(totalChoix)} F.</p>
                  )}
                  <div className="correction-avant-apres">
                    <div><span className="correction-muet">Avant</span><strong>{fiche.Quittances.map((qt) => qt.Client || qt.Numero).join(', ')}</strong><span>{fcfa(fiche.Montant)} F</span></div>
                    <ArrowRight size={18} />
                    <div><span className="correction-muet">Après</span><strong>{choix.map((c) => c.client || c.numero).join(', ')}</strong><span>{fcfa(totalChoix)} F</span></div>
                  </div>
                  <label className="correction-case">
                    <input type="checkbox" checked={autreMoyen} onChange={(e) => setAutreMoyen(e.target.checked)} />
                    Le moyen de paiement était aussi erroné (mode, chèque, banque…)
                  </label>
                  {autreMoyen && reglement && (
                    <ChampsReglement modes={modes} banques={banques} valeurs={reglement} montantAEncaisser={totalChoix} sauf={fiche.IdEncaissement} onCheque={setChequeSaisi}
                      onChange={(c, v) => setReglement((r) => ({ ...r, [c]: v }))} onBanqueCreee={(b) => setBanques((l) => [...l, b])} />
                  )}
                  {fiche.Cheque && !autreMoyen && !chequeInsuffisant && !sansEffet && (
                    <p className="correction-note">Même chèque : il est d'abord libéré de {fcfa(fiche.Montant)} F, puis règle {choix.length > 1 ? 'les bonnes quittances' : 'la bonne quittance'}.</p>
                  )}
                </>
              )}
            </div>
          )}

          {/* 3. Remplacer le moyen de paiement */}
          {cas === 'remplacement' && reglement && (
            <div className="correction-volet">
              {fiche.Cheque && (
                <div>
                  <span className="form-label" id="ancien-cheque">L'ancien chèque n° {fiche.Cheque.Numero}</span>
                  <div className="guichet-ordre" role="radiogroup" aria-labelledby="ancien-cheque">
                    {[['ANNULER', 'Annulé définitivement'], ['GARDER', 'Toujours utilisable']].map(([code, libelle]) => (
                      <button key={code} type="button" role="radio" aria-checked={ancienCheque === code} className={ancienCheque === code ? 'choisi' : ''}
                        disabled={code === 'ANNULER' && Boolean(refus.Cheque)} title={code === 'ANNULER' ? refus.Cheque || undefined : undefined}
                        onClick={() => setAncienCheque(code)}>{libelle}</button>
                    ))}
                  </div>
                  {refus.Cheque && <p className="correction-muet" style={{ margin: '0.35rem 0 0' }}>{refus.Cheque}</p>}
                </div>
              )}
              {piecesAnnulees.length > 1 && (
                <>
                  <span className="form-label" style={{ margin: 0 }}>Ses {piecesAnnulees.length} pièces, reprises par le nouveau règlement</span>
                  <ListePieces pieces={piecesAnnulees} />
                </>
              )}
              <div className="correction-avant-apres">
                <div><span className="correction-muet">Avant</span><strong>{fiche.Mode}</strong><span>{fiche.Reference || '-'}</span></div>
                <ArrowRight size={18} />
                <div><span className="correction-muet">Après</span><strong>{String(modeChoisi?.libellemodepaiement || '').trim() || 'À choisir'}</strong><span>{fcfa(montantNouveau)} F</span></div>
              </div>
              <ChampsReglement modes={modes} banques={banques} valeurs={reglement} montantAEncaisser={montantNouveau} onCheque={setChequeSaisi}
                onChange={(c, v) => setReglement((r) => ({ ...r, [c]: v }))} onBanqueCreee={(b) => setBanques((l) => [...l, b])} />
            </div>
          )}

          {/* 4. Annuler tout le chèque */}
          {cas === 'cheque' && (
            <div className="correction-volet">
              <span className="form-label" style={{ margin: 0 }}>{pieces.length > 1 ? `Pièces annulées, ${fcfa(totalPieces)} F` : 'Pièce annulée'}</span>
              <ListePieces pieces={pieces} />
              <p className="correction-note">Les quittances réglées redeviennent à encaisser. Le chèque n° {fiche.Cheque.Numero} reste visible au Portefeuille des règlements et ne peut plus rien régler.</p>
            </div>
          )}

          {/* 5. Annuler la pièce */}
          {cas === 'annulation' && (
            <div className="correction-volet">
              <ul className="correction-liste">
                <li>La pièce {fiche.NumeroPiece} est contre-passée (ligne négative) et reste visible, barrée, dans l'état des encaissements.</li>
                <li>{fiche.Quittances.length > 1 ? 'Ses quittances redeviennent' : 'Sa quittance redevient'} à encaisser.</li>
                {fiche.Cheque && <li>Le chèque est libéré de {fcfa(fiche.Montant)} F et reste utilisable.</li>}
                {!fiche.Cheque && <li>Si l'argent a réellement été rendu au client, passez plutôt par le Portefeuille des règlements.</li>}
              </ul>
            </div>
          )}

          {cas && (
            <div className="correction-volet" style={{ animationDelay: '60ms' }}>
              <label className="form-label" htmlFor="correction-motif">Motif de la correction (obligatoire)</label>
              <textarea id="correction-motif" className="form-control" rows={2} value={motif} maxLength={200}
                onChange={(e) => setMotif(e.target.value)} placeholder={cas === 'cheque' ? 'Ex. : chèque rendu au client' : 'Ex. : chèque saisi sur le mauvais client'} />
              {manques.length > 0 && <p className="correction-muet" style={{ margin: 0 }}>Reste à saisir : {manques.join(', ')}.</p>}
              <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '0.6rem', marginTop: '0.8rem', flexWrap: 'wrap' }}>
                <button type="button" className="btn btn-secondary" onClick={onClose}>Fermer</button>
                <button type="button" className={`btn ${['annulation', 'cheque'].includes(cas) ? 'btn-danger' : 'btn-primary'}`} disabled={!pret}
                  onClick={cas === 'references' ? corrigerReferences : annuler} style={{ display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
                  {envoi && <Loader2 size={15} className="spin" />}
                  {bouton}
                </button>
              </div>
            </div>
          )}

          {fiche.Historique?.length > 0 && (
            <details className="correction-historique">
              <summary><History size={14} /> Corrections déjà faites ({fiche.Historique.length})</summary>
              <ul>
                {fiche.Historique.map((h) => (
                  <li key={`${h.Date}-${h.Description}`}>
                    <span className="correction-muet">{dateFr(h.Date)} {String(h.Date).slice(11, 16)} - {h.Auteur}</span> {h.Description}
                    {h.Motif ? <em> ({h.Motif})</em> : null}
                  </li>
                ))}
              </ul>
            </details>
          )}
        </div>
      )}
    </Modal>
  );
};

export default CorrectionEncaissement;
