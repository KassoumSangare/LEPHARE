import React, { useEffect, useState } from 'react';
import { AlertTriangle, Trash2 } from 'lucide-react';
import Modal from '../../../components/common/Modal';
import { rafasApi } from '../../../api/endpoints';
import { useToast } from '../../../context/ToastContext';
import { messageErreurApi } from '../../../utils/financeUtils';

// Même longueur minimale que la garde du serveur (autorisations/garde.py)
const MOTIF_MINIMUM = 5;

/**
 * Suppression définitive d'une convention RAFAS (droit rafas.delete, sante/rafas.py) : ce qu'elle emporte ou ce qui l'empêche (argent
 * encore enregistré), lu sur le serveur, puis motif obligatoire, gardé au journal avec l'état d'avant. onSupprime : après la suppression.
 */
const SuppressionConvention = ({ isOpen, id, onClose, onSupprime }) => {
  const { success, error: toastError } = useToast();
  const [donnees, setDonnees] = useState(null);
  const [erreur, setErreur] = useState('');
  const [motif, setMotif] = useState('');
  const [envoi, setEnvoi] = useState(false);

  useEffect(() => {
    if (!isOpen || !id) return undefined;
    let actif = true;
    setDonnees(null);
    setErreur('');
    setMotif('');
    rafasApi.preparerSuppression(id)
      .then((d) => { if (actif) setDonnees(d); })
      .catch((err) => { if (actif) setErreur(messageErreurApi(err)); });
    return () => { actif = false; };
  }, [isOpen, id]);

  const motifValide = motif.trim().length >= MOTIF_MINIMUM;

  const supprimer = async () => {
    setEnvoi(true);
    try {
      const r = await rafasApi.supprimer(id, motif.trim());
      success(`Convention ${r.Souscripteur} supprimée.`);
      onClose();
      onSupprime?.(r);
    } catch (err) {
      toastError(messageErreurApi(err));
    } finally {
      setEnvoi(false);
    }
  };

  return (
    <Modal isOpen={isOpen} onClose={onClose} size="medium" title="Supprimer la convention"
      subtitle={donnees ? [donnees.Souscripteur, donnees.Polices && `Polices ${donnees.Polices}`].filter(Boolean).join(' - ') : undefined}>
      {erreur && <p className="rafas-erreur">{erreur}</p>}
      {!erreur && !donnees && <p className="cs-note">Vérification…</p>}
      {donnees && (
        <div className="rafas-suppression">
          {donnees.Supprimable ? (
            <>
              <div className="rafas-suppression-cadre critique">
                <strong><AlertTriangle size={15} aria-hidden="true" /> Cette suppression est définitive.</strong>
                <ul>
                  {donnees.Effets.map((e) => <li key={e}>{e}</li>)}
                  <li>L'état d'avant la suppression et le motif restent au journal d'audit.</li>
                </ul>
              </div>
              <label className="rafas-champ large">
                <span className="form-label">Motif de la suppression *</span>
                <textarea className="form-control" rows={2} maxLength={500} value={motif} onChange={(e) => setMotif(e.target.value)} />
                <span className="cs-note">{`${MOTIF_MINIMUM} caractères au moins.`}</span>
              </label>
            </>
          ) : (
            <div className="rafas-suppression-cadre attention">
              <strong><AlertTriangle size={15} aria-hidden="true" /> Suppression impossible</strong>
              <ul>{donnees.Blocages.map((b) => <li key={b}>{b}</li>)}</ul>
            </div>
          )}
          <div className="rafas-pied-assistant">
            <button type="button" className="btn btn-secondary" onClick={onClose}>{donnees.Supprimable ? 'Annuler' : 'Fermer'}</button>
            {donnees.Supprimable && (
              <button type="button" className="btn btn-danger rafas-bouton" onClick={supprimer} disabled={envoi || !motifValide}>
                <Trash2 size={15} /> {envoi ? 'Suppression…' : 'Supprimer définitivement'}
              </button>
            )}
          </div>
        </div>
      )}
    </Modal>
  );
};

export default SuppressionConvention;
