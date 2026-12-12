import React, { act, createRef } from 'react';
import { createRoot } from 'react-dom/client';
import { readFileSync } from 'node:fs';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import posthog from 'posthog-js';
import { LandingCreateInput } from '../src/components/LandingCreateInput';
vi.mock('posthog-js', () => ({ default: { capture: vi.fn() } }));
let host: HTMLDivElement;
let root: ReturnType<typeof createRoot>;
let props: React.ComponentProps<typeof LandingCreateInput>;
beforeEach(() => {
  vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true);
  host = document.createElement('div'); document.body.append(host); root = createRoot(host);
  props = { prompt: '', onChange: vi.fn(), onFocus: vi.fn(), onBlur: vi.fn(), inputRef: createRef(), previewUrl: null,
    generationSettings: { open: false, controls: 'settings', onOpen: vi.fn() }, onPick: vi.fn(), onRemove: vi.fn(), onOpenExample: vi.fn(), busy: false };
  vi.mocked(posthog.capture).mockClear();
});
afterEach(() => { act(() => root.unmount()); host.remove(); vi.unstubAllGlobals(); });
it('leaves space below the upload card so its outline clears the generate controls', () => {
  const styles = document.createElement('style');
  styles.textContent = readFileSync('src/pages/LandingPage.css', 'utf8');
  document.head.append(styles);
  try {
    act(() => root.render(<LandingCreateInput {...props} />));
    const card = host.querySelector('.landing-upload-prompt')!;
    expect(getComputedStyle(card).marginBottom).toBe('12px');
  } finally {
    styles.remove();
  }
});

it('expands on focus without replacing the focused input and stays expanded after blur', () => {
  act(() => root.render(<LandingCreateInput {...props} />));
  const input = host.querySelector('input')!;
  expect(host.querySelector('.landing-upload-prompt--text-first')).toBeNull();
  act(() => input.focus());
  expect(host.querySelector('.landing-upload-prompt--text-first')).not.toBeNull();
  expect(host.querySelector('input')).toBe(input);
  expect(document.activeElement).toBe(input);
  expect(host.querySelector('.landing-upload-target')?.textContent).toBe('Upload image');
  expect(props.onFocus).toHaveBeenCalledOnce();
  act(() => input.blur()); act(() => input.focus());
  expect(posthog.capture).toHaveBeenCalledExactlyOnceWith('landing_text_entry_expanded');
  act(() => host.querySelector<HTMLButtonElement>('.landing-upload-target')!.click());
  expect(props.onPick).toHaveBeenCalledOnce();
});
it('starts text-first for a restored prompt and preserves image removal', () => {
  act(() => root.render(<LandingCreateInput {...props} prompt="A castle" previewUrl="blob:preview" fileName="castle.png" />));
  expect(host.querySelector('.landing-upload-prompt--text-first')).not.toBeNull();
  expect(host.querySelector('input')?.value).toBe('A castle');
  expect(host.querySelector('img')?.getAttribute('src')).toBe('blob:preview');
  act(() => host.querySelector<HTMLButtonElement>('[aria-label="Remove image"]')!.click());
  expect(props.onRemove).toHaveBeenCalledOnce();
});
it('respects reduced motion when expanding', () => {
  vi.stubGlobal('matchMedia', vi.fn(() => ({ matches: true })));
  act(() => root.render(<LandingCreateInput {...props} />));
  const card = host.querySelector<HTMLElement>('.landing-upload-prompt')!;
  card.animate = vi.fn();
  act(() => host.querySelector('input')!.focus());
  expect(card.animate).not.toHaveBeenCalled();
  expect(card.classList.contains('landing-upload-prompt--text-first')).toBe(true);
});

it('opens settings from the gear without submitting', () => {
  const submit = vi.fn(event => event.preventDefault());
  act(() => root.render(<form onSubmit={submit}><LandingCreateInput {...props} /></form>));
  const gear = host.querySelector<HTMLButtonElement>('[aria-label="Generation settings"]')!;
  expect(gear.previousElementSibling?.getAttribute('aria-label')).toBe('Generate');
  expect(gear.getAttribute('aria-controls')).toBe('settings');
  expect(gear.getAttribute('aria-expanded')).toBe('false');
  act(() => gear.click());
  expect(props.generationSettings.onOpen).toHaveBeenCalledWith(gear);
  expect(submit).not.toHaveBeenCalled();
  expect(posthog.capture).toHaveBeenCalledWith('landing_generation_settings_clicked', { source: 'generate_button' });
});

it.each(['mambo', 'lambo', 'LAMBORGHINI', 'make a red Aventador SVJ', 'Huracán', 'Murcielago',
  'a 350 GT', 'Sián', 'Revuelto', 'Countach', 'set 42115-1', 'a blue avent'])(
  'offers the verified Sián when someone types %s', prompt => {
    act(() => root.render(<LandingCreateInput {...props} prompt={prompt} />));
    const input = host.querySelector('input')!;
    act(() => input.focus());
    const match = host.querySelector<HTMLButtonElement>('.landing-example-match')!;
    expect(match.textContent).toContain('Lamborghini Sián FKP 37');
    act(() => match.click());
    expect(props.onOpenExample).toHaveBeenCalledWith('79949ae4-8294-4fe1-91d8-3216ad97f7e9');
    expect(input.value).toBe(prompt);
    expect(props.onChange).not.toHaveBeenCalled();
    expect(posthog.capture).toHaveBeenCalledWith('landing_example_opened', { set_id: '42115-1', source: 'prompt' });
  },
);

it('leaves unrelated searches alone and lets keyboard users reach or dismiss the match', () => {
  const render = (prompt: string) => act(() => root.render(<LandingCreateInput {...props} prompt={prompt} />));
  render('a chambord castle and lambosaurus');
  const input = host.querySelector('input')!;
  act(() => input.focus());
  expect(host.querySelector('.landing-example-match')).toBeNull();
  render('Aventador');
  const match = host.querySelector<HTMLButtonElement>('.landing-example-match')!;
  act(() => match.focus());
  expect(document.activeElement).toBe(match);
  act(() => match.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })));
  expect(host.querySelector('.landing-example-match')).toBeNull();
  expect(document.activeElement).toBe(input);
  expect(props.onOpenExample).not.toHaveBeenCalled();
});
