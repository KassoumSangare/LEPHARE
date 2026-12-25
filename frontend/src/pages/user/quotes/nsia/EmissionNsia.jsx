import React, { useId, useMemo, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { AlertTriangle, Loader2, Paperclip, PlugZap } from 'lucide-react';
import { nsiaApi } from '../../../../api/endpoints';
import { Modal } from '../../../../components/common/Modal';

/* =========================================================================
   Émission de la police NSIA à la confirmation d'un devis Auto coté par NSIA (nsia/emission.py). NSIA exige à l'émission
   des données que la cotation ne demande pas (date de naissance, ville, couleur, nom sur la carte grise, pièces…) : celles
   de la fiche du client et du devis sont reprises d'office ; la fenêtre ne demande que ce qui manque. La saisie est gardée
   avec la cotation (jamais sur la fiche du client), puis la confirmation est relancée.
   ========================================================================= */

// Pièces du client demandées pour chaque véhicule d'une flotte : jointes une fois pour tous
const PIECES_CLIENT = ['pieceIdentite', 'rccm'];

const accepte = (extensions) => (extensions || []).map((e) => `.${String(e).replace(/^\./, '')}`).join(',') || undefined;

const ChampEmission = ({ champ, valeur, fichier, onValeur, onFichier }) => {
  const id = useId();
  return (
    <div className="form-group" style={{ margin: 0 }}>
      <label className="form-label" htmlFor={id}>{champ.libelle}{champ.obligatoire ? ' *' : ''}</label>
      {champ.type === 'file' ? (
        <>
          <input id={id} type="file" className="form-control" accept={accepte(champ.extensions)}
            onChange={(e) => onFichier(e.target.files?.[0] || null)} />
          {!fichier && champ.fichier && (
            <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)', marginTop: '0.25rem', display: 'flex', alignItems: 'center', gap: '0.3rem' }}>
              <Paperclip size={12} /> {champ.fichier.origine}
            </div>
          )}
        </>
      ) : champ.options?.length ? (
        <select id={id} className="form-control" value={valeur} onChange={(e) => onValeur(e.target.value)}>
          <option value="">Choisir</option>
          {champ.options.map((o) => <option key={o.code} value={o.code}>{o.libelle}</option>)}
        </select>
      ) : (
        <input id={id} className="form-control" value={valeur} onChange={(e) => onValeur(e.target.value)}
          type={champ.type === 'date' ? 'date' : ['number', 'amount'].includes(champ.type) ? 'number' : champ.type === 'email' ? 'email' : 'text'} />
      )}
    </div>
  );
};

// Champs montrés : ceux exigés par NSIA et ceux déjà saisis à l'émission ; les autres sont repris de la fiche et du devis
const aMontrer = (champ) => champ.obligatoire || champ.source === 'saisie';

const FenetreEmission = ({ iddevis, message, etatInitial, onTermine, libelleValider }) => {
  const [ouvert, setOuvert] = useState(true);
  const [etat, setEtat] = useState(etatInitial);
  const [client, setClient] = useState({});
  const [risques, setRisques] = useState({});
  const [fichiers, setFichiers] = useState({});
  const [enCours, setEnCours] = useState(false);
  const [erreur, setErreur] = useState('');

  const fermer = (ok) => {
    setOuvert(false);
    setTimeout(() => onTermine(ok), 160);
  };

  const flotte = (etat.risques || []).length > 1;
  // Pièce du client demandée pour tous les véhicules d'une flotte : une seule fois, sous « Client »
  const piecesCommunes = useMemo(() => (flotte ? PIECES_CLIENT.filter((v) => (etat.risques || []).every(
    (r) => r.champs.some((c) => c.cle === v && c.type === 'file'),
  )) : []), [etat, flotte]);
  const champsClient = (etat.client || []).filter(aMontrer);
  const communs = piecesCommunes.map((v) => etat.risques[0].champs.find((c) => c.cle === v)).filter(aMontrer);
  const vehicules = (etat.risques || []).map((r) => ({
    ...r, champs: r.champs.filter((c) => aMontrer(c) && !piecesCommunes.includes(c.cle)),
  })).filter((r) => r.champs.length);

  const valeurClient = (c) => client[c.cle] ?? c.valeur ?? '';
  const valeurRisque = (cle, c) => risques[cle]?.[c.cle] ?? c.valeur ?? '';

  const valider = async () => {
    setEnCours(true);
    setErreur('');
    try {
      const r = await nsiaApi.saisieEmission(iddevis, { client, risques }, fichiers);
      setEtat(r);
      setFichiers({});
      if (!(r.manques || []).length) fermer(true);
      else setErreur(`Encore à compléter : ${r.manques.join(', ')}.`);
    } catch (e) {
      setErreur(e?.response?.data?.error || 'Saisie non enregistrée.');
    } finally {
      setEnCours(false);
    }
  };

  const grille = { display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(210px, 1fr))', gap: '0.75rem' };
  const sousTitre = { fontSize: '0.72rem', fontWeight: 800, letterSpacing: '0.06em', textTransform: 'uppercase', color: 'var(--text-muted)', margin: '0.25rem 0 0.6rem' };

  return (
    <Modal isOpen={ouvert} onClose={() => !enCours && fermer(false)} title="Émission de la police NSIA" subtitle="Données exigées par NSIA à l'émission" size="medium">
      <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
        <div style={{ display: 'flex', gap: '0.6rem', alignItems: 'flex-start', padding: '0.75rem 0.9rem', borderRadius: 10, border: '1px solid rgba(245, 158, 11, 0.45)', background: 'rgba(245, 158, 11, 0.08)', fontSize: '0.85rem' }}>
          <AlertTriangle size={18} color="#d97706" style={{ flexShrink: 0, marginTop: 1 }} />
          <span>{erreur || message || 'Complétez les données demandées par NSIA.'}</span>
        </div>
        {(champsClient.length > 0 || communs.length > 0) && (
          <div>
            <div style={sousTitre}>Client</div>
            <div style={grille}>
              {champsClient.map((c) => (
                <ChampEmission key={c.cle} champ={c} valeur={valeurClient(c)}
                  onValeur={(v) => setClient((avant) => ({ ...avant, [c.cle]: v }))} />
              ))}
              {communs.map((c) => (
                <ChampEmission key={`*|${c.cle}`} champ={c} fichier={fichiers[`*|${c.cle}`]}
                  onFichier={(f) => setFichiers((avant) => ({ ...avant, [`*|${c.cle}`]: f }))} />
              ))}
            </div>
          </div>
        )}
        {vehicules.map((r) => (
          <div key={r.cle || r.rang}>
            <div style={sousTitre}>{flotte ? `Véhicule ${r.cle}` : 'Véhicule'}</div>
            <div style={grille}>
              {r.champs.map((c) => (
                <ChampEmission key={c.cle} champ={c} valeur={valeurRisque(r.cle, c)} fichier={fichiers[`${r.cle}|${c.cle}`]}
                  onValeur={(v) => setRisques((avant) => ({ ...avant, [r.cle]: { ...(avant[r.cle] || {}), [c.cle]: v } }))}
                  onFichier={(f) => setFichiers((avant) => ({ ...avant, [`${r.cle}|${c.cle}`]: f }))} />
              ))}
            </div>
          </div>
        ))}
        <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '0.5rem', flexWrap: 'wrap' }}>
          <button type="button" className="btn btn-secondary" onClick={() => fermer(false)} disabled={enCours}>Annuler</button>
          <button type="button" className="btn btn-primary" onClick={valider} disabled={enCours} style={{ display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
            {enCours ? <Loader2 size={16} className="spin" /> : <PlugZap size={16} />} {libelleValider || 'Enregistrer et confirmer'}
          </button>
        </div>
      </div>
    </Modal>
  );
};

/**
 * Fenêtre d'émission NSIA ouverte quand la confirmation d'un devis s'arrête sur des données exigées par NSIA (réponse
 * code « nsia_emission »). Rend true si la saisie est complète (la confirmation peut être relancée), false sinon. Rien
 * n'est ouvert pour un devis sans champ à saisir ici (Voyage, cotation à refaire) : le message de la confirmation suffit.
 * Aussi ouverte depuis la fiche du devis, avant la confirmation (libelleValider : « Enregistrer »).
 */
export const completerEmissionNsia = async (iddevis, corps, { libelleValider } = {}) => {
  let etat;
  try {
    etat = await nsiaApi.etatEmission(iddevis);
  } catch {
    return false;
  }
  const aSaisir = etat?.concerne && !etat.emise && Array.isArray(etat.client)
    && ((etat.client || []).some(aMontrer) || (etat.risques || []).some((r) => r.champs.some(aMontrer)));
  if (!aSaisir) return false;
  return new Promise((resolve) => {
    const hote = document.createElement('div');
    document.body.append(hote);
    const racine = createRoot(hote);
    racine.render(
      <FenetreEmission iddevis={iddevis} message={corps?.error || corps?.OutputMessage} etatInitial={etat} libelleValider={libelleValider}
        onTermine={(ok) => { racine.unmount(); hote.remove(); resolve(ok); }} />,
    );
  });
};

export default completerEmissionNsia;
