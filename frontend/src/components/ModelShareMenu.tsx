import { useAuth } from '../contexts/AuthContext';
import React, { useEffect, useId, useRef, useState } from 'react';
import { Check, ChevronDown, Coins, Facebook, Instagram, Link, Share2 } from 'lucide-react';
import posthog from 'posthog-js';
import { copyShareLink, selectShareLink } from '../utils/copyShareLink';
import { getGeneratedModelPath, MODEL_SHARE_CARD_VERSION } from '../utils/generationRoutes';

interface Props { generationId: string; modelName: string; placement?: 'above' | 'below' }

export function ModelShareMenu({ generationId, modelName, placement = 'below' }: Props) {
  const { user } = useAuth();
  const [open, setOpen] = useState(false);
  const [message, setMessage] = useState('');
  const [copied, setCopied] = useState(false);
  const menuId = useId();
  const container = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const signedIn = Boolean(user && !user.is_anonymous);
  const shareUrl = new URL(getGeneratedModelPath(generationId), window.location.origin);
  shareUrl.searchParams.set('card', MODEL_SHARE_CARD_VERSION);
  if (signedIn && user) shareUrl.searchParams.set('ref', user.id);
  const url = shareUrl.href;
  const text = `Check out ${modelName} on BrickBuilder!`;
  const rowClass = 'flex min-h-11 w-full items-center gap-3 rounded-lg px-3 py-2 text-left text-sm text-slate-700 hover:bg-slate-100 focus-visible:outline focus-visible:outline-2 focus-visible:outline-red-500';
  const track = (destination: string) => posthog.capture('generated_model_share_clicked', { generation_id: generationId, destination });

  useEffect(() => {
    setOpen(false); setMessage(''); setCopied(false);
  }, [generationId, user?.id, signedIn]);
  useEffect(() => {
    if (!open) return;
    container.current?.querySelector<HTMLButtonElement>('[data-share-action]')?.focus();
    const dismiss = (event: PointerEvent) => {
      if (!container.current?.contains(event.target as Node)) setOpen(false);
    };
    const dismissOnFocus = (event: FocusEvent) => {
      const menu = container.current;
      const target = event.target;
      // WebKit can focus the surrounding model dialog before dispatching a tap
      // on a share action. Outside taps are already handled by pointerdown.
      if (menu && target instanceof Node && !menu.contains(target) && !target.contains(menu)) {
        setOpen(false);
      }
    };
    document.addEventListener('pointerdown', dismiss);
    document.addEventListener('focusin', dismissOnFocus);
    return () => {
      document.removeEventListener('pointerdown', dismiss);
      document.removeEventListener('focusin', dismissOnFocus);
    };
  }, [open]);

  const copy = async (destination: 'url' | 'instagram') => {
    track(destination);
    try {
      await copyShareLink(url, input.current);
      setCopied(destination === 'url');
      setMessage(destination === 'instagram' ? 'Link copied. Paste it into an Instagram message or story link sticker.' : 'Link copied!');
    } catch {
      setCopied(false);
      if (input.current) {
        selectShareLink(input.current);
        input.current.scrollIntoView?.({ block: 'nearest' });
      }
      setMessage('Select and copy the link below, then paste it where you want to share.');
    }
  };

  return <div ref={container} className="relative shrink-0" onKeyDown={event => {
    if (event.key === 'Escape') {
      event.stopPropagation();
      setOpen(false);
      trigger.current?.focus();
    }
  }}>
    <button ref={trigger} type="button" aria-expanded={open} aria-controls={menuId} aria-haspopup="dialog"
      className="relative inline-flex min-h-11 items-center gap-2 rounded-full border border-slate-200 bg-white px-4 text-sm font-semibold text-slate-700 shadow-sm transition-colors hover:bg-slate-50 focus-visible:outline focus-visible:outline-2 focus-visible:outline-red-500"
      onClick={() => {
        if (!open) { setMessage(''); setCopied(false); posthog.capture('generated_model_share_opened', { generation_id: generationId }); }
        setOpen(!open);
      }}>
      <Share2 size={16} aria-hidden="true" /> Share <ChevronDown size={14} aria-hidden="true" />
      <span aria-label="Earn 300 credits by sharing" className="absolute -right-1 -top-2.5 inline-flex items-center gap-1 rounded-full border border-amber-200 bg-amber-50 px-2 py-0.5 text-[10px] font-bold leading-4 text-amber-800 shadow-sm ring-2 ring-white"
        onClick={() => posthog.capture('generated_model_referral_badge_clicked', { authenticated: Boolean(user && !user.is_anonymous) })}>
        + 300 <Coins size={12} aria-hidden="true" />
      </span>
    </button>
    {open && <div id={menuId} role="dialog" aria-label="Share model" className={`model-share-popup absolute right-0 z-40 w-72 max-w-[calc(100vw-2rem)] rounded-2xl border border-slate-200 bg-white p-2 shadow-xl ${placement === 'above' ? 'bottom-full mb-4' : 'top-full mt-2'}`}>
      <p className="mb-1 rounded-xl border border-amber-200 bg-amber-50 p-3 text-xs leading-relaxed text-slate-700">
        Earn <strong>300 credits</strong> (20 LEGO® generations) when someone creates an account through your shared link. Sign in before sharing to earn credits.
      </p>
      <button type="button" data-share-action className={rowClass} onClick={() => void copy('url')}>
        {copied ? <Check size={18} aria-hidden="true" /> : <Link size={18} aria-hidden="true" />} {copied ? 'Link copied' : 'Copy link'}
      </button>
      <a className={rowClass} href={`https://www.facebook.com/sharer/sharer.php?${new URLSearchParams({ u: url })}`} target="_blank" rel="noopener noreferrer" onClick={() => track('facebook')}>
        <Facebook size={18} aria-hidden="true" /> Facebook
      </a>
      <button type="button" className={rowClass} onClick={() => void copy('instagram')}><Instagram size={18} aria-hidden="true" /> Instagram <span className="ml-auto text-xs text-slate-400">Copy link</span></button>
      <a className={rowClass} href={`https://twitter.com/intent/tweet?${new URLSearchParams({ url, text })}`} target="_blank" rel="noopener noreferrer" onClick={() => track('twitter')}>
        <span aria-hidden="true" className="w-[18px] text-center font-bold">𝕏</span> X (Twitter)
      </a>
      <div className="mt-1 border-t border-slate-100 px-2 pt-3 pb-1">
        <label htmlFor={`${menuId}-url`} className="mb-1 block text-xs font-medium text-slate-500">Model link</label>
        <input ref={input} id={`${menuId}-url`} readOnly value={url} onFocus={event => event.currentTarget.select()} onClick={() => track('select_link')} className="w-full min-w-0 rounded-lg border border-slate-200 bg-slate-50 px-2 py-2 text-base text-slate-600 sm:text-xs" />
        {message && <p role="status" className="mt-2 text-xs leading-relaxed text-slate-600">{message}</p>}
      </div>
    </div>}
  </div>;
}
