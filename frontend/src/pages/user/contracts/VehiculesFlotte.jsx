import React, { useEffect, useState } from 'react';
import { Car } from 'lucide-react';
import { contractApi } from '../../../api/endpoints';

/* =========================================================================
   Fiche contrat d'une flotte Automobile : véhicules assurés par la police sur la période du contrat (contrat de base et
   avenants émis : incorporations comprises, retirés écartés), comme les Conditions Particulières
   (production/views.vehicules_assures_flotte). Demande du 2026-12-03 : « suite à une incorporation la liste des
   véhicules de la flotte est mise à jour avec le nouveau véhicule ». Une incorporation encore en devis n'est pas assurée :
   elle est rappelée sous le tableau.
   ========================================================================= */
const dateFr = (iso) => (iso ? String(iso).slice(0, 10).split('-').reverse().join('/') : '-');
// Libellés sans leurs précisions entre parenthèses (« Véhicule Particulier (Voiture, …) » -> « Véhicule Particulier »)
const sansParentheses = (texte) => String(texte || '').replace(/\s*\(.*$/, '').trim();

const mouvement = (m) => {
  if (!m) return '';
  if (m.Avenant === 'INC') return `Incorporé le ${dateFr(m.DateEffet)}`;
  return `${m.Libelle || m.Avenant} du ${dateFr(m.DateEffet)}`;
};

export default function VehiculesFlotte({ idContrat }) {
  const [donnees, setDonnees] = useState(null);

  useEffect(() => {
    let actif = true;
    setDonnees(null);
    contractApi.vehiculesFlotte(idContrat)
      .then((d) => { if (actif) setDonnees(d); })
      .catch(() => { if (actif) setDonnees(null); });
    return () => { actif = false; };
  }, [idContrat]);

  if (!donnees) return null;
  const vehicules = donnees.Vehicules || [];
  const enCours = donnees.IncorporationsEnCours || [];
  const incorpores = vehicules.filter((v) => v.incorpore).length;

  return (
    <div className="glass-panel historique-police">
      <div className="historique-police-entete">
        <h3 className="title-md">
          <Car size={18} color="#3b82f6" />
          Véhicules de la flotte ({vehicules.length})
        </h3>
        {incorpores > 0 && (
          <span className="historique-etat">dont {incorpores} incorporé{incorpores > 1 ? 's' : ''}</span>
        )}
      </div>
      {vehicules.length === 0 ? (
        <p className="historique-police-vide">Aucun véhicule assuré sur cette police.</p>
      ) : (
        <div className="table-wrapper">
          <table className="data-table historique-police-table">
            <thead>
              <tr>
                <th>N°</th>
                <th>Immatriculation</th>
                <th>Marque et modèle</th>
                <th>Genre</th>
                <th>Catégorie</th>
                <th>Offre</th>
                <th className="droite">Puissance</th>
                <th className="droite">Valeur vénale</th>
                <th>Mouvement</th>
              </tr>
            </thead>
            <tbody>
              {vehicules.map((v) => (
                <tr key={v.id} className={v.incorpore ? 'courant' : ''}>
                  <td className="mono">{v.rang}</td>
                  <td className="mono">{v.immatriculation || '-'}</td>
                  <td>{[v.marque, v.modele].filter(Boolean).join(' ') || '-'}</td>
                  <td>{sansParentheses(v.type_vehicule) || '-'}</td>
                  <td className="mono">{v.code_categorie || '-'}</td>
                  <td>{sansParentheses(v.offre) || '-'}</td>
                  <td className="droite mono">{v.puissance ? `${v.puissance} CV` : '-'}</td>
                  <td className="droite mono">{Number(v.valeur_venale || 0).toLocaleString('fr-FR')} F</td>
                  <td>{mouvement(v.mouvement)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {enCours.map((d) => (
        <p key={d.IdDevis} className="historique-etat" style={{ margin: '0.75rem 0 0' }}>
          Incorporation en attente de confirmation : devis {d.NumeroDevis} du {dateFr(d.DateEffet)} ({d.Vehicules.join(', ')}).
        </p>
      ))}
    </div>
  );
}
