import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import posthog from 'posthog-js';
import { ModelShareMenu } from '../src/components/ModelShareMenu';

const auth = vi.hoisted(() => ({ user: null as null | { id: string; is_anonymous?: boolean } }));
vi.mock('../src/contexts/AuthContext', () => ({ useAuth: () => auth }));
vi.mock('posthog-js', () => ({ default: { capture: vi.fn() } }));
let root: ReturnType<typeof createRoot>, container: HTMLDivElement;
const writeText = vi.fn();
beforeEach(() => {
  auth.user = null;
  writeText.mockReset().mockResolvedValue(undefined);
  Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText } });
  container = document.createElement('div'); document.body.appendChild(container); root = createRoot(container);
  act(() => root.render(<ModelShareMenu generationId="revision & 2" modelName="Cat & dog" />));
});
afterEach(() => { act(() => root.unmount()); container.remove(); });
const open = () => act(() => container.querySelector('button')!.click());
const button = (label: string) => [...container.querySelectorAll('button')].find(item => item.textContent?.includes(label))!;

it('copies the exact model with a fresh preview cache key', async () => {
  open();
  const url = `${window.location.origin}/?id=revision+%26+2&card=4`;
  const facebook = container.querySelector<HTMLAnchorElement>('a[href*="facebook"]')!;
  const twitter = container.querySelector<HTMLAnchorElement>('a[href*="twitter"]')!;
  expect(new URL(facebook.href).searchParams.get('u')).toBe(url);
  expect(new URL(twitter.href).searchParams.get('url')).toBe(url);
  expect(new URL(twitter.href).searchParams.get('text')).toBe('Check out Cat & dog on BrickBuilder!');
  expect(facebook.rel).toContain('noopener');
  await act(async () => button('Copy link').click());
  expect(writeText).toHaveBeenCalledWith(url);
  expect(container.querySelector('[role="status"]')!.textContent).toBe('Link copied!');
  expect(posthog.capture).toHaveBeenCalledWith('generated_model_share_clicked', { generation_id: 'revision & 2', destination: 'url' });
});

it('copies an Instagram link and explains where to paste it', async () => {
  open();
  await act(async () => button('Instagram').click());
  expect(writeText).toHaveBeenCalledOnce();
  expect(container.querySelector('[role="status"]')!.textContent).toContain('Instagram message or story link sticker');
});

it('provides a selected manual-copy fallback when clipboard access fails', async () => {
  writeText.mockRejectedValue(new Error('Permission denied'));
  open();
  await act(async () => button('Copy link').click());
  const input = container.querySelector('input')!;
  expect(document.activeElement).toBe(input);
  expect(input.selectionEnd).toBe(input.value.length);
  expect(container.textContent).toContain('Select and copy');
  expect(container.textContent).not.toContain('Link copied!');
});

it('focuses actions, closes with Escape or outside click, and restores trigger focus on Escape', () => {
  open();
  expect(document.activeElement).toBe(button('Copy link'));
  act(() => button('Copy link').dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })));
  expect(container.querySelector('[role="dialog"]')).toBeNull();
  expect(document.activeElement).toBe(container.querySelector('button'));
  open();
  act(() => document.body.dispatchEvent(new Event('pointerdown', { bubbles: true })));
  expect(container.querySelector('[role="dialog"]')).toBeNull();
});

it('leaves the social anchors available to the browser and resets the menu when the revision changes', () => {
  open();
  const [facebook, twitter] = container.querySelectorAll('a');
  for (const [anchor, destination] of [[facebook, 'facebook'], [twitter, 'twitter']] as const) {
    expect(anchor.target).toBe('_blank');
    act(() => anchor.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true })));
    expect(anchor.isConnected).toBe(true);
    expect(posthog.capture).toHaveBeenCalledWith('generated_model_share_clicked', {
      generation_id: 'revision & 2', destination,
    });
  }
  act(() => root.render(<ModelShareMenu generationId="next" modelName="Next" />));
  expect(container.querySelector('[role="dialog"]')).toBeNull();
  open();
  expect(container.querySelector('input')!.value).toBe(`${window.location.origin}/?id=next&card=4`);
});

it.each(['Copy link', 'Instagram'])('keeps %s actionable after Safari blurs without a focus target', async label => {
  open();
  const target = button(label);
  act(() => document.activeElement!.dispatchEvent(new FocusEvent('focusout', { bubbles: true, relatedTarget: null })));
  expect(container.querySelector('[role="dialog"]')).not.toBeNull();
  await act(async () => target.click());
  expect(writeText).toHaveBeenCalledOnce();
  expect(container.querySelector('[role="status"]')!.textContent).toContain('Link copied');
});

it('closes when keyboard focus moves to an outside control', () => {
  open();
  const outside = document.createElement('button');
  document.body.appendChild(outside);
  act(() => outside.focus());
  expect(container.querySelector('[role="dialog"]')).toBeNull();
  outside.remove();
});

it.each(['Copy link', 'Instagram', 'Facebook', 'X (Twitter)'])(
  'keeps %s mounted when WebKit focuses the surrounding model dialog before click',
  async label => {
    const panel = document.createElement('dialog');
    panel.open = true;
    panel.tabIndex = -1;
    document.body.appendChild(panel);
    panel.appendChild(container);
    try {
      open();
      const popup = container.querySelector('[role="dialog"]')!;
      const action = [...popup.querySelectorAll<HTMLButtonElement | HTMLAnchorElement>('button, a')]
        .find(item => item.textContent?.includes(label))!;
      act(() => {
        action.dispatchEvent(new Event('pointerdown', { bubbles: true }));
        panel.focus();
      });
      expect(document.activeElement).toBe(panel);
      expect(action.isConnected).toBe(true);

      if (action instanceof HTMLAnchorElement) {
        expect(action.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true }))).toBe(true);
        expect(posthog.capture).toHaveBeenCalledWith('generated_model_share_clicked', {
          generation_id: 'revision & 2', destination: label === 'Facebook' ? 'facebook' : 'twitter',
        });
      } else {
        await act(async () => action.click());
        expect(writeText).toHaveBeenCalledWith(container.querySelector('input')!.value);
      }
    } finally {
      document.body.appendChild(container);
      panel.remove();
    }
  },
);

it.each(['Copy link', 'Instagram'])('writes the exact link with the selected-input fallback for %s', async label => {
  Object.defineProperty(navigator, 'clipboard', { configurable: true, value: undefined });
  const setData = vi.fn();
  const legacyCopy = vi.fn(() => {
    const input = container.querySelector('input')!;
    expect(document.activeElement).toBe(input);
    expect(input.selectionStart).toBe(0);
    expect(input.selectionEnd).toBe(input.value.length);
    const event = new Event('copy', { bubbles: true, cancelable: true });
    Object.defineProperty(event, 'clipboardData', { value: { setData } });
    input.dispatchEvent(event);
    expect(event.defaultPrevented).toBe(true);
    return true;
  });
  Object.defineProperty(document, 'execCommand', { configurable: true, value: legacyCopy });
  try {
    open();
    await act(async () => button(label).click());
    expect(legacyCopy).toHaveBeenCalledWith('copy');
    expect(setData).toHaveBeenCalledWith('text/plain', container.querySelector('input')!.value);
    expect(container.querySelector('[role="status"]')!.textContent).toContain('Link copied');
    expect(document.activeElement).toBe(button(label === 'Instagram' ? 'Copy link' : 'Link copied'));
  } finally {
    Reflect.deleteProperty(document, 'execCommand');
  }
});

it('uses the native copy action when the browser omits clipboardData', async () => {
  writeText.mockRejectedValue(new Error('Permission denied'));
  const legacyCopy = vi.fn(() => {
    const input = container.querySelector('input')!;
    expect(input.value.slice(input.selectionStart!, input.selectionEnd!)).toBe(
      `${window.location.origin}/?id=revision+%26+2&card=4`,
    );
    const event = new Event('copy', { bubbles: true, cancelable: true });
    input.dispatchEvent(event);
    expect(event.defaultPrevented).toBe(false);
    return true;
  });
  Object.defineProperty(document, 'execCommand', { configurable: true, value: legacyCopy });
  try {
    open();
    await act(async () => button('Copy link').click());
    expect(legacyCopy).toHaveBeenCalledWith('copy');
    expect(container.querySelector('[role="status"]')?.textContent).toBe('Link copied!');
  } finally {
    Reflect.deleteProperty(document, 'execCommand');
  }
});

it('offers manual copying when the command reports success without a copy event', async () => {
  writeText.mockRejectedValue(new Error('Permission denied'));
  Object.defineProperty(document, 'execCommand', { configurable: true, value: vi.fn(() => true) });
  try {
    open();
    await act(async () => button('Copy link').click());
    expect(container.querySelector('[role="status"]')!.textContent).toContain('Select and copy');
    expect(document.activeElement).toBe(container.querySelector('input'));
  } finally {
    Reflect.deleteProperty(document, 'execCommand');
  }
});

it('adds the signed-in sender ID to copied and social links', async () => {
  auth.user = { id: '11111111-1111-4111-8111-111111111111' };
  act(() => root.render(<ModelShareMenu generationId="model" modelName="Model" />));
  open();
  const url = container.querySelector('input')!.value;
  expect(url).toBe(`${window.location.origin}/?id=model&card=4&ref=${auth.user.id}`);
  const [facebook, twitter] = container.querySelectorAll<HTMLAnchorElement>('a');
  expect(new URL(facebook.href).searchParams.get('u')).toBe(url);
  expect(new URL(twitter.href).searchParams.get('url')).toBe(url);
  await act(async () => button('Instagram').click());
  expect(writeText).toHaveBeenCalledWith(url);
  await act(async () => button('Copy link').click());
  expect(writeText).toHaveBeenCalledWith(url);
  expect(container.querySelector('[role="status"]')?.textContent).toBe('Link copied!');
});

it('never adds a referral for guests, including anonymous Auth users', () => {
  auth.user = { id: '11111111-1111-4111-8111-111111111111', is_anonymous: true };
  act(() => root.render(<ModelShareMenu generationId="model" modelName="Model" />));
  open();
  expect(new URL(container.querySelector('input')!.value).searchParams.has('ref')).toBe(false);
});

it('shows the reward explanation directly in the share popup', () => {
  open();
  const popup = container.querySelector('[role="dialog"]')!;
  expect(popup.querySelector('strong')?.textContent).toBe('300 credits');
  expect(popup.textContent).toContain('Earn 300 credits (20 LEGO® generations) when someone creates an account through your shared link.');
  expect(popup.textContent).toContain('Sign in before sharing to earn credits.');
  expect(popup.querySelector('[aria-label="About referral credits"]')).toBeNull();
});


it('shows the referral badge on the closed Share button and opens sharing when clicked', () => {
  const trigger = container.querySelector('button')!;
  const badge = trigger.querySelector<HTMLElement>('[aria-label="Earn 300 credits by sharing"]')!;
  expect(badge.textContent).toContain('+ 300');
  expect(container.querySelector('[role="dialog"]')).toBeNull();
  act(() => badge.click());
  expect(trigger.getAttribute('aria-expanded')).toBe('true');
  expect(container.querySelector('[role="dialog"]')).not.toBeNull();
  expect(container.querySelector('[role="dialog"]')!.textContent).not.toContain('+ 300');
  expect(posthog.capture).toHaveBeenCalledWith('generated_model_referral_badge_clicked', { authenticated: false });
});

it('keeps guest copy feedback and manual selection visible alongside the referral explanation', async () => {
  open();
  await act(async () => button('Copy link').click());
  expect(writeText).toHaveBeenCalledOnce();
  expect(container.querySelector('[role="status"]')?.textContent).toBe('Link copied!');
  const input = container.querySelector('input')!;
  act(() => { input.focus(); input.click(); });
  expect(document.activeElement).toBe(input);
  expect(input.selectionStart).toBe(0);
  expect(input.selectionEnd).toBe(input.value.length);
  expect(container.querySelector('[aria-label="Share model"]')?.textContent).toContain('Sign in before sharing to earn credits.');
});
