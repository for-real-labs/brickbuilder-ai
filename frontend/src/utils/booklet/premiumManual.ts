import { jsPDF } from 'jspdf';
import { Vector3 } from 'three';
import type { BookletInput, bookletParts } from './createBooklet';
import { assemblyLabel, type InstructionView } from '../instructionAssembly';
import { above, chooseAngle, extent, front, manualParts, project, raster, type Angle, type Rect } from './manualArt';

const ink = '#162d42', muted = '#42647e', red = '#d83226', paper = '#e9f5fc';
type Inventory = ReturnType<typeof bookletParts>;
type Sheet = ReturnType<typeof raster>;

function text(pdf: jsPDF, s: string, x: number, y: number, size: number, color = ink, align: 'left'|'center'|'right' = 'left') {
  pdf.setTextColor(color).setFont('helvetica', 'bold').setFontSize(size).text(s, x, y, { align });
}

function page(pdf: jsPDF, title: string) {
  pdf.addPage();
  text(pdf, 'BRICKBUILDER AI', 9, 10, 10, red);
  text(pdf, title, 288, 10, 9, muted, 'right');
  pdf.setDrawColor('#b7cedb').setLineWidth(0.32).line(9, 14, 288, 14);
  text(pdf, String(pdf.getNumberOfPages()), 288, 204, 10, ink, 'right');
}

function diagramCanvas(signal: AbortSignal) {
  const canvas = document.createElement('canvas');
  const context = canvas.getContext('2d')!;
  return async (sheet: Sheet, width: number) => {
    signal.throwIfAborted();
    canvas.width = width;
    canvas.height = sheet.ids.length / width;
    const data = context.createImageData(width, canvas.height);
    data.data.set(sheet.pixels);
    context.putImageData(data, 0, 0);
    const blob = await new Promise<Blob>((resolve, reject) =>
      canvas.toBlob(b => b ? resolve(b) : reject(new Error('Could not encode diagram')), 'image/jpeg', 0.91));
    signal.throwIfAborted();
    return new Uint8Array(await blob.arrayBuffer());
  };
}

function turn(pdf: jsPDF, x: number, y: number) {
  pdf.setLineWidth(0.66).setDrawColor(ink);
  let last = [x + 3.4, y];
  for (let i = 1; i < 18; i++) {
    const theta = i * Math.PI/10;
    const next = [x + 3.4*Math.cos(theta), y + 3.4*Math.sin(theta)];
    pdf.line(last[0],last[1],next[0],next[1]);
    last = next;
  }
  pdf.setFillColor(ink).triangle(x+0.4,y-2.3,x+2.6,y-4.6,x+3.8,y-1.1,'F');
  text(pdf, 'Turn', x + 6, y + 1.3, 10);
}

// Aim along the measured axis. Stop the tip on the first visible new
// surface so the arrow cannot point to an empty corner of a bounding box.
export function arrowTarget(sheet: Sheet, first: number, end: number, width: number, box: Rect, axis: Vector3, view: Angle,
    previous: { x: number; y: number }[] = []) {
  const dx = axis.dot(view.right), dy = axis.dot(view.down), length = Math.hypot(dx,dy);
  if (length < 0.05) return;
  const u = dx / length, v = dy / length;
  let best = -Infinity, target;
  for (let y = Math.max(0,Math.floor(box.y)); y <= Math.min(sheet.ids.length/width-1,box.y+box.h); y++) {
    for (let x = Math.max(0,Math.floor(box.x)); x <= Math.min(width-1,box.x+box.w); x++) {
      const id = sheet.ids[y*width+x];
      if (id < first || id >= end) continue;
      const off = (x-box.x-box.w/2)*v - (y-box.y-box.h/2)*u;
      let score = x*u + y*v - Math.abs(off)*1.6;
      // Prefer parallel arrows with a clear gap between their heads and
      // shafts. Consider actual ink at six pixels per printed millimetre.
      for (const t of previous) {
        const dx = x-t.x, dy = y-t.y;
        if (Math.abs(dx*u+dy*v) < 81) score -= 20 * Math.max(0, 37-Math.abs(dx*v-dy*u));
      }
      if (score > best) { best = score; target = { x, y, u, v }; }
    }
  }
  return target;
}

function arrow(pdf: jsPDF, x: number, y: number, u: number, v: number) {
  for (const [color, pad] of [['#ffffff', 0.65], [red, 0]] as const) {
    pdf.setDrawColor(color).setFillColor(color).setLineWidth(1.35+2*pad);
    pdf.line(x+u*3, y+v*3, x+u*(11+pad), y+v*(11+pad));
    const h = 4+pad, w = 2.35+pad;
    pdf.triangle(x-u*pad,y-v*pad,x+u*h+v*w,y+v*h-u*w,x+u*h-v*w,y+v*h+u*w,'F');
  }
}

function locator(pdf: jsPDF, x: number, y: number, box: Rect, center: number) {
  const left = x + box.x-1, top = y + box.y-1, w = box.w+2, h = box.h+2;
  for (const [color, weight] of [['#ffffff',1.25],[ink,0.55]] as const) {
    pdf.setDrawColor(color).setLineWidth(weight);
    pdf.line(center, 130, left+w/2, top);
    pdf.roundedRect(left, top, w, h, 1, 1, 'S');
  }
}

function guideAxis(view: InstructionView, direction?: string) {
  if (view.approach) return new Vector3().fromArray(view.approach).normalize();
  // Earlier Premium guides only include a human-readable direction.
  if (direction?.includes('below')) return new Vector3(0,1,0);
  if (direction?.includes('from the right')) return new Vector3(1,0,0);
  if (direction?.includes('from the left')) return new Vector3(-1,0,0);
  if (direction?.includes('from the back')) return new Vector3(0,0,1);
  if (direction?.includes('from the front')) return new Vector3(0,0,-1);
  return above;
}

export async function premiumManual(input: BookletInput, inventory: Inventory) {
  const { model, content, signal, progress, url } = input;
  const { pieces, steps } = inventory;
  const total = pieces.length + steps.length + 2;
  progress(0, total);
  const { parts, examples } = await manualParts(content, model.parts.length, new Set(pieces.map(p => p.index)), signal);
  const pdf = new jsPDF({ orientation: 'landscape', unit: 'mm', format: 'a4', precision: 3, compress: true });
  pdf.setProperties({ title: model.name + ' | Building instructions', author: 'BrickBuilder AI' });
  const encode = diagramCanvas(signal);
  const cover = raster(parts, 0, 0, parts.length, front, extent(parts,0,parts.length,front), 1800, 1000, 1.04);
  pdf.addImage(await encode(cover,1800), 'JPEG', 12, 33, 273, 151.67);
  text(pdf,'BRICKBUILDER AI',10,12,12,red);
  text(pdf,'BUILDING INSTRUCTIONS',287,12,11,muted,'right');
  pdf.setFontSize(23);
  text(pdf,pdf.splitTextToSize(model.name || 'Pip Premium', 275)[0],10,26,23);
  text(pdf,parts.length + ' pieces    /    ' + steps.length + ' steps',10,198,14);
  text(pdf,'PIP PREMIUM',287,198,10,muted,'right');
  progress(1,total);
  for (const [n, piece] of pieces.entries()) {
    const example = examples.get(piece.index)!;
    piece.image = await encode(raster([example],0,0,1,front,project(example.box,front),224,144,1.07,0xe9f5fc),224);
    progress(2+n,total);
  }
  const tray = (item: Inventory['steps'][number][number], x: number, y: number, w: number) => {
    const { piece, quantity } = item;
    pdf.addImage(piece.image!, 'JPEG', x, y, w, w*144/224, 'part-'+piece.index);
    text(pdf,quantity+'x',x+w/2,y+w*144/224+4,10,ink,'center');
  };
  const startStep = new Map<number,number>();
  let previous: Angle | undefined;
  for (const [index, step] of model.steps.entries()) {
    signal.throwIfAborted();
    const s = step.view!;
    const start = s.scope.start, first = s.firstAdded, end = s.end;
    if (!startStep.has(start)) startStep.set(start,index+1);
    const attach = s.attachments[0];
    if (index % 2 === 0) {
      page(pdf, 'BUILDING INSTRUCTIONS');
      if (index+1 < steps.length) pdf.setDrawColor('#a1b7c5').setLineWidth(0.32).line(148.5,18,148.5,198);
    }
    const x = index%2 === 0 ? 9 : 155;
    const axis = guideAxis(s,step.direction);
    const camera = chooseAngle(parts, s, axis, previous);
    text(pdf, String(index+1), x, 33, index>=999 ? 24 : 29);
    const link = url ? new URL(url) : undefined;
    link?.searchParams.set('step', String(index+1));
    if (link?.protocol === 'https:' || link?.protocol === 'http:') pdf.link(x,18,22,18,{url:link.href});
    if (previous && camera !== previous) turn(pdf,x+114,47);
    previous = camera;
    if (attach) {
      const copy = s.attachedScope?.copy;
      const label = (s.base ? 'Start with ' : 'Attach ') + (copy ? attach.replace(/-\d+$/, '') + '  ' + copy.index + '/' + copy.total : attach);
      const assemblyBounds = extent(parts,first,end,camera);
      pdf.setFillColor(paper).roundedRect(x+23,18,110,23,1,1,'F');
      const prefab = raster(parts,first,first,end,camera,assemblyBounds,280,152,1.07,0xe9f5fc);
      pdf.addImage(await encode(prefab,280),'JPEG',x+25,19,38,20.63);
      pdf.setFont('helvetica','bold').setFontSize(12);
      text(pdf,label,x+66,27,Math.min(12,12*64/pdf.getTextWidth(label)));
      const orientation = s.attachedScope?.orientation;
      text(pdf,'Steps '+startStep.get(first)+'-'+index+'    /    '+(end-first)+' pieces'
        + (orientation ? '    /    '+orientation : ''),x+66,35,8,muted);
    } else {
      const items = steps[index];
      pdf.setFillColor(paper).roundedRect(x+23,18,items.length*21+3,23,1,1,'F');
      items.forEach((item,j)=>tray(item,x+25+21*j,19,19));
    }
    const heading = s.scope.name ? 'Build '+assemblyLabel(s.scope)+(s.scope.copy ? '' : ' separately') : 'Main model';
    text(pdf,heading,x,47,10,muted);
    if (step.direction) text(pdf,step.direction,x,53,9,ink);
    const full = extent(parts,start,end,camera), added = extent(parts,first,end,camera);
    const zoom = first > start && (attach || Math.max(added.w/full.w,added.h/full.h) < 0.59);
    const window = zoom ? {x,y:56,w:133,h:74} : {x,y:56,w:133,h:139};
    const w = 798, h = window.h*6;
    const render = (cutaway: boolean) => raster(parts,start,first,end,camera,zoom ? added : full,w,h,
      first===start ? 1.08 : 1.48,zoom ? 0xe9f5fc : 0xffffff,cutaway);
    const targets = first === start ? [] : attach ? [added] : parts.slice(first,end).map(part=>project(part.box,camera));
    const findArrows = (sheet: Sheet) => {
      const tips: { x: number; y: number; u: number; v: number }[] = [];
      targets.forEach((box,j)=>{
        const tip = arrowTarget(sheet,attach?first:first+j,attach?end:first+j+1,w,sheet.map(box),axis,camera,tips);
        if (tip) tips.push(tip);
      });
      return tips;
    };
    let detail = render(false);
    let tips = findArrows(detail);
    if (tips.length < targets.length) {
      detail = render(true);
      tips = findArrows(detail);
      text(pdf,'Cutaway',x+132,53,9,red,'right');
    }
    pdf.addImage(await encode(detail,w), 'JPEG',window.x,window.y,window.w,window.h);
    for (const tip of tips) arrow(pdf,x+tip.x/6,window.y+tip.y/6,tip.u,tip.v);
    if (zoom) {
      const context = raster(parts,start,first,end,camera,full,732,366,1.1);
      pdf.addImage(await encode(context,732),'JPEG',x+5.5,135,122,61);
      const b = context.map(added);
      locator(pdf,x+5.5,135,{ x:b.x/6,y:b.y/6,w:b.w/6,h:b.h/6 },x+66.5);
    }
    progress(pieces.length+index+2,total);
  }
  for (let i=0; i<pieces.length; i+=40) {
    page(pdf,'PARTS INVENTORY');
    pieces.slice(i,i+40).forEach((piece,j)=>{
      const x = 10+(j%8)*35, y = 19+Math.floor(j/8)*36;
      tray({piece,quantity:piece.quantity},x,y,31);
      text(pdf,piece.filename.replace(/\.dat$/i,''),x+15.5,y+29,8,muted,'center');
      const color = input.colors.get(piece.colorCode)?.name || 'Color '+piece.colorCode;
      text(pdf,color.slice(0,25),x+15.5,y+33,7,muted,'center');
    });
  }
  return pdf;
}
