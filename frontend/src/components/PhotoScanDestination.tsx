import React, { useEffect, useRef, useState } from 'react';
import posthog from 'posthog-js';
import { Camera } from 'lucide-react';
import { SavedListPicker } from './SavedListPicker';
import { PartEntry } from './PartEntry';
import { mergeParts, SavedLists, SaveConflict, type SavedPartsList } from '../services/savedPartsLists';
import type { InventoryPart } from '../services/partsInventoryApi';

type Destination = Omit<SavedPartsList, 'revision'> & { revision?: number };

export function ScannerPartsList({ disabled, onAdd }: {
  disabled: boolean; onAdd: (parts: InventoryPart[]) => Promise<boolean>;
}) {
  const [open, setOpen] = useState(false);
  const [started, setStarted] = useState(false);
  return <section className="single-part-scanner">
    <button type="button" aria-expanded={open} className="scan-list-toggle" onClick={() => {
      setStarted(true); setOpen(!open); posthog.capture('photo_scanner_single_part_toggled', { expanded: !open });
    }}><Camera size={20} /><span><strong>Single-part scanner</strong><small>Identify a brick with Brickognize and count it into a parts list.</small></span>
      <b aria-hidden="true">{open ? '−' : '+'}</b></button>
    <div className="scanner-single-entry" hidden={!open}>{started && <PartEntry scan disabled={disabled} onAdd={onAdd} />}</div>
  </section>;
}

export function usePhotoScanList(owner: string) {
  const key = `photo-scanner-list:${owner}`;
  const [list, setList] = useState<Destination>();
  const [loading, setLoading] = useState(true);
  const [choosing, setChoosing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const pending = useRef(false);

  useEffect(() => {
    const controller = new AbortController();
    async function restore() {
      try {
        const stored = localStorage.getItem(key);
        if (!stored) return;
        const { id, draftName } = JSON.parse(stored);
        if (typeof id !== 'string') return;
        const restored = typeof draftName === 'string'
          ? { id, name: draftName, parts: [], piece_count: 0 }
          : await SavedLists.get(owner, id, controller.signal);
        if (!controller.signal.aborted) setList(restored);
      } catch {
        if (!controller.signal.aborted) setError('Choose a parts list to resume scanning.');
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }
    void restore();
    return () => controller.abort();
  }, [key, owner]);

  function select(next: Destination) {
    setList(next);
    setChoosing(false);
    setError('');
    setMessage('');
    remember(next);
    posthog.capture('photo_scanner_parts_list_selected', { new_list: next.revision === undefined });
  }

  function remember(next: Destination) {
    try {
      localStorage.setItem(key, JSON.stringify({
        id: next.id, draftName: next.revision === undefined ? next.name : undefined,
      }));
    } catch { /* The current tab can still use the selected list. */ }
  }

  async function add(rows: InventoryPart[], source: 'single' | 'spread') {
    if (!list || choosing || pending.current) return false;
    pending.current = true;
    setSaving(true);
    setError('');
    setMessage('');
    try {
      const parts = mergeParts(list.parts, rows);
      const result = await SavedLists.save(owner, list.id, list.revision, list.name, parts);
      const next = { ...result, parts };
      setList(next);
      remember(next);
      const quantity = rows.reduce((sum, row) => sum + row.quantity, 0);
      setMessage(`Added ${quantity} ${quantity === 1 ? 'piece' : 'pieces'} to ${result.name}.`);
      posthog.capture('photo_scanner_parts_added_to_list', { source, piece_count: quantity });
      return true;
    } catch (cause) {
      setError(cause instanceof SaveConflict
        ? 'Reopen this list using Change list, then try adding the pieces again.'
        : cause instanceof Error ? cause.message : 'Could not add pieces to this list.');
      return false;
    } finally {
      pending.current = false;
      setSaving(false);
    }
  }

  return { list, loading, choosing, setChoosing, saving, message, error, select, add };
}

export function PhotoScanDestination({ owner, destination, disabled }: {
  owner: string; destination: ReturnType<typeof usePhotoScanList>; disabled: boolean;
}) {
  const { list, loading, choosing, setChoosing, saving, message, error, select } = destination;
  const [name, setName] = useState('');
  return <section id="scan-destination" className="scanner-destination" aria-label="Scan destination">
    {loading ? <p role="status">Opening parts list…</p> : list && !choosing ? <>
      <div className="scanner-destination-heading">
        <div><span>Scanning into</span><strong>{list.name}</strong>
          <small>{list.revision === undefined ? 'Saves when you add the first piece'
            : `${list.piece_count.toLocaleString()} ${list.piece_count === 1 ? 'piece' : 'pieces'}`}</small>
        </div>
        <button type="button" disabled={disabled || saving} onClick={() => {
          setChoosing(true);
          posthog.capture('photo_scanner_change_list_clicked');
        }}>Change list</button>
      </div>
    </> : <>
      <h2>Choose a parts list</h2>
      <p>Select or create a list to start scanning.</p>
      <SavedListPicker owner={owner} onChoose={select} />
      <form className="scanner-destination-form" onSubmit={event => {
        event.preventDefault();
        if (!name.trim()) return;
        select({ id: crypto.randomUUID(), name: name.trim(), parts: [], piece_count: 0 });
        setName('');
      }}>
        <label>New list name<input value={name} onChange={event => setName(event.target.value)} maxLength={200} required /></label>
        <button type="submit" className="parts-list-primary" disabled={!name.trim()}>Create list</button>
        {list && <button type="button" onClick={() => {
          setChoosing(false);
          posthog.capture('photo_scanner_change_list_cancelled');
        }}>Cancel</button>}
      </form>
    </>}
    {message && <p role="status">{message}</p>}
    {error && <p role="alert">{error}</p>}
  </section>;
}
