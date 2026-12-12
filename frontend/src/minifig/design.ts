export const sides = ['front', 'right', 'back', 'left'] as const;
export type Side = typeof sides[number];
export const panels = {
  chest: { side: 'front', width: 11, height: 11 },
  face: { side: 'front', width: 9, height: 6 },
  back: { side: 'back', width: 11, height: 11 },
  helmetBack: { side: 'back', width: 9, height: 6 },
  rightSleeve: { side: 'right', width: 4, height: 7 },
  leftSleeve: { side: 'left', width: 4, height: 7 },
  leftLeg: { side: 'front', width: 6, height: 8 },
  rightLeg: { side: 'front', width: 6, height: 8 },
  leftLegBack: { side: 'back', width: 6, height: 8 },
  rightLegBack: { side: 'back', width: 6, height: 8 },
} as const;
export type Panel = keyof typeof panels;
export type Artwork = Partial<Record<Panel, string>>;
export interface Revision {
  id: string;
  parent: string | null;
  title: string;
  artwork: Artwork;
  time: number;
}
export const labels: Record<Panel, string> = {
  leftLeg: 'Left leg',
  rightLeg: 'Right leg',
  leftLegBack: 'Left leg (back)',
  rightLegBack: 'Right leg (back)',
  chest: 'Chest',
  face: 'Face',
  back: 'Back',
  helmetBack: 'Back of head',
  rightSleeve: 'Right sleeve',
  leftSleeve: 'Left sleeve',
};

export function panelKeys(side?: Side) {
  return (Object.keys(panels) as Panel[]).filter(
    (key) => !side || panels[key].side === side
  );
}

export function sheetLayout(art: Artwork) {
  let index = 0;
  return panelKeys()
    .filter((key) => art[key])
    .map((key) => {
      const { width, height } = panels[key];
      const slot = {
        key,
        x: 4 + (index % 3) * 15,
        y: 3 + Math.floor(index / 3) * 12.5,
        width,
        height,
      };
      index++;
      return slot;
    });
}

export async function loadImage(src: string) {
  const image = new Image();
  image.src = src;
  await image.decode();
  return image;
}

export async function stamp(
  panel: Panel,
  base: string | undefined,
  image: string,
  x: number,
  y: number,
  size: number
) {
  const canvas = document.createElement('canvas');
  canvas.width = panels[panel].width * 48;
  canvas.height = panels[panel].height * 48;
  const ctx = canvas.getContext('2d')!;
  if (base)
    ctx.drawImage(await loadImage(base), 0, 0, canvas.width, canvas.height);
  const img = await loadImage(image);
  const scale =
    Math.min(canvas.width / img.width, canvas.height / img.height) * size;
  const w = img.width * scale,
    h = img.height * scale;
  ctx.drawImage(img, canvas.width * x - w / 2, canvas.height * y - h / 2, w, h);
  return canvas.toDataURL('image/png');
}

export async function stickerSheet(art: Artwork) {
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = 1200;
  const ctx = canvas.getContext('2d')!;
  ctx.fillStyle = '#fff';
  ctx.fillRect(0, 0, 1200, 1200);
  ctx.scale(1200 / 50.8, 1200 / 50.8);
  for (const slot of sheetLayout(art)) {
    ctx.drawImage(
      await loadImage(art[slot.key]!),
      slot.x,
      slot.y,
      slot.width,
      slot.height
    );
    ctx.strokeStyle = '#b7bcc2';
    ctx.lineWidth = 0.06;
    ctx.strokeRect(slot.x, slot.y, slot.width, slot.height);
  }
  return canvas.toDataURL('image/png');
}

export async function exportSheet(art: Artwork) {
  const download = document.createElement('a');
  download.download = 'minifig-stickers-print-at-2x2-inches.png';
  download.href = await stickerSheet(art);
  download.click();
}

async function database(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open('brickbuilder-minifig', 1);
    request.onupgradeneeded = () =>
      request.result
        .createObjectStore('revisions', { keyPath: 'id' })
        .createIndex('owner', 'owner');
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

export async function history(owner: string): Promise<Revision[]> {
  const db = await database();
  return new Promise((resolve, reject) => {
    const req = db
      .transaction('revisions')
      .objectStore('revisions')
      .index('owner')
      .getAll(owner);
    req.onsuccess = () => {
      db.close();
      resolve(req.result.sort((a, b) => a.time - b.time));
    };
    req.onerror = () => {
      db.close();
      reject(req.error);
    };
  });
}

export async function save(owner: string, revision: Revision) {
  const db = await database();
  await new Promise<void>((resolve, reject) => {
    const tx = db.transaction('revisions', 'readwrite');
    tx.objectStore('revisions').put({ ...revision, owner });
    tx.oncomplete = () => {
      db.close();
      resolve();
    };
    tx.onabort = () => {
      db.close();
      reject(tx.error);
    };
  });
}
