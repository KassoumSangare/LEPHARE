import React from 'react';
import { Ban, RotateCcw } from 'lucide-react';

/* =========================================================================
   Suite donnée à l'annulation d'un chèque ou d'un autre règlement (demande du 2026-12-16 : « annuler complètement un chèque, pas
   forcément réutiliser ce chèque ») : à réencaisser, ou définitivement. Aucune n'est choisie d'avance.
   valeur : '' | 'REENCAISSER' | 'DEFINITIF'.
   ========================================================================= */
export const SuiteAnnulation = ({ valeur, onChange, cheque = false }) => {
  const choix = [
    { code: 'REENCAISSER', icone: RotateCcw, titre: 'À réencaisser',
      texte: cheque ? 'Chèque représenté, ou somme réglée plus tard autrement.' : 'La somme sera réglée de nouveau.' },
    { code: 'DEFINITIF', icone: Ban, titre: 'Définitivement',
      texte: cheque ? 'Chèque rendu, perdu ou saisi par erreur : il ne servira plus.' : 'Fonds rendus ou saisie par erreur : rien à réencaisser.' },
  ];
  return (
    <div className="form-group">
      <span className="form-label" id="suite-annulation">Suite de l'annulation</span>
      <div className="correction-cas" role="radiogroup" aria-labelledby="suite-annulation">
        {choix.map((c) => {
          const Icone = c.icone;
          return (
            <button key={c.code} type="button" role="radio" aria-checked={valeur === c.code}
              className={`correction-carte${valeur === c.code ? ' choisie' : ''}${c.code === 'DEFINITIF' ? ' danger' : ''}`} onClick={() => onChange(c.code)}>
              <Icone size={18} />
              <span className="correction-carte-titre">{c.titre}</span>
              <span className="correction-carte-texte">{c.texte}</span>
            </button>
          );
        })}
      </div>
    </div>
  );
};

export default SuiteAnnulation;
