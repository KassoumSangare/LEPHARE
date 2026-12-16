import React, { useEffect, useState } from 'react';
import { Paperclip } from 'lucide-react';
import { contractApi, documentsAutoApi, dommagesApi } from '../../../api/endpoints';
import { printContratFacture, printContratConditionsParticulieres, estDevisVoyage, estDevisDommages, printCotationDommagesContrat, printPieceDommages, printFactureOreoleMinene } from '../../../utils/exportUtils';
import { estDevisSante, imprimerDocumentSante } from '../../../utils/impressionsSante';
import { estAvenantPolice, imprimerAvenantPolice } from '../../../utils/impressionsAvenants';
import { FenetrePieceJointe, usePieceJointe } from '../../../components/common/PieceJointe';
import { Modal } from '../../../components/common/Modal';
import { TYPES_PIECES_AUTO } from '../../../utils/lectureDocumentsAuto';
import { exporterRisquesAuto } from '../../../utils/risquesAuto';
import { useToast } from '../../../context/ToastContext';
import { PiecesFlotteAuto, PiecesVehiculeAuto } from '../quotes/PiecesVehiculeAuto';
import { ContractDocumentsModal } from './ContractDocumentsModal';
import { ReleveCompteModal } from './ReleveCompteModal';
import { CourrierRenouvellementModal } from '../clients/CourrierRenouvellementModal';

/* =========================================================================
   DOCUMENTS IMPRIMABLES D'UN CONTRAT
   Liste de la fiche contrat (rubrique « Documents »), selon la branche du contrat ; partagée avec les Affaires
   antérieures, dont chaque saisie est un contrat (demande du 2026-10-27 : « proposer les mêmes modes d'impression
   que le module contrat »).
   ========================================================================= */

/**
 * contract : contrat normalisé (contractApi.getContractDetail), null tant qu'aucun n'est choisi.
 * Renvoie documents [{ cle, libelle, action, ouvrir, fenetre }] (fenetre : le document s'ouvre dans une fenêtre de
 * l'application, relevé de compte, attestation ou carte brune, et non dans l'aperçu d'impression), fenetres (à
 * placer dans la page), mineneConnexes (IA et RC rattachées à une police Santé MINENE) et ouvrirReleve.
 */
export const useDocumentsContrat = (contract, idContrat, { onSaveContract } = {}) => {
  const { success, error: toastError } = useToast();
  const contrat = contract || {};
  const id = contrat.idcontrat || idContrat;
  // Voyage : l'attestation d'assurance et d'assistance voyage est le seul document imprimé
  const contratVoyage = Boolean(contract) && estDevisVoyage(contrat);
  // Dommages : relevé de compte (quittance du modèle OREOLE), cotation de son devis et pièces de la catégorie
  const contratDommages = Boolean(contract) && estDevisDommages(contrat);
  // Santé : barème MINENE, liste des assurés et ayants droit de l'IA MINENE (comme URANUS)
  const contratSante = Boolean(contract) && estDevisSante(contrat);
  const idProduit = Number(contrat.raw?.idproduit?.id_produit ?? contrat.raw?.idproduit?.IdProduit ?? contrat.raw?.idproduit) || 0;
  const contratRc = idProduit === 8 || /responsabilit/i.test(String(contrat.produit || ''));
  // Attestation et carte brune : Automobile (produit 1) seulement (demande du 2026-11-30). La branche normalisée ne
  // sert qu'à défaut de produit : brancheDuProduit range en « Auto » un produit qu'elle ne reconnaît pas.
  const contratAuto = idProduit ? idProduit === 1 : Boolean(contract) && contrat.branche === 'Auto'
    && !contratVoyage && !contratDommages && !contratSante && !contratRc;

  const [releveOuvert, setReleveOuvert] = useState(false);
  const [fenetreDocument, setFenetreDocument] = useState(null);
  // Fichier téléversé à l'enregistrement du devis (MRH, RC, MRP), recopié sur le contrat à la confirmation
  const pieceJointe = usePieceJointe('contrat', contract ? id : null);
  const [pieceOuverte, setPieceOuverte] = useState(false);

  // Automobile : carte grise, visite technique et preuve de paiement du véhicule (pièces du devis d'origine), à consulter ou
  // à compléter après l'émission ; flotte : pièces de chaque véhicule
  const contratAutoMono = contratAuto && !contrat.raw?.flotte;
  const contratAutoFlotte = contratAuto && Boolean(contrat.raw?.flotte);
  const [piecesVehicule, setPiecesVehicule] = useState(null);
  const [piecesVehiculeOuvertes, setPiecesVehiculeOuvertes] = useState(false);
  useEffect(() => {
    let actif = true;
    if (id && (contratAutoMono || contratAutoFlotte) && !piecesVehiculeOuvertes) {
      documentsAutoApi.lister({ contrat: id })
        .then((r) => { if (actif) setPiecesVehicule({ documents: r.Documents || [], vehicules: r.Vehicules || [] }); })
        .catch(() => { if (actif) setPiecesVehicule(null); });
    }
    return () => { actif = false; };
  }, [id, contratAutoMono, contratAutoFlotte, piecesVehiculeOuvertes]);
  const resumePiecesVehicule = (() => {
    if (!piecesVehicule) return '';
    const { documents, vehicules } = piecesVehicule;
    if (contratAutoFlotte) {
      if (!documents.length) return 'Aucune pièce';
      const avecPieces = vehicules.filter((v) => documents.some((d) => d.Vehicule === v.Vehicule)).length;
      return `${documents.length} pièce${documents.length > 1 ? 's' : ''}, ${avecPieces} véhicule${avecPieces > 1 ? 's' : ''} sur ${vehicules.length}`;
    }
    return TYPES_PIECES_AUTO.filter((t) => documents.some((d) => d.Type === t.cle)).map((t) => t.libelle).join(', ') || 'Aucune pièce';
  })();

  // Dommages : documents de production de la catégorie (ex. « Garantie de soumission » d'une caution de soumission,
  // Réglages Dommages), proposés d'après le risque saisi
  const [documentsDommages, setDocumentsDommages] = useState([]);
  useEffect(() => {
    let actif = true;
    setDocumentsDommages([]);
    if (id && contratDommages) {
      dommagesApi.documentsContrat(id)
        .then((d) => { if (actif) setDocumentsDommages(d.Documents || []); })
        .catch(() => {});
    }
    return () => { actif = false; };
  }, [id, contratDommages]);

  const [mineneConnexes, setMineneConnexes] = useState(null);
  useEffect(() => {
    let actif = true;
    setMineneConnexes(null);
    if (idContrat) contractApi.getMineneConnexes(idContrat).then((d) => { if (actif) setMineneConnexes(d); }).catch(() => {});
    return () => { actif = false; };
  }, [idContrat]);

  // IA ou RC chef de famille MINENE : police Santé MINENE qu'elle porte en police connexe (facture MINENE commune)
  const saisieConnexe = String(contrat.raw?.numeropoliceconnexe || '').trim();
  const policeConnexe = !contratSante && [2, 8].includes(idProduit) && !/^(RAS|NEANT|NÉANT|NA|-+)$/i.test(saisieConnexe) ? saisieConnexe : '';
  const [policeSanteMinene, setPoliceSanteMinene] = useState(null);
  useEffect(() => {
    let actif = true;
    setPoliceSanteMinene(null);
    if (policeConnexe) contractApi.getPoliceMinene(policeConnexe).then((p) => { if (actif) setPoliceSanteMinene(p); }).catch(() => {});
    return () => { actif = false; };
  }, [policeConnexe]);
  const idContratFactureMinene = mineneConnexes?.Minene ? (contrat.raw?.idcontrat || id) : policeSanteMinene?.IdContrat;

  const imprimer = (cle, libelle, ouvrir) => ({ cle, libelle, action: 'Imprimer', ouvrir, fenetre: false });
  const exporterVehicules = () => exporterRisquesAuto({ contrat: id })
    .then(() => success('Le fichier Excel des véhicules a été téléchargé.'))
    .catch((err) => toastError(err.message));
  // Courrier de renouvellement des branches hormis la Santé (modèle OREOLE « plus divers », 2026-12-01) : contrats en cours du
  // client renouvelés le même jour que celui-ci ; ni IA ou RC MINENE, ni contrat qui ne se renouvelle pas (règle du 2026-12-02,
  // production/contrats_renouvelables.py : Voyage annuel compris, Transport exclu sauf police annuelle hors GUCE ; sans cette
  // information, ni Voyage ni Transport)
  const [courrierOuvert, setCourrierOuvert] = useState(false);
  const seRenouvelle = contrat.raw?.se_renouvelle ?? (!contratVoyage && ![3, 6].includes(idProduit));
  const courrierAutresBranches = Boolean(contract) && !contratSante && idProduit !== 5 && seRenouvelle && !idContratFactureMinene;
  const finPeriode = String(contrat.raw?.dateexpiration || contrat.date_expiration || '').slice(0, 10);
  const lendemainFin = /^\d{4}-\d{2}-\d{2}$/.test(finPeriode)
    ? new Date(Date.parse(`${finPeriode}T00:00:00Z`) + 86400000).toISOString().slice(0, 10) : '';
  // Avenant de retrait, de résiliation ou de changement d'immatriculation : l'avenant à signer
  const codeAvenant = String((contrat.raw?.idavenant && typeof contrat.raw.idavenant === 'object' ? contrat.raw.idavenant.CodeAvenant : '') || '').trim();
  const documents = !contract ? [] : [
    ...(estAvenantPolice(codeAvenant) ? [imprimer('avenant', 'Avenant', () => imprimerAvenantPolice(id))] : []),
    ...(contratDommages ? [
      { cle: 'releve', libelle: 'Quittance - relevé de compte', action: 'Imprimer', ouvrir: () => setReleveOuvert(true), fenetre: true },
      imprimer('cotation', 'Cotation d’assurance', () => printCotationDommagesContrat(contrat)),
      // Pièces de production (compte rendu du 12-10-2026) : facture de prime au modèle OREOLE et documents de la
      // catégorie, ex. « Garantie de soumission »
      ...[['facture', 'Facture de prime'], ...documentsDommages.map((d) => [d.Id, d.Titre.charAt(0) + d.Titre.slice(1).toLowerCase()])]
        .map(([piece, libelle]) => imprimer(`piece-${piece}`, libelle, () => printPieceDommages(id, piece))),
    ] : []),
    // Dommages : la facture de prime est celle du modèle OREOLE ci-dessus ; autres branches : même modèle (printFacturePrime),
    // sauf la Multirisque Professionnelle qui garde sa facture (2026-12-03) ; Voyage : facture d'une ristourne seulement
    ...((!contratVoyage || Number(contrat.prime_totale) < 0) && !contratDommages ? [imprimer('facture', idProduit === 7 || contrat.branche === 'MRP' ? 'Facture' : 'Facture de prime', () => printContratFacture(contrat))] : []),
    imprimer('cp', contratVoyage ? 'Attestation d’assurance et d’assistance voyage' : 'Conditions particulières',
      () => printContratConditionsParticulieres(contrat)),
    // Santé (gabarits URANUS) : liste des assurés ; MINENE : barème et ayants droit de l'IA MINENE de la police
    ...(contratSante ? [
      ...(mineneConnexes?.Minene ? [['bareme', 'Barème MINENE']] : []),
      ['affilies', 'Liste des assurés'],
      ['bordereau', 'Bordereau récapitulatif des primes par assuré'],
      ...(mineneConnexes?.Minene ? [['ayants', 'Liste des ayants droit (IA MINENE)']] : []),
    ].map(([type, libelle]) => imprimer(`sante-${type}`, libelle, () => imprimerDocumentSante(type, { idcontrat: contrat.raw?.idcontrat || id }))) : []),
    // MINENE (police Santé, ou IA / RC qui lui est rattachée) : facture des trois assurances, à l'en-tête du client
    ...(idContratFactureMinene ? [imprimer('facture-minene', 'Facture MINENE',
      () => imprimerDocumentSante('facture', { idcontrat: idContratFactureMinene }))] : []),
    // Même package MINENE au modèle de facture OREOLE (demande du 2026-12-03)
    ...(idContratFactureMinene ? [imprimer('facture-oreole', 'Facture Oréole',
      () => printFactureOreoleMinene({ idcontrat: idContratFactureMinene }))] : []),
    // Renouvellement MINENE : courrier au modèle OREOLE (« COURRIER DE RENOUVELLEMENT_MINENE », 2026-12-01)
    ...(idContratFactureMinene && codeAvenant === 'REN' ? [imprimer('courrier-minene', 'Courrier de renouvellement',
      () => imprimerDocumentSante('courrier', { idcontrat: idContratFactureMinene }))] : []),
    ...(courrierAutresBranches ? [{ cle: 'courrier-renouvellement', libelle: 'Courrier de renouvellement', action: 'Imprimer',
      ouvrir: () => setCourrierOuvert(true), fenetre: true }] : []),
    // Automobile seulement : aucune autre branche n'a d'attestation automobile ni de carte brune
    ...(contratAuto ? [
      { cle: 'attestation', libelle: 'Editions Attestation', action: 'Editer', ouvrir: () => setFenetreDocument('attestation'), fenetre: true },
      { cle: 'carte_brune', libelle: 'Carte Brune', action: 'Imprimer', ouvrir: () => setFenetreDocument('carte_brune'), fenetre: true },
    ] : []),
    ...(contratAutoMono || contratAutoFlotte ? [
      { cle: 'pieces-vehicule', libelle: contratAutoFlotte ? 'Pièces des véhicules' : 'Pièces du véhicule', detail: resumePiecesVehicule,
        action: 'Consulter', ouvrir: () => setPiecesVehiculeOuvertes(true), fenetre: true },
      { cle: 'excel-vehicules', libelle: contratAutoFlotte ? 'Excel des véhicules pour NSIA' : 'Excel du véhicule pour NSIA',
        action: 'Exporter', ouvrir: exporterVehicules, fenetre: false },
    ] : []),
    ...(pieceJointe?.Presente ? [
      { cle: 'piece-jointe', libelle: 'Pièce jointe', detail: pieceJointe.Nom, action: 'Consulter', ouvrir: () => setPieceOuverte(true), fenetre: true },
    ] : []),
  ];

  const fenetres = (
    <>
      {/* Clé : valeurs de l'attestation reprises du contrat affiché (fenêtre montée avant son chargement) */}
      <ContractDocumentsModal
        key={id || 'aucun'}
        isOpen={Boolean(contract) && Boolean(fenetreDocument)}
        onClose={() => setFenetreDocument(null)}
        docType={fenetreDocument}
        contract={contract}
        onSaveContract={onSaveContract}
      />
      {/* Relevé de compte (quittance remise au client, modèle OREOLE) */}
      <ReleveCompteModal isOpen={releveOuvert} onClose={() => setReleveOuvert(false)} idContrat={id} />
      <FenetrePieceJointe type="contrat" id={id} fiche={pieceJointe} isOpen={pieceOuverte} onClose={() => setPieceOuverte(false)} />
      {(contratAutoMono || contratAutoFlotte) && (
        <Modal isOpen={piecesVehiculeOuvertes} onClose={() => setPiecesVehiculeOuvertes(false)}
          title={contratAutoFlotte ? 'Pièces des véhicules' : 'Pièces du véhicule'} subtitle={contrat.numeropolice || ''} maxWidth="min(1000px, 96vw)">
          {piecesVehiculeOuvertes && (contratAutoFlotte ? <PiecesFlotteAuto cible={{ contrat: id }} /> : <PiecesVehiculeAuto cible={{ contrat: id }} titre="" />)}
        </Modal>
      )}
      {courrierAutresBranches && (
        <CourrierRenouvellementModal isOpen={courrierOuvert} onClose={() => setCourrierOuvert(false)}
          requete={{ contrat: contrat.raw?.idcontrat || id }} dateRenouvellement={lendemainFin} />
      )}
    </>
  );

  return { documents, fenetres, mineneConnexes, ouvrirReleve: () => setReleveOuvert(true) };
};

/** Liste des documents : libellé et bouton « Imprimer » (ou « Editer ») ; onChoisir(document) au clic. */
export const ListeDocumentsContrat = ({ documents, onChoisir = (d) => d.ouvrir() }) => (
  <div style={{ display: 'flex', flexDirection: 'column', gap: '0.85rem', fontSize: '0.9rem' }}>
    {documents.map((d, i) => (
      <div key={d.cle} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '0.75rem', padding: '0.5rem 0', borderBottom: i < documents.length - 1 ? '1px solid var(--border-subtle)' : 'none' }}>
        <span style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', fontWeight: 600 }}>
          <Paperclip size={16} color="#94a3b8" />
          <span style={{ color: 'var(--text-primary)' }}>{d.libelle}</span>
          {d.detail && <span style={{ color: 'var(--text-muted)', fontWeight: 400, fontSize: '0.8rem', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', maxWidth: '22rem' }} title={d.detail}>{d.detail}</span>}
        </span>
        <button
          type="button"
          className="btn-link"
          style={{ color: '#3b82f6', background: 'none', border: 'none', cursor: 'pointer', fontWeight: 600, fontSize: '0.875rem' }}
          onClick={() => onChoisir(d)}
        >
          {d.action}
        </button>
      </div>
    ))}
  </div>
);
