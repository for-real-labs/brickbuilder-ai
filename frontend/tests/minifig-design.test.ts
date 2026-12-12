import { describe, expect, it } from 'vitest';
import { sheetLayout, panelKeys, panels } from '../src/minifig/design';
describe('minifig stickers', () => {
  it('maps each surface to one of the four camera views', () => {
    expect(panelKeys('right')).toEqual(['rightSleeve']);
    expect(panelKeys('back')).toEqual([
      'back',
      'helmetBack',
      'leftLegBack',
      'rightLegBack',
    ]);
  });
  it('keeps every printed panel inside a two inch square at its physical size', () => {
    const slots = sheetLayout(
      Object.fromEntries(panelKeys().map((k) => [k, 'image']))
    );
    expect(slots).toHaveLength(10);
    for (const s of slots) {
      expect(s.width).toBe(panels[s.key].width);
      expect(s.x + s.width).toBeLessThan(50.8);
      expect(s.y + s.height).toBeLessThan(50.8);
    }
    expect(sheetLayout({})).toEqual([]);
  });
});

it('includes a face-only design in the physical sticker sheet', () => {
  expect(sheetLayout({ face: 'face-art' })).toEqual([{ key: 'face', x: 4, y: 3, width: 9, height: 6 }]);
});
