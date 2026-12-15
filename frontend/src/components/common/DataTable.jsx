import { SqueletteLignes } from './Squelette';
import React, { useState, useMemo } from 'react';
import { Search, ChevronLeft, ChevronRight, Inbox, ArrowUpDown, ArrowUp, ArrowDown } from 'lucide-react';

// Texte lisible d'un contenu de cellule (chaîne, nombre ou élément React) : sert à trier les
// colonnes qui n'ont qu'un rendu (render) sans accessor
const texteDe = (noeud) => {
  if (noeud === null || noeud === undefined || typeof noeud === 'boolean') return '';
  if (typeof noeud === 'string' || typeof noeud === 'number') return String(noeud);
  if (Array.isArray(noeud)) return noeud.map(texteDe).join(' ').trim();
  if (React.isValidElement(noeud)) {
    const { children, status, label, value, text } = noeud.props || {};
    if (children !== undefined) return texteDe(children);
    return texteDe(status ?? label ?? value ?? text);
  }
  return '';
};

// Accents, majuscules, apostrophes et traits d'union indifférents : « nguessan » trouve « N'GUESSAN », « jean-paul » « JEAN PAUL »
const sansAccents = (texte) => String(texte || '').normalize('NFD').replace(/[̀-ͯ'’‘`´]/g, '').replace(/-/g, ' ').toLowerCase().trim();

// Valeur comparable : date JJ/MM/AAAA -> AAAAMMJJ, montant « 1 234 567 FCFA » ou « 35 % » -> nombre
const MOTIF_DATE = /^(\d{2})[/-](\d{2})[/-](\d{4})/;
const MOTIF_MONTANT = /^-?[\d\s  ]+([.,]\d+)?\s*(F|FCFA|F CFA|XOF|%)?$/i;
const normaliser = (v) => {
  if (typeof v !== 'string') return v;
  const t = v.trim();
  const date = t.match(MOTIF_DATE);
  if (date) return Number(`${date[3]}${date[2]}${date[1]}`);
  if (t && MOTIF_MONTANT.test(t)) return Number(t.replace(/[^\d,.-]/g, '').replace(',', '.'));
  return t;
};

// Comme dans le registre des devis, toute colonne portant une valeur se trie par un clic sur son
// en-tête ; exceptions : sortable: false, colonnes d'actions et colonnes sans en-tête (cases à cocher)
const estTriable = (col) => {
  if (!col || col.sortable === false) return false;
  if (col.sortable) return true;
  const entete = texteDe(col.header).trim();
  if (!entete || /^actions?$/i.test(entete)) return false;
  return Boolean(col.sortAccessor || col.accessor || col.render);
};

export const DataTable = ({
  columns = [],
  data = [],
  loading = false,
  loadingText = undefined,
  searchable = true,
  searchPlaceholder = 'Rechercher un élément...',
  itemsPerPage = 10,
  actions,
  // Texte cherché pour une ligne (facultatif) : la recherche porte alors sur lui, sans tenir compte des accents ni des
  // majuscules, chaque mot tapé devant s'y trouver
  texteRecherche,
  // Saisie transmise à l'écran (facultatif) : il cherche aussi ailleurs que dans ces lignes
  onRecherche,
}) => {
  const [searchTerm, setSearchTerm] = useState('');
  const [currentPage, setCurrentPage] = useState(1);
  const [sortConfig, setSortConfig] = useState({ index: null, direction: 'asc' });

  // Filter data based on search term (Optimized for speed on large datasets)
  const filteredData = useMemo(() => {
    if (!searchTerm.trim()) return data;
    if (texteRecherche) {
      const mots = sansAccents(searchTerm).split(/\s+/).filter(Boolean);
      return data.filter((row) => {
        const texte = sansAccents(texteRecherche(row));
        return mots.every((mot) => texte.includes(mot));
      });
    }
    const term = searchTerm.toLowerCase().trim();
    return data.filter((row) => {
      // Prioritize primary searchable columns
      const name = String(row.nomcomplet || row.nom || row.Nom || row.client_nom || row.numeropolice || row.numerodevis || '').toLowerCase();
      if (name.includes(term)) return true;
      const code = String(row.codeclient || row.Matricule || row.police || row.numeroquittance || '').toLowerCase();
      if (code.includes(term)) return true;
      const contact = String(row.telephone || row.Mobile || row.Telephone || row.email || '').toLowerCase();
      if (contact.includes(term)) return true;
      return false;
    });
  }, [data, searchTerm, texteRecherche]);

  const getSortValue = (col, row) => {
    if (col.sortAccessor) return col.sortAccessor(row);
    if (col.accessor) return normaliser(row[col.accessor]);
    if (col.render) return normaliser(texteDe(col.render(row)));
    return '';
  };

  const sortedData = useMemo(() => {
    if (sortConfig.index === null) return filteredData;
    const col = columns[sortConfig.index];
    if (!col) return filteredData;
    const dir = sortConfig.direction === 'asc' ? 1 : -1;
    return [...filteredData].sort((a, b) => {
      const va = getSortValue(col, a);
      const vb = getSortValue(col, b);
      if (va == null && vb == null) return 0;
      if (va == null) return -1 * dir;
      if (vb == null) return 1 * dir;
      const na = Number(va);
      const nb = Number(vb);
      if (!isNaN(na) && !isNaN(nb) && va !== '' && vb !== '') {
        return (na - nb) * dir;
      }
      const sa = String(va).toLowerCase();
      const sb = String(vb).toLowerCase();
      return sa.localeCompare(sb, 'fr', { numeric: true }) * dir;
    });
  }, [filteredData, sortConfig, columns]);

  const handleSort = (colIdx) => {
    const col = columns[colIdx];
    if (!estTriable(col)) return;
    setSortConfig((prev) => {
      if (prev.index === colIdx) {
        return { index: colIdx, direction: prev.direction === 'asc' ? 'desc' : 'asc' };
      }
      return { index: colIdx, direction: 'asc' };
    });
    setCurrentPage(1);
  };

  // Pagination calculation
  const totalPages = Math.ceil(sortedData.length / itemsPerPage) || 1;
  const paginatedData = useMemo(() => {
    const start = (currentPage - 1) * itemsPerPage;
    return sortedData.slice(start, start + itemsPerPage);
  }, [sortedData, currentPage, itemsPerPage]);

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem', width: '100%' }}>
      {/* Search & Header Actions */}
      {(searchable || actions) && (
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '1rem', flexWrap: 'wrap' }}>
          {searchable && (
            <div style={{ position: 'relative', width: '100%', maxWidth: '340px' }}>
              <Search
                size={16}
                color="var(--text-muted)"
                style={{ position: 'absolute', left: '0.85rem', top: '50%', transform: 'translateY(-50%)' }}
              />
              <input
                type="text"
                className="form-control"
                style={{ paddingLeft: '2.5rem' }}
                placeholder={searchPlaceholder}
                value={searchTerm}
                onChange={(e) => {
                  setSearchTerm(e.target.value);
                  setCurrentPage(1);
                  onRecherche?.(e.target.value);
                }}
              />
            </div>
          )}

          {actions && <div style={{ display: 'flex', gap: '0.5rem' }}>{actions}</div>}
        </div>
      )}

      {/* Table Content */}
      {loading && <span className="visuellement-cache" role="status">{loadingText || 'Chargement en cours…'}</span>}
      <div className="table-wrapper">
        <table className="data-table">
          <thead>
            <tr>
              {columns.map((col, idx) => {
                const isSorted = sortConfig.index === idx;
                return (
                  <th
                    key={idx}
                    style={{
                      textAlign: col.align || 'left',
                      width: col.width,
                      cursor: estTriable(col) ? 'pointer' : 'default',
                      userSelect: 'none',
                    }}
                    onClick={() => handleSort(idx)}
                    title={estTriable(col) ? 'Cliquer pour trier' : undefined}
                  >
                    <span style={{ display: 'inline-flex', alignItems: 'center', gap: '0.3rem' }}>
                      {col.header}
                      {estTriable(col) && (
                        isSorted ? (
                          sortConfig.direction === 'asc' ? <ArrowUp size={12} /> : <ArrowDown size={12} />
                        ) : (
                          <ArrowUpDown size={12} style={{ opacity: 0.4 }} />
                        )
                      )}
                    </span>
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody>
            {loading ? (
              <SqueletteLignes colonnes={columns.length} lignes={Math.min(itemsPerPage, 6)} />
            ) : paginatedData.length > 0 ? (
              paginatedData.map((row, rowIdx) => (
                <tr key={rowIdx}>
                  {columns.map((col, colIdx) => (
                    <td key={colIdx} style={{ textAlign: col.align || 'left' }}>
                      {col.render ? col.render(row) : row[col.accessor]}
                    </td>
                  ))}
                </tr>
              ))
            ) : (
              <tr>
                <td colSpan={columns.length} style={{ textAlign: 'center', padding: '3.5rem 1rem' }}>
                  <div className="etat-anime" style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: '0.5rem' }}>
                    <Inbox size={36} color="var(--text-muted)" />
                    <p style={{ fontWeight: 600, color: 'var(--text-secondary)' }}>{searchTerm ? 'Aucun résultat ne correspond à votre recherche.' : 'Aucun élément disponible.'}</p>
                    <p style={{ fontSize: '0.775rem', color: 'var(--text-muted)' }}>
                      {searchTerm ? 'Essayez de modifier votre terme de recherche' : 'Rien à afficher pour le moment.'}
                    </p>
                  </div>
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      {/* Pagination Footer */}
      {sortedData.length > itemsPerPage && (
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', fontSize: '0.825rem', color: 'var(--text-secondary)' }}>
          <span>
            <strong>{(currentPage - 1) * itemsPerPage + 1}</strong> à{' '}
            <strong>{Math.min(currentPage * itemsPerPage, sortedData.length)}</strong> sur{' '}
            <strong>{sortedData.length}</strong> au total
          </span>

          <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
            <button
              className="btn btn-secondary"
              style={{ padding: '0.35rem 0.6rem' }}
              disabled={currentPage === 1}
              onClick={() => setCurrentPage((p) => Math.max(p - 1, 1))}
            >
              <ChevronLeft size={16} />
            </button>
            <span>Page {currentPage} / {totalPages}</span>
            <button
              className="btn btn-secondary"
              style={{ padding: '0.35rem 0.6rem' }}
              disabled={currentPage === totalPages}
              onClick={() => setCurrentPage((p) => Math.min(p + 1, totalPages))}
            >
              <ChevronRight size={16} />
            </button>
          </div>
        </div>
      )}
    </div>
  );
};

export default DataTable;
