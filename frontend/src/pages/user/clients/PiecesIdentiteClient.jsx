import React, { useCallback, useEffect, useRef, useState } from 'react';
import { AlertTriangle, Check, Eye, FileText, IdCard, Loader2, Plus, Trash2 } from 'lucide-react';

import { enregistrerFichier, piecesIdentiteApi } from '../../../api/endpoints';
import { FenetrePieceJointe } from '../../../components/common/PieceJointe';
import { useToast } from '../../../context/ToastContext';
import { formatDate } from '../../../utils/dateUtils';
import { confirmer } from '../../../utils/dialogue';
import { carteExpiree, donneesCarte, lireCarteIdentite } from '../../../utils/lectureCarteIdentite';
import { sansAccents } from '../../../utils/lectureDocumentsAuto';
import { allegerPhoto } from '../quotes/PiecesVehiculeAuto';

/* =========================================================================
   CARTE D'IDENTITÉ DU CLIENT (demandes du 2026-12-17)
   « Permettre le chargement de sa carte d'identité pour remplir les champs concernés [...] la carte téléversée doit être visible
   après enregistrement » ; « à la création du client on doit téléverser la carte d'identité ». Le 2026-12-18 : « la carte d'identité
   pour la création du client ne doit pas être bloquant » : carte facultative.
   Chaque fichier (recto, verso) est lu dans le navigateur (utils/ocrDocuments.js, utils/lectureCarteIdentite.js) : les champs lus
   remplissent la fiche (onLecture, voir lectureVersFiche) et la carte s'affiche en vignette.
   idClient : fiche enregistrée, fichiers envoyés aussitôt ; sans idClient (création), ils attendent l'enregistrement de la fiche
   (enAttente, puis envoyerCartesEnAttente). onOccupe(vrai) pendant une lecture : la création attend sa fin.
   ========================================================================= */

const TAILLE_MAX = 10 * 1024 * 1024;
const ACCEPTES = 'image/jpeg,image/png,application/pdf,.jpg,.jpeg,.png,.pdf';
const TYPES_AFFICHABLES = /^(image\/(jpeg|png)|application\/pdf)$/;

export const LIBELLES_CARTE = {
  numero: 'N° de la carte', nom: 'Nom', prenoms: 'Prénoms', dateNaissance: 'Date de naissance', lieuNaissance: 'Lieu de naissance',
  sexe: 'Sexe', profession: 'Profession', civilite: 'Civilité', dateExpiration: 'Valable jusqu’au', nationalite: 'Nationalité',
};

const formatAccepte = (fichier) => TYPES_AFFICHABLES.test(fichier.type || '')
  || (!fichier.type && /\.(jpe?g|png|pdf)$/i.test(fichier.name || ''));
const typeParExtension = (nom) => ({ jpg: 'image/jpeg', jpeg: 'image/jpeg', png: 'image/png', pdf: 'application/pdf' })[
  String(nom || '').toLowerCase().split('.').pop()] || '';
const typeDuFichier = (fichier) => fichier?.type || typeParExtension(fichier?.name);
const estImage = (type) => /^image\//.test(type || '');

const taille = (octets) => {
  const n = Number(octets) || 0;
  if (n >= 1024 * 1024) return `${(n / (1024 * 1024)).toLocaleString('fr-FR', { maximumFractionDigits: 1 })} Mo`;
  return `${Math.max(1, Math.round(n / 1024)).toLocaleString('fr-FR')} Ko`;
};

const messageErreur = (e) => e?.response?.data?.detail || e?.response?.data?.erreur || e?.message || 'erreur inconnue';

/** Valeur lue, telle qu'affichée. */
export const valeurCarte = (cle, valeur) => {
  if (valeur === null || valeur === undefined || valeur === '') return '';
  if (/^date/.test(cle) && /^\d{4}-\d{2}-\d{2}$/.test(String(valeur))) return formatDate(valeur);
  if (cle === 'sexe') return { M: 'Masculin', F: 'Féminin' }[valeur] || String(valeur);
  return String(valeur);
};

const normaliser = (v) => sansAccents(String(v ?? '')).toUpperCase().replace(/[^A-Z0-9]/g, '');

/**
 * Champs lus sur la carte reportés sur la fiche client (champs nom, prenom, CniPat, DateNaissance, LieuNaissance, IdQualite,
 * IdProfession des trois écrans de la fiche). Un champ vide, ou encore à sa valeur de départ à la création, est rempli ; un champ
 * saisi autrement est proposé au remplacement. Rend le bilan affiché sous la carte.
 */
export function lectureVersFiche({ lecture, fiche, setFiche, qualites = [], professions = [], nouveau = false }) {
  const champs = lecture?.champs || {};
  const bilan = { appliques: [], differents: [], alertes: [] };
  const proposer = (cle, lu, champ, { depart = '', affiche = valeurCarte(cle, lu), afficheActuel, valeur = lu, egal } = {}) => {
    if (lu === undefined || lu === null || lu === '') return;
    const actuel = fiche?.[champ];
    const libelle = LIBELLES_CARTE[cle] || cle;
    const appliquer = () => setFiche((f) => ({ ...f, [champ]: valeur }));
    const identique = egal ? egal(actuel) : normaliser(actuel) === normaliser(valeur);
    if (identique) {
      bilan.appliques.push({ libelle, valeur: affiche });
    } else if (actuel === '' || actuel === null || actuel === undefined || (nouveau && actuel === depart)) {
      appliquer();
      bilan.appliques.push({ libelle, valeur: affiche });
    } else {
      bilan.differents.push({ libelle, lu: affiche, actuel: afficheActuel ?? String(actuel ?? ''), appliquer });
    }
  };
  proposer('nom', champs.nom, 'nom');
  proposer('prenoms', champs.prenoms, 'prenom');
  proposer('numero', champs.numero, 'CniPat');
  proposer('dateNaissance', champs.dateNaissance, 'DateNaissance', {
    afficheActuel: fiche?.DateNaissance ? formatDate(fiche.DateNaissance) : '',
    egal: (actuel) => String(actuel || '').slice(0, 10) === champs.dateNaissance,
  });
  proposer('lieuNaissance', champs.lieuNaissance, 'LieuNaissance');
  if (champs.sexe === 'M' || champs.sexe === 'F') {
    // Femme : Madame, sauf Mademoiselle déjà choisie
    const actuel = Number(fiche?.IdQualite) || 0;
    const cible = champs.sexe === 'M' ? 1 : (actuel === 3 ? 3 : 2);
    const libelleQualite = (id) => qualites.find((q) => Number(q.IdQualite) === Number(id))?.Libelle || '';
    proposer('civilite', cible, 'IdQualite', {
      depart: 1, affiche: libelleQualite(cible) || valeurCarte('sexe', champs.sexe), afficheActuel: libelleQualite(actuel),
      egal: (valeurActuelle) => Number(valeurActuelle) === cible,
    });
  }
  if (champs.profession) {
    const trouvee = professions.find((p) => normaliser(p.Libelle) === normaliser(champs.profession));
    if (trouvee) {
      proposer('profession', trouvee.IdProfession, 'IdProfession', {
        affiche: trouvee.Libelle,
        afficheActuel: professions.find((p) => Number(p.IdProfession) === Number(fiche?.IdProfession))?.Libelle || '',
        egal: (actuel) => Number(actuel) === Number(trouvee.IdProfession),
      });
    }
  }
  if (carteExpiree(lecture?.infos?.dateExpiration)) {
    bilan.alertes.push(`Carte expirée le ${formatDate(lecture.infos.dateExpiration)}`);
  }
  return bilan;
}

/** Cartes gardées en attente de l'enregistrement de la fiche, envoyées une à une ; rend celles qui n'ont pas pu l'être. */
export async function envoyerCartesEnAttente(idClient, cartes) {
  const echecs = [];
  for (const carte of cartes || []) {
    try {
      await piecesIdentiteApi.ajouter(idClient, carte.fichier, carte.donnees);
    } catch (e) {
      echecs.push({ ...carte, erreur: messageErreur(e) });
    }
  }
  return echecs;
}

/** Bilan d'une lecture sans fiche à remplir : les champs lus, tels quels. */
const bilanSimple = (lecture) => ({
  appliques: Object.entries({ ...(lecture?.champs || {}), ...(lecture?.infos || {}) })
    .filter(([cle]) => LIBELLES_CARTE[cle])
    .map(([cle, valeur]) => ({ libelle: LIBELLES_CARTE[cle], valeur: valeurCarte(cle, valeur) })),
  differents: [],
  alertes: carteExpiree(lecture?.infos?.dateExpiration) ? [`Carte expirée le ${formatDate(lecture.infos.dateExpiration)}`] : [],
});

const fusionnerBilans = (avant, apres) => {
  if (!avant) return apres;
  const libelles = new Set([...apres.appliques.map((a) => a.libelle), ...apres.differents.map((d) => d.libelle)]);
  return {
    appliques: [...avant.appliques.filter((a) => !libelles.has(a.libelle)), ...apres.appliques],
    differents: [...avant.differents.filter((d) => !libelles.has(d.libelle)), ...apres.differents],
    alertes: [...new Set([...avant.alertes, ...apres.alertes])],
    rien: avant.rien && apres.rien,
    echec: apres.echec,
  };
};

/** Vignette d'un fichier : la photo elle-même, chargée à l'affichage ; un PDF montre son icône. */
const Vignette = ({ charger, type, nom, details, alerte, valable, onConsulter, onRetirer, attente }) => {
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
      <button type="button" className="carte-id-apercu" onClick={onConsulter} title={`Consulter ${nom}`}>
        {url
          ? <img src={url} alt={`Carte d'identité : ${nom}`} />
          : image && !absente ? <Loader2 size={20} className="spin" aria-hidden="true" /> : <FileText size={28} aria-hidden="true" />}
      </button>
      <div className="carte-id-legende">
        <span className="pieces-auto-nom" title={nom}>{nom}</span>
        <span className="pieces-auto-detail">{details}</span>
        {alerte && <span className="pieces-auto-echue"><AlertTriangle size={12} aria-hidden="true" /> {alerte}</span>}
        {!alerte && valable && <span className="pieces-auto-detail">{valable}</span>}
      </div>
      <div className="pieces-auto-actions">
        <button type="button" className="btn btn-secondary" onClick={onConsulter} title="Consulter">
          <Eye size={14} aria-hidden="true" />
        </button>
        {onRetirer && (
          <button type="button" className="btn btn-secondary" onClick={onRetirer} title="Retirer">
            <Trash2 size={14} aria-hidden="true" />
          </button>
        )}
      </div>
    </div>
  );
};

export const PiecesIdentiteClient = ({
  idClient = null, enAttente = [], setEnAttente, onLecture, peutAjouter = false, obligatoire = false,
  titre = 'Carte d’identité', onOccupe,
}) => {
  const { error: toastError } = useToast();
  const [documents, setDocuments] = useState([]);
  const [chargement, setChargement] = useState(Boolean(idClient));
  const [indisponible, setIndisponible] = useState('');
  const [travail, setTravail] = useState(null);
  const [bilan, setBilan] = useState(null);
  const [consulte, setConsulte] = useState(null);
  const enFile = useRef(Promise.resolve());
  const enCours = useRef(0);
  const onLectureRef = useRef(onLecture);
  onLectureRef.current = onLecture;
  const onOccupeRef = useRef(onOccupe);
  onOccupeRef.current = onOccupe;
  const idClientRef = useRef(idClient);
  idClientRef.current = idClient;

  const recharger = useCallback(async () => {
    const id = idClientRef.current;
    if (!id) { setDocuments([]); setChargement(false); return; }
    try {
      const reponse = await piecesIdentiteApi.lister(id);
      setDocuments(reponse.Documents || []);
      setIndisponible('');
    } catch (e) {
      setDocuments([]);
      setIndisponible(e?.response?.status === 503 ? messageErreur(e) : 'Carte d’identité indisponible pour le moment.');
    } finally {
      setChargement(false);
    }
  }, []);

  useEffect(() => { recharger(); }, [idClient, recharger]);

  const occuper = (delta) => {
    enCours.current += delta;
    onOccupeRef.current?.(enCours.current > 0);
  };

  const traiter = (fichier) => {
    occuper(1);
    enFile.current = enFile.current.then(async () => {
      setTravail({ nom: fichier.name, progression: 0, etape: 'lecture' });
      let lecture = null;
      try {
        const { lireTextes } = await import('../../../utils/ocrDocuments');
        const textes = await lireTextes(fichier, {
          complete: true,
          progression: (p) => setTravail((t) => (t ? { ...t, progression: p } : t)),
        });
        lecture = lireCarteIdentite(textes);
        const rien = !Object.keys(lecture.champs || {}).length && !Object.keys(lecture.infos || {}).length;
        const lu = onLectureRef.current?.(lecture) || bilanSimple(lecture);
        setBilan((b) => fusionnerBilans(b, { appliques: [], differents: [], alertes: [], ...lu, rien }));
      } catch (e) {
        console.warn(`Lecture de la carte « ${fichier.name} » impossible`, e);
        setBilan((b) => fusionnerBilans(b, { appliques: [], differents: [], alertes: [], rien: true, echec: true }));
      }
      try {
        const donnees = donneesCarte(lecture);
        const aEnvoyer = await allegerPhoto(fichier).catch(() => fichier);
        const id = idClientRef.current;
        if (id) {
          setTravail((t) => ({ ...t, etape: 'envoi' }));
          try {
            await piecesIdentiteApi.ajouter(id, aEnvoyer, donnees);
            await recharger();
          } catch (e) {
            toastError(`Carte « ${fichier.name} » non enregistrée : ${messageErreur(e)}.`);
          }
        } else {
          setEnAttente?.((liste) => [...liste, { cle: `${Date.now()}-${liste.length}`, fichier: aEnvoyer, donnees, nom: fichier.name }]);
        }
      } finally {
        setTravail(null);
        occuper(-1);
      }
    });
  };

  const choisir = (event) => {
    const fichiers = Array.from(event.target.files || []);
    event.target.value = '';
    for (const fichier of fichiers) {
      if (!formatAccepte(fichier)) { toastError(`« ${fichier.name} » : photo (JPEG ou PNG) ou PDF uniquement.`); continue; }
      if (typeDuFichier(fichier) === 'application/pdf' && fichier.size > TAILLE_MAX) { toastError(`« ${fichier.name} » : 10 Mo au plus.`); continue; }
      traiter(fichier);
    }
  };

  const retirer = async (document) => {
    const ok = await confirmer({
      titre: 'Retirer la carte',
      message: `Retirer « ${document.Nom} » de la fiche du client ?`,
      confirmer: 'Retirer', ton: 'danger',
    });
    if (!ok) return;
    try {
      await piecesIdentiteApi.retirer(document.Id);
      await recharger();
    } catch (e) {
      toastError(`La carte n'a pas été retirée : ${messageErreur(e)}.`);
    }
  };

  const remplacer = (ecart) => {
    ecart.appliquer();
    setBilan((b) => (b ? { ...b, differents: b.differents.filter((d) => d !== ecart), appliques: [...b.appliques, { libelle: ecart.libelle, valeur: ecart.lu }] } : b));
  };

  const consulterEnAttente = (carte) => {
    const type = typeDuFichier(carte.fichier);
    setConsulte({ local: true, Id: `attente-${carte.cle}`, Nom: carte.nom, Taille: carte.fichier?.size, TypeFichier: type,
      Disponible: true, Affichable: TYPES_AFFICHABLES.test(type), fichier: carte.fichier });
  };

  const validite = (donnees) => {
    const fin = donnees?.dateExpiration;
    if (!/^\d{4}-\d{2}-\d{2}$/.test(fin || '')) return {};
    return carteExpiree(fin) ? { alerte: `Expirée le ${formatDate(fin)}` } : { valable: `Valable jusqu’au ${formatDate(fin)}` };
  };

  const vide = !documents.length && !enAttente.length && !travail;
  const manquante = obligatoire && vide;

  return (
    <section className={`carte-id${manquante ? ' manquante' : ''}`} aria-label={titre}>
      <div className="carte-id-entete">
        <h4 className="carte-id-titre"><IdCard size={16} aria-hidden="true" /> {titre}{obligatoire ? ' *' : ''}</h4>
        {peutAjouter && !indisponible && (
          <label className="btn btn-secondary pieces-auto-ajout" title="Photo (JPEG, PNG) ou PDF, recto et verso">
            <Plus size={14} aria-hidden="true" /> Ajouter
            <input type="file" accept={ACCEPTES} multiple onChange={choisir} />
          </label>
        )}
      </div>
      {indisponible && <div className="pieces-auto-alerte"><AlertTriangle size={14} aria-hidden="true" /> {indisponible}</div>}
      {chargement && <div className="pieces-auto-travail" role="status"><Loader2 size={14} className="spin" aria-hidden="true" /> Chargement…</div>}
      {!chargement && vide && !indisponible && <div className="pieces-auto-vide">Aucune carte</div>}
      {(documents.length > 0 || enAttente.length > 0) && (
        <div className="carte-id-grille">
          {documents.map((d) => (
            <Vignette key={d.Id} type={d.TypeFichier} nom={d.Nom}
              charger={() => (d.Disponible ? piecesIdentiteApi.fichier(d.Id) : null)}
              details={[taille(d.Taille), d.Date && formatDate(d.Date), d.Operateur].filter(Boolean).join(' · ')}
              {...validite(d.Donnees)}
              onConsulter={() => setConsulte(d)}
              onRetirer={peutAjouter ? () => retirer(d) : null} />
          ))}
          {enAttente.map((carte) => (
            <Vignette key={carte.cle} attente type={typeDuFichier(carte.fichier)} nom={carte.nom} charger={() => carte.fichier}
              details={`${taille(carte.fichier?.size)} · jointe à l’enregistrement`}
              {...validite(carte.donnees)}
              onConsulter={() => consulterEnAttente(carte)}
              onRetirer={() => setEnAttente?.((liste) => liste.filter((x) => x.cle !== carte.cle))} />
          ))}
        </div>
      )}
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
              <button type="button" className="btn btn-secondary" onClick={() => remplacer(ecart)}>Remplacer</button>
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
      <FenetrePieceJointe
        type="client"
        id={consulte?.Id}
        fiche={consulte ? { Presente: true, Nom: consulte.Nom, Taille: consulte.Taille, Date: consulte.Date,
          Disponible: consulte.Disponible, Affichable: consulte.Affichable, Type: consulte.TypeFichier } : null}
        isOpen={Boolean(consulte)}
        onClose={() => setConsulte(null)}
        charger={() => (consulte.local
          ? Promise.resolve(consulte.fichier.type ? consulte.fichier : new Blob([consulte.fichier], { type: consulte.TypeFichier }))
          : piecesIdentiteApi.fichier(consulte.Id))}
        telecharger={() => (consulte.local
          ? Promise.resolve(enregistrerFichier(consulte.fichier, consulte.Nom))
          : piecesIdentiteApi.telecharger(consulte.Id, consulte.Nom))
          .catch(() => toastError(`« ${consulte.Nom} » n'a pas pu être téléchargé.`))}
      />
    </section>
  );
};

export default PiecesIdentiteClient;
