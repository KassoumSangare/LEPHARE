// Espaces insécables du français dans les textes du guide : un guillemet ou un deux-points ne passe pas seul à la ligne
export const avecEspaces = (texte) => String(texte ?? '')
  .replace(/« /g, '« ')
  .replace(/ »/g, ' »')
  .replace(/ ([:;?!])/g, ' $1');

/** Morceaux d'un texte : [{ texte, libelle }], `libelle` vrai pour un bouton ou un écran cité entre « ». */
export const morceaux = (texte) => avecEspaces(texte)
  .split(/(«[^»]+»)/)
  .filter(Boolean)
  .map((t) => ({ texte: t, libelle: t.startsWith('«') }));
