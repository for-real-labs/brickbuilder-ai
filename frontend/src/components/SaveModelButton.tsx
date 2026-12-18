import React, { useEffect, useRef, useState } from 'react';
import { Heart } from 'lucide-react';
import { useLocation } from 'react-router-dom';
import posthog from 'posthog-js';
import { useAuth } from '../contexts/AuthContext';
import { apiFetch } from '../services/apiFetch';
import { BUILDER_API_BASE_URL } from '../services/pipAgentApi';
import LoginModal from './LoginModal';

export function SaveModelButton({ generationId }: { generationId: string }) {
  const { session } = useAuth();
  const location = useLocation();
  const account = session?.user.id;
  const token = session?.access_token;
  const signInIntent = `brickbuilder.save-model:${generationId}`;
  const saveUrl = `${BUILDER_API_BASE_URL}/generation/${encodeURIComponent(generationId)}/save`;
  const target = JSON.stringify([account, generationId, location.key]);
  const currentTarget = useRef(target);
  currentTarget.current = target;
  const [loginOpen, setLoginOpen] = useState(false);
  const [requestedSignIn, setRequestedSignIn] = useState(false);
  const [status, setStatus] = useState<{ target: string; saved: boolean }>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const saving = useRef<string>();
  const statusRequest = useRef<AbortController>();
  const saved = Boolean(account && status?.target === target && status.saved);
  const checking = Boolean(account && token && status?.target !== target);

  useEffect(() => {
    if (!account || !token) return;
    async function checkStatus() {
      if (saving.current === target) return;
      statusRequest.current?.abort();
      const request = new AbortController();
      statusRequest.current = request;
      let hasCopy: boolean | undefined;
      try {
        const response = await apiFetch(saveUrl, {
          method: 'GET', cache: 'no-store', signal: request.signal,
          headers: { Authorization: `Bearer ${token}` },
        });
        if (!response.ok) throw new Error('Could not check model save status.');
        hasCopy = (await response.json()).saved === true;
      } catch {
        // A failed lookup can be retried by focusing the page or saving the model.
      }
      if (!request.signal.aborted && currentTarget.current === target) {
        setStatus(previous => hasCopy === undefined && previous?.target === target
          ? previous : { target, saved: hasCopy ?? false });
      }
    }
    void checkStatus();
    window.addEventListener('focus', checkStatus);
    return () => {
      statusRequest.current?.abort();
      window.removeEventListener('focus', checkStatus);
    };
  }, [account, token, saveUrl, target]);

  async function save(accessToken: string) {
    if (saving.current) return;
    saving.current = target;
    statusRequest.current?.abort();
    setBusy(true);
    setError('');
    try {
      const response = await apiFetch(saveUrl, {
        method: 'POST', headers: { Authorization: `Bearer ${accessToken}` },
      });
      if (!response.ok) throw new Error('Could not save this model. Please try again.');
      if (currentTarget.current === target) setStatus({ target, saved: true });
      posthog.capture('model_saved_to_profile', { generation_id: generationId });
    } catch {
      if (currentTarget.current === target) {
        setStatus(previous => previous?.target === target ? previous : { target, saved: false });
        setError('Could not save this model. Please try again.');
      }
    } finally {
      saving.current = undefined;
      setBusy(false);
    }
  }

  useEffect(() => {
    if (!account || !token) return;
    let afterRedirect = false;
    try {
      afterRedirect = sessionStorage.getItem(signInIntent) === '1';
      if (afterRedirect) sessionStorage.removeItem(signInIntent);
    } catch { /* Same-page sign-in still works without browser storage. */ }
    if (!requestedSignIn && !afterRedirect) return;
    setRequestedSignIn(false);
    setLoginOpen(false);
    void save(token);
  }, [account, token, requestedSignIn, signInIntent]);

  const label = saved ? 'Saved to profile' : busy ? 'Saving…' : 'Save to profile';
  return <div className="absolute bottom-3 left-3 z-20">
    <button type="button" aria-label={label} aria-pressed={saved} title={label} disabled={busy || saved || checking}
      className="flex min-h-11 min-w-11 items-center justify-center gap-2 rounded-full border border-slate-200 bg-white/95 px-3 text-sm font-semibold text-[#d73535] shadow-sm hover:bg-red-50 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 disabled:cursor-default"
      onClick={() => {
        posthog.capture('model_save_to_profile_clicked', { generation_id: generationId, signed_in: Boolean(account) });
        if (account && token) void save(token);
        else {
          setRequestedSignIn(true);
          setLoginOpen(true);
        }
      }}>
      <Heart size={17} fill={saved ? 'currentColor' : 'none'} aria-hidden="true" />
      <span className="hidden md:inline">{label}</span>
    </button>
    {error && <p role="alert" className="mt-1 max-w-60 rounded-lg bg-white px-2 py-1 text-xs text-red-700">{error}</p>}
    {loginOpen && <LoginModal open redirectTo={location.pathname + location.search}
      onClose={() => { setLoginOpen(false); setRequestedSignIn(false); }}
      onBeforeOAuthRedirect={() => {
        try { sessionStorage.setItem(signInIntent, '1'); } catch { /* Storage is optional. */ }
      }}
      onSuccess={() => setLoginOpen(false)} />}
  </div>;
}
