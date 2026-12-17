import React from 'react';
import { ArrowLeftRight } from 'lucide-react';
import { Link } from 'react-router-dom';
import { dateFr, fcfa } from '../../utils/financeUtils';

/* =========================================================================
   RISTOURNES À LA CAISSE (demandes du 2026-12-17 : « fait apparaître des contrats où il y a eu ristourne pour
   encaissement », puis « la ristourne n'apparaît pas dans le module encaissement »)
   Ristournes à régler (quittances négatives, production/ristournes.py, renvoyées avec les quittances à encaisser) :
   montrées au guichet « Encaisser » et dans la liste des primes à encaisser. Elles se règlent dans Caisse > Ristournes à
   régler : remboursement au client ou imputation sur une de ses primes.
   ========================================================================= */

export const lienRistourne = (r) => `/user/cash/ristournes?quittance=${encodeURIComponent(r.NumeroQuittance)}`;
export const champsRistourne = (r) => [r.NumeroPolice, r.Client, r.NumeroQuittance, r.Compagnie, r.Branche, r.Reste];
export const totalRistournes = (liste) => liste.reduce((total, r) => total + (Number(r.Reste) || 0), 0);
export const ristournesDuClient = (ristournes, idClient) => (
  idClient ? ristournes.filter((r) => String(r.IdClient) === String(idClient)) : []
);

const TableRistournes = ({ ristournes }) => (
  <div className="table-wrapper" style={{ maxHeight: '45vh', overflow: 'auto' }}>
    <table className="data-table" style={{ fontSize: '0.82rem' }}>
      <thead>
        <tr>
          <th>N° Police</th><th>Souscripteur</th><th>Compagnie</th><th>Avenant</th><th>Date d'émission</th>
          <th style={{ textAlign: 'right' }}>Ristourne</th><th style={{ textAlign: 'right' }}>Reste à régler</th><th>Action</th>
        </tr>
      </thead>
      <tbody>
        {ristournes.map((r) => (
          <tr key={r.IdQuittance}>
            <td>
              {r.IdContrat
                ? <Link to={`/user/contracts/${r.IdContrat}`} style={{ fontFamily: 'var(--font-mono)', fontWeight: 700 }}>{r.NumeroPolice}</Link>
                : <strong style={{ fontFamily: 'var(--font-mono)' }}>{r.NumeroPolice}</strong>}
              <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>Quittance {r.NumeroQuittance}</div>
            </td>
            <td>{r.Client || '-'}</td>
            <td>{r.Compagnie}<div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>{r.Branche}</div></td>
            <td>{r.Mouvement || r.CodeAvenant || '-'}</td>
            <td>{r.DateEmission ? dateFr(r.DateEmission) : '-'}</td>
            <td style={{ textAlign: 'right' }}>{fcfa(r.Ristourne)} F</td>
            <td style={{ textAlign: 'right', fontWeight: 700, color: '#f59e0b' }}>{fcfa(r.Reste)} F</td>
            <td>
              <Link className="btn btn-secondary" style={{ padding: '0.35rem 0.65rem', fontSize: '0.75rem' }} to={lienRistourne(r)}>
                <ArrowLeftRight size={14} /> Régler
              </Link>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  </div>
);

// replie : la liste s'ouvre au clic, le nombre et le total restent visibles
export const BlocRistournes = ({ ristournes, titre = 'Contrats avec ristourne', replie = false }) => {
  if (!ristournes.length) return null;
  const entete = (
    <>
      <ArrowLeftRight size={17} color="#f59e0b" aria-hidden="true" /> {titre}
      <span className="ristournes-guichet-total">
        {ristournes.length} ristourne{ristournes.length > 1 ? 's' : ''}, <strong>{fcfa(totalRistournes(ristournes))} F</strong> à rendre ou à imputer
      </span>
    </>
  );
  if (replie) {
    return (
      <details className="ristournes-guichet">
        <summary className="ristournes-guichet-tete">{entete}</summary>
        <TableRistournes ristournes={ristournes} />
      </details>
    );
  }
  return (
    <div className="ristournes-guichet">
      <div className="ristournes-guichet-tete">{entete}</div>
      <TableRistournes ristournes={ristournes} />
    </div>
  );
};
