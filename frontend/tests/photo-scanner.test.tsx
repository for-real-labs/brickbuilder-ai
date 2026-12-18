import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter } from 'react-router-dom';
import { HelmetProvider } from 'react-helmet-async';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import PhotoScannerPage from '../src/pages/PhotoScannerPage';
import * as uploads from '../src/utils/prepareImageUpload';
import { groupScanRegions, PhotoScannerApi, type ScanRegion, type PhotoScan } from '../src/services/photoScannerApi';
import { SavedLists, SaveConflict } from '../src/services/savedPartsLists';
const auth = vi.hoisted(() => ({ user: null as null | { id: string; email: string }, loading: false, isSupabaseConfigured: true, signOut: vi.fn() }));
vi.mock('../src/contexts/AuthContext', () => ({ useAuth: () => auth }));
vi.mock('posthog-js', () => ({ default: { capture: vi.fn() } }));
const match = { id: '3001', name: 'Brick 2 x 4', score: .92, image_url: null };
const region = (id: string, changes = {}): ScanRegion => ({ id, box: [0, 0, 30, 30], match, candidates: [match, { ...match, id: '3002' }], status: 'identified', excluded: false, reviewed: false, ...changes });
const snapshot: PhotoScan = { id: 'test', width: 100, height: 100, status: 'complete', regions: [region('1'), region('2'), region('3', { match: null, status: 'failed' })], completed: 3, tiles_done: 1, tiles_total: 1, warnings: [], elapsed_seconds: 12, duplicates_removed: 0, retries: 0 };
let host: HTMLDivElement, root: ReturnType<typeof createRoot>;
const list = { id: 'saved', name: 'Bulk bin', revision: 3, piece_count: 1, parts: [{ part_id: '3001', color_id: 4, quantity: 1 }] };
beforeEach(() => { auth.user = null; auth.isSupabaseConfigured = true; sessionStorage.clear(); localStorage.clear(); host = document.createElement('div'); document.body.append(host); root = createRoot(host); vi.spyOn(PhotoScannerApi, 'asset').mockResolvedValue('blob:photo'); vi.spyOn(PhotoScannerApi, 'access').mockResolvedValue({ allowed: false }); vi.spyOn(SavedLists, 'page').mockResolvedValue([list]); vi.spyOn(SavedLists, 'get').mockResolvedValue(list); URL.revokeObjectURL = vi.fn(); });
afterEach(() => { act(() => root.unmount()); host.remove(); vi.restoreAllMocks(); });
const mount = async () => act(async () => { root.render(<HelmetProvider><MemoryRouter><PhotoScannerPage /></MemoryRouter></HelmetProvider>); });
function allow(status = 'complete') { auth.user = { id: 'jake', email: 'jake@brickbuilder.ai' }; sessionStorage.setItem('photo-scanner:jake', 'test'); vi.spyOn(PhotoScannerApi, 'access').mockResolvedValue({ allowed: true }); vi.spyOn(PhotoScannerApi, 'get').mockResolvedValue({ ...snapshot, status }); }
const button = (label: string) => [...host.querySelectorAll('button')].find(el => el.textContent?.trim() === label)!;
const click = async (label: string) => act(async () => button(label).click());
const selectList = async () => act(async () => { (host.querySelector('.saved-list-picker li button') as HTMLButtonElement).click(); });
async function setField(control: HTMLInputElement | HTMLSelectElement, value: string) {
  const select = control instanceof HTMLSelectElement;
  await act(async () => {
    Object.getOwnPropertyDescriptor(select ? HTMLSelectElement.prototype : HTMLInputElement.prototype, 'value')!.set!.call(control, value);
    control.dispatchEvent(new Event(select ? 'change' : 'input', { bubbles: true }));
  });
}

it('requires a list before either scan mode and restores the selected list for the owner', async () => {
  allow();
  await mount();
  expect(button('Choose photo').disabled).toBe(true);
  expect(host.textContent).not.toContain('Single-part scanner');
  await selectList();
  expect(button('Choose photo').disabled).toBe(false);
  expect(host.textContent).toContain('Scanning intoBulk bin');
  expect(JSON.parse(localStorage.getItem('photo-scanner-list:jake')!)).toEqual({ id: list.id });
  await act(async () => { root.unmount(); });
  root = createRoot(host);
  await mount();
  expect(button('Choose photo').disabled).toBe(false);
  expect(host.textContent).toContain('Bulk bin');
});

it('creates a named destination and saves it when the first colored match is added', async () => {
  allow();
  const save = vi.spyOn(SavedLists, 'save').mockResolvedValue({ ...list, name: 'My spread', piece_count: 1 });
  await mount();
  await setField(host.querySelector('.scanner-destination input')!, 'My spread');
  await click('Create list');
  expect(button('Choose photo').disabled).toBe(false);
  expect(save).not.toHaveBeenCalled();
  expect(host.querySelectorAll('.scanner-transfer select')).toHaveLength(2);
  await setField(host.querySelector('.scanner-transfer select')!, '0');
  await click('Add 1 to list');
  expect(save).toHaveBeenCalledWith('jake', expect.any(String), undefined, 'My spread', [{ part_id: '3001', color_id: 0, quantity: 1 }]);
  expect(host.querySelectorAll('.scanner-transfer select')).toHaveLength(1);
  expect(host.textContent).toContain('1 piece from this scan saved');
});

it('prefills a color per region, leaves missing suggestions blank, and saves an override', async () => {
  allow();
  vi.mocked(PhotoScannerApi.get).mockResolvedValue({ ...snapshot, regions: [
    region('1', { color_candidates: [{ id: '11', score: .8 }, { id: '5', score: .6 }] }),
    region('2'),
  ] });
  const save = vi.spyOn(SavedLists, 'save').mockResolvedValue({ ...list, piece_count: 2 });
  await mount();
  await selectList();
  const [first, second] = host.querySelectorAll<HTMLSelectElement>('.scanner-transfer select');
  expect(first.value).toBe('0');
  expect(second.value).toBe('');
  expect(first.querySelector('optgroup')?.label).toBe('Brickognize suggestions');
  await setField(first, '4');
  await click('Add 1 to list');
  expect(save).toHaveBeenCalledWith('jake', list.id, list.revision, list.name, [{ part_id: '3001', color_id: 4, quantity: 2 }]);
});

it('merges reviewed results into the selected list and retains colors after a save conflict', async () => {
  allow();
  const save = vi.spyOn(SavedLists, 'save').mockRejectedValueOnce(new SaveConflict())
    .mockResolvedValue({ ...list, revision: 4, piece_count: 3 });
  await mount();
  await selectList();
  const [first, second] = host.querySelectorAll<HTMLSelectElement>('.scanner-transfer select');
  await setField(first, '4');
  await setField(second, '14');
  await click('Add 2 to list');
  expect(first.value).toBe('4');
  expect(host.textContent).toContain('Reopen this list');
  await click('Change list');
  await selectList();
  await click('Add 2 to list');
  expect(save).toHaveBeenLastCalledWith('jake', list.id, list.revision, list.name, [
    { part_id: '3001', color_id: 4, quantity: 2 }, { part_id: '3001', color_id: 14, quantity: 1 },
  ]);
  expect(host.textContent).toContain('2 pieces from this scan saved');
});
it('groups one selected identity per region, excluding false detections and unmatched', () => {
 const groups = groupScanRegions([region('1'), region('2'), region('3', { excluded: true }), region('4', { match: null })]);
 expect(groups).toHaveLength(1); expect(groups[0].regions.map(r => r.id)).toEqual(['1', '2']);
});
it.each([null, { id: 'other', email: 'other@example.com' }])('blocks page and API calls for %j', async user => {
 auth.user = user; const access = vi.spyOn(PhotoScannerApi, 'access'); await mount(); expect(host.textContent).toContain('Private prototype'); expect(host.querySelector('input[type=file]')).toBeNull(); if (user) expect(access).toHaveBeenCalledOnce(); else expect(access).not.toHaveBeenCalled();
});
it('requires server approval before exposing upload', async () => {
 auth.user = { id: 'jake', email: 'jake@brickbuilder.ai' }; vi.spyOn(PhotoScannerApi, 'access').mockRejectedValue(new Error('Connection failed')); await mount(); expect(host.textContent).toContain('Photo Scanner is unavailable'); expect(host.querySelector('input[type=file]')).toBeNull();
});
it('restores partial results, reviews and excludes a false detection', async () => {
 allow(); const save = vi.spyOn(PhotoScannerApi, 'review').mockResolvedValue({ ...snapshot, regions: [region('1', { excluded: true }), region('2'), snapshot.regions[2]] }); await mount(); expect(host.textContent).toContain('×2'); expect(host.textContent).toContain('failed');
 expect(host.textContent).toContain('SAM 3.1 + Brickognize');
 await act(async () => { (host.querySelector('.scanner-region-links button') as HTMLButtonElement).click(); });
 await act(async () => [...host.querySelectorAll('button')].find(button => button.textContent === 'Exclude detection')!.click()); expect(save).toHaveBeenCalledWith('test', '1', { excluded: true }); expect(host.textContent).toContain('×1');
});
it('cancels and retains partial results', async () => {
 allow('identifying'); const cancel = vi.spyOn(PhotoScannerApi, 'cancel').mockResolvedValue({ ...snapshot, status: 'cancelled' }); await mount(); await act(async () => [...host.querySelectorAll('button')].find(button => button.textContent === 'Cancel scan')!.click()); expect(cancel).toHaveBeenCalledWith('test'); expect(host.textContent).toContain('partial results saved'); expect(host.textContent).toContain('×2');
});
it('removes private results on account switch', async () => {
 allow(); await mount(); auth.user = { id: 'other', email: 'other@example.com' }; vi.mocked(PhotoScannerApi.access).mockResolvedValue({ allowed: false }); await mount(); expect(host.textContent).not.toContain('Brick 2 x 4'); expect(host.querySelector('img')).toBeNull();
});

it('keeps the scanner destination through sign-in', async () => {
 await mount(); expect(host.querySelector('a[href="/login?next=%2Fphoto-scanner"]')).not.toBeNull();
 expect(host.textContent).toContain('approved account');
});
it('explains local anonymous mode and links to the live scanner', async () => {
 auth.isSupabaseConfigured = false; await mount();
 expect(host.textContent).toContain('local workspace is not signed in');
 expect(host.querySelector('a[href="https://brickbuilder.ai/photo-scanner"]')).not.toBeNull();
});
it('identifies the wrong account without running a scan', async () => {
 auth.user = { id: 'other', email: 'other@example.com' }; const access = vi.spyOn(PhotoScannerApi, 'access'); await mount();
 expect(host.textContent).toContain('other@example.com'); expect(host.textContent).toContain('Switch account'); expect(access).toHaveBeenCalledOnce(); expect(host.querySelector('input[type=file]')).toBeNull();
});

it('uploads a 960 px first pass and retries from the original photo at 1600 px', async () => {
  auth.user = { id: 'jake', email: 'jake@brickbuilder.ai' };
  vi.spyOn(PhotoScannerApi, 'access').mockResolvedValue({ allowed: true });
  const original = new File(['original'], 'spread.jpg', { type: 'image/jpeg' });
  const quick = new File(['quick'], 'spread.jpg', { type: 'image/jpeg' });
  const detailed = new File(['detail'], 'spread.jpg', { type: 'image/jpeg' });
  const prepare = vi.spyOn(uploads, 'prepareImageUpload')
    .mockResolvedValueOnce(quick)
    .mockResolvedValueOnce(detailed);
  const start = vi.spyOn(PhotoScannerApi, 'start')
    .mockResolvedValueOnce({ ...snapshot, width: 960, height: 720 })
    .mockResolvedValueOnce({ ...snapshot, id: 'detail', width: 1600, height: 1200 });
  vi.stubGlobal('URL', class extends URL { static createObjectURL = vi.fn(() => 'blob:preview'); });
  try {
    await mount();
    await selectList();
    const input = host.querySelector<HTMLInputElement>('input[aria-label="Choose a photo"]')!;
    Object.defineProperty(input, 'files', { value: [original] });
    await act(async () => input.dispatchEvent(new Event('change', { bubbles: true })));
    expect(prepare).toHaveBeenNthCalledWith(1, original, expect.objectContaining({
      maxDimension: 960, resizeDirectFormats: true,
    }));
    expect(start).toHaveBeenNthCalledWith(1, quick);
    const retry = [...host.querySelectorAll('button')].find(button => button.textContent === 'Retry with more detail')!;
    await act(async () => retry.click());
    expect(prepare).toHaveBeenNthCalledWith(2, original, expect.objectContaining({
      maxDimension: 1600, resizeDirectFormats: true,
    }));
    expect(start).toHaveBeenNthCalledWith(2, detailed);
    expect(host.textContent).not.toContain('Retry with more detail');
  } finally { vi.unstubAllGlobals(); }
});
