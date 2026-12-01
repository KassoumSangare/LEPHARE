import React from 'react';
import { Building2, Car, CheckCircle2, Eye, FileText, HeartHandshake, HeartPulse, Home, Layers, Pencil, Plane, Shield, Ship, Trash2, UserPlus } from 'lucide-react';
import { PanneauLateral } from '../../../components/common/PanneauLateral';
import { StatusBadge } from '../../../components/common/StatusBadge';
import { BarreRepartition, LegendeRepartition, PRODUITS } from './oreole/oreoleCommun';

/* =========================================================================
   APERÇU D'UN DEVIS DU REGISTRE (demande du 2026-11-30 : « trouve un moyen moderne pour la lecture des devis et le devis
   de Oreole Santé ; souvent les utilisateurs confondent ») : panneau latéral, l'essentiel d'un coup d'œil (prime, période,
   statut, compagnie), puis le détail et les impressions. Un package Oreole Santé se lit comme UN devis : ses trois polices
   (Santé, IA, AFA), leurs compagnies et leurs primes, et un seul bouton pour l'ouvrir dans sa branche.
   ========================================================================= */

const BRANCHES = {
  AUTO: [Car, 'Automobile', '#3b82f6'], VOYAGE: [Plane, 'Voyage', '#60a5fa'], TRANSPORT: [Ship, 'Transport', '#38bdf8'],
  MRH: [Home, 'Multirisque Habitation', '#f59e0b'], SANTE: [HeartPulse, 'Santé', '#10b981'], VIE: [HeartHandshake, 'Vie', '#a855f7'],
  IA: [UserPlus, 'Individuelle Accidents', '#f97316'], RC: [Shield, 'Responsabilité civile', '#64748b'], MRP: [Building2, 'Multirisque Professionnelle', '#eab308'],
  DOMMAGES: [Layers, 'Dommages', '#ef4444'],
};
const ACTES = { AFN: 'Affaire nouvelle', REN: 'Renouvellement', INC: 'Incorporation' };

const f = (v) => `${Math.round(Number(v) || 0).toLocaleString('fr-FR')} F`;
const jour = (v) => (v ? new Date(`${String(v).slice(0, 10)}T00:00:00`) : null);
const dateFr = (v) => (v ? String(v).slice(0, 10).split('-').reverse().join('/') : '-');

// Échéance du devis lue d'un mot : expiré depuis, expire aujourd'hui, ou jours restants
const echeance = (expiration) => {
  const fin = jour(expiration);
  if (!fin) return null;
  const aujourdhui = jour(new Date().toISOString());
  const jours = Math.round((fin - aujourdhui) / 86400000);
  if (jours < 0) return { texte: `expiré depuis ${-jours} jour${-jours > 1 ? 's' : ''}`, couleur: '#ef4444' };
  if (jours === 0) return { texte: 'expire aujourd’hui', couleur: '#f59e0b' };
  return { texte: `${jours} jour${jours > 1 ? 's' : ''} pour le confirmer`, couleur: jours <= 7 ? '#f59e0b' : 'var(--text-secondary)' };
};

const statutDevis = (devis, expire) => {
  if (devis.archive) return ['Archivé', 'slate'];
  if (devis.confirme || /confirm|contrat/i.test(devis.statut || '')) return ['Confirmé', 'emerald'];
  if (devis.devis_consolide) return ['Consolidé', 'blue'];
  if (expire) return ['Expiré', 'red'];
  return ['À confirmer', 'amber'];
};

const Chiffre = ({ libelle, valeur, principal, aide, couleurAide }) => (
  <div className={`apercu-chiffre${principal ? ' principal' : ''}`}>
    <span>{libelle}</span>
    <strong>{valeur}</strong>
    {aide && <small style={{ color: couleurAide || 'var(--text-secondary)', fontSize: '0.75rem' }}>{aide}</small>}
  </div>
);

/**
 * devis : ligne du registre (normalizeDevis), avec oreole (package) et oreolePart ('Sante', 'IA', 'AFA') pour un devis d'un
 * package Oreole Santé ; branche : onglet du produit (AUTO, SANTE…). Actions fournies par le registre.
 * onSupprimer (droit devis.delete) : suppression définitive, comme depuis la fiche d'un contrat (demande du 2026-12-01).
 */
export const ApercuDevis = ({ devis, branche, onClose, onDetail, onModifier, onConfirmer, onOuvrirPackage, onSupprimer, peutModifier, peutConfirmer, peutSupprimer }) => {
  const ouvert = Boolean(devis);
  const d = devis || {};
  const pkg = d.oreole;
  const partSeule = pkg && d.oreolePart && d.oreolePart !== 'Sante';
  const ech = echeance(pkg?.DateExpiration || d.date_expiration);
  const [libelleStatut, couleurStatut] = statutDevis(d, ech && ech.couleur === '#ef4444');
  const [IconeBranche, libelleBranche, couleurBranche] = BRANCHES[branche] || [FileText, d.branche || 'Devis', 'var(--accent-blue)'];
  const confirmable = peutConfirmer && !d.archive && !d.confirme && !d.devis_consolide;
  // Devis non confirmé : un devis confirmé part avec son contrat, depuis la fiche du contrat
  const supprimable = peutSupprimer && onSupprimer && !d.confirme && !pkg?.Confirme;
  const boutonSupprimer = supprimable && (
    <button type="button" className="btn btn-danger" onClick={onSupprimer} title={pkg ? 'Supprimer définitivement le package (ses 3 devis)' : 'Supprimer définitivement ce devis'}
      style={{ display: 'flex', alignItems: 'center', gap: '0.4rem', marginRight: 'auto' }}>
      <Trash2 size={15} /> Supprimer
    </button>
  );

  const piedPackage = pkg && (
    <>
      {boutonSupprimer}
      {confirmable && !pkg.Confirme && (
        <button type="button" className="btn btn-secondary" onClick={onConfirmer} style={{ display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
          <CheckCircle2 size={15} /> Confirmer les 3 polices
        </button>
      )}
      <button type="button" className="btn btn-primary" onClick={onOuvrirPackage} style={{ display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
        <HeartPulse size={15} /> Ouvrir le package
      </button>
    </>
  );
  const piedDevis = (
    <>
      {boutonSupprimer}
      {confirmable && (
        <button type="button" className="btn btn-secondary" onClick={onConfirmer} style={{ display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
          <CheckCircle2 size={15} /> Confirmer
        </button>
      )}
      {peutModifier && (
        <button type="button" className="btn btn-secondary" onClick={onModifier} style={{ display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
          <Pencil size={15} /> Modifier
        </button>
      )}
      <button type="button" className="btn btn-primary" onClick={onDetail} style={{ display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
        <Eye size={15} /> Détail et impressions
      </button>
    </>
  );

  return (
    <PanneauLateral
      isOpen={ouvert}
      onClose={onClose}
      icone={pkg ? HeartPulse : IconeBranche}
      couleur={pkg ? PRODUITS.Sante.couleur : couleurBranche}
      titre={pkg ? 'Package Oreole Santé' : `Devis ${d.numerodevis || ''}`}
      sousTitre={`${pkg ? `${Object.keys(pkg.Produits).length} polices liées` : libelleBranche} · ${d.client_nom || d.nomcomplet || 'Client inconnu'}`}
      pied={pkg ? piedPackage : piedDevis}
    >
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.4rem', alignItems: 'center' }}>
        <StatusBadge label={libelleStatut} color={couleurStatut} />
        {pkg && <span className="badge-package-oreole"><HeartPulse size={11} /> {ACTES[pkg.Acte] || pkg.Acte}</span>}
        {!pkg && d.avenant && <span style={{ fontSize: '0.78rem', color: 'var(--text-secondary)' }}>{d.avenant}</span>}
      </div>

      {partSeule && (
        <div style={{ padding: '0.7rem 0.85rem', borderRadius: 10, border: `1px solid ${PRODUITS[d.oreolePart].couleur}`, fontSize: '0.86rem' }}>
          Ce devis <strong>{d.numerodevis}</strong> est la part <strong>{PRODUITS[d.oreolePart].long}</strong> du package ci-dessous : il se lit,
          se modifie et se confirme avec lui.
        </div>
      )}

      <div className="apercu-chiffres">
        <Chiffre principal libelle={pkg ? 'Cotisation du package' : 'Prime TTC'} valeur={f(pkg ? pkg.PrimeTtc : d.prime_totale)}
          aide={pkg ? undefined : `dont prime nette ${f(d.prime_nette)}`} />
        <Chiffre libelle="Période" valeur={`${dateFr(pkg?.DateEffet || d.date_effet)} au ${dateFr(pkg?.DateExpiration || d.date_expiration)}`}
          aide={!d.confirme && ech ? ech.texte : undefined} couleurAide={ech?.couleur} />
        {pkg
          ? <Chiffre libelle="Effectif" valeur={`${pkg.Familles} famille${pkg.Familles > 1 ? 's' : ''}`} aide={`${pkg.Personnes} personne${pkg.Personnes > 1 ? 's' : ''}`} />
          : <Chiffre libelle="Compagnie" valeur={d.compagnie || '-'} />}
        {!pkg && <Chiffre libelle="Émission" valeur={dateFr(d.date_emission)} />}
      </div>

      {pkg ? (
        <section className="apercu-section">
          <h3>Polices du package</h3>
          {['Sante', 'IA', 'AFA'].filter((p) => pkg.Produits[p]).map((p) => {
            const police = pkg.Produits[p];
            return (
              <div key={p} className="apercu-police" style={p === d.oreolePart && partSeule ? { background: 'var(--bg-surface-elevated)', borderRadius: 8 } : undefined}>
                <span className="pastille" style={{ background: PRODUITS[p].couleur }} />
                <span style={{ minWidth: 0 }}>
                  <strong>{PRODUITS[p].long}</strong>
                  <span style={{ display: 'block', fontSize: '0.75rem', color: 'var(--text-muted)' }}>{police.Compagnie} · devis {police.NumeroDevis}</span>
                </span>
                <span className="montant">{f(police.PrimeTtc)}</span>
              </div>
            );
          })}
          <div style={{ marginTop: '0.6rem', display: 'flex', flexDirection: 'column', gap: '0.35rem' }}>
            <BarreRepartition sante={pkg.Produits.Sante?.PrimeTtc || 0} ia={pkg.Produits.IA?.PrimeTtc || 0} afa={pkg.Produits.AFA?.PrimeTtc || 0} />
            <LegendeRepartition sante={pkg.Produits.Sante?.PrimeTtc || 0} ia={pkg.Produits.IA?.PrimeTtc || 0} afa={pkg.Produits.AFA?.PrimeTtc || 0} />
          </div>
        </section>
      ) : (
        <section className="apercu-section">
          <h3>Risque</h3>
          <div className="apercu-police"><span>Branche</span><span className="montant" style={{ fontFamily: 'inherit' }}>{[d.branche, d.produit].filter(Boolean).join(' - ') || libelleBranche}</span></div>
          {d.categorie && <div className="apercu-police"><span>Catégorie</span><span className="montant" style={{ fontFamily: 'inherit' }}>{d.categorie}</span></div>}
          {d.souscripteur && d.souscripteur !== d.client_nom && <div className="apercu-police"><span>Souscripteur</span><span className="montant" style={{ fontFamily: 'inherit' }}>{d.souscripteur}</span></div>}
          {d.nomassure && <div className="apercu-police"><span>Assuré</span><span className="montant" style={{ fontFamily: 'inherit' }}>{d.nomassure}</span></div>}
        </section>
      )}
    </PanneauLateral>
  );
};

export default ApercuDevis;
