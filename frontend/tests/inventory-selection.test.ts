import { expect, it } from 'vitest';
import { combineInventories } from '../src/hooks/useInventorySelection';

const brick = { part_id: '3001', color_id: 4, quantity: 2 };
const set = { name: 'Castle', source: 'set' as const, parts: [brick] };
const list = { name: 'Extras', source: 'upload' as const, savedListId: 'saved',
  parts: [brick, { ...brick, color_id: 1 }] };

it('combines copies, sets and lists by part and color without changing the sources', () => {
  const combined = combineInventories([{ inventory: set, copies: 6 }, { inventory: list, copies: 1 }]);
  expect(combined?.parts).toEqual([{ ...brick, quantity: 14 }, { ...brick, color_id: 1 }]);
  expect(combined).not.toHaveProperty('savedListId');
  expect(combineInventories([{ inventory: list, copies: 2 }])).not.toHaveProperty('savedListId');
  expect(combineInventories([{ inventory: list, copies: 1 }])).toBe(list);
  expect(brick.quantity).toBe(2);
  expect(combineInventories([])).toBeNull();
});

it('rejects totals beyond the generation limit', () => {
  expect(() => combineInventories([{ inventory: set, copies: 50001 }])).toThrow(/100,000/);
});
