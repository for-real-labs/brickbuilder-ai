import React, { useState } from 'react';
import posthog from 'posthog-js';
import type { InventoryPart } from '../services/partsInventoryApi';
import type { RecognizedPart, ScanColorSuggestion } from '../services/brickognizeApi';
import ldrawColorNames from '../utils/ldrawColorNames.json';
import { PartsImageRecognition } from './PartsImageRecognition';

const colors: Record<number, string> = {
  0: 'Black', 1: 'Blue', 2: 'Green', 4: 'Red', 6: 'Brown', 7: 'Light gray', 8: 'Dark gray',
  14: 'Yellow', 15: 'White', 19: 'Tan', 25: 'Orange', 28: 'Dark tan', 47: 'Clear',
  70: 'Reddish brown', 71: 'Light bluish gray', 72: 'Dark bluish gray',
};
export const colorLabel = (id: number) => colors[id] || (ldrawColorNames as Record<string, string>)[id] || `LDraw ${id}`;

export function PartColorField({ color, customColor, onColor, onCustomColor, required = false, suggestions = [] }: {
  color: string; customColor: string; onColor: (value: string) => void;
  onCustomColor: (value: string) => void; required?: boolean; suggestions?: ScanColorSuggestion[];
}) {
  return <>
    <label>Color<select required={required} value={color} onChange={event => onColor(event.target.value)}>
      <option value="">Choose color</option>
      {suggestions.length > 0 && <optgroup label="Brickognize suggestions">
        {suggestions.map(({ colorId }) => <option key={colorId} value={colorId}>{colorLabel(colorId)}</option>)}
      </optgroup>}
      {Object.entries(colors).filter(([code]) => !suggestions.some(suggestion => suggestion.colorId === Number(code)))
        .map(([code, name]) => <option key={code} value={code}>{name}</option>)}
      <option value="custom">Other LDraw color…</option>
    </select></label>
    {color === 'custom' && <label>LDraw color ID<input required type="number" min="0" max="65535" value={customColor} onChange={event => onCustomColor(event.target.value)} /></label>}
  </>;
}

export function PartEntry({ scan, onAdd, disabled = false }: {
  scan: boolean; onAdd: (parts: InventoryPart[]) => boolean | Promise<boolean>; disabled?: boolean;
}) {
  const [match, setMatch] = useState<RecognizedPart | null>(null);
  const [id, setId] = useState('');
  const [color, setColor] = useState('');
  const [customColor, setCustomColor] = useState('');
  const [quantity, setQuantity] = useState('1');
  const [scanNumber, setScanNumber] = useState(0);
  return <>
    {scan && <PartsImageRecognition key={scanNumber} disabled={disabled} onMatch={part => {
      setMatch(part); setId(part?.id ?? ''); setQuantity('1'); setCustomColor('');
      const suggested = part?.colorSuggestions?.[0];
      setColor(suggested ? String(suggested.colorId) : '');
    }} />}
    {(!scan || match) && <form onSubmit={async event => {
      event.preventDefault();
      if (disabled) return;
      const row = { part_id: id, color_id: Number(color === 'custom' ? customColor : color), quantity: Number(quantity) };
      if (await onAdd([row])) {
        posthog.capture('parts_list_part_added', { source: scan ? 'photo' : 'manual', quantity: row.quantity });
        setId(''); setQuantity('1'); setColor(''); setCustomColor(''); setMatch(null); setScanNumber(n => n + 1);
      }
    }}><fieldset className="part-entry" disabled={disabled}>
      {scan && match && <div className="part-entry-match" role="status">
        {match.imageUrl && <img src={match.imageUrl} alt="" referrerPolicy="no-referrer" />}
        <span><strong>{match.name}</strong><small>Confirm the part, color, and quantity below.</small></span>
      </div>}
      <label>Part number<input required value={id} maxLength={84} placeholder="e.g. 3001" onChange={e => setId(e.target.value)} /></label>
      <PartColorField required color={color} customColor={customColor} onColor={setColor} onCustomColor={setCustomColor}
        suggestions={match?.colorSuggestions} />
      <label>Quantity<input required inputMode="numeric" type="number" min="1" max="100000" value={quantity} onFocus={e => e.target.select()} onChange={e => setQuantity(e.target.value)} /></label>
      <button className="parts-list-primary" type="submit">Add to list</button>
    </fieldset></form>}
  </>;
}
