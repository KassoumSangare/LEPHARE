/* =========================================================================
   Guide d'utilisation imprimé : les parties activées d'un profil, avec ses consignes (contenuGuide.js), dans l'aperçu
   d'impression de l'application (utils/apercuImpression.js).
   ========================================================================= */
import { logoCabinetEntete, logoCabinetPied, parametre } from '../../../utils/parametrage';
import { ouvrirApercuImpression } from '../../../utils/apercuImpression';
import { avecEspaces } from './texteGuide';

const echapper = (x) => avecEspaces(x).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const enGras = (texte) => echapper(texte).replace(/«[^»]+»/g, (libelle) => `<b>${libelle}</b>`);
const absolue = (chemin) => { try { return new URL(chemin, window.location.origin).href; } catch { return chemin; } };

const STYLES = `
  @page { size: A4 portrait; margin: 14mm 15mm 12mm; }
  * { box-sizing: border-box; }
  body { font-family: Arial, sans-serif; font-size: 10pt; color: #1b2430; margin: 0 auto; max-width: 180mm; line-height: 1.4; }
  .logo { height: 46px; margin-bottom: 14px; }
  header { border-bottom: 2px solid #1e3a5f; padding-bottom: 10px; margin-bottom: 14px; }
  h1 { margin: 0; font-size: 18pt; color: #1e3a5f; }
  header p { margin: 4px 0 0; font-size: 11pt; color: #4a5565; }
  h2 { margin: 18px 0 8px; padding: 6px 10px; font-size: 12pt; color: #fff; background: #1e3a5f; border-radius: 4px; break-after: avoid; }
  article { margin: 0 0 11px; break-inside: avoid; }
  h3 { margin: 0 0 3px; font-size: 10.5pt; color: #1e3a5f; }
  h3 span { font-weight: 400; font-size: 9pt; color: #5b6675; }
  ol { margin: 0; padding-left: 18px; }
  li { margin: 1px 0; }
  .retenir { margin: 4px 0 0; padding: 4px 8px; border-left: 3px solid #c98a12; background: #fdf6e7; font-size: 9.5pt; }
  .pied { margin-top: 20px; display: flex; gap: 10px; align-items: center; font-size: 6.8pt; color: #444; border-top: 1px solid #999; padding-top: 4px; }
  .pied img { height: 22px; }
`;

export const imprimerGuide = (profil, parties) => {
  const corps = parties.map((partie) => `<section><h2>${echapper(partie.titre)}</h2>${partie.consignes.map((c) => `
    <article>
      <h3>${echapper(c.titre)}${c.ecran ? ` <span>- ${echapper(c.ecran)}</span>` : ''}</h3>
      <ol>${c.etapes.map((etape) => `<li>${enGras(etape)}</li>`).join('')}</ol>
      ${c.retenir ? `<p class="retenir">${enGras(c.retenir)}</p>` : ''}
    </article>`).join('')}</section>`).join('');
  const fenetre = ouvrirApercuImpression();
  fenetre.document.open();
  fenetre.document.write(`<!DOCTYPE html><html lang="fr"><head><meta charset="UTF-8" /><title>Guide d'utilisation - ${echapper(profil)}</title><style>${STYLES}</style></head><body>
<header><img class="logo" src="${absolue(logoCabinetEntete())}" alt="" /><h1>Guide d'utilisation de LE PHARE</h1><p>Profil : ${echapper(profil)}</p></header>
${corps}
<div class="pied"><img src="${absolue(logoCabinetPied())}" alt="" /><div>${echapper(parametre('documents.mentions_legales', ''))}</div></div>
</body></html>`);
  fenetre.document.close();
};
