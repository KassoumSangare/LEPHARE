import React, { useCallback, useEffect, useState } from 'react';
import { ExternalLink, Loader2, PlugZap } from 'lucide-react';
import { nsiaApi } from '../../../../api/endpoints';
import { StatusBadge } from '../../../../components/common/StatusBadge';
import { formatDateTime } from '../../../../utils/dateUtils';
import { libelleDestination } from './CotationVoyageNsia';

/* =========================================================================
   Cotation NSIA d'un devis Auto (mono ou flotte) ou Voyage (nsia/auto.py, nsia/voyage.py) sur les fiches du devis et du
   contrat : devis NSIA, offre ou produit, prix NSIA et écart avec le barème OREOLE de la même saisie, police NSIA émise
   (nsia/emission.py). Sur la fiche du contrat, une police restée à émettre (NSIA injoignable ou émission fermée à la
   confirmation) s'émet ici. Rien si le devis n'a pas été coté par NSIA.
   ========================================================================= */

const fcfa = (montant) => `${Math.round(Number(montant) || 0).toLocaleString('fr-FR')} FCFA`;
const ecartFcfa = (valeur) => `${valeur > 0 ? '+ ' : valeur < 0 ? '− ' : ''}${fcfa(Math.abs(valeur))}`;

const Valeur = ({ libelle, couleur, children }) => (
  <div>
    <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.03em' }}>{libelle}</div>
    <div style={{ fontWeight: 700, color: couleur || 'var(--text-primary)', marginTop: 2, fontFamily: 'var(--font-mono)' }}>{children}</div>
  </div>
);

// a_verifier, envoi : demande d'émission restée sans réponse sûre, NSIA a pu émettre la police (jamais renvoyée sans
// vérification) ; a_completer : police Voyage émise, numéro ou certificat à relire ; a_signaler : doublons chez NSIA
const ETATS_EMISSION = {
  en_attente: { libelle: 'À émettre', couleur: 'amber' },
  fermee: { libelle: 'Non émise', couleur: 'gray' },
  envoi: { libelle: 'À vérifier', couleur: 'red' },
  a_verifier: { libelle: 'À vérifier', couleur: 'red' },
  a_completer: { libelle: 'À relire', couleur: 'amber' },
  a_signaler: { libelle: 'Doublon chez NSIA', couleur: 'red' },
};
const ETATS_POLICE_EMISE = ['a_completer', 'a_signaler'];

export const BlocCotationNsia = ({ iddevis, contrat = false }) => {
  const [cotation, setCotation] = useState(null);
  const [emission, setEmission] = useState(null);
  const [enCours, setEnCours] = useState(false);
  const [message, setMessage] = useState('');
  // Fiche du devis Auto : données d'émission NSIA, complétées avant la confirmation plutôt qu'à son arrêt
  const [preparation, setPreparation] = useState(null);
  const [rechargement, setRechargement] = useState(0);

  const charger = useCallback(() => {
    if (!Number(iddevis)) return () => {};
    let vivant = true;
    nsiaApi.cotationDuDevis(Number(iddevis))
      .then((r) => { if (vivant) setCotation(r?.cotation || null); })
      .catch(() => {});
    return () => { vivant = false; };
  }, [iddevis]);

  useEffect(() => {
    setCotation(null);
    setEmission(null);
    setPreparation(null);
    setMessage('');
    return charger();
  }, [charger]);

  const voyage = cotation?.produit === 'VOYAGE';
  const emis = cotation?.emission || null;
  const police = emis?.police || emis?.policy_number || '';
  const emise = Boolean(police || emis?.emise);
  const etatEmission = emis?.etat && (!emise || ETATS_POLICE_EMISE.includes(emis.etat)) ? ETATS_EMISSION[emis.etat] : null;
  const incertaine = !emise && ['envoi', 'a_verifier'].includes(emis?.etat);
  const libelleAction = emis?.etat === 'a_completer' ? 'Relire chez NSIA'
    : incertaine && voyage ? 'Rechercher chez NSIA' : 'Émettre chez NSIA';

  // Fiche du contrat, police à émettre : la passerelle dit si l'émission est ouverte
  useEffect(() => {
    if (!contrat || !cotation || !etatEmission) return undefined;
    let vivant = true;
    nsiaApi.etatEmission(Number(iddevis)).then((r) => { if (vivant) setEmission(r); }).catch(() => {});
    return () => { vivant = false; };
  }, [contrat, cotation, emise, etatEmission, iddevis]);

  useEffect(() => {
    if (contrat || !cotation || voyage || emise) { setPreparation(null); return undefined; }
    let vivant = true;
    nsiaApi.etatEmission(Number(iddevis)).then((r) => { if (vivant) setPreparation(r); }).catch(() => {});
    return () => { vivant = false; };
  }, [contrat, cotation, voyage, emise, iddevis, rechargement]);
  const manquesEmission = preparation?.ouverte ? (preparation.manques || []) : [];
  const saisissable = Array.isArray(preparation?.client);
  const preteAEmettre = Boolean(preparation?.ouverte) && saisissable && !manquesEmission.length;

  const completer = async () => {
    const { completerEmissionNsia } = await import('./EmissionNsia');
    await completerEmissionNsia(Number(iddevis), null, { libelleValider: 'Enregistrer' });
    setRechargement((n) => n + 1);
  };

  // Données exigées par NSIA manquantes : fenêtre de saisie, puis nouvel essai (trois au plus). Police Auto à vérifier :
  // renvoyée seulement si l'utilisateur confirme l'avoir vérifiée auprès de NSIA (NSIA ne dédoublonne pas)
  const emettre = async () => {
    setEnCours(true);
    setMessage('');
    let verifiee = false;
    try {
      for (let essai = 0; essai < 3; essai += 1) {
        try {
          await nsiaApi.emettre(Number(iddevis), verifiee);
          charger();
          return;
        } catch (e) {
          const corps = e?.response?.data || {};
          if (corps.code === 'donnees' && !voyage) {
            const { completerEmissionNsia } = await import('./EmissionNsia');
            if (await completerEmissionNsia(Number(iddevis), corps)) continue;
          }
          if (corps.code === 'a_verifier' && !verifiee) {
            const { confirmer } = await import('../../../../utils/dialogue');
            verifiee = await confirmer({
              titre: 'Police NSIA à vérifier',
              message: corps.error,
              consequences: 'Si NSIA a déjà émis la police, un nouvel envoi en créera une seconde.',
              confirmer: 'Police absente chez NSIA : émettre',
              annuler: 'Annuler',
              ton: 'attention',
            });
            if (verifiee) continue;
            charger();
            return;
          }
          setMessage(corps.error || 'Police NSIA non émise.');
          charger();
          return;
        }
      }
    } finally {
      setEnCours(false);
    }
  };

  if (!cotation) return null;
  const ecart = cotation.ecart;
  const risques = cotation.risques || [];
  return (
    <div className="glass-panel" style={{ padding: '1.25rem' }}>
      <div style={{ fontSize: '0.8rem', fontWeight: 700, color: 'var(--text-secondary)', marginBottom: '0.75rem', textTransform: 'uppercase', display: 'flex', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap' }}>
        <PlugZap size={15} color="#2563eb" />
        Cotation NSIA
        {cotation.environnement === 'recette' && <StatusBadge label="Recette" color="amber" />}
        {etatEmission && <StatusBadge label={etatEmission.libelle} color={etatEmission.couleur} />}
        {preteAEmettre && <StatusBadge label="Prête à émettre" color="green" />}
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(170px, 1fr))', gap: '0.75rem 1.25rem', fontSize: '0.88rem' }}>
        {police && <Valeur libelle="Police NSIA" couleur="#2563eb">{police}</Valeur>}
        <Valeur libelle="Devis NSIA">{(voyage && cotation.reference) || cotation.police}</Valeur>
        <Valeur libelle={voyage ? 'Produit NSIA' : 'Offre NSIA'}>{cotation.libelle_offre || cotation.offre || '-'}</Valeur>
        {voyage && cotation.destination && <Valeur libelle="Destination NSIA">{libelleDestination(cotation.destination)}</Valeur>}
        <Valeur libelle="Prime TTC NSIA" couleur="#34d399">{fcfa(cotation.prime_ttc)}</Valeur>
        {cotation.bareme_oreole != null && <Valeur libelle={voyage ? 'Grille OREOLE' : 'Barème OREOLE'}>{fcfa(cotation.bareme_oreole)}</Valeur>}
        {ecart != null && (
          <Valeur libelle="Écart" couleur={ecart > 0 ? '#f59e0b' : ecart < 0 ? '#34d399' : undefined}>{ecartFcfa(Number(ecart))}</Valeur>
        )}
        <Valeur libelle="Coté le">{formatDateTime(cotation.date_cotation)}</Valeur>
        {emis?.date && emise && <Valeur libelle="Émise le">{formatDateTime(emis.date)}</Valeur>}
      </div>

      {cotation.flotte && risques.length > 0 && (
        <div style={{ marginTop: '1rem', overflowX: 'auto' }}>
          <table className="table" style={{ width: '100%', fontSize: '0.82rem' }}>
            <thead>
              <tr><th>Véhicule</th><th>Offre NSIA</th><th style={{ textAlign: 'right' }}>Prime nette</th><th style={{ textAlign: 'right' }}>Prime TTC</th></tr>
            </thead>
            <tbody>
              {risques.map((r) => (
                <tr key={r.cle}>
                  <td style={{ fontFamily: 'var(--font-mono)' }}>{r.cle}</td>
                  <td>{r.libelle_offre || r.offre || '-'}</td>
                  <td style={{ textAlign: 'right', fontFamily: 'var(--font-mono)' }}>{fcfa(r.prime_nette)}</td>
                  <td style={{ textAlign: 'right', fontFamily: 'var(--font-mono)' }}>{fcfa(r.prime_ttc)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {(emis?.certificats || []).length > 0 && (
        <div style={{ marginTop: '0.85rem', display: 'flex', gap: '0.75rem', flexWrap: 'wrap' }}>
          {emis.certificats.map((lien, i) => (
            <a key={lien} href={lien} target="_blank" rel="noreferrer noopener" className="btn btn-secondary btn-sm" style={{ display: 'inline-flex', alignItems: 'center', gap: '0.35rem' }}>
              <ExternalLink size={14} /> {emis.certificats.length > 1 ? `Certificat NSIA ${i + 1}` : 'Certificat NSIA'}
            </a>
          ))}
        </div>
      )}

      {manquesEmission.length > 0 && (
        <div style={{ marginTop: '0.85rem', display: 'flex', alignItems: 'center', gap: '0.75rem', flexWrap: 'wrap', fontSize: '0.82rem', color: 'var(--text-secondary)' }}>
          <span style={{ flex: 1, minWidth: 200 }}>
            {saisissable ? `À compléter pour l'émission NSIA : ${manquesEmission.join(', ')}.` : manquesEmission.join(' ')}
          </span>
          {saisissable && (
            <button type="button" className="btn btn-secondary btn-sm" onClick={completer} style={{ display: 'inline-flex', alignItems: 'center', gap: '0.35rem' }}>
              <PlugZap size={14} /> Compléter
            </button>
          )}
        </div>
      )}

      {(etatEmission || message) && (
        <div style={{ marginTop: '0.85rem', display: 'flex', alignItems: 'center', gap: '0.75rem', flexWrap: 'wrap', fontSize: '0.82rem', color: 'var(--text-secondary)' }}>
          <span style={{ flex: 1, minWidth: 200 }}>{message || emis?.message}</span>
          {contrat && emission?.ouverte && emis?.etat !== 'a_signaler' && (
            <button type="button" className="btn btn-primary btn-sm" onClick={emettre} disabled={enCours} style={{ display: 'inline-flex', alignItems: 'center', gap: '0.35rem' }}>
              {enCours ? <Loader2 size={14} className="spin" /> : <PlugZap size={14} />} {libelleAction}
            </button>
          )}
        </div>
      )}
    </div>
  );
};

export default BlocCotationNsia;
