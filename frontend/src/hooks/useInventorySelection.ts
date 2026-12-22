import { useState } from 'react';
import { mergeParts } from '../services/savedPartsLists';
import type { InventorySource, PartsInventory } from '../services/partsInventoryApi';

export type InventoryEntry = { inventory: PartsInventory; copies: number };

export function inventorySources(entries: InventoryEntry[]): InventorySource[] {
  return entries.map(({ inventory, copies }) => ({
    kind: inventory.savedListId ? 'saved_list' : inventory.source,
    name: inventory.name,
    copies,
    list_id: inventory.savedListId,
    set_num: inventory.source === 'set' ? inventory.name.match(/\(([\w-]+)\)$/)?.[1] : undefined,
  }));
}

export function combineInventories(entries: InventoryEntry[]): PartsInventory | null {
  if (!entries.length) return null;
  const { inventory, copies } = entries[0];
  if (entries.length === 1 && copies === 1) return inventory;

  const parts = mergeParts([], entries.flatMap(entry => entry.inventory.parts.map(part => ({
    ...part, quantity: part.quantity * entry.copies,
  }))));
  // A composite must never resolve back to one saved list on the server.
  return {
    name: entries.length === 1 ? inventory.name : 'your combined parts',
    source: entries.length === 1 ? inventory.source : 'upload',
    parts,
  };
}

export function useInventorySelection() {
  const [selection, setSelection] = useState<{ entries: InventoryEntry[]; inventory: PartsInventory | null }>({
    entries: [], inventory: null,
  });
  const [error, setError] = useState('');
  function update(entries: InventoryEntry[]) {
    try {
      setSelection({ entries, inventory: combineInventories(entries) });
      setError('');
      return true;
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not combine these parts.');
      return false;
    }
  }
  return { ...selection, update, error };
}
