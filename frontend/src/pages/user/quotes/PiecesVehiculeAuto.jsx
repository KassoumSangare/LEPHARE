import React, { useCallback, useEffect, useRef, useState } from 'react';
import { AlertTriangle, Check, Eye, FileText, Image as IconeImage, Loader2, Plus, Trash2 } from 'lucide-react';

import { documentsAutoApi, enregistrerFichier } from '../../../api/endpoints';
import { FenetrePieceJointe } from '../../../components/common/PieceJointe';
import { useToast } from '../../../context/ToastContext';
import { formatDate } from '../../../utils/dateUtils';
import { confirmer } from '../../../utils/dialogue';
import { aLeDroit } from '../../../utils/droits';
import { TYPES_PIECES_AUTO, donneesAGarder, lirePiece } from '../../../utils/lectureDocumentsAuto';

/* =========================================================================
   PIÈCES DU VÉHICULE AUTOMOBILE, MONO ET FLOTTE (demandes du 2026-12-09)
   Carte grise, visite technique, preuve du paiement de la prime : photo ou PDF. Chaque fichier ajouté est lu dans le
   navigateur (utils/ocrDocuments.js) ; les champs lus remplissent la saisie (onLecture, écran du devis). Rien n'est
   exigé : le devis s'enregistre et se confirme sans pièce, une pièce manquante s'ajoute plus tard, depuis le devis ou
   depuis la fiche du contrat.
   cible : { devis } ou { contrat }, plus { vehicule } (immatriculation) pour un véhicule de flotte ; sans cible (devis ou
   véhicule de flotte pas encore enregistré), les fichiers attendent l'enregistrement (enAttente, puis envoyerPiecesEnAttente).
   onModification : appelé après l'ajout ou le retrait d'une pièce enregistrée (décompte des pièces de la flotte).
   lectureSeule : pièces affichées et consultables, sans ajout ni retrait (liste des véhicules de la flotte).
   Toute pièce se consulte, y compris celle qui attend l'enregistrement : elle s'affiche depuis le poste, sans envoi.
   ========================================================================= */

const TAILLE_MAX = 10 * 1024 * 1024;
const ACCEPTES = 'image/jpeg,image/png,application/pdf,.jpg,.jpeg,.png,.pdf';
export const LIBELLES_CHAMPS = {
  immatriculation: 'Immatriculation', chassis: 'Châssis', marque: 'Marque', modele: 'Modèle', genre: 'Genre',
  energie: 'Énergie', puissance: 'Puissance fiscale', places: 'Places', chargeUtile: 'Charge utile',
  dateMec: '1re mise en circulation', dateValidite: 'Valable jusqu’au', dateVisite: 'Visite du', centre: 'Centre',
  montant: 'Montant', datePaiement: 'Payé le', mode: 'Mode', reference: 'Référence', numeroCarteGrise: 'N° carte grise',
};

const TYPES_AFFICHABLES = /^(image\/(jpeg|png)|application\/pdf)$/;
const typeParExtension = (nom) => ({ jpg: 'image/jpeg', jpeg: 'image/jpeg', png: 'image/png', pdf: 'application/pdf' })[
  String(nom || '').toLowerCase().split('.').pop()] || '';
const typeDuFichier = (fichier) => fichier?.type || typeParExtension(fichier?.name);

const formatAccepte = (fichier) => /^(image\/(jpeg|png)|application\/pdf)$/.test(fichier.type || '')
  || (!fichier.type && /\.(jpe?g|png|pdf)$/i.test(fichier.name || ''));

const taille = (octets) => {
  const n = Number(octets) || 0;
  if (n >= 1024 * 1024) return `${(n / (1024 * 1024)).toLocaleString('fr-FR', { maximumFractionDigits: 1 })} Mo`;
  return `${Math.max(1, Math.round(n / 1024)).toLocaleString('fr-FR')} Ko`;
};

/** Valeur lue, telle qu'affichée. */
export const valeurLue = (cle, valeur) => {
  if (valeur === null || valeur === undefined || valeur === '') return '';
  if (typeof valeur === 'object') return valeur.libelle ?? '';
  if (/^date/.test(cle) && /^\d{4}-\d{2}-\d{2}$/.test(String(valeur))) return formatDate(valeur);
  if (cle === 'montant') return `${Number(valeur).toLocaleString('fr-FR')} F`;
  return String(valeur);
};

const messageErreur = (e) => e?.response?.data?.detail || e?.response?.data?.erreur || e?.message || 'erreur inconnue';

/** Photo allégée avant l'envoi (2 400 px au plus, JPEG) : une photo de téléphone pèse souvent 3 à 6 Mo. */
export async function allegerPhoto(fichier) {
  if (!/^image\/(jpeg|png)$/.test(fichier.type || '') || fichier.size <= 1.5 * 1024 * 1024) return fichier;
  try {
    const bitmap = await createImageBitmap(fichier, { imageOrientation: 'from-image' });
    const k = Math.min(1, 2400 / Math.max(bitmap.width, bitmap.height));
    const c = document.createElement('canvas');
    c.width = Math.round(bitmap.width * k);
    c.height = Math.round(bitmap.height * k);
    c.getContext('2d').drawImage(bitmap, 0, 0, c.width, c.height);
    bitmap.close?.();
    const blob = await new Promise((resolve) => c.toBlob(resolve, 'image/jpeg', 0.85));
    if (!blob || blob.size >= fichier.size) return fichier;
    return new File([blob], `${String(fichier.name || 'photo').replace(/\.(png|jpe?g)$/i, '')}.jpg`, { type: 'image/jpeg' });
  } catch {
    return fichier;
  }
}

/** Pièces gardées en attente de l'enregistrement du devis, envoyées une à une ; rend celles qui n'ont pas pu l'être. */
export async function envoyerPiecesEnAttente(cible, pieces) {
  const echecs = [];
  for (const piece of pieces || []) {
    try {
      await documentsAutoApi.ajouter(cible, piece.type, piece.fichier, piece.donnees);
    } catch (e) {
      echecs.push({ ...piece, erreur: messageErreur(e) });
    }
  }
  return echecs;
}

/** Bilan d'une lecture sans écran de saisie : les champs lus, tels quels. */
const bilanSimple = (lecture) => ({
  appliques: Object.entries({ ...(lecture?.infos || {}), ...(lecture?.champs || {}) })
    .filter(([cle]) => LIBELLES_CHAMPS[cle])
    .map(([cle, valeur]) => ({ libelle: LIBELLES_CHAMPS[cle], valeur: valeurLue(cle, valeur) })),
  differents: [],
  alertes: [],
});

const fusionnerBilans = (avant, apres) => {
  if (!avant) return apres;
  const libelles = new Set(apres.appliques.map((a) => a.libelle));
  const ecarts = new Set(apres.differents.map((d) => d.libelle));
  return {
    appliques: [...avant.appliques.filter((a) => !libelles.has(a.libelle) && !ecarts.has(a.libelle)), ...apres.appliques],
    differents: [...avant.differents.filter((d) => !ecarts.has(d.libelle) && !libelles.has(d.libelle)), ...apres.differents],
    alertes: [...new Set([...avant.alertes, ...apres.alertes])],
    rien: avant.rien && apres.rien,
  };
};

const Icone = ({ type }) => (/^image\//.test(type || '') ? <IconeImage size={18} aria-hidden="true" /> : <FileText size={18} aria-hidden="true" />);

export const PiecesVehiculeAuto = ({
  cible = null, enAttente = [], setEnAttente, listes = {}, onLecture, dateReference, titre = 'Pièces du véhicule', onModification,
  lectureSeule = false,
}) => {
  const { error: toastError } = useToast();
  const [documents, setDocuments] = useState([]);
  const [indisponible, setIndisponible] = useState('');
  const [travaux, setTravaux] = useState({});
  const [bilans, setBilans] = useState({});
  const [consulte, setConsulte] = useState(null);
  const enFile = useRef(Promise.resolve());
  const onLectureRef = useRef(onLecture);
  onLectureRef.current = onLecture;
  const listesRef = useRef(listes);
  listesRef.current = listes;
  const cibleRef = useRef(cible);
  cibleRef.current = cible;
  const onModificationRef = useRef(onModification);
  onModificationRef.current = onModification;
  const cleCible = cible?.contrat ? `contrat-${cible.contrat}-${cible.vehicule || ''}` : cible?.devis ? `devis-${cible.devis}-${cible.vehicule || ''}` : '';
  const pourContrat = Boolean(cible?.contrat);
  const peutAjouter = !lectureSeule && (pourContrat ? aLeDroit('contrats.update') : aLeDroit('devis.update') || aLeDroit('devis.create'));

  const recharger = useCallback(async () => {
    const actuelle = cibleRef.current;
    if (!actuelle?.devis && !actuelle?.contrat) { setDocuments([]); return; }
    try {
      const reponse = await documentsAutoApi.lister(actuelle);
      setDocuments(reponse.Documents || []);
      setIndisponible('');
    } catch (e) {
      setDocuments([]);
      setIndisponible(e?.response?.status === 503 ? messageErreur(e) : 'Pièces indisponibles pour le moment.');
    }
  }, []);

  useEffect(() => { recharger(); }, [cleCible, recharger]);

  const avancer = (type, changement) => setTravaux((t) => ({ ...t, [type]: { ...(t[type] || {}), ...changement } }));

  const traiter = (type, fichier) => {
    const libelle = TYPES_PIECES_AUTO.find((t) => t.cle === type)?.libelle || type;
    enFile.current = enFile.current.then(async () => {
      avancer(type, { nom: fichier.name, progression: 0, etape: 'lecture' });
      let lecture = null;
      try {
        const { lireTextes } = await import('../../../utils/ocrDocuments');
        const textes = await lireTextes(fichier, {
          complete: type === 'CARTE_GRISE',
          progression: (p) => avancer(type, { progression: p }),
        });
        lecture = lirePiece(type, textes, listesRef.current);
        const rien = !Object.keys(lecture.champs || {}).length && !Object.keys(lecture.infos || {}).length;
        const bilan = onLectureRef.current?.(type, lecture) || bilanSimple(lecture);
        setBilans((b) => ({ ...b, [type]: fusionnerBilans(b[type], { appliques: [], differents: [], alertes: [], ...bilan, rien }) }));
      } catch (e) {
        console.warn(`Lecture de la pièce « ${fichier.name} » impossible`, e);
        setBilans((b) => ({ ...b, [type]: fusionnerBilans(b[type], { appliques: [], differents: [], alertes: [], rien: true, echec: true }) }));
      }
      const donnees = donneesAGarder(lecture);
      const aEnvoyer = await allegerPhoto(fichier);
      const actuelle = cibleRef.current;
      if (actuelle?.devis || actuelle?.contrat) {
        avancer(type, { etape: 'envoi' });
        try {
          await documentsAutoApi.ajouter(actuelle, type, aEnvoyer, donnees);
          await recharger();
          onModificationRef.current?.();
        } catch (e) {
          toastError(`${libelle} « ${fichier.name} » non enregistrée : ${messageErreur(e)}.`);
        }
      } else {
        setEnAttente?.((liste) => [...liste, { cle: `${Date.now()}-${liste.length}`, type, fichier: aEnvoyer, donnees, nom: fichier.name }]);
      }
      setTravaux((t) => { const suite = { ...t }; delete suite[type]; return suite; });
    });
  };

  const choisir = (type, event) => {
    const fichiers = Array.from(event.target.files || []);
    event.target.value = '';
    for (const fichier of fichiers) {
      if (!formatAccepte(fichier)) { toastError(`« ${fichier.name} » : photo (JPEG ou PNG) ou PDF uniquement.`); continue; }
      if (fichier.type === 'application/pdf' && fichier.size > TAILLE_MAX) { toastError(`« ${fichier.name} » : 10 Mo au plus.`); continue; }
      traiter(type, fichier);
    }
  };

  const retirer = async (document) => {
    const ok = await confirmer({
      titre: 'Retirer la pièce',
      message: `Retirer « ${document.Nom} » (${document.Libelle.toLowerCase()}) ?`,
      confirmer: 'Retirer', ton: 'danger',
    });
    if (!ok) return;
    try {
      await documentsAutoApi.retirer(document.Id);
      await recharger();
      onModificationRef.current?.();
    } catch (e) {
      toastError(`La pièce n'a pas été retirée : ${messageErreur(e)}.`);
    }
  };

  const remplacer = (type, ecart) => {
    ecart.appliquer();
    setBilans((b) => {
      const bilan = b[type];
      if (!bilan) return b;
      return { ...b, [type]: { ...bilan,
        differents: bilan.differents.filter((d) => d !== ecart),
        appliques: [...bilan.appliques, { libelle: ecart.libelle, valeur: ecart.lu }] } };
    });
  };

  // Pièce pas encore envoyée : le fichier du poste, affiché tel quel
  const consulterEnAttente = (piece) => {
    const type = typeDuFichier(piece.fichier);
    setConsulte({ local: true, Id: `attente-${piece.cle}`, Nom: piece.nom, Taille: piece.fichier?.size, TypeFichier: type,
      Disponible: true, Affichable: TYPES_AFFICHABLES.test(type), fichier: piece.fichier });
  };

  const echue = (document) => {
    const validite = document.Donnees?.dateValidite;
    const reference = dateReference || new Date().toISOString().slice(0, 10);
    return document.Type === 'VISITE_TECHNIQUE' && /^\d{4}-\d{2}-\d{2}$/.test(validite || '') && validite < reference;
  };

  return (
    <section className="pieces-auto" aria-label={titre || 'Pièces du véhicule'}>
      {titre && <h4 className="pieces-auto-titre">{titre}</h4>}
      {indisponible && <div className="pieces-auto-alerte"><AlertTriangle size={14} aria-hidden="true" /> {indisponible}</div>}
      <div className="pieces-auto-grille">
        {TYPES_PIECES_AUTO.map(({ cle, libelle }) => {
          const enregistres = documents.filter((d) => d.Type === cle);
          const attente = enAttente.filter((p) => p.type === cle);
          const travail = travaux[cle];
          const bilan = bilans[cle];
          return (
            <div key={cle} className="pieces-auto-carte">
              <div className="pieces-auto-entete">
                <strong>{libelle}</strong>
                {peutAjouter && !indisponible && (
                  <label className="btn btn-secondary pieces-auto-ajout" title="Photo (JPEG, PNG) ou PDF">
                    <Plus size={14} aria-hidden="true" /> Ajouter
                    <input type="file" accept={ACCEPTES} multiple onChange={(e) => choisir(cle, e)} />
                  </label>
                )}
              </div>
              {!enregistres.length && !attente.length && !travail && <div className="pieces-auto-vide">Aucun fichier</div>}
              {enregistres.map((d) => (
                <div key={d.Id} className="pieces-auto-fichier">
                  <Icone type={d.TypeFichier} />
                  <div className="pieces-auto-infos">
                    {d.Disponible
                      ? <button type="button" className="pieces-auto-nom lien" title={`Consulter ${d.Nom}`} onClick={() => setConsulte(d)}>{d.Nom}</button>
                      : <span className="pieces-auto-nom" title={d.Nom}>{d.Nom}</span>}
                    <span className="pieces-auto-detail">
                      {[taille(d.Taille), d.Date && formatDate(d.Date), d.Operateur].filter(Boolean).join(' · ')}
                    </span>
                    {d.Donnees?.dateValidite && (
                      <span className={echue(d) ? 'pieces-auto-echue' : 'pieces-auto-detail'}>
                        {echue(d) && <AlertTriangle size={12} aria-hidden="true" />} Valable jusqu’au {formatDate(d.Donnees.dateValidite)}
                      </span>
                    )}
                    {d.Donnees?.montant && (
                      <span className="pieces-auto-detail">
                        {[valeurLue('montant', d.Donnees.montant), d.Donnees.mode, d.Donnees.datePaiement && formatDate(d.Donnees.datePaiement)].filter(Boolean).join(' · ')}
                      </span>
                    )}
                  </div>
                  <div className="pieces-auto-actions">
                    {d.Disponible && (
                      <button type="button" className="btn btn-secondary" onClick={() => setConsulte(d)} title="Consulter">
                        <Eye size={14} aria-hidden="true" />
                      </button>
                    )}
                    {peutAjouter && (
                      <button type="button" className="btn btn-secondary" onClick={() => retirer(d)} title="Retirer">
                        <Trash2 size={14} aria-hidden="true" />
                      </button>
                    )}
                  </div>
                </div>
              ))}
              {attente.map((p) => (
                <div key={p.cle} className="pieces-auto-fichier attente">
                  <Icone type={p.fichier?.type} />
                  <div className="pieces-auto-infos">
                    <button type="button" className="pieces-auto-nom lien" title={`Consulter ${p.nom}`} onClick={() => consulterEnAttente(p)}>{p.nom}</button>
                    <span className="pieces-auto-detail">{taille(p.fichier?.size)} · jointe à l’enregistrement</span>
                  </div>
                  <div className="pieces-auto-actions">
                    <button type="button" className="btn btn-secondary" onClick={() => consulterEnAttente(p)} title="Consulter">
                      <Eye size={14} aria-hidden="true" />
                    </button>
                    {!lectureSeule && (
                      <button type="button" className="btn btn-secondary" title="Retirer"
                        onClick={() => setEnAttente?.((liste) => liste.filter((x) => x.cle !== p.cle))}>
                        <Trash2 size={14} aria-hidden="true" />
                      </button>
                    )}
                  </div>
                </div>
              ))}
              {travail && (
                <div className="pieces-auto-travail" role="status">
                  <Loader2 size={14} className="spin" aria-hidden="true" />
                  <span>{travail.etape === 'envoi' ? 'Enregistrement…' : `Lecture ${Math.round((travail.progression || 0) * 100)} %`}</span>
                  <span className="pieces-auto-barre"><span style={{ width: `${Math.round((travail.progression || 0) * 100)}%` }} /></span>
                </div>
              )}
              {bilan && (
                <div className="pieces-auto-bilan">
                  {bilan.appliques.length > 0 && (
                    <div className="pieces-auto-lus">
                      {bilan.appliques.map((a) => (
                        <span key={a.libelle} title={a.libelle}><Check size={12} aria-hidden="true" /> {a.libelle} : {a.valeur}</span>
                      ))}
                    </div>
                  )}
                  {bilan.differents.map((ecart) => (
                    <div key={ecart.libelle} className="pieces-auto-ecart">
                      <span>{ecart.libelle} : <strong>{ecart.lu}</strong> (saisi : {ecart.actuel || '-'})</span>
                      <button type="button" className="btn btn-secondary" onClick={() => remplacer(cle, ecart)}>Remplacer</button>
                    </div>
                  ))}
                  {bilan.alertes.map((alerte) => (
                    <div key={alerte} className="pieces-auto-alerte"><AlertTriangle size={14} aria-hidden="true" /> {alerte}</div>
                  ))}
                  {bilan.rien && !bilan.appliques.length && !bilan.differents.length && (
                    <div className="pieces-auto-vide">{bilan.echec ? 'Lecture impossible' : 'Aucun champ lu'}</div>
                  )}
                </div>
              )}
            </div>
          );
        })}
      </div>
      <FenetrePieceJointe
        type="auto"
        id={consulte?.Id}
        fiche={consulte ? { Presente: true, Nom: consulte.Nom, Taille: consulte.Taille, Date: consulte.Date,
          Disponible: consulte.Disponible, Affichable: consulte.Affichable, Type: consulte.TypeFichier } : null}
        isOpen={Boolean(consulte)}
        onClose={() => setConsulte(null)}
        charger={() => (consulte.local
          ? Promise.resolve(consulte.fichier.type ? consulte.fichier : new Blob([consulte.fichier], { type: consulte.TypeFichier }))
          : documentsAutoApi.fichier(consulte.Id))}
        telecharger={() => (consulte.local
          ? Promise.resolve(enregistrerFichier(consulte.fichier, consulte.Nom))
          : documentsAutoApi.telecharger(consulte.Id, consulte.Nom))
          .catch(() => toastError(`« ${consulte.Nom} » n'a pas pu être téléchargé.`))}
      />
    </section>
  );
};

/** Flotte, fiche du contrat : véhicules du contrat avec leurs pièces ; le véhicule choisi montre les siennes, à consulter ou compléter.
    Une pièce rattachée à une immatriculation absente du contrat (véhicule retiré du devis) reste accessible. */
export const PiecesFlotteAuto = ({ cible }) => {
  const [etat, setEtat] = useState({ chargement: true, vehicules: [], documents: [], erreur: '' });
  const [choisi, setChoisi] = useState('');
  const charger = useCallback(async () => {
    try {
      const reponse = await documentsAutoApi.lister({ contrat: cible?.contrat, devis: cible?.devis });
      const vehicules = reponse.Vehicules || [];
      const documents = reponse.Documents || [];
      const connus = new Set(vehicules.map((v) => v.Vehicule));
      const autres = [...new Set(documents.map((d) => d.Vehicule).filter((v) => v && !connus.has(v)))]
        .map((v) => ({ Vehicule: v, Immatriculation: v }));
      const tous = [...vehicules, ...autres];
      setEtat({ chargement: false, vehicules: tous, documents, erreur: '' });
      setChoisi((actuel) => (tous.some((v) => v.Vehicule === actuel) ? actuel : tous[0]?.Vehicule || ''));
    } catch (e) {
      setEtat({ chargement: false, vehicules: [], documents: [], erreur: e?.response?.status === 503 ? messageErreur(e) : 'Pièces indisponibles pour le moment.' });
    }
  }, [cible?.contrat, cible?.devis]);
  useEffect(() => { charger(); }, [charger]);
  const vehicule = etat.vehicules.find((v) => v.Vehicule === choisi);
  return (
    <div className="pieces-flotte">
      {etat.chargement && <div className="pieces-auto-travail" role="status"><Loader2 size={14} className="spin" aria-hidden="true" /> Chargement…</div>}
      {etat.erreur && <div className="pieces-auto-alerte"><AlertTriangle size={14} aria-hidden="true" /> {etat.erreur}</div>}
      {!etat.chargement && !etat.erreur && !etat.vehicules.length && <div className="pieces-auto-vide">Aucun véhicule</div>}
      {etat.vehicules.length > 0 && (
        <div className="pieces-flotte-vehicules" role="tablist" aria-label="Véhicules de la flotte">
          {etat.vehicules.map((v) => {
            const nombre = etat.documents.filter((d) => d.Vehicule === v.Vehicule).length;
            return (
              <button key={v.Vehicule} type="button" role="tab" aria-selected={choisi === v.Vehicule}
                className={`pieces-flotte-vehicule${choisi === v.Vehicule ? ' actif' : ''}`} onClick={() => setChoisi(v.Vehicule)}>
                <span>{v.Immatriculation}</span>
                <span className="pieces-auto-detail">{nombre ? `${nombre} pièce${nombre > 1 ? 's' : ''}` : 'Aucune pièce'}</span>
              </button>
            );
          })}
        </div>
      )}
      {vehicule && (
        <PiecesVehiculeAuto key={vehicule.Vehicule} cible={{ ...cible, vehicule: vehicule.Vehicule }}
          titre={`Pièces du véhicule ${vehicule.Immatriculation}`} onModification={charger} />
      )}
    </div>
  );
};

export default PiecesVehiculeAuto;
