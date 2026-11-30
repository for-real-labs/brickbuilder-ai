import React from 'react';
import { Download, Info, Package, RotateCcw, X } from 'lucide-react';
import QRCode from 'qrcode';
import posthog from 'posthog-js';
import { ThreeLDRViewer, type CameraState, type ExportCaptureApi } from '../ThreeLDRViewer';
import { useBilling } from '../../contexts/BillingContext';
import { NovaToBricksApiService } from '../../services/novaToBricksApi';
import { getInstructionKey, instructionsUrl as getInstructionsUrl } from '../../utils/instructionLinks';
import { renderPostcardFront } from '../../utils/postcardFront';
import { formatOrderPrice, INSTRUCTIONS_POSTCARD_CENTS } from '../../utils/orderCheckout';

export function getPostcardTheme(name: string) {
  if (/\b(space|galaxy|cosmic|star|rocket|planet|moon)\b/i.test(name)) return 'space';
  if (/\b(ocean|sea|beach|water|boat|ship|island|coral)\b/i.test(name)) return 'ocean';
  if (/\b(forest|garden|tree|flower|plant|mountain|cottage|nature)\b/i.test(name)) return 'nature';
  if (/\b(city|skyline|building|tower|street|house|castle)\b/i.test(name)) return 'architecture';
  return 'studio';
}

function InstructionsQrCode({ url }: { url: string }) {
  const { size, path } = React.useMemo(() => {
    const { modules } = QRCode.create(url, { errorCorrectionLevel: 'M' });
    const cells: string[] = [];
    for (let row = 0; row < modules.size; row++) {
      for (let col = 0; col < modules.size; col++) {
        if (modules.get(row, col)) cells.push(`M${col + 4},${row + 4}h1v1h-1z`);
      }
    }
    return { size: modules.size + 8, path: cells.join('') };
  }, [url]);
  return <svg role="img" aria-label="QR code linking to this model’s instructions" viewBox={`0 0 ${size} ${size}`} shapeRendering="crispEdges">
    <rect width={size} height={size} fill="#fff" />
    <path d={path} fill="#17202a" />
  </svg>;
}

export function InstructionsPostcard({ selected, onChange, disabled, modelName, modelImage, modelContent, generationId }: {
  selected: boolean; onChange: (selected: boolean) => void; disabled: boolean;
  modelName: string; modelImage: string | null; modelContent?: string | null; generationId: string;
}) {
  const { getFeatureAccess, requireFeature } = useBilling();
  const featureAccess = getFeatureAccess('instructions', generationId);
  const [open, setOpen] = React.useState(false);
  const [viewerVisible, setViewerVisible] = React.useState(false);
  const [failedImage, setFailedImage] = React.useState<string | null>(null);
  const [viewVersion, setViewVersion] = React.useState(0);
  const [adjusted, setAdjusted] = React.useState(false);
  const [capturedImage, setCapturedImage] = React.useState<string | null>(null);
  const [captureAvailable, setCaptureAvailable] = React.useState(false);
  const [downloading, setDownloading] = React.useState(false);
  const [downloadError, setDownloadError] = React.useState('');
  const camera = React.useRef<CameraState | undefined>(undefined);
  const captureApi = React.useRef<ExportCaptureApi | null>(null);
  const dialog = React.useRef<HTMLDialogElement>(null);
  const card = React.useRef<HTMLDivElement>(null);
  const infoButton = React.useRef<HTMLButtonElement>(null);
  const descriptionId = React.useId();
  const instructionsUrl = getInstructionsUrl(generationId);
  const instructionKey = getInstructionKey(generationId);
  const image = capturedImage || (modelImage && modelImage !== failedImage ? modelImage : null);
  const trackCamera = React.useCallback((view: CameraState) => { camera.current = view; }, []);
  const captureReady = React.useCallback((api: ExportCaptureApi | null) => {
    captureApi.current = api;
    setCaptureAvailable(Boolean(api));
  }, []);
  const viewInteractionEnded = React.useCallback(() => {
    setAdjusted(true);
    posthog.capture('order_instructions_postcard_model_adjusted', { generation_id: generationId });
  }, [generationId]);

  React.useEffect(() => {
    if (!open) return;
    dialog.current?.showModal();
    setViewerVisible(true);
    const previous = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => { document.body.style.overflow = previous; };
  }, [open]);

  const close = () => {
    const snapshot = captureApi.current?.captureCurrentViewPng();
    if (snapshot) setCapturedImage(snapshot);
    dialog.current?.close();
  };
  const resetView = () => {
    camera.current = undefined; setCapturedImage(null); setAdjusted(false);
    setViewVersion(value => value + 1);
    posthog.capture('order_instructions_postcard_model_reset', { generation_id: generationId });
  };

  const downloadFront = async () => {
    if (!instructionKey || !captureApi.current || !card.current || downloading) return;
    setDownloading(true);
    setDownloadError('');
    try {
      if (!await NovaToBricksApiService.instructionAccess(generationId, instructionKey)) {
        setDownloadError('Open the postcard preview link from your order email to download the artwork.');
        return;
      }
      if (!dialog.current?.open || !card.current) return;
      const modelPng = captureApi.current?.captureCurrentViewPng(1024);
      if (!modelPng) throw new Error('Model capture failed.');
      const style = getComputedStyle(card.current);
      const color = (name: string) => style.getPropertyValue(`--postcard-${name}`).trim();
      const front = await renderPostcardFront(modelPng, modelName, instructionsUrl, {
        paper: color('paper'), ink: color('ink'),
        art: [color('art-start'), color('art-middle'), color('art-end')],
      });
      const url = URL.createObjectURL(front);
      const link = document.createElement('a');
      const name = modelName.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 80);
      link.href = url;
      link.download = `${name || 'brickbuilder'}-postcard-front.png`;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      posthog.capture('order_instructions_postcard_front_downloaded', { generation_id: generationId });
    } catch {
      setDownloadError('Could not download the postcard front. Try again once the 3D model is visible.');
    } finally {
      setDownloading(false);
    }
  };

  return <div className={`checkout-postcard-option ${selected ? 'is-selected' : ''}`}>
    <label><input type="checkbox" name="shipInstructionsPostcard" checked={selected} disabled={disabled} onChange={event => {
      onChange(event.target.checked);
      posthog.capture('order_instructions_postcard_changed', { generation_id: generationId, selected: event.target.checked });
    }} /><span>Ship an instructions postcard <strong className="checkout-postcard-price">+ {formatOrderPrice(INSTRUCTIONS_POSTCARD_CENTS)}</strong></span></label>
    <button ref={infoButton} type="button" disabled={disabled} className="checkout-postcard-info" aria-label="About the instructions post card" aria-haspopup="dialog" aria-expanded={open} onClick={() => {
      setOpen(true);
      posthog.capture('order_instructions_postcard_preview_opened', { generation_id: generationId });
    }}><Info size={19} aria-hidden="true" /></button>
    <dialog ref={dialog} className="checkout-postcard-dialog" aria-label="Instructions post card preview" aria-describedby={descriptionId}
      onClick={event => { if (event.target === event.currentTarget) close(); }}
      onCancel={event => { event.preventDefault(); close(); }}
      onClose={() => {
        setOpen(false); setViewerVisible(false); infoButton.current?.focus();
        posthog.capture('order_instructions_postcard_preview_closed', { generation_id: generationId });
      }}>
      <div className="checkout-postcard-dialog-content">
        <button type="button" className="checkout-postcard-close" aria-label="Close postcard preview" onClick={close}><X size={20} aria-hidden="true" /></button>
        <p id={descriptionId} className="checkout-postcard-description">Select this option to ship a post card with a QR code link to the instructions.</p>
        {featureAccess !== 'allowed' && <p className="checkout-postcard-access">Instructions are included with your kit. After purchase, open the link in your confirmation email or scan your postcard.</p>}
        <figure className="checkout-postcard-example" aria-label="7 by 5 inch instructions postcard with bleed (7.12 by 5.12 inches)">
          <div ref={card} className={`checkout-postcard checkout-postcard-${getPostcardTheme(modelName)}`}>
            <div className="checkout-postcard-art">
              <div className={`checkout-postcard-model ${modelContent ? 'is-interactive' : ''}`}>
                {open && viewerVisible && modelContent ? <ThreeLDRViewer key={viewVersion} modelContent={modelContent} modelName={modelName} presentation="model" autoRotate={false} showModelControls={false} showBaseplate={false}
                  initialCameraState={camera.current} onCameraChange={trackCamera} onExportCaptureReady={captureReady} onViewInteractionEnd={viewInteractionEnded} />
                  : image ? <img src={image} alt={`${modelName} model on the example postcard`} onError={() => setFailedImage(image)} />
                  : <div className="checkout-postcard-placeholder"><Package size={38} aria-hidden="true" /><span>Model preview unavailable</span></div>}
              </div>
            </div>
            <div className="checkout-postcard-details">
              <h3 title={modelName}>{modelName}</h3>
              <a className="checkout-postcard-qr ph-no-capture" href={instructionsUrl} target="_blank" rel="noopener noreferrer" aria-label={`Open instructions for ${modelName}${featureAccess !== 'allowed' ? ' · Access required' : ''}`} onClick={event => {
                if (!requireFeature('instructions', 'postcard_preview', generationId)) { event.preventDefault(); return; }
                posthog.capture('order_instructions_postcard_link_clicked', { generation_id: generationId });
              }}><InstructionsQrCode url={instructionsUrl} /></a>
              <span className="checkout-postcard-scan">Scan to start building</span>
              <span className="checkout-postcard-site">brickbuilder.ai</span>
            </div>
          </div>
        </figure>
        {modelContent && <div className="checkout-postcard-view-controls"><span>Drag to rotate · scroll or pinch to zoom</span><button type="button" disabled={!adjusted} onClick={resetView}><RotateCcw size={14} aria-hidden="true" />Reset view</button></div>}
        {instructionKey && <div className="checkout-postcard-download">
          <button type="button" disabled={!captureAvailable || downloading} onClick={() => void downloadFront()}>
            <Download size={16} aria-hidden="true" />{downloading ? 'Preparing PNG…' : 'Download postcard front (PNG)'}
          </button>
          {downloadError && <p role="status">{downloadError}</p>}
        </div>}
        <button type="button" className="checkout-primary" onClick={close}>Got it</button>
      </div>
    </dialog>
  </div>;
}
