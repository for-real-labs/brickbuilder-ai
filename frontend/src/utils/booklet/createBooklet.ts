import { assemblyInstruction, stepDirection } from '../instructionAssembly';
import { jsPDF } from 'jspdf';
import QRCode from 'qrcode';
import type { LDrawModel, LDrawPart } from '../ldrawParser';
import { getPartName } from '../partNames';
import { getColorNameWithFallback, type LDrawColor } from '../colorParser';
import { assemblyPaper, coverPaper, createBookletIllustrations, plateHeight, plateWidth, views } from './illustrations';

export interface BookletInput {
  premium?: boolean;
  model: LDrawModel;
  content: string;
  url: string;
  names: ReadonlyMap<string, string>;
  colors: Map<number, LDrawColor>;
  signal: AbortSignal;
  progress: (completed: number, total: number) => void;
}

const ink = '#182b3a';
const muted = '#506574';
const red = '#cf3834';
const rule = '#c6d4da';
const columns = 4;
const perPage = 20;
const trayCapacity = 5;
const keyOf = (part: LDrawPart) => part.colorCode + ':' + part.filename.toLowerCase();
interface Piece {
  key: string; filename: string; colorCode: number; index: number; quantity: number; image?: Uint8Array;
}
interface Item { piece: Piece; quantity: number }

export function bookletParts(model: LDrawModel) {
  const inventory = new Map<string, Piece>();
  let index = 0;
  const steps = model.steps.map(step => {
    const items = new Map<string, Item>();
    for (const part of step.parts) {
      const key = keyOf(part);
      const piece = inventory.get(key) ?? { key, filename: part.filename, colorCode: part.colorCode, index, quantity: 0 };
      inventory.set(key, piece);
      piece.quantity++;
      const item = items.get(key) ?? { piece, quantity: 0 };
      item.quantity++;
      items.set(key, item);
      index++;
    }
    return [...items.values()];
  });
  return { pieces: [...inventory.values()], steps };
}

function text(pdf: jsPDF, value: string, x: number, y: number, size: number, bold = false, color = ink, align: 'left' | 'right' | 'center' = 'left') {
  pdf.setFont('helvetica', bold ? 'bold' : 'normal').setFontSize(size).setTextColor(color);
  pdf.text(value, x, y, { align });
}
function line(pdf: jsPDF, x: number, y: number, x2: number, y2: number) {
  pdf.setDrawColor(rule).setLineWidth(0.3).line(x, y, x2, y2);
}
function fill(pdf: jsPDF, x: number, y: number, w: number, h: number, color: string) {
  pdf.setFillColor(color).rect(x, y, w, h, 'F');
}
function wordmark(pdf: jsPDF, x: number, y: number, size: number) {
  for (const [word, color] of [['BRICK', red], ['BUILDER', ink], [' AI', red]]) {
    text(pdf, word, x, y, size, true, color);
    x += pdf.getTextWidth(word);
  }
}
function furniture(pdf: jsPDF, section: string, page: number) {
  wordmark(pdf, 12, 12, 10);
  text(pdf, section.toUpperCase(), 198, 12, 8, true, muted, 'right');
  line(pdf, 12, 16, 198, 16);
  line(pdf, 12, 282, 198, 282);
  text(pdf, 'BRICKBUILDER.AI', 12, 289, 8, true, muted);
  text(pdf, String(page), 198, 289, 9, true, ink, 'right');
}
function qr(pdf: jsPDF, url: string, x: number, y: number, size: number) {
  // One-bit modules, four-module quiet zone, and a clickable link in the digital copy.
  const { modules } = QRCode.create(url, { errorCorrectionLevel: 'M' });
  const cell = size / (modules.size + 8);
  fill(pdf, x, y, size, size, '#ffffff');
  pdf.setFillColor('#142330');
  for (let row = 0; row < modules.size; row++) {
    for (let col = 0; col < modules.size;) {
      if (!modules.get(row, col)) { col++; continue; }
      const start = col++;
      while (col < modules.size && modules.get(row, col)) col++;
      pdf.rect(x + (4 + start) * cell, y + (4 + row) * cell, (col - start) * cell, cell, 'F');
    }
  }
  pdf.link(x, y, size, size, { url });
}
function stepUrl(base: string, step: number) {
  const url = new URL(base);
  url.searchParams.set('step', String(step));
  return url.href;
}

function limitedLines(pdf: jsPDF, value: string, width: number, count: number): string[] {
  const lines: string[] = pdf.splitTextToSize(value, width);
  if (lines.length <= count) return lines;
  const result = lines.slice(0, count);
  let last = result[count - 1];
  while (last && pdf.getTextWidth(last + '...') > width) last = last.slice(0, -1);
  result[count - 1] = last.trimEnd() + '...';
  return result;
}

// Browser text shaping also preserves non-Latin model names in the cover artwork.
function coverTitle(pdf: jsPDF, value: string) {
  const canvas = document.createElement('canvas');
  canvas.width = 1488;
  canvas.height = 260;
  const ctx = canvas.getContext('2d')!;
  ctx.fillStyle = ink;
  ctx.textBaseline = 'top';
  let size = 108;
  let rows: string[] = [];
  for (; size >= 60; size -= 4) {
    ctx.font = 'bold ' + size + 'px Arial, sans-serif';
    rows = [''];
    for (const token of value.match(/\S+\s*|\s+/gu) ?? []) {
      const i = rows.length - 1;
      if (rows[i] && ctx.measureText(rows[i] + token.trimEnd()).width > canvas.width - 8) rows.push(token);
      else rows[i] += token;
    }
    if (rows.length <= 2 && rows.every(row => ctx.measureText(row.trimEnd()).width <= canvas.width - 8)) break;
  }
  rows = rows.slice(0, 2);
  if (rows.join('').trimEnd().length < value.length) rows[rows.length - 1] = rows.at(-1)!.trimEnd() + '…';
  rows.forEach((row, index) => ctx.fillText(row.trim(), 0, index * (size + 2), canvas.width - 8));
  pdf.addImage(canvas, 'PNG', 12, 34, 186, 32.5, undefined, 'FAST');
}

function cover(pdf: jsPDF, model: LDrawModel, url: string, illustration: Uint8Array) {
  wordmark(pdf, 12, 17, 19);
  text(pdf, 'BUILDING INSTRUCTIONS', 198, 17, 10, true, ink, 'right');
  line(pdf, 12, 23, 198, 23);
  coverTitle(pdf, model.name || 'Brick model');
  fill(pdf, 12, 70, 186, 153, coverPaper);
  pdf.addImage(illustration, 'JPEG', 12, 71, 186, 151.125);
  // Print registration corners frame the finished build.
  pdf.setDrawColor('#7897a5').setLineWidth(0.45);
  for (const [x, y, dx, dy] of [[16, 74, 1, 1], [194, 74, -1, 1], [16, 219, 1, -1], [194, 219, -1, -1]]) {
    pdf.line(x, y, x + dx * 4, y); pdf.line(x, y, x, y + dy * 4);
  }
  text(pdf, String(model.parts.length), 12, 247, 28, true);
  text(pdf, 'PIECES', 12, 254, 9, true, muted);
  text(pdf, String(model.steps.length), 62, 247, 28, true);
  text(pdf, 'BUILDING STEPS', 62, 254, 9, true, muted);
  line(pdf, 115, 231, 115, 260);
  text(pdf, 'Open in 3D', 120, 242, 14, true);
  text(pdf, 'Scan for instructions', 120, 250, 9, false, muted);
  qr(pdf, stepUrl(url, 1), 166, 230, 32);
  fill(pdf, 12, 275, 186, 1.2, ink);
  fill(pdf, 12, 275, 28, 1.2, red);
  text(pdf, 'BRICKBUILDER.AI', 12, 286, 9, true, muted);
}

function pieceImage(pdf: jsPDF, piece: Piece, x: number, y: number, w: number) {
  pdf.addImage(piece.image!, 'JPEG', x, y, w, w * 132 / 216, 'piece-' + piece.index);
}

function inventoryPage(pdf: jsPDF, items: Item[], title: string, colors: Map<number, LDrawColor>, names: ReadonlyMap<string, string>) {
  pdf.addPage();
  furniture(pdf, 'Parts reference', pdf.getNumberOfPages());
  text(pdf, title, 12, 34, 25, true);
  text(pdf, 'Match the shape, color and quantity before you build.', 12, 43, 11, false, muted);
  items.forEach(({ piece, quantity }, index) => {
    const x = 12 + (index % columns) * 46.5;
    const y = 52 + Math.floor(index / columns) * 42;
    line(pdf, x, y, x + 43, y);
    pieceImage(pdf, piece, x + 4, y + 1, 29);
    text(pdf, quantity + 'x', x + 42, y + 8, 11, true, ink, 'right');
    pdf.setFont('helvetica', 'bold').setFontSize(9);
    const name = getPartName(piece.filename, names);
    const id = piece.filename.replace(/^.*[\\/]/, '').replace(/\.(dat|ldr)$/i, '');
    limitedLines(pdf, name === 'Custom part' ? id : name, 43, 2).forEach((row, i) => text(pdf, row, x, y + 23 + 3.6 * i, 9, true));
    pdf.setFont('helvetica', 'normal').setFontSize(8);
    limitedLines(pdf, getColorNameWithFallback(piece.colorCode, colors), 43, 2).forEach((row, i) => text(pdf, row, x, y + 32 + 3.3 * i, 8, false, muted));
  });
  fill(pdf, 12, 265, 186, 12, assemblyPaper);
  text(pdf, 'In each step, add the pieces in full color. Faded pieces show your earlier work.', 16, 272.5, 10, false);
}

export async function createBooklet(input: BookletInput) {
  const { model, content, url, names, colors, signal, progress } = input;
  if (input.premium) {
    const { premiumManual } = await import('./premiumManual');
    const pdf = await premiumManual(input, bookletParts(model));
    signal.throwIfAborted();
    await saveBooklet(pdf, model.name);
    progress(1, 1);
    return;
  }
  const { pieces, steps } = bookletParts(model);
  const total = 2 + pieces.length + steps.length;
  let completed = 0;
  progress(completed, total);
  const hasAssemblies = model.steps.some(step => step.view?.attachments.length);
  const art = await createBookletIllustrations(content, model.parts.length, signal);
  try {
    const pdf = new jsPDF({ unit: 'mm', format: 'a4', compress: true, precision: 3 });
    pdf.setProperties({ title: model.name + ' | Building instructions', author: 'BrickBuilder AI' });
    cover(pdf, model, url, await art.cover());
    progress(++completed, total);
    for (const piece of pieces) {
      piece.image = await art.piece(piece.index);
      progress(++completed, total);
    }
    const addInventory = (items: Item[], title: string) => {
      for (let offset = 0; offset < items.length; offset += perPage) {
        inventoryPage(pdf, items.slice(offset, offset + perPage), title, colors, names);
      }
    };
    addInventory(pieces.map(piece => ({ piece, quantity: piece.quantity })), 'Parts inventory');
    const extraParts = new Map<number, number>();
    steps.forEach((items, index) => {
      if (items.length <= trayCapacity) return;
      extraParts.set(index, pdf.getNumberOfPages() + 1);
      addInventory(items, 'Parts for step ' + (index + 1));
    });
    for (const [index, items] of steps.entries()) {
      signal.throwIfAborted();
      const step = model.steps[index];
      if (index % 2 === 0) {
        pdf.addPage();
        furniture(pdf, 'Building instructions', pdf.getNumberOfPages());
      }
      const y = index % 2 === 0 ? 21 : 152;
      text(pdf, 'STEP', 12, y + 5, 8, true, muted);
      text(pdf, String(index + 1), 12, y + 21, index < 999 ? 28 : 22, true);
      const overflow = extraParts.get(index);
      const shown = overflow ? items.slice(0, trayCapacity - 1) : items;
      shown.forEach(({ piece, quantity }, slot) => {
        const x = 37 + slot * 24;
        pieceImage(pdf, piece, x, y, 23);
        text(pdf, quantity + 'x', x + 11.5, y + 19, 9, true, ink, 'center');
      });
      if (overflow) {
        text(pdf, '+' + (items.length - shown.length) + ' types', 135, y + 9, 10, true);
        text(pdf, 'See p. ' + overflow, 135, y + 15, 8, false, muted);
      }
      qr(pdf, stepUrl(url, index + 1), 172, y - 2, 26);
      text(pdf, 'STEP IN 3D', 185, y + 27, 7.5, true, muted, 'center');
      const assemblyLabel = step.view && assemblyInstruction(step.view);
      if (assemblyLabel) text(pdf, pdf.splitTextToSize(assemblyLabel, 150)[0], 12, y + 29, 9.5, true);
      const direction = stepDirection(step);
      pdf.setFont('helvetica', 'normal').setFontSize(9);
      const lines: string[] = pdf.splitTextToSize(direction, 184);
      const captionHeight = Math.min(4, lines.length) * 4;
      lines.slice(0, 4).forEach((value, i) => text(pdf, value, 12, y + 34 + i * 4, 9));
      const plateY = y + 36 + captionHeight;
      const height = Math.min(plateHeight, 86 - captionHeight);
      const scaleY = height / plateHeight;
      const width = plateWidth * scaleY;
      const left = 12 + (plateWidth - width) / 2;
      const picture = (hasAssemblies || step.view?.xray) && step.view
        ? await art.step(step.parts.length, step.view) : await art.step(step.parts.length);
      pdf.addImage(picture, 'JPEG', left, plateY, width, height);
      for (const view of views) {
        const x = left + view.x * scaleY;
        const top = plateY + view.y * scaleY;
        if (view.name === 'Assembly') {
          fill(pdf, x, top, view.w * scaleY, 7.1 * scaleY, assemblyPaper);
          fill(pdf, x, top + view.h * scaleY - 2.1, view.w * scaleY, 2.1, assemblyPaper);
        } else line(pdf, x, top, x + view.w * scaleY, top);
        text(pdf, step.view?.xray && view.name === 'Assembly' ? 'X-RAY DETAIL' : view.name.toUpperCase(), x + 2, top + 4.7, 7.5, true, muted);
      }
      if (index % 2 === 0 && index + 1 < steps.length) line(pdf, 12, 145, 198, 145);
      progress(++completed, total);
    }
    // Let the last status paint before jsPDF assembles the download.
    await new Promise(resolve => setTimeout(resolve, 0));
    signal.throwIfAborted();
    await saveBooklet(pdf, model.name);
    progress(total, total);
  } finally {
    art.dispose();
  }
}

async function saveBooklet(pdf: jsPDF, name: string) {
  const filename = (name.replace(/[<>:"/\\|?*\u0000-\u001f]/g, ' ').trim().slice(0, 90) || 'BrickBuilder') + ' - building instructions.pdf';
  await pdf.save(filename, { returnPromise: true });
}
