import React, { useEffect, useState } from 'react';
import { Package } from 'lucide-react';
import { Link } from 'react-router-dom';
import posthog from 'posthog-js';
import { ThreeLDRViewer } from '../ThreeLDRViewer';
import { GenerationTitle } from '../GenerationTitle';
import { GetGenerationApiService } from '../../services/getGenerationApi';
import { LdrToMpdApiService } from '../../services/ldrToMpdApi';
import { supabase } from '../../lib/supabase';
import { getGeneratedModelPath } from '../../utils/generationRoutes';
import type { CartModel } from '../../utils/orderCart';

export function useOrderModel(generationId?: string, accessToken?: string) {
  const [preview, setPreview] = useState<{ id: string; name?: string; image?: string; draft?: boolean; mpd?: string; loading?: boolean }>();
  useEffect(() => {
    if (!generationId) return;
    const controller = new AbortController();
    setPreview({ id: generationId, loading: true });
    void (async () => {
      let model: typeof preview = { id: generationId };
      try {
        const data = await GetGenerationApiService.getGeneration(generationId, controller.signal);
        model = {
          id: generationId,
          name: data.name || data.prompt || undefined,
          image: data.preview_image_url || undefined,
          draft: data.is_unverified_draft,
        };
        if (data.mpd_url && !data.is_unverified_draft) {
          try {
            const response = await fetch(data.mpd_url, { signal: controller.signal });
            if (response.ok) model.mpd = await response.text();
          } catch { /* Use the saved LDR when the MPD is unavailable. */ }
        }
        if (!model.mpd && data.ldr_content && !controller.signal.aborted) {
          const token = accessToken || (await supabase.auth.getSession()).data.session?.access_token;
          if (controller.signal.aborted) return;
          const converted = await LdrToMpdApiService.convertLdrToMpd(
            data.ldr_content, model.name || 'Your model', token, controller.signal,
          );
          model.mpd = converted.mpd_content;
        }
      } catch { /* Keep the image or placeholder when the 3D preview fails. */ }
      if (!controller.signal.aborted) setPreview(model);
    })();
    return () => controller.abort();
  }, [generationId, accessToken]);
  return preview?.id === generationId ? preview : undefined;
}

type DisplayProps = {
  model: CartModel;
  preview?: ReturnType<typeof useOrderModel>;
  disabled: boolean;
  primary?: boolean;
  partsCount?: number;
  accessToken?: string;
  canRename?: boolean;
  renamedTitle?: string;
  onRename: (name: string) => void;
  onQuantity: (quantity: number) => void;
  onRemove?: () => void;
  onPreviewCaptured?: (image: string) => void;
};

export function OrderCartModel({ model, preview, disabled, primary, partsCount, accessToken, canRename,
  renamedTitle, onRename, onQuantity, onRemove, onPreviewCaptured }: DisplayProps) {
  const name = model.orderNameOverride || renamedTitle || preview?.name || model.name || 'Your Model';
  const image = preview?.image || model.image;
  const id = model.generation_id;
  return <section className="checkout-cart-model" aria-label={name}>
    <div className="checkout-cart-title">
      <GenerationTitle variant="order" generationId={id} name={name} inputId={primary ? undefined : `order-model-name-${id}`}
        canEdit={canRename && !disabled} saveLocally={!canRename && !disabled}
        accessToken={accessToken} onSaved={onRename} />
      <Link to={getGeneratedModelPath(id, true)} className="checkout-go-to-model"
        aria-label={`Go to model: ${name}`} onClick={() => posthog.capture('order_cart_model_clicked', { generation_id: id })}>Go to model</Link>
    </div>
    <div className="checkout-preview">
      {preview?.loading ? <div role="status" className="checkout-preview-message"><span className="checkout-spinner" />Loading your model…</div>
        : preview?.mpd ? <ThreeLDRViewer modelContent={preview.mpd} modelName={name} showModelControls={false} onPreviewCaptured={onPreviewCaptured} />
        : image ? <img src={image} alt={name} />
        : <div className="checkout-preview-message"><Package size={40} /><span>Model preview unavailable</span></div>}
    </div>
    {preview?.draft && <p className="mt-2 text-sm leading-relaxed text-amber-900">Unverified build. You’re ordering the parts as-is.</p>}
    <div className="checkout-summary-model">
      {partsCount ? <p>{partsCount.toLocaleString()} pieces</p> : <span />}
      {onRemove && <button type="button" className="checkout-cart-remove" aria-label={`Remove ${name}`} disabled={disabled} onClick={onRemove}>Remove</button>}
      <label className="checkout-quantity">Qty
        <select aria-label={primary ? 'Model quantity' : `Quantity for ${name}`} value={model.quantity} disabled={disabled}
          onChange={event => onQuantity(Number(event.target.value))}>
          {Array.from({ length: 99 }, (_, index) => <option key={index + 1} value={index + 1}>{index + 1}</option>)}
        </select>
      </label>
    </div>
  </section>;
}

export function AdditionalOrderCartModel(props: DisplayProps) {
  const preview = useOrderModel(props.model.generation_id, props.accessToken);
  return <OrderCartModel {...props} preview={preview} />;
}
