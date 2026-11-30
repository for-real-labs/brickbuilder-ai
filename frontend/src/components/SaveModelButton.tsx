import React, { useEffect, useRef, useState } from 'react';
import { Heart } from 'lucide-react';
import { useLocation } from 'react-router-dom';
import posthog from 'posthog-js';
import { useAuth } from '../contexts/AuthContext';
import { apiFetch } from '../services/apiFetch';
import { NOVA_API_BASE_URL } from '../services/novaToBricksApi';
import LoginModal from './LoginModal';

export function SaveModelButton({ generationId }: { generationId: string }) {
  const { session } = useAuth();
  const location = useLocation();
  const account = session?.user.id;
  const token = session?.access_token;
  const signInIntent = `brickbuilder.save-model:${generationId}`;
  const currentAccount = useRef(account);
  currentAccount.current = account;
  const [loginOpen, setLoginOpen] = useState(false);
  const [requestedSignIn, setRequestedSignIn] = useState(false);
  const [savedBy, setSavedBy] = useState<string>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const saving = useRef(false);
  const saved = Boolean(account && savedBy === account);

  async function save(owner: string, accessToken: string) {
    if (saving.current || savedBy === owner) return;
    saving.current = true;
    setBusy(true);
    setError('');
    try {
      const response = await apiFetch(`${NOVA_API_BASE_URL}/generation/${encodeURIComponent(generationId)}/save`, {
        method: 'POST', headers: { Authorization: `Bearer ${accessToken}` },
      });
      if (!response.ok) throw new Error('Could not save this model. Please try again.');
      if (currentAccount.current === owner) setSavedBy(owner);
      posthog.capture('model_saved_to_profile', { generation_id: generationId });
    } catch {
      if (currentAccount.current === owner) setError('Could not save this model. Please try again.');
    } finally {
      saving.current = false;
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
    void save(account, token);
  }, [account, token, requestedSignIn, signInIntent]);

  const label = saved ? 'Saved to profile' : busy ? 'Saving…' : 'Save to profile';
  return <div className="absolute bottom-3 left-3 z-20">
    <button type="button" aria-label={label} aria-pressed={saved} title={label} disabled={busy || saved}
      className="flex min-h-11 min-w-11 items-center justify-center gap-2 rounded-full border border-slate-200 bg-white/95 px-3 text-sm font-semibold text-[#d73535] shadow-sm hover:bg-red-50 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 disabled:cursor-default"
      onClick={() => {
        posthog.capture('model_save_to_profile_clicked', { generation_id: generationId, signed_in: Boolean(account) });
        if (account && token) void save(account, token);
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
