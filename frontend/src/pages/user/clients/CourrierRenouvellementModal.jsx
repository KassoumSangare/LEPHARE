import React, { useEffect, useState } from 'react';
import { Loader2, Printer } from 'lucide-react';
import { Modal } from '../../../components/common/Modal';
import { courrierRenouvellementApi } from '../../../api/endpoints';
import { messageErreurApi } from '../../../utils/financeUtils';
import { ouvrirApercuImpression } from '../../../utils/apercuImpression';
import { avisEcheanceHtml, champsCourrier, courrierHtml } from '../../../utils/courrierRenouvellement';

/* =========================================================================
   COURRIER DE RENOUVELLEMENT DES BRANCHES HORMIS LA SANTÉ (modèle OREOLE « COURRIER DE RENOUVELLEMENT 2027_oreole_plus_divers »,
   reçu le 2026-12-01) : contrats EN COURS du client renouvelés à une même date, sans les devis ni la Santé (règles du
   2026-12-01 ; Oreole Santé et MINENE ont leur courrier) ; courrier puis avis d'échéance en annexe.
   Données : production/courrier_renouvellement.py ; textes : Administration > Courriers de renouvellement.
   ========================================================================= */

const montant = (v) => `${Math.round(Number(v) || 0).toLocaleString('fr-FR')} F`;
const dateFr = (v) => (v ? String(v).slice(0, 10).split('-').reverse().join('/') : '-');

/**
 * Ouverte depuis la fiche client (idClient), ou depuis les documents d'un contrat ou d'un devis (requete : { contrat } ou
 * { devis }, client retrouvé par le serveur) ; dateRenouvellement : échéance proposée d'emblée si elle figure dans la liste.
 */
export const CourrierRenouvellementModal = ({ isOpen, onClose, idClient, requete = null, dateRenouvellement = '', nomClient: nomFourni }) => {
  const [donnees, setDonnees] = useState(null);
  const [erreur, setErreur] = useState('');
  const [date, setDate] = useState('');
  const [exclus, setExclus] = useState(new Set());

  useEffect(() => {
    if (!isOpen) return undefined;
    let actif = true;
    setDonnees(null);
    setErreur('');
    courrierRenouvellementApi.lire({ ...(requete || { client: idClient }), modele: 'divers' })
      .then((d) => {
        if (!actif) return;
        setDonnees(d);
        // Échéance proposée : celle du contrat ou du devis ouvert, sinon la plus proche
        const echeances = d.Echeances || [];
        setDate((echeances.find((e) => e.Renouvellement === dateRenouvellement) || echeances[0])?.Renouvellement || '');
        setExclus(new Set());
      })
      .catch((err) => { if (actif) setErreur(messageErreurApi(err)); });
    return () => { actif = false; };
  }, [isOpen, idClient, requete?.contrat, requete?.devis, dateRenouvellement]); // eslint-disable-line react-hooks/exhaustive-deps

  const nomClient = nomFourni || donnees?.Souscripteur?.Nom || '';

  const echeances = donnees?.Echeances || [];
  const echeance = echeances.find((e) => e.Renouvellement === date);
  const contrats = echeance?.Contrats || [];
  const retenus = contrats.filter((c) => !exclus.has(c.IdContrat));
  const basculer = (id) => setExclus((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const choisir = (jour) => { setDate(jour); setExclus(new Set()); };

  const imprimer = () => {
    const fenetre = ouvrirApercuImpression();
    const souscripteur = donnees.Souscripteur;
    const textes = donnees.Textes || {};
    const champs = champsCourrier({ dateEffet: date, souscripteur });
    // « P/C » : assuré(s) des contrats retenus
    const assures = [...new Set(retenus.map((c) => String(c.Assure || '').trim()).filter(Boolean))];
    const pourCompte = assures.length > 3 ? `${assures.length} assurés` : assures.join(', ');
    const html = courrierHtml({
      titre: `Courrier de renouvellement ${champs.annee} ${souscripteur?.Nom || nomClient || ''}`.trim(),
      textes, champs, souscripteur, nomRepli: nomClient, pourCompte,
      annexes: avisEcheanceHtml({ contrats: retenus, textes, champs, souscripteur, nomRepli: nomClient }),
    });
    fenetre.document.open();
    fenetre.document.write(html);
    fenetre.document.close();
  };

  return (
    <Modal isOpen={isOpen} onClose={onClose} size="large" title="Courrier de renouvellement" subtitle={nomClient}>
      {!donnees && !erreur && (
        <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', color: 'var(--text-muted)' }}>
          <Loader2 size={16} className="spin" /> Chargement des contrats…
        </div>
      )}
      {erreur && <p style={{ color: '#f87171' }}>{erreur}</p>}
      {donnees && !echeances.length && (
        <p style={{ color: 'var(--text-muted)' }}>Aucun contrat en cours de ce client n'arrive à échéance prochainement.</p>
      )}
      {donnees && echeances.length > 0 && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
          <div role="radiogroup" aria-label="Date de renouvellement" style={{ display: 'flex', flexWrap: 'wrap', gap: '0.4rem' }}>
            {echeances.map((e) => (
              <button key={e.Renouvellement} type="button" role="radio" aria-checked={e.Renouvellement === date}
                className={`btn ${e.Renouvellement === date ? 'btn-primary' : 'btn-secondary'}`} onClick={() => choisir(e.Renouvellement)}>
                Renouvellement au {dateFr(e.Renouvellement)} · {e.Contrats.length} contrat{e.Contrats.length > 1 ? 's' : ''}
              </button>
            ))}
          </div>

          <div className="table-wrapper">
            <table className="data-table">
              <thead>
                <tr>
                  <th aria-label="Retenu" />
                  <th>N° police</th>
                  <th>Branche</th>
                  <th>Compagnie</th>
                  <th>Assuré</th>
                  <th>Période en cours</th>
                  <th style={{ textAlign: 'right' }}>Prime TTC</th>
                </tr>
              </thead>
              <tbody>
                {contrats.map((c) => (
                  <tr key={c.IdContrat} style={{ opacity: exclus.has(c.IdContrat) ? 0.5 : 1 }}>
                    <td>
                      <input type="checkbox" checked={!exclus.has(c.IdContrat)} onChange={() => basculer(c.IdContrat)}
                        aria-label={`Retenir la police ${c.NumeroPolice}`} />
                    </td>
                    <td><strong style={{ fontFamily: 'var(--font-mono)' }}>{c.NumeroPolice}</strong></td>
                    <td>{c.Branche || '-'}</td>
                    <td>{c.Compagnie || '-'}</td>
                    <td>{c.Assure || '-'}</td>
                    <td style={{ whiteSpace: 'nowrap' }}>{dateFr(c.DateEffet)} au {dateFr(c.DateExpiration)}</td>
                    <td style={{ textAlign: 'right', whiteSpace: 'nowrap', fontFamily: 'var(--font-mono)' }}>{montant(c.PrimeTtc)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '0.5rem' }}>
            <button type="button" className="btn btn-secondary" onClick={onClose}>Fermer</button>
            <button type="button" className="btn btn-primary" onClick={imprimer} disabled={!retenus.length}
              style={{ display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
              <Printer size={15} /> Imprimer le courrier et l'avis d'échéance
            </button>
          </div>
        </div>
      )}
    </Modal>
  );
};

export default CourrierRenouvellementModal;
