// Fichiers de lecture des pièces Automobile (carte grise, visite technique, preuve de paiement) servis par l'application
// elle-même : ni CDN, ni envoi des pièces hors du poste (frontend/src/utils/ocrDocuments.js). Copiés de node_modules dans
// public/ocr avant « npm run dev » et « npm run build » (scripts predev et prebuild) ; dossier non suivi par git.
import { copyFileSync, existsSync, mkdirSync, statSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const racine = join(dirname(fileURLToPath(import.meta.url)), '..');
const modules = join(racine, 'node_modules');
const cible = join(racine, 'public', 'ocr');
const fichiers = [
  ['tesseract.js/dist/worker.min.js', 'worker.min.js'],
  ['tesseract.js-core/tesseract-core-simd-lstm.wasm.js', 'tesseract-core-simd-lstm.wasm.js'],
  ['tesseract.js-core/tesseract-core-relaxedsimd-lstm.wasm.js', 'tesseract-core-relaxedsimd-lstm.wasm.js'],
  ['tesseract.js-core/tesseract-core-lstm.wasm.js', 'tesseract-core-lstm.wasm.js'],
  ['@tesseract.js-data/fra/4.0.0_best_int/fra.traineddata.gz', 'fra.traineddata.gz'],
  // Décodeurs d'images des PDF scannés (JPEG 2000, JBIG2) et profils de couleur
  ...['openjpeg.wasm', 'openjpeg_nowasm_fallback.js', 'jbig2.wasm', 'jbig2_nowasm_fallback.js', 'qcms_bg.wasm']
    .map((nom) => [`pdfjs-dist/wasm/${nom}`, `pdfjs/${nom}`]),
];

mkdirSync(join(cible, 'pdfjs'), { recursive: true });
let copies = 0;
for (const [source, nom] of fichiers) {
  const de = join(modules, source);
  const vers = join(cible, nom);
  if (!existsSync(de)) {
    console.warn(`Lecture des pièces Auto : ${source} absent (npm install), la lecture automatique sera indisponible.`);
    continue;
  }
  if (existsSync(vers) && statSync(vers).size === statSync(de).size && statSync(vers).mtimeMs >= statSync(de).mtimeMs) continue;
  copyFileSync(de, vers);
  copies += 1;
}
if (copies) console.log(`Lecture des pièces Auto : ${copies} fichier(s) copié(s) dans public/ocr.`);
