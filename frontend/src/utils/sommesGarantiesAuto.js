// Automobile : sommes garanties de la Sécurité routière (décès, IPT, frais de traitement de la formule choisie) et franchises.

// Sécurité routière, puis sa forme au tarif d'AMSA, de SUNU et des catégories 3 et 4 (personnes transportées)
export const SECURITE_ROUTIERE = [169, 163];

export const estSecuriteRoutiere = (g) => SECURITE_ROUTIERE.includes(Number(g?.id_garantie));

// Aucune formule choisie (« NON SPECIFIEE » : formule 0 des véhicules enregistrés sans formule)
export const sansFormuleSecurite = (code) => ['', 'AUCUNE', 'NON SPECIFIEE'].includes(String(code || '').trim().toUpperCase());

const nombre = (v) => Math.round(Number(v) || 0);

export const aDesSommes = (g) => [g?.capitalDeces, g?.capitalIpp, g?.capitalFt].some((c) => nombre(c) > 0);

// « Décès 1 000 000 / IPT 1 000 000 / FT 100 000 » ; vide pour une garantie sans ces sommes
export const texteSommesGarantie = (g) => (aDesSommes(g)
  ? `Décès ${nombre(g.capitalDeces).toLocaleString('fr-FR')} / IPT ${nombre(g.capitalIpp).toLocaleString('fr-FR')} / FT ${nombre(g.capitalFt).toLocaleString('fr-FR')}`
  : '');

// Franchise d'un texte (« Franchise: 10%, minimum: 250 000, maximum: 500 000 », « 30 000 F », « Néant »), comme
// decomposer_franchise de production/sommes_garanties.py
export const decomposerFranchise = (texte) => {
  const montant = (trouve) => Number(String(trouve?.[1] || '').replace(/\D/g, '')) || 0;
  const taux = /(\d+(?:[.,]\d+)?)\s*%/.exec(String(texte || ''));
  let reste = String(texte || '').replace(taux?.[0] || '', ' ');
  const maximum = /max[a-z]*\s*:?\s*(\d[\d\s]*)/i.exec(reste);
  reste = reste.replace(maximum?.[0] || '', ' ');
  return {
    taux: taux ? Number(taux[1].replace(',', '.')) : 0,
    minimum: montant(/(\d[\d\s]*)/.exec(reste)),
    maximum: montant(maximum),
  };
};

// Texte de fn_franchise_texte ; vide sans franchise
export const texteFranchise = ({ taux = 0, minimum = 0, maximum = 0 }) => {
  if (!(taux > 0 || minimum > 0 || maximum > 0)) return '';
  const f = (m) => nombre(m).toLocaleString('fr-FR');
  const parties = [
    taux > 0 ? `${String(taux).replace('.', ',')}%` : '',
    minimum > 0 ? (taux > 0 || maximum > 0 ? `minimum: ${f(minimum)}` : `${f(minimum)} F`) : '',
    maximum > 0 ? `maximum: ${f(maximum)}` : '',
  ].filter(Boolean);
  return taux > 0 || maximum > 0 ? `Franchise: ${parties.join(', ')}` : parties[0];
};

// Garanties d'un devis rouvert ou à primes imposées, non recalculées d'office, quand la formule change : seule la Sécurité routière
// suit. ligne : celle de la nouvelle formule, null sans formule ou sans tarif. imposees : une prime déjà saisie est gardée.
export const suivreFormuleSecurite = (garanties, ligne, imposees = false) => {
  const sommes = { capitalDeces: ligne?.capitalDeces || 0, capitalIpp: ligne?.capitalIpp || 0, capitalFt: ligne?.capitalFt || 0 };
  const suivies = garanties
    .filter((g) => !g.ajoutFormule || (ligne && Number(ligne.id_garantie) === Number(g.id_garantie)))
    .map((g) => {
      if (!estSecuriteRoutiere(g)) return g;
      if (!ligne || Number(ligne.id_garantie) !== Number(g.id_garantie)) return { ...g, capitalDeces: 0, capitalIpp: 0, capitalFt: 0 };
      if (imposees && Number(g.primeNette) > 0) return { ...g, ...sommes, acquise: true };
      const { primeAnnuelle, primeNette, taxe, primeNetteOrigine } = ligne;
      return { ...g, ...sommes, primeAnnuelle, primeNette, taxe, primeNetteOrigine, acquise: true };
    });
  return ligne && !suivies.some((g) => Number(g.id_garantie) === Number(ligne.id_garantie)) ? [...suivies, ligne] : suivies;
};
