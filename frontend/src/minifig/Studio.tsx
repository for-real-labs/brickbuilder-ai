import React, { useEffect, useRef, useState } from 'react';
import { Download, ImagePlus, Sparkles } from 'lucide-react';
import posthog from 'posthog-js';
import { authenticatedApiFetch } from '../services/apiFetch';
import { BUILDER_API_BASE_URL } from '../services/pipAgentApi';
import { isSupabaseConfigured } from '../lib/supabase';
import { OrderKit, type Accessory } from './OrderKit';
import Figure from './Figure';
import { accountArt, accountHistory, saveManual } from './account';
import {
  exportSheet,
  history,
  labels,
  panelKeys,
  save,
  sides,
  stamp,
  type Artwork,
  type Side,
  type Revision,
  type Panel,
} from './design';
import './Studio.css';

const blank: Artwork = {};
const track = (action: string, details = {}) =>
  posthog.capture('minifig_' + action, details);
async function readUpload(file: File) {
  if (
    !['image/png', 'image/jpeg', 'image/webp'].includes(file.type) ||
    file.size > 10_000_000
  )
    throw new Error('Choose a PNG, JPEG or WebP under 10 MB.');
  const bitmap = await createImageBitmap(file, { resizeQuality: 'high' });
  try {
    const scale = Math.min(1, 512 / Math.max(bitmap.width, bitmap.height));
    const canvas = document.createElement('canvas');
    canvas.width = Math.max(1, Math.round(bitmap.width * scale));
    canvas.height = Math.max(1, Math.round(bitmap.height * scale));
    canvas
      .getContext('2d')!
      .drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    return canvas.toDataURL('image/png');
  } finally {
    bitmap.close();
  }
}

export default function Studio({
  owner,
  onLogin,
}: {
  owner: string;
  onLogin: () => void;
}) {
  const [accessories, setAccessories] = useState<Accessory[]>([]);
  const [rows, setRows] = useState<Revision[]>([]);
  const [selected, setSelected] = useState('');
  const [viewVersion, setViewVersion] = useState(0);
  const [side, setSide] = useState<Side>('front');
  const [panel, setPanel] = useState<Panel>('chest');
  const [image, setImage] = useState('');
  const [placement, setPlacement] = useState({ x: 0.5, y: 0.5, size: 1 });
  const [preview, setPreview] = useState('');
  const [prompt, setPrompt] = useState('');
  const [busy, setBusy] = useState('Loading');
  const [error, setError] = useState('');
  const request = useRef('');
  const hosted = isSupabaseConfigured && owner !== 'guest';
  const art = rows.find((row) => row.id === selected)?.artwork || blank;
  useEffect(() => {
    let mounted = true;
    (hosted
      ? accountHistory().then(async (items) => {
          const latest = items.at(-1);
          if (latest) latest.artwork = await accountArt(latest.id);
          return items;
        })
      : history(owner)
    )
      .then((items) => {
        if (mounted) {
          setRows(items);
          setSelected(items.at(-1)?.id || '');
        }
      })
      .catch(
        () => mounted && setError('Could not load revisions on this device.')
      )
      .finally(() => mounted && setBusy(''));
    return () => {
      mounted = false;
    };
  }, [owner, hosted]);
  useEffect(() => {
    let active = true;
    setPreview('');
    if (image)
      stamp(panel, art[panel], image, placement.x, placement.y, placement.size)
        .then((src) => active && setPreview(src))
        .catch(() => active && setError('Could not preview the image.'));
    return () => {
      active = false;
    };
  }, [image, placement, panel, art]);
  useEffect(() => {
    request.current = '';
  }, [selected, prompt, image, panel]);
  async function commit(
    artwork: Artwork,
    title: string,
    id = crypto.randomUUID() as string
  ) {
    const row = {
      id,
      parent: selected || null,
      artwork,
      title,
      time: Date.now(),
    };
    if (!hosted) await save(owner, row);
    else if (id !== request.current) await saveManual(row);
    setRows((current) => [...current.filter((old) => old.id !== id), row]);
    setSelected(id);
    setImage('');
  }
  async function act(name: string, fn: () => Promise<void>) {
    setBusy(name);
    setError('');
    track('action', { action: name, panel });
    try {
      await fn();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Please try again.');
    } finally {
      setBusy('');
    }
  }
  async function generate() {
    if (owner === 'guest' && isSupabaseConfigured) {
      onLogin();
      return;
    }
    await act('Designing', async () => {
      const id = (request.current ||= crypto.randomUUID());
      const response = await authenticatedApiFetch(
        BUILDER_API_BASE_URL + '/minifig/edit',
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            request_id: id,
            parent: selected || null,
            prompt,
            artwork: art,
            reference: image || null,
            panel,
          }),
        }
      );
      const data = await response.json();
      if (!response.ok)
        throw new Error(
          typeof data.detail === 'string'
            ? data.detail
            : 'The design could not be completed.'
        );
      await commit(data.artwork, prompt.trim() || 'Image reference', id);
      window.dispatchEvent(new Event('brickbuilder:credits-changed'));
      setPrompt('');
    });
  }
  return (
    <main className="minifig-studio existing-parts-screen">
      <div className="minifig-heading">
        <h1>Custom minifig</h1>
        <p>Design stickers for your figure. Preview each side at any time.</p>
      </div>
      <div className="minifig-layout">
        <section className="minifig-viewport" aria-label="3D minifig preview">
          <Figure
            art={preview ? { ...art, [panel]: preview } : art}
            accessories={accessories}
            side={side}
            viewVersion={viewVersion}
          />
          <div className="minifig-views">
            {sides.map((view) => (
              <button
                className="landing-action-button"
                key={view}
                disabled={Boolean(busy)}
                aria-pressed={side === view}
                onClick={() => {
                  setViewVersion((n) => n + 1);
                  setSide(view);
                  setPanel(panelKeys(view)[0]);
                  track('view_selected', { view });
                }}
              >
                {view}
              </button>
            ))}
          </div>
        </section>
        <fieldset disabled={Boolean(busy)} className="minifig-controls">
          <label>
            Sticker placement
            <select
              value={panel}
              onChange={(e) => {
                setPanel(e.target.value as Panel);
                track('panel_selected', { panel: e.target.value });
              }}
            >
              {panelKeys(side).map((p) => (
                <option key={p} value={p}>
                  {labels[p]}
                </option>
              ))}
            </select>
          </label>
          <label className="minifig-upload">
            <ImagePlus size={18} />
            {image ? 'Change image' : 'Upload image'}
            <input
              type="file"
              accept="image/png,image/jpeg,image/webp"
              onChange={(e) => {
                const file = e.target.files?.[0];
                e.target.value = '';
                if (file)
                  void act('Uploading', async () => {
                    setImage(await readUpload(file));
                    setPlacement({ x: 0.5, y: 0.5, size: 1 });
                  });
              }}
            />
          </label>
          {image && (
            <>
              <div className="minifig-sliders">
                {(['x', 'y', 'size'] as const).map((k, i) => (
                  <label key={k}>
                    {['Horizontal', 'Vertical', 'Scale'][i]}
                    <input
                      type="range"
                      min={k === 'size' ? 0.1 : 0}
                      max={k === 'size' ? 2 : 1}
                      step=".01"
                      value={placement[k]}
                      onPointerUp={() =>
                        track('placement_adjusted', { axis: k })
                      }
                      onChange={(e) =>
                        setPlacement({
                          ...placement,
                          [k]: Number(e.target.value),
                        })
                      }
                    />
                  </label>
                ))}
              </div>
              <div className="minifig-row">
                <button
                  className="landing-action-button"
                  disabled={!preview}
                  onClick={() =>
                    act('Placing', () =>
                      commit(
                        { ...art, [panel]: preview },
                        'Placed image on ' + labels[panel]
                      )
                    )
                  }
                >
                  Place sticker
                </button>
                <button
                  onClick={() => {
                    setImage('');
                    track('upload_removed');
                  }}
                >
                  Remove upload
                </button>
              </div>
            </>
          )}
          <label>
            AI designer
            <textarea
              value={prompt}
              maxLength={2000}
              placeholder="Give my figure a red racing suit and a confident smile"
              onChange={(e) => setPrompt(e.target.value)}
            />
          </label>
          <button
            className="existing-parts-use"
            disabled={!prompt.trim() && !image}
            onClick={generate}
          >
            <Sparkles size={16} /> Design with AI ·{' '}
            {isSupabaseConfigured ? '10 credits' : 'Local preview'}
          </button>
          <label>
            {hosted ? 'Saved revision' : 'Revision on this device'}
            <select
              value={selected}
              onChange={(e) => {
                const id = e.target.value;
                void act('Opening revision', async () => {
                  if (hosted && id) {
                    const artwork = await accountArt(id);
                    setRows((items) =>
                      items.map((row) =>
                        row.id === id ? { ...row, artwork } : row
                      )
                    );
                  }
                  setSelected(id);
                  setImage('');
                });
              }}
            >
              <option value="">Blank figure</option>
              {rows.map((row, i) => (
                <option key={row.id} value={row.id}>
                  {i + 1} · {row.title}
                </option>
              ))}
            </select>
          </label>
          <button
            className="landing-action-button"
            disabled={!Object.keys(art).length}
            onClick={() => act('Exporting', () => exportSheet(art))}
          >
            <Download size={16} /> Download sticker sheet
          </button>
          {Object.keys(art).length > 0 && (
            <small>
              Print the PNG at 2 × 2 inches and trim each sticker along its
              outline.{' '}
              <a
                href="https://printify.com/app/products/400/generic-brand/kiss-cut-stickers"
                target="_blank"
                rel="noreferrer"
                onClick={() => track('printer_opened')}
              >
                Open sticker printer
              </a>
            </small>
          )}
          <OrderKit owner={owner} art={art} pendingUpload={Boolean(image)} selected={accessories} onSelect={setAccessories} />
        </fieldset>
      </div>
      {busy && <p role="status">{busy}…</p>}
      {error && <p role="alert">{error}</p>}
    </main>
  );
}
