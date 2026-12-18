import { readFileSync } from 'node:fs';
import { expect, it, vi } from 'vitest';
import { notify, snapshot } from '../scripts/indexnow.mjs';

const home = 'https://brickbuilder.ai/';
const load = (page, url = home) => async path => path.endsWith('sitemap.xml')
  ? `<urlset><url><loc>${home}</loc></url><url><loc>${url}</loc></url></urlset>` : page;
const html = `<link rel="canonical" href="${home}"><div id="root"><h1>Build</h1></div>`;

it('ignores bundle churn and detects updated page text', async () => {
  const initial = await snapshot(load(html));
  expect(await snapshot(load(html + '<script src="/new.js"></script>'))).toEqual(initial);
  expect(await snapshot(load(html.replace('Build', 'Create')))).not.toEqual(initial);
});

it('rejects foreign links and incomplete or excluded pages', async () => {
  await expect(snapshot(load(html, 'https://example.org/'))).rejects.toThrow('sitemap');
  for (const page of ['', html.replace(home, home + 'other'), html + '<meta name="robots" content="noindex">']) {
    await expect(snapshot(load(page))).rejects.toThrow('indexability');
  }
});

it('submits only changed, added and removed URLs with the deployed public key', async () => {
  const request = vi.fn().mockResolvedValue({ status: 202 });
  const previous = { [home]: 'a', [home + 'old']: 'a', [home + 'blog']: 'a' };
  await notify(previous, previous, request);
  expect(request).not.toHaveBeenCalled();
  await notify(previous, { [home]: 'a', [home + 'new']: 'a', [home + 'blog']: 'b' }, request);
  const [endpoint, options] = request.mock.calls[0];
  expect(endpoint).toBe('https://api.indexnow.org/indexnow');
  const { host, key, urlList } = JSON.parse(options.body);
  expect(host).toBe('brickbuilder.ai');
  expect(readFileSync(`public/${key}.txt`, 'utf8').trim()).toBe(key);
  const config = JSON.parse(readFileSync('vercel.json', 'utf8'));
  expect('/' + key + '.txt').not.toMatch(new RegExp(`^${config.rewrites.at(-1).source}$`));
  expect(urlList.sort()).toEqual(['blog', 'new', 'old'].map(path => home + path));
  await expect(notify({}, previous, async () => ({ status: 429 }))).rejects.toThrow('429');
});
