import type { ValidationReviewEmailStatus } from './generationEmailApi';
import { authenticatedApiFetch } from './apiFetch';
import { getInstructionKey } from '../utils/instructionLinks';
import type { InProcessAgent } from '../utils/buildingAgents';
// API Configuration
const API_MODE = import.meta.env.VITE_API_MODE || 'local';
const LOCAL_API_URL = import.meta.env.VITE_LOCAL_API_URL || 'http://127.0.0.1:8002';
const RAILWAY_API_URL = import.meta.env.VITE_RAILWAY_API_URL || 'https://brickai-backend-production.up.railway.app';
const RAILWAY_API_URL_STAGING = import.meta.env.VITE_RAILWAY_API_URL_STAGING || 'https://brickai-backend-staging.up.railway.app';

// Determine API URL based on mode
const getApiUrl = () => {
  if (API_MODE === 'local') {
    return LOCAL_API_URL;
  } else if (API_MODE === 'railway_staging') {
    return RAILWAY_API_URL_STAGING;
  } else {
    return RAILWAY_API_URL;
  }
};

const API_BASE_URL = getApiUrl();

// Generation status types
export type GenerationStatus = 'queued' | 'started' | 'processing' | 'ldr_processing' | 'resizing' | 'completed' | 'failed' | 'cancelled';

export type DraftValidationStatus = 'in_progress' | 'failed' | 'completed' | 'cancelled';

// Response type for polling endpoint
export interface GetGenerationResponse {
  glb_url?: string | null;
  previous_completed_generation_id?: string | null;
  model_generation_id?: string;
  version?: number;
  endpoint?: string;
  building_agent?: InProcessAgent | null;
  orderable?: boolean;
  validation_source_id?: string | null;
  vehicle_instructions_checked?: boolean;
  pip_premium?: boolean;
  is_unverified_draft?: boolean;
  is_shared_draft?: boolean;
  credits_returned?: boolean;
  validation_status?: DraftValidationStatus | null;
  validation_credits_returned?: boolean;
  can_repeat_validation?: boolean;
  validation_review_email_status?: ValidationReviewEmailStatus | null;
  max_parts?: number | null;
  build_details?: { has_notes?: boolean; prompt: string | null; piece_limit: number | null; ai_model: string | null } | null;
  can_recolor?: boolean;
  can_link_parts_list?: boolean;
  mode?: 'basic_bricks' | 'all_parts';
  input_type?: 'text' | 'image' | 'glb' | 'obj' | 'ldraw' | 'unknown';
  generation_id: string;
  status: GenerationStatus;
  prompt: string | null;
  name?: string | null;
  created_at?: string | null;
  generation_duration_seconds?: number | null;
  example_edit_prompt?: string | null;
  external_image_url: string | null;
  processed_image_url: string | null;
  preview_image_url?: string | null;
  reference_images?: Partial<Record<'front' | 'back' | 'side' | 'top', string>>;
  detail_level: number | null;
  ldr_content: string | null;
  mpd_url: string | null;
  xyzrgb_url: string | null;
  problematic_xyzrgb_url: string | null;
  error_message: string | null;
  is_community?: boolean | null;
}

// Helper type for completed generations
export interface CompletedGeneration {
  glb_url?: string | null;
  generation_id: string;
  prompt: string;
  name?: string | null;
  ldr_content: string;
  mpd_url: string | null;
  xyzrgb_url: string | null;
  problematic_xyzrgb_url: string | null;
}

export class GenerationNotFoundError extends Error {
  constructor() { super('This model is unavailable.'); }
}

export interface RecolorEditor {
  content: string;
  pieces: { part: string; color: number }[];
  palette: Record<string, number[]>;
}

export interface RecolorChange {
  placement: number;
  replacement: number;
}

export class GetGenerationApiService {
  static async getRecolorEditor(id: string, signal: AbortSignal): Promise<RecolorEditor> {
    const response = await authenticatedApiFetch(`${API_BASE_URL}/generation/${encodeURIComponent(id)}/recolor-editor`, { signal });
    if (!response.ok) throw new Error('Could not load colors for this version.');
    return response.json();
  }

  static async recolor(id: string, changes: RecolorChange[]): Promise<string> {
    const response = await authenticatedApiFetch(`${API_BASE_URL}/generation/${encodeURIComponent(id)}/recolor`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ changes }),
    });
    const result = await response.json();
    if (!response.ok || typeof result.generation_id !== 'string') {
      throw new Error(typeof result.detail === 'string' ? result.detail : 'Could not save the recolored version.');
    }
    return result.generation_id;
  }
  static async cancelGeneration(generationId: string): Promise<void> {
    let response: Response;
    try {
      response = await authenticatedApiFetch(`${API_BASE_URL}/generation/${encodeURIComponent(generationId)}/cancel`, { method: 'POST' });
    } catch {
      throw new Error('Unable to reach the server to cancel this build. Please try again.');
    }
    if (!response.ok) {
      const message = response.status === 409 ? 'This build has already finished. Refresh to see its result.'
        : 'Unable to cancel this build. Please try again.';
      throw new Error(message);
    }
  }
  /**
   * Poll the generation status endpoint.
   * Returns the current status of the generation.
   */
  static async getGeneration(generationId: string, signal?: AbortSignal): Promise<GetGenerationResponse> {
    const url = `${API_BASE_URL}/generation/${generationId}`;
    const instructionKey = getInstructionKey(generationId);

    try {
      const response = await authenticatedApiFetch(url, {
        method: 'GET',
        headers: {
          'Content-Type': 'application/json',
          ...(instructionKey ? { 'X-Instruction-Key': instructionKey } : {}),
        },
        signal,
      });

      if (!response.ok) {
        if (response.status === 404) throw new GenerationNotFoundError();
        const errorText = await response.text();
        throw new Error(`API request failed: ${response.status} ${response.statusText}. ${errorText}`);
      }

      const data: GetGenerationResponse = await response.json();
      
      // Validate response structure
      if (!data.generation_id || !data.status) {
        throw new Error('Invalid response structure from getGeneration API');
      }

      return data;
    } catch (error) {
      if (error instanceof Error) {
        throw error;
      }
      throw new Error(`Failed to fetch generation: ${String(error)}`);
    }
  }

  /**
   * Poll until generation is completed or failed.
   * Returns the completed generation data or throws an error if failed.
   * @param generationId - The generation ID to poll
   * @param onStatusUpdate - Optional callback for status updates (for showing preview images)
   * @param pollInterval - Time between polls in ms (default: 2500ms)
   * @param maxAttempts - Maximum number of poll attempts (default: unlimited; only server status determines failure)
   */
  static async pollUntilComplete(
    generationId: string,
    onStatusUpdate?: (response: GetGenerationResponse) => void,
    pollInterval: number = 2500,
    maxAttempts: number = Infinity,
    signal?: AbortSignal
  ): Promise<CompletedGeneration> {
    let attempts = 0;

    while (attempts < maxAttempts) {
      if (signal?.aborted) {
        throw new DOMException('Polling aborted', 'AbortError');
      }
      let response: GetGenerationResponse | undefined;
      try {
        response = await this.getGeneration(generationId, signal);
      } catch (error) {
        if (signal?.aborted) throw new DOMException('Polling aborted', 'AbortError');
        // Losing a status request does not mean the background build failed.
        // Retry through temporary network errors, token refreshes, and tab suspension.
      }
      if (response) {
      
      if (signal?.aborted) throw new DOMException('Polling aborted', 'AbortError');
      // Call status update callback if provided
      if (onStatusUpdate) {
        onStatusUpdate(response);
      }

      if (response.status === 'completed') {
        if (!response.ldr_content || !response.prompt) {
          throw new Error('Generation completed but missing required content');
        }
        return {
          glb_url: response.glb_url,
          generation_id: response.generation_id,
          prompt: response.prompt,
          name: response.name,
          ldr_content: response.ldr_content,
          mpd_url: response.mpd_url,
          xyzrgb_url: response.xyzrgb_url,
          problematic_xyzrgb_url: response.problematic_xyzrgb_url,
        };
      }

      if (response.status === 'failed') {
        throw new Error(response.error_message || 'Generation failed');
      }

      if (response.status === 'cancelled') {
        throw new DOMException('Generation cancelled', 'AbortError');
      }

      }
      // Still processing, wait and try again
      await new Promise<void>((resolve, reject) => {
        const onAbort = () => {
          clearTimeout(timer);
          signal?.removeEventListener('abort', onAbort);
          reject(new DOMException('Polling aborted', 'AbortError'));
        };
        const timer = setTimeout(() => {
          signal?.removeEventListener('abort', onAbort);
          resolve();
        }, pollInterval);
        signal?.addEventListener('abort', onAbort, { once: true });
        if (signal?.aborted) onAbort();
      });
      attempts++;
    }

    throw new Error('Generation timed out');
  }
}
