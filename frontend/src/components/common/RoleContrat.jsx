import { Building2, Users } from 'lucide-react';

/* Rôle d'un bloc dans la saisie d'un devis (demande du 2026-12-22 : « dans les contrats de groupe lors de la saisie d'un devis la
   différence entre le souscripteur et l'assuré doit être claire ») : étiquette à côté du titre du bloc, même texte et même couleur dans
   toutes les branches. Le souscripteur signe le contrat et paie la prime ; les assurés sont les personnes couvertes. */
const ROLES = {
  souscripteur: { libelle: 'Signe le contrat et paie la prime', classe: 'badge-blue', Icone: Building2 },
  assures: { libelle: 'Personnes couvertes', classe: 'badge-emerald', Icone: Users },
};

const RoleContrat = ({ role }) => {
  const { libelle, classe, Icone } = ROLES[role];
  return (
    <span className={`badge ${classe} role-contrat`}>
      <Icone size={12} aria-hidden="true" /> {libelle}
    </span>
  );
};

export default RoleContrat;
