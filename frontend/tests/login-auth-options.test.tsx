import React from 'react';
import { createRoot } from 'react-dom/client';
import { act } from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { MemoryRouter } from 'react-router-dom';
import posthog from 'posthog-js';

const device = vi.hoisted(() => ({ apple: false, passkey: false, signInWithApple: vi.fn(), signInWithPasskey: vi.fn() }));
vi.mock('../src/services/deviceAuth', () => ({
  deviceAuthOptions: () => ({ apple: device.apple, passkey: device.passkey }),
  signInWithApple: device.signInWithApple, signInWithPasskey: device.signInWithPasskey,
}));
const signup = vi.hoisted(() => ({ verify: vi.fn(), resend: vi.fn() }));
vi.mock('../src/services/passwordAuth', async () => ({
  ...await vi.importActual('../src/services/passwordAuth'), verifySignupCode: signup.verify, resendSignupCode: signup.resend,
}));
const navigate = vi.fn();
const billing = vi.hoisted(() => ({ plans: [{ key: 'free', credits: 300 }] }));
vi.mock('../src/contexts/BillingContext', () => ({ useBilling: () => billing }));
const loginLocation = vi.hoisted(() => ({ search: '', state: null as { from: string } | null }));
const auth = {
  isSupabaseConfigured: true,
  signIn: vi.fn(),
  signInWithGoogle: vi.fn(),
  signInWithOtp: vi.fn(),
  verifyOtp: vi.fn(),
};

vi.mock('posthog-js', () => ({
  default: {
    capture: vi.fn(),
  },
}));

vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual<typeof import('react-router-dom')>('react-router-dom');

  return {
    ...actual,
    useNavigate: () => navigate,
    useLocation: () => loginLocation,
  };
});

vi.mock('../src/contexts/AuthContext', () => ({
  useAuth: () => auth,
}));

vi.mock('../src/components/SEO', () => ({
  SEO: () => null,
}));

vi.mock('../src/components/FallingBricks', () => ({
  default: () => null,
}));

vi.mock('../src/components/SiteFooter', () => ({
  SiteFooter: () => null,
}));

import LoginModal from '../src/components/LoginModal';
import LoginPage from '../src/pages/LoginPage';
import SignupPage from '../src/pages/SignupPage';

function renderIntoBody(node: React.ReactNode) {
  const container = document.createElement('div');
  document.body.appendChild(container);
  const root = createRoot(container);

  act(() => {
    root.render(node);
  });

  return {
    container,
    unmount: () => {
      act(() => {
        root.unmount();
      });
      container.remove();
    },
  };
}

function findButton(container: HTMLElement, label: string) {
  return Array.from(container.querySelectorAll('button')).find(
    (button) => button.textContent?.trim() === label,
  ) as HTMLButtonElement | undefined;
}

function changeInput(input: HTMLInputElement, value: string) {
  const valueSetter = Object.getOwnPropertyDescriptor(
    HTMLInputElement.prototype,
    'value',
  )?.set;

  act(() => {
    valueSetter?.call(input, value);
    input.dispatchEvent(new Event('input', { bubbles: true }));
    input.dispatchEvent(new Event('change', { bubbles: true }));
  });
}

it('keeps account login closed in the standalone local app', () => {
  vi.stubEnv('VITE_API_MODE', 'local');
  auth.isSupabaseConfigured = false;
  const { container, unmount } = renderIntoBody(<LoginModal open onClose={vi.fn()} />);
  try {
    expect(container.innerHTML).toBe('');
  } finally {
    unmount();
    auth.isSupabaseConfigured = true;
    vi.unstubAllEnvs();
  }
});

describe('login auth options', () => {
  beforeEach(() => {
    delete window.__BRICKBUILDER_NATIVE_APP__;
    auth.isSupabaseConfigured = true;
    loginLocation.search = '';
    loginLocation.state = null;
    auth.signIn.mockReset();
    auth.signIn.mockResolvedValue({ error: null });
    auth.signInWithGoogle.mockReset();
    auth.signInWithGoogle.mockResolvedValue({ error: null });
    auth.signInWithOtp.mockReset();
    auth.signInWithOtp.mockResolvedValue({ error: null });
    auth.verifyOtp.mockReset();
    auth.verifyOtp.mockResolvedValue({ error: null });
    navigate.mockReset();
    vi.mocked(posthog.capture).mockClear();
    Object.defineProperty(window, 'scrollTo', {
      value: vi.fn(),
      writable: true,
    });
  });

  it('offers password signup with the intended destination', () => {
    loginLocation.state = { from: '/community' };
    const { container, unmount } = renderIntoBody(<MemoryRouter><SignupPage /></MemoryRouter>);
    try {
      const link = [...container.querySelectorAll('a')].find(a => a.textContent === 'Sign up with a password');
      expect(link?.getAttribute('href')).toBe('/login?method=password&next=%2Fcommunity');
    } finally { unmount(); }
  });

  it.each(['page', 'modal'])('does not navigate before signup confirmation on %s', async surface => {
    auth.signIn.mockResolvedValue({ error: null, confirmationRequired: true });
    const onSuccess = vi.fn();
    const { container, unmount } = renderIntoBody(surface === 'page' ? <MemoryRouter><LoginPage /></MemoryRouter> : <LoginModal open onClose={() => undefined} onSuccess={onSuccess} />);
    try {
      act(() => findButton(container, 'Use password')?.click());
      changeInput(container.querySelector('input[type="email"]')!, 'new@example.test');
      changeInput(container.querySelector('input[type="password"]')!, 'new-password');
      await act(async () => { container.querySelector('form')!.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true })); });
      expect(container.querySelector('[role="status"]')?.textContent).toContain('check your email');
      expect(container.textContent).toContain('Forgot password');
      expect(navigate).not.toHaveBeenCalled(); expect(onSuccess).not.toHaveBeenCalled();
      expect(container.querySelector('input[type="password"]')).toBeNull();
      changeInput(container.querySelector('input[autocomplete="one-time-code"]')!, '123456');
      signup.verify.mockRejectedValueOnce(new Error('Code expired'));
      await act(async () => { container.querySelector('form')!.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true })); });
      expect(container.textContent).toContain('Code expired');
      expect(navigate).not.toHaveBeenCalled(); expect(onSuccess).not.toHaveBeenCalled();
      signup.resend.mockResolvedValue(undefined);
      await act(async () => findButton(container, 'Resend code')?.click());
      expect(signup.resend).toHaveBeenCalledWith('new@example.test', surface === 'page' ? '/dashboard' : undefined);
      signup.verify.mockResolvedValue(undefined);
      await act(async () => { container.querySelector('form')!.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true })); });
      expect(signup.verify).toHaveBeenCalledWith('new@example.test', '123456');
      expect(auth.signIn).toHaveBeenCalledTimes(1);
      if (surface === 'page') expect(navigate).toHaveBeenCalledWith('/dashboard');
      else expect(onSuccess).toHaveBeenCalledTimes(1);

    } finally { unmount(); }
  });

  it.each(['page', 'modal'])('offers code-only email login copy in native iOS on %s', surface => {
    window.__BRICKBUILDER_NATIVE_APP__ = { platform: 'ios', version: '1.0.5' };
    const { container, unmount } = renderIntoBody(surface === 'page' ? <MemoryRouter><LoginPage /></MemoryRouter> : <LoginModal open onClose={() => undefined} />);
    try { expect(container.textContent).toContain('Continue with email code'); expect(container.textContent).not.toContain('magic link'); }
    finally { unmount(); delete window.__BRICKBUILDER_NATIVE_APP__; }
  });

  it('keeps the modal on the email flow by default and exposes a password toggle', () => {
    const { container, unmount } = renderIntoBody(
      <LoginModal open onClose={() => undefined} />,
    );

    try {
      expect(container.textContent).toContain('Enter email to login or sign-up.');
      expect(container.textContent).toContain('Continue with magic link');
      expect(container.querySelector('input[type="password"]')).toBeNull();

      const toggle = findButton(container, 'Use password');
      expect(toggle).toBeDefined();

      act(() => {
        toggle?.click();
      });

      expect(container.querySelector('input[type="password"]')).not.toBeNull();
      expect(container.textContent).toContain('Sign in with your password, or create an account if you’re new.');
      expect(posthog.capture).toHaveBeenCalledWith('auth_method_selected', {
        surface: 'login_modal',
        method: 'password',
      });
    } finally {
      unmount();
    }
  });

  it.each(['page', 'modal'])('only shows password recovery when password login is selected on %s', surface => {
    const { container, unmount } = renderIntoBody(surface === 'page' ? <MemoryRouter><LoginPage /></MemoryRouter> : <LoginModal open onClose={() => undefined} />);
    try {
      expect(findButton(container, 'Forgot password')).toBeUndefined();
      expect(container.textContent).not.toContain('Previously signed in with Google?');

      act(() => findButton(container, 'Use password')?.click());
      expect(findButton(container, 'Forgot password')).toBeDefined();
      expect(container.textContent).not.toContain('Previously signed in with Google?');
      expect(container.textContent).not.toContain('Reset or create a password');

      act(() => findButton(container, 'Use magic link instead')?.click());
      expect(container.querySelector('input[type="password"]')).toBeNull();
      expect(findButton(container, 'Forgot password')).toBeUndefined();
    } finally { unmount(); }
  });

  it('submits password sign-in from the modal', async () => {
    const onSuccess = vi.fn();
    const { container, unmount } = renderIntoBody(
      <LoginModal open onClose={() => undefined} onSuccess={onSuccess} />,
    );

    try {
      act(() => {
        findButton(container, 'Use password')?.click();
      });

      const emailInput = container.querySelector('input[type="email"]') as HTMLInputElement;
      const passwordInput = container.querySelector('input[type="password"]') as HTMLInputElement;
      const form = container.querySelector('form') as HTMLFormElement;

      changeInput(emailInput, 'builder@example.com');
      changeInput(passwordInput, 'secret-password');

      await act(async () => {
        form.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }));
      });

      expect(auth.signIn).toHaveBeenCalledWith('builder@example.com', 'secret-password', undefined);
      expect(onSuccess).toHaveBeenCalledOnce();
      expect(localStorage.getItem('remember_email')).toBe('builder@example.com');
      expect(posthog.capture).toHaveBeenCalledWith('auth_password_login_submitted', {
        surface: 'login_modal',
        method: 'password',
      });
    } finally {
      unmount();
    }
  });

  it('lets the login page switch to password sign-in and navigate after success', async () => {
    const { container, unmount } = renderIntoBody(
      <MemoryRouter>
        <LoginPage />
      </MemoryRouter>,
    );

    try {
      expect(container.textContent).toContain('Enter email to login or sign-up.');

      act(() => {
        findButton(container, 'Use password')?.click();
      });

      const emailInput = container.querySelector('input[type="email"]') as HTMLInputElement;
      const passwordInput = container.querySelector('input[type="password"]') as HTMLInputElement;

      changeInput(emailInput, 'reviewer@example.com');
      changeInput(passwordInput, 'app-store-password');
      const form = container.querySelector('form') as HTMLFormElement;

      await act(async () => {
        form.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }));
      });

      expect(auth.signIn).toHaveBeenCalledWith('reviewer@example.com', 'app-store-password', '/dashboard');
      expect(navigate).toHaveBeenCalledWith('/dashboard');
      expect(posthog.capture).toHaveBeenCalledWith('auth_method_selected', {
        surface: 'login_page',
        method: 'password',
      });
    } finally {
      unmount();
    }
  });

  it('passes redirect targets into magic link requests', async () => {
    const modalRender = renderIntoBody(
      <LoginModal open onClose={() => undefined} redirectTo="/community" />,
    );

    try {
      changeInput(
        modalRender.container.querySelector('input[type="email"]') as HTMLInputElement,
        'modal@example.com',
      );

      await act(async () => {
        (modalRender.container.querySelector('form') as HTMLFormElement).dispatchEvent(
          new Event('submit', { bubbles: true, cancelable: true }),
        );
      });

      expect(auth.signInWithOtp).toHaveBeenCalledWith('modal@example.com', '/community');
    } finally {
      modalRender.unmount();
    }

    auth.signInWithOtp.mockClear();

    const pageRender = renderIntoBody(
      <MemoryRouter>
        <LoginPage />
      </MemoryRouter>,
    );

    try {
      changeInput(
        pageRender.container.querySelector('input[type="email"]') as HTMLInputElement,
        'page@example.com',
      );

      await act(async () => {
        (pageRender.container.querySelector('form') as HTMLFormElement).dispatchEvent(
          new Event('submit', { bubbles: true, cancelable: true }),
        );
      });

      expect(auth.signInWithOtp).toHaveBeenCalledWith('page@example.com', '/dashboard');
    } finally {
      pageRender.unmount();
    }
  });

  it.each(['url', 'state'] as const)('starts OAuth login with password using %s context and returns to consent', async source => {
    const destination = '/oauth/consent?authorization_id=review-request';
    if (source === 'url') loginLocation.search = `?${new URLSearchParams({ next: destination })}`;
    else loginLocation.state = { from: destination };
    const { container, unmount } = renderIntoBody(<MemoryRouter><LoginPage /></MemoryRouter>);
    try {
      expect(container.textContent).toContain('Sign in to connect');
      expect(container.querySelector('input[type="password"]')).not.toBeNull();
      changeInput(container.querySelector('input[type="email"]') as HTMLInputElement, 'reviewer@example.com');
      changeInput(container.querySelector('input[type="password"]') as HTMLInputElement, 'review-password');
      await act(async () => {
        container.querySelector('form')?.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }));
      });
      expect(auth.signIn).toHaveBeenCalledWith('reviewer@example.com', 'review-password', destination);
      expect(auth.signInWithOtp).not.toHaveBeenCalled();
      expect(navigate).toHaveBeenCalledWith(destination);
    } finally {
      unmount();
    }
  });

  it('keeps the OAuth request when an alternative sign-in method is selected', async () => {
    const destination = '/oauth/consent?authorization_id=review-request';
    loginLocation.search = `?${new URLSearchParams({ next: destination })}`;
    const { container, unmount } = renderIntoBody(<MemoryRouter><LoginPage /></MemoryRouter>);
    try {
      await act(async () => findButton(container, 'Continue with Google')?.click());
      expect(auth.signInWithGoogle).toHaveBeenCalledWith(destination);
      act(() => findButton(container, 'Use magic link instead')?.click());
      changeInput(container.querySelector('input[type="email"]') as HTMLInputElement, 'reviewer@example.com');
      await act(async () => {
        container.querySelector('form')?.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }));
      });
      expect(auth.signInWithOtp).toHaveBeenCalledWith('reviewer@example.com', destination);
    } finally {
      unmount();
    }
  });

  it('shows invalid password errors without sending a verification email or leaving the request', async () => {
    loginLocation.search = '?next=%2Foauth%2Fconsent%3Fauthorization_id%3Dreview-request';
    auth.signIn.mockResolvedValue({ error: { message: 'Invalid login credentials' } });
    const { container, unmount } = renderIntoBody(<MemoryRouter><LoginPage /></MemoryRouter>);
    try {
      changeInput(container.querySelector('input[type="email"]') as HTMLInputElement, 'reviewer@example.com');
      changeInput(container.querySelector('input[type="password"]') as HTMLInputElement, 'wrong-password');
      await act(async () => {
        container.querySelector('form')?.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }));
      });
      expect(container.textContent).toContain('Invalid login credentials');
      expect(navigate).not.toHaveBeenCalled();
      expect(auth.signInWithOtp).not.toHaveBeenCalled();
    } finally {
      unmount();
    }
  });
});


it('presents the credits gate with Google first and verifies email signup before continuing', async () => {
  auth.signInWithOtp.mockResolvedValue({ error: null }); auth.verifyOtp.mockResolvedValue({ error: null });
  const savedDraft = vi.fn(); const onSuccess = vi.fn();
  const { container, unmount } = renderIntoBody(<LoginModal open intent="claim_credits" onClose={() => undefined} onSuccess={onSuccess} onBeforeOAuthRedirect={savedDraft} redirectTo="/" />);
  try {
    expect(container.textContent).toContain('Sign in or create an account to choose a subscription.');
    expect(container.textContent!.indexOf('Continue with Google')).toBeLessThan(container.textContent!.indexOf('Get code'));
    changeInput(container.querySelector('input[type=email]')!, 'new@example.com');
    await act(async () => container.querySelector('form')!.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true })));
    expect(savedDraft).toHaveBeenCalledOnce(); expect(auth.signInWithOtp).toHaveBeenCalledWith('new@example.com', '/');
    expect(onSuccess).not.toHaveBeenCalled();
    changeInput(container.querySelector('input[autocomplete="one-time-code"]')!, '123456');
    await act(async () => container.querySelector('form')!.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true })));
    expect(onSuccess).toHaveBeenCalledOnce();
    expect(container.querySelector('a[href="/terms"]')).not.toBeNull();
    expect(posthog.capture).toHaveBeenCalledWith('auth_modal_opened', { surface: 'login_modal', intent: 'claim_credits' });
  } finally { unmount(); }
});

it('does not redirect or lose the draft when persisting an uploaded image fails', async () => {
  auth.signInWithGoogle.mockClear();
  const { container, unmount } = renderIntoBody(<LoginModal open intent="claim_credits" onClose={() => undefined} onBeforeOAuthRedirect={() => { throw new Error('Storage full'); }} />);
  try {
    await act(async () => findButton(container, 'Continue with Google')!.click());
    expect(auth.signInWithGoogle).not.toHaveBeenCalled();
    expect(container.querySelector('[role=alert]')?.textContent).toContain('save your draft');
  } finally { unmount(); }
});


it('does not advertise an obsolete Free allowance', () => {
  billing.plans = [{ key: 'free', credits: 450 }];
  const { container, unmount } = renderIntoBody(<LoginModal open intent="claim_credits" onClose={() => undefined} />);
  try { expect(container.textContent).not.toContain('450 free credits'); }
  finally { unmount(); billing.plans = [{ key: 'free', credits: 300 }]; }
});


it('offers Apple and passkey sign-in in iOS and completes modal sign-in in place', async () => {
  window.__BRICKBUILDER_NATIVE_APP__ = { platform: 'ios', version: '1.0.6', appleSignIn: true, passkeys: true };
  device.apple = true; device.passkey = true;
  device.signInWithApple.mockResolvedValue(true);
  const success = vi.fn();
  const { container, unmount } = renderIntoBody(<LoginModal open onClose={vi.fn()} onSuccess={success} />);
  try {
    expect(findButton(container, 'Continue with Google')).toBeUndefined();
    expect(findButton(container, 'Sign in with a passkey')).toBeDefined();
    await act(async () => container.querySelector<HTMLImageElement>('img[alt="Sign in with Apple"]')!.closest('button')!.click());
    expect(device.signInWithApple).toHaveBeenCalledWith(expect.any(AbortSignal));
    expect(success).toHaveBeenCalledOnce();
  } finally {
    unmount(); device.apple = false; device.passkey = false;
    delete window.__BRICKBUILDER_NATIVE_APP__;
  }
});

it('takes passkey sign-in back to the requested page', async () => {
  device.passkey = true;
  device.signInWithPasskey.mockResolvedValue(true);
  loginLocation.search = '?next=%2Fbilling';
  const { container, unmount } = renderIntoBody(<MemoryRouter><LoginPage /></MemoryRouter>);
  try {
    await act(async () => findButton(container, 'Sign in with a passkey')!.click());
    expect(device.signInWithPasskey).toHaveBeenCalledWith(expect.any(AbortSignal));
    expect(navigate).toHaveBeenLastCalledWith('/billing');
  } finally { unmount(); device.passkey = false; loginLocation.search = ''; }
});
