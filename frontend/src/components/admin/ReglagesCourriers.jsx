import React, { useEffect, useState } from 'react';
import { Eye, Loader2, Mail } from 'lucide-react';
import { SectionParametrage } from './EnTeteParametrage';
import { LigneParametre } from './LigneParametre';
import { parametrageApi } from '../../api/endpoints';
import { messageErreurApi } from '../../utils/financeUtils';
import { ouvrirApercuImpression } from '../../utils/apercuImpression';
import { aideTextesCourrier, avisEcheanceHtml, champsCourrier, courrierHtml } from '../../utils/courrierRenouvellement';

/* =========================================================================
   RÉGLAGES DES COURRIERS DE RENOUVELLEMENT (demande du 2026-12-01 : « tous ces courriers doivent être modifiables depuis
   l'admin ») : Oreole Santé, MINENE, autres branches. Un réglage pas encore enregistré en base s'affiche avec son texte
   d'origine et se crée à son premier enregistrement (configuration_api/parametrage_courriers.py).
   Utilisé par la page Administration > Courriers de renouvellement et par les onglets des Réglages Oreole Santé et MINENE.
   ========================================================================= */

// Aperçu avec un client fictif, un renouvellement au 1er janvier prochain (paragraphes de fin d'année compris)
const CLIENT_EXEMPLE = { Nom: 'NOM DU CLIENT', Civilite: 'Monsieur', Morale: false, Ville: 'Abidjan', Adresse: '' };
const apercu = (modele) => {
  const textes = Object.fromEntries(modele.Champs.map((c) => [c.Champ, c.Type === 'entier' ? Number(c.Valeur) : c.Valeur]));
  const annee = new Date().getFullYear() + 1;
  const champs = champsCourrier({
    dateEffet: `${annee}-01-01`, delai: textes.DelaiConsommations, moisDepenses: textes.MoisDepenses, souscripteur: CLIENT_EXEMPLE,
  });
  const exemple = (numero, branche, prime) => ({
    NumeroPolice: numero, Branche: branche, Compagnie: 'COMPAGNIE', Assure: CLIENT_EXEMPLE.Nom,
    DateEffet: `${annee - 1}-01-01`, DateExpiration: `${annee - 1}-12-31`, PrimeTtc: prime,
  });
  const divers = modele.Code === 'divers';
  const fenetre = ouvrirApercuImpression();
  fenetre.document.open();
  fenetre.document.write(courrierHtml({
    titre: `Aperçu : courrier de renouvellement ${modele.Titre}`, textes, champs, souscripteur: CLIENT_EXEMPLE,
    pourCompte: divers ? CLIENT_EXEMPLE.Nom : `Famille ${CLIENT_EXEMPLE.Nom}`,
    annexes: divers ? avisEcheanceHtml({
      contrats: [exemple('POLICE 1', 'AUTOMOBILE', 250000), exemple('POLICE 2', 'MULTIRISQUES HABITATION', 85000)],
      textes, champs, souscripteur: CLIENT_EXEMPLE,
    }) : '',
  }));
  fenetre.document.close();
};

/** modeles : codes des courriers affichés (oreole, minene, divers), tous par défaut. */
export const ReglagesCourriers = ({ modeles: codes = null }) => {
  const [donnees, setDonnees] = useState(null);
  const [erreur, setErreur] = useState('');

  useEffect(() => {
    let actif = true;
    parametrageApi.courriers()
      .then((d) => { if (actif) setDonnees(d.Modeles || []); })
      .catch((err) => { if (actif) setErreur(messageErreurApi(err)); });
    return () => { actif = false; };
  }, []);

  const remplacer = (p) => setDonnees((liste) => liste.map((m) => ({
    ...m, Champs: m.Champs.map((c) => (c.Cle === p.Cle ? { ...c, ...p } : c)),
  })));

  if (erreur) return <p style={{ color: '#f87171' }}>Courriers non chargés : {erreur}</p>;
  if (!donnees) return <div style={{ color: 'var(--text-muted)' }}><Loader2 size={15} className="spin" /> Chargement…</div>;
  return donnees.filter((m) => !codes || codes.includes(m.Code)).map((m) => (
    <SectionParametrage key={m.Code} icone={Mail} titre={`Courrier de renouvellement : ${m.Titre}`}
      description={`${m.Description} ${aideTextesCourrier(m.Code !== 'divers')}`}
      actions={(
        <button type="button" className="btn btn-secondary" onClick={() => apercu(m)} style={{ display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
          <Eye size={15} /> Aperçu
        </button>
      )}>
      {m.Champs.map((p) => (
        <LigneParametre key={p.Cle} parametre={p} lignes={['Corps', 'FinAnnee'].includes(p.Champ) ? 6 : 3}
          modifier={parametrageApi.modifierCourrier} retablir={parametrageApi.retablirCourrier} onEnregistre={remplacer} />
      ))}
    </SectionParametrage>
  ));
};

export default ReglagesCourriers;
