import { describe, expect, it } from 'vitest';
import { LDrawParser } from '../src/utils/ldrawParser';
import { assemblyInstruction, instructionSceneContent } from '../src/utils/instructionAssembly';

const part = (file: string, x = 0, color = 16) => `1 ${color} ${x} 0 0 1 0 0 0 1 0 0 0 1 ${file}`;
const parse = (lines: string[]) => LDrawParser.parseLDRContent(lines.join('\n'));
describe('physical instruction steps', () => {
  it('caps each authored group at five and honors the next boundary and its direction', () => {
    const m = parse(['0 !BRICKBUILDER DIRECTION Slide in.', ...Array.from({ length: 12 }, (_, i) => part('axle.dat', i)),
      '0 ROTSTEP 0 90 0 REL', part('wheel.dat')]);
    expect(m.steps.map(s => s.parts.length)).toEqual([5, 5, 2, 1]);
    expect(m.steps.map(s => s.direction)).toEqual(['Slide in.', 'Slide in.', 'Slide in.', undefined]);
    expect(m.steps.map(s => s.view?.end)).toEqual([5, 10, 12, 13]);
  });

  it('isolates nested bench builds, mounts them, and counts each physical occurrence once', () => {
    const source = ['0 FILE main.ldr', part('base.dat'), '0 STEP',
      '1 4 100 0 0 0 -1 0 1 0 0 0 0 1 Module ONE.ldr', part('pin.dat', 20, 1), '0 STEP', part('module one.LDR', 50, 2),
      '0 FILE module one.ldr', part('arm.dat', 5), '0 STEP', part('nested.ldr', 10),
      '0 FILE nested.ldr', part('custom.dat', 3), '0 STEP', part('tile.dat', 4, 14),
      '0 FILE custom.dat', part('subgeometry.dat')];
    const m = parse(source);
    expect(m.parts.map(p => p.filename)).toEqual(['base.dat','arm.dat','custom.dat','tile.dat','pin.dat','arm.dat','custom.dat','tile.dat']);
    expect(m.parts[2]).toMatchObject({ x: 100, y: 13, colorCode: 4, matrix: [0,-1,0,1,0,0,0,0,1] });
    expect(m.parts[6]).toMatchObject({ x: 63, y: 0, colorCode: 2 });
    expect(m.parts[7].colorCode).toBe(14);
    expect(m.steps[2].cumulativeParts.map(p => p.filename)).toEqual(['custom.dat']);
    expect(m.steps[4].view).toMatchObject({firstAdded: 2, end: 4, scope: {name: 'module one', start: 1, end: 4}, attachments: ['nested']});
    expect(m.steps[5].parts.map(p => p.filename)).toEqual(['pin.dat']);
    expect(m.steps[5].view).toMatchObject({ firstAdded: 1, end: 5, rootStep: 2, attachments: ['module one'] });
    expect(assemblyInstruction(m.steps.at(-1)!.view!)).toContain('to the main model');
    expect(m.steps.at(-1)!.cumulativeParts).toEqual(m.parts);
    expect(m.steps.flatMap(s => s.parts)).toEqual(m.parts);
    const packed = source.join('\n') + '\n0 FILE parts/base.dat\n0 Brick\n';
    const flat = instructionSceneContent(packed, m.parts, true);
    const renderRoot = flat.split('0 NOFILE')[0];
    expect(renderRoot).toContain('parts/base.dat');
    expect(renderRoot).not.toContain('Module ONE.ldr');
    expect(renderRoot.match(/^1 /gm)).toHaveLength(m.parts.length);
    expect(flat).toContain('0 FILE custom.dat');
  });

  it('finishes a large assemble-first group on the bench before mounting it once', () => {
    const model = parse([part('base.dat'), '0 STEP', '0 !BRICKBUILDER BUILD_TOGETHER',
      ...Array.from({ length: 7 }, (_, index) => part('clip.dat', index))]);
    expect(model.steps.map(step => step.parts.length)).toEqual([1, 5, 2, 0]);
    expect(model.steps[1].cumulativeParts).toHaveLength(5);
    expect(model.steps[3].view).toMatchObject({ firstAdded: 1, end: 8, attachments: ['Step 2 assembly'] });
  });

  it('preserves custom physical parts and handles malformed files without recursive expansion', () => {
    expect(parse([part('custom.ldr'), '0 FILE custom.ldr', '0 !LDRAW_ORG Unofficial_Part', part('internal.dat')]).parts[0].filename).toBe('custom.ldr');
    expect(() => parse(['0 FILE a.ldr', part('b.ldr'), '0 FILE b.ldr', part('a.ldr')])).toThrow(/nested/);
    expect(parse([part('part.dat').replace(' 0 0 0 ', ' NaN 0 0 ')]).parts).toHaveLength(0);
  });
});

it('hides the parent build on the bench and restores it when attaching or stepping back', async () => {
  const { Group, MeshBasicMaterial } = await import('three');
  const { createInstructionStepAppearance } = await import('../src/utils/instructionStepAppearance');
  const parts = Array.from({ length: 6 }, () => new Group());
  const appearance = createInstructionStepAppearance(parts, new MeshBasicMaterial());
  const visible = () => parts.flatMap((part, i) => part.visible ? [i] : []);
  appearance.update(4, 3, 2);
  expect(visible()).toEqual([2, 3]);
  appearance.update(5, 2, 0);
  expect(visible()).toEqual([0, 1, 2, 3, 4]);
  appearance.update(3, 2, 2);
  expect(visible()).toEqual([2]);
  appearance.dispose();
});

it('keeps copy counts, orientation and independent mounting positions in one instruction sequence', () => {
  const m = parse(['0 FILE main.ldr',part('base.dat'), '0 STEP',
    part('wheel-1.ldr', 20), '0 STEP', part('wheel-2.ldr', -20), '0 STEP',
    '0 FILE wheel-1.ldr','0 !BRICKBUILDER COPY 1 2',part('hub.dat', 0, 4),'0 STEP',
    '0 FILE wheel-2.ldr','0 !BRICKBUILDER COPY 2 2','0 !BRICKBUILDER ORIENTATION -1 0 0 0 1 0 0 0 -1',
    '1 4 0 0 0 -1 0 0 0 1 0 0 0 -1 hub.dat','0 STEP']);
  expect(m.parts.map(p => p.x)).toEqual([0,20,-20]);
  expect(m.steps.flatMap(s => s.parts)).toEqual(m.parts);
  expect(assemblyInstruction(m.steps[1].view!)).toContain('1 of 2 · 1 pc each');
  expect(assemblyInstruction(m.steps[4].view!)).toContain('2 of 2');
  expect(assemblyInstruction(m.steps[4].view!)).toContain('180°');
  expect(m.steps[4].view?.attachedScope).toMatchObject({start: 2, end: 3});
});

it('starts a stack of identical copies without asking for a mount on empty space', () => {
  const model = parse(['0 FILE base.ldr',part('stack-1.ldr'), '0 !BRICKBUILDER BASE','0 STEP',
    part('stack-2.ldr'), '0 STEP', '0 FILE stack-1.ldr','0 !BRICKBUILDER COPY 1 2',
    part('brick.dat'), '0 STEP','0 FILE stack-2.ldr','0 !BRICKBUILDER COPY 2 2',
    part('brick.dat',20), '0 STEP']);
  expect(assemblyInstruction(model.steps[1].view!)).toContain('Start with stack · 1 of 2');
  expect(assemblyInstruction(model.steps[3].view!)).toContain('Attach stack · 2 of 2');
  expect(model.steps.flatMap(step => step.parts)).toEqual(model.parts);
});
