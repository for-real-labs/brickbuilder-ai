import React, { useEffect, useMemo, useState } from 'react';
import { Box, Camera } from 'lucide-react';
import posthog from 'posthog-js';
import type { InventoryPart } from '../services/partsInventoryApi';
import { colorSwatch, loadPartsListNames, partDisplayName, partsListColors, partType, type PartNames } from '../utils/partsListCatalog';
import bricklinkColors from '../utils/bricklinkColors.json';
import { ColorSwatch, ColorSwatchDropdown } from './ColorSwatchDropdown';
import { PartsImageRecognition } from './PartsImageRecognition';

const pageSize = 20;
const rowKey = (part: InventoryPart) => `${part.part_id}:${part.color_id}`;

function PartPicture({ part, name }: { part: InventoryPart; name: string }) {
  const [attempt, setAttempt] = useState(0);
  const bricklinkColor = (bricklinkColors as Record<string, number>)[part.color_id];
  const picture = bricklinkColor !== undefined && attempt === 0
    ? `https://img.bricklink.com/ItemImage/PN/${bricklinkColor}/${encodeURIComponent(part.part_id)}.png`
    : `https://storage.googleapis.com/brickognize-static/thumbnails/v2.22/part/${encodeURIComponent(part.part_id)}/0.webp`;
  return <span className="parts-list-picture">
    {attempt < (bricklinkColor === undefined ? 1 : 2)
      ? <img src={picture} alt={name} loading="lazy" decoding="async" referrerPolicy="no-referrer" onError={() => setAttempt(value => value + 1)} />
      : <Box size={23} aria-label="Picture unavailable" role="img" />}
  </span>;
}

function PartDetails({ part, names, allowPhoto, onClose, onReplace, onRemove }: {
  part: InventoryPart; names: PartNames; allowPhoto: boolean; onClose: () => void;
  onReplace: (part: InventoryPart) => boolean; onRemove: () => void;
}) {
  const [partId, setPartId] = useState(part.part_id);
  const [color, setColor] = useState(String(part.color_id));
  const [quantity, setQuantity] = useState(String(part.quantity));
  const [scanning, setScanning] = useState(false);
  const [matchedName, setMatchedName] = useState('');
  const previewId = partId.trim().toLowerCase().replace(/^parts\//, '').replace(/\.dat$/, '');
  const preview = { ...part, part_id: previewId, color_id: Number(color), quantity: Number(quantity) };
  const name = matchedName || partDisplayName(names, previewId);
  const options = useMemo(() => partsListColors.some(option => option.value === String(part.color_id))
    ? partsListColors : [...partsListColors, colorSwatch(part.color_id)], [part.color_id]);

  return <section className="parts-list-detail" aria-label={`Part details for ${partDisplayName(names, part.part_id)}`}>
    <div className="parts-list-detail-heading">
      <PartPicture key={rowKey(preview)} part={preview} name={name} />
      <div><h3>{name}</h3><p>{partType(name)} · ×{part.quantity.toLocaleString()}</p></div>
      <button type="button" onClick={onClose}>Close details</button>
    </div>
    {allowPhoto && <button type="button" className="parts-list-replace-photo" aria-expanded={scanning} onClick={() => {
      setScanning(!scanning);
      posthog.capture('parts_list_replace_photo_toggled', { expanded: !scanning });
    }}><Camera size={16} aria-hidden="true" /> Scan replacement</button>}
    {scanning && <PartsImageRecognition onMatch={match => {
      if (!match) return;
      setPartId(match.id);
      setMatchedName(match.name);
      if (match.colorSuggestions?.length) setColor(String(match.colorSuggestions[0].colorId));
    }} />}
    <form className="parts-list-detail-form" onSubmit={event => {
      event.preventDefault();
      if (onReplace(preview)) onClose();
    }}>
      <label>Part ID<input required maxLength={84} value={partId} onChange={event => {
        setPartId(event.target.value);
        setMatchedName('');
      }} /></label>
      <ColorSwatchDropdown label="Part color" value={color} options={options} onChange={value => {
        setColor(value);
        posthog.capture('parts_list_row_color_selected');
      }} />
      <label>Quantity<input type="number" inputMode="numeric" min={1} max={100000} required value={quantity}
        onChange={event => setQuantity(event.target.value)} /></label>
      <button type="submit" className="parts-list-primary" disabled={!partId.trim() || !quantity
        || (rowKey(preview) === rowKey(part) && preview.quantity === part.quantity)}>Apply changes</button>
    </form>
    <button type="button" className="parts-list-remove" onClick={onRemove}>Remove from list</button>
  </section>;
}

export function PartsListContents({ parts, allowPhoto, onReplace, onRemove }: {
  parts: InventoryPart[]; allowPhoto: boolean;
  onReplace: (original: InventoryPart, replacement: InventoryPart) => boolean; onRemove: (part: InventoryPart) => void;
}) {
  const [names, setNames] = useState<PartNames>({});
  const [catalogStatus, setCatalogStatus] = useState<'loading' | 'ready' | 'failed'>('loading');
  const [page, setPage] = useState(0);
  const [color, setColor] = useState('');
  const [type, setType] = useState('');
  const [viewed, setViewed] = useState<string>();
  useEffect(() => {
    let active = true;
    loadPartsListNames().then(data => {
      if (active) { setNames(data); setCatalogStatus('ready'); }
    }).catch(() => { if (active) setCatalogStatus('failed'); });
    return () => { active = false; };
  }, []);
  const rows = useMemo(() => parts.map(part => {
    const name = partDisplayName(names, part.part_id);
    return { part, name, type: partType(name) };
  }), [parts, names]);
  const colorChoices = [...new Set(parts.map(part => part.color_id))].map(colorSwatch)
    .sort((first, second) => first.name.localeCompare(second.name));
  const types = [...new Set(rows.map(row => row.type))].sort();
  const activeColor = colorChoices.some(option => option.value === color) ? color : '';
  const activeType = types.includes(type) ? type : '';
  const filtered = rows.filter(row => (!activeColor || String(row.part.color_id) === activeColor)
    && (!activeType || row.type === activeType));
  const lastPage = Math.max(0, Math.ceil(filtered.length / pageSize) - 1);
  const visiblePage = Math.min(page, lastPage);

  return <section className="parts-list-browser" aria-label="Parts in this list">
    <div className="parts-list-filters">
      <ColorSwatchDropdown label="Filter by color" value={activeColor} options={[{ value: '', name: 'All colors' }, ...colorChoices]}
        onChange={value => { setColor(value); setPage(0); setViewed(undefined); posthog.capture('parts_list_color_filter_changed'); }} />
      <label>Filter by brick type<select value={activeType} onChange={event => {
        setType(event.target.value); setPage(0); setViewed(undefined); posthog.capture('parts_list_type_filter_changed');
      }}>
        <option value="">All types</option>
        {types.map(choice => <option key={choice}>{choice}</option>)}
      </select></label>
    </div>
    {catalogStatus === 'loading' && <p role="status">Loading part names…</p>}
    {catalogStatus === 'failed' && <p role="status">Part names are temporarily unavailable.</p>}
    {!filtered.length && <p>No parts match these filters.</p>}
    <ul className="list-contents" aria-label="Part rows">
      {filtered.slice(visiblePage * pageSize, (visiblePage + 1) * pageSize).map(({ part, name, type: category }) => {
        const key = rowKey(part);
        const swatch = colorSwatch(part.color_id);
        return <li key={key}>
          <div className="parts-list-row">
            <PartPicture part={part} name={name} />
            <div><strong>{name}</strong><small><ColorSwatch hex={swatch.hex} />{swatch.name} · {category}</small></div>
            <b>×{part.quantity.toLocaleString()}</b>
            <button type="button" aria-label={`View ${name}, ${swatch.name}`} aria-expanded={viewed === key} onClick={() => {
              setViewed(viewed === key ? undefined : key);
              posthog.capture('parts_list_row_viewed');
            }}>View</button>
          </div>
          {viewed === key && <PartDetails part={part} names={names} allowPhoto={allowPhoto} onClose={() => setViewed(undefined)}
            onReplace={replacement => onReplace(part, replacement)} onRemove={() => { onRemove(part); setViewed(undefined); }} />}
        </li>;
      })}
    </ul>
    {lastPage > 0 && <nav className="list-actions" aria-label="Parts pages">
      <button type="button" disabled={visiblePage === 0} onClick={() => {
        setPage(visiblePage - 1); setViewed(undefined); posthog.capture('parts_list_contents_page_changed');
      }}>Previous parts</button>
      <span>Page {visiblePage + 1} of {lastPage + 1}</span>
      <button type="button" disabled={visiblePage === lastPage} onClick={() => {
        setPage(visiblePage + 1); setViewed(undefined); posthog.capture('parts_list_contents_page_changed');
      }}>More parts</button>
    </nav>}
  </section>;
}
