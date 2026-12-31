import { BrickBuilderWordmark } from '../components/BrickBuilderWordmark';
import { MfaSettings } from '../components/MfaSettings';
import { PasskeySettings } from '../components/PasskeySettings';
import { PasswordSettings } from '../components/PasswordSettings';
import { ManagePlanLink } from '../components/ManagePlanLink';
import { DeleteAccount } from '../components/DeleteAccount';
import { AiBillingSettings } from '../components/AiBillingSettings';
import { LocalPipKeySettings } from '../components/LocalPipKeySettings';
import { isLocalDevelopment } from '../services/localProvidersApi';
import { useBilling } from '../contexts/BillingContext';
import { PaidFeatureLock } from '../components/PaidFeatureDialog';
import { GenerationDuration } from '../components/GenerationDuration';
import { ModelVersionConfirmation, type ModelVersionAction } from '../components/ModelVersionConfirmation';
import { DashboardOrderDetails, formatOrderAmount } from "../components/DashboardOrderDetails";
import { OrderStatusBadge } from '../components/OrderStatusBadge';
import { GenerationElapsedTime } from '../components/GenerationElapsedTime';
import { ProfileMenu } from "../components/ProfileMenu";

import React, { useState, useEffect } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import {
  Package, Box, User as UserIcon, ChevronRight,
  Clock, Calendar, Coins, ExternalLink,
  Sparkles, TrendingUp, LogOut, Eye, Menu, X, ChevronDown, ChevronUp, History,
  Settings as SettingsIcon, Loader2, Pencil, RotateCcw, Trash2, Users
} from "lucide-react";
import { useAuth } from "../contexts/AuthContext";
import { downloadExport } from "../utils/modelExport";
import { downloadOriginalModel, GetUserGenerationsApiService, GenerationWithOrder, OrderInfo } from "../services/getUserGenerationsApi";
import { GetGenerationsByImageApiService, GenerationIteration } from "../services/getGenerationsByImageApi";
import { SEO } from "../components/SEO";
import { SiteFooter } from "../components/SiteFooter";
import { startPolling } from '../utils/polling';
import { isGenerationActive } from "../hooks/useGenerationActivity";
import { getGeneratedModelPath } from "../utils/generationRoutes";
import posthog from "posthog-js";

import { usePhotoScannerAccess } from "../hooks/usePhotoScannerAccess";
import { DashboardPartsLists } from "../components/PartsListEditor";

type TabKey = "dashboard" | "generations" | "orders" | "parts-lists" | "settings";

// Mirrors the backend /updateUsername validation: 3-30 chars,
// letters, numbers, underscores, hyphens, or periods.
const USERNAME_PATTERN = /^[A-Za-z0-9_.-]{3,30}$/;

/* ----------------------------- Sidebar ----------------------------- */
const Sidebar: React.FC<{active:TabKey; onChange:(t:TabKey)=>void; onLogout:()=>void; isOpen:boolean; onClose:()=>void; showLogout:boolean}> = ({active, onChange, onLogout, isOpen, onClose, showLogout}) => {
  const tabs: { key: TabKey; label: string; icon: any }[] = [
    { key: "dashboard", label: "Overview", icon: TrendingUp },
    { key: "generations", label: "My Generations", icon: Sparkles },
    { key: "orders",    label: "My Orders",      icon: Package },
    { key: "parts-lists", label: "Your parts lists", icon: Box },
    { key: "settings",  label: "Settings",       icon: SettingsIcon },
  ];

  const { session } = useAuth();
  const handleTabChange = (t: TabKey) => {
    onChange(t);
    onClose(); // Close sidebar on mobile after selection
  };

  return (
    <>
      {/* Mobile overlay */}
      {isOpen && (
        <div 
          className="fixed inset-0 bg-black/50 z-40 lg:hidden"
          onClick={onClose}
        />
      )}
      
      <aside className={`fixed lg:sticky top-0 h-screen w-72 border-r border-slate-200 bg-white flex flex-col z-50 transition-transform duration-300 lg:translate-x-0 ${
        isOpen ? 'translate-x-0' : '-translate-x-full'
      }`}>
      {/* Logo */}
      <div className="px-6 py-5 border-b border-slate-200 flex items-center justify-between">
        <Link to="/" className="text-2xl font-extrabold tracking-tight block">
          <BrickBuilderWordmark />
        </Link>
        <button
          onClick={onClose}
          className="lg:hidden p-2 hover:bg-slate-100 rounded-lg"
          aria-label="Close menu"
        >
          <X className="w-5 h-5" />
        </button>
      </div>

      {/* Nav (scrolls), reserve space for fixed bottom */}
      <nav className={`p-4 space-y-3 flex-1 overflow-y-auto ${showLogout ? 'pb-40' : 'pb-4'}`}>
        {tabs.map((t) => {
          const Icon = t.icon;
          const isActive = active === t.key;

          return (
            <button
              key={t.key}
              onClick={() => handleTabChange(t.key)}
              className={`w-full flex items-center gap-3 px-5 py-3 mb-2.5 rounded-xl border-2 text-sm font-medium cursor-pointer transition-all duration-200 ${
                isActive 
                  ? "border-[#f44336] bg-red-50 text-[#f44336] hover:bg-red-100" 
                  : "border-transparent bg-transparent text-slate-700 hover:bg-slate-50 hover:border-[#f44336]"
              }`}
            >
              <Icon style={{ width: "18px", height: "18px" }} />
              <span style={{ flex: 1, textAlign: "left" }}>{t.label}</span>
              {isActive && (
                <ChevronRight
                  style={{ width: "18px", height: "18px", marginLeft: "auto" }}
                />
              )}
            </button>
          );
        })}
        {session?.user?.email?.toLowerCase() === "jakejohnson3700@gmail.com" && (
          <Link className="block px-4 py-3 font-semibold text-slate-700 hover:bg-slate-100 rounded-xl"
            onClick={() => posthog.capture("dashboard_assembly_reviews_clicked")} to="/admin/assembly-reviews">
            Assembly reviews
          </Link>
        )}
        <ManagePlanLink source="dashboard_sidebar" onClick={onClose} />
      </nav>

      {/* Logout — pinned bottom of sidebar (only when Supabase is configured) */}
      {showLogout && (
        <div className="absolute left-0 bottom-0 w-full p-4 border-t border-slate-200 bg-white">
          <button 
            onClick={onLogout}
            className="w-full inline-flex items-center justify-center gap-2 px-4 py-2 rounded-xl border border-slate-300 text-slate-700 hover:bg-slate-50 transition-colors cursor-pointer"
          >
            <LogOut className="w-4 h-4" /> Log out
          </button>
        </div>
      )}
    </aside>
    </>
  );
};

/* ----------------------------- Bits ----------------------------- */
const StatsCard: React.FC<{icon:any; label:string; value:string|number; onClick?:()=>void}> = ({icon:Icon, label, value, onClick}) => (
  <div 
    onClick={onClick}
    className="rounded-2xl border border-slate-200 p-4 sm:p-6 bg-white flex items-center gap-3 sm:gap-4 transition-colors hover:bg-slate-50 cursor-pointer"
  >
    <div
      className="inline-flex items-center justify-center rounded-full flex-shrink-0"
      style={{
        width: 48,
        height: 48,
        backgroundColor: "#f44336",
        borderRadius: "9999px",
      }}
    >
      <Icon style={{ width: 20, height: 20, color: "#ffffff" }} />
    </div>
    <div className="min-w-0">
      <div className="text-xs sm:text-sm text-slate-500 truncate">{label}</div>
      <div className="font-semibold text-xl sm:text-2xl text-slate-900">{value}</div>
    </div>
  </div>
);

const versionActionClass = 'inline-flex min-h-11 items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-2.5 text-xs text-slate-700 hover:bg-slate-50 disabled:opacity-50';

export const GenerationCard: React.FC<{
  g: GenerationWithOrder;
  onView: (generationId: string, exact: boolean) => void;
  authToken?: string;
  onModelsChanged?: () => void;
}> = ({ g, onView, authToken, onModelsChanged }) => {
  const navigate = useNavigate();
  const [showEdits, setShowEdits] = useState(false);
  const [edits, setEdits] = useState<GenerationIteration[]>([]);
  const [loadingEdits, setLoadingEdits] = useState(false);
  const [editsError, setEditsError] = useState<string | null>(null);
  const [versionAction, setVersionAction] = useState<ModelVersionAction | null>(null);

  const [downloading, setDownloading] = useState(false);
  const [downloadError, setDownloadError] = useState("");
  const modelName = g.name?.trim() || g.uploaded_filename || "Untitled Model";

  const downloadOriginal = async () => {
    if (!g.uploaded_filename || downloading) return;
    setDownloading(true);
    setDownloadError("");
    posthog.capture("dashboard_original_model_download_clicked", { generation_id: g.id });
    try {
      downloadExport(await downloadOriginalModel(g.id), g.uploaded_filename);
    } catch {
      setDownloadError("Could not download your file. Please try again.");
    } finally {
      setDownloading(false);
    }
  };
  
  const isProcessing = isGenerationActive(g.status);
  const completedGenerationId = isProcessing ? g.previous_completed_generation_id : null;
  const canView = (!isProcessing && (g.status !== 'failed' || g.is_unverified_draft)) || Boolean(completedGenerationId);
  const previewImage = completedGenerationId ? g.previous_completed_preview_image_url : g.preview_image_url;
  const handleView = () => {
    const viewedGenerationId = completedGenerationId || g.id;
    posthog.capture('dashboard_generation_viewed', {
      generation_id: g.id, viewed_generation_id: viewedGenerationId, status: g.status,
    });
    onView(viewedGenerationId, Boolean(completedGenerationId));
  };

  // Source image (the user-provided/original image), matches community page logic
  const sourceImage = g.external_image_url || g.image_url || g.thumbnail_url || g.processed_image_url || g.original_image_url;
  // Main image is the rendered preview when available, falling back to the source
  const mainImage = previewImage || sourceImage;
  const showOverlay = Boolean(previewImage && sourceImage);
  
  const handleViewEdits = async () => {
    setShowEdits(!showEdits);
    if (!showEdits && g.id) {
      setLoadingEdits(true);
      setEditsError(null);
      
      try {
        const response = await GetGenerationsByImageApiService.getGenerationsByImage(
          authToken,
          g.id
        );
        // Sort by saved version rather than image or timestamp
        const sortedEdits = [...response.generations].sort((a, b) => b.version - a.version);
        setEdits(sortedEdits);
      } catch (error) {
        console.error('Error fetching edits:', error);
        setEditsError('Failed to load edit history');
      } finally {
        setLoadingEdits(false);
      }
    }
  };

  const latestUsable = edits.find(edit => !edit.is_fork_source && (edit.status === 'completed' || edit.is_unverified_draft));

  return (
    <div className="rounded-xl border border-slate-200 bg-white shadow-sm hover:shadow transition-shadow">
      <div className="p-3 sm:p-4 flex gap-3 sm:gap-4">
        <button
          type="button"
          onClick={handleView}
          disabled={!canView}
          aria-label="View model preview"
          className={`relative w-20 h-20 sm:w-24 sm:h-24 rounded-lg overflow-hidden bg-slate-100 border flex-shrink-0 ${canView ? 'cursor-pointer' : 'cursor-default'}`}
        >
          {mainImage ? (
            <img
              src={mainImage}
              alt={modelName}
              className="absolute inset-0 w-full h-full object-contain"
              draggable={false}
            />
          ) : (
            <div className="absolute inset-0 flex items-center justify-center">
              <Sparkles className="w-5 h-5 sm:w-6 sm:h-6 text-slate-300" />
            </div>
          )}
          {showOverlay && (
            <div className="absolute top-1 right-1 w-1/3 aspect-square rounded-md overflow-hidden border-2 border-white shadow-md bg-slate-100">
              <img
                src={sourceImage as string}
                alt=""
                className="w-full h-full object-cover"
                draggable={false}
                onError={(e) => {
                  (e.currentTarget.parentElement as HTMLElement).style.display = "none";
                }}
              />
            </div>
          )}
        </button>

        <div className="flex-1 min-w-0">
          <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-2">
            <div className="flex-1 min-w-0">
              <h3 className="font-semibold text-sm sm:text-base text-slate-900 leading-tight break-words line-clamp-2">{modelName}</h3>
              <div className="flex flex-wrap items-center gap-2 sm:gap-3 text-[11px] sm:text-xs text-slate-600 mt-1">
                <span className="flex items-center gap-1">
                  <Calendar className="w-3 h-3 sm:w-3.5 sm:h-3.5"/>
                  {new Date(g.created_at).toLocaleDateString("en-US", {month: "short", day: "numeric", year: "numeric"})}
                </span>
                <span className="flex items-center gap-1">
                  <Clock className="w-3 h-3 sm:w-3.5 sm:h-3.5"/>
                  {new Date(g.created_at).toLocaleTimeString("en-US", {hour: "numeric", minute: "2-digit"})}
                </span>
              </div>
            </div>
            <div className="text-right flex-shrink-0">
              <div className="text-[10px] sm:text-[11px] text-slate-500">ID</div>
              <div className="font-mono text-[11px] sm:text-xs text-slate-600">{g.id.slice(0, 8)}...</div>
            </div>
          </div>
          {isProcessing ? <GenerationElapsedTime startedAt={g.created_at} /> : g.status === 'completed' && <GenerationDuration seconds={g.generation_duration_seconds} />}

          <div className="mt-2 sm:mt-3 flex gap-2 flex-wrap">
            {isProcessing ? (
              <span
                role="status"
                className="inline-flex items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 h-9 text-xs text-slate-500"
              >
                <div className="w-4 h-4 border-2 border-slate-300 border-t-slate-500 rounded-full animate-spin" />
                Processing...
              </span>
            ) : g.status === 'failed' || (g.status === 'cancelled' && g.validation_source_id) ? (
              <div className="inline-flex flex-wrap items-center gap-2 rounded-lg border border-red-200 bg-red-50 px-3 py-1 text-xs text-red-600">
                <span>{(g.validation_source_id || g.uploaded_filename) && g.error_message ? g.error_message : g.is_unverified_draft ? 'Generation failed · Unverified draft' : 'Generation failed'}</span>
              </div>
            ) : null}
            {g.uploaded_filename && (
              <button type="button" onClick={downloadOriginal} disabled={downloading}
                className="inline-flex h-9 items-center rounded-lg border border-slate-300 bg-white px-3 text-xs hover:bg-slate-50">
                {downloading ? 'Downloading…' : 'Download original'}
              </button>
            )}
            {downloadError && <span role="alert" className="text-xs text-red-600">{downloadError}</span>}
            {canView && (
              <button type="button" onClick={handleView}
                className="inline-flex h-9 items-center gap-2 rounded-lg border border-slate-300 bg-white px-3 text-xs hover:bg-slate-50">
                <Eye className="h-4 w-4" /> View Model
              </button>
            )}
            {(canView || onModelsChanged) && (
              <button type="button" onClick={handleViewEdits} disabled={!g.id || loadingEdits || Boolean(versionAction)}
                aria-expanded={showEdits} title={!g.id ? 'No edit history available' : 'View edit history'}
                className="inline-flex h-9 items-center gap-2 rounded-lg border border-slate-300 bg-white px-3 text-xs hover:bg-slate-50 disabled:opacity-50">
                <History className="h-4 w-4" /> View Edits
                {g.id && (showEdits ? <ChevronUp className="h-3 w-3" /> : <ChevronDown className="h-3 w-3" />)}
              </button>
            )}
            {onModelsChanged && g.id && !isProcessing && (
              <button type="button" aria-haspopup="dialog" disabled={Boolean(versionAction)}
                className="inline-flex h-9 items-center gap-2 rounded-lg border border-slate-300 bg-white px-3 text-xs text-slate-700 hover:bg-red-50 hover:text-red-700 disabled:opacity-50"
                onClick={() => setVersionAction({ id: g.id, kind: 'delete-model' })}>
                <Trash2 className="h-4 w-4" aria-hidden="true" /> Delete model
              </button>
            )}
          </div>
        </div>
      </div>
      
      {/* Expandable edits section */}
      {showEdits && (
        <div className="border-t border-slate-200 bg-slate-50 p-3 sm:p-4">
          <h4 className="text-sm font-semibold text-slate-900 mb-3">Edit History ({edits.length})</h4>
          
          {loadingEdits ? (
            <div className="flex items-center justify-center py-4 text-xs text-slate-500">
              <div className="w-4 h-4 border-2 border-slate-300 border-t-slate-600 rounded-full animate-spin mr-2" />
              Loading edit history...
            </div>
          ) : editsError ? (
            <div className="text-xs text-red-600 py-2">{editsError}</div>
          ) : edits.length === 0 ? (
            <div className="text-xs text-slate-500 py-2">No edit history available for this model.</div>
          ) : (
            <div className="space-y-2 max-h-96 overflow-y-auto">
              {edits.map((edit) => {
                const isCurrentGeneration = edit.id === g.id;
                return (
                  <div 
                    key={edit.id} 
                    className={`rounded-lg border p-3 bg-white ${
                      isCurrentGeneration ? 'border-[#f44336] bg-red-50' : 'border-slate-200'
                    }`}
                  >
                    <div className="flex flex-col gap-3 sm:flex-row sm:flex-wrap sm:items-start sm:justify-between">
                      <div className="flex-1 min-w-0">
                        <div className="flex items-center gap-2 mb-1">
                          <span className="text-[10px] font-medium text-slate-500">
                            {edit.is_fork_source ? 'Original model' : `VERSION ${edit.version}`}
                          </span>
                          {isCurrentGeneration && (
                            <span className="text-[10px] font-medium text-[#f44336] bg-red-100 px-2 py-0.5 rounded">
                              CURRENT
                            </span>
                          )}
                        </div>
                        <p className="mb-1.5 break-words text-xs font-medium text-slate-900">
                          {edit.name?.trim() || modelName}
                        </p>
                        {edit.status === 'completed' && <GenerationDuration seconds={edit.generation_duration_seconds} />}
                        <div className="flex items-center gap-2 text-[10px] text-slate-500">
                          <span className="flex items-center gap-1">
                            <Calendar className="w-3 h-3"/>
                            {new Date(edit.created_at).toLocaleDateString("en-US", {month: "short", day: "numeric"})}
                          </span>
                          <span className="flex items-center gap-1">
                            <Clock className="w-3 h-3"/>
                            {new Date(edit.created_at).toLocaleTimeString("en-US", {hour: "numeric", minute: "2-digit"})}
                          </span>
                        </div>
                      </div>
                      <div className="flex flex-wrap items-center gap-2">
                        {(edit.status === 'completed' || edit.is_unverified_draft) && (
                          <button type="button" onClick={() => navigate(getGeneratedModelPath(edit.id, true), edit.is_fork_source ? { state: { forkHistoryId: g.id } } : undefined)}
                            className={versionActionClass}>
                            <Eye className="h-3.5 w-3.5" /> View Model
                          </button>
                        )}
                        {edit.status !== 'completed' && <span className={`shrink-0 rounded px-2 py-1 text-[10px] font-medium ${
                            edit.status === 'failed' ? 'bg-red-100 text-red-700' : 'bg-yellow-100 text-yellow-700'
                          }`}>
                            {edit.status}
                          </span>}
                        {onModelsChanged && !edit.is_fork_source && edit.status === 'completed' && latestUsable && edit.version < latestUsable.version && (
                          <button type="button" className={versionActionClass} disabled={Boolean(versionAction) || isProcessing}
                            aria-haspopup="dialog" onClick={() => setVersionAction({ id: edit.id, kind: 'restore', version: edit.version })}>
                            <RotateCcw size={14} aria-hidden="true" /> Restore this version
                          </button>
                        )}
                        {onModelsChanged && !edit.is_fork_source && ['completed', 'failed', 'cancelled'].includes(edit.status) && (
                          <button type="button" aria-haspopup="dialog" aria-label={`Delete version ${edit.version}`}
                            className={`${versionActionClass} hover:bg-red-50 hover:text-red-700`} disabled={Boolean(versionAction)}
                            onClick={() => setVersionAction({ id: edit.id, version: edit.version, kind: 'delete-version' })}>
                            <Trash2 size={14} aria-hidden="true" /> Delete version
                          </button>
                        )}
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}
      {onModelsChanged && <ModelVersionConfirmation action={versionAction} token={authToken} source="dashboard"
        onClose={() => setVersionAction(null)} onComplete={action => {
          if (action.kind === 'delete-version') setEdits(current => current.filter(edit => edit.id !== action.id));
          onModelsChanged();
        }} />}
    </div>
  );
};

// Order card component
export const OrderCard: React.FC<{g: GenerationWithOrder; onView: () => void}> = ({g, onView}) => {
  const { getFeatureAccess, requireFeature } = useBilling();
  const featureAccess = getFeatureAccess('instructions', g.id);
  const order = g.order;
  if (!order) return null;
  
  const modelName = order.name?.trim() || g.name?.trim() || "Untitled Model";
  const previewImage = order.preview_image_url || g.preview_image_url || order.image_url
    || g.processed_image_url || g.external_image_url || g.original_image_url || g.image_url || g.thumbnail_url;
  const amountPaid = formatOrderAmount(order.amount_paid);
  const trackingUrl = order.tracking_url;
  
  return (
    <div className="relative rounded-xl border border-slate-200 bg-white shadow-sm hover:shadow transition-shadow">
      <div className="p-3 sm:p-4 flex gap-3 sm:gap-4">
        <div className="relative w-20 h-20 sm:w-28 sm:h-28 rounded-lg overflow-hidden bg-slate-100 border flex-shrink-0">
          {previewImage ? (
            <img
              src={previewImage}
              alt={modelName}
              className="absolute inset-0 w-full h-full object-contain"
              draggable={false}
            />
          ) : (
            <div className="absolute inset-0 flex items-center justify-center">
              <Box className="w-6 h-6 sm:w-8 sm:h-8 text-slate-300" />
            </div>
          )}
        </div>

        <div className="flex-1 min-w-0">
          <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-2">
            <div className="min-w-0">
              <h3 className="font-semibold text-sm sm:text-base text-slate-900 leading-tight break-words line-clamp-2">{modelName}</h3>
              <div className="flex items-center gap-2 sm:gap-3 text-[11px] sm:text-xs text-slate-600 mt-1">
                <span className="flex items-center gap-1">
                  <Calendar className="w-3 h-3 sm:w-3.5 sm:h-3.5"/>
                  {new Date(order.created_at || g.created_at).toLocaleDateString("en-US", {month: "short", day: "numeric"})}
                </span>
              </div>
            </div>
            <div className="text-right flex-shrink-0">
              <div className="text-[10px] sm:text-[11px] text-slate-500">Order ID</div>
              <div className="font-medium text-xs sm:text-sm">#{order.id}</div>
            </div>
          </div>

          <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1.5">
            <OrderStatusBadge order={order} />
            {!order.cancelled && (trackingUrl ? (
              <a
                href={trackingUrl}
                target="_blank"
                rel="noopener noreferrer"
                onClick={() => posthog.capture('dashboard_order_tracking_clicked', { shipping_status: order.shipping_status })}
                className="relative z-10 inline-flex min-h-8 items-center gap-1 rounded text-xs font-semibold text-blue-700 underline underline-offset-2 hover:text-blue-900 focus-visible:outline focus-visible:outline-2"
              >
                Track package <ExternalLink size={13} aria-hidden="true" />
              </a>
            ) : (
              <p className="text-xs leading-relaxed text-slate-600">
                Tracking link coming soon. We’ll email it to you when it’s available.
              </p>
            ))}
          </div>

          {!order.custom_minifig && <div className="mt-3 flex gap-2 flex-wrap">
            <button 
              onClick={onView}
              className="relative z-10 inline-flex items-center gap-2 rounded-lg border border-slate-300 bg-white px-3 h-9 text-xs hover:bg-slate-50 cursor-pointer"
            >
              <Eye className="w-4 h-4"/> View Model
            </button>
            <Link 
              to={`/instructions?id=${g.id}`}
              onClick={event => { if (!requireFeature('instructions', 'dashboard_order', g.id)) event.preventDefault(); }}
              className="relative z-10 inline-flex items-center gap-2 rounded-lg border border-slate-300 bg-white px-3 h-9 text-xs hover:bg-slate-50"
            >
              <ExternalLink className="w-4 h-4"/> View Instructions
              {featureAccess !== 'allowed' && <PaidFeatureLock />}
            </Link>
            {order.brickowl_cart_url && (
              <a 
                href={order.brickowl_cart_url}
                target="_blank"
                rel="noopener noreferrer"
                className="relative z-10 inline-flex items-center gap-2 rounded-lg border border-slate-300 bg-white px-3 h-9 text-xs hover:bg-slate-50"
              >
                <ExternalLink className="w-4 h-4"/> BrickOwl Cart
              </a>
            )}
          </div>}
        </div>
      </div>
      <div className="px-4 py-2 bg-slate-50 border-t border-slate-200 rounded-b-xl flex items-center justify-between text-sm">
        <span className="flex items-baseline gap-2"><span className="text-slate-600 text-xs">Total paid</span>
          <strong className="text-slate-900">{amountPaid}</strong></span>
        {order.id && <Link to={`/dashboard?tab=orders&order=${order.id}`} state={{ fromOrders: true }}
          onClick={() => posthog.capture('dashboard_order_details_opened')}
          aria-label={`Order details for order #${order.id}`}
          className="inline-flex items-center gap-1 font-semibold text-slate-800 hover:underline after:absolute after:inset-0 after:rounded-xl focus-visible:after:ring-2">
          Order details <ChevronRight size={16} aria-hidden="true" />
        </Link>}
      </div>
    </div>
  );
};

/* ----------------------------- Settings ----------------------------- */
const SettingsPanel: React.FC = () => {
  const { user, userProfile, updateUsername, isSupabaseConfigured } = useAuth();
  const local = isLocalDevelopment();

  const fallbackUsername = user?.email?.split('@')[0] || 'builder';
  const currentUsername = userProfile?.username?.trim() || fallbackUsername;

  const [isEditing, setIsEditing] = useState(false);
  const [usernameInput, setUsernameInput] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [successMessage, setSuccessMessage] = useState<string | null>(null);

  const handleStartEdit = () => {
    setUsernameInput(userProfile?.username?.trim() || currentUsername);
    setError(null);
    setSuccessMessage(null);
    setIsEditing(true);
  };

  const handleCancel = () => {
    if (saving) return;
    setIsEditing(false);
    setUsernameInput("");
    setError(null);
  };

  const handleSave = async () => {
    if (saving) return;
    const trimmed = usernameInput.trim();
    if (!trimmed) {
      setError('Username cannot be empty.');
      return;
    }
    if (trimmed.length < 3 || trimmed.length > 30) {
      setError('Username must be 3-30 characters.');
      return;
    }
    if (!USERNAME_PATTERN.test(trimmed)) {
      setError('Username can only contain letters, numbers, underscores, hyphens, or periods.');
      return;
    }
    setSaving(true);
    setError(null);
    setSuccessMessage(null);
    try {
      const { error: apiError, success } = await updateUsername(trimmed);
      if (!success) {
        setError(typeof apiError === 'string' ? apiError : 'Failed to update username.');
        return;
      }
      setIsEditing(false);
      setUsernameInput("");
      setSuccessMessage('Username updated.');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update username.');
    } finally {
      setSaving(false);
    }
  };

  return (
    <div>
      <h1 className="text-2xl sm:text-3xl font-extrabold text-slate-900 mb-3 sm:mb-4">Settings</h1>
      {local ? <LocalPipKeySettings /> : isSupabaseConfigured && <AiBillingSettings />}
      <PasswordSettings />
      <PasskeySettings />
      <MfaSettings />
      {isSupabaseConfigured && <DeleteAccount />}

      {!local && <div className="rounded-xl border border-slate-200 bg-white p-5 sm:p-6 max-w-2xl">
        <h2 className="text-lg font-semibold text-slate-900 mb-1">Profile</h2>
        <p className="text-sm text-slate-500 mb-5">
          Your username is shown publicly on community posts.
        </p>

        {/* Email (read-only) */}
        <div className="mb-5">
          <label className="block text-sm font-medium text-slate-700 mb-1.5">Email</label>
          <div className="px-3 py-2 text-sm rounded-lg bg-slate-50 border border-slate-200 text-slate-600">
            {user?.email || '—'}
          </div>
        </div>

        {/* Username */}
        <div>
          <label className="block text-sm font-medium text-slate-700 mb-1.5">Username</label>
          {!isEditing ? (
            <div className="flex items-center gap-3">
              <div className="flex-1 px-3 py-2 text-sm rounded-lg bg-slate-50 border border-slate-200 text-slate-800">
                {currentUsername}
                {!userProfile?.username?.trim() && (
                  <span className="ml-2 text-xs text-slate-400">(default)</span>
                )}
              </div>
              <button
                type="button"
                onClick={handleStartEdit}
                disabled={!userProfile}
                className="inline-flex items-center gap-1.5 px-3 py-2 text-sm font-medium text-[#f44336] hover:text-[#ff6b6b] transition-colors cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
              >
                <Pencil className="w-4 h-4" />
                Edit
              </button>
            </div>
          ) : (
            <div>
              <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2">
                <input
                  type="text"
                  autoFocus
                  value={usernameInput}
                  onChange={(e) => {
                    setUsernameInput(e.target.value);
                    if (error) setError(null);
                  }}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') {
                      e.preventDefault();
                      handleSave();
                    } else if (e.key === 'Escape' && !saving) {
                      handleCancel();
                    }
                  }}
                  placeholder="Enter a username"
                  maxLength={30}
                  disabled={saving}
                  className="flex-1 px-3 py-2 text-sm rounded-lg border-2 border-slate-200 focus:border-[#f44336] focus:outline-none transition-colors disabled:opacity-60 disabled:cursor-not-allowed"
                />
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={handleSave}
                    disabled={saving || !usernameInput.trim()}
                    className="inline-flex items-center gap-1.5 px-3 py-2 text-sm font-medium text-white bg-[#f44336] rounded-lg hover:bg-[#ff6b6b] transition-colors cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
                  >
                    {saving ? <Loader2 className="w-4 h-4 animate-spin" /> : 'Save'}
                  </button>
                  <button
                    type="button"
                    onClick={handleCancel}
                    disabled={saving}
                    className="px-3 py-2 text-sm font-medium text-slate-600 bg-slate-100 rounded-lg hover:bg-slate-200 transition-colors cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
                  >
                    Cancel
                  </button>
                </div>
              </div>
              <p className="mt-1.5 text-xs text-slate-500">
                3-30 characters. Letters, numbers, underscores, hyphens, or periods.
              </p>
              {error && <p className="mt-2 text-sm text-red-500">{error}</p>}
            </div>
          )}
          {!isEditing && successMessage && (
            <p className="mt-2 text-sm text-green-600">{successMessage}</p>
          )}
        </div>
      </div>}
    </div>
  );
};

/* ----------------------------- Page ----------------------------- */
const UserDashboard: React.FC = () => {
  const { account: billingAccount, enabled: billingEnabled } = useBilling();
  const [searchParams, setSearchParams] = useSearchParams();
  const tabParam = searchParams.get("tab");
  const orderParam = searchParams.get("order");
  const isValidTab = (t: string | null): t is TabKey =>
    t === "dashboard" || t === "generations" || t === "orders" || t === "parts-lists" || t === "settings";
  const [tab, setTab] = useState<TabKey>(isValidTab(tabParam) ? tabParam : "dashboard");
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const { user, userProfile, loading, signOut, session, isSupabaseConfigured } = useAuth();
  const scannerAccess = usePhotoScannerAccess(tab === "parts-lists" ? user : null);
  const navigate = useNavigate();
  const [generations, setGenerations] = useState<GenerationWithOrder[]>([]);
  const [allOrders, setAllOrders] = useState<OrderInfo[]>([]);
  const [totalUserGenerations, setTotalUserGenerations] = useState(0);
  const [loadingGenerations, setLoadingGenerations] = useState(true);
  const [offset, setOffset] = useState(0);
  const [hasMore, setHasMore] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [modelsRevision, setModelsRevision] = useState(0);
  const PAGE_LIMIT = 50;

  // Keep the active tab in sync with the URL (?tab=...), e.g. when navigating
  // here from the profile menu while already on the dashboard.
  useEffect(() => {
    setTab(isValidTab(tabParam) ? tabParam : "dashboard");
  }, [tabParam]);

  const handleTabChange = (t: TabKey) => {
    setTab(t);
    if (t === "parts-lists") posthog.capture("dashboard_parts_lists_opened");
    setSearchParams(t === "dashboard" ? {} : { tab: t });
  };

  // Fetch generations for the logged-in user using the API
  const fetchGenerations = async (signal: AbortSignal, silent = false) => {
    // When Supabase is configured, require auth token
    // When Supabase is not configured, allow anonymous access
    if (isSupabaseConfigured && !session?.access_token) return;
    
    if (!silent) {
      setLoadingGenerations(true);
    }
    
    try {
      const response = await GetUserGenerationsApiService.getDashboardGenerations(
        session?.access_token,
        silent ? offset + PAGE_LIMIT : PAGE_LIMIT,
        0,
        signal,
      );
      if (signal?.aborted) return;
      
      // Sort generations by created_at in descending order (most recent first)
      const sortedGenerations = (response.generations || []).sort((a, b) => {
        return Number(isGenerationActive(b.status)) - Number(isGenerationActive(a.status))
          || new Date(b.created_at).getTime() - new Date(a.created_at).getTime();
      });
      
      setGenerations(sortedGenerations);
      setAllOrders(response.all_orders || []);
      setTotalUserGenerations(response.total_user_generations ?? 0);
      setHasMore(response.has_more);
    } catch (err) {
      console.error('Error fetching generations:', err);
    } finally {
      if (!signal.aborted) {
        setLoadingGenerations(false);
        setLoadingMore(false);
      }
    }
  };

  useEffect(() => {
    if (isSupabaseConfigured && !session?.access_token) return;
    let initial = modelsRevision === 0;
    const polling = startPolling(async signal => {
      await fetchGenerations(signal, !initial || offset > 0);
      initial = false;
    }, { intervalMs: 10_000 });
    return polling.stop;
  }, [session?.access_token, isSupabaseConfigured, offset, modelsRevision]);

  const handleLoadMore = () => {
    const newOffset = offset + PAGE_LIMIT;
    setLoadingMore(true);
    setOffset(newOffset);
  };

  // Map all_orders to generations with order info
  const orders: GenerationWithOrder[] = allOrders.map(order => {
    // Find the matching generation
    const matchingGeneration = generations.find(g => g.id === order.generation_id);
    
    if (matchingGeneration) {
      // Return the generation with its order
      return { ...matchingGeneration, order };
    } else {
      // If no matching generation found, create a minimal generation object
      return {
        id: order.generation_id || "minifig-" + order.id,
        user_id: '',
        user_type: '',
        prompt: 'Order #' + order.id,
        detail_level: 0,
        endpoint: '',
        created_at: order.created_at || '',
        status: 'completed',
        order
      } as GenerationWithOrder;
    }
  });

  // Redirect to signup if not authenticated (only when Supabase is configured)
  useEffect(() => {
    if (isSupabaseConfigured && !loading && !user) {
      navigate("/signup?message=dashboard");
    }
  }, [user, loading, navigate, isSupabaseConfigured]);

  const handleViewGeneration = (generationId: string, exact = false) => {
    // Navigate to view with generation ID in URL
    navigate(getGeneratedModelPath(generationId, exact));
  };

  const handleLogout = async () => {
    await signOut();
    navigate('/');
  };

  // Show loading state while checking auth (only when Supabase is configured)
  if (isSupabaseConfigured && (loading || !user)) {
    return (
      <div className="min-h-screen bg-[#fbfbfd] flex items-center justify-center">
        <div className="text-slate-500">Loading...</div>
      </div>
    );
  }

  const stats = {
    total: totalUserGenerations,
    orders: orders.length,
    credits: billingAccount?.credits_remaining ?? (billingEnabled ? 0 : userProfile?.credits ?? 0),
  };

  const displayName = user?.email?.split('@')[0] || 'Builder';

  return (
    <div className="min-h-screen bg-[#fbfbfd]">
      <SEO title="Dashboard — BrickBuilder" description="View your brick model generations and orders." url="https://brickbuilder.ai/dashboard" noIndex />
      <div className="flex">
        <Sidebar 
          active={tab} 
          onChange={handleTabChange} 
          onLogout={handleLogout}
          isOpen={mobileMenuOpen}
          onClose={() => setMobileMenuOpen(false)}
          showLogout={isSupabaseConfigured}
        />

        {/* Right column */}
        <div className="flex-1 min-w-0 flex flex-col w-full">
          {/* Header */}
          <header className="sticky top-0 z-30 bg-white/90 backdrop-blur border-b border-slate-200">
            <div className="mx-auto max-w-6xl px-4 sm:px-6 py-3">
              <div className="flex items-center justify-between gap-2 sm:gap-4">
                {/* Mobile menu button */}
                <button
                  onClick={() => setMobileMenuOpen(true)}
                  className="lg:hidden p-2 hover:bg-slate-100 rounded-lg"
                  aria-label="Open menu"
                >
                  <Menu className="w-5 h-5" />
                </button>
                
                <div className="flex-1 min-w-0 flex items-center justify-end gap-2 sm:gap-4">
                  <div className="flex flex-wrap items-center justify-end gap-2 sm:gap-3">
                    <button
                      aria-label="Community Models"
                      className="inline-flex items-center gap-1.5 bg-transparent text-slate-700 border-none text-sm px-3 h-9 cursor-pointer transition-all duration-200 hover:text-[#f44336] hover:-translate-y-px"
                      onClick={() => navigate('/community')}
                    >
                      <Users className="h-4 w-4" />
                      <span className="hidden sm:inline">Community Models</span>
                      <span className="sm:hidden">Models</span>
                    </button>
                    <button
                      onClick={() => navigate('/')}
                      className="inline-flex items-center gap-2 px-3 sm:px-4 py-2 rounded-full text-white text-xs sm:text-sm font-medium transition-all bg-[#f44336] hover:bg-[#ff6b6b] hover:-translate-y-0.5 hover:shadow-lg cursor-pointer"
                    >
                      <Sparkles className="w-4 h-4" /> 
                      <span className="hidden sm:inline">Create New Model</span>
                      <span className="sm:hidden">Create</span>
                    </button>
                    <ProfileMenu />
                  </div>
                </div>
              </div>
            </div>
          </header>

          {/* Main content */}
          <main className="flex-1">
            <div className="mx-auto max-w-6xl px-4 sm:px-6 py-4 sm:py-6">
              {tab==="dashboard" && (
                <>
                  <div className="mb-4 sm:mb-6 flex flex-col items-start justify-between gap-4 sm:flex-row sm:items-center">
                    <div><h1 className="text-2xl sm:text-3xl font-extrabold text-slate-900 mb-1">Welcome back, {displayName}!</h1>
                    <p className="text-sm sm:text-base text-slate-600">Here's what's happening with your builds</p></div>
                    <ManagePlanLink source="dashboard_overview" />
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3 sm:gap-4 mb-4 sm:mb-6">
                    <StatsCard icon={Sparkles}    label="Total Generations" value={stats.total} onClick={()=>handleTabChange("generations")} />
                    <StatsCard icon={Package}     label="Total Orders"      value={stats.orders} onClick={()=>handleTabChange("orders")} />
                    <StatsCard icon={Coins}       label="Credits Remaining"  value={stats.credits} />
                  </div>

                  <div className="flex items-center justify-between mb-3">
                    <h2 className="text-lg sm:text-xl font-extrabold text-slate-900">Recent Generations</h2>
                    <button onClick={()=>handleTabChange("generations")} className="flex items-center gap-1 sm:gap-2 font-medium text-xs sm:text-sm text-[#f44336] hover:underline">
                      View all <ChevronRight className="w-3 h-3 sm:w-4 sm:h-4"/>
                    </button>
                  </div>
                  
                  {loadingGenerations ? (
                    <div className="text-center py-8 text-sm sm:text-base text-slate-500">Loading generations...</div>
                  ) : generations.length === 0 ? (
                    <div className="rounded-xl border border-slate-200 bg-white p-8 sm:p-12 text-center">
                      <Sparkles className="w-10 h-10 mx-auto mb-2 text-slate-400"/>
                      <div className="text-lg font-semibold text-slate-700 mb-1">No generations yet</div>
                      <p className="text-slate-500 mb-4">Create your first LEGO model to get started!</p>
                      <button 
                        onClick={() => navigate('/')}
                        className="inline-flex items-center gap-2 px-4 py-2 rounded-full text-white text-sm font-medium bg-[#f44336] hover:bg-[#ff6b6b]"
                      >
                        <Sparkles className="w-4 h-4" /> Create New Model
                      </button>
                    </div>
                  ) : (
                    <div className="grid gap-3">
                      {generations.slice(0, 5).map(g => (
                        <GenerationCard key={g.id} g={g} onView={handleViewGeneration} authToken={session?.access_token} />
                      ))}
                    </div>
                  )}
                </>
              )}

              {tab==="generations" && (
                <div>
                  <h1 className="text-2xl sm:text-3xl font-extrabold text-slate-900 mb-3 sm:mb-4">My Generations</h1>
                  {loadingGenerations ? (
                    <div className="text-center py-8 text-slate-500">Loading generations...</div>
                  ) : generations.length === 0 ? (
                    <div className="rounded-xl border border-slate-200 bg-white p-12 text-center">
                      <Sparkles className="w-10 h-10 mx-auto mb-2 text-slate-400"/>
                      <div className="text-lg font-semibold text-slate-700 mb-1">No generations yet</div>
                      <p className="text-slate-500">Create your first LEGO model to get started!</p>
                    </div>
                  ) : (
                    <>
                      <div className="grid gap-3">
                        {generations.map(g => (
                          <GenerationCard key={g.id} g={g} onView={handleViewGeneration} authToken={session?.access_token}
                            onModelsChanged={() => setModelsRevision(revision => revision + 1)} />
                        ))}
                      </div>
                      {hasMore && (
                        <div className="flex justify-center mt-6">
                          <button
                            onClick={handleLoadMore}
                            disabled={loadingMore}
                            className="inline-flex items-center gap-2 px-6 py-2.5 rounded-xl border border-slate-300 bg-white text-sm font-medium text-slate-700 hover:bg-slate-50 transition-colors cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
                          >
                            {loadingMore ? (
                              <>
                                <div className="w-4 h-4 border-2 border-slate-300 border-t-slate-600 rounded-full animate-spin" />
                                Loading...
                              </>
                            ) : (
                              'Load More'
                            )}
                          </button>
                        </div>
                      )}
                    </>
                  )}
                </div>
              )}

              {tab==="parts-lists" && <DashboardPartsLists key={user?.id} owner={user?.id} allowPhoto={scannerAccess === "allowed"} />}

              {tab==="orders" && orderParam && <DashboardOrderDetails key={orderParam}
                orderId={Number(orderParam)} model={orders.find(g => String(g.order?.id) === orderParam)} />}
              {tab==="orders" && !orderParam && (
                <div>
                  <h1 className="text-2xl sm:text-3xl font-extrabold text-slate-900 mb-3 sm:mb-4">My Orders</h1>
                  {loadingGenerations ? (
                    <div className="text-center py-8 text-slate-500">Loading orders...</div>
                  ) : orders.length === 0 ? (
                    <div className="rounded-xl border border-slate-200 bg-white p-12 text-center">
                      <Package className="w-10 h-10 mx-auto mb-2 text-slate-400"/>
                      <div className="text-lg font-semibold text-slate-700 mb-1">No orders yet</div>
                      <p className="text-slate-500">Order a kit to see it here!</p>
                    </div>
                  ) : (
                    <div className="grid gap-3">
                      {orders.map(g => (
                        <OrderCard key={g.order?.id ?? g.id} g={g} onView={() => handleViewGeneration(g.id, true)} />
                      ))}
                    </div>
                  )}
                </div>
              )}

              {tab==="settings" && <SettingsPanel />}
            </div>
          </main>
          <SiteFooter />
        </div>
      </div>
    </div>
  );
};

export default function Dashboard() {
  const { user } = useAuth();
  return <UserDashboard key={user?.id || 'guest'} />;
}
