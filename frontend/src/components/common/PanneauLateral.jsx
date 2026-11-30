import React, { useEffect, useId, useRef, useState } from 'react';
import ReactDOM from 'react-dom';
import { X } from 'lucide-react';

/* =========================================================================
   PANNEAU LATÉRAL : lecture rapide d'un élément d'une liste sans la quitter (aperçu d'un devis, demande du
   2026-11-30 : « trouve un moyen moderne pour la lecture des devis »). Glisse depuis la droite, se ferme par Échap,
   la croix ou un clic à côté ; le focus revient à l'élément qui l'a ouvert. Contenu figé pendant la sortie animée.
   ========================================================================= */

const DUREE_FERMETURE = 200;

export const PanneauLateral = ({ isOpen, onClose, titre, sousTitre, icone: Icone, couleur = 'var(--accent-blue)', entete, pied, children, largeur = 460 }) => {
  const idTitre = useId();
  const panneauRef = useRef(null);
  const fermerRef = useRef(onClose);
  fermerRef.current = onClose;
  const [ouvertPrecedent, setOuvertPrecedent] = useState(isOpen);
  const [fermeture, setFermeture] = useState(false);
  if (ouvertPrecedent !== isOpen) {
    setOuvertPrecedent(isOpen);
    setFermeture(!isOpen);
  }
  useEffect(() => {
    if (!fermeture) return undefined;
    const minuterie = setTimeout(() => setFermeture(false), DUREE_FERMETURE);
    return () => clearTimeout(minuterie);
  }, [fermeture]);
  const instantane = useRef(null);
  if (isOpen) instantane.current = { titre, sousTitre, Icone, couleur, entete, pied, children };
  const affiche = isOpen ? { titre, sousTitre, Icone, couleur, entete, pied, children } : (instantane.current || {});

  useEffect(() => {
    if (!isOpen) return undefined;
    const avant = document.activeElement;
    panneauRef.current?.focus({ preventScroll: true });
    const touche = (e) => { if (e.key === 'Escape') fermerRef.current?.(); };
    window.addEventListener('keydown', touche);
    return () => {
      window.removeEventListener('keydown', touche);
      if (avant && typeof avant.focus === 'function' && document.contains(avant)) avant.focus({ preventScroll: true });
    };
  }, [isOpen]);

  if (!isOpen && !fermeture) return null;
  const IconeAffichee = affiche.Icone;
  return ReactDOM.createPortal(
    <div className={`panneau-lateral-fond${isOpen ? '' : ' panneau-lateral-sortie'}`} onMouseDown={(e) => { if (e.target === e.currentTarget) onClose?.(); }}>
      <aside ref={panneauRef} className="panneau-lateral" role="dialog" aria-modal="true" aria-labelledby={idTitre} tabIndex={-1}
        style={{ width: `min(${largeur}px, 100vw)`, '--panneau-couleur': affiche.couleur }}>
        <header className="panneau-lateral-entete">
          {IconeAffichee && <span className="panneau-lateral-icone"><IconeAffichee size={20} /></span>}
          <div style={{ minWidth: 0, flex: 1 }}>
            <h2 id={idTitre} className="panneau-lateral-titre">{affiche.titre}</h2>
            {affiche.sousTitre && <div className="panneau-lateral-sous-titre">{affiche.sousTitre}</div>}
          </div>
          <button type="button" className="panneau-lateral-fermer" onClick={onClose} aria-label="Fermer"><X size={18} /></button>
        </header>
        {affiche.entete}
        <div className="panneau-lateral-corps">{affiche.children}</div>
        {affiche.pied && <footer className="panneau-lateral-pied">{affiche.pied}</footer>}
      </aside>
    </div>,
    document.body,
  );
};

export default PanneauLateral;
