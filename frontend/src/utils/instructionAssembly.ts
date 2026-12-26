import { Matrix4 } from 'three';
import type { LDrawPart, LDrawStep } from './ldrawParser';

const MAX_PARTS_PER_STEP = 5;
const filenameKey = (name: string) => name.trim().replaceAll('\\', '/').toLowerCase();
type Group = { parts: LDrawPart[]; base?: boolean; direction?: string; buildTogether?: boolean; approach?: number[] };
type BuildDetails = { copy?: { index: number; total: number }; orientation?: string };
type Section = BuildDetails & { name: string; groups: Group[]; atomic: boolean };
export interface InstructionScope extends BuildDetails { name: string; start: number; end: number }
export interface InstructionView {
  scope: InstructionScope;
  firstAdded: number;
  end: number;
  rootStep: number;
  attachments: string[];
  attachedScope?: InstructionScope;
  base?: boolean;
  /** World-space vector from the seat toward the incoming part (LDraw axes). */
  approach?: number[];
}

function sectionsOf(content: string) {
  const sections = new Map<string, Section>();
  let section: Section = { name: '', groups: [], atomic: false };
  const root = section;
  let group: Group = { parts: [] };
  let invert = false;
  function finishGroup() {
    if (group.parts.length) section.groups.push(group);
    group = { parts: [] };
    invert = false;
  }
  for (const raw of content.split('\n')) {
    const line = raw.trim();
    const header = /^0\s+FILE\s+(.+)/i.exec(line);
    if (header) {
      finishGroup();
      const name = header[1].trim();
      if (section !== root || root.name || root.groups.length) section = { name, groups: [], atomic: false };
      section.name = name;
      section.atomic = /\.dat$/i.test(name) && section !== root;
      sections.set(filenameKey(name), section);
    } else if (/^0\s+(?:STEP|ROTSTEP|NOFILE)\b/i.test(line)) {
      finishGroup();
    } else if (/^0\s+!LDRAW_ORG\s+(?:Unofficial_)?(?:Part|Subpart|Primitive|Shortcut|\d+_Primitive)\b/i.test(line)) {
      section.atomic = true;
    } else if (/^0\s+!LDRAW_ORG\s+(?:Unofficial_)?Model\b/i.test(line)) {
      section.atomic = false;
    } else if (section.atomic && section !== root) {
      continue;
    } else if (section !== root && /^[2-5]\s/.test(line)) {
      // Mixed geometry and placements form one drawable custom part.
      section.atomic = true;
    } else if (line === '0 !BRICKBUILDER BASE') {
      group.base = true;
    } else if (line.startsWith('0 !BRICKBUILDER COPY ')) {
      const [index, total] = line.split(/\s+/).slice(3).map(Number);
      if (Number.isInteger(index) && Number.isInteger(total) && index > 0 && index <= total && total <= 128) {
        section.copy = { index, total };
      }
    } else if (line.startsWith('0 !BRICKBUILDER ORIENTATION ')) {
      const frame = line.split(/\s+/).slice(3).map(Number);
      if (frame.length === 9 && frame.every(Number.isFinite)) {
        const yaw = Math.round(Math.atan2(frame[2], frame[8]) * 180 / Math.PI);
        section.orientation = Math.abs(frame[4] - 1) < 0.001
          ? 'Face ' + Math.abs(yaw) + '° ' + (yaw < 0 ? 'right' : 'left')
          : 'Tilt as shown';
      }
    } else if (line.startsWith('0 !BRICKBUILDER APPROACH ')) {
      const vector = line.split(/\s+/).slice(3).map(Number);
      if (vector.length === 3 && Math.abs(Math.hypot(...vector) - 1) < 0.001) group.approach = vector;
    } else if (line.startsWith('0 !BRICKBUILDER DIRECTION ')) {
      group.direction = line.slice('0 !BRICKBUILDER DIRECTION '.length, 265);
    } else if (line === '0 !BRICKBUILDER BUILD_TOGETHER') {
      group.buildTogether = true;
    } else if (/^0\s+BFC\s+INVERTNEXT$/i.test(line)) {
      invert = true;
    } else if (/^1\s/.test(line)) {
      const fields = line.split(/\s+/);
      const values = fields.slice(2, 14).map(Number);
      const colorCode = Number(fields[1]);
      if (fields.length >= 15 && values.every(Number.isFinite) && Number.isInteger(colorCode)) {
        group.parts.push({ colorCode, x: values[0], y: values[1], z: values[2],
          matrix: values.slice(3), filename: fields.slice(14).join(' '), ...(invert && { inverted: true }) });
      }
      invert = false;
    }
  }
  finishGroup();
  return { root, sections };
}

function placementMatrix(part: LDrawPart) {
  const [a,b,c,d,e,f,g,h,i] = part.matrix;
  return new Matrix4().set(a,b,c,part.x, d,e,f,part.y, g,h,i,part.z, 0,0,0,1);
}

function placed(part: LDrawPart, parent: Matrix4, color: number, inverted: boolean): LDrawPart {
  const m = parent.clone().multiply(placementMatrix(part)).elements;
  return { filename: part.filename, colorCode: part.colorCode === 16 ? color : part.colorCode,
    x: m[12], y: m[13], z: m[14], matrix: [m[0],m[4],m[8],m[1],m[5],m[9],m[2],m[6],m[10]],
    ...(Boolean(part.inverted) !== inverted && { inverted: true }) };
}

export function buildInstructionSteps(content: string) {
  const { root, sections } = sectionsOf(content);
  const parts: LDrawPart[] = [], steps: LDrawStep[] = [];
  const ancestors = new Set<Section>();
  let visits = 0;
  function build(section: Section, parent: Matrix4, color: number, inverted: boolean, outerStep?: number) {
    if (ancestors.has(section) || ancestors.size >= 128 || ++visits > 100000) throw new Error('Invalid or excessively nested LDraw assembly.');
    ancestors.add(section);
    const scope: InstructionScope = { name: section === root ? '' : section.name.replace(/\.(ldr|mpd)$/i, ''), start: parts.length, end: 0 };
    if (section.copy) scope.copy = section.copy;
    if (section.orientation) scope.orientation = section.orientation;
    for (const [index, group] of section.groups.entries()) {
      let attachedScope: InstructionScope | undefined;
      const rootStep = outerStep ?? index + 1;
      let firstAdded = parts.length;
      const loose: LDrawPart[] = [], attachments: string[] = [];
      // An explicitly prebuilt group still mounts as one unit after all of its smaller steps.
      const splitTogether = group.buildTogether && group.parts.length > MAX_PARTS_PER_STEP;
      if (splitTogether) {
        const name = (scope.name ? scope.name + ' · ' : '') + 'Step ' + (index + 1) + ' assembly';
        build({ name, groups: [{ parts: group.parts }], atomic: false }, parent, color, inverted, rootStep);
        attachments.push(name);
      }
      for (const part of splitTogether ? [] : group.parts) {
        const child = sections.get(filenameKey(part.filename));
        if (child && !child.atomic && child.groups.length) {
          const before = parts.length;
          const sub = build(child, parent.clone().multiply(placementMatrix(part)), part.colorCode === 16 ? color : part.colorCode,
            Boolean(part.inverted) !== inverted, rootStep);
          if (parts.length > before) {
            attachments.push(sub.name);
            attachedScope = sub;
          }
        } else {
          loose.push(section === root ? part : placed(part, parent, color, inverted));
        }
      }
      // Prepare referenced assemblies on the bench before fastening this authored step.
      for (let offset = 0; offset < loose.length || (offset === 0 && attachments.length); offset += MAX_PARTS_PER_STEP) {
        const added = loose.slice(offset, offset + MAX_PARTS_PER_STEP);
        parts.push(...added);
        if (parts.length > 100000 || steps.length >= 200000) throw new Error('This instruction model is too large to display.');
        const end = parts.length;
        const view = { scope, firstAdded, end, rootStep, attachments: offset === 0 ? attachments : [],
          ...(offset === 0 && attachments.length === 1 && attachedScope && { attachedScope }),
          ...(group.base && firstAdded === scope.start && attachments.length === 1 && !loose.length && { base: true }),
          ...(group.approach && { approach: group.approach }) };
        steps.push({ stepNumber: steps.length + 1, parts: added, view,
          get cumulativeParts() { return parts.slice(scope.start, end); },
          ...(group.direction && { direction: group.direction }),
          ...(group.buildTogether && added.length > 1 && { buildTogether: true }) });
        firstAdded = end;
      }
    }
    ancestors.delete(section);
    scope.end = parts.length;
    return scope;
  }
  build(root, new Matrix4(), 16, false);
  return { parts, steps };
}

// The packed file uses library-qualified filenames. Keep its original part geometry
// and colors, replacing only the root placements with the physical pieces in build order.
export function instructionSceneContent(packed: string, parts: LDrawPart[], hasAssemblies: boolean) {
  if (!hasAssemblies) return packed;
  const headers = [...packed.matchAll(/^\s*0[ \t]+FILE[ \t]+([^\r\n]+)/gmi)];
  const explicitRoot = headers.length > 0 && !/^\s*1\s/m.test(packed.slice(0, headers[0].index));
  const definitionsAt = headers[explicitRoot ? 1 : 0]?.index ?? packed.length;
  const definitions = packed.slice(definitionsAt);
  const files = new Map(headers.map(match => [filenameKey(match[1]), match[1].trim()]));
  const colors = packed.slice(0, definitionsAt).split('\n').filter(line => /^\s*0\s+!COLOUR\b/i.test(line));
  const rows = parts.map(part => {
    const name = filenameKey(part.filename);
    const file = files.get(name) ?? files.get('parts/' + name) ?? files.get('p/' + name) ?? part.filename;
    return (part.inverted ? '0 BFC INVERTNEXT\n' : '') + [1, part.colorCode, part.x, part.y, part.z, ...part.matrix, file].join(' ');
  });
  return ['0 FILE instruction-view.ldr', ...colors, ...rows, '0 NOFILE', definitions].join('\n');
}

export function assemblyLabel(scope: InstructionScope) {
  const { copy, name, start, end } = scope;
  if (!copy) return name;
  return name.replace(/-\d+$/, '') + ' · ' + copy.index + ' of ' + copy.total + ' · ' + (end-start) + (end-start === 1 ? ' pc each' : ' pcs each');
}

export function assemblyInstruction(view: InstructionView) {
  const target = view.scope.name;
  if (view.attachments.length) {
    const label = view.attachedScope ? assemblyLabel(view.attachedScope) : view.attachments.join(', ');
    const cue = view.attachedScope?.orientation;
    if (view.base) return 'Start with ' + label + '.';
    return 'Attach ' + label + ' to ' + (target || 'the main model') + '.' + (cue ? ' ' + cue + '.' : '');
  }
  return target ? 'Build ' + assemblyLabel(view.scope) + ' on the bench · Main step ' + view.rootStep : '';
}
