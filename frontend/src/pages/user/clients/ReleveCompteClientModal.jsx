import React, { useEffect, useMemo, useState } from 'react';
import { Loader2, Printer } from 'lucide-react';
import { Modal } from '../../../components/common/Modal';
import { customerApi } from '../../../api/endpoints';
import { messageErreurApi } from '../../../utils/financeUtils';
import { printExtraitCompte } from '../../../utils/exportUtils';

/* =========================================================================
   EXTRAIT DE COMPTE D'UN CLIENT (demande du 2026-12-03, modèle OREOLE « releve de compte.pdf ») : période au choix (année
   en cours d'emblée), quittances de la période et quittances non soldées, devis de la période (renouvellements et
   incorporations cochés d'emblée, autres devis à afficher au besoin) ; impression des lignes cochées.
   Données : production/releve_compte.extrait_compte_client.
   ========================================================================= */

const montant = (v) => Math.round(Number(v) || 0).toLocaleString('fr-FR');
const dateFr = (v) => (v ? String(v).slice(0, 10).split('-').reverse().join('/') : '-');
const annee = new Date().getFullYear();

export const ReleveCompteClientModal = ({ isOpen, onClose, idClient, nomClient }) => {
  const [du, setDu] = useState(`${annee}-01-01`);
  const [au, setAu] = useState(`${annee}-12-31`);
  const [donnees, setDonnees] = useState(null);
  const [erreur, setErreur] = useState('');
  const [chargement, setChargement] = useState(false);
  const [choix, setChoix] = useState(new Map());
  const [autresDevis, setAutresDevis] = useState(false);

  useEffect(() => {
    if (!isOpen || !idClient || !du || !au) return undefined;
    if (du > au) {
      setErreur('La date de début dépasse la date de fin.');
      return undefined;
    }
    let actif = true;
    setChargement(true);
    setErreur('');
    customerApi.getReleveCompte(idClient, { du, au })
      .then((d) => { if (actif) { setDonnees(d); setChoix(new Map()); } })
      .catch((err) => { if (actif) setErreur(messageErreurApi(err)); })
      .finally(() => { if (actif) setChargement(false); });
    return () => { actif = false; };
  }, [isOpen, idClient, du, au]);

  const lignes = donnees?.Lignes || [];
  const retenue = (l) => (choix.has(l.Cle) ? choix.get(l.Cle) : l.Retenue);
  const autres = lignes.filter((l) => l.Nature === 'Devis' && !l.Retenue);
  const visibles = lignes.filter((l) => autresDevis || !(l.Nature === 'Devis' && !l.Retenue) || retenue(l));
  const retenues = useMemo(() => lignes.filter(retenue), [lignes, choix]); // eslint-disable-line react-hooks/exhaustive-deps
  const total = (champ) => retenues.reduce((t, l) => t + (Number(l[champ]) || 0), 0);
  const basculer = (l) => setChoix((m) => new Map(m).set(l.Cle, !retenue(l)));

  const imprimer = () => printExtraitCompte(donnees, retenues);

  return (
    <Modal isOpen={isOpen} onClose={onClose} size="large" title="Relevé de compte" subtitle={nomClient}>
      <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
        <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'flex-end', gap: '0.75rem' }}>
          <label style={{ display: 'flex', flexDirection: 'column', gap: '0.25rem', fontSize: '0.8rem' }}>Du
            <input type="date" className="form-control" value={du} onChange={(e) => setDu(e.target.value)} />
          </label>
          <label style={{ display: 'flex', flexDirection: 'column', gap: '0.25rem', fontSize: '0.8rem' }}>Au
            <input type="date" className="form-control" value={au} onChange={(e) => setAu(e.target.value)} />
          </label>
          {autres.length > 0 && (
            <label style={{ display: 'flex', alignItems: 'center', gap: '0.4rem', fontSize: '0.85rem', paddingBottom: '0.5rem' }}>
              <input type="checkbox" checked={autresDevis} onChange={(e) => setAutresDevis(e.target.checked)} />
              Autres devis de la période ({autres.length})
            </label>
          )}
          {chargement && <Loader2 size={16} className="spin" style={{ marginBottom: '0.6rem' }} />}
        </div>

        {erreur && <p style={{ color: '#f87171', margin: 0 }}>{erreur}</p>}
        {donnees && !erreur && !lignes.length && (
          <p style={{ color: 'var(--text-muted)', margin: 0 }}>Aucune opération pour ce client sur cette période.</p>
        )}

        {donnees && visibles.length > 0 && (
          <div className="table-wrapper">
            <table className="data-table">
              <thead>
                <tr>
                  <th aria-label="Retenue" />
                  <th>Période</th>
                  <th>Opération</th>
                  <th style={{ textAlign: 'right' }}>Débit</th>
                  <th style={{ textAlign: 'right' }}>Crédit</th>
                  <th style={{ textAlign: 'right' }}>Solde</th>
                  <th>Nature de l'encaissement</th>
                </tr>
              </thead>
              <tbody>
                {visibles.map((l) => (
                  <tr key={l.Cle} style={{ opacity: retenue(l) ? 1 : 0.5 }}>
                    <td>
                      <input type="checkbox" checked={retenue(l)} onChange={() => basculer(l)} aria-label={`Retenir ${l.Operation}`} />
                    </td>
                    <td style={{ whiteSpace: 'nowrap' }}>{dateFr(l.DateEffet)} au {dateFr(l.DateExpiration)}</td>
                    <td>
                      {l.Operation}
                      {l.Nature === 'Devis' && <span className="badge badge-warning" style={{ marginLeft: '0.4rem', fontSize: '0.65rem' }}>Devis</span>}
                    </td>
                    <td style={{ textAlign: 'right', whiteSpace: 'nowrap', fontFamily: 'var(--font-mono)' }}>{montant(l.Debit)}</td>
                    <td style={{ textAlign: 'right', whiteSpace: 'nowrap', fontFamily: 'var(--font-mono)' }}>{montant(l.Credit)}</td>
                    <td style={{ textAlign: 'right', whiteSpace: 'nowrap', fontFamily: 'var(--font-mono)' }}>{montant(l.Solde)}</td>
                    <td style={{ fontSize: '0.8rem' }}>{l.NatureEncaissement || '-'}</td>
                  </tr>
                ))}
              </tbody>
              <tfoot>
                <tr style={{ fontWeight: 700 }}>
                  <td />
                  <td colSpan={2}>Total des lignes cochées ({retenues.length})</td>
                  <td style={{ textAlign: 'right', whiteSpace: 'nowrap', fontFamily: 'var(--font-mono)' }}>{montant(total('Debit'))}</td>
                  <td style={{ textAlign: 'right', whiteSpace: 'nowrap', fontFamily: 'var(--font-mono)' }}>{montant(total('Credit'))}</td>
                  <td style={{ textAlign: 'right', whiteSpace: 'nowrap', fontFamily: 'var(--font-mono)' }}>{montant(total('Solde'))}</td>
                  <td />
                </tr>
              </tfoot>
            </table>
          </div>
        )}

        <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '0.5rem' }}>
          <button type="button" className="btn btn-secondary" onClick={onClose}>Fermer</button>
          <button type="button" className="btn btn-primary" onClick={imprimer} disabled={!retenues.length || chargement || Boolean(erreur)}
            style={{ display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
            <Printer size={15} /> Imprimer le relevé
          </button>
        </div>
      </div>
    </Modal>
  );
};

export default ReleveCompteClientModal;
