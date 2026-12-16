import React, { useEffect, useRef, useState } from 'react';
import { Ban, RotateCcw } from 'lucide-react';
import { cashApi } from '../../api/endpoints';
import { ChoixBanque } from './BanqueModal';
import { MontantSaisi } from '../common/MontantSaisi';
import { aujourdhui, dateFr } from '../../utils/financeUtils';
import { nomCabinet } from '../../utils/parametrage';

// Champs du mode de règlement d'un encaissement, communs à l'encaissement des primes et au
// réencaissement d'un chèque impayé. Chaque mode n'affiche que ce qui le concerne :
//   Espèces : n° de bordereau ; Chèque / Virement / Traite : banque et numéro (le montant
//   initial seulement pour un chèque, qui entre au portefeuille) ; Paiement mobile : n° du
//   reçu de l'opérateur ; Compensation : référence et motif.
// Dates : chèque = date d'émission (celle qui figure sur le bordereau remis à la compagnie : obligatoire à son ordre, reprise
// et verrouillée quand le chèque est déjà enregistré) puis date de réception au cabinet (obligatoire, au plus tard
// aujourd'hui) ; tous les modes = date de saisie, toujours la date du jour, non modifiable.
// Chèque, virement ou traite : à l'ordre du cabinet (reversé ensuite par son chèque : bordereau de reversement de
// prime) ou de la compagnie (transmis tel quel : bordereau de réclamation de commission). Espèces : toujours
// directement au bordereau de réclamation de commission, sans reversement ni versement au compte de la compagnie
// (demande du 2026-10-20) ; le serveur applique la même règle.

// « Report d'encaissement » n'est pas un mode de paiement proposé à la caisse
export const modesProposes = (listeModes) => {
  const ordre = (m) => Number(m.ordreaffichage) || 99;
  return (Array.isArray(listeModes) ? listeModes : [])
    .filter((m) => !/report d.?encaissement/i.test(m.libellemodepaiement || ''))
    .sort((a, b) => ordre(a) - ordre(b));
};

// Nature du mode choisi (stdmodeencaissement.abregereglement, banque, compensation)
export const natureMode = (mode) => {
  const abrege = String(mode?.abregereglement || '').trim().toUpperCase();
  return {
    especes: abrege === 'ESP',
    cheque: abrege === 'CHQ',
    mobile: abrege === 'PYM',
    bancaire: Boolean(mode?.banque),
    compensation: Boolean(mode?.compensation),
    // Mode d'URANUS « A la compagnie » : chèque du client toujours à l'ordre de la compagnie
    aLaCompagnie: /^a la compagnie$/i.test(String(mode?.libellemodepaiement || '').trim()),
    libelleNumero: abrege === 'VIR' ? 'Numéro de virement' : abrege === 'TRT' ? 'Numéro de traite' : 'Numéro du chèque',
  };
};

// Guichet « Encaissement des Primes » (demande du 2026-11-25) : seuls les modes qui font entrer une prime. Les annulations,
// contreparties, décaissements et réencaissements de prime mal affectée passent par « Corriger » et le Portefeuille des
// règlements ; « A la compagnie » se fait par Chèque avec « À l'ordre de : la compagnie » (un seul chemin pour un même cas) ;
// « CMP Prime / Ristourne » par l'écran des ristournes, qui équilibre la compensation.
// Quatre modes courants en tuiles, les autres dans « Autre mode ».
const MODES_PRINCIPAUX = ['ESP', 'CHQ', 'VIR', 'PYM'];
export const modesGuichet = (listeModes) => {
  const abrege = (m) => String(m?.abregereglement || '').trim().toUpperCase();
  const libelle = (m) => String(m?.libellemodepaiement || '').trim();
  const permis = modesProposes(listeModes).filter((m) => !['RER', 'ANL', 'CPA', 'DMA', 'PMA'].includes(abrege(m))
    && !/d.caissement|r.encaissement|^a la compagnie$|ristourne/i.test(libelle(m)));
  const principaux = MODES_PRINCIPAUX
    .map((code) => permis.filter((m) => abrege(m) === code && !/ppa/i.test(libelle(m)))
      .sort((a, b) => a.idmodeencaissement - b.idmodeencaissement)[0])
    .filter(Boolean);
  return { principaux, autres: permis.filter((m) => !principaux.includes(m)) };
};

// Chèque déjà au portefeuille, cherché par banque et numéro (GET /api/cheques/statut/) : son montant initial est repris
// (onMontantInitial) ; vidé si le numéro saisi ne correspond plus à ce chèque. Saisi sous une autre forme (espaces, casse),
// le serveur le retrouve et son numéro enregistré remplace la saisie (onNumero) : pas de second chèque pour le même papier.
// Sa date d'émission est reprise de la même façon (onDateCheque, dateCheque : date déjà saisie).
// sauf : pièce en cours de correction, dont l'ordre et la date ne comptent pas.
export const useChequeConnu = ({ actif, idBanque, numero, sauf, dateCheque, onMontantInitial, onNumero, onDateCheque }) => {
  const [chequeConnu, setChequeConnu] = useState(null);
  const montantRepris = useRef(false);
  const dateReprise = useRef(false);
  const dateSaisie = useRef('');
  dateSaisie.current = dateCheque || '';
  useEffect(() => {
    const texte = (numero || '').trim();
    if (!actif || !idBanque || texte.length < 3) { setChequeConnu(null); return undefined; }
    let vivant = true;
    const minuterie = setTimeout(() => {
      cashApi.getChequeStatus({ numero_cheque: texte, banque: idBanque, ...(sauf ? { sauf } : {}) })
        .then((r) => {
          if (!vivant) return;
          setChequeConnu(r || null);
          const dateConnue = r?.existe && !r.annule_definitif ? r.date_cheque : null;
          if (dateConnue && (r.date_cheque_fixe || dateReprise.current || !dateSaisie.current)) {
            onDateCheque?.(String(dateConnue).slice(0, 10));
            dateReprise.current = true;
          } else if (!dateConnue && dateReprise.current) {
            onDateCheque?.('');
            dateReprise.current = false;
          }
          if (r?.existe) {
            onMontantInitial(String(Math.round(Number(r.montant_initial) || 0)));
            montantRepris.current = true;
            if (onNumero && r.numero_cheque && r.numero_cheque !== texte) onNumero(r.numero_cheque);
          } else if (montantRepris.current) {
            onMontantInitial('');
            montantRepris.current = false;
          }
        })
        .catch(() => { if (vivant) setChequeConnu(null); });
    }, 350);
    return () => { vivant = false; clearTimeout(minuterie); };
  }, [actif, idBanque, numero]); // eslint-disable-line react-hooks/exhaustive-deps
  return chequeConnu;
};

// Ce que le chèque peut encore régler : chèque annulé réutilisé = montant initial saisi moins les pièces en cours ; chèque
// connu = son solde ; nouveau chèque = le montant initial saisi (null tant qu'il n'est pas saisi)
export const disponibleCheque = (chequeConnu, montantInitialSaisi) => {
  if (chequeConnu?.existe && chequeConnu.annule) {
    return (Number(montantInitialSaisi) || Number(chequeConnu.montant_initial) || 0) - (Number(chequeConnu.montant_utilise) || 0);
  }
  if (chequeConnu?.existe) return Number(chequeConnu.solde_disponible);
  return Number(montantInitialSaisi) || null;
};

// Ce qui manque encore au règlement saisi, en mots de l'écran (liste vide : complet). montant : total à encaisser
export const manquesReglement = (valeurs, mode, chequeConnu, montant) => {
  const nature = natureMode(mode);
  if (!mode) return ['mode de paiement'];
  const ordre = nature.aLaCompagnie ? 'COMPAGNIE' : valeurs.ordre;
  const vide = (cle) => !String(valeurs[cle] || '').trim();
  const manques = [];
  if (nature.bancaire && !nature.especes) {
    if (!valeurs.idBanque || String(valeurs.idBanque) === '1') manques.push('banque');
    if (vide('numero')) manques.push(nature.libelleNumero.toLowerCase());
    if (!ordre) manques.push("à l'ordre de");
  }
  if (nature.cheque) {
    const disponible = disponibleCheque(chequeConnu, valeurs.montantInitialCheque);
    if (chequeConnu?.annule_definitif) manques.push('un autre chèque, celui-ci est annulé définitivement');
    else if (disponible === null) manques.push('montant initial du chèque');
    else if (Number(montant) > disponible + 0.001) manques.push('un chèque qui couvre le montant');
    if (ordre === 'COMPAGNIE' && vide('dateCheque')) manques.push("date d'émission du chèque");
    if (vide('dateReceptionCheque')) manques.push('date de réception du chèque');
  }
  if (nature.mobile && vide('numeroRecuOperateur')) manques.push("reçu de l'opérateur");
  if (nature.compensation && vide('referenceCompensation')) manques.push('référence de la compensation');
  if (nature.compensation && vide('motifCompensation')) manques.push('motif de la compensation');
  if (vide('nomEmetteur')) manques.push("nom de l'émetteur");
  return manques;
};

// Modes qui contre-passent ou sortent de l'argent : pas de plafond au reste dû (même règle que save_premium_collection)
export const modeSansPlafond = (mode) => ['DMA', 'ANL', 'CPA'].includes(String(mode?.abregereglement || '').trim().toUpperCase());

// Libellés de l'opération selon le mode choisi (titre du formulaire, bouton de validation) :
// décaissement / réencaissement de prime mal affectée, annulation, compensation (CMP…),
// prélèvement sur salaire ; tout autre mode est un encaissement
const ACTIONS_REGLEMENT = {
  encaissement: { titre: "Enregistrement d'un Encaissement", bouton: "Valider l'Encaissement" },
  decaissement: { titre: "Enregistrement d'un Décaissement", bouton: 'Valider le Décaissement' },
  reencaissement: { titre: "Enregistrement d'un Réencaissement", bouton: 'Valider le Réencaissement' },
  contrepartie: { titre: "Enregistrement d'une Contrepartie d'annulation", bouton: 'Valider la Contrepartie' },
  annulation: { titre: "Enregistrement d'une Annulation", bouton: "Valider l'Annulation" },
  compensation: { titre: "Enregistrement d'une Compensation", bouton: 'Valider la Compensation' },
  prelevement: { titre: "Enregistrement d'un Prélèvement sur salaire", bouton: 'Valider le Prélèvement' },
};

export const actionReglement = (mode) => {
  const abrege = String(mode?.abregereglement || '').trim().toUpperCase();
  const libelle = String(mode?.libellemodepaiement || '');
  if (abrege === 'DMA' || /d.caissement/i.test(libelle)) return ACTIONS_REGLEMENT.decaissement;
  if (abrege === 'PMA' || /r.encaissement/i.test(libelle)) return ACTIONS_REGLEMENT.reencaissement;
  if (abrege === 'CPA') return ACTIONS_REGLEMENT.contrepartie;
  if (abrege === 'ANL') return ACTIONS_REGLEMENT.annulation;
  if (mode?.compensation || /^CMP\b/i.test(libelle)) return ACTIONS_REGLEMENT.compensation;
  if (/pr.l.vement/i.test(libelle)) return ACTIONS_REGLEMENT.prelevement;
  return ACTIONS_REGLEMENT.encaissement;
};

export const reglementVide = (nomEmetteur = '') => ({
  idMode: '',
  idBanque: '',
  numero: '',
  montantInitialCheque: '',
  numeroBordereau: '',
  numeroRecuOperateur: '',
  referenceCompensation: '',
  motifCompensation: '',
  ordre: '',
  dateCheque: '',
  dateReceptionCheque: aujourdhui(),
  nomEmetteur,
});

// Références saisies en alphanumérique : lettres, chiffres, espaces et séparateurs usuels
const alphanumerique = (valeur) => valeur.replace(/[^\p{L}\p{N} \-/._]/gu, '');

// Champs envoyés à /api/enregistrementencaissement pour le mode choisi
export const champsReglementApi = (valeurs, mode) => {
  const nature = natureMode(mode);
  return {
    mode_encaissement: Number(valeurs.idMode),
    banque: nature.bancaire && valeurs.idBanque ? Number(valeurs.idBanque) : 1,
    numero_cheque: nature.bancaire ? valeurs.numero.trim() : '',
    montant_initial_cheque: nature.cheque && valeurs.montantInitialCheque ? Number(valeurs.montantInitialCheque) : null,
    numero_bordereau: nature.especes ? valeurs.numeroBordereau.trim() : '',
    numero_recu_operateur: nature.mobile ? valeurs.numeroRecuOperateur.trim() : '',
    reference_compensation: nature.compensation ? valeurs.referenceCompensation.trim() : '',
    motif_compensation: nature.compensation ? valeurs.motifCompensation.trim() : '',
    ordre_reglement: nature.aLaCompagnie || nature.especes ? 'COMPAGNIE' : (nature.bancaire && valeurs.ordre === 'COMPAGNIE' ? 'COMPAGNIE' : 'CABINET'),
    date_cheque: nature.cheque && valeurs.dateCheque ? valeurs.dateCheque : '',
    date_reception_cheque: nature.cheque && valeurs.dateReceptionCheque ? valeurs.dateReceptionCheque : '',
    nom_emetteur: valeurs.nomEmetteur.trim(),
  };
};

const fcfa = (v) => Math.round(Number(v) || 0).toLocaleString('fr-FR');

// montantAEncaisser (facultatif) : total réglé par ce chèque, comparé à son solde disponible ;
// onBanqueCreee (facultatif) : banque créée par le bouton « + », pour compléter la liste de l'écran ;
// onCheque (facultatif) : chèque déjà au portefeuille reconnu par sa banque et son numéro, ou null
export const ChampsReglement = ({ modes, banques, valeurs, onChange, montantAEncaisser, onBanqueCreee, sauf, onCheque }) => {
  const mode = modes.find((m) => String(m.idmodeencaissement) === String(valeurs.idMode));
  const nature = natureMode(mode);
  const saisie = (champ, filtre = (v) => v) => (e) => onChange(champ, filtre(e.target.value));

  // Chèque déjà au portefeuille (règlement de plusieurs quittances) : son montant initial est
  // repris et verrouillé, le solde disponible borne le montant encaissé (GET /api/cheques/statut/)
  const chequeConnu = useChequeConnu({
    actif: nature.cheque, idBanque: valeurs.idBanque, numero: valeurs.numero, sauf, dateCheque: valeurs.dateCheque,
    onMontantInitial: (montant) => onChange('montantInitialCheque', montant),
    onNumero: (numero) => onChange('numero', numero),
    onDateCheque: (date) => onChange('dateCheque', date),
  });
  useEffect(() => { onCheque?.(chequeConnu); }, [chequeConnu]); // eslint-disable-line react-hooks/exhaustive-deps
  // Un chèque n'a qu'un bénéficiaire : l'ordre de son premier usage est repris et verrouillé (même règle au serveur)
  const ordreCheque = (nature.cheque && !nature.aLaCompagnie && chequeConnu?.existe && chequeConnu.ordre) || '';
  useEffect(() => {
    if (ordreCheque && valeurs.ordre !== ordreCheque) onChange('ordre', ordreCheque);
  }, [ordreCheque, valeurs.ordre]); // eslint-disable-line react-hooks/exhaustive-deps

  // Chèque annulé : réutilisé par cet encaissement (demande du 2026-11-12), avec le montant initial saisi, moins ce que des
  // pièces en cours en utilisent encore
  const chequeAnnule = Boolean(chequeConnu?.existe && chequeConnu.annule);
  const chequeSansValeur = Boolean(chequeConnu?.existe && chequeConnu.annule_definitif);
  const ordreCompagnie = nature.aLaCompagnie || (ordreCheque || valeurs.ordre) === 'COMPAGNIE';
  const dateFixe = Boolean(chequeConnu?.existe && chequeConnu.date_cheque_fixe);
  const plafondCheque = disponibleCheque(chequeConnu, valeurs.montantInitialCheque);
  const depassementCheque = nature.cheque && plafondCheque !== null && Number(montantAEncaisser) > plafondCheque;

  return (
    <>
      <div className="form-group">
        <label className="form-label">Mode de paiement</label>
        <select className="form-control" required value={valeurs.idMode} onChange={saisie('idMode')}>
          <option value="">Choisir</option>
          {modes.map((m) => (
            <option key={m.idmodeencaissement} value={m.idmodeencaissement}>{m.libellemodepaiement}</option>
          ))}
        </select>
      </div>

      {nature.especes && (
        <div className="form-group">
          <label className="form-label">Numéro de bordereau</label>
          <input
            type="text"
            className="form-control"
            maxLength={50}
            value={valeurs.numeroBordereau}
            onChange={saisie('numeroBordereau', alphanumerique)}
          />
        </div>
      )}

      {nature.bancaire && (
        <div className="responsive-form-row">
          <div className="form-group">
            <label className="form-label" htmlFor="reglement-banque">Banque émettrice</label>
            {/* « + » : banque absente de la liste créée sans quitter l'encaissement */}
            <ChoixBanque id="reglement-banque" banques={banques} value={valeurs.idBanque} required
              onChange={(idBanque) => onChange('idBanque', idBanque)} onBanqueCreee={onBanqueCreee} />
          </div>
          <div className="form-group">
            <label className="form-label">{nature.libelleNumero}</label>
            <input
              type="text"
              className="form-control"
              maxLength={50}
              value={valeurs.numero}
              onChange={saisie('numero', alphanumerique)}
            />
          </div>
          {nature.cheque && (
            <div className="form-group">
              <label className="form-label">Montant initial du chèque</label>
              <MontantSaisi
                suffixe="F"
                placeholder="Au 1er usage, sauf chèque de l'échéancier"
                value={valeurs.montantInitialCheque}
                onChange={(n) => onChange('montantInitialCheque', n === null ? '' : String(n))}
                readOnly={Boolean(chequeConnu?.existe && !chequeConnu.montant_modifiable)}
                title={chequeConnu?.existe && !chequeConnu.montant_modifiable ? 'Montant fixé au premier usage du chèque' : undefined}
              />
            </div>
          )}
        </div>
      )}

      {nature.especes && (
        <div style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', margin: '-0.2rem 0 0.6rem' }}>
          Espèces : la prime part directement au bordereau de réclamation de commission de la compagnie, sans bordereau de
          reversement ni versement au compte de la compagnie.
        </div>
      )}

      {nature.bancaire && !nature.especes && (
        <div className="responsive-form-row">
          <div className="form-group">
            <label className="form-label">À l'ordre de</label>
            <select
              className="form-control"
              required
              value={nature.aLaCompagnie ? 'COMPAGNIE' : (valeurs.ordre || '')}
              onChange={saisie('ordre')}
              disabled={nature.aLaCompagnie || Boolean(ordreCheque)}
              title={ordreCheque ? 'Ordre enregistré au premier usage de ce chèque' : undefined}
            >
              <option value="">Choisir</option>
              <option value="CABINET">{nomCabinet()}</option>
              <option value="COMPAGNIE">La compagnie</option>
            </select>
          </div>
        </div>
      )}

      {/* Dates : émission du chèque, réception du chèque au cabinet, puis saisie dans le système (toujours la date du
          jour, non modifiable ; le serveur impose la même règle) */}
      <div className={nature.cheque ? 'responsive-form-row-3' : 'responsive-form-row'}>
        {nature.cheque && (
          <>
            <div className="form-group">
              <label className="form-label">Date d'émission du chèque</label>
              <input type="date" className="form-control" required={ordreCompagnie} value={valeurs.dateCheque || ''} onChange={saisie('dateCheque')}
                readOnly={dateFixe} title={dateFixe ? 'Date enregistrée au premier usage de ce chèque' : undefined} />
            </div>
            <div className="form-group">
              <label className="form-label" title={`Date à laquelle ${nomCabinet()} a reçu le chèque`}>Date de réception du chèque</label>
              <input type="date" className="form-control" required max={aujourdhui()} value={valeurs.dateReceptionCheque || ''} onChange={saisie('dateReceptionCheque')} />
            </div>
          </>
        )}
        <div className="form-group">
          <label className="form-label">Date de saisie</label>
          <input type="text" className="form-control" value={dateFr(aujourdhui())} readOnly disabled title="Date du jour : non modifiable"
            style={{ background: 'rgba(148, 163, 184, 0.14)', color: 'var(--text-secondary)', cursor: 'not-allowed' }} />
        </div>
      </div>


      {nature.cheque && chequeAnnule && (
        <div className="cheque-reutilise compact" role="status">
          <RotateCcw size={16} aria-hidden="true" />
          <span>
            <strong>Chèque annulé{chequeConnu.date_annulation ? ` le ${dateFr(chequeConnu.date_annulation)}` : ''}</strong>
            {chequeConnu.motif_annulation ? ` (« ${chequeConnu.motif_annulation} »)` : ''} : il sera réutilisé pour cet encaissement.
            {' '}Montant disponible : {fcfa(plafondCheque)} F ; le montant initial reste corrigeable.
          </span>
          {depassementCheque && <span className="depasse"> Le montant à encaisser ({fcfa(montantAEncaisser)} F) dépasse ce disponible.</span>}
        </div>
      )}
      {nature.cheque && chequeSansValeur && (
        <div className="cheque-reutilise compact sans-valeur" role="alert">
          <Ban size={16} aria-hidden="true" />
          <span>
            <strong>Chèque annulé définitivement{chequeConnu.date_annulation ? ` le ${dateFr(chequeConnu.date_annulation)}` : ''}</strong>
            {chequeConnu.motif_annulation ? ` (« ${chequeConnu.motif_annulation} »)` : ''} : choisissez un autre règlement.
          </span>
        </div>
      )}
      {nature.cheque && chequeConnu && !chequeAnnule && !chequeSansValeur && (
        <div style={{ fontSize: '0.8rem', marginTop: '-0.3rem', color: depassementCheque ? 'var(--accent-rose)' : 'var(--text-secondary)' }}>
          {chequeConnu.existe
            ? `Chèque déjà enregistré : montant initial ${fcfa(chequeConnu.montant_initial)} F, solde disponible ${fcfa(chequeConnu.solde_disponible)} F.`
            : 'Nouveau chèque : saisissez son montant initial ; il pourra régler plusieurs quittances sans jamais dépasser ce montant.'}
          {depassementCheque && ` Le montant à encaisser (${fcfa(montantAEncaisser)} F) dépasse ce que le chèque permet (${fcfa(plafondCheque)} F).`}
        </div>
      )}

      {nature.mobile && (
        <div className="form-group">
          <label className="form-label">Numéro du reçu de l'opérateur (* requis)</label>
          <input
            type="text"
            className="form-control"
            required
            maxLength={50}
            placeholder="Reçu Orange Money, MTN, Moov, Wave…"
            value={valeurs.numeroRecuOperateur}
            onChange={saisie('numeroRecuOperateur', alphanumerique)}
          />
        </div>
      )}

      {nature.compensation && (
        <div className="responsive-form-row">
          <div className="form-group">
            <label className="form-label">Référence de la compensation (* requis)</label>
            <input
              type="text"
              className="form-control"
              required
              maxLength={50}
              value={valeurs.referenceCompensation}
              onChange={saisie('referenceCompensation', alphanumerique)}
            />
          </div>
          <div className="form-group">
            <label className="form-label">Motif de la compensation (* requis)</label>
            <input
              type="text"
              className="form-control"
              required
              maxLength={255}
              value={valeurs.motifCompensation}
              onChange={saisie('motifCompensation')}
            />
          </div>
        </div>
      )}

      <div className="form-group">
        <label className="form-label">Nom de l'émetteur</label>
        <input
          type="text"
          className="form-control"
          required
          maxLength={50}
          value={valeurs.nomEmetteur}
          onChange={saisie('nomEmetteur')}
        />
      </div>
    </>
  );
};

export default ChampsReglement;
