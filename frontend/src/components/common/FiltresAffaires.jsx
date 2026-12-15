import React, { useEffect, useState } from 'react';
import { Search, X } from 'lucide-react';
import { branchesProduction, surParametrage } from '../../utils/parametrage';
import { valeurProduits } from '../../utils/filtresAffaires';
import { trierParLibelle } from '../../utils/sortUtils';

// Filtres communs des écrans de finance (demande du 2026-12-15 : « permettre de faire un filtre par la compagnie, produit (auto, IA…) et
// autre ») : commissions, reversements, encaissements, ristournes et apporteurs présentent les mêmes listes, dans le même ordre.
const Champ = ({ id, libelle, className = '', style, children }) => (
  <div className={`form-group fa-champ ${className}`} style={style}>
    <label className="form-label" htmlFor={id}>{libelle}</label>
    {children}
  </div>
);

/** Liste de choix : options [[valeur, libellé]] ; `tous` est le libellé du choix vide. */
export const ChampChoix = ({ id, libelle, tous, options, valeur, onChange, className, style }) => (
  <Champ id={id} libelle={libelle} className={className} style={style}>
    <select id={id} className={`form-control${valeur ? ' fa-actif' : ''}`} value={valeur} onChange={(e) => onChange(e.target.value)}>
      <option value="">{tous}</option>
      {options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
    </select>
  </Champ>
);

export const ChampCompagnie = ({ compagnies, ...champ }) => (
  <ChampChoix libelle="Compagnie" tous="Toutes les compagnies" {...champ}
    options={trierParLibelle(compagnies, (c) => c.RaisonSociale).map((c) => [String(c.IdCompagnie ?? c.id), c.RaisonSociale])} />
);

/** Auto, Voyage, Transport, MRH, Santé, IA… : les onglets de la Gestion des devis (Administration > Produits). */
export const ChampProduit = (champ) => {
  const [, relire] = useState(0);
  useEffect(() => surParametrage(() => relire((n) => n + 1)), []);
  return (
    <ChampChoix libelle="Produit" tous="Tous les produits" {...champ} options={branchesProduction().map((b) => [valeurProduits(b), b.label])} />
  );
};

export const ChampRecherche = ({ id, libelle = 'Recherche', valeur, onChange, placeholder = 'Client, police, quittance…', className, style }) => (
  <Champ id={id} libelle={libelle} className={className} style={style}>
    <span className="fa-recherche">
      <Search size={15} aria-hidden="true" />
      <input id={id} type="search" className={`form-control${valeur ? ' fa-actif' : ''}`} value={valeur} maxLength={100}
        onChange={(e) => onChange(e.target.value)} placeholder={placeholder} />
    </span>
  </Champ>
);

/** Visible dès qu'un filtre est posé. */
export const EffacerFiltres = ({ actif, onClick }) => (actif ? (
  <button type="button" className="btn btn-secondary fa-effacer" onClick={onClick}><X size={15} /> Effacer les filtres</button>
) : null);
