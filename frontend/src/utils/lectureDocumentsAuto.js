// Lecture des pièces d'un véhicule Automobile mono (carte grise, visite technique, preuve de paiement) : analyse des
// textes reconnus sur la pièce (utils/ocrDocuments.js), plusieurs passes d'une même image, chaque champ retenu au vote.
// Fonctions pures, sans navigateur : seuls les champs lus avec assez d'assurance sont rendus ; l'écran propose, le
// producteur vérifie. Rien n'est jamais exigé (demande du 2026-12-09 : « le téléchargement de ces fichiers ne doit pas
// être un facteur bloquant »).

export const TYPES_PIECES_AUTO = [
  { cle: 'CARTE_GRISE', libelle: 'Carte grise' },
  { cle: 'VISITE_TECHNIQUE', libelle: 'Visite technique' },
  { cle: 'PREUVE_PAIEMENT', libelle: 'Preuve de paiement' },
];

const MOIS = {
  JANVIER: 1, JANV: 1, FEVRIER: 2, FEVR: 2, FEV: 2, MARS: 3, AVRIL: 4, AVR: 4, MAI: 5, JUIN: 6, JUILLET: 7, JUIL: 7,
  AOUT: 8, SEPTEMBRE: 9, SEPT: 9, OCTOBRE: 10, OCT: 10, NOVEMBRE: 11, NOV: 11, DECEMBRE: 12, DEC: 12,
};

export const sansAccents = (s) => String(s ?? '').normalize('NFD').replace(/[̀-ͯ]/g, '');
const majuscules = (s) => sansAccents(s).toUpperCase();
const compact = (s) => majuscules(s).replace(/[^A-Z0-9]/g, '');

/** Lignes d'un texte : { brut, texte } (texte en majuscules sans accents ni ponctuation parasite). */
export function lignes(texte) {
  return String(texte ?? '')
    .split(/\r?\n/)
    .map((brut) => ({
      brut: brut.trim(),
      texte: majuscules(brut).replace(/[“”"‘’`«»|{}[\]()_:;,!?*#]/g, ' ').replace(/\s+/g, ' ').trim(),
    }))
    .filter((l) => l.texte);
}

/**
 * Valeur lue dans au moins `passes` lectures distinctes (champ qui change le tarif : une seule lecture d'un chiffre
 * n'est pas sûre), puis la plus souvent lue parmi elles.
 */
export function voterAccord(candidats, passes = 2) {
  const lectures = new Map();
  for (const c of candidats) {
    if (c.valeur === null || c.valeur === undefined || c.valeur === '') continue;
    const cle = typeof c.valeur === 'object' ? JSON.stringify(c.valeur) : String(c.valeur);
    if (!lectures.has(cle)) lectures.set(cle, new Set());
    lectures.get(cle).add(c.passe ?? 0);
  }
  const garder = (c) => {
    const cle = typeof c.valeur === 'object' ? JSON.stringify(c.valeur) : String(c.valeur);
    return (lectures.get(cle)?.size || 0) >= passes;
  };
  return voter(candidats.filter((c) => c.valeur !== null && c.valeur !== undefined && c.valeur !== '' && garder(c)));
}

/** Valeur la plus souvent lue (poids cumulés) ; à égalité, la première rencontrée. */
export function voter(candidats) {
  const scores = new Map();
  candidats.forEach(({ valeur, poids = 1 }, rang) => {
    if (valeur === null || valeur === undefined || valeur === '') return;
    const cle = typeof valeur === 'object' ? JSON.stringify(valeur) : String(valeur);
    const score = scores.get(cle) || { valeur, total: 0, rang };
    score.total += poids;
    scores.set(cle, score);
  });
  let meilleur = null;
  for (const score of scores.values()) {
    if (!meilleur || score.total > meilleur.total || (score.total === meilleur.total && score.rang < meilleur.rang)) meilleur = score;
  }
  return meilleur ? meilleur.valeur : null;
}

function dateIso(jour, mois, annee) {
  const j = Number(jour);
  const m = Number(mois);
  let a = Number(annee);
  if (a < 100) a += a > 60 ? 1900 : 2000;
  if (!(a >= 1950 && a <= 2100 && m >= 1 && m <= 12 && j >= 1 && j <= 31)) return null;
  const d = new Date(Date.UTC(a, m - 1, j));
  if (d.getUTCMonth() !== m - 1) return null;
  return `${a}-${String(m).padStart(2, '0')}-${String(j).padStart(2, '0')}`;
}

/** Dates d'une ligne, dans l'ordre : 07-10-2024, 07/10/24, 7 octobre 2024, 2024-10-07. */
export function datesDe(texte) {
  const t = majuscules(texte).replace(/[Oo](?=\d)|(?<=\d)[Oo]/g, '0');
  const trouvees = [];
  const motifs = [
    [/(?<!\d)(\d{1,2})\s?[-/.]\s?(\d{1,2})\s?[-/.]\s?(\d{4}|\d{2})(?!\d)/g, (m) => dateIso(m[1], m[2], m[3])],
    [/(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)/g, (m) => dateIso(m[3], m[2], m[1])],
    [/(?<!\d)(\d{1,2})(?:ER)?\s+([A-Z]{3,9})\.?\s+(\d{4})(?!\d)/g, (m) => (MOIS[m[2]] ? dateIso(m[1], MOIS[m[2]], m[3]) : null)],
  ];
  for (const [motif, lire] of motifs) {
    for (const m of t.matchAll(motif)) {
      const iso = lire(m);
      if (iso) trouvees.push({ iso, position: m.index });
    }
  }
  return trouvees.sort((a, b) => a.position - b.position).map((d) => d.iso);
}

// ---------------------------------------------------------------------------------------------------------------
// Immatriculation : format ivoirien AA-123-BC-01 (corrigé position par position), ancien format 1234 AB 01 près du libellé
// ---------------------------------------------------------------------------------------------------------------
const VERS_LETTRE = { 0: 'O', 1: 'I', 2: 'Z', 5: 'S', 6: 'G', 8: 'B' };
const VERS_CHIFFRE = { O: '0', Q: '0', D: '0', U: '0', I: '1', L: '1', J: '1', T: '7', Z: '2', S: '5', B: '8', G: '6', A: '4' };

function corrigerPositions(brut, gabarit) {
  if (brut.length !== gabarit.length) return null;
  let corrections = 0;
  let sortie = '';
  for (let i = 0; i < gabarit.length; i += 1) {
    const c = brut[i];
    if (gabarit[i] === 'L') {
      if (/[A-Z]/.test(c)) sortie += c;
      else if (VERS_LETTRE[c]) { sortie += VERS_LETTRE[c]; corrections += 1; } else return null;
    } else if (/\d/.test(c)) sortie += c;
    else if (VERS_CHIFFRE[c]) { sortie += VERS_CHIFFRE[c]; corrections += 1; } else return null;
  }
  return corrections <= 2 ? sortie : null;
}

function immatriculationsDe(liste) {
  const candidats = [];
  liste.forEach((ligne, i) => {
    const precedente = liste[i - 1]?.texte || '';
    if (/PRECEDENT/.test(precedente) || /PRECEDENT/.test(ligne.texte)) return;
    const procheLibelle = /IMMATRIC/.test(ligne.texte) || /IMMATRIC/.test(precedente) || /IMMATRIC/.test(liste[i - 2]?.texte || '');
    // Nouveau format, séparateurs lus : AA-831-JJ-01
    for (const m of ligne.texte.matchAll(/(?<![A-Z0-9])([A-Z0-9]{2}) ?[-.] ?([A-Z0-9]{3}) ?[-.] ?([A-Z0-9]{2}) ?[-.] ?([A-Z0-9]{2})(?![A-Z0-9])/g)) {
      const corrige = corrigerPositions(m.slice(1).join(''), 'LLCCCLLCC');
      if (corrige) candidats.push({ valeur: `${corrige.slice(0, 2)}-${corrige.slice(2, 5)}-${corrige.slice(5, 7)}-${corrige.slice(7)}`, poids: procheLibelle ? 3 : 2 });
    }
    if (!procheLibelle) return;
    for (const m of ligne.texte.matchAll(/(?<![A-Z0-9])([A-Z]{2})\s?(\d{3})\s?([A-Z]{2})\s?(\d{2})(?![A-Z0-9])/g)) {
      candidats.push({ valeur: `${m[1]}-${m[2]}-${m[3]}-${m[4]}`, poids: 2 });
    }
    // Ancien format, seulement à côté du libellé : 1234 AB 01
    for (const m of ligne.texte.matchAll(/(?<![A-Z0-9])(\d{1,4}) ?([A-Z]{1,2}) ?(\d{2})(?![A-Z0-9])/g)) {
      candidats.push({ valeur: `${m[1]} ${m[2]} ${m[3]}`, poids: 1 });
    }
  });
  return candidats;
}

// ---------------------------------------------------------------------------------------------------------------
// Numéro de châssis (VIN) : 17 caractères, sans I, O ni Q
// ---------------------------------------------------------------------------------------------------------------
function chassisDe(liste) {
  const candidats = [];
  liste.forEach((ligne, i) => {
    if (/RCCM|RDC|CIABJ/.test(ligne.texte.replace(/\s/g, ''))) return;
    const procheLibelle = [0, 1, 2, 3].some((k) => /VIN|CHASSI|CHASS/.test(liste[i - k]?.texte || ''));
    const morceaux = new Set(ligne.texte.split(' '));
    const sansEspaces = ligne.texte.replace(/[\s-]/g, '');
    if (sansEspaces.length === 17 || sansEspaces.length === 18) morceaux.add(sansEspaces);
    for (const morceau of morceaux) {
      let vin = morceau.replace(/[^A-Z0-9]/g, '').replace(/[IO]/g, (c) => (c === 'I' ? '1' : '0')).replace(/Q/g, '0');
      if (vin.length === 18 && /^[1L]/.test(vin)) vin = vin.slice(1); // barre « / » lue devant le numéro
      if (!/^[A-HJ-NPR-Z0-9]{17}$/.test(vin)) continue;
      const chiffres = (vin.match(/\d/g) || []).length;
      if (chiffres < 3 || chiffres > 14) continue;
      candidats.push({ valeur: vin, poids: procheLibelle ? 2 : 1 });
    }
  });
  return candidats;
}

// ---------------------------------------------------------------------------------------------------------------
// Marque, genre, énergie, modèle
// ---------------------------------------------------------------------------------------------------------------
function distance(a, b) {
  if (Math.abs(a.length - b.length) > 1) return 2;
  const d = Array.from({ length: a.length + 1 }, (_, i) => [i]);
  for (let j = 1; j <= b.length; j += 1) d[0][j] = j;
  for (let i = 1; i <= a.length; i += 1) {
    for (let j = 1; j <= b.length; j += 1) {
      d[i][j] = Math.min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
    }
  }
  return d[a.length][b.length];
}

function fenetreApres(liste, motif, largeur) {
  const indices = new Set();
  liste.forEach((ligne, i) => {
    if (motif.test(ligne.texte)) for (let k = 0; k <= largeur; k += 1) indices.add(i + k);
  });
  return indices;
}

function marquesDe(liste, marques) {
  const candidats = [];
  const connues = (marques || [])
    .map((m) => ({ marque: m, cle: compact(m.libelle), mots: majuscules(m.libelle).split(/[^A-Z0-9]+/).filter(Boolean) }))
    .filter((m) => m.cle.length >= 2);
  const zone = fenetreApres(liste, /MARQUE/, 3);
  liste.forEach((ligne, i) => {
    const dansZone = zone.has(i);
    const cleLigne = compact(ligne.texte);
    const mots = ligne.texte.split(' ').map(compact).filter(Boolean);
    for (const m of connues) {
      const entiere = cleLigne === m.cle;
      const contenue = m.cle.length >= 4 && (mots.includes(m.cle) || (m.mots.length > 1 && cleLigne.includes(m.cle)));
      const premiereMot = m.mots[0]?.length >= 5 && mots.includes(m.mots[0]); // MERCEDES pour MERCEDES-BENZ
      const approchee = dansZone && m.cle.length >= 6 && mots.some((mot) => distance(mot, m.cle) <= 1);
      if (entiere || contenue || premiereMot || approchee) {
        candidats.push({ valeur: m.marque, poids: (dansZone ? 3 : 1) + (entiere || contenue ? 1 : 0) });
      }
    }
  });
  return candidats;
}

/** Marque écrite sous le libellé « Marque », absente de la liste de l'application. */
function marqueLueDe(liste) {
  const candidats = [];
  liste.forEach((ligne, i) => {
    if (!/^MARQUE\b/.test(ligne.texte)) return;
    for (let k = 1; k <= 2; k += 1) {
      const suivante = liste[i + k];
      if (suivante && /^[A-Z][A-Z -]{2,20}$/.test(suivante.texte) && suivante.brut === suivante.brut.toUpperCase()
          && !/GENRE|TYPE|COULEUR|VOITURE/.test(suivante.texte)) {
        candidats.push({ valeur: suivante.texte });
        break;
      }
    }
  });
  return candidats;
}

const GENRES_LUS = [
  [/\b(CAMIONNETTE|FOURGON(NETTE)?|PICK ?UP|PICK-UP)\b/, /CAMIONNETTE|FOURGON|PICK/],
  [/\b(TRACTEUR( ROUTIER)?)\b/, /TRACTEUR/],
  [/\bCAMION\b/, /^CAMION\b(?!NETTE)|\bCAMION$/],
  [/\b(MOTO|MOTOCYCLETTE|CYCLOMOTEUR|TRICYCLE|SCOOTER)\b/, /ROUES|MOTO/],
  [/\b(AUTOBUS|AUTOCAR|MINIBUS|MINICAR)\b/, /BUS|AUTOCAR|TRANSPORT (EN )?COMMUN/],
  [/\b(VOITURE|VOITURE PARTICULIERE|VP|BERLINE|BREAK)\b/, /PARTICULIER|TOURISME/],
];

function genresDe(liste, genres) {
  const candidats = [];
  const zone = fenetreApres(liste, /GENRE/, 3);
  liste.forEach((ligne, i) => {
    if (/USAGE|TYPE COMM/.test(ligne.texte)) return;
    for (const [lu, libelle] of GENRES_LUS) {
      const m = ligne.texte.match(lu);
      if (!m) continue;
      const correspondants = (genres || []).filter((g) => libelle.test(majuscules(g.libelle)));
      if (correspondants.length === 1) candidats.push({ valeur: correspondants[0], poids: zone.has(i) ? 2 : 1 });
      break;
    }
  });
  return candidats;
}

const ENERGIES = [
  [/\b(ESSENCE|SUPER(CARBURANT)?)\b/, 'Essence'],
  [/\b(DIESEL|GASOIL|GAZOLE|GAS OIL|GAS-OIL)\b/, 'Diesel'],
  [/\b(ELECTRIQUE|ELECTRICITE)\b/, 'Électrique'],
  [/\bHYBRIDE\b/, 'Hybride'],
];

function energiesDe(liste) {
  const candidats = [];
  const zone = fenetreApres(liste, /ENERGIE|CARBURANT|SOURCE D/, 3);
  liste.forEach((ligne, i) => {
    for (const [motif, valeur] of ENERGIES) {
      if (motif.test(ligne.texte)) candidats.push({ valeur, poids: zone.has(i) ? 2 : 1 });
    }
  });
  return candidats;
}

const MOTS_NON_MODELES = /^(MARQUE|GENRE|TYPE|COULEUR|CARROSSERIE|ENERGIE|USAGE|VOITURE|PRIVE|ESSENCE|DIESEL|NOIR|NOIRE|BLANC|BLANCHE|GRIS|GRISE|ROUGE|BLEU|BLEUE|VERT|VERTE|JAUNE|BEIGE|MARRON|ORANGE|ARGENT|DORE|CARTE|GRISE|RDC|NUMERO|DATE|PLACES|PUISSANCE|CYLINDREE|COND|INT|PTS|CONDUITE|INTERIEURE|COMMERCIAL|TECHNIQUE)$/;

function modelesDe(liste, marqueRetenue) {
  const candidats = [];
  const cleMarque = marqueRetenue ? compact(marqueRetenue.libelle) : '';
  liste.forEach((ligne, i) => {
    if (!/TYPE ?COMM|COMMERC/.test(ligne.texte)) return;
    for (let k = 1; k <= 4; k += 1) {
      const suivante = liste[i + k];
      if (!suivante) break;
      if (/COULEUR|CARROSSERIE|ENERGIE|GENRE/.test(suivante.texte)) break;
      const texte = suivante.texte.replace(/^[-. ]+|[-. ]+$/g, '');
      if (!/^[A-Z0-9][A-Z0-9 .-]{1,24}$/.test(texte) || suivante.brut !== suivante.brut.toUpperCase()) continue;
      if ((texte.match(/[A-Z]/g) || []).length < 3) continue;
      if (texte.split(' ').every((mot) => MOTS_NON_MODELES.test(mot)) || compact(texte) === cleMarque) continue;
      candidats.push({ valeur: texte, poids: 1 });
      break;
    }
  });
  return candidats;
}

// ---------------------------------------------------------------------------------------------------------------
// Nombres sous leurs libellés : places, puissance fiscale, cylindrée, charge utile
// ---------------------------------------------------------------------------------------------------------------
const LIBELLES_NOMBRES = [
  ['places', /PLACES? ASSIS|NOMBRE DE PLACES|\bPLACES\b(?= ASSIS)/, (n) => n >= 1 && n <= 99],
  ['puissance', /PUISSANCE|FISCALE|\bCV\b/, (n) => n >= 1 && n <= 60],
  ['cylindree', /CYLINDR|\bCC\b/, (n) => n >= 49 && n <= 20000],
  ['ptac', /P ?T ?A ?C|POIDS TOTAL/, (n) => n >= 100 && n <= 100000],
  ['poidsVide', /\bP ?\.? ?V\b|POIDS A VIDE/, (n) => n >= 50 && n <= 60000],
  ['chargeUtile', /\b[CG] ?\.? ?U\b(?! ?\.? ?[A-Z]{2})|CHARGE UTILE/, (n) => n >= 0 && n <= 60000],
];

function nombresDe(liste) {
  const candidats = Object.fromEntries(LIBELLES_NOMBRES.map(([cle]) => [cle, []]));
  const estNumerique = (texte) => /^[\d .]+$/.test(texte) && /\d/.test(texte);
  const nombres = (texte) => texte.split(' ').map((n) => n.replace(/\.(?=\d{3}\b)/g, '')).filter((n) => /^\d+$/.test(n)).map(Number);
  liste.forEach((ligne, i) => {
    // Libellés de la ligne, dans leur ordre d'apparition
    const presents = LIBELLES_NOMBRES
      .map(([cle, motif, borne]) => {
        const m = ligne.texte.match(motif);
        return m ? { cle, borne, position: m.index } : null;
      })
      .filter(Boolean)
      .sort((a, b) => a.position - b.position);
    // « Puissance fiscale (CV) » : un seul libellé
    const uniques = presents.filter((p, k) => !(p.cle === 'puissance' && presents.slice(0, k).some((q) => q.cle === 'puissance')));
    if (!uniques.length) return;
    // Valeurs sur la même ligne, après le dernier libellé (« Puissance fiscale (CV) 8 »)
    const finLigne = ligne.texte.slice(uniques[uniques.length - 1].position).replace(/^[A-Z .]+/, '');
    let valeurs = estNumerique(finLigne.trim()) ? nombres(finLigne.trim()) : [];
    if (!valeurs.length) {
      for (let k = 1; k <= 3 && !valeurs.length; k += 1) {
        const suivante = liste[i + k];
        if (!suivante) break;
        if (estNumerique(suivante.texte)) valeurs = nombres(suivante.texte);
        else if (LIBELLES_NOMBRES.some(([, motif]) => motif.test(suivante.texte)) && k > 1) break;
      }
    }
    if (!valeurs.length) return;
    if (valeurs.length === uniques.length) {
      uniques.forEach((p, k) => { if (p.borne(valeurs[k])) candidats[p.cle].push({ valeur: valeurs[k], poids: uniques.length > 1 ? 2 : 1 }); });
    } else if (uniques.length === 1 && valeurs.length > 1) {
      // Valeurs d'une ligne entière sous un seul libellé lu : rien d'assez sûr
    }
  });
  return candidats;
}

// ---------------------------------------------------------------------------------------------------------------
// Pièces
// ---------------------------------------------------------------------------------------------------------------
function dateApresLibelle(liste, motif, largeur = 4) {
  const candidats = [];
  liste.forEach((ligne, i) => {
    if (!motif.test(ligne.texte)) return;
    for (let k = 0; k <= largeur; k += 1) {
      const suivante = liste[i + k];
      if (!suivante) break;
      const dates = datesDe(suivante.texte);
      if (dates.length) { candidats.push({ valeur: dates[0], poids: k === 0 ? 2 : 1 }); break; }
    }
  });
  return candidats;
}

function toutesLesDates(listes) {
  return listes.flatMap(({ liste }) => liste.flatMap((l) => datesDe(l.texte)));
}

/** Textes des passes : chaînes, ou { texte, poids } (passe la plus fidèle à l'image comptée davantage au vote). */
export function preparer(textes) {
  const listes = (textes || []).map((t) => (typeof t === 'string' || !t
    ? { liste: lignes(t), poids: 1 }
    : { liste: lignes(t.texte), poids: Number(t.poids) > 0 ? Number(t.poids) : 1 }));
  const tout = (fn) => listes.flatMap(({ liste, poids }, passe) => fn(liste).map((c) => ({ ...c, poids: (c.poids ?? 1) * poids, passe })));
  // Accord exigé entre deux lectures quand il y en a plusieurs (une photo) ; texte d'un PDF : une seule lecture, fiable
  const accord = listes.length > 1 ? 2 : 1;
  return { listes, tout, accord };
}

/**
 * Carte grise : textes des passes de lecture (recto et verso mélangés), listes de l'application pour la marque et le
 * genre. Rend { champs, infos } : champs proposés à la saisie, infos gardées pour mémoire.
 */
export function lireCarteGrise(textes, { marques = [], genres = [] } = {}) {
  const { listes, tout, accord } = preparer(textes);
  const champs = {};
  const infos = {};

  const immatriculation = voter(tout(immatriculationsDe));
  if (immatriculation) champs.immatriculation = immatriculation;
  const chassis = voter(tout(chassisDe));
  if (chassis) champs.chassis = chassis;
  const marque = voter(tout((l) => marquesDe(l, marques)));
  if (marque) champs.marque = marque;
  else {
    const lue = voter(tout(marqueLueDe));
    if (lue) infos.marqueLue = lue;
  }
  const modele = voter(tout((l) => modelesDe(l, marque)));
  if (modele) champs.modele = modele;
  const genre = voter(tout((l) => genresDe(l, genres)));
  if (genre) champs.genre = genre;
  const energie = voter(tout(energiesDe));
  if (energie) champs.energie = energie;

  const nombres = listes.map(({ liste, poids }, passe) => ({ trouves: nombresDe(liste), poids, passe }));
  for (const [cle] of LIBELLES_NOMBRES) {
    const valeur = voterAccord(nombres.flatMap(({ trouves, poids, passe }) => trouves[cle].map((c) => ({ ...c, poids: c.poids * poids, passe }))), accord);
    if (valeur === null) continue;
    if (['places', 'puissance', 'chargeUtile'].includes(cle)) champs[cle] = valeur;
    else infos[cle] = valeur;
  }

  let dateMec = voterAccord(tout((l) => dateApresLibelle(l, /CIRCULATION|MISE EN/)), accord);
  const aujourdHui = new Date().toISOString().slice(0, 10);
  if (!dateMec) {
    // Sans libellé lu : la plus ancienne date lue dans deux lectures (la mise en circulation précède l'édition)
    const dates = listes.flatMap(({ liste }, passe) => liste.flatMap((l) => datesDe(l.texte)).map((valeur) => ({ valeur, passe })));
    const sures = [...new Set(dates.map((d) => d.valeur))]
      .filter((d) => d <= aujourdHui && new Set(dates.filter((x) => x.valeur === d).map((x) => x.passe)).size >= accord)
      .sort();
    dateMec = sures[0] || null;
  }
  if (dateMec && dateMec <= aujourdHui) champs.dateMec = dateMec;

  const numero = voter(tout((liste) => liste.flatMap((l) => {
    const m = l.texte.replace(/\s/g, '').match(/(?<![A-Z0-9])CG(\d{6,10})(?!\d)/);
    return m ? [{ valeur: `CG${m[1]}` }] : [];
  })));
  if (numero) infos.numeroCarteGrise = numero;
  return { champs, infos };
}

/** Visite technique : immatriculation, date de la visite et date de fin de validité. */
export function lireVisiteTechnique(textes) {
  const { listes, tout } = preparer(textes);
  const champs = {};
  const immatriculation = voter(tout(immatriculationsDe));
  if (immatriculation) champs.immatriculation = immatriculation;
  const dates = [...new Set(toutesLesDates(listes))].sort();
  let validite = voter(tout((l) => dateApresLibelle(l, /VALID|VALABLE|JUSQU|PROCHAINE|ECHEANCE|EXPIR|LIMITE|PROCHAIN CONTROLE/, 3)));
  if (!validite && dates.length > 1) validite = dates[dates.length - 1];
  if (validite) champs.dateValidite = validite;
  let visite = voter(tout((l) => dateApresLibelle(l, /DATE (DE (LA )?)?(VISITE|CONTROLE)|VISITE DU|CONTROLE DU|EFFECTUE/, 2)));
  if (!visite && dates.length > 1) visite = dates[0];
  if (visite && visite !== validite) champs.dateVisite = visite;
  const centre = voter(tout((liste) => liste.flatMap((l) => (/SICTA|CENTRE DE CONTROLE|CONTROLE TECHNIQUE/.test(l.texte) && l.texte.length <= 60
    ? [{ valeur: l.brut.slice(0, 60) }] : []))));
  if (centre) champs.centre = centre;
  return { champs, infos: {} };
}

const MODES_PAIEMENT = [
  [/ORANGE ?MONEY|\bOM\b/, 'Orange Money'],
  [/MTN|MOMO|MOBILE ?MONEY/, 'MTN Mobile Money'],
  [/\bMOOV\b|FLOOZ/, 'Moov Money'],
  [/\bWAVE\b/, 'Wave'],
  [/VIREMENT/, 'Virement'],
  [/CHEQUE/, 'Chèque'],
  [/ESPECES|CASH/, 'Espèces'],
  [/\bVISA\b|MASTERCARD|CARTE BANCAIRE/, 'Carte bancaire'],
];

function montantsDe(liste) {
  const candidats = [];
  liste.forEach((ligne, i) => {
    const libelle = /MONTANT|TOTAL|NET A PAYER|SOMME|PRIME|PAYE|REGLE|DEBIT|TRANSFERT/.test(ligne.texte)
      || /MONTANT|TOTAL|NET A PAYER|SOMME/.test(liste[i - 1]?.texte || '');
    for (const m of ligne.texte.matchAll(/(?<![\d.])(\d{1,3}(?:[ .]\d{3})+|\d{3,9})(?:,\d{1,2})?\s*(F ?CFA|FCFA|XOF|CFA|F\b|FRANCS?)?(?![\d])/g)) {
      const valeur = Number(m[1].replace(/[ .]/g, ''));
      if (!(valeur >= 500 && valeur <= 500000000)) continue;
      const devise = Boolean(m[2]) || /F ?CFA|XOF/.test(ligne.texte);
      if (!devise && !libelle) continue;
      if (datesDe(m[0]).length) continue;
      candidats.push({ valeur, poids: (libelle ? 2 : 0) + (devise ? 1 : 0) });
    }
  });
  return candidats;
}

/** Preuve de paiement : montant, date, mode et référence de l'opération. */
export function lirePaiement(textes) {
  const { listes, tout } = preparer(textes);
  const champs = {};
  const montant = voter(tout(montantsDe));
  if (montant) champs.montant = montant;
  const date = voter(tout((l) => dateApresLibelle(l, /DATE|LE /, 1))) || toutesLesDates(listes)[0];
  if (date) champs.datePaiement = date;
  const mode = voter(tout((liste) => liste.flatMap((l) => MODES_PAIEMENT.filter(([motif]) => motif.test(l.texte)).map(([, valeur]) => ({ valeur })))));
  if (mode) champs.mode = mode;
  const reference = voter(tout((liste) => liste.flatMap((l) => {
    const m = l.texte.match(/(?:REF(?:ERENCE)?|TRANSACTION|ID TRANS\w*|N° ?OPERATION|OPERATION)\s*(?:N[O°]?)?\s*[: ]?\s*([A-Z0-9][A-Z0-9.-]{5,30})/);
    return m && /\d/.test(m[1]) ? [{ valeur: m[1] }] : [];
  })));
  if (reference) champs.reference = reference;
  return { champs, infos: {} };
}

export function lirePiece(type, textes, listes = {}) {
  if (type === 'CARTE_GRISE') return lireCarteGrise(textes, listes);
  if (type === 'VISITE_TECHNIQUE') return lireVisiteTechnique(textes);
  if (type === 'PREUVE_PAIEMENT') return lirePaiement(textes);
  return { champs: {}, infos: {} };
}

/** Champs lus à garder avec la pièce (production/documents_auto.py : textes courts, clés connues). */
export function donneesAGarder(lecture) {
  const sortie = {};
  const tout = { ...(lecture?.infos || {}), ...(lecture?.champs || {}) };
  for (const [cle, valeur] of Object.entries(tout)) {
    if (valeur === null || valeur === undefined || valeur === '') continue;
    sortie[cle] = typeof valeur === 'object' ? String(valeur.libelle ?? '') : String(valeur);
  }
  if (sortie.marqueLue && !sortie.marque) sortie.marque = sortie.marqueLue;
  delete sortie.marqueLue;
  return sortie;
}
