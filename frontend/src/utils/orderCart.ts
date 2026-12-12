export const MAX_CART_KITS = 10;

export type CartKit = { generation_id: string; quantity: number };
export type CartModel = CartKit & {
  name?: string;
  image?: string;
  orderNameOverride?: string;
};
export type SavedCart = { models: CartModel[]; entryKey?: string };

export function readOrderCart(key: string): SavedCart | null {
  try {
    const saved = JSON.parse(localStorage.getItem(key) || 'null');
    if (!Array.isArray(saved?.models)) return null;
    const models: CartModel[] = [];
    for (const model of saved.models) {
      if (typeof model?.generation_id !== 'string' || !model.generation_id ||
          models.some(item => item.generation_id === model.generation_id)) continue;
      models.push({
        generation_id: model.generation_id,
        quantity: validKitQuantity(model.quantity),
        name: typeof model.name === 'string' ? model.name : undefined,
        image: typeof model.image === 'string' ? model.image : undefined,
        orderNameOverride: typeof model.orderNameOverride === 'string' ? model.orderNameOverride : undefined,
      });
      if (models.length === MAX_CART_KITS) break;
    }
    return { models, entryKey: saved.entryKey };
  } catch {
    return null;
  }
}

export function validKitQuantity(quantity: unknown): number {
  return typeof quantity === 'number' && Number.isInteger(quantity) && quantity >= 1 && quantity <= 99 ? quantity : 1;
}

export function matchesQuotedCart(models: CartKit[], quoted?: CartKit[] | null): boolean {
  return models.length === 1 || (quoted !== undefined && quoted !== null && quoted.length === models.length && models.every((model, index) =>
    model.generation_id === quoted[index].generation_id && model.quantity === quoted[index].quantity));
}
