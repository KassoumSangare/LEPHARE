import React, { useCallback, useEffect, useRef, useState } from 'react';
import { AlertTriangle, Camera, Check, Eye, FileText, Loader2, Plus, RefreshCw, Trash2 } from 'lucide-react';

import { enregistrerFichier, imagesChequeApi } from '../../api/endpoints';
import { Modal } from '../common/Modal';
import { FenetrePieceJointe } from '../common/PieceJointe';
import { useToast } from '../../context/ToastContext';
import { formatDate } from '../../utils/dateUtils';
import { confirmer } from '../../utils/dialogue';
import { aLeDroit } from '../../utils/droits';
import { allegerPhoto } from '../../pages/user/quotes/PiecesVehiculeAuto';

/* =========================================================================
   IMAGE DU CHÈQUE (demande du 2026-12-23 : « pour partout les chèques sont utilisés implémenter la possibilité de téléverser le
   chèque »). Une seule image par chèque, photo ou PDF (le chèque n'a pas de verso, précision du même jour), rattachée à
   l'enregistrement du chèque dans son circuit (production/images_cheques.py) ; une nouvelle image remplace l'ancienne.
   Jamais exigée : aucun règlement n'attend l'image.
   - idObjet : enregistrement existant, fichier envoyé aussitôt ;
   - sans idObjet (saisie en cours) : fichier gardé en attente (enAttente, liste d'un élément), envoyé après l'enregistrement du
     règlement par envoyerImagesCheque.
   Un même chèque qui règle plusieurs enregistrements montre partout la même image (le serveur les relie par banque et n°).
   ========================================================================= */

export const IMAGES_CHEQUE_MAX = 1;
const TAILLE_MAX = 10 * 1024 * 1024;
const ACCEPTES = 'image/jpeg,image/png,application/pdf,.jpg,.jpeg,.png,.pdf';
const TYPES_AFFICHABLES = /^(image\/(jpeg|png)|application\/pdf)$/;
// Droit de joindre une image, par circuit (le serveur fait le même contrôle)
const DROITS_AJOUT = {
  prime: 'encaissements.create', ristourne: 'encaissements.create', commission: 'commissions.validate',
  'reglement-commission': 'commissions.validate', reversement: 'reversements.create', apporteur: 'apporteurs.payer', rafas: 'rafas.manage',
};
export const peutJoindreCheque = (origine) => aLeDroit(DROITS_AJOUT[origine] || 'parametrage.technique');

const typeParExtension = (nom) => ({ jpg: 'image/jpeg', jpeg: 'image/jpeg', png: 'image/png', pdf: 'application/pdf' })[
  String(nom || '').toLowerCase().split('.').pop()] || '';
const typeDuFichier = (fichier) => fichier?.type || typeParExtension(fichier?.name);
const formatAccepte = (fichier) => TYPES_AFFICHABLES.test(typeDuFichier(fichier));
const estImage = (type) => /^image\//.test(type || '');
const messageErreur = (e) => e?.response?.data?.detail || e?.response?.data?.erreur || e?.message || 'erreur inconnue';

const taille = (octets) => {
  const n = Number(octets) || 0;
  if (n >= 1024 * 1024) return `${(n / (1024 * 1024)).toLocaleString('fr-FR', { maximumFractionDigits: 1 })} Mo`;
  return `${Math.max(1, Math.round(n / 1024)).toLocaleString('fr-FR')} Ko`;
};

/** Fichier choisi : format et taille contrôlés, photo allégée ; rend le fichier à garder, ou null. */
async function preparer(fichier, toastError) {
  if (!fichier) return null;
  if (!formatAccepte(fichier)) { toastError(`« ${fichier.name} » : photo (JPEG ou PNG) ou PDF uniquement.`); return null; }
  const allege = await allegerPhoto(fichier).catch(() => fichier);
  if (allege.size > TAILLE_MAX) { toastError(`« ${fichier.name} » : 10 Mo au plus.`); return null; }
  return allege;
}

const enAttenteDe = (fichier) => [{ cle: String(Date.now()), fichier, nom: fichier.name }];

/** Fichier gardé en attente, envoyé une fois le règlement enregistré (il remplace l'image déjà connue du même chèque) ; rend la liste
 *  des échecs. */
export async function envoyerImagesCheque(origine, idObjet, enAttente) {
  const image = (enAttente || []).slice(-1)[0];
  if (!image) return [];
  if (!idObjet) return [{ ...image, erreur: 'chèque non retrouvé' }];
  try {
    await imagesChequeApi.ajouter(origine, idObjet, image.fichier, true);
    return [];
  } catch (e) {
    return [{ ...image, erreur: messageErreur(e) }];
  }
}

/** Vignette : la photo elle-même, chargée à l'affichage ; un PDF montre son icône. */
const Vignette = ({ charger, type, nom, details, onConsulter, onRetirer, attente }) => {
  const [url, setUrl] = useState(null);
  const [absente, setAbsente] = useState(false);
  const chargerRef = useRef(charger);
  chargerRef.current = charger;
  const image = estImage(type);
  useEffect(() => {
    if (!image) return undefined;
    let actif = true;
    let lien = null;
    Promise.resolve(chargerRef.current())
      .then((blob) => {
        if (!actif) return;
        if (!blob) { setAbsente(true); return; }
        lien = URL.createObjectURL(blob);
        setUrl(lien);
      })
      .catch(() => { if (actif) setAbsente(true); });
    return () => { actif = false; if (lien) URL.revokeObjectURL(lien); };
  }, [image]);
  return (
    <div className={`carte-id-vignette${attente ? ' attente' : ''}`}>
      <button type="button" className="carte-id-apercu image-cheque-apercu" onClick={onConsulter} title={`Consulter ${nom}`}>
        {url
          ? <img src={url} alt={`Chèque : ${nom}`} />
          : image && !absente ? <Loader2 size={20} className="spin" aria-hidden="true" /> : <FileText size={28} aria-hidden="true" />}
      </button>
      <div className="carte-id-legende">
        <span className="pieces-auto-nom" title={nom}>{nom}</span>
        <span className="pieces-auto-detail">{details}</span>
      </div>
      <div className="pieces-auto-actions">
        <button type="button" className="btn btn-secondary" onClick={onConsulter} title="Consulter" aria-label={`Consulter ${nom}`}>
          <Eye size={14} aria-hidden="true" />
        </button>
        {onRetirer && (
          <button type="button" className="btn btn-secondary" onClick={onRetirer} title="Retirer" aria-label={`Retirer ${nom}`}>
            <Trash2 size={14} aria-hidden="true" />
          </button>
        )}
      </div>
    </div>
  );
};

export const ImagesCheque = ({
  origine, idObjet = null, enAttente = [], setEnAttente, peutAjouter, titre = 'Image du chèque', onChange,
}) => {
  const { error: toastError } = useToast();
  const ajoutPermis = peutAjouter ?? peutJoindreCheque(origine);
  const [images, setImages] = useState([]);
  const [chargement, setChargement] = useState(Boolean(idObjet));
  const [indisponible, setIndisponible] = useState('');
  const [envoi, setEnvoi] = useState(0);
  const [consulte, setConsulte] = useState(null);
  const onChangeRef = useRef(onChange);
  onChangeRef.current = onChange;

  const recharger = useCallback(async () => {
    if (!idObjet) { setImages([]); setChargement(false); return; }
    try {
      const reponse = await imagesChequeApi.lister(origine, idObjet);
      setImages(reponse.Images || []);
      setIndisponible('');
    } catch (e) {
      setImages([]);
      setIndisponible(e?.response?.status === 503 ? messageErreur(e) : 'Image du chèque indisponible pour le moment.');
    } finally {
      setChargement(false);
    }
  }, [origine, idObjet]);

  useEffect(() => { setChargement(Boolean(idObjet)); recharger(); }, [recharger, idObjet]);

  const nombre = idObjet ? images.length : enAttente.length;
  // Image déjà jointe : remplaçable par qui peut la retirer (en attente : toujours)
  const remplacement = nombre >= IMAGES_CHEQUE_MAX;
  const remplacable = !remplacement || !idObjet || images.every((i) => i.Retirable);

  const choisir = async (event) => {
    const [choisi] = Array.from(event.target.files || []);
    event.target.value = '';
    if (!choisi) return;
    setEnvoi((n) => n + 1);
    try {
      const fichier = await preparer(choisi, toastError);
      if (!fichier) return;
      if (!idObjet) {
        setEnAttente?.(() => enAttenteDe(fichier));
        return;
      }
      try {
        await imagesChequeApi.ajouter(origine, idObjet, fichier, remplacement);
      } catch (e) {
        toastError(`« ${fichier.name} » non enregistré : ${messageErreur(e)}.`);
      }
      await recharger();
      onChangeRef.current?.();
    } finally {
      setEnvoi((n) => n - 1);
    }
  };

  const retirer = async (image) => {
    const ok = await confirmer({
      titre: 'Retirer l’image du chèque',
      message: `Retirer « ${image.Nom} » ?`,
      confirmer: 'Retirer', ton: 'danger',
    });
    if (!ok) return;
    try {
      await imagesChequeApi.retirer(origine, image.Id);
      await recharger();
      onChangeRef.current?.();
    } catch (e) {
      toastError(`L'image n'a pas été retirée : ${messageErreur(e)}.`);
    }
  };

  const consulterEnAttente = (image) => {
    const type = typeDuFichier(image.fichier);
    setConsulte({ local: true, Id: `attente-${image.cle}`, Nom: image.nom, Taille: image.fichier?.size, TypeFichier: type,
      Disponible: true, Affichable: TYPES_AFFICHABLES.test(type), fichier: image.fichier });
  };

  const vide = !nombre && !envoi;

  return (
    <section className="carte-id image-cheque" aria-label={titre}>
      <div className="carte-id-entete">
        <h4 className="carte-id-titre"><Camera size={16} aria-hidden="true" /> {titre}</h4>
        {ajoutPermis && !indisponible && !chargement && remplacable && (
          <label className="btn btn-secondary pieces-auto-ajout" title="Photo (JPEG, PNG) ou PDF du chèque">
            {envoi ? <Loader2 size={14} className="spin" aria-hidden="true" /> : remplacement ? <RefreshCw size={14} aria-hidden="true" /> : <Plus size={14} aria-hidden="true" />}
            {remplacement ? ' Remplacer' : ' Ajouter'}
            <input type="file" accept={ACCEPTES} onChange={choisir} disabled={envoi > 0} />
          </label>
        )}
      </div>
      {indisponible && <div className="pieces-auto-alerte"><AlertTriangle size={14} aria-hidden="true" /> {indisponible}</div>}
      {chargement && <div className="pieces-auto-travail" role="status"><Loader2 size={14} className="spin" aria-hidden="true" /> Chargement…</div>}
      {!chargement && vide && !indisponible && <div className="pieces-auto-vide">Aucune image</div>}
      {nombre > 0 && (
        <div className="carte-id-grille">
          {idObjet && images.map((i) => (
            <Vignette key={i.Id} type={i.TypeFichier} nom={i.Nom}
              charger={() => (i.Disponible ? imagesChequeApi.fichier(origine, i.Id) : null)}
              details={[taille(i.Taille), i.Date && formatDate(i.Date), i.Operateur].filter(Boolean).join(' · ')}
              onConsulter={() => setConsulte(i)}
              onRetirer={i.Retirable ? () => retirer(i) : null} />
          ))}
          {!idObjet && enAttente.map((image) => (
            <Vignette key={image.cle} attente type={typeDuFichier(image.fichier)} nom={image.nom} charger={() => image.fichier}
              details={`${taille(image.fichier?.size)} · jointe à l’enregistrement`}
              onConsulter={() => consulterEnAttente(image)}
              onRetirer={() => setEnAttente?.((liste) => liste.filter((x) => x.cle !== image.cle))} />
          ))}
        </div>
      )}
      {idObjet && envoi > 0 && (
        <div className="pieces-auto-travail" role="status"><Loader2 size={14} className="spin" aria-hidden="true" /> Enregistrement…</div>
      )}
      <FenetrePieceJointe
        type="cheque"
        id={consulte?.Id}
        fiche={consulte ? { Presente: true, Nom: consulte.Nom, Taille: consulte.Taille, Date: consulte.Date,
          Disponible: consulte.Disponible, Affichable: consulte.Affichable, Type: consulte.TypeFichier } : null}
        isOpen={Boolean(consulte)}
        onClose={() => setConsulte(null)}
        charger={() => (consulte.local
          ? Promise.resolve(consulte.fichier.type ? consulte.fichier : new Blob([consulte.fichier], { type: consulte.TypeFichier }))
          : imagesChequeApi.fichier(origine, consulte.Id))}
        telecharger={() => (consulte.local
          ? Promise.resolve(enregistrerFichier(consulte.fichier, consulte.Nom))
          : imagesChequeApi.telecharger(origine, consulte.Id, consulte.Nom))
          .catch(() => toastError(`« ${consulte.Nom} » n'a pas pu être téléchargé.`))}
      />
    </section>
  );
};

/**
 * Bouton d'une ligne de tableau ou d'une fiche : ouvre l'image du chèque. nombre : image déjà jointe (useComptesImagesCheque),
 * marquée d'une coche sur le bouton ; onChange : après un ajout, un remplacement ou un retrait.
 */
export const BoutonImagesCheque = ({ origine, idObjet, nombre = 0, titre = 'Image du chèque', sousTitre, onChange, libelle, className = 'btn btn-secondary' }) => {
  const [ouvert, setOuvert] = useState(false);
  if (!idObjet) return null;
  const n = Number(nombre) || 0;
  return (
    <>
      <button type="button" className={`${className} bouton-image-cheque${n ? ' avec-images' : ''}`} onClick={() => setOuvert(true)}
        title={n ? `${titre} : jointe` : titre} aria-label={n ? `${titre}, jointe` : titre}>
        <Camera size={14} aria-hidden="true" />
        {libelle && <span>{libelle}</span>}
        {n > 0 && <span className="bouton-image-cheque-nombre"><Check size={10} strokeWidth={3} aria-hidden="true" /></span>}
      </button>
      <Modal isOpen={ouvert} onClose={() => setOuvert(false)} title={titre} subtitle={sousTitre} maxWidth="760px">
        {ouvert && <ImagesCheque origine={origine} idObjet={idObjet} titre="Photo ou PDF" onChange={onChange} />}
      </Modal>
    </>
  );
};

/**
 * Choix compact pour une ligne de saisie (échéancier de chèques) : fichier gardé en attente de l'enregistrement de la ligne,
 * remplacé par un nouveau choix, retiré d'un clic.
 */
export const ChoixImagesCheque = ({ fichiers = [], onChange, libelle = 'Image' }) => {
  const { error: toastError } = useToast();
  const [preparation, setPreparation] = useState(false);
  const choisir = async (event) => {
    const [choisi] = Array.from(event.target.files || []);
    event.target.value = '';
    if (!choisi) return;
    setPreparation(true);
    try {
      const fichier = await preparer(choisi, toastError);
      if (fichier) onChange(enAttenteDe(fichier));
    } finally {
      setPreparation(false);
    }
  };
  const joint = fichiers.length > 0;
  return (
    <span className="choix-image-cheque">
      <label className={`btn btn-secondary pieces-auto-ajout bouton-image-cheque${joint ? ' avec-images' : ''}`}
        title={joint ? `${fichiers[0].nom} : cliquer pour remplacer` : 'Photo (JPEG, PNG) ou PDF du chèque'}>
        {preparation ? <Loader2 size={14} className="spin" aria-hidden="true" /> : <Camera size={14} aria-hidden="true" />}
        {libelle}
        {joint && <span className="bouton-image-cheque-nombre"><Check size={10} strokeWidth={3} aria-hidden="true" /></span>}
        <input type="file" accept={ACCEPTES} onChange={choisir} disabled={preparation} aria-label="Image du chèque" />
      </label>
      {joint && (
        <button type="button" className="btn btn-secondary bouton-image-cheque" onClick={() => onChange([])} title="Retirer l'image choisie" aria-label="Retirer l'image choisie">
          <Trash2 size={13} aria-hidden="true" />
        </button>
      )}
    </span>
  );
};

const PAQUET = 300;

/** { id: 1 } des enregistrements d'une liste dont le chèque a son image, demandés par paquets ; recharger() après un changement. */
export function useComptesImagesCheque(origine, ids) {
  const [comptes, setComptes] = useState({});
  const cle = [...new Set((ids || []).filter((id) => Number(id) > 0).map(String))].sort().join(',');
  const recharger = useCallback(async () => {
    if (!cle) { setComptes({}); return; }
    const liste = cle.split(',');
    const paquets = [];
    for (let i = 0; i < liste.length; i += PAQUET) paquets.push(liste.slice(i, i + PAQUET));
    try {
      const resultats = await Promise.all(paquets.map((p) => imagesChequeApi.comptes(origine, p)));
      setComptes(Object.assign({}, ...resultats));
    } catch {
      setComptes({});
    }
  }, [origine, cle]);
  useEffect(() => { recharger(); }, [recharger]);
  return [comptes, recharger];
}

export default ImagesCheque;
