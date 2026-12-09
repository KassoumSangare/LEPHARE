import React, { useEffect, useState } from 'react';
import { useLocation, useSearchParams } from 'react-router-dom';
import { FilePen } from 'lucide-react';
import { correctionsApi } from '../../api/endpoints';

// Écran de devis d'une branche ouvert sur le devis d'un contrat émis, rouvert en modification par une correction (Administration >
// Corrections > Corriger un contrat, onglet « Écran de saisie ») : sa confirmation corrige le contrat d'origine, qui garde sa police
// et sa quittance (production/correction_fichier.py)
const BandeauCorrectionContrat = () => {
  const location = useLocation();
  const [params] = useSearchParams();
  const idDevis = location.pathname.startsWith('/user/quotes/') ? Number(params.get('edit')) || 0 : 0;
  const [correction, setCorrection] = useState(null);

  useEffect(() => {
    setCorrection(null);
    if (!idDevis) return undefined;
    let actif = true;
    correctionsApi.correctionDuDevis(idDevis)
      .then((r) => { if (actif) setCorrection(r?.Correction || null); })
      .catch(() => {});
    return () => { actif = false; };
  }, [idDevis]);

  if (!correction) return null;
  return (
    <div role="status" style={{
      display: 'flex', gap: '0.6rem', alignItems: 'center', margin: '0.75rem 1.5rem 0', padding: '0.7rem 1rem', borderRadius: 8,
      border: '1px solid rgba(37, 99, 235, 0.4)', background: 'rgba(37, 99, 235, 0.07)', fontSize: '0.86rem', color: 'var(--text-secondary)',
    }}>
      <FilePen size={17} color="#2563eb" style={{ flexShrink: 0 }} />
      <span>
        <strong style={{ color: 'var(--text-primary)' }}>Correction du contrat {correction.NumeroPolice}</strong> : modifiez le devis,
        enregistrez puis confirmez-le. La police et la quittance {correction.NumeroQuittance} sont gardées.
      </span>
    </div>
  );
};

export default BandeauCorrectionContrat;
