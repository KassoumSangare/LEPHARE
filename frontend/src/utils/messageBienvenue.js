const FORMULE_BIENVENUE = "bienvenue sur le logiciel métier d'OREOLE ASSURANCES ! Nous vous souhaitons une excellente journée de travail.";

export const messageBienvenue = (utilisateur) => {
  const nom = String(utilisateur?.first_name || '').trim() || String(utilisateur?.name || '').trim();
  const email = String(utilisateur?.email || '').trim();
  const nomPersonnalise = nom && nom.toLowerCase() !== email.toLowerCase() ? nom : '';

  return `${nomPersonnalise ? `Bonjour ${nomPersonnalise}` : 'Bonjour'}, ${FORMULE_BIENVENUE}`;
};
