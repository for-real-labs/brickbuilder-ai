import { createHash } from 'node:crypto';
import { existsSync, readFileSync, writeFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
import { JSDOM } from 'jsdom';

const origin = 'https://brickbuilder.ai';
const key = '1d2edd14df15b922c7ec472bcd3bb0e5';

async function read(url) {
  const response = await fetch(url, { redirect: 'error', signal: AbortSignal.timeout(15000) });
  if (response.status !== 200) throw new Error(`${url} returned ${response.status}`);
  return response.text();
}

export async function snapshot(load = read) {
  const xml = await load(origin + '/sitemap.xml');
  const sitemap = new JSDOM(xml, { contentType: 'text/xml' }).window.document;
  const urls = [...sitemap.querySelectorAll('urlset > url > loc')].map(node => node.textContent.trim());
  if (!urls.includes(origin + '/') || urls.some(url => !url.startsWith(origin + '/') || new URL(url).origin !== origin)) {
    throw new Error('Invalid production sitemap');
  }
  const pages = {};
  for (const url of urls) {
    const { window } = new JSDOM(await load(url));
    const doc = window.document;
    if (doc.querySelector('link[rel="canonical"]')?.href !== url ||
        !doc.querySelector('#root h1') || /noindex/i.test(doc.querySelector('meta[name="robots"]')?.content ?? '')) {
      throw new Error(`Check indexability of ${url}`);
    }
    // Ignore hashed bundle names and CSS changes on unrelated deployments.
    const content = [...doc.querySelectorAll('title, meta[name="description"], meta[property^="og:"], script[type="application/ld+json"], #root')]
      .map(node => node.content ?? node.textContent);
    pages[url] = createHash('sha256').update(JSON.stringify(content)).digest('hex');
    window.close();
  }
  return pages;
}

export async function notify(previous, current, request = fetch) {
  const urls = new Set([...Object.keys(previous), ...Object.keys(current)]);
  const urlList = [...urls].filter(url => url.startsWith(origin + '/') && previous[url] !== current[url]);
  if (!urlList.length) return;
  const response = await request('https://api.indexnow.org/indexnow', {
    method: 'POST', redirect: 'error', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ host: 'brickbuilder.ai', key, urlList }),
  });
  if (![200, 202].includes(response.status)) throw new Error(`IndexNow returned ${response.status}`);
  console.log('IndexNow response', response.status, urlList);
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const state = '.indexnow.json';
  const current = await snapshot();
  console.log('Validated production pages:', Object.keys(current).length);
  if (process.argv.includes('--submit')) {
    if ((await read(`${origin}/${key}.txt`)).trim() !== key) throw new Error('IndexNow key is not live');
    const previous = existsSync(state) ? JSON.parse(readFileSync(state, 'utf8')) : {};
    await notify(previous, current);
    writeFileSync(state, JSON.stringify(current));
  }
}
