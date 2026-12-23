import React, { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { saisirTexte } from '../../../utils/dialogue';
import {
  Ban, Banknote, CalendarDays, CheckCircle2, ChevronDown, ChevronRight, ClipboardList, Coins, FileSpreadsheet, FileText, Hourglass,
  Inbox, Loader2, Mail, Printer, RefreshCw, Send, Wallet,
} from 'lucide-react';
import { financeApi, settingsApi } from '../../../api/endpoints';
import {
  Anime, Detail, francs, heureMaj, Jauge, MiniBarres, nombre, pluriel, pourcent, Repartition, Section, Tuile,
} from '../../../components/common/Cockpit';
import { BoutonImagesCheque, envoyerImagesCheque, ImagesCheque } from '../../../components/cash/ImagesCheque';
import { ChampChoix, ChampCompagnie, ChampProduit, ChampRecherche, EffacerFiltres } from '../../../components/common/FiltresAffaires';
import { Modal } from '../../../components/common/Modal';
import { MontantSaisi } from '../../../components/common/MontantSaisi';
import { SqueletteLignes } from '../../../components/common/Squelette';
import { StatusBadge } from '../../../components/common/StatusBadge';
import { useToast } from '../../../context/ToastContext';
import { exportToExcel, exportToPdf } from '../../../utils/exportUtils';
import { filtresRemplis, libelleCompagnie, libelleProduits } from '../../../utils/filtresAffaires';
import { aujourdhui, bornesMois, dateFr, fcfa, messageErreurApi } from '../../../utils/financeUtils';
import { imprimerCourrierReclamation, imprimerEtatRecapitulatifCommissions, imprimerRecapitulatifReclamation } from '../../../utils/impressionsFinance';
import { documentsCompagnie, parametre } from '../../../utils/parametrage';
import { useActualisationAuto } from '../../../utils/useActualisationAuto';
import { ChequeReconnu } from './ChequeReconnu';
import { arrondi, envoyerAvecConfirmation, montantFr, useChequeReconnu } from './chequesOutils';

// Commissions du cabinet (son chiffre d'affaires, pas les émissions). Après le reversement de la
// prime entière à la compagnie, les quittances reversées sont cochées dans un bordereau
// récapitulatif (en général mensuel) qui réclame la commission ; l'assureur la règle par chèque
// ou virement (encaissement imputé sur les lignes du bordereau). États des commissions payées et
// non payées, état récapitulatif (payées / en attente de paiement, par compagnie et par mois, imprimable
// et en Excel). Les apporteurs ont leur module : pages/admin/apporteurs/ApporteursPage.jsx.
// Demande du 2026-12-08 (« dynamisme des commissions encaissées ») : les indicateurs portent sur toutes les quittances de
// la compagnie, du produit, de la période et de la recherche (Synthese de GET finance/commissions/), quel que soit le filtre du tableau ; chiffres relus
// à chaque changement de filtre, chaque minute et après chaque règlement, sans bouton « Afficher ».
const COULEURS = { A_RECLAMER: 'blue', RECLAMEE: 'amber', PARTIELLE: 'amber', PAYEE: 'emerald', EMISE: 'amber', ANNULEE: 'rose' };
// Filtres du tableau : valeur du paramètre statut, libellé, compteur de la synthèse
const FILTRES_STATUT = [
  ['A_RECLAMER', 'À réclamer', 'A_RECLAMER'], ['RECLAMEES', 'Réclamées, en attente', 'RECLAMEES'],
  ['PAYEES', 'Encaissées', 'PAYEES'], ['', 'Toutes', 'TOUTES'],
];
// Filtres communs aux trois vues (demande du 2026-12-15) : compagnie, produit, période, recherche
const FILTRES_VIDES = { compagnie: '', produit: '', du: '', au: '', q: '' };
const STATUTS_BORDEREAU = [['EMISE', 'Émise'], ['PARTIELLE', 'Payée partiellement'], ['PAYEE', 'Payée'], ['ANNULEE', 'Annulée']];
// Raccourcis de période (date du reversement, ou de l'émission pour les bordereaux)
const PERIODES = [['mois', 'Ce mois'], ['precedent', 'Mois précédent'], ['annee', 'Cette année'], ['tout', 'Tout']];
const bornesPeriode = (cle) => {
  const jour = aujourdhui();
  const [a, m] = jour.split('-').map(Number);
  if (cle === 'mois') return bornesMois(jour);
  if (cle === 'precedent') return bornesMois(m === 1 ? `${a - 1}-12-01` : `${a}-${String(m - 1).padStart(2, '0')}-01`);
  if (cle === 'annee') return [`${a}-01-01`, `${a}-12-31`];
  return ['', ''];
};
const mouvementReduit = () => Boolean(window.matchMedia?.('(prefers-reduced-motion: reduce)').matches);
// Où en sont les commissions dues (barre empilée, même teinte que les tuiles) : encaissées, réclamées, à réclamer
const LEGENDE_AVANCEMENT = [
  { serie: 3, libelle: 'Encaissées', cle: 'CommissionPayee' },
  { serie: 2, libelle: 'Réclamées, en attente', cle: 'EnAttenteReclamee' },
  { serie: 1, libelle: 'À réclamer', cle: 'EnAttenteAReclamer' },
];
const partsAvancement = (g) => LEGENDE_AVANCEMENT.map(({ serie, libelle, cle }) => ({ serie, libelle, valeur: Number(g[cle]) || 0 }));

const Onglet = ({ actif, onClick, icone: Icone, compte, children }) => (
  <button type="button" role="tab" aria-selected={actif} className={actif ? 'actif' : ''} onClick={onClick}>
    <Icone size={15} aria-hidden="true" /> {children}
    {compte !== undefined && <span className="cm-compte">{nombre(compte)}</span>}
  </button>
);

// ------------------------------------------------------------------ état récapitulatif
const DROITE = { textAlign: 'right' };
const libelleMois = (cle) => (cle ? new Date(`${cle}-01T00:00:00`).toLocaleDateString('fr-FR', { month: 'long', year: 'numeric' }) : '-');
// Ancienneté d'une commission en attente : à relancer, puis en retard au-delà des réglages alertes.commission_relance_jours et
// alertes.reclamation_ancienne_jours (Le cabinet & règles de gestion ; 30 et 60 jours à l'origine)
const Anciennete = ({ jours }) => {
  if (jours === null || jours === undefined) return null;
  const retard = parametre('alertes.reclamation_ancienne_jours', 60);
  const relance = parametre('alertes.commission_relance_jours', 30);
  return <StatusBadge label={`${jours} j`} color={jours > retard ? 'rose' : jours > relance ? 'amber' : 'blue'} />;
};

const SyntheseCommissions = ({ libelle, groupes, total }) => (
  <div className="table-wrapper">
    <table className="data-table">
      <thead>
        <tr>
          <th>{libelle}</th><th style={DROITE}>Quittances</th><th style={DROITE}>Primes reversées</th><th style={DROITE}>Commissions dues</th>
          <th style={DROITE}>Payées</th><th style={DROITE}>En attente : réclamées</th><th style={DROITE}>En attente : non réclamées</th>
          <th style={DROITE}>Total en attente</th><th style={DROITE}>Recouvré</th>
        </tr>
      </thead>
      <tbody>
        {[...groupes, ['total', 'TOTAL', total]].map(([cle, etiquette, g]) => (
          <tr key={cle} style={cle === 'total' ? { fontWeight: 800, background: 'var(--bg-subtle, transparent)' } : undefined}>
            <td style={{ fontWeight: 700, textTransform: 'capitalize' }}>{etiquette}</td><td style={DROITE}>{g.Nombre}</td>
            <td style={DROITE}>{fcfa(g.PrimesReversees)}</td><td style={{ ...DROITE, fontWeight: 700 }}>{fcfa(g.CommissionDue)}</td>
            <td style={{ ...DROITE, color: 'var(--accent-emerald)', fontWeight: 700 }}>{fcfa(g.CommissionPayee)}</td>
            <td style={DROITE}>{fcfa(g.EnAttenteReclamee)}</td><td style={DROITE}>{fcfa(g.EnAttenteAReclamer)}</td>
            <td style={{ ...DROITE, color: 'var(--accent-amber)', fontWeight: 700 }}>{fcfa(g.EnAttente)}</td><td style={DROITE}>{pourcent(g.TauxRecouvrement)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  </div>
);

const Vide = ({ children }) => <div className="cockpit-rien"><Inbox size={18} aria-hidden="true" /><span>{children}</span></div>;

const EtatRecapitulatif = ({ recap }) => {
  const t = recap.Total;
  const reglements = recap.Reglements || [];
  const reclamations = recap.Reclamations || [];
  const nonReclamees = recap.NonReclamees || [];
  const somme = (liste, cle) => liste.reduce((s, x) => s + (Number(x[cle]) || 0), 0);
  return (
    <>
      <div className="cockpit-tuiles">
        <Tuile titre="Commissions dues" icone={Coins} couleur="purple" valeur={<Anime valeur={t.CommissionDue} format={francs} />}
          lignes={[`${pluriel(t.Nombre, 'quittance', 'quittances')} - ${francs(t.PrimesReversees)} de primes reversées`]} />
        <Tuile titre="Commissions payées" icone={Wallet} couleur="emerald" valeur={<Anime valeur={t.CommissionPayee} format={francs} />}
          lignes={[`Recouvré : ${pourcent(t.TauxRecouvrement)}`]}>
          <Jauge taux={t.TauxRecouvrement} libelle="Taux de recouvrement des commissions" />
        </Tuile>
        <Tuile titre="En attente : réclamées" icone={Hourglass} couleur="amber" valeur={<Anime valeur={t.EnAttenteReclamee} format={francs} />}
          lignes={[`${pluriel(reclamations.length, 'bordereau', 'bordereaux')} en attente du règlement de l'assureur`]} />
        <Tuile titre="En attente : non réclamées" icone={Send} couleur="blue" valeur={<Anime valeur={t.EnAttenteAReclamer} format={francs} />}
          lignes={['Bordereau récapitulatif à émettre']} />
      </div>

      {recap.ParCompagnie.length > 1 && (
        <Section titre="Par compagnie">
          <SyntheseCommissions libelle="Compagnie" total={t} groupes={recap.ParCompagnie.map((g) => [g.IdCompagnie ?? g.Compagnie, g.Compagnie, g])} />
        </Section>
      )}
      {recap.ParMois.length > 0 && (
        <Section titre="Par mois de reversement">
          <SyntheseCommissions libelle="Mois" total={t} groupes={recap.ParMois.map((g) => [g.Mois, libelleMois(g.Mois), g])} />
        </Section>
      )}

      <Section titre="Commissions payées - règlements reçus des assureurs"
        sousTitre="Montant de chaque règlement et part imputée sur les quittances de la période (leur total est celui des commissions payées).">
        {reglements.length ? (
          <div className="table-wrapper">
            <table className="data-table">
              <thead><tr><th>Date</th><th>Compagnie</th><th>N° du règlement</th><th>Bordereau réclamé</th><th>Mode</th><th>Référence du règlement</th><th>Banque</th><th style={DROITE}>Quittances</th><th style={DROITE}>Montant du règlement</th><th style={DROITE}>Commissions réglées</th><th aria-label="Image du chèque" /></tr></thead>
              <tbody>
                {reglements.map((p) => (
                  <tr key={p.IdPaiement}>
                    <td>{dateFr(p.DatePaiement)}</td><td>{p.Compagnie}</td><td style={{ fontFamily: 'var(--font-mono)' }}>{p.Reference}</td>
                    <td style={{ fontFamily: 'var(--font-mono)' }}>{p.Reclamation}</td><td>{p.Mode}</td><td>{p.ReferencePaiement}</td><td>{p.Banque}</td>
                    <td style={DROITE}>{p.Nombre}</td><td style={DROITE}>{fcfa(p.MontantReglement)}</td><td style={{ ...DROITE, fontWeight: 700 }}>{fcfa(p.Montant)}</td>
                    <td>
                      {p.Mode === 'Chèque' && (
                        <BoutonImagesCheque origine="reglement-commission" idObjet={p.IdPaiement} sousTitre={`Chèque n° ${p.ReferencePaiement}${p.Banque ? ` · ${p.Banque}` : ''}`} />
                      )}
                    </td>
                  </tr>
                ))}
                <tr style={{ fontWeight: 800 }}><td colSpan={7}>TOTAL</td><td style={DROITE}>{somme(reglements, 'Nombre')}</td><td style={DROITE}>{fcfa(somme(reglements, 'MontantReglement'))}</td><td style={DROITE}>{fcfa(somme(reglements, 'Montant'))}</td><td /></tr>
              </tbody>
            </table>
          </div>
        ) : <Vide>Aucun règlement de commission reçu pour ces quittances.</Vide>}
      </Section>

      <Section titre="En attente de paiement - commissions réclamées à l'assureur"
        sousTitre="Bordereaux récapitulatifs émis dont le règlement n'est pas reçu en totalité ; ancienneté depuis leur émission.">
        {reclamations.length ? (
          <div className="table-wrapper">
            <table className="data-table">
              <thead><tr><th>N° du bordereau</th><th>Compagnie</th><th>Émis le</th><th>Ancienneté</th><th style={DROITE}>Quittances</th><th style={DROITE}>Commissions réclamées</th><th style={DROITE}>Déjà réglé</th><th style={DROITE}>Reste dû</th></tr></thead>
              <tbody>
                {reclamations.map((rc) => (
                  <tr key={rc.IdReclamation}>
                    <td style={{ fontFamily: 'var(--font-mono)' }}>{rc.Reference}</td><td>{rc.Compagnie}</td><td>{dateFr(rc.DateEmission)}</td>
                    <td><Anciennete jours={rc.Anciennete} /></td><td style={DROITE}>{rc.Nombre}</td><td style={DROITE}>{fcfa(rc.CommissionReclamee)}</td>
                    <td style={DROITE}>{fcfa(rc.CommissionPayee)}</td><td style={{ ...DROITE, fontWeight: 700, color: 'var(--accent-amber)' }}>{fcfa(rc.Reste)}</td>
                  </tr>
                ))}
                <tr style={{ fontWeight: 800 }}><td colSpan={4}>TOTAL</td><td style={DROITE}>{somme(reclamations, 'Nombre')}</td><td style={DROITE}>{fcfa(somme(reclamations, 'CommissionReclamee'))}</td><td style={DROITE}>{fcfa(somme(reclamations, 'CommissionPayee'))}</td><td style={DROITE}>{fcfa(somme(reclamations, 'Reste'))}</td></tr>
              </tbody>
            </table>
          </div>
        ) : <Vide>Aucun bordereau de réclamation en attente de règlement.</Vide>}
      </Section>

      <Section titre="En attente de paiement - commissions non encore réclamées"
        sousTitre="Primes reversées dont la commission n'est sur aucun bordereau récapitulatif : à réclamer depuis l'onglet « État des commissions ».">
        {nonReclamees.length ? (
          <div className="table-wrapper">
            <table className="data-table">
              <thead><tr><th>Compagnie</th><th>Plus ancien reversement</th><th>Ancienneté</th><th style={DROITE}>Quittances</th><th style={DROITE}>Montant à réclamer</th></tr></thead>
              <tbody>
                {nonReclamees.map((n) => (
                  <tr key={n.IdCompagnie ?? n.Compagnie}>
                    <td>{n.Compagnie}</td><td>{dateFr(n.PlusAncien)}</td><td><Anciennete jours={n.Anciennete} /></td>
                    <td style={DROITE}>{n.Nombre}</td><td style={{ ...DROITE, fontWeight: 700, color: 'var(--accent-amber)' }}>{fcfa(n.Montant)}</td>
                  </tr>
                ))}
                <tr style={{ fontWeight: 800 }}><td colSpan={3}>TOTAL</td><td style={DROITE}>{somme(nonReclamees, 'Nombre')}</td><td style={DROITE}>{fcfa(somme(nonReclamees, 'Montant'))}</td></tr>
              </tbody>
            </table>
          </div>
        ) : <Vide>Toutes les commissions dues ont été réclamées.</Vide>}
      </Section>
    </>
  );
};

// ------------------------------------------------------------------ indicateurs de l'état des commissions
// s : Synthese de GET finance/commissions/ (toutes les quittances de la compagnie et de la période)
const IndicateursCommissions = ({ s, voirStatut }) => {
  const enc = s.Encaissements || { ParMois: [], Derniers: [], CeMois: 0, NombreReglements: 0 };
  const dernier = enc.Derniers?.[0];
  const aReclamer = s.Compteurs?.A_RECLAMER?.Nombre || 0;
  return (
    <div className="cockpit-tuiles cm-indicateurs">
      <Tuile
        vedette
        titre="Commissions encaissées"
        icone={Wallet}
        couleur="emerald"
        action={() => voirStatut('PAYEES')}
        aide="Commissions réglées par les assureurs sur les quittances reversées de la sélection"
        valeur={<Anime valeur={s.CommissionPayee} format={francs} />}
        evolution={<span className="cm-taux"><strong>{pourcent(s.TauxRecouvrement)}</strong> des commissions dues</span>}
      >
        <Jauge taux={s.TauxRecouvrement} libelle="Part des commissions dues déjà encaissée" />
        <dl className="cockpit-chiffres-cles">
          <div><dt>Ce mois-ci</dt><dd>{francs(enc.CeMois)}</dd><dd className="aide">{libelleMois(aujourdhui().slice(0, 7))}</dd></div>
          <div>
            <dt>Dernier règlement</dt>
            <dd>{dernier ? francs(dernier.Montant) : '-'}</dd>
            <dd className="aide">{dernier ? `${dateFr(dernier.DatePaiement)} - ${dernier.Compagnie}` : 'aucun'}</dd>
          </div>
          <div><dt>Règlements reçus</dt><dd>{nombre(enc.NombreReglements)}</dd><dd className="aide">chèques et virements</dd></div>
        </dl>
        {enc.ParMois?.length > 0 && (
          <div className="cm-encaissees">
            <MiniBarres titre="Encaissées" valeurs={enc.ParMois.map((m) => m.Montant)} libelles={enc.ParMois.map((m) => libelleMois(m.Mois))} />
          </div>
        )}
      </Tuile>
      <Tuile
        titre="Commissions dues"
        icone={Coins}
        couleur="purple"
        action={() => voirStatut('')}
        valeur={<Anime valeur={s.CommissionDue} format={francs} />}
        lignes={[
          <Detail libelle="Primes reversées aux compagnies" valeur={francs(s.PrimesReversees)} />,
          <Detail libelle="Quittances reversées" valeur={nombre(s.Nombre)} />,
        ]}
      >
        <Repartition libelle="Commissions dues" parts={partsAvancement(s)} />
      </Tuile>
      <Tuile
        titre="Réclamées, en attente de règlement"
        icone={Hourglass}
        couleur="amber"
        action={() => voirStatut('RECLAMEES')}
        valeur={<Anime valeur={s.EnAttenteReclamee} format={francs} />}
        lignes={s.BordereauxEnAttente ? [
          `${pluriel(s.BordereauxEnAttente, 'bordereau', 'bordereaux')} chez les assureurs`,
          <span className="cm-anciennete">Plus ancien émis le {dateFr(s.PlusAncienneReclamation)} <Anciennete jours={s.AncienneteMax} /></span>,
        ] : ['Aucun bordereau en attente de règlement']}
      />
      <Tuile
        titre="À réclamer"
        icone={Send}
        couleur="blue"
        action={() => voirStatut('A_RECLAMER')}
        valeur={<Anime valeur={s.EnAttenteAReclamer} format={francs} />}
        lignes={[aReclamer ? `${pluriel(aReclamer, 'quittance', 'quittances')} à mettre sur un bordereau` : 'Toutes les commissions sont réclamées']}
      />
    </div>
  );
};

// Avancement des commissions de chaque compagnie ; un clic sur la compagnie filtre l'écran sur elle
const AvancementCompagnies = ({ compagnies, filtree, onChoisir }) => (
  <>
    <div className="table-wrapper">
      <table className="cockpit-branches">
        <thead>
          <tr><th>Compagnie</th><th className="nombre">Dues</th><th className="nombre">Encaissées</th><th>Avancement</th></tr>
        </thead>
        <tbody>
          {compagnies.map((g) => (
            <tr key={g.IdCompagnie ?? g.Compagnie}>
              <td>
                {filtree || !g.IdCompagnie ? <strong>{g.Compagnie}</strong> : (
                  <button type="button" className="cm-lien" onClick={() => onChoisir(g.IdCompagnie)} title={`N'afficher que ${g.Compagnie}`}>{g.Compagnie}</button>
                )}
                <span className="secondaire">{pluriel(g.Nombre, 'quittance', 'quittances')}</span>
              </td>
              <td className="nombre montant">{francs(g.CommissionDue)}</td>
              <td className="nombre montant cm-encaisse">{francs(g.CommissionPayee)}</td>
              <td>
                <div className="part">
                  <div className="cockpit-barre cm-pile" role="img"
                    aria-label={`${g.Compagnie} : ${partsAvancement(g).map((p) => `${p.libelle} ${francs(p.valeur)}`).join(', ')}`}>
                    {g.CommissionDue > 0 && partsAvancement(g).filter((p) => p.valeur > 0).map((p) => (
                      <span key={p.serie} className={`serie-${p.serie}`} style={{ width: `${(p.valeur * 100) / g.CommissionDue}%` }} title={`${p.libelle} : ${francs(p.valeur)}`} />
                    ))}
                  </div>
                  <span>{pourcent(g.TauxRecouvrement)}</span>
                </div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
    <ul className="cockpit-repartition-legende cm-legende">
      {LEGENDE_AVANCEMENT.map((p) => (
        <li key={p.serie}><span className={`cockpit-cle serie-${p.serie}`} aria-hidden="true" /><span className="libelle">{p.libelle}</span></li>
      ))}
    </ul>
  </>
);

// Derniers règlements des assureurs (part imputée sur les quittances de la sélection) ; ouvre le bordereau réglé
const DerniersReglements = ({ reglements, onOuvrir }) => (reglements.length ? (
  <ul className="cm-reglements">
    {reglements.map((p) => (
      <li key={p.IdPaiement}>
        <button type="button" onClick={() => onOuvrir(p.IdReclamation)} disabled={!p.IdReclamation}
          title={p.MontantReglement !== p.Montant ? `Règlement de ${francs(p.MontantReglement)}` : undefined}>
          <span className="icone" aria-hidden="true"><Banknote size={16} /></span>
          <span className="texte">
            <strong>{p.Compagnie}</strong>
            <span>{[dateFr(p.DatePaiement), [p.Mode, p.Banque].filter(Boolean).join(' '), p.Reclamation].filter(Boolean).join(' - ')}</span>
          </span>
          <span className="montant">{francs(p.Montant)}</span>
        </button>
      </li>
    ))}
  </ul>
) : <Vide>Aucun règlement reçu sur ces quittances.</Vide>);

// ------------------------------------------------------------------ règlement de l'assureur
// Modes de règlement d'une commission (production/views_finance.MODES_REGLEMENT_COMMISSION). Demande du 2026-12-08 : espèces
// et paiement mobile en plus du virement et du chèque ; sans banque ; en espèces, le n° du reçu est facultatif.
const MODES_REGLEMENT = [
  { code: 'VIR', libelle: 'Virement', reference: 'Référence du virement', banque: true, montant: 'Montant du virement' },
  { code: 'CHQ', libelle: 'Chèque', reference: 'N° du chèque', banque: true, montant: 'Montant du chèque' },
  { code: 'ESP', libelle: 'Espèces', reference: 'N° du reçu', facultatif: true, montant: 'Montant reçu' },
  { code: 'PYM', libelle: 'Paiement mobile', reference: "N° du reçu de l'opérateur", indication: 'Orange Money, MTN, Moov, Wave…', montant: 'Montant reçu' },
];
const BOUTON_GROUPE = {
  display: 'inline-flex', alignItems: 'center', gap: '0.3rem', background: 'none', border: 0, padding: 0, font: 'inherit',
  fontWeight: 700, color: 'inherit', cursor: 'pointer',
};

// Demande du 2026-12-10 : un même chèque ne s'encaisse qu'une fois ; quand il règle plusieurs affaires (quittances de ce bordereau
// ou d'autres bordereaux de la compagnie), la somme des affaires cochées est égale à son montant. Le serveur le contrôle aussi
// (views_finance.imputer_reglement) et refuse un chèque (n° et banque) ou une référence déjà encaissés.
// Demandes du 2026-12-14 : un chèque préenregistré (ChequesCommissionPage.jsx) est reconnu dès que son n° est saisi, ou se choisit
// parmi ceux de la compagnie ; il se débite de la somme des affaires cochées, au plus son solde, sans banque ni montant à ressaisir.
const ReglementModal = ({ reclamation, banques, onClose, onEnregistre }) => {
  const { success, error: toastError } = useToast();
  const [saisie, setSaisie] = useState({});
  const [lignes, setLignes] = useState(null);
  const [parts, setParts] = useState(new Map());
  const [ouverts, setOuverts] = useState(new Set());
  const [envoi, setEnvoi] = useState(false);
  const [cheques, setCheques] = useState([]);
  const [choix, setChoix] = useState(null); // IdCheque choisi dans la liste, ou entre deux chèques de même n°
  const [autreCheque, setAutreCheque] = useState(false); // même n°, mais ce n'est pas le chèque préenregistré
  // Image du chèque saisi directement : jointe au règlement enregistré (ou au chèque préenregistré reconnu par le serveur)
  const [images, setImages] = useState([]);
  const modeChoisi = useRef(false);
  useEffect(() => {
    if (!reclamation) return undefined;
    let annule = false;
    setSaisie({ DatePaiement: aujourdhui(), Mode: 'VIR', IdBanque: '', ReferencePaiement: '', Montant: reclamation.Reste, Notes: '' });
    setChoix(null);
    setAutreCheque(false);
    setImages([]);
    modeChoisi.current = false;
    setLignes(null);
    setParts(new Map());
    setOuverts(new Set([reclamation.IdReclamation]));
    setCheques([]);
    // Chèques préenregistrés de la compagnie avec un solde : le règlement s'ouvre sur « Chèque »
    financeApi.chequesCommission({ compagnie: reclamation.IdCompagnie, disponibles: 1 })
      .then((r) => {
        if (annule) return;
        setCheques(r.Cheques || []);
        if (r.Cheques?.length && !modeChoisi.current) setSaisie((s) => (s.ReferencePaiement ? s : { ...s, Mode: 'CHQ' }));
      })
      .catch((err) => { if (!annule) toastError(`Chèques préenregistrés indisponibles : ${messageErreurApi(err)}`); });
    // Quittances réclamées de la compagnie restant dues : ce bordereau, cochées en entier, et les autres bordereaux
    financeApi.commissions({ compagnie: reclamation.IdCompagnie, statut: 'RECLAMEES' })
      .then((r) => {
        if (annule) return;
        const liste = (r.Lignes || []).filter((l) => l.Reste > 0 && l.IdReclamation);
        setLignes(liste);
        setParts(new Map(liste.filter((l) => l.IdReclamation === reclamation.IdReclamation).map((l) => [l.IdDetailReversement, l.Reste])));
      })
      .catch((err) => {
        if (annule) return;
        setLignes([]);
        toastError(`Quittances des bordereaux indisponibles : ${messageErreurApi(err)}`);
      });
    return () => { annule = true; };
  }, [reclamation]); // eslint-disable-line react-hooks/exhaustive-deps
  const champ = (cle) => (e) => setSaisie((s) => ({ ...s, [cle]: e.target.value }));
  const mode = MODES_REGLEMENT.find((m) => m.code === saisie.Mode) || MODES_REGLEMENT[0];
  const enCheque = mode.code === 'CHQ';
  const numero = enCheque || mode.code === 'VIR' ? saisie.ReferencePaiement : '';
  const reconnu = useChequeReconnu(numero);
  // Même n° et même banque : c'est le chèque préenregistré, quoi qu'il ait été répondu
  const memeBanque = reconnu.cheques.some((c) => String(c.IdBanque) === String(saisie.IdBanque));
  const choisi = cheques.find((c) => c.IdCheque === choix && c.Numero === numero);
  const trouves = choisi ? [choisi] : autreCheque && !memeBanque ? [] : reconnu.cheques;
  const utilisables = trouves.filter((c) => c.IdCompagnie === reclamation?.IdCompagnie && c.Solde > 0);
  const chequeDebite = (enCheque && (utilisables.length === 1 ? utilisables[0] : utilisables.find((c) => c.IdCheque === choix))) || null;
  // Reconnu mais sans débit possible : déjà débité en entier, ou chèque d'une autre compagnie
  const bloque = enCheque && trouves.length > 0 && !utilisables.length
    ? trouves.find((c) => c.IdCompagnie === reclamation?.IdCompagnie) || trouves[0] : null;
  const aChoisir = enCheque && utilisables.length > 1 && !chequeDebite;
  const saisieDirecte = !enCheque || !trouves.length;
  const cleSaisie = String(numero || '').replace(/[^0-9a-z]/gi, '').toUpperCase();
  const proposes = enCheque && saisieDirecte && !autreCheque
    ? cheques.filter((c) => c.Numero.replace(/[^0-9a-z]/gi, '').toUpperCase().includes(cleSaisie)) : [];
  const saisirReference = (e) => {
    const { value } = e.target;
    setSaisie((s) => ({ ...s, ReferencePaiement: value }));
    setChoix(null);
    setAutreCheque(false);
  };
  const choisirCheque = (c) => {
    modeChoisi.current = true;
    setSaisie((s) => ({ ...s, Mode: 'CHQ', ReferencePaiement: c.Numero, IdBanque: '' }));
    setChoix(c.IdCheque);
    setAutreCheque(false);
  };
  const saisirAutreCheque = () => {
    setAutreCheque(true);
    setSaisie((s) => ({ ...s, IdBanque: '' }));
  };
  // Chèque débité : montants cochés ramenés à son solde, dans l'ordre
  useEffect(() => {
    if (!chequeDebite) return;
    setParts((p) => {
      let disponible = chequeDebite.Solde;
      return new Map([...p].flatMap(([cle, part]) => {
        const retenu = arrondi(Math.min(Number(part) || 0, disponible));
        disponible = arrondi(disponible - retenu);
        return retenu > 0 ? [[cle, retenu]] : [];
      }));
    });
  }, [chequeDebite?.IdCheque, lignes]); // eslint-disable-line react-hooks/exhaustive-deps
  // Espèces, paiement mobile : la banque choisie avant le changement de mode est retirée
  const choisirMode = (e) => {
    const suivant = MODES_REGLEMENT.find((m) => m.code === e.target.value);
    modeChoisi.current = true;
    setSaisie((s) => ({ ...s, Mode: suivant.code, IdBanque: suivant.banque ? s.IdBanque : '' }));
  };

  // Bordereaux de la compagnie : celui d'où l'encaissement est ouvert d'abord
  const groupes = [];
  (lignes || []).forEach((l) => {
    let g = groupes.find((x) => x.IdReclamation === l.IdReclamation);
    if (!g) {
      g = { IdReclamation: l.IdReclamation, Reference: l.Reclamation, Lignes: [] };
      groupes.push(g);
    }
    g.Lignes.push(l);
  });
  const courant = reclamation?.IdReclamation;
  const rang = (g) => (g.IdReclamation === courant ? 0 : 1);
  groupes.sort((a, b) => rang(a) - rang(b) || a.IdReclamation - b.IdReclamation);
  const ordre = groupes.flatMap((g) => g.Lignes);
  // Montant à répartir : celui du règlement saisi, ou le solde du chèque préenregistré
  const montant = arrondi(chequeDebite ? chequeDebite.Solde : saisieDirecte ? saisie.Montant : 0);
  const total = arrondi([...parts.values()].reduce((s, v) => s + (Number(v) || 0), 0));
  const ecart = arrondi(montant - total);
  const partInvalide = (l) => parts.has(l.IdDetailReversement) && (!(Number(parts.get(l.IdDetailReversement)) > 0) || arrondi(parts.get(l.IdDetailReversement)) > arrondi(l.Reste));
  const invalides = ordre.filter(partInvalide).length;
  const pret = montant > 0 && parts.size > 0 && (chequeDebite ? ecart >= 0 : ecart === 0) && !invalides
    && (Boolean(chequeDebite) || !enCheque || !reconnu.enCours);

  const cocher = (l) => setParts((p) => {
    const suivant = new Map(p);
    if (suivant.has(l.IdDetailReversement)) suivant.delete(l.IdDetailReversement); else suivant.set(l.IdDetailReversement, l.Reste);
    return suivant;
  });
  const cocherGroupe = (g, tout) => setParts((p) => {
    const suivant = new Map(p);
    g.Lignes.forEach((l) => {
      if (!tout) suivant.delete(l.IdDetailReversement);
      else if (!suivant.has(l.IdDetailReversement)) suivant.set(l.IdDetailReversement, l.Reste);
    });
    return suivant;
  });
  const ouvrir = (id) => setOuverts((o) => {
    const suivant = new Set(o);
    if (suivant.has(id)) suivant.delete(id); else suivant.add(id);
    return suivant;
  });
  // Montant réparti dans l'ordre sur les affaires cochées (toutes les quittances si aucune n'est cochée), sans dépasser leur reste
  const repartir = () => {
    const cibles = parts.size ? ordre.filter((l) => parts.has(l.IdDetailReversement)) : ordre;
    let disponible = montant;
    const suivant = new Map();
    cibles.forEach((l) => {
      if (disponible <= 0) return;
      const part = arrondi(Math.min(l.Reste, disponible));
      suivant.set(l.IdDetailReversement, part);
      disponible = arrondi(disponible - part);
    });
    setParts(suivant);
    setOuverts((o) => new Set([...o, ...groupes.filter((g) => g.Lignes.some((l) => suivant.has(l.IdDetailReversement))).map((g) => g.IdReclamation)]));
  };

  const enregistrer = async (e) => {
    e.preventDefault();
    if (!pret) return;
    setEnvoi(true);
    try {
      const Affaires = ordre.filter((l) => parts.has(l.IdDetailReversement))
        .map((l) => ({ IdDetailReversement: l.IdDetailReversement, Montant: arrondi(parts.get(l.IdDetailReversement)) }));
      const envoyer = (payload) => financeApi.encaisserCommission(reclamation.IdReclamation, payload);
      const resultat = chequeDebite
        ? await envoyer({ IdCheque: chequeDebite.IdCheque, DatePaiement: saisie.DatePaiement, Notes: saisie.Notes, Affaires })
        : await envoyerAvecConfirmation((accord) => envoyer({ ...saisie, Affaires, ...accord }));
      if (!resultat) return;
      success(chequeDebite
        ? `Chèque ${chequeDebite.Numero} débité de ${montantFr(total)} F sur ${pluriel(parts.size, 'affaire', 'affaires')} : solde ${montantFr(ecart)} F.`
        : `Règlement de ${montantFr(montant)} F enregistré sur ${pluriel(parts.size, 'affaire', 'affaires')} (${resultat.Reference} : ${resultat.LibelleStatut}).`);
      if (!chequeDebite && enCheque && images.length) {
        const echecs = await (resultat.IdChequeCommission
          ? envoyerImagesCheque('commission', resultat.IdChequeCommission, images)
          : envoyerImagesCheque('reglement-commission', resultat.IdPaiement, images));
        if (echecs.length) toastError(`Image du chèque non enregistrée (${echecs.map((x) => x.erreur).join(', ')}) : joignez-la depuis le bordereau.`);
      }
      onEnregistre(resultat);
    } catch (err) {
      toastError(`Règlement non enregistré : ${messageErreurApi(err)}`);
    } finally {
      setEnvoi(false);
    }
  };

  return (
    <Modal isOpen={Boolean(reclamation)} onClose={onClose} size="large" title="Encaissement de commission"
      subtitle={reclamation ? `${reclamation.Reference} - ${reclamation.Compagnie} - reste dû ${fcfa(reclamation.Reste)} F` : ''}>
      {reclamation && (
        <form onSubmit={enregistrer} style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: '0.8rem' }}>
          <div className="form-group" style={{ margin: 0 }}>
            <label className="form-label" htmlFor="rg-mode">Mode de règlement</label>
            <select id="rg-mode" className="form-control" value={mode.code} onChange={choisirMode}>
              {MODES_REGLEMENT.map((m) => <option key={m.code} value={m.code}>{m.libelle}</option>)}
            </select>
          </div>
          <div className="form-group" style={{ margin: 0 }}>
            <label className="form-label" htmlFor="rg-date">Date du règlement</label>
            <input id="rg-date" type="date" className="form-control" required min={chequeDebite?.DateReception} value={saisie.DatePaiement || ''} onChange={champ('DatePaiement')} />
          </div>
          <div className="form-group" style={{ margin: 0 }}>
            <label className="form-label" htmlFor="rg-ref">{mode.reference}</label>
            <input id="rg-ref" className="form-control" required={!mode.facultatif} maxLength={50} autoComplete="off" value={saisie.ReferencePaiement || ''}
              onChange={saisirReference} placeholder={mode.facultatif ? 'Facultatif' : mode.indication} />
          </div>
          {saisieDirecte && mode.banque && (
            <div className="form-group" style={{ margin: 0 }}>
              <label className="form-label" htmlFor="rg-banque">Banque{mode.code === 'CHQ' ? ' du chèque' : ''}</label>
              {/* Tout chèque porte sa banque (demande du 2026-10-21) */}
              <select id="rg-banque" className="form-control" required={mode.code === 'CHQ'} value={saisie.IdBanque || ''} onChange={champ('IdBanque')}>
                <option value="">{mode.code === 'CHQ' ? 'Choisir' : 'Facultatif'}</option>
                {banques.map((b) => <option key={b.idbanque} value={b.idbanque}>{b.libelle}</option>)}
              </select>
            </div>
          )}
          {saisieDirecte && (
            <div className="form-group" style={{ margin: 0 }}>
              <label className="form-label" htmlFor="rg-montant">{mode.montant} (F)</label>
              <MontantSaisi id="rg-montant" required value={saisie.Montant ?? ''} onChange={(v) => setSaisie((s) => ({ ...s, Montant: v }))} />
            </div>
          )}
          {proposes.length > 0 && (
            <div className="chq-proposes" role="group" aria-label="Chèques préenregistrés">
              <span>Préenregistrés</span>
              {proposes.slice(0, 6).map((c) => (
                <button key={c.IdCheque} type="button" onClick={() => choisirCheque(c)}><strong>{c.Numero}</strong> {c.Banque} <em>{montantFr(c.Solde)} F</em></button>
              ))}
            </div>
          )}
          {chequeDebite && (
            <ChequeReconnu cheque={chequeDebite} titre="Chèque préenregistré reconnu">
              <BoutonImagesCheque origine="commission" idObjet={chequeDebite.IdCheque} libelle="Image" sousTitre={`Chèque n° ${chequeDebite.Numero}`} />
              {!choisi && <button type="button" className="chq-lien" onClick={saisirAutreCheque}>Autre chèque</button>}
            </ChequeReconnu>
          )}
          {aChoisir && utilisables.map((c) => (
            <ChequeReconnu key={c.IdCheque} cheque={c} titre="Chèque préenregistré"><button type="button" className="btn btn-secondary" onClick={() => setChoix(c.IdCheque)}>Débiter ce chèque</button></ChequeReconnu>
          ))}
          {bloque && (
            <ChequeReconnu cheque={bloque} ton="alerte" titre={bloque.Solde > 0 ? `Chèque préenregistré de ${bloque.Compagnie}` : 'Chèque préenregistré déjà débité en entier'}>
              <button type="button" className="chq-lien" onClick={saisirAutreCheque}>Autre chèque</button>
            </ChequeReconnu>
          )}
          {mode.code === 'VIR' && utilisables.map((c) => (
            <ChequeReconnu key={c.IdCheque} cheque={c} ton="alerte" titre="Ce numéro est celui d'un chèque préenregistré">
              <button type="button" className="btn btn-secondary" onClick={() => choisirCheque(c)}>Débiter ce chèque</button>
            </ChequeReconnu>
          ))}
          {enCheque && reconnu.dejaEncaisse && <p className="chq-deja" role="status">{reconnu.dejaEncaisse}</p>}
          {enCheque && saisieDirecte && (
            <div style={{ gridColumn: '1 / -1' }}>
              <ImagesCheque origine="reglement-commission" enAttente={images} setEnAttente={setImages} />
            </div>
          )}

          <div style={{ gridColumn: '1 / -1' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '0.5rem', marginBottom: '0.4rem' }}>
              <strong>Affaires réglées</strong>
              <button type="button" className="btn btn-secondary" style={{ padding: '0.25rem 0.6rem' }} onClick={repartir} disabled={!montant || !ordre.length}>
                {chequeDebite ? 'Répartir le solde' : 'Répartir le montant'}
              </button>
            </div>
            {lignes === null ? (
              <div style={{ display: 'flex', alignItems: 'center', gap: '0.4rem', color: 'var(--text-muted)', padding: '0.8rem 0' }}><Loader2 size={15} className="spin" /> Chargement des quittances…</div>
            ) : !ordre.length ? <Vide>Aucune quittance réclamée en attente de règlement.</Vide> : (
              <div className="table-wrapper" style={{ maxHeight: '38vh', overflow: 'auto' }}>
                <table className="data-table">
                  <thead>
                    <tr>
                      <th aria-label="Cocher" style={{ width: 36 }} /><th>Quittance</th><th>N° Police</th><th>Client</th>
                      <th style={DROITE}>Reste dû</th><th style={{ ...DROITE, width: 170 }}>Montant réglé</th>
                    </tr>
                  </thead>
                  {groupes.map((g) => {
                    const cochees = g.Lignes.filter((l) => parts.has(l.IdDetailReversement));
                    const tout = cochees.length === g.Lignes.length;
                    const ouvert = ouverts.has(g.IdReclamation);
                    return (
                      <tbody key={g.IdReclamation}>
                        <tr style={{ background: 'var(--bg-subtle, rgba(127,127,127,0.06))' }}>
                          <td>
                            <input type="checkbox" checked={tout} aria-label={`Toutes les quittances du bordereau ${g.Reference}`}
                              ref={(el) => { if (el) el.indeterminate = cochees.length > 0 && !tout; }} onChange={() => cocherGroupe(g, !tout)} />
                          </td>
                          <td colSpan={3}>
                            <button type="button" style={BOUTON_GROUPE} onClick={() => ouvrir(g.IdReclamation)} aria-expanded={ouvert}>
                              {ouvert ? <ChevronDown size={15} aria-hidden="true" /> : <ChevronRight size={15} aria-hidden="true" />}
                              Bordereau {g.Reference} · {pluriel(g.Lignes.length, 'quittance', 'quittances')}
                            </button>
                          </td>
                          <td style={DROITE}>{montantFr(g.Lignes.reduce((s, l) => s + l.Reste, 0))}</td>
                          <td style={{ ...DROITE, fontWeight: 700 }}>{cochees.length ? montantFr(cochees.reduce((s, l) => s + (Number(parts.get(l.IdDetailReversement)) || 0), 0)) : '-'}</td>
                        </tr>
                        {ouvert && g.Lignes.map((l) => (
                          <tr key={l.IdDetailReversement}>
                            <td><input type="checkbox" checked={parts.has(l.IdDetailReversement)} onChange={() => cocher(l)} aria-label={`Quittance ${l.NumeroQuittance}`} /></td>
                            <td>{l.NumeroQuittance}</td><td>{l.NumeroPolice}</td><td>{l.Client}</td>
                            <td style={DROITE}>{montantFr(l.Reste)}</td>
                            <td style={DROITE}>
                              {parts.has(l.IdDetailReversement) ? (
                                <MontantSaisi value={parts.get(l.IdDetailReversement)} aria-label={`Montant réglé sur la quittance ${l.NumeroQuittance}`}
                                  onChange={(v) => setParts((p) => new Map(p).set(l.IdDetailReversement, v ?? 0))}
                                  style={{ textAlign: 'right', padding: '0.2rem 0.45rem', ...(partInvalide(l) ? { borderColor: 'var(--accent-rose)' } : {}) }} />
                              ) : '-'}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    );
                  })}
                </table>
              </div>
            )}
            <div role="status" style={{ display: 'flex', gap: '1.1rem', flexWrap: 'wrap', justifyContent: 'flex-end', marginTop: '0.55rem', fontSize: '0.88rem' }}>
              <span>{chequeDebite ? 'Solde du chèque' : mode.montant} : <strong>{montantFr(montant)} F</strong></span>
              <span>Affaires cochées ({parts.size}) : <strong>{montantFr(total)} F</strong></span>
              {chequeDebite ? (
                <span style={{ fontWeight: 700, color: ecart >= 0 ? 'var(--accent-emerald)' : 'var(--accent-rose)' }}>
                  {ecart >= 0 ? `Solde après débit : ${montantFr(ecart)} F` : `Solde dépassé de ${montantFr(-ecart)} F`}
                </span>
              ) : (
                <span style={{ fontWeight: 700, color: ecart === 0 ? 'var(--accent-emerald)' : 'var(--accent-amber)' }}>Écart : {montantFr(ecart)} F</span>
              )}
              {invalides > 0 && <span style={{ fontWeight: 700, color: 'var(--accent-rose)' }}>{pluriel(invalides, 'montant supérieur', 'montants supérieurs')} au reste dû</span>}
            </div>
          </div>

          <div className="form-group" style={{ margin: 0, gridColumn: '1 / -1' }}>
            <label className="form-label" htmlFor="rg-notes">Observations</label>
            <input id="rg-notes" className="form-control" maxLength={500} value={saisie.Notes || ''} onChange={champ('Notes')} placeholder="Facultatif" />
          </div>
          <div style={{ gridColumn: '1 / -1', display: 'flex', justifyContent: 'flex-end', gap: '0.5rem' }}>
            <button type="button" className="btn btn-secondary" onClick={onClose}>Annuler</button>
            <button type="submit" className="btn btn-primary" disabled={envoi || !pret} style={{ display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
              {envoi ? <Loader2 size={15} className="spin" /> : <CheckCircle2 size={15} />} {chequeDebite ? 'Débiter le chèque' : 'Enregistrer le règlement'}
            </button>
          </div>
        </form>
      )}
    </Modal>
  );
};

// ------------------------------------------------------------------ détail d'un bordereau
const ReclamationModal = ({ reclamation, onClose, onRegler, onAnnuler }) => (
  <Modal isOpen={Boolean(reclamation)} onClose={onClose} size="large"
    title={reclamation ? `Bordereau récapitulatif ${reclamation.Reference}` : ''}
    subtitle={reclamation ? `${reclamation.Compagnie} - période du ${dateFr(reclamation.PeriodeDebut)} au ${dateFr(reclamation.PeriodeFin)} - ${reclamation.LibelleStatut}` : ''}>
    {reclamation && (
      <>
        <div style={{ display: 'flex', gap: '1.25rem', flexWrap: 'wrap', fontSize: '0.88rem', marginBottom: '0.9rem' }}>
          <span>Primes reversées : <strong>{fcfa(reclamation.MontantPrimes)} F</strong></span>
          <span>Commissions réclamées : <strong>{fcfa(reclamation.MontantCommissions)} F</strong></span>
          <span>Réglé : <strong style={{ color: 'var(--accent-emerald)' }}>{fcfa(reclamation.MontantPaye)} F</strong></span>
          <span>Reste dû : <strong style={{ color: 'var(--accent-amber)' }}>{fcfa(reclamation.Reste)} F</strong></span>
        </div>
        <div className="table-wrapper" style={{ maxHeight: '40vh', overflow: 'auto' }}>
          <table className="data-table">
            <thead>
              <tr>
                <th>N° Police</th><th>Quittance</th><th>Client</th><th>Branche</th><th>Reversement</th>
                <th style={{ textAlign: 'right' }}>Prime reversée</th><th style={{ textAlign: 'right' }}>Commission due</th>
                <th style={{ textAlign: 'right' }}>Réglée</th><th style={{ textAlign: 'right' }}>Reste</th>
              </tr>
            </thead>
            <tbody>
              {(reclamation.Lignes || []).map((l) => (
                <tr key={l.IdDetailReversement}>
                  <td>{l.NumeroPolice}</td><td>{l.NumeroQuittance}</td><td>{l.Client}</td><td>{l.Branche}</td>
                  <td>{l.NumeroReversement} du {dateFr(l.DateReversement)}</td>
                  <td style={{ textAlign: 'right' }}>{fcfa(l.MontantReverse)}</td><td style={{ textAlign: 'right', fontWeight: 700 }}>{fcfa(l.CommissionDue)}</td>
                  <td style={{ textAlign: 'right' }}>{fcfa(l.CommissionPayee)}</td><td style={{ textAlign: 'right' }}>{fcfa(l.Reste)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {reclamation.Paiements?.length > 0 && (
          <>
            <div style={{ fontWeight: 800, margin: '1rem 0 0.4rem' }}>Règlements reçus de l'assureur</div>
            <table className="data-table">
              <thead><tr><th>Référence</th><th>Date</th><th>Mode</th><th>Référence du règlement</th><th>Banque</th><th style={{ textAlign: 'right' }}>Montant</th><th style={{ textAlign: 'right' }}>Sur ce bordereau</th><th aria-label="Image du chèque" /></tr></thead>
              <tbody>
                {reclamation.Paiements.map((p) => (
                  <tr key={p.IdPaiement}>
                    <td>{p.Reference}</td><td>{dateFr(p.DatePaiement)}</td><td>{p.Mode}</td><td>{p.ReferencePaiement}</td><td>{p.Banque}</td>
                    <td style={{ textAlign: 'right' }}>{fcfa(p.Montant)}{p.AutresBordereaux && <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>aussi {p.AutresBordereaux}</div>}</td>
                    <td style={{ textAlign: 'right', fontWeight: 700 }}>{fcfa(p.Impute ?? p.Montant)}</td>
                    <td>
                      {p.Mode === 'Chèque' && (
                        <BoutonImagesCheque origine="reglement-commission" idObjet={p.IdPaiement} sousTitre={`Chèque n° ${p.ReferencePaiement}${p.Banque ? ` · ${p.Banque}` : ''}`} />
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </>
        )}
        <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '0.5rem', marginTop: '1rem', flexWrap: 'wrap' }}>
          {reclamation.Statut === 'EMISE' && !reclamation.Paiements?.length && (
            <button type="button" className="btn btn-secondary" style={{ color: 'var(--accent-rose)', display: 'flex', alignItems: 'center', gap: '0.4rem' }} onClick={() => onAnnuler(reclamation)}><Ban size={15} /> Annuler le bordereau</button>
          )}
          <button type="button" className="btn btn-secondary"
            onClick={() => financeApi.telechargerReclamationExcel(reclamation.IdReclamation, `BORDEREAU RECAPITULATIF ${reclamation.Reference} ${reclamation.Compagnie}.xlsx`)}
            style={{ display: 'flex', alignItems: 'center', gap: '0.4rem' }}><FileSpreadsheet size={15} /> Excel</button>
          {/* Courrier de réclamation de commission et son bordereau récapitulatif, au modèle des courriers d'OREOLE */}
          <button type="button" className="btn btn-secondary" onClick={() => imprimerRecapitulatifReclamation(reclamation, documentsCompagnie(reclamation.IdCompagnie)?.Reversement || {})} style={{ display: 'flex', alignItems: 'center', gap: '0.4rem' }}><FileText size={15} /> Bordereau récapitulatif</button>
          <button type="button" className="btn btn-secondary" onClick={() => imprimerCourrierReclamation(reclamation, documentsCompagnie(reclamation.IdCompagnie)?.Reversement || {})} style={{ display: 'flex', alignItems: 'center', gap: '0.4rem' }}><Mail size={15} /> Courrier de réclamation</button>
          {reclamation.Reste > 0 && reclamation.Statut !== 'ANNULEE' && (
            <button type="button" className="btn btn-primary" onClick={() => onRegler(reclamation)} style={{ display: 'flex', alignItems: 'center', gap: '0.4rem' }}><Wallet size={15} /> Encaisser un règlement</button>
          )}
        </div>
      </>
    )}
  </Modal>
);

// ------------------------------------------------------------------ page
export const CommissionDashboardPage = () => {
  const navigate = useNavigate();
  const { success, error: toastError } = useToast();
  const [onglet, setOnglet] = useState('etat');
  const [compagnies, setCompagnies] = useState([]);
  const [banques, setBanques] = useState([]);
  const [filtres, setFiltres] = useState({ ...FILTRES_VIDES, statut: 'A_RECLAMER' });
  const [statutBordereau, setStatutBordereau] = useState('');
  const [etat, setEtat] = useState(null);
  const [selection, setSelection] = useState(new Set());
  const [periode, setPeriode] = useState(bornesMois());
  const [reclamations, setReclamations] = useState([]);
  const [detail, setDetail] = useState(null);
  const [aRegler, setARegler] = useState(null);
  const [chargement, setChargement] = useState(true);
  const [envoi, setEnvoi] = useState(false);
  const [recap, setRecap] = useState(null);
  const [chargementRecap, setChargementRecap] = useState(false);
  const [telechargement, setTelechargement] = useState(false);
  const [majLe, setMajLe] = useState(null);
  // Numéro de la dernière lecture : une réponse arrivée après un changement de filtre est écartée
  const lectureEtat = useRef(0);
  const lectureRecap = useRef(0);
  const lectureBordereaux = useRef(0);
  const tableau = useRef(null);

  useEffect(() => {
    settingsApi.getCompanies().then((l) => setCompagnies(Array.isArray(l) ? l : [])).catch(() => {});
    settingsApi.getBanques().then((l) => setBanques(Array.isArray(l) ? l : [])).catch(() => {});
  }, []);

  // silencieux : relecture automatique, sans atténuer les chiffres ni message en cas d'échec (ils restent en place)
  const chargerEtat = async ({ silencieux = false } = {}) => {
    const numero = ++lectureEtat.current;
    if (!silencieux) setChargement(true);
    try {
      const r = await financeApi.commissions(filtresRemplis(filtres));
      if (numero !== lectureEtat.current) return;
      setEtat(r);
      // Cases cochées gardées tant que leur quittance est encore à réclamer (relecture automatique pendant la préparation)
      const encore = new Set((r.Lignes || []).filter((l) => l.Statut === 'A_RECLAMER').map((l) => l.IdDetailReversement));
      setSelection((s) => (s.size ? new Set([...s].filter((id) => encore.has(id))) : s));
      setMajLe(Date.now());
    } catch (err) {
      if (!silencieux && numero === lectureEtat.current) toastError(`État des commissions indisponible : ${messageErreurApi(err)}`);
    } finally {
      if (numero === lectureEtat.current) setChargement(false);
    }
  };
  // État récapitulatif et bordereaux : mêmes filtres, sans le statut des commissions
  const paramsRecap = () => filtresRemplis({ ...filtres, statut: '' });
  const chargerRecap = async ({ silencieux = false } = {}) => {
    const numero = ++lectureRecap.current;
    if (!silencieux) setChargementRecap(true);
    try {
      const r = await financeApi.recapitulatifCommissions(paramsRecap());
      if (numero === lectureRecap.current) setRecap(r);
    } catch (err) {
      if (!silencieux && numero === lectureRecap.current) toastError(`État récapitulatif indisponible : ${messageErreurApi(err)}`);
    } finally {
      if (numero === lectureRecap.current) setChargementRecap(false);
    }
  };
  const telechargerRecap = async () => {
    setTelechargement(true);
    try {
      const periodeRecap = [filtres.du && `du ${dateFr(filtres.du)}`, filtres.au && `au ${dateFr(filtres.au)}`].filter(Boolean).join(' ') || 'toutes périodes';
      await financeApi.telechargerRecapitulatifCommissions(paramsRecap(),
        `Etat recapitulatif des commissions ${[recap?.Compagnie || 'toutes compagnies', libelleProduits(filtres.produit), periodeRecap].filter(Boolean).join(' ')}.xlsx`.replace(/\//g, '-'));
    } catch (err) {
      toastError(`Excel non téléchargé : ${messageErreurApi(err)}`);
    } finally {
      setTelechargement(false);
    }
  };
  const chargerReclamations = ({ silencieux = false } = {}) => {
    const numero = ++lectureBordereaux.current;
    return financeApi.reclamations(paramsRecap())
      .then((r) => { if (numero === lectureBordereaux.current) setReclamations(r.Reclamations || []); })
      .catch((err) => { if (!silencieux && numero === lectureBordereaux.current) toastError(`Bordereaux indisponibles : ${messageErreurApi(err)}`); });
  };

  // Chiffres relus dès qu'un filtre change ; une date tapée au clavier est lue une fois la frappe finie
  useEffect(() => {
    const minuterie = setTimeout(() => chargerEtat(), 250);
    return () => clearTimeout(minuterie);
  }, [filtres]); // eslint-disable-line react-hooks/exhaustive-deps
  // Filtres communs aux trois vues : tout sauf le statut, propre à l'état des commissions
  const affaires = [filtres.compagnie, filtres.produit, filtres.du, filtres.au, filtres.q];
  useEffect(() => {
    const minuterie = setTimeout(() => chargerReclamations(), 250);
    return () => clearTimeout(minuterie);
  }, affaires); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (onglet !== 'recapitulatif') return undefined;
    const minuterie = setTimeout(() => chargerRecap(), 250);
    return () => clearTimeout(minuterie);
  }, [onglet, ...affaires]); // eslint-disable-line react-hooks/exhaustive-deps

  const actualiser = (options) => {
    chargerEtat(options);
    chargerReclamations(options);
    if (onglet === 'recapitulatif') chargerRecap(options);
  };
  // Aucun montant figé : relus chaque minute tant que l'écran est affiché, et au retour sur l'onglet
  useActualisationAuto(() => actualiser({ silencieux: true }), majLe);

  const lignes = etat?.Lignes || [];
  const synthese = etat?.Synthese;
  const reclamables = lignes.filter((l) => l.Statut === 'A_RECLAMER');
  const cochees = lignes.filter((l) => selection.has(l.IdDetailReversement));
  const compagniesCochees = new Set(cochees.map((l) => l.IdCompagnie));
  const basculer = (l) => setSelection((s) => {
    const suivant = new Set(s);
    if (suivant.has(l.IdDetailReversement)) suivant.delete(l.IdDetailReversement); else suivant.add(l.IdDetailReversement);
    return suivant;
  });
  const filtrer = (cle) => (valeur) => setFiltres((f) => ({ ...f, [cle]: valeur }));
  const champ = (cle) => (e) => filtrer(cle)(e.target.value);
  const filtree = affaires.some(Boolean);
  const bordereauxAffiches = reclamations.filter((r) => !statutBordereau || r.Statut === statutBordereau);
  const periodeActive = PERIODES.find(([cle]) => {
    const [du, au] = bornesPeriode(cle);
    return du === filtres.du && au === filtres.au;
  })?.[0];
  const choisirPeriode = (cle) => {
    const [du, au] = bornesPeriode(cle);
    setFiltres((f) => ({ ...f, du, au }));
  };
  // Clic sur un indicateur : le tableau montre ses quittances
  const voirStatut = (statut) => {
    setFiltres((f) => ({ ...f, statut }));
    requestAnimationFrame(() => tableau.current?.scrollIntoView({ behavior: mouvementReduit() ? 'auto' : 'smooth', block: 'start' }));
  };
  const ouvrirBordereau = (id) => financeApi.reclamation(id).then(setDetail)
    .catch((err) => toastError(`Bordereau indisponible : ${messageErreurApi(err)}`));

  // Lignes du tableau (filtre de statut) : export Excel / PDF
  const totaux = etat?.Total;

  const emettre = async () => {
    if (compagniesCochees.size !== 1) {
      toastError('Un bordereau de réclamation ne concerne qu\'une compagnie : cochez des quittances d\'une seule compagnie.');
      return;
    }
    setEnvoi(true);
    try {
      const rc = await financeApi.emettreReclamation({
        IdCompagnie: [...compagniesCochees][0], PeriodeDebut: periode[0], PeriodeFin: periode[1],
        DetailsReversement: cochees.map((l) => l.IdDetailReversement),
      });
      success(`Bordereau ${rc.Reference} émis : ${fcfa(rc.MontantCommissions)} F de commissions réclamées à ${rc.Compagnie}.`);
      setDetail(rc);
      setSelection(new Set());
      chargerEtat();
      chargerReclamations();
    } catch (err) {
      toastError(`Bordereau non émis : ${messageErreurApi(err)}`);
    } finally {
      setEnvoi(false);
    }
  };

  const annuler = async (rc) => {
    const motif = await saisirTexte({
      ton: 'danger',
      titre: `Annuler le bordereau ${rc.Reference} ?`,
      message: "Indiquez, si vous le souhaitez, le motif de l'annulation : il sera ajouté aux notes du bordereau.",
      consequences: 'Ses quittances redeviendront à réclamer.',
      placeholder: "Motif de l'annulation (facultatif)…",
      minimum: 0,
      confirmer: 'Annuler le bordereau',
      annuler: 'Garder le bordereau',
    });
    if (motif === null) return;
    try {
      await financeApi.annulerReclamation(rc.IdReclamation, motif);
      success(`Bordereau ${rc.Reference} annulé : ses quittances sont de nouveau à réclamer.`);
      setDetail(null);
      chargerEtat();
      chargerReclamations();
    } catch (err) {
      toastError(messageErreurApi(err));
    }
  };

  const exporterEtat = (format) => {
    const libelle = FILTRES_STATUT.find(([v]) => v === filtres.statut)?.[1] || '';
    const charge = {
      filename: `Etat_Commissions_${aujourdhui()}`,
      title: `ÉTAT DES COMMISSIONS - ${libelle.toUpperCase()}`,
      subtitle: [filtres.du && `reversements du ${dateFr(filtres.du)}`, filtres.au && `au ${dateFr(filtres.au)}`].filter(Boolean).join(' '),
      metadata: {
        'Compagnie': libelleCompagnie(compagnies, filtres.compagnie) || 'Toutes les compagnies', 'Produit': libelleProduits(filtres.produit) || 'Tous les produits',
        ...(filtres.q ? { 'Recherche': filtres.q } : {}),
        'Quittances': String(totaux?.Nombre || 0), 'Primes reversées': `${fcfa(totaux?.PrimesReversees)} F`,
        'Commissions dues': `${fcfa(totaux?.CommissionDue)} F`, 'Commissions encaissées': `${fcfa(totaux?.CommissionPayee)} F`, 'Reste dû': `${fcfa(totaux?.Reste)} F`,
      },
      headers: ['Compagnie', 'N° Police', 'Quittance', 'Client', 'Branche', 'Reversement', 'Prime reversée', 'Commission due', 'Encaissée', 'Reste', 'Statut'],
      rows: lignes.map((l) => [l.Compagnie, l.NumeroPolice, l.NumeroQuittance, l.Client, l.Branche, `${l.NumeroReversement} ${dateFr(l.DateReversement)}`,
        fcfa(l.MontantReverse), fcfa(l.CommissionDue), fcfa(l.CommissionPayee), fcfa(l.Reste), l.LibelleStatut]),
      totals: ['TOTAL', '', '', '', '', '', fcfa(totaux?.PrimesReversees), fcfa(totaux?.CommissionDue), fcfa(totaux?.CommissionPayee), fcfa(totaux?.Reste), ''],
    };
    if (format === 'excel') exportToExcel(charge); else exportToPdf(charge);
  };

  return (
    <div className="cockpit" style={{ paddingBottom: '2rem' }}>
      <div className="glass-panel cockpit-entete">
        <div>
          <span className="cockpit-surtitre">
            <CalendarDays size={13} aria-hidden="true" />
            Chiffre d'affaires du cabinet{majLe ? ` - à jour à ${heureMaj(majLe)}` : ''}
          </span>
          <h1 className="title-xl">Commissions du cabinet</h1>
          <p>
            Réclamées à chaque compagnie par un bordereau récapitulatif des quittances reversées, puis encaissées à réception
            du règlement de l'assureur.
          </p>
        </div>
        <div className="cockpit-raccourcis">
          <button type="button" className="btn btn-secondary" onClick={() => navigate('/admin/cheques-commissions')}><Banknote size={16} /><span>Chèques</span></button>
          <button type="button" className="btn btn-secondary" onClick={() => actualiser()} aria-busy={chargement} title="Relire les chiffres">
            <RefreshCw size={16} className={chargement ? 'spin' : undefined} /><span>Actualiser</span>
          </button>
        </div>
      </div>

      <div className="cockpit-segments cm-onglets" role="tablist" aria-label="Commissions du cabinet">
        <Onglet actif={onglet === 'etat'} onClick={() => setOnglet('etat')} icone={Coins}>État des commissions</Onglet>
        <Onglet actif={onglet === 'recapitulatif'} onClick={() => setOnglet('recapitulatif')} icone={ClipboardList}>État récapitulatif payées / en attente</Onglet>
        <Onglet actif={onglet === 'bordereaux'} onClick={() => setOnglet('bordereaux')} icone={FileText} compte={bordereauxAffiches.length}>Bordereaux de réclamation</Onglet>
      </div>

      <div className="glass-panel cm-filtres">
        <ChampCompagnie id="cm-cie" className="cm-compagnie" compagnies={compagnies} valeur={filtres.compagnie} onChange={filtrer('compagnie')} />
        <ChampProduit id="cm-produit" valeur={filtres.produit} onChange={filtrer('produit')} />
        <ChampRecherche id="cm-q" className="cm-recherche" valeur={filtres.q} onChange={filtrer('q')} placeholder="Client, police, quittance, bordereau…" />
        {onglet === 'bordereaux' && <ChampChoix id="cm-statut-bordereau" libelle="Statut" tous="Tous les statuts" options={STATUTS_BORDEREAU} valeur={statutBordereau} onChange={setStatutBordereau} />}
        <div className="form-group">
          <label className="form-label" htmlFor="cm-du">{onglet === 'bordereaux' ? 'Bordereaux émis du' : 'Primes reversées du'}</label>
          <input id="cm-du" type="date" className="form-control" value={filtres.du} onChange={champ('du')} />
        </div>
        <div className="form-group">
          <label className="form-label" htmlFor="cm-au">au</label>
          <input id="cm-au" type="date" className="form-control" value={filtres.au} onChange={champ('au')} />
        </div>
        <div className="cockpit-segments" role="group" aria-label={onglet === 'bordereaux' ? "Période d'émission" : 'Période de reversement'}>
          {PERIODES.map(([cle, libelle]) => (
            <button key={cle} type="button" aria-pressed={periodeActive === cle} className={periodeActive === cle ? 'actif' : ''} onClick={() => choisirPeriode(cle)}>
              {libelle}
            </button>
          ))}
        </div>
        <EffacerFiltres actif={filtree || (onglet === 'bordereaux' && Boolean(statutBordereau))} onClick={() => { setFiltres((f) => ({ ...FILTRES_VIDES, statut: f.statut })); setStatutBordereau(''); }} />
        {onglet === 'recapitulatif' && (
          <div className="cm-actions">
            <button type="button" className="btn btn-secondary" onClick={() => imprimerEtatRecapitulatifCommissions(recap)} disabled={!recap || chargementRecap}>
              <Printer size={15} /> Imprimer
            </button>
            <button type="button" className="btn btn-secondary" onClick={telechargerRecap} disabled={!recap || telechargement}>
              {telechargement ? <Loader2 size={15} className="spin" /> : <FileSpreadsheet size={15} />} Excel
            </button>
          </div>
        )}
      </div>

      {onglet === 'etat' && (
        <>
          {synthese && (
            <div className={`cockpit${chargement ? ' cockpit-chargement' : ''}`} aria-busy={chargement}>
              <IndicateursCommissions s={synthese} voirStatut={voirStatut} />
              <div className="cm-colonnes">
                <Section
                  titre="Avancement par compagnie"
                  icone={Coins}
                  action={filtres.compagnie && (
                    <button type="button" className="btn btn-secondary cockpit-voir" onClick={() => setFiltres((f) => ({ ...f, compagnie: '' }))}>
                      Toutes les compagnies
                    </button>
                  )}
                >
                  {synthese.ParCompagnie?.length ? (
                    <AvancementCompagnies compagnies={synthese.ParCompagnie} filtree={Boolean(filtres.compagnie)}
                      onChoisir={(id) => setFiltres((f) => ({ ...f, compagnie: String(id) }))} />
                  ) : <Vide>Aucune quittance reversée pour ces critères.</Vide>}
                </Section>
                <Section titre="Derniers règlements reçus" icone={Banknote}>
                  <DerniersReglements reglements={synthese.Encaissements?.Derniers || []} onOuvrir={ouvrirBordereau} />
                </Section>
              </div>
            </div>
          )}

          <section ref={tableau} className="glass-panel cockpit-section cm-tableau">
            <div className="cm-tableau-entete">
              <div className="cockpit-segments cm-statuts" role="group" aria-label="Commissions affichées">
                {FILTRES_STATUT.map(([valeur, libelle, cle]) => (
                  <button key={cle} type="button" aria-pressed={filtres.statut === valeur} className={filtres.statut === valeur ? 'actif' : ''}
                    onClick={() => setFiltres((f) => ({ ...f, statut: valeur }))}>
                    {libelle}
                    {synthese?.Compteurs?.[cle] && <span className="cm-compte">{nombre(synthese.Compteurs[cle].Nombre)}</span>}
                  </button>
                ))}
              </div>
              <div className="cm-actions">
                <button type="button" className="btn btn-secondary" onClick={() => exporterEtat('excel')} disabled={!etat} title="Excel"><FileSpreadsheet size={15} /> Excel</button>
                <button type="button" className="btn btn-secondary" onClick={() => exporterEtat('pdf')} disabled={!etat} title="PDF"><FileText size={15} /> PDF</button>
              </div>
            </div>
            <div className="table-wrapper" style={{ maxHeight: '55vh', overflow: 'auto' }}>
              <table className={`data-table${chargement && etat ? ' cockpit-chargement' : ''}`} aria-busy={chargement}>
                <thead>
                  <tr>
                    <th aria-label="Sélection" />
                    <th>Compagnie</th><th>N° Police</th><th>Quittance</th><th>Client</th><th>Branche</th><th>Reversement</th>
                    <th style={DROITE}>Prime reversée</th><th style={DROITE}>Commission due</th>
                    <th style={DROITE}>Encaissée</th><th style={DROITE}>Reste</th><th>Statut</th>
                  </tr>
                </thead>
                <tbody>
                  {!etat && chargement ? <SqueletteLignes colonnes={12} lignes={6} /> : lignes.map((l) => (
                    <tr key={l.IdDetailReversement} style={selection.has(l.IdDetailReversement) ? { background: 'var(--primary-glow)' } : undefined}>
                      <td>{l.Statut === 'A_RECLAMER' && (
                        <input type="checkbox" checked={selection.has(l.IdDetailReversement)} onChange={() => basculer(l)} aria-label={`Réclamer ${l.NumeroQuittance}`} />
                      )}</td>
                      <td>{l.Compagnie}</td><td>{l.NumeroPolice}</td>
                      <td style={{ fontFamily: 'var(--font-mono)', fontSize: '0.8rem' }}>{l.NumeroQuittance}</td>
                      <td>{l.Client}</td><td>{l.Branche}</td><td>{l.NumeroReversement} du {dateFr(l.DateReversement)}</td>
                      <td style={DROITE}>{fcfa(l.MontantReverse)}</td><td style={{ ...DROITE, fontWeight: 700 }}>{fcfa(l.CommissionDue)}</td>
                      <td style={{ ...DROITE, color: l.CommissionPayee > 0 ? 'var(--accent-emerald)' : undefined, fontWeight: l.CommissionPayee > 0 ? 700 : undefined }}>{fcfa(l.CommissionPayee)}</td>
                      <td style={DROITE}>{fcfa(l.Reste)}</td>
                      <td title={l.Reclamation || undefined}><StatusBadge label={l.LibelleStatut} color={COULEURS[l.Statut]} /></td>
                    </tr>
                  ))}
                  {etat && !lignes.length && <tr><td colSpan={12} style={{ textAlign: 'center', color: 'var(--text-muted)', padding: '1.5rem' }}>
                    Aucune quittance reversée (et payée à la compagnie) pour ces critères.
                  </td></tr>}
                </tbody>
              </table>
            </div>
            {reclamables.length > 0 && (
              <div style={{ display: 'flex', gap: '1rem', alignItems: 'flex-end', flexWrap: 'wrap', marginTop: '1rem', borderTop: '1px solid var(--border-subtle)', paddingTop: '0.9rem' }}>
                <div style={{ fontSize: '0.9rem' }}>
                  <div>
                    <button type="button" className="btn btn-link" style={{ padding: 0 }} onClick={() => setSelection(new Set(reclamables.map((l) => l.IdDetailReversement)))}>Tout cocher</button>
                    {' - '}<strong>{cochees.length}</strong> quittance(s) cochée(s) : <strong style={{ fontSize: '1.05rem' }}>{fcfa(cochees.reduce((s, l) => s + l.CommissionDue, 0))} F</strong> de commissions
                  </div>
                  {compagniesCochees.size > 1 && <div style={{ color: 'var(--accent-rose)', fontSize: '0.8rem' }}>Plusieurs compagnies cochées : un bordereau par compagnie.</div>}
                </div>
                <div className="form-group" style={{ margin: '0 0 0 auto' }}>
                  <label className="form-label" htmlFor="cm-p1">Période du</label>
                  <input id="cm-p1" type="date" className="form-control" value={periode[0]} onChange={(e) => setPeriode([e.target.value, periode[1]])} />
                </div>
                <div className="form-group" style={{ margin: 0 }}>
                  <label className="form-label" htmlFor="cm-p2">au</label>
                  <input id="cm-p2" type="date" className="form-control" value={periode[1]} onChange={(e) => setPeriode([periode[0], e.target.value])} />
                </div>
                <button type="button" className="btn btn-primary" disabled={!cochees.length || envoi} onClick={emettre} style={{ display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
                  {envoi ? <Loader2 size={15} className="spin" /> : <Send size={15} />} Émettre le bordereau récapitulatif
                </button>
              </div>
            )}
          </section>
        </>
      )}

      {onglet === 'recapitulatif' && (
        <>
          <p style={{ margin: 0, fontSize: '0.8rem', color: 'var(--text-secondary)' }}>
            Commissions des primes reversées sur la période, situation au {dateFr(recap?.Situation || aujourdhui())} :
            commissions dues = payées + en attente de paiement (réclamées à l'assureur ou pas encore réclamées).
          </p>
          {recap && (
            <div className={`cockpit${chargementRecap ? ' cockpit-chargement' : ''}`} aria-busy={chargementRecap}>
              <EtatRecapitulatif recap={recap} />
            </div>
          )}
          {!recap && chargementRecap && <Vide>Chargement…</Vide>}
        </>
      )}

      {onglet === 'bordereaux' && (
        <div className="glass-panel cockpit-section">
          <div className="table-wrapper">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Référence</th><th>Compagnie</th><th>Période</th><th>Émis le</th><th style={DROITE}>Quittances</th>
                  <th style={DROITE}>Commissions</th><th style={DROITE}>Réglé</th><th style={DROITE}>Reste</th><th>Statut</th><th aria-label="Actions" />
                </tr>
              </thead>
              <tbody>
                {bordereauxAffiches.map((r) => (
                  <tr key={r.IdReclamation}>
                    <td style={{ fontFamily: 'var(--font-mono)' }}>{r.Reference}</td><td>{r.Compagnie}</td>
                    <td>{dateFr(r.PeriodeDebut)} – {dateFr(r.PeriodeFin)}</td><td>{dateFr(r.DateEmission)}</td>
                    <td style={DROITE}>{r.NombreQuittances}</td><td style={{ ...DROITE, fontWeight: 700 }}>{fcfa(r.MontantCommissions)}</td>
                    <td style={{ ...DROITE, color: r.MontantPaye > 0 ? 'var(--accent-emerald)' : undefined }}>{fcfa(r.MontantPaye)}</td><td style={DROITE}>{fcfa(r.Reste)}</td>
                    <td><StatusBadge label={r.LibelleStatut} color={COULEURS[r.Statut]} /></td>
                    <td style={{ whiteSpace: 'nowrap', textAlign: 'right' }}>
                      <button type="button" className="btn btn-secondary" style={{ padding: '0.25rem 0.55rem' }} onClick={() => ouvrirBordereau(r.IdReclamation)}>Détail</button>{' '}
                      {r.Reste > 0 && r.Statut !== 'ANNULEE' && (
                        <button type="button" className="btn btn-primary" style={{ padding: '0.25rem 0.55rem' }} onClick={() => setARegler(r)}>Encaisser</button>
                      )}
                    </td>
                  </tr>
                ))}
                {!bordereauxAffiches.length && <tr><td colSpan={10} style={{ textAlign: 'center', color: 'var(--text-muted)', padding: '1.5rem' }}>
                  {filtree || statutBordereau ? 'Aucun bordereau de réclamation pour ces critères.' : 'Aucun bordereau de réclamation émis.'}
                </td></tr>}
              </tbody>
            </table>
          </div>
        </div>
      )}

      <ReclamationModal reclamation={detail} onClose={() => setDetail(null)} onRegler={(r) => { setDetail(null); setARegler(r); }} onAnnuler={annuler} />
      <ReglementModal reclamation={aRegler} banques={banques} onClose={() => setARegler(null)}
        onEnregistre={(r) => { setARegler(null); setDetail(r); actualiser(); }} />
    </div>
  );
};

export default CommissionDashboardPage;
