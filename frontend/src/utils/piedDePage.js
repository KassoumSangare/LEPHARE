/* =========================================================================
   PIED DE PAGE EN BAS DE LA FEUILLE (demande du 2026-12-23 : « pour les documents pdf il y a l'entête et le pied de
   page, ils doivent se distinguer sur la feuille ; même si le contenu n'est pas volumineux le pied de page ne doit pas
   monter »).
   L'aperçu d'impression (apercuImpression.js) ajoute ce script à chaque document. Au chargement, il reproduit la
   pagination imprimée (format et marges de @page, règles @media print, une colonne par feuille, en-têtes de tableau
   répétés), repère le pied de page de chaque page du document (classes PIEDS, ou attribut data-pied-page) et insère juste
   avant lui l'espace qui le descend en bas de la dernière feuille, contenu court ou long : 3 mm au-dessus de la marge
   basse, et à 1 cm au moins du bord de la feuille. Ce qui suit le pied dans la page (signatures d'un état) descend avec
   lui. Nouveau gabarit : classe de PIEDS ou attribut data-pied-page sur son pied de page.
   Le pied ne remonte jamais et ne crée jamais de feuille : l'espace est réduit tant qu'il en ajouterait une.
   Pieds fixés par leur gabarit (position: fixed, répétés sur chaque feuille) : laissés tels quels ; document plus large
   que la feuille ou de plus de MAX_FEUILLES feuilles : laissé tel quel.
   Le script s'exécute dans le document imprimé : la fonction ne dépend de rien d'extérieur (elle est copiée en texte).
   ========================================================================= */

/* eslint-disable no-var, prefer-arrow-callback, func-names */
function placerPiedsDePage() {
  var PIEDS = ['.facture-footer', '.cpn-pied', '.cot-pied', '.fp-pied', '.pd-pied', '.rlv-pied', '.crm-pied', '.crr-pied',
    '.rcm-pied', '.rs-pied', '.pied', '.legal-notice', '[data-pied-page]'].join(', ');
  var MM = 96 / 25.4;
  var SECURITE = 3 * MM; // le pied s'arrête 3 mm au-dessus du bas de la zone imprimable
  var MARGE_MINIMALE = 10 * MM; // et jamais à moins de 1 cm du bord de la feuille (gabarits imprimés sans marge)
  var MAX_FEUILLES = 40; // au-delà, document laissé tel quel (mesure trop longue)
  var SAUTS = /^(page|always|left|right|recto|verso)$/;
  var doc = document;
  var racine = doc.documentElement;

  function longueur(valeur) {
    var m = /^(-?[\d.]+)(px|mm|cm|in|pt|pc|q)?$/i.exec(String(valeur || '').trim());
    if (!m) return null;
    return parseFloat(m[1]) * ({ px: 1, mm: MM, cm: 10 * MM, in: 96, pt: 96 / 72, pc: 16, q: MM / 4 })[(m[2] || 'px').toLowerCase()];
  }

  function regles(liste, resultat) {
    for (var i = 0; i < liste.length; i += 1) {
      var r = liste[i];
      resultat.push(r);
      if (r.cssRules && r.type !== 6) regles(r.cssRules, resultat);
    }
    return resultat;
  }

  function toutesRegles() {
    var resultat = [];
    for (var i = 0; i < doc.styleSheets.length; i += 1) {
      try { regles(doc.styleSheets[i].cssRules, resultat); } catch (e) { /* feuille illisible */ }
    }
    return resultat;
  }

  // Zone imprimable d'une feuille (px) : format et marges de la dernière règle @page (marges du navigateur par défaut : 1 cm)
  function zoneImprimable(liste) {
    var largeur = 210 * MM;
    var hauteur = 297 * MM;
    var marges = { haut: 10 * MM, bas: 10 * MM, gauche: 10 * MM, droite: 10 * MM };
    liste.forEach(function (r) {
      if (r.type !== 6 || (r.selectorText && r.selectorText.trim())) return;
      var taille = String(r.style.getPropertyValue('size') || '').toLowerCase().trim();
      var dimensions = taille.split(/\s+/).map(longueur).filter(function (v) { return v !== null; });
      if (dimensions.length === 2) { largeur = dimensions[0]; hauteur = dimensions[1]; }
      else if (/a5/.test(taille)) { largeur = 148 * MM; hauteur = 210 * MM; }
      else if (/a4|letter|landscape|portrait/.test(taille)) { largeur = 210 * MM; hauteur = 297 * MM; }
      if (/landscape/.test(taille) && largeur < hauteur) { var l = largeur; largeur = hauteur; hauteur = l; }
      [['haut', 'margin-top'], ['bas', 'margin-bottom'], ['gauche', 'margin-left'], ['droite', 'margin-right']].forEach(function (c) {
        var v = longueur(r.style.getPropertyValue(c[1]));
        if (v !== null) marges[c[0]] = v;
      });
    });
    return {
      largeur: largeur - marges.gauche - marges.droite,
      hauteur: hauteur - marges.haut - marges.bas,
      reserve: Math.max(0, MARGE_MINIMALE - marges.bas),
    };
  }

  // Règles @media print appliquées le temps des mesures (le document est affiché à l'écran)
  function reglesImpression(liste) {
    var texte = '';
    liste.forEach(function (r) {
      if (r.type !== 4) return;
      var media = String(r.media && r.media.mediaText || '').toLowerCase();
      if (!/\bprint\b/.test(media) || /\bscreen\b/.test(media) || /\bnot\b/.test(media)) return;
      for (var i = 0; i < r.cssRules.length; i += 1) texte += r.cssRules[i].cssText + '\n';
    });
    return texte;
  }

  function style(el) { return window.getComputedStyle(el); }
  function saut(v) { return SAUTS.test(String(v || '')); }
  function sautAvant(cs) { return saut(cs.breakBefore) || saut(cs.pageBreakBefore); }
  function sautApres(cs) { return saut(cs.breakAfter) || saut(cs.pageBreakAfter); }
  function horsFlux(cs) { return cs.display === 'none' || cs.position === 'fixed' || cs.position === 'absolute'; }
  function avant(a, b) { return Boolean(a.compareDocumentPosition(b) & 4); } // a précède b

  function sonde() {
    var s = doc.createElement('div');
    s.setAttribute('data-sonde-pied', '');
    s.style.cssText = 'display:block;height:0;margin:0;padding:0;border:0;';
    return s;
  }

  var espaces = [];

  function placer() {
    if (!doc.body || !doc.head) return;
    espaces.forEach(function (e) { e.remove(); });
    espaces = [];
    if (!doc.querySelector(PIEDS)) return;

    var liste = toutesRegles();
    var zone = zoneImprimable(liste);
    var W = zone.largeur;
    var H = zone.hauteur;
    var temporaires = [];
    var retouches = [];
    function retoucher(el, propriete, valeur) {
      var ancienne = el.style.getPropertyValue(propriete);
      var priorite = el.style.getPropertyPriority(propriete);
      el.style.setProperty(propriete, valeur, 'important');
      retouches.push(function () { el.style.setProperty(propriete, ancienne, priorite); });
    }

    // Mise en page imprimée reproduite : règles d'impression, largeur de la zone imprimable, puis une colonne par feuille
    // (la fragmentation en colonnes suit les mêmes règles que la pagination : lignes insécables, marges tronquées…)
    var feuilleStyle = doc.createElement('style');
    feuilleStyle.textContent = reglesImpression(liste);
    doc.head.appendChild(feuilleStyle);
    temporaires.push(feuilleStyle);
    var styleRacine = racine.getAttribute('style');
    try {
      retoucher(racine, 'width', W + 'px');
      retoucher(racine, 'box-sizing', 'content-box');
      if (doc.body.scrollWidth > W + 1) return; // contenu plus large que la feuille : le navigateur le réduirait
      // Pieds dans le flux, dans un parent où un espace placé avant eux les descend (bloc ou colonne flexible)
      var pieds = Array.prototype.slice.call(doc.querySelectorAll(PIEDS)).filter(function (p) {
        if (horsFlux(style(p)) || !p.parentElement || p.parentElement.closest(PIEDS)) return false;
        var parent = style(p.parentElement);
        var empile = /^(block|flow-root|list-item)$/.test(parent.display)
          || (/^flex$/.test(parent.display) && /^column$/.test(parent.flexDirection));
        return empile && p.getBoundingClientRect().height > 0;
      });
      if (!pieds.length) return;
      retoucher(racine, 'height', H + 'px');
      retoucher(racine, 'column-width', W + 'px');
      retoucher(racine, 'column-gap', '0px');
      retoucher(racine, 'column-fill', 'auto');
      retoucher(racine, 'overflow', 'visible');

      var boite = racine.getBoundingClientRect();
      var csr = style(racine);
      var x0 = boite.left + (parseFloat(csr.borderLeftWidth) || 0) + (parseFloat(csr.paddingLeft) || 0);
      var y0 = boite.top + (parseFloat(csr.borderTopWidth) || 0) + (parseFloat(csr.paddingTop) || 0);
      var colonne = function (el) { return Math.max(0, Math.floor((el.getBoundingClientRect().left - x0 + 1) / W)); };
      var decalage = function (el) { return el.getBoundingClientRect().top - y0; };

      // Sauts de page forcés : sauts de colonne le temps des mesures ; une sonde marque la fin de chaque page du document
      var sondes = [];
      var elements = doc.body.querySelectorAll('*');
      for (var i = 0; i < elements.length; i += 1) {
        var el = elements[i];
        var cs = style(el);
        if (horsFlux(cs) || el.closest('[data-sonde-pied]') || !el.getClientRects().length) continue;
        if (sautAvant(cs)) {
          retoucher(el, 'break-before', 'column');
          // Saut porté par le premier enfant : il se reporte sur le parent (la sonde va avant celui-ci)
          var debut = el;
          while (!debut.previousElementSibling && debut.parentElement && debut.parentElement !== doc.body) debut = debut.parentElement;
          if (debut.previousElementSibling || debut.parentElement !== doc.body) {
            var s = sonde();
            debut.parentElement.insertBefore(s, debut);
            temporaires.push(s);
            sondes.push({ el: s, reste: 0 });
          }
        }
        if (sautApres(cs)) {
          if (/^table/.test(cs.display)) return; // saut dans un tableau : mesure incertaine, document laissé tel quel
          var fin = el;
          while (!fin.nextElementSibling && fin.parentElement && fin.parentElement !== doc.body) fin = fin.parentElement;
          if (fin.nextElementSibling) {
            var t = sonde();
            retoucher(el, 'break-after', 'auto');
            t.style.breakAfter = 'column';
            fin.parentElement.insertBefore(t, fin.nextElementSibling);
            temporaires.push(t);
            sondes.push({ el: t, reste: 0 });
          }
        }
      }
      // Fin du document : sonde après <body> (les sélecteurs :last-child du gabarit ne changent pas)
      var derniere = sonde();
      racine.appendChild(derniere);
      temporaires.push(derniere);
      sondes.push({ el: derniere, reste: (parseFloat(style(racine).paddingBottom) || 0) });
      sondes.sort(function (a, b) { return avant(a.el, b.el) ? -1 : 1; });
      if (colonne(derniere) >= MAX_FEUILLES) return;

      // En-têtes de tableau répétés en haut de chaque feuille à l'impression : une ligne de même hauteur les simule
      var tableaux = doc.querySelectorAll('table');
      for (var k = 0; k < tableaux.length; k += 1) {
        var tableau = tableaux[k];
        var entete = tableau.tHead;
        var csTab = style(tableau);
        if (horsFlux(csTab)) continue;
        var lignes = [];
        Array.prototype.forEach.call(tableau.tBodies, function (tb) { Array.prototype.push.apply(lignes, tb.rows); });
        if (!lignes.length) continue;
        if (tableau.tFoot && style(tableau.tFoot).display === 'table-footer-group'
          && colonne(lignes[lignes.length - 1]) > colonne(lignes[0])) return; // pied de tableau répété : non simulé
        if (!entete || style(entete).display !== 'table-header-group') continue;
        var hauteurEntete = entete.getBoundingClientRect().height;
        if (hauteurEntete < 1) continue;
        var colonnes = 0;
        Array.prototype.forEach.call(entete.rows[0] ? entete.rows[0].cells : [], function (c) { colonnes += c.colSpan || 1; });
        var courante = colonne(entete);
        for (var j = 0; j < lignes.length; j += 1) {
          var c = colonne(lignes[j]);
          if (c <= courante) continue;
          var ligne = doc.createElement('tr');
          ligne.style.cssText = 'break-before:column;';
          var cellule = doc.createElement('td');
          cellule.colSpan = Math.max(1, colonnes);
          cellule.style.cssText = 'height:' + hauteurEntete + 'px;padding:0;border:0;margin:0;';
          ligne.appendChild(cellule);
          lignes[j].parentNode.insertBefore(ligne, lignes[j]);
          temporaires.push(ligne);
          courante = Math.max(c, colonne(lignes[j]));
        }
      }

      // Pied de chaque page du document : descendu jusqu'en bas de la dernière feuille de cette page
      var cible = H - zone.reserve - SECURITE;
      var precedente = null;
      sondes.forEach(function (sd) {
        var pied = null;
        for (var n = 0; n < pieds.length && !pied; n += 1) {
          if (avant(pieds[n], sd.el) && (!precedente || avant(precedente, pieds[n]))) pied = pieds[n];
        }
        precedente = sd.el;
        if (!pied) return;
        var feuille = colonne(sd.el);
        var finPage = function () { return decalage(sd.el) + sd.reste; };
        // Pied sur la dernière feuille de sa page, ou coupé de ce qui le suit (attestation en bas d'une feuille,
        // signatures sur la suivante) : descendu sur la dernière feuille avec le reste
        var feuillePied = colonne(pied);
        if (feuillePied < feuille - 1 || feuillePied > feuille || cible - finPage() < 1) return;
        var espace = doc.createElement('div');
        espace.setAttribute('data-espace-pied', '');
        espace.setAttribute('aria-hidden', 'true');
        espace.style.cssText = 'display:block;height:0;margin:0;padding:0;border:0;flex:none;';
        pied.parentElement.insertBefore(espace, pied);
        var bon = 0;
        var trop = null;
        var h = cible - finPage();
        for (var essai = 0; essai < 10; essai += 1) {
          espace.style.height = h + 'px';
          var fin = finPage();
          if (colonne(sd.el) === feuille && colonne(pied) >= feuillePied && fin <= cible + 0.5) {
            bon = h;
            if (cible - fin < 0.5) break;
            h = trop === null ? h + (cible - fin) : Math.min(h + (cible - fin), (h + trop) / 2);
          } else {
            trop = h;
            h = (bon + h) / 2;
          }
          if (trop !== null && trop - bon < 0.5) break;
        }
        if (bon < 1) { espace.remove(); return; }
        espace.style.height = bon + 'px';
        espaces.push(espace);
      });
    } finally {
      temporaires.forEach(function (e) { e.remove(); });
      while (retouches.length) retouches.pop()();
      if (styleRacine === null) racine.removeAttribute('style');
      else racine.setAttribute('style', styleRacine);
    }
  }

  var policesChargees = false;
  function lancer() {
    try { placer(); } catch (e) {
      espaces.forEach(function (x) { x.remove(); });
      espaces = [];
    }
    // L'aperçu recalcule la hauteur de la feuille
    try { doc.dispatchEvent(new CustomEvent('pieds-de-page')); } catch (e) { /* navigateur ancien */ }
  }
  function auChargement() {
    policesChargees = !doc.fonts || doc.fonts.status === 'loaded';
    lancer();
  }
  if (doc.readyState === 'complete') auChargement();
  else window.addEventListener('load', auChargement);
  if (doc.fonts && doc.fonts.ready) {
    doc.fonts.ready.then(function () { if (doc.readyState === 'complete' && !policesChargees) { policesChargees = true; lancer(); } });
  }
}
/* eslint-enable no-var, prefer-arrow-callback, func-names */

const SCRIPT = `<script data-pied-de-page>(${placerPiedsDePage.toString()})();</script>`;

/** Document à imprimer avec le script qui place les pieds de page en bas de la feuille (ajouté dans <head> : les
 *  sélecteurs :last-child des gabarits sur les enfants de <body> ne changent pas). */
export const avecPiedEnBasDePage = (html) => {
  const source = String(html || '');
  if (!source || /data-pied-de-page/.test(source)) return source;
  if (/<\/head>/i.test(source)) return source.replace(/<\/head>/i, `${SCRIPT}</head>`);
  if (/<body\b/i.test(source)) return source.replace(/<body\b/i, `${SCRIPT}<body`);
  return `${SCRIPT}${source}`;
};

export default avecPiedEnBasDePage;
