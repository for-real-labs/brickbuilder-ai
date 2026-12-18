import React, { useMemo, useRef, useState, type ReactNode } from 'react';
import posthog from 'posthog-js';
import { PartColorField } from './PartEntry';
import type { InventoryPart } from '../services/partsInventoryApi';
import type { ScanRegion } from '../services/photoScannerApi';
import { scanColorSuggestions } from '../services/brickognizeApi';
import { usePartComparisonImages } from '../hooks/usePartComparisonImages';
import { instructionPartKey } from './InstructionPartImages';
import { ColorSwatch } from './ColorSwatchDropdown';
import { colorSwatch } from '../utils/partsListCatalog';

const reviewPageSize = 12;

export function PhotoScanListTransfer({ scanKey, listName, regions, disabled, onAdd, crop, persistSaved = true }: {
  scanKey: string; listName: string; regions: ScanRegion[]; disabled: boolean;
  onAdd: (rows: InventoryPart[]) => Promise<boolean>; crop: (region: ScanRegion) => ReactNode;
  persistSaved?: boolean;
}) {
  const [open, setOpen] = useState(true);
  const [page, setPage] = useState(0);
  const [colors, setColors] = useState<Record<string, { color: string; customColor: string }>>({});
  const [saved, setSaved] = useState<string[]>(() => {
    if (!persistSaved) return [];
    try {
      const stored = JSON.parse(sessionStorage.getItem(scanKey) || '[]');
      return Array.isArray(stored) ? stored.filter(id => typeof id === 'string') : [];
    } catch { return []; }
  });
  const [error, setError] = useState(false);
  const transferring = useRef(false);
  const available = useMemo(() => regions.filter(region => region.match && !region.excluded && !saved.includes(region.id))
    .map(region => {
      const suggestions = scanColorSuggestions(region.color_candidates);
      const color = suggestions.length ? String(suggestions[0].colorId) : '';
      const value = colors[region.id] ?? { color, customColor: '' };
      const chosenColor = value.color === 'custom' ? value.customColor : value.color;
      return { region, suggestions, value, part: {
        filename: `${region.match!.id.toLowerCase()}.dat`, colorCode: chosenColor ? Number(chosenColor) : 7,
      }, chosenColor };
    }), [regions, colors, saved]);
  const lastPage = Math.max(0, Math.ceil(available.length / reviewPageSize) - 1);
  const visiblePage = Math.min(lastPage, page);
  const visible = useMemo(() => available.slice(visiblePage * reviewPageSize, (visiblePage + 1) * reviewPageSize), [available, visiblePage]);
  const selected = visible.filter(({ chosenColor }) => chosenColor);
  const comparisonParts = useMemo(() => [...new Map(visible.map(({ part }) => [instructionPartKey(part), part])).values()], [visible]);
  const images = usePartComparisonImages(comparisonParts, open);

  async function transfer() {
    if (disabled || transferring.current || !selected.length) return;
    transferring.current = true;
    try {
      const rows = selected.map(({ region, part }) => ({ part_id: region.match!.id, color_id: part.colorCode, quantity: 1 }));
      if (!await onAdd(rows)) { setError(true); return; }
      const added = [...saved, ...selected.map(({ region }) => region.id)];
      setSaved(added);
      setError(false);
      if (persistSaved) {
        try { sessionStorage.setItem(scanKey, JSON.stringify(added)); } catch { /* The current view still tracks saved pieces. */ }
      }
    } finally {
      transferring.current = false;
    }
  }

  return <section className="scanner-transfer" aria-label="Add scan results to parts list">
    {available.length > 0 && <button type="button" aria-expanded={open} disabled={disabled} onClick={() => {
      setOpen(!open);
      posthog.capture('photo_scanner_list_transfer_toggled', { expanded: !open });
    }}>{open ? 'Hide match comparisons' : 'Show match comparisons'}</button>}
    {open && available.length > 0 && <form onSubmit={event => { event.preventDefault(); void transfer(); }}>
      <p>Review suggested colors or choose one before adding pieces to <strong>{listName}</strong>.</p>
      <fieldset disabled={disabled}>
        <ul>
          {visible.map(({ region, value, suggestions, part, chosenColor }) => {
            const image = images?.get(instructionPartKey(part));
            const swatch = chosenColor ? colorSwatch(part.colorCode) : undefined;
            const update = (field: 'color' | 'customColor', next: string) => setColors(previous => ({
              ...previous, [region.id]: { ...value, [field]: next },
            }));
            return <li key={region.id}>
              <div className="scanner-comparison">
                <figure><div>{crop(region)}</div><figcaption>Photo crop</figcaption></figure>
                <figure><div>{image ? <img src={image} alt={`LDraw preview of ${region.match?.name}${swatch ? ` in ${swatch.name}` : ''}`} />
                  : <span>Preview unavailable</span>}</div>
                  <figcaption><ColorSwatch hex={swatch?.hex} />{swatch ? `LDraw · ${swatch.name}` : 'LDraw shape'}</figcaption>
                </figure>
              </div>
              <div className="scanner-transfer-name"><strong>{region.match?.name}</strong><small>Region {region.id} · #{region.match?.id}</small></div>
              <PartColorField color={value.color} customColor={value.customColor}
                onColor={next => { update('color', next); posthog.capture('photo_scanner_comparison_color_changed'); }}
                onCustomColor={next => update('customColor', next)}
                suggestions={suggestions} />
            </li>;
          })}
        </ul>
        {lastPage > 0 && <nav className="list-actions" aria-label="Scan match pages">
          <button type="button" disabled={visiblePage === 0} onClick={() => {
            setPage(visiblePage - 1); posthog.capture('photo_scanner_comparison_page_changed');
          }}>Previous matches</button>
          <span>Page {visiblePage + 1} of {lastPage + 1}</span>
          <button type="button" disabled={visiblePage === lastPage} onClick={() => {
            setPage(visiblePage + 1); posthog.capture('photo_scanner_comparison_page_changed');
          }}>More matches</button>
        </nav>}
        <button type="submit" className="parts-list-primary" disabled={!selected.length}>
          {selected.length ? `Add ${selected.length} to list` : 'Add to list'}
        </button>
      </fieldset>
    </form>}
    {error && <p role="alert">Could not add these pieces. {persistSaved && <a href="#scan-destination">Check the selected parts list.</a>}</p>}
    {saved.length > 0 && <p role="status">{saved.length} {saved.length === 1 ? 'piece' : 'pieces'} from this scan {persistSaved ? 'saved' : 'added. Save the parts list to keep your changes'}.</p>}
  </section>;
}
