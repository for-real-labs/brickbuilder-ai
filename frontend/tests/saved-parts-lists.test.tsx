import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { DashboardPartsLists } from '../src/components/PartsListEditor';
import { ScannerPartsList } from '../src/components/PhotoScanDestination';
import { ExistingPartsDesigner } from '../src/components/ExistingPartsDesigner';
import { SavedListPicker } from '../src/components/SavedListPicker';
import { mergeParts, SavedLists, SaveConflict } from '../src/services/savedPartsLists';
import { PartsInventoryApi } from '../src/services/partsInventoryApi';
import { recognizeParts } from '../src/services/brickognizeApi';
import { PhotoScannerApi, type PhotoScan } from '../src/services/photoScannerApi';
import { loadPartsListNames } from '../src/utils/partsListCatalog';

vi.mock('posthog-js', () => ({ default: { capture: vi.fn() } }));
vi.mock('../src/contexts/AuthContext', () => ({ useAuth: () => ({ session: { user: { id: 'owner' } } }) }));
vi.mock('../src/services/brickognizeApi', async importOriginal => ({
  ...await importOriginal<typeof import('../src/services/brickognizeApi')>(), recognizeParts: vi.fn(),
}));
vi.mock('../src/utils/partsListCatalog', async importOriginal => ({
  ...await importOriginal<typeof import('../src/utils/partsListCatalog')>(), loadPartsListNames: vi.fn(),
}));
const brick = { part_id: '3001', color_id: 4, quantity: 2 };
const list = { id: 'saved', name: 'Bulk bin', parts: [brick], revision: 1, piece_count: 2 };
let host: HTMLDivElement, root: ReturnType<typeof createRoot>;
beforeEach(() => {
  host = document.createElement('div'); document.body.append(host); root = createRoot(host);
  vi.spyOn(SavedLists, 'page').mockResolvedValue([list]);
  vi.spyOn(SavedLists, 'get').mockResolvedValue(list);
  vi.spyOn(SavedLists, 'save').mockResolvedValue(list);
  vi.mocked(loadPartsListNames).mockResolvedValue({ '3001': 'Brick 2 x 4', '3040b': 'Slope Brick 45 2 x 1' });
  sessionStorage.clear();
});
afterEach(() => { act(() => root.unmount()); host.remove(); vi.restoreAllMocks(); });
const render = async (el: React.ReactNode) => act(async () => root.render(el));
const click = async (text: string) => act(async () => {
  [...host.querySelectorAll('button')].find(button => button.textContent?.includes(text))!.click();
});
async function field(label: string, value: string) {
  const control = [...host.querySelectorAll('label')].find(el => el.textContent?.startsWith(label))!.querySelector('input,select')!;
  const select = control instanceof HTMLSelectElement;
  await act(async () => {
    Object.getOwnPropertyDescriptor(select ? HTMLSelectElement.prototype : HTMLInputElement.prototype, 'value')!.set!.call(control, value);
    control.dispatchEvent(new Event(select ? 'change' : 'input', { bubbles: true }));
  });
}
async function file(label: string) {
  const input = host.querySelector(`input[aria-label="${label}"]`)!;
  Object.defineProperty(input, 'files', { configurable: true, value: [new File(['file'], 'bricks.ldr')] });
  await act(async () => input.dispatchEvent(new Event('change', { bubbles: true })));
}

it('reviews the top photo match and adds it to the selected destination after collapsing', async () => {
  vi.mocked(recognizeParts).mockResolvedValue([{ id: '3001', name: 'Brick 2 × 4', score: .92, imageUrl: null,
    colorSuggestions: [{ colorId: 1, score: .8 }] }]);
  const onAdd = vi.fn().mockResolvedValue(true);
  await render(<ScannerPartsList disabled={false} onAdd={onAdd} />);
  await click('Single-part scanner'); await file('Upload a photo of LEGO parts');
  expect(host.textContent).toContain('Brick 2 × 4');
  expect(host.querySelector<HTMLSelectElement>('.part-entry select')?.value).toBe('1');
  await field('Color', '4'); await field('Quantity', '2');
  await click('Single-part scanner'); await click('Single-part scanner'); await click('Add to list');
  expect(onAdd).toHaveBeenCalledWith([brick]);
});

it('shows dashboard scanning when access is approved', async () => {
  await render(<DashboardPartsLists owner="owner" allowPhoto />);
  await click('Create parts list');
  expect(host.textContent!.indexOf('Scan multiple parts')).toBeLessThan(host.textContent!.indexOf('Scan one part'));
  await click('Scan one part');
  expect(host.querySelector('input[aria-label="Upload a photo of LEGO parts"]')).not.toBeNull();
});

it('hides dashboard scanning from other accounts and keeps manual entry and imports available', async () => {
  await render(<DashboardPartsLists owner="owner" allowPhoto={false} />);
  await click('Create parts list');
  expect(host.textContent).not.toContain('Scan one part');
  expect(host.textContent).not.toContain('Scan multiple parts');
  expect(host.querySelector('input[type=file]')).toBeNull();
  await field('List name', 'My bricks');
  await field('Part number', '3001');
  await field('Color', '4');
  await field('Quantity', '2');
  await click('Add to list');
  await click('Save list');
  expect(SavedLists.save).toHaveBeenCalledWith('owner', expect.any(String), undefined, 'My bricks', [brick]);
  await click('Import parts');
  expect(host.querySelector('input[aria-label="Upload parts list"]')).not.toBeNull();
});

it('combines an existing list with an LDR import, preserving colors and handling stale revisions', async () => {
  vi.spyOn(PartsInventoryApi, 'upload').mockResolvedValue({ inventory: { name: 'Import', source: 'upload', parts: [brick] }, unavailable: [] });
  vi.mocked(SavedLists.save).mockRejectedValueOnce(new SaveConflict());
  await render(<DashboardPartsLists owner="owner" />); await click('Bulk bin');
  await click('Import parts'); await file('Upload parts list'); await click('Save list');
  expect(SavedLists.save).toHaveBeenCalledWith('owner', 'saved', 1, 'Bulk bin', [{ ...brick, quantity: 4 }]);
  expect(host.textContent).toContain('A saved version already exists');
  await click('Save as a separate list');
  expect(vi.mocked(SavedLists.save).mock.lastCall?.[1]).not.toBe('saved');
  expect(host.textContent).toContain('Saved to Your parts lists');
});

it('shows named parts and pictures, paginates rows, and filters by swatch and type', async () => {
  vi.mocked(SavedLists.get).mockResolvedValue({ ...list, parts: [brick,
    ...Array.from({ length: 19 }, (_, index) => ({ part_id: String(1000 + index), color_id: 4, quantity: 1 })),
    { part_id: '3040b', color_id: 1, quantity: 1 },
  ] });
  await render(<DashboardPartsLists owner="owner" />);
  await click('Bulk bin');
  expect(host.querySelector('.parts-list-row strong')?.textContent).toBe('Brick 2 x 4');
  expect(host.querySelector('.parts-list-row img')?.getAttribute('src')).toContain('/5/3001.png');
  expect(host.querySelectorAll('.parts-list-row')).toHaveLength(20);
  expect(host.textContent).not.toContain('Remove from list');
  await click('More parts');
  expect(host.querySelector('.parts-list-row strong')?.textContent).toBe('Slope Brick 45 2 x 1');
  await click('All colors');
  const red = [...host.querySelectorAll('.parts-color-options button')].find(button => button.textContent === 'Red')!;
  expect(red.querySelector('.parts-color-swatch')).not.toBeNull();
  await act(async () => { (red as HTMLButtonElement).click(); });
  expect(host.querySelectorAll('.parts-list-row')).toHaveLength(20);
  await field('Filter by brick type', 'Rectangular bricks');
  expect(host.querySelectorAll('.parts-list-row')).toHaveLength(1);
});

it('replaces a viewed part and preserves its quantity when the user edits the ID and selects a color', async () => {
  await render(<DashboardPartsLists owner="owner" allowPhoto />);
  await click('Bulk bin');
  await click('View');
  expect(host.querySelector('.parts-list-detail')?.textContent).toContain('Rectangular bricks · ×2');
  expect(host.querySelector('.parts-list-detail button.parts-list-replace-photo')).not.toBeNull();
  await field('Part ID', '3040b');
  await act(async () => { (host.querySelector('.parts-list-detail .parts-color-trigger') as HTMLButtonElement).click(); });
  await act(async () => {
    ([...host.querySelectorAll('.parts-list-detail .parts-color-options button')]
      .find(button => button.textContent === 'Blue') as HTMLButtonElement).click();
  });
  await act(async () => {
    host.querySelector('.parts-list-detail form')!.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }));
  });
  await click('Save list');
  expect(SavedLists.save).toHaveBeenCalledWith('owner', 'saved', 1, 'Bulk bin', [{ part_id: '3040b', color_id: 1, quantity: 2 }]);
});

it('reviews and stages a multi-part scan inside the selected list', async () => {
  const match = { id: '3001', name: 'Brick 2 x 4', score: .96, image_url: null };
  const scan: PhotoScan = { id: 'spread', width: 100, height: 100, status: 'complete', completed: 1,
    tiles_done: 1, tiles_total: 1, warnings: [], elapsed_seconds: 1, duplicates_removed: 0, retries: 0,
    regions: [{ id: '1', box: [0, 0, 20, 20], status: 'identified', candidates: [match],
      match, color_candidates: [{ id: '5', score: .9 }], excluded: false, reviewed: false }],
  };
  vi.spyOn(PhotoScannerApi, 'get').mockResolvedValue(scan);
  vi.spyOn(PhotoScannerApi, 'asset').mockRejectedValue(new Error('Test image unavailable'));
  sessionStorage.setItem('photo-scanner:owner:list:saved', scan.id);
  await render(<DashboardPartsLists owner="owner" allowPhoto />);
  await click('Bulk bin');
  await click('Scan multiple parts');
  expect(PhotoScannerApi.get).toHaveBeenCalledWith('spread', expect.any(AbortSignal));
  expect(host.querySelector('.scanner-comparison')?.textContent).toContain('LDraw · Red');
  await click('Add 1 to list');
  expect(SavedLists.save).not.toHaveBeenCalled();
  await click('Save list');
  expect(SavedLists.save).toHaveBeenCalledWith('owner', 'saved', 1, 'Bulk bin', [{ ...brick, quantity: 3 }]);
});

it('opens a saved list for the owner', async () => {
  const choose = vi.fn();
  await render(<SavedListPicker owner="owner" onChoose={choose} />); await click('Bulk bin');
  expect(SavedLists.get).toHaveBeenCalledWith('owner', 'saved', expect.any(AbortSignal));
  expect(choose).toHaveBeenCalledWith(list);
});

it('selects a saved list as the inventory in Design from Existing Parts', async () => {
  const onSelect = vi.fn();
  await render(<ExistingPartsDesigner onSelect={onSelect} />);
  expect(SavedLists.page).not.toHaveBeenCalled();
  await click('Your parts lists');
  expect(SavedLists.page).toHaveBeenCalledWith('owner', 0, expect.any(AbortSignal));
  await click('Bulk bin');
  expect(SavedLists.get).toHaveBeenCalledWith('owner', 'saved', expect.any(AbortSignal));
  expect(onSelect).toHaveBeenCalledWith({ name: 'Bulk bin', source: 'upload', parts: [brick], savedListId: list.id });
});

it('sets the quantity to the amount entered in the part details', async () => {
  await render(<DashboardPartsLists owner="owner" />);
  await click('Bulk bin');
  await click('View');
  const details = host.querySelector('.parts-list-detail')!;
  const input = details.querySelector<HTMLInputElement>('input[type=number]')!;
  expect(input.value).toBe('2');
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(input, '7');
    input.dispatchEvent(new Event('input', { bubbles: true }));
  });
  await act(async () => { details.querySelector('form')!.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true })); });
  expect(host.querySelector('.parts-list-row b')?.textContent).toBe('×7');
  await click('Save list');
  expect(SavedLists.save).toHaveBeenCalledWith('owner', list.id, list.revision, list.name, [{ ...brick, quantity: 7 }]);
});

it('merges equivalent LDraw IDs while keeping different colors separate', () => {
  expect(mergeParts([brick], [{ ...brick, part_id: '3001.DAT' }, { ...brick, color_id: 0 }]))
    .toEqual([{ ...brick, quantity: 4 }, { ...brick, color_id: 0 }]);
  for (const entry of [{ quantity: 99999 }, { quantity: .5 }, { part_id: 'a/b' }, { color_id: 16 }, { color_id: 24 }])
    expect(() => mergeParts([brick], [{ ...brick, ...entry }])).toThrow();
});
