import { useEffect } from 'react';
import { useLocation } from 'react-router-dom';
import { CLE_SESSION } from '../../api/apiClient';

/* Mémoire des champs de recherche (demande du 2026-12-18 : « dans les champs de recherche on doit conserver la valeur saisie même quand
   l'utilisateur change et clique sur retour ») : ce qui est tapé dans un champ de recherche est gardé pour la page, le temps de la session de
   l'onglet, et remis dans le champ quand l'utilisateur revient sur la page (retour du navigateur, bouton « Retour » de l'écran ou menu).
   Le champ reçoit la valeur comme une saisie : l'écran filtre aussitôt sa liste. Un champ que l'utilisateur vide est oublié.

   Champ de recherche : type="search", attribut data-recherche, libellé ou texte indicatif qui parle de recherche, ou loupe (icône Search)
   juste à côté. Jamais dans une fenêtre (modale) ni avec data-recherche="non". Mémoire propre au compte connecté (sessionStorage). */

const PREFIXE = 'lephare.recherches';
const DUREE_RESTAURATION = 6000; // les listes qui se chargent après l'écran reçoivent encore la valeur pendant ce délai
const MAX_PAGES = 60;
const LOUPE = ':scope > svg.lucide-search, :scope > :not(input) > svg.lucide-search';
const ecrireValeur = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;

const cleStockage = () => {
  try {
    const id = JSON.parse(localStorage.getItem(CLE_SESSION) || 'null')?.user?.id;
    return id ? `${PREFIXE}.${id}` : null;
  } catch {
    return null;
  }
};

const lire = (cle) => {
  try {
    return JSON.parse(sessionStorage.getItem(cle) || '{}') || {};
  } catch {
    return {};
  }
};

const ecrire = (cle, memoire) => {
  try {
    const pages = Object.keys(memoire);
    if (pages.length > MAX_PAGES) pages.slice(0, pages.length - MAX_PAGES).forEach((p) => delete memoire[p]);
    sessionStorage.setItem(cle, JSON.stringify(memoire));
  } catch {
    /* stockage plein ou interdit : la recherche n'est simplement pas gardée */
  }
};

export const estChampRecherche = (el) => {
  if (!(el instanceof HTMLInputElement) || !['text', 'search'].includes(el.type) || el.disabled || el.readOnly) return false;
  if (el.dataset.recherche === 'non' || el.closest('[role="dialog"], [aria-modal="true"], .modal-content')) return false;
  if (el.type === 'search' || el.dataset.recherche !== undefined) return true;
  if (/recherch|cherch|search/i.test(`${el.getAttribute('aria-label') || ''} ${el.placeholder || ''}`)) return true;
  return Boolean(el.parentElement?.querySelector(LOUPE));
};

// Champs de recherche de la page, chacun avec sa signature : libellé ou texte indicatif, rang parmi ceux qui portent le même
const champsDeLaPage = () => {
  const vus = {};
  return [...document.querySelectorAll('input')].filter(estChampRecherche).map((el) => {
    const nom = el.dataset.recherche || el.getAttribute('aria-label') || el.placeholder || el.name || el.id || 'recherche';
    vus[nom] = (vus[nom] || 0) + 1;
    return [el, `${nom}#${vus[nom]}`];
  });
};

const signatureDe = (el) => champsDeLaPage().find(([x]) => x === el)?.[1];

const MemoireRecherches = () => {
  // onglets d'un écran dans l'adresse (?onglet=) : le champ de l'onglet rouvert reçoit aussi sa valeur ; la mémoire reste celle de la page
  const { pathname, search } = useLocation();

  useEffect(() => {
    const cle = cleStockage();
    if (!cle) return undefined;
    const touches = new Set(); // champs que l'utilisateur a modifiés depuis son arrivée : plus rien n'y est remis
    let restauration = false;

    const surSaisie = (ev) => {
      if (restauration || !estChampRecherche(ev.target)) return;
      const signature = signatureDe(ev.target);
      if (!signature) return;
      touches.add(signature);
      const memoire = lire(cle);
      const page = { ...(memoire[pathname] || {}) };
      if (ev.target.value) page[signature] = ev.target.value;
      else delete page[signature];
      delete memoire[pathname];
      if (Object.keys(page).length) memoire[pathname] = page; // page la plus récente en dernier
      ecrire(cle, memoire);
    };
    document.addEventListener('input', surSaisie, true);

    const gardees = lire(cle)[pathname] || {};
    let observateur = null;
    let minuterie = null;
    let image = 0;
    const arreter = () => {
      observateur?.disconnect();
      observateur = null;
      clearTimeout(minuterie);
      cancelAnimationFrame(image);
      image = 0;
    };
    if (Object.keys(gardees).length) {
      const remplis = new WeakSet();
      const remettre = () => {
        champsDeLaPage().forEach(([el, signature]) => {
          const valeur = gardees[signature];
          if (!valeur || touches.has(signature) || remplis.has(el)) return;
          remplis.add(el);
          if (el.value) return; // déjà rempli par l'écran (adresse de la page, saisie en cours)
          restauration = true;
          try {
            ecrireValeur.call(el, valeur);
            el.dispatchEvent(new Event('input', { bubbles: true }));
          } finally {
            restauration = false;
          }
        });
      };
      // une recherche des champs par image au plus, même quand la page change beaucoup pendant son chargement
      const planifier = () => {
        if (!image) image = requestAnimationFrame(() => { image = 0; remettre(); });
      };
      observateur = new MutationObserver(planifier);
      observateur.observe(document.body, { childList: true, subtree: true });
      minuterie = setTimeout(arreter, DUREE_RESTAURATION);
      planifier();
    }
    return () => {
      arreter();
      document.removeEventListener('input', surSaisie, true);
    };
  }, [pathname, search]);

  return null;
};

export default MemoireRecherches;
