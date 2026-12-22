import React from 'react';
import { Check, Minus, X } from 'lucide-react';

/* Comparaison de deux fiches clients, critère par critère (customer/doublons.py) : identique, différent ou non renseigné.
   Centre des corrections et page des fiches en double. */

const ETATS = {
  identique: { Icone: Check, texte: 'identique' },
  different: { Icone: X, texte: 'différent' },
  absent: { Icone: Minus, texte: 'non renseigné' },
};

export const NIVEAUX_DOUBLON = {
  certain: { libelle: 'Doublon', classe: 'badge-rose' },
  probable: { libelle: 'Probable', classe: 'badge-amber' },
  verifier: { libelle: 'À vérifier', classe: 'badge-blue' },
  homonymes: { libelle: 'Homonymes', classe: 'badge-slate' },
};

// compact : sans les critères non renseignés (lignes du centre des corrections)
export const CriteresDoublon = ({ criteres = [], compact = false }) => {
  const visibles = criteres.filter((c) => !(c.Code === 'type' && c.Etat === 'identique') && !(compact && c.Etat === 'absent'));
  if (!visibles.length) return null;
  return (
    <ul className={`doublon-criteres${compact ? ' compact' : ''}`} aria-label="Comparaison des deux fiches">
      {visibles.map((c) => {
        const { Icone, texte } = ETATS[c.Etat] || ETATS.absent;
        return (
          <li key={c.Code} className={c.Etat}>
            <Icone size={12} aria-hidden="true" />
            <span>{c.Libelle}</span>
            <span className="doublon-etat">{texte}</span>
          </li>
        );
      })}
    </ul>
  );
};

export default CriteresDoublon;
