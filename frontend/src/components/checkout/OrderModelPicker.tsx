import React, { useEffect, useRef, useState } from 'react';
import { ChevronLeft, ChevronRight, Package, Plus, X } from 'lucide-react';
import posthog from 'posthog-js';
import { GetUserGenerationsApiService, type GenerationWithOrder } from '../../services/getUserGenerationsApi';
import { MAX_CART_KITS, type CartModel } from '../../utils/orderCart';

const PAGE_SIZE = 5;

export function OrderModelPicker({ models, token, disabled, onToggle }: {
  models: CartModel[];
  token: string;
  disabled: boolean;
  onToggle: (model: CartModel) => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState(false);
  const [page, setPage] = useState(0);
  const [attempt, setAttempt] = useState(0);
  const [result, setResult] = useState<{ rows: GenerationWithOrder[]; hasMore: boolean }>();
  const [error, setError] = useState(false);
  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    setError(false);
    setResult(undefined);
    void GetUserGenerationsApiService.getUserGenerations(token, PAGE_SIZE, page * PAGE_SIZE, false, controller.signal, false)
      .then(data => {
        if (!controller.signal.aborted) setResult({ rows: data.generations, hasMore: data.has_more });
      }).catch(() => {
        if (!controller.signal.aborted) setError(true);
      });
    return () => controller.abort();
  }, [open, page, token, attempt]);

  const changePage = (next: number) => {
    setPage(next);
    if (list.current) list.current.scrollTop = 0;
    posthog.capture('order_cart_picker_page_changed', { page: next + 1 });
  };
  return <>
    <button type="button" className="checkout-add-set" disabled={disabled} onClick={() => {
      setPage(0);
      setOpen(true);
      dialog.current?.showModal();
      posthog.capture('order_cart_picker_opened');
    }}><Plus size={17} aria-hidden="true" />Add another set</button>
    <dialog ref={dialog} className="checkout-model-picker" aria-labelledby="checkout-picker-title" onClose={() => {
      setOpen(false);
      posthog.capture('order_cart_picker_closed');
    }}>
      <div className="checkout-picker-header">
        <h2 id="checkout-picker-title">Choose your sets</h2>
        <button type="button" className="checkout-picker-close" aria-label="Close model picker" onClick={() => dialog.current?.close()}>
          <X size={20} aria-hidden="true" />
        </button>
      </div>
      <div className="checkout-picker-list" ref={list} aria-busy={!error && !result}>
        {error ? <p role="alert">We couldn’t load your generations. <button type="button" onClick={() => {
          setAttempt(value => value + 1);
          posthog.capture('order_cart_picker_retried');
        }}>Try again</button></p> : !result ? <p role="status">Loading your generations…</p> :
          result.rows.length === 0 ? <p>No generations on this page.</p> : result.rows.map(row => {
            const name = row.name || row.prompt || 'Your model';
            const image = row.preview_image_url || row.processed_image_url || row.external_image_url || row.original_image_url;
            const selected = models.some(model => model.generation_id === row.id);
            const orderable = row.status === 'completed' || row.is_unverified_draft;
            return <label key={row.id} className="checkout-picker-model">
              <span className="checkout-picker-thumbnail">{image ? <img src={image} alt="" loading="lazy" /> : <Package size={24} aria-hidden="true" />}</span>
              <span>{name}{!orderable && !selected && <small>Unavailable to order</small>}</span>
              <input type="checkbox" checked={selected}
                disabled={disabled || (!selected && (!orderable || models.length >= MAX_CART_KITS))}
                onChange={() => onToggle({ generation_id: row.id, quantity: 1, name, image })} />
            </label>;
          })}
      </div>
      <div className="checkout-picker-footer">
        <span aria-live="polite">{models.length >= MAX_CART_KITS ? `Up to ${MAX_CART_KITS} sets per order` : `${models.length} selected`}</span>
        <nav aria-label="Generation pages">
          <button type="button" aria-label="Previous page" disabled={page === 0} onClick={() => changePage(page - 1)}><ChevronLeft size={18} /></button>
          <span aria-live="polite">Page {page + 1}</span>
          <button type="button" aria-label="Next page" disabled={!result?.hasMore} onClick={() => changePage(page + 1)}><ChevronRight size={18} /></button>
        </nav>
        <button type="button" className="checkout-primary" onClick={() => dialog.current?.close()}>Done</button>
      </div>
    </dialog>
  </>;
}
