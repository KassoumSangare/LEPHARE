/**
 * Rubrique « Assuré » des documents d'un contrat de groupe (demande du 2026-12-22 : « la distinction doit se faire sur les
 * documents si les champs du souscripteur et de l'assuré est prévu »). Le souscripteur signe et paie ; les assurés sont
 * les personnes couvertes : adhérents et ayants droit en Santé, personnes de la liste en IA et en Vie
 * (production/assures_documents.py, champ Assures de la quittance et des Conditions Particulières).
 *
 * Renvoie null quand le document garde l'assuré de l'en-tête (assuré unique qui est le souscripteur, autre branche),
 * sinon { nom, detail, groupe } : le nom de l'assuré unique, ou l'effectif du groupe et le renvoi à la liste.
 */
export const LISTE_ASSURES = 'Selon la liste des assurés';

const pluriel = (n, mot) => `${n} ${mot}${n > 1 ? 's' : ''}`;

export const assuresDocument = (a) => {
  const nombre = Number(a?.Nombre) || 0;
  if (!nombre) return null;
  const sante = a.Branche === 'SANTE';
  const personnes = Math.max(Number(a.Personnes) || 0, nombre);
  if (nombre === 1) {
    if (a.MemePersonne || !String(a.Principal || '').trim()) return null;
    const ayants = sante ? personnes - 1 : 0;
    return { nom: String(a.Principal).trim(), detail: ayants > 0 ? `et ${pluriel(ayants, 'ayant')} droit` : '', groupe: false };
  }
  return {
    nom: sante ? `${pluriel(nombre, 'adhérent')}, ${pluriel(personnes, 'personne')}` : pluriel(nombre, 'assuré'),
    detail: LISTE_ASSURES,
    groupe: true,
  };
};

// Nom comparable : majuscules sans accents, mots dans l'ordre alphabétique (nom et prénoms parfois inversés)
const cleNom = (v) => String(v || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toUpperCase()
  .split(/\s+/).filter(Boolean).sort().join(' ');

/** Assurés d'un état par famille (MINENE, Oreole Santé) : { nom de l'adhérent, personnes } de chaque famille. */
export const assuresFamilles = (familles, nomSouscripteur) => {
  const liste = (familles || []).filter((f) => String(f.nom || '').trim());
  if (!liste.length) return null;
  return assuresDocument({
    Branche: 'SANTE',
    Nombre: liste.length,
    Personnes: liste.reduce((s, f) => s + (Number(f.personnes) || 1), 0),
    Principal: liste.length === 1 ? liste[0].nom : null,
    MemePersonne: liste.length === 1 && cleNom(liste[0].nom) === cleNom(nomSouscripteur),
  });
};
