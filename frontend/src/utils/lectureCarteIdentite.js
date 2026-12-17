// Lecture d'une carte d'identité (demande du 2026-12-17 : « permettre le chargement de sa carte d'identité pour remplir les champs
// concernés ») : analyse des textes reconnus sur la carte (utils/ocrDocuments.js), plusieurs passes d'une même image.
// Fonctions pures, sans navigateur. Comme pour la carte grise, un champ n'est rendu que s'il est lu de la même façon dans deux
// lectures (une seule lecture d'une photo n'est pas sûre : sur l'exemplaire, une passe lisait 1968 pour 1969) ; la bande MRZ du
// verso, contrôlée par ses chiffres de contrôle, suffit seule.
//
// Cartes reconnues : CNI ivoirienne (n° CI + 9 chiffres ; libellés Prénom(s), Nom, Date de naissance, Sexe, Lieu de naissance,
// Date d'expiration), ancienne CNI (n° C + 10 chiffres ; « Né(e) le ... à ... »), et toute pièce à bande MRZ (carte TD1 au verso,
// passeport TD3).

import { preparer, sansAccents, voter, voterAccord } from './lectureDocumentsAuto';

const majuscules = (s) => sansAccents(s).toUpperCase();

const MOIS = {
  JANVIER: 1, JANV: 1, FEVRIER: 2, FEVR: 2, FEV: 2, MARS: 3, AVRIL: 4, AVR: 4, MAI: 5, JUIN: 6, JUILLET: 7, JUIL: 7,
  AOUT: 8, SEPTEMBRE: 9, SEPT: 9, OCTOBRE: 10, OCT: 10, NOVEMBRE: 11, NOV: 11, DECEMBRE: 12, DEC: 12,
};

const aujourdHui = () => new Date().toISOString().slice(0, 10);

function dateIso(jour, mois, annee) {
  const j = Number(jour);
  const m = Number(mois);
  const a = Number(annee);
  if (!(a >= 1900 && a <= 2100 && m >= 1 && m <= 12 && j >= 1 && j <= 31)) return null;
  const d = new Date(Date.UTC(a, m - 1, j));
  if (d.getUTCMonth() !== m - 1) return null;
  return `${a}-${String(m).padStart(2, '0')}-${String(j).padStart(2, '0')}`;
}

/** Dates d'une ligne, années de 1900 à 2100 (une date de naissance peut précéder 1950) : 01/08/1969, 1 août 1969. */
export function datesDe(texte) {
  const t = majuscules(texte).replace(/[Oo](?=\d)|(?<=\d)[Oo]/g, '0');
  const trouvees = [];
  for (const m of t.matchAll(/(?<!\d)(\d{1,2})\s?[-/.]\s?(\d{1,2})\s?[-/.]\s?(\d{4})(?!\d)/g)) {
    const iso = dateIso(m[1], m[2], m[3]);
    if (iso) trouvees.push({ iso, position: m.index });
  }
  for (const m of t.matchAll(/(?<!\d)(\d{1,2})(?:ER)?\s+([A-Z]{3,9})\.?\s+(\d{4})(?!\d)/g)) {
    const iso = MOIS[m[2]] ? dateIso(m[1], MOIS[m[2]], m[3]) : null;
    if (iso) trouvees.push({ iso, position: m.index });
  }
  return trouvees.sort((a, b) => a.position - b.position).map((d) => d.iso);
}

// ---------------------------------------------------------------------------------------------------------------
// Libellés et valeurs
// ---------------------------------------------------------------------------------------------------------------
const MOTS_LIBELLES = new Set([
  'NOM', 'NOMS', 'PRENOM', 'PRENOMS', 'PRENOMIS', 'DATE', 'NAISSANCE', 'SEXE', 'TAILLE', 'NATIONALITE', 'LIEU', 'EXPIRATION',
  'SIGNATURE', 'TITULAIRE', 'REPUBLIQUE', 'CARTE', 'NATIONALE', 'IDENTITE', 'COTE', 'IVOIRE', 'PROFESSION', 'DOMICILE',
  'DELIVRANCE', 'DELIVREE', 'AUTORITE', 'VALABLE', 'JUSQU', 'PERE', 'MERE', 'ADRESSE', 'NNI', 'REPUBLIC', 'IDENTITY', 'CARD',
]);

const ETIQUETTE_PRENOMS = /^PRENOM/;
const ETIQUETTE_NOM = /^NOMS?\b(?! ?DE JEUNE)/;
const ETIQUETTE_LIBELLE = /^(PRENOM|NOMS?\b|DATE|SEXE|TAILLE|NATIONALITE|LIEU|SIGNATURE|PROFESSION|DOMICILE|NE ?E? LE|NEE? LE)/;

const VERS_LETTRE = { 0: 'O', 1: 'I', 5: 'S', 8: 'B', 6: 'G', 2: 'Z' };
const VERS_CHIFFRE = { O: '0', Q: '0', D: '0', U: '0', I: '1', L: '1', J: '1', T: '7', Z: '2', S: '5', B: '8', G: '6' };

/**
 * Nom ou prénoms lus sur une ligne : majuscules (une carte les imprime ainsi), lettres, apostrophes et tirets. Un chiffre isolé dans
 * un mot de lettres est corrigé (0 -> O) ; une lettre seule en bord de ligne (trace du fond) est retirée. null si ce n'est pas un nom.
 */
export function nomLu(brut) {
  // Trace du fond en bord de ligne (une lettre, un signe) : retirée avant de juger la ligne
  const jetons = sansAccents(String(brut ?? '')).trim().split(/\s+/).filter(Boolean);
  const parasite = (jeton) => jeton.replace(/[^A-Za-z]/g, '').length < 2;
  while (jetons.length && parasite(jetons[0])) jetons.shift();
  while (jetons.length && parasite(jetons[jetons.length - 1])) jetons.pop();
  const texte = jetons.join(' ');
  if (!texte || texte !== texte.toUpperCase()) return null;
  const mots = texte
    .replace(/[^A-Z0-9' -]/g, ' ')
    .split(/\s+/)
    .filter(Boolean)
    .map((mot) => (/[A-Z]/.test(mot) ? mot.replace(/\d/g, (c) => VERS_LETTRE[c] || c) : mot))
    .filter((mot) => /^[A-Z][A-Z'-]*$/.test(mot));
  while (mots.length && mots[0].length < 2) mots.shift();
  while (mots.length && mots[mots.length - 1].length < 2) mots.pop();
  if (!mots.length || mots.length > 5) return null;
  if (mots.some((mot) => MOTS_LIBELLES.has(mot.replace(/['-]/g, '')))) return null;
  const valeur = mots.join(' ');
  const lettres = (valeur.match(/[A-Z]/g) || []).length;
  // Ligne surtout faite d'autre chose que de lettres (motif du fond, photo) : pas un nom
  const utiles = texte.replace(/\s/g, '').length;
  if (lettres < 2 || valeur.length > 40 || lettres < utiles * 0.7) return null;
  return valeur;
}

/** Texte qui suit le libellé sur sa ligne (« Nom : KOUASSI », « Prénom(s) YAO »), null si la ligne n'a que le libellé. */
function resteDeLigne(brut, etiquette) {
  const deuxPoints = brut.indexOf(':');
  if (deuxPoints >= 0 && etiquette.test(majuscules(brut.slice(0, deuxPoints)).replace(/[^A-Z ]/g, ' ').replace(/\s+/g, ' ').trim())) {
    return brut.slice(deuxPoints + 1);
  }
  const premier = brut.match(/^\s*(\S+)\s+(.*)$/);
  if (premier && etiquette.test(majuscules(premier[1]).replace(/[^A-Z]/g, ''))) return premier[2];
  return null;
}

/** Valeur écrite après un libellé sur la même ligne, sinon sur l'une des lignes suivantes. */
function valeurApres(liste, i, etiquette, lire, largeur = 3) {
  const reste = resteDeLigne(liste[i].brut, etiquette);
  if (reste) {
    const v = lire(reste);
    if (v) return { valeur: v, indice: i };
  }
  for (let k = 1; k <= largeur; k += 1) {
    const suivante = liste[i + k];
    if (!suivante) break;
    if (ETIQUETTE_LIBELLE.test(suivante.texte) && !etiquette.test(suivante.texte)) break;
    const v = lire(suivante.brut);
    if (v) return { valeur: v, indice: i + k };
  }
  return null;
}

function prenomsEtNomDe(liste) {
  const prenoms = [];
  const noms = [];
  liste.forEach((ligne, i) => {
    if (ETIQUETTE_PRENOMS.test(ligne.texte)) {
      const lu = valeurApres(liste, i, ETIQUETTE_PRENOMS, nomLu);
      if (!lu) return;
      prenoms.push({ valeur: lu.valeur, poids: 2 });
      // Libellé « Nom » parfois illisible : la ligne de nom qui suit les prénoms, avant tout autre libellé
      for (let k = 1; k <= 2; k += 1) {
        const suivante = liste[lu.indice + k];
        if (!suivante || (ETIQUETTE_LIBELLE.test(suivante.texte) && !ETIQUETTE_NOM.test(suivante.texte))) break;
        if (ETIQUETTE_NOM.test(suivante.texte)) break;
        const nom = nomLu(suivante.brut);
        if (nom && nom !== lu.valeur) { noms.push({ valeur: nom, poids: 1 }); break; }
      }
    } else if (ETIQUETTE_NOM.test(ligne.texte)) {
      const lu = valeurApres(liste, i, ETIQUETTE_NOM, nomLu);
      if (lu) noms.push({ valeur: lu.valeur, poids: 2 });
    }
  });
  return { prenoms, noms };
}

// ---------------------------------------------------------------------------------------------------------------
// Numéro de la carte
// ---------------------------------------------------------------------------------------------------------------
const enChiffres = (s) => {
  let sortie = '';
  for (const c of s) {
    if (/\d/.test(c)) sortie += c;
    else if (VERS_CHIFFRE[c]) sortie += VERS_CHIFFRE[c];
    else return null;
  }
  return sortie;
};

function numerosDe(liste) {
  const candidats = [];
  for (const ligne of liste) {
    if (ligne.texte.includes('<')) continue;
    const libelle = /\bN ?[O°]\b|N°|NUMERO|\bNO\b/.test(ligne.texte) ? 2 : 1;
    const compacte = ligne.texte.replace(/[\s.-]/g, '');
    // CNI ivoirienne : CI suivi de 9 chiffres (CI006394071)
    for (const m of compacte.matchAll(/(?<![A-Z0-9])C[I1L|]([0-9OQDILUJTZSBG]{9})(?![0-9A-Z])/g)) {
      const chiffres = enChiffres(m[1]);
      if (chiffres) candidats.push({ valeur: `CI${chiffres}`, poids: libelle + 1 });
    }
    // Ancienne CNI : C suivi de 10 chiffres, souvent groupés (C 0012 3456 78)
    for (const m of ligne.texte.matchAll(/(?<![A-Z0-9])C ?(\d{4}) ?(\d{4}) ?(\d{2})(?![0-9])/g)) {
      candidats.push({ valeur: `C${m[1]}${m[2]}${m[3]}`, poids: libelle });
    }
  }
  return candidats;
}

// ---------------------------------------------------------------------------------------------------------------
// Dates, sexe, lieu de naissance, nationalité, profession
// ---------------------------------------------------------------------------------------------------------------
const ETIQUETTE_NAISSANCE = /DATE DE NAISSANCE|DATE NAISSANCE|NE ?E? LE|NEE? LE|^NAISSANCE|DATE OF BIRTH/;
const ETIQUETTE_EXPIRATION = /EXPIR|VALABLE JUSQU|FIN DE VALIDITE|DATE OF EXPIRY/;
const ETIQUETTE_DELIVRANCE = /DELIVR|DATE D ?EMISSION|EMISE? LE|ETABLIE? LE|DATE OF ISSUE/;
const ENTETE_IDENTITE = /SEXE|TAILLE|NATIONALITE/;

function dateApres(liste, motif, largeur = 2) {
  const candidats = [];
  liste.forEach((ligne, i) => {
    if (!motif.test(ligne.texte) || (motif === ETIQUETTE_NAISSANCE && /LIEU/.test(ligne.texte))) return;
    for (let k = 0; k <= largeur; k += 1) {
      const suivante = liste[i + k];
      if (!suivante) break;
      if (k > 0 && (ETIQUETTE_EXPIRATION.test(suivante.texte) || ETIQUETTE_DELIVRANCE.test(suivante.texte) || /^LIEU/.test(suivante.texte))) break;
      const dates = datesDe(suivante.texte);
      if (dates.length) { candidats.push({ valeur: dates[0], poids: k === 0 ? 2 : 1 }); break; }
    }
  });
  return candidats;
}

/** Date de naissance : sous son libellé, ou sur la ligne d'en-tête Sexe / Taille / Nationalité (libellé illisible) et la suivante. */
function naissancesDe(liste) {
  const candidats = dateApres(liste, ETIQUETTE_NAISSANCE);
  liste.forEach((ligne, i) => {
    if (!ENTETE_IDENTITE.test(ligne.texte) || ETIQUETTE_NAISSANCE.test(ligne.texte)) return;
    for (let k = 0; k <= 1; k += 1) {
      const dates = datesDe(liste[i + k]?.texte || '');
      if (dates.length) { candidats.push({ valeur: dates[0], poids: 1 }); break; }
    }
  });
  return candidats;
}

function sexesDe(liste) {
  const candidats = [];
  liste.forEach((ligne, i) => {
    if (!/SEXE|\bSEX\b/.test(ligne.texte)) return;
    for (let k = 0; k <= 3; k += 1) {
      const suivante = liste[i + k];
      if (!suivante) break;
      const apres = k === 0 ? suivante.texte.slice(suivante.texte.search(/SEXE?/) + 4) : suivante.texte;
      if (/\bMASCULIN\b/.test(apres)) { candidats.push({ valeur: 'M', poids: 2 }); break; }
      if (/\bFEMININ\b/.test(apres)) { candidats.push({ valeur: 'F', poids: 2 }); break; }
      const lettres = apres.split(' ').filter((mot) => /^[MF]$/.test(mot));
      if (lettres.length === 1) { candidats.push({ valeur: lettres[0], poids: 1 }); break; }
    }
  });
  return candidats;
}

/** Lieu de naissance : ville en majuscules, code du pays entre parenthèses gardé (« ATTIEGOUAKRO (CIV) »). */
export function lieuLu(brut) {
  const texte = sansAccents(String(brut ?? '')).replace(/^\s*[:.\-]\s*/, '');
  const m = texte.match(/^\s*([A-Z][A-Z' -]*[A-Z])(?:\s*\(\s*([A-Z]{3})\s*\))?/);
  if (!m) return null;
  const ville = nomLu(m[1]);
  if (!ville) return null;
  return m[2] ? `${ville} (${m[2]})` : ville;
}

function lieuxDe(liste) {
  const candidats = [];
  liste.forEach((ligne, i) => {
    if (/^LIEU|LIEU DE NAISSANCE|PLACE OF BIRTH/.test(ligne.texte)) {
      const lu = valeurApres(liste, i, /^LIEU|LIEU DE NAISSANCE|PLACE OF BIRTH/, lieuLu, 2);
      if (lu) candidats.push({ valeur: lu.valeur, poids: 2 });
    }
    // Ancienne carte : « Né(e) le 12/03/1980 à ABIDJAN »
    const ancien = sansAccents(ligne.brut).match(/\bNee?\s*(?:\(e\))?\s*le\s+.*?\d{4}\s+a\s+(.+)$/i);
    if (ancien) {
      const lieu = lieuLu(ancien[1].toUpperCase());
      if (lieu) candidats.push({ valeur: lieu, poids: 1 });
    }
  });
  return candidats;
}

function nationalitesDe(liste) {
  const candidats = [];
  for (const ligne of liste) {
    const m = ligne.texte.match(/\b[A-Z]?VOIRIEN(NE)?\b/);
    if (m) candidats.push({ valeur: m[1] ? 'IVOIRIENNE' : 'IVOIRIEN' });
  }
  return candidats;
}

function professionsDe(liste) {
  const candidats = [];
  liste.forEach((ligne, i) => {
    if (!/^PROFESSION/.test(ligne.texte)) return;
    const lu = valeurApres(liste, i, /^PROFESSION/, nomLu, 2);
    if (lu) candidats.push({ valeur: lu.valeur });
  });
  return candidats;
}

// ---------------------------------------------------------------------------------------------------------------
// Bande MRZ (norme OACI 9303) : carte TD1 (3 lignes de 30 caractères), passeport TD3 (2 lignes de 44)
// ---------------------------------------------------------------------------------------------------------------
const valeurMrz = (c) => (c === '<' ? 0 : /\d/.test(c) ? Number(c) : c.charCodeAt(0) - 55);
export const cleMrz = (texte) => [...texte].reduce((total, c, i) => total + valeurMrz(c) * [7, 3, 1][i % 3], 0) % 10;
const controle = (texte, cle) => /^\d$/.test(cle) && cleMrz(texte) === Number(cle);

function dateMrz(aammjj, naissance) {
  if (!/^\d{6}$/.test(aammjj)) return null;
  const aa = Number(aammjj.slice(0, 2));
  const siecle = naissance ? (aa > Number(aujourdHui().slice(2, 4)) ? 1900 : 2000) : 2000;
  return dateIso(aammjj.slice(4, 6), aammjj.slice(2, 4), siecle + aa);
}

const nomsMrz = (zone) => {
  const [nom, prenoms = ''] = zone.replace(/<+$/, '').split('<<');
  const propre = (s) => s.replace(/</g, ' ').replace(/\s+/g, ' ').trim();
  return { nom: propre(nom || ''), prenoms: propre(prenoms) };
};

/** Lignes de MRZ d'une lecture : majuscules, chiffres et chevrons seulement (« « » et espaces lus pour « < »). */
function lignesMrz(liste) {
  return liste
    .map((l) => majuscules(l.brut).replace(/[«‹]/g, '<').replace(/\s+/g, ''))
    .filter((l) => /^[A-Z0-9<]{28,46}$/.test(l) && l.includes('<'));
}

/** Champs sûrs d'une MRZ : seuls ceux dont le chiffre de contrôle est juste ; noms quand le reste de la bande est juste. */
export function lireMrz(liste) {
  const mrz = lignesMrz(liste);
  const champs = {};
  for (let i = 0; i < mrz.length; i += 1) {
    const [l1, l2, l3] = [mrz[i], mrz[i + 1], mrz[i + 2]];
    // Carte (TD1)
    if (l1?.length === 30 && l2?.length === 30 && l3?.length === 30 && /^[AIC][A-Z<]/.test(l1)) {
      let numero = l1.slice(5, 14);
      let numeroSur = controle(numero, l1[14]);
      if (l1[14] === '<') {
        // Numéro long : la suite et son chiffre de contrôle dans la zone facultative
        const suite = l1.slice(15).split('<')[0];
        numero = `${numero}${suite.slice(0, -1)}`;
        numeroSur = suite.length > 1 && controle(numero, suite.slice(-1));
      }
      if (numeroSur) champs.numero = numero.replace(/</g, '');
      if (controle(l2.slice(0, 6), l2[6])) champs.dateNaissance = dateMrz(l2.slice(0, 6), true);
      if (/^[MF]$/.test(l2[7])) champs.sexe = l2[7];
      if (controle(l2.slice(8, 14), l2[14])) champs.dateExpiration = dateMrz(l2.slice(8, 14), false);
      if (numeroSur && champs.dateNaissance) Object.assign(champs, nomsMrz(l3));
      champs.nationaliteCode = l2.slice(15, 18).replace(/</g, '');
      return champs;
    }
    // Passeport (TD3)
    if (l1?.length === 44 && l2?.length === 44 && /^P[A-Z<]/.test(l1)) {
      if (controle(l2.slice(0, 9), l2[9])) champs.numero = l2.slice(0, 9).replace(/</g, '');
      if (controle(l2.slice(13, 19), l2[19])) champs.dateNaissance = dateMrz(l2.slice(13, 19), true);
      if (/^[MF]$/.test(l2[20])) champs.sexe = l2[20];
      if (controle(l2.slice(21, 27), l2[27])) champs.dateExpiration = dateMrz(l2.slice(21, 27), false);
      if (champs.numero && champs.dateNaissance) Object.assign(champs, nomsMrz(l1.slice(5)));
      champs.nationaliteCode = l2.slice(10, 13).replace(/</g, '');
      return champs;
    }
  }
  return null;
}

// ---------------------------------------------------------------------------------------------------------------
// Carte
// ---------------------------------------------------------------------------------------------------------------
/**
 * Carte d'identité : textes des passes de lecture (recto ou verso). Rend { champs, infos } : champs proposés à la fiche client
 * (numero, nom, prenoms, dateNaissance, lieuNaissance, sexe, profession), infos gardées pour mémoire (nationalite,
 * dateExpiration, dateDelivrance, source).
 */
export function lireCarteIdentite(textes) {
  const { listes, tout, accord } = preparer(textes);
  const champs = {};
  const infos = {};
  const jour = aujourdHui();

  // Valeur retenue : lue de la même façon dans deux lectures (une seule pour le texte d'un PDF)
  const sure = (fn) => voterAccord(tout(fn), accord);

  const numero = sure(numerosDe);
  if (numero) champs.numero = numero;
  const prenoms = sure((l) => prenomsEtNomDe(l).prenoms);
  if (prenoms) champs.prenoms = prenoms;
  const nom = sure((l) => prenomsEtNomDe(l).noms);
  if (nom && nom !== prenoms) champs.nom = nom;
  const naissance = sure(naissancesDe);
  if (naissance && naissance < jour) champs.dateNaissance = naissance;
  const lieu = sure(lieuxDe);
  if (lieu) champs.lieuNaissance = lieu;
  const sexe = sure(sexesDe);
  if (sexe) champs.sexe = sexe;
  const profession = sure(professionsDe);
  if (profession) champs.profession = profession;

  const expiration = sure((l) => dateApres(l, ETIQUETTE_EXPIRATION));
  if (expiration) infos.dateExpiration = expiration;
  const delivrance = sure((l) => dateApres(l, ETIQUETTE_DELIVRANCE));
  if (delivrance && delivrance <= jour) infos.dateDelivrance = delivrance;
  const nationalite = voter(tout(nationalitesDe));
  if (nationalite) infos.nationalite = nationalite;

  // Bande MRZ : contrôlée par ses chiffres, elle l'emporte sur les libellés
  for (const { liste } of listes) {
    const mrz = lireMrz(liste);
    if (!mrz || !['numero', 'dateNaissance', 'dateExpiration'].some((cle) => mrz[cle])) continue;
    for (const cle of ['numero', 'nom', 'prenoms', 'dateNaissance', 'sexe']) if (mrz[cle]) champs[cle] = mrz[cle];
    if (mrz.dateExpiration) infos.dateExpiration = mrz.dateExpiration;
    if (mrz.nationaliteCode === 'CIV' && !infos.nationalite) infos.nationalite = 'IVOIRIENNE';
    infos.source = 'MRZ';
    break;
  }
  return { champs, infos };
}

/** Champs lus à garder avec la carte (production/documents_client.py : textes courts, clés connues). */
export function donneesCarte(lecture) {
  const sortie = {};
  for (const [cle, valeur] of Object.entries({ ...(lecture?.infos || {}), ...(lecture?.champs || {}) })) {
    if (valeur !== null && valeur !== undefined && valeur !== '') sortie[cle] = String(valeur);
  }
  return sortie;
}

/** Carte dont la date d'expiration est passée à la date donnée (aujourd'hui par défaut). */
export const carteExpiree = (dateExpiration, reference = aujourdHui()) => /^\d{4}-\d{2}-\d{2}$/.test(dateExpiration || '')
  && dateExpiration < reference;

