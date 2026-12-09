// Reconnaissance du texte d'une pièce Automobile (photo ou PDF), entièrement dans le navigateur : la pièce n'est envoyée
// à aucun service extérieur. Moteur Tesseract (tesseract.js) et lecteur PDF (pdf.js) chargés à la première pièce, depuis
// l'application même (public/ocr, copié par scripts/copier-ocr.mjs). Analyse des textes : utils/lectureDocumentsAuto.js.
//
// Une photo de carte grise (fond coloré, lignes de sécurité) se lit mal en une fois : l'image est lue en plusieurs
// versions (niveaux de gris, canal le plus clair, lignes fines effacées, image seuillée) et chaque champ est retenu au vote.

const LARGEUR_LECTURE = 2000;
const DELAI_ARRET_MS = 90000;

let moteur = null;
let minuterie = null;

function racineOcr() {
  return new URL(`${import.meta.env.BASE_URL || '/'}ocr/`, window.location.origin).href;
}

async function obtenirMoteur() {
  clearTimeout(minuterie);
  if (!moteur) {
    moteur = (async () => {
      const { createWorker } = await import('tesseract.js');
      const racine = racineOcr();
      return createWorker('fra', 1, {
        workerPath: `${racine}worker.min.js`,
        corePath: racine,
        langPath: racine.replace(/\/$/, ''),
        workerBlobURL: false,
        gzip: true,
      });
    })().catch((e) => {
      moteur = null;
      throw e;
    });
  }
  return moteur;
}

/** Moteur arrêté après un temps sans lecture : sa mémoire (une centaine de Mo) est rendue. */
function arreterPlusTard() {
  clearTimeout(minuterie);
  minuterie = setTimeout(async () => {
    const enCours = moteur;
    moteur = null;
    try { (await enCours)?.terminate(); } catch { /* déjà arrêté */ }
  }, DELAI_ARRET_MS);
}

// ---------------------------------------------------------------------------------------------------------------
// Versions de l'image
// ---------------------------------------------------------------------------------------------------------------
function canevas(largeur, hauteur) {
  const c = document.createElement('canvas');
  c.width = largeur;
  c.height = hauteur;
  return c;
}

async function imageVersCanevas(source) {
  const bitmap = await createImageBitmap(source, { imageOrientation: 'from-image' });
  const echelle = Math.min(2.5, LARGEUR_LECTURE / Math.max(bitmap.width, bitmap.height));
  const c = canevas(Math.round(bitmap.width * echelle), Math.round(bitmap.height * echelle));
  const ctx = c.getContext('2d', { willReadFrequently: true });
  ctx.imageSmoothingQuality = 'high';
  ctx.drawImage(bitmap, 0, 0, c.width, c.height);
  bitmap.close?.();
  return c;
}

/** Contraste étiré : 1 % des pixels les plus sombres au noir, 1 % des plus clairs au blanc. */
function etirer(gris) {
  const histogramme = new Uint32Array(256);
  for (let i = 0; i < gris.length; i += 1) histogramme[gris[i]] += 1;
  const seuil = gris.length * 0.01;
  let bas = 0;
  let haut = 255;
  for (let cumul = 0; bas < 255 && cumul + histogramme[bas] <= seuil; bas += 1) cumul += histogramme[bas];
  for (let cumul = 0; haut > 0 && cumul + histogramme[haut] <= seuil; haut -= 1) cumul += histogramme[haut];
  if (haut <= bas) return gris;
  const sortie = new Uint8ClampedArray(gris.length);
  const k = 255 / (haut - bas);
  for (let i = 0; i < gris.length; i += 1) sortie[i] = (gris[i] - bas) * k;
  return sortie;
}

function filtreMinMax(gris, largeur, hauteur, maximum) {
  const passe = (entree, dx, dy) => {
    const sortie = new Uint8ClampedArray(entree.length);
    for (let y = 0; y < hauteur; y += 1) {
      for (let x = 0; x < largeur; x += 1) {
        const i = y * largeur + x;
        let v = entree[i];
        const xa = x - dx; const ya = y - dy; const xb = x + dx; const yb = y + dy;
        if (xa >= 0 && ya >= 0) v = maximum ? Math.max(v, entree[ya * largeur + xa]) : Math.min(v, entree[ya * largeur + xa]);
        if (xb < largeur && yb < hauteur) v = maximum ? Math.max(v, entree[yb * largeur + xb]) : Math.min(v, entree[yb * largeur + xb]);
        sortie[i] = v;
      }
    }
    return sortie;
  };
  return passe(passe(gris, 1, 0), 0, 1);
}

function flou(gris, largeur, hauteur, rayon) {
  const passe = (entree, horizontal) => {
    const sortie = new Uint8ClampedArray(entree.length);
    const n = 2 * rayon + 1;
    for (let a = 0; a < (horizontal ? hauteur : largeur); a += 1) {
      let somme = 0;
      const lire = (b) => {
        const bb = Math.max(0, Math.min((horizontal ? largeur : hauteur) - 1, b));
        return entree[horizontal ? a * largeur + bb : bb * largeur + a];
      };
      for (let b = -rayon; b <= rayon; b += 1) somme += lire(b);
      for (let b = 0; b < (horizontal ? largeur : hauteur); b += 1) {
        sortie[horizontal ? a * largeur + b : b * largeur + a] = somme / n;
        somme += lire(b + rayon + 1) - lire(b - rayon);
      }
    }
    return sortie;
  };
  let sortie = gris;
  for (let k = 0; k < 2; k += 1) sortie = passe(passe(sortie, true), false);
  return sortie;
}

function versCanevas(gris, largeur, hauteur) {
  const c = canevas(largeur, hauteur);
  const ctx = c.getContext('2d');
  const image = ctx.createImageData(largeur, hauteur);
  for (let i = 0; i < gris.length; i += 1) {
    const j = i * 4;
    image.data[j] = gris[i]; image.data[j + 1] = gris[i]; image.data[j + 2] = gris[i]; image.data[j + 3] = 255;
  }
  ctx.putImageData(image, 0, 0);
  return c;
}

/** Versions d'une image à lire, avec le mode de découpage Tesseract (11 : texte épars, 3 : page) et le poids au vote. */
function versions(source, complete) {
  const { width: largeur, height: hauteur } = source;
  const pixels = source.getContext('2d', { willReadFrequently: true }).getImageData(0, 0, largeur, hauteur).data;
  const luminance = new Uint8ClampedArray(largeur * hauteur);
  const plusClair = new Uint8ClampedArray(largeur * hauteur);
  for (let i = 0, j = 0; i < luminance.length; i += 1, j += 4) {
    luminance[i] = 0.299 * pixels[j] + 0.587 * pixels[j + 1] + 0.114 * pixels[j + 2];
    plusClair[i] = Math.max(pixels[j], pixels[j + 1], pixels[j + 2]);
  }
  const gris = etirer(luminance);
  let canevasGris = null;
  const imageGrise = () => { canevasGris = canevasGris || versCanevas(gris, largeur, hauteur); return canevasGris; };
  const sortie = [
    { image: imageGrise, psm: '11', poids: 1.5 },
    { image: imageGrise, psm: '3', poids: 1.5 },
  ];
  if (!complete) return sortie;
  // Fond coloré : le canal le plus clair blanchit le fond sans éclaircir le texte noir
  const clair = etirer(plusClair);
  sortie.push({ image: () => versCanevas(clair, largeur, hauteur), psm: '11', poids: 1 });
  sortie.push({ image: () => versCanevas(filtreMinMax(filtreMinMax(clair, largeur, hauteur, true), largeur, hauteur, false), largeur, hauteur), psm: '11', poids: 1 });
  let floute = null;
  const seuil = (s) => () => {
    floute = floute || flou(clair, largeur, hauteur, 2);
    const noirBlanc = new Uint8ClampedArray(floute.length);
    for (let i = 0; i < floute.length; i += 1) noirBlanc[i] = floute[i] > s ? 255 : 0;
    return versCanevas(noirBlanc, largeur, hauteur);
  };
  sortie.push({ image: seuil(110), psm: '11', poids: 1 });
  sortie.push({ image: seuil(80), psm: '11', poids: 1 });
  return sortie;
}

// ---------------------------------------------------------------------------------------------------------------
// PDF
// ---------------------------------------------------------------------------------------------------------------
let pdfjs = null;

async function chargerPdfjs() {
  if (!pdfjs) {
    pdfjs = (async () => {
      // Lecteur PDF lancé par l'application (script .js compilé) : pas de dépendance au type servi pour les .mjs
      const [module, { default: LecteurPdf }] = await Promise.all([
        import('pdfjs-dist/legacy/build/pdf.mjs'),
        import('pdfjs-dist/legacy/build/pdf.worker.min.mjs?worker'),
      ]);
      if (!module.GlobalWorkerOptions.workerPort) module.GlobalWorkerOptions.workerPort = new LecteurPdf();
      return module;
    })().catch((e) => {
      pdfjs = null;
      throw e;
    });
  }
  return pdfjs;
}

/** Texte d'un PDF produit par un logiciel ; pages scannées rendues en images (deux premières pages). */
async function lirePdf(fichier) {
  const lib = await chargerPdfjs();
  const chargement = lib.getDocument({
    data: new Uint8Array(await fichier.arrayBuffer()),
    wasmUrl: `${racineOcr()}pdfjs/`,
    isEvalSupported: false,
    enableScripting: false,
  });
  try {
    const pdf = await chargement.promise;
    const textes = [];
    const images = [];
    for (let n = 1; n <= Math.min(2, pdf.numPages); n += 1) {
      const page = await pdf.getPage(n);
      const contenu = await page.getTextContent();
      const texte = contenu.items.map((item) => `${item.str}${item.hasEOL ? '\n' : ' '}`).join('');
      if (texte.replace(/[^A-Za-z0-9]/g, '').length >= 40) {
        textes.push(texte);
        continue;
      }
      const vue = page.getViewport({ scale: 1 });
      const echelle = Math.min(4, LARGEUR_LECTURE / Math.max(vue.width, vue.height));
      const vueRendue = page.getViewport({ scale: echelle });
      const c = canevas(Math.ceil(vueRendue.width), Math.ceil(vueRendue.height));
      const ctx = c.getContext('2d', { willReadFrequently: true });
      ctx.fillStyle = '#fff';
      ctx.fillRect(0, 0, c.width, c.height);
      await page.render({ canvas: c, canvasContext: ctx, viewport: vueRendue }).promise;
      images.push(c);
    }
    return { textes, images };
  } finally {
    chargement.destroy();
  }
}

// ---------------------------------------------------------------------------------------------------------------
// Lecture
// ---------------------------------------------------------------------------------------------------------------
/**
 * Textes lus sur un fichier : [{ texte, poids }]. complete : toutes les versions de l'image (carte grise sur fond
 * coloré) ; sinon niveaux de gris seulement. progression(0..1) suit l'avancement.
 */
export async function lireTextes(fichier, { complete = true, progression = () => {} } = {}) {
  progression(0.02);
  let images = [];
  const textes = [];
  if (fichier.type === 'application/pdf' || /\.pdf$/i.test(fichier.name || '')) {
    const pdf = await lirePdf(fichier);
    textes.push(...pdf.textes.map((texte) => ({ texte, poids: 2 })));
    images = pdf.images;
  } else {
    images = [await imageVersCanevas(fichier)];
  }
  if (!images.length) {
    progression(1);
    return textes;
  }
  const travail = await obtenirMoteur();
  try {
    const aFaire = images.flatMap((image) => versions(image, complete));
    for (let k = 0; k < aFaire.length; k += 1) {
      const { image, psm, poids } = aFaire[k];
      await travail.setParameters({ tessedit_pageseg_mode: psm });
      const { data } = await travail.recognize(image());
      textes.push({ texte: data.text || '', poids });
      progression(0.1 + (0.9 * (k + 1)) / aFaire.length);
    }
  } finally {
    arreterPlusTard();
  }
  return textes;
}
