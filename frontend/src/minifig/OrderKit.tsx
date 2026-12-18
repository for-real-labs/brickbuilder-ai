import { useEffect, useState } from 'react';
import posthog from 'posthog-js';
import { authenticatedApiFetch } from '../services/apiFetch';
import { BUILDER_API_BASE_URL } from '../services/pipAgentApi';
import { stickerSheet, type Artwork } from './design';

export type Accessory = { group: string; name: string; sku: string; cents: number; part_id: string; color: number };
type Catalog = { base_cents: number; accessory_shipping_cents: number; options: Accessory[] };
const dollars = (cents: number) => (cents / 100).toLocaleString('en-US', {style: 'currency', currency: 'USD'});

export function OrderKit({ art, pendingUpload, selected, onSelect, owner }: {
  art: Artwork; pendingUpload: boolean; selected: Accessory[]; onSelect: (parts: Accessory[]) => void; owner: string;
}) {
  const [catalog, setCatalog] = useState<Catalog>();
  const [error, setError] = useState('');
  const [opening, setOpening] = useState(false);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    authenticatedApiFetch(BUILDER_API_BASE_URL + '/minifig/catalog', {signal: controller.signal})
      .then(async r => { if (!r.ok) throw new Error(); return await r.json() as Catalog; })
      .then(data => {
        if (controller.signal.aborted) return;
        setCatalog(data);
        const saved = sessionStorage.getItem('minifig-accessories:' + owner)?.split(',') || [];
        onSelect(data.options.filter(p => saved.includes(p.sku)));
      }).catch(() => { if (!controller.signal.aborted) setError('Could not load order prices.'); });
    return () => controller.abort();
  }, [attempt, onSelect, owner]);
  if (!catalog) return error ? <button onClick={() => { setError(''); setAttempt(v => v + 1); posthog.capture('minifig_price_retried'); }}>Retry loading order prices</button> : <p>Loading order prices…</p>;
  const shipping = selected.length ? catalog.accessory_shipping_cents : 0;
  const total = catalog.base_cents + shipping + selected.reduce((n, p) => n + p.cents, 0);
  async function checkout() {
    setError(''); setOpening(true);
    posthog.capture('minifig_checkout_started', { accessory_count: selected.length, total_cents: total });
    try {
      const result = await authenticatedApiFetch(BUILDER_API_BASE_URL + '/minifig/checkout', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ sheet: await stickerSheet(art), accessories: selected.map(p => p.sku), total_cents: total })
      });
      const data = await result.json();
      if (!result.ok || !data.url) throw new Error(typeof data.detail === 'string' ? data.detail : 'Could not open checkout.');
      window.location.assign(data.url);
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Please try again.'); setOpening(false); }
  }
  return <section className="minifig-kit" aria-label="Order your minifig">
    <h2>Order your minifig</h2>
    <p>One blank figure and your custom face and body stickers. Base color varies. US shipping included. Trim and apply the stickers at home.</p>
    {Array.from(new Set(catalog.options.map(p => p.group))).map(group => <label key={group}>{group}
      <select disabled={opening} value={selected.find(p => p.group === group)?.sku || ''} onChange={e => {
        const choice = catalog.options.find(p => p.sku === e.target.value);
        const next = selected.filter(p => p.group !== group).concat(choice ? [choice] : []);
        onSelect(next); sessionStorage.setItem('minifig-accessories:' + owner, next.map(p => p.sku).join(','));
        posthog.capture('minifig_accessory_selected', {group, sku: choice?.sku});
      }}>
        <option value="">None</option>
        {catalog.options.filter(p => p.group === group).map(p => <option value={p.sku} key={p.sku}>{p.name} (+{dollars(p.cents)})</option>)}
      </select>
    </label>)}
    <dl><div><dt>Figure and stickers</dt><dd>{dollars(catalog.base_cents)}</dd></div>
      {selected.map(p => <div key={p.sku}><dt>{p.name}</dt><dd>{dollars(p.cents)}</dd></div>)}
      {shipping > 0 && <div><dt>Accessory shipping</dt><dd>{dollars(shipping)}</dd></div>}
    </dl>
    <button className="existing-parts-use" disabled={opening || pendingUpload || !Object.keys(art).length} onClick={checkout}>
      {opening ? 'Opening checkout…' : 'Order minifig · ' + dollars(total)}
    </button>
    {pendingUpload && <small>Place your uploaded sticker to order this design.</small>}
    {error && <p role="alert">{error}</p>}
  </section>;
}
