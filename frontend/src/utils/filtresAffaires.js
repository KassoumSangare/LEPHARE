import { branchesProduction } from './parametrage';

// Filtre « Produit » des écrans de finance (demande du 2026-12-15) : la valeur est la liste des nos de produits de l'onglet, séparés
// par des virgules (« 1 », « 4,7 »), telle que le serveur l'attend (?produit=, production/filtres_finance.py) ; vide : tous.
export const valeurProduits = (branche) => branche.produits.join(',');

export const estDuProduit = (valeur, idProduit) => !valeur || String(valeur).split(',').includes(String(idProduit ?? ''));

/** Libellé du produit choisi (« Auto »), vide pour tous : titres des exports et des états. */
export const libelleProduits = (valeur) => (valeur ? branchesProduction().find((b) => valeurProduits(b) === valeur)?.label || '' : '');

/** Raison sociale de la compagnie choisie, vide pour toutes. */
export const libelleCompagnie = (compagnies, id) => (id
  ? compagnies.find((c) => String(c.IdCompagnie ?? c.id) === String(id))?.RaisonSociale || '' : '');

/** Valeurs d'une colonne, sans doublon ni vide, dans l'ordre alphabétique. */
export const valeursDistinctes = (lignes, lire) => [...new Set(lignes.map(lire).filter(Boolean))].sort((a, b) => a.localeCompare(b, 'fr'));

/** Paramètres d'une requête sans les filtres vides. */
export const filtresRemplis = (filtres) => Object.fromEntries(Object.entries(filtres).filter(([, v]) => v !== '' && v !== null && v !== undefined));
