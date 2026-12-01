import React from 'react';
import { useSearchParams } from 'react-router-dom';
import { HeartPulse, Layers, Mail, Stethoscope } from 'lucide-react';
import { EnTeteParametrage } from '../../../components/admin/EnTeteParametrage';
import { ReglagesCourriers } from '../../../components/admin/ReglagesCourriers';

/* =========================================================================
   Administration > Courriers de renouvellement (demande du 2026-12-01) : les trois courriers au modèle OREOLE, un onglet par
   courrier. Textes, objet, pièces jointes, signataire, mois de dépenses et, pour les autres branches, avis d'échéance.
   ========================================================================= */
const ONGLETS = [
  { id: 'oreole', libelle: 'Oreole Santé', icone: HeartPulse },
  { id: 'minene', libelle: 'MINENE', icone: Stethoscope },
  { id: 'divers', libelle: 'Autres branches', icone: Layers },
];

export const ParametrageCourriersPage = () => {
  const [params, setParams] = useSearchParams();
  const onglet = ONGLETS.some((o) => o.id === params.get('onglet')) ? params.get('onglet') : 'oreole';
  return (
    <div style={{ padding: '1.5rem' }}>
      <EnTeteParametrage
        icone={Mail}
        titre="Courriers de renouvellement"
        description="Textes des courriers envoyés aux clients avant le renouvellement de leurs contrats : Oreole Santé, MINENE et toutes les branches hormis la Santé."
        usage="Chaque modification s'applique aux prochains courriers imprimés et reste au journal d'audit. « Aperçu » imprime le courrier avec un client fictif."
      />
      <div role="tablist" style={{ display: 'flex', gap: '0.4rem', marginBottom: '1rem', flexWrap: 'wrap' }}>
        {ONGLETS.map(({ id, libelle, icone: Icone }) => (
          <button key={id} type="button" role="tab" aria-selected={onglet === id} onClick={() => setParams({ onglet: id })}
            className={`btn ${onglet === id ? 'btn-primary' : 'btn-secondary'}`} style={{ display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
            <Icone size={15} /> {libelle}
          </button>
        ))}
      </div>
      <ReglagesCourriers key={onglet} modeles={[onglet]} />
    </div>
  );
};

export default ParametrageCourriersPage;
