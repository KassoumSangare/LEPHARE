import React from 'react';
import { AlertTriangle, CheckCircle2 } from 'lucide-react';
import { montantFr } from './chequesOutils';

// Chèque de commission préenregistré reconnu à la saisie de son n° (encaissement d'un bordereau, nouveau chèque)
export const ChequeReconnu = ({ cheque, titre, ton = 'reconnu', children }) => (
  <div className={`chq-reconnu ${ton}`} role="status">
    {ton === 'alerte' ? <AlertTriangle size={20} aria-hidden="true" /> : <CheckCircle2 size={20} aria-hidden="true" />}
    <span className="texte">
      <strong>{titre}</strong>
      <span>N° {cheque.Numero} - {cheque.Banque} - {cheque.Compagnie}</span>
    </span>
    <span className="montant">{montantFr(cheque.Solde)} F<small>sur {montantFr(cheque.Montant)} F</small></span>
    {children}
  </div>
);

export default ChequeReconnu;
