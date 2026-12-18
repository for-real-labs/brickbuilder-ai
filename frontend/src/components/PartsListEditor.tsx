import React, { useRef, useState } from 'react';
import posthog from 'posthog-js';
import { Camera, FileInput, Pencil, ScanLine } from 'lucide-react';
import { InventorySources } from './ExistingPartsDesigner';
import { PartEntry } from './PartEntry';
import { SavedListPicker } from './SavedListPicker';
import { PartsListContents } from './PartsListContents';
import { ScannerWorkspace } from '../pages/PhotoScannerPage';
import { mergeParts, SavedLists, SaveConflict, type SavedPartsList } from '../services/savedPartsLists';
import { downloadExport } from '../utils/modelExport';
import { PartsInventoryApi, type InventoryPart } from '../services/partsInventoryApi';
import './SavedPartsLists.css';

const modes = [
  { id: 'manual', label: 'Enter a part', icon: Pencil },
  { id: 'spread', label: 'Scan multiple parts', icon: ScanLine },
  { id: 'photo', label: 'Scan one part', icon: Camera },
  { id: 'import', label: 'Import parts', icon: FileInput },
] as const;

function PartsListEditor({ owner, existing, allowPhoto = false, onClose }: {
  owner: string; existing?: SavedPartsList; allowPhoto?: boolean; onClose?: () => void;
}) {
  const [id, setId] = useState(() => existing?.id ?? crypto.randomUUID());
  const [revision, setRevision] = useState(existing?.revision);
  const [name, setName] = useState(existing?.name ?? '');
  const [parts, setParts] = useState<InventoryPart[]>(existing?.parts ?? []);
  const latestParts = useRef(parts);
  const [selectedMode, setMode] = useState<typeof modes[number]['id']>('manual');
  const [startedSpread, setStartedSpread] = useState(false);
  const mode = ['photo', 'spread'].includes(selectedMode) && !allowPhoto ? 'manual' : selectedMode;
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [conflict, setConflict] = useState(false);
  const count = parts.reduce((n, row) => n + row.quantity, 0);
  function changeParts(next: InventoryPart[]) {
    latestParts.current = next;
    setParts(next); setDirty(true); setError('');
  }
  const withoutPart = (original: InventoryPart) => latestParts.current.filter(part =>
    part.part_id !== original.part_id || part.color_id !== original.color_id);

  function replacePart(original: InventoryPart, replacement: InventoryPart) {
    try {
      changeParts(mergeParts(withoutPart(original), [replacement]));
      setNotice('Part updated. Save the list to keep your changes.');
      posthog.capture('parts_list_row_replaced');
      return true;
    } catch (cause) { setError((cause as Error).message); setNotice(''); return false; }
  }
  function add(rows: InventoryPart[]) {
    try {
      changeParts(mergeParts(latestParts.current, rows));
      const quantity = rows.reduce((n, row) => n + row.quantity, 0);
      setNotice(`Added ${quantity.toLocaleString()} ${quantity === 1 ? 'piece' : 'pieces'}.`);
      return true;
    } catch (e) { setError((e as Error).message); setNotice(''); return false; }
  }
  async function save(copy: boolean) {
    const targetId = copy ? crypto.randomUUID() : id;
    if (copy) { setId(targetId); setRevision(undefined); setConflict(false); }
    setSaving(true); setError(''); setNotice('');
    try {
      const result = await SavedLists.save(owner, targetId, copy ? undefined : revision, name, latestParts.current);
      setRevision(result.revision); setName(result.name); setDirty(false); setConflict(false);
      setNotice('Saved to Your parts lists.');
      posthog.capture('parts_list_saved', { piece_count: result.piece_count, source: 'dashboard' });
    } catch (e) {
      setConflict(e instanceof SaveConflict); setError((e as Error).message);
    } finally { setSaving(false); }
  }
  return <div className="parts-list-editor">
    <fieldset disabled={saving}>
      <label className="list-name">List name<input value={name} maxLength={200} placeholder="e.g. Saturday bulk bin" onChange={e => {
        setName(e.target.value); setDirty(true); setNotice('');
      }} /></label>
      <div className="list-modes" aria-label="Add parts">
        {modes.filter(({ id }) => allowPhoto || (id !== 'photo' && id !== 'spread')).map(({ id, label, icon: Icon }) => <button type="button" key={id} aria-pressed={mode === id} onClick={() => {
          if (id === 'spread') setStartedSpread(true);
          setMode(id); setError(''); posthog.capture('parts_list_input_selected', { mode: id });
        }}><Icon size={16} />{label}</button>)}
      </div>
      {allowPhoto && startedSpread && <div className="photo-scanner parts-list-spread" hidden={mode !== 'spread'}>
        <ScannerWorkspace key={id} owner={owner} draft={{ id, name, disabled: saving, add }} />
      </div>}
      {mode === 'import' && !saving && <InventorySources onSelect={inventory => {
        if (add(inventory.parts)) {
          setName(value => value.trim() ? value : inventory.name);
          setMode('manual'); posthog.capture('parts_list_inventory_added', { source: inventory.source });
        }
      }} />}
      {(mode === 'manual' || mode === 'photo') && <PartEntry key={mode} scan={mode === 'photo'} onAdd={add} />}
      <div className="list-totals"><strong>{count.toLocaleString()} {count === 1 ? 'piece' : 'pieces'}</strong>
        <span>{parts.length.toLocaleString()} part/color {parts.length === 1 ? 'pair' : 'pairs'}</span></div>
      {parts.length > 0 && <PartsListContents parts={parts} allowPhoto={allowPhoto} onReplace={replacePart} onRemove={part => {
        changeParts(withoutPart(part)); setNotice('Removed from list.');
        posthog.capture('parts_list_row_removed');
      }} />}
      <div className="list-actions">
        <button className="parts-list-primary" disabled={!dirty || !parts.length || !name.trim()} onClick={() => void save(conflict)}>
          {saving ? 'Saving…' : conflict ? 'Save as a separate list' : 'Save list'}
        </button>
        {onClose && <button onClick={() => {
          if (!dirty || window.confirm('Discard unsaved changes to this list?')) {
            posthog.capture('parts_list_editor_closed'); onClose();
          }
        }}>Back to your lists</button>}
      </div>
    </fieldset>
    {notice && <p role="status">{notice}</p>}
    {error && <p role="alert">{error}</p>}
  </div>;
}

export function DashboardPartsLists({ owner, allowPhoto }: { owner?: string; allowPhoto?: boolean }) {
  const [editor, setEditor] = useState<SavedPartsList | 'new'>();
  const [downloading, setDownloading] = useState(false);
  const [downloadError, setDownloadError] = useState('');
  return <section className="dashboard-parts-lists">
    <header><h1>Your parts lists</h1>{owner && !editor && <button className="parts-list-primary" onClick={() => {
      setEditor('new'); posthog.capture('parts_list_create_clicked');
    }}>Create parts list</button>}</header>
    {!owner ? <p>Sign in to save parts lists to your account.</p> : editor
      ? <PartsListEditor owner={owner} allowPhoto={allowPhoto} existing={editor === 'new' ? undefined : editor} onClose={() => setEditor(undefined)} />
      : <><button type="button" className="previous-order-tag" disabled={downloading} onClick={async () => {
        setDownloading(true); setDownloadError('');
        posthog.capture('purchased_parts_download_clicked');
        try { downloadExport(await PartsInventoryApi.purchasedCsv(), 'purchased-parts.csv'); }
        catch { setDownloadError('Could not load your purchased parts. Please try again.'); }
        finally { setDownloading(false); }
      }}>{downloading ? 'Preparing parts list…' : 'Download parts from all purchases'}</button>
      {downloadError && <p role="alert">{downloadError}</p>}
      <SavedListPicker owner={owner} onChoose={setEditor} /></>}
  </section>;
}
