import { referencePhotoPayload, type ReferencePhoto } from '../utils/referencePhotos';
import type { InventorySource, PartsInventory } from './partsInventoryApi';
import { apiFetch, authenticatedApiFetch } from './apiFetch';
import { DEFAULT_LLM_MODEL, validateMaxParts, type LlmToBricksResponse } from './llmToBricksApi';
import { getInstructionKey } from '../utils/instructionLinks';
import { DEFAULT_BUILDING_AGENT, isAgentModel, isBuildingAgent, type AgentModel, type BuildingAgent } from '../utils/buildingAgents';

export type { AgentModel, BuildingAgent };

export class DraftValidationConflict extends Error {}

/**
 * What an account may choose: its agents, for an agent with a choice of model those models (default
 * first), and the agents that can read example builds before they start.
 */
export interface BuildingAgentChoices {
  agents: BuildingAgent[];
  models: Partial<Record<BuildingAgent, AgentModel[]>>;
  examples: BuildingAgent[];
  /** Extra engines available to this account. */
  premiumVersions?: (typeof CLAUDE_V1)[];
  /** Use the workshop's previous identifier during a rolling API deployment. */
  legacyPremiumDefault?: typeof LEGACY_WORKSHOP;
}
export const DEFAULT_PREMIUM_VERSION = 'pip-premium';
const LEGACY_WORKSHOP = 'pip-premium-chatgpt';
export const ONE_BY_ONE = 'pip-one-by-one-subassemblies';
/** A separate Premium engine. The server offers it to the administrator only. */
export const CLAUDE_V1 = 'pip-premium-claude-v1';
export type PipAuthMode = 'api_key' | 'native';

export interface PipBuilderOptions {
  model: string;
  authMode: PipAuthMode;
  maxParts?: number;
  buildingAgent?: BuildingAgent;
  agentModel?: AgentModel;
  /** Let the agent read example builds of the request's kind first (agents listed in `examples`). */
  useExamples?: boolean;
  reviewReferences?: boolean;
  useLargerParts?: boolean;
  premiumVersion?: typeof DEFAULT_PREMIUM_VERSION | typeof LEGACY_WORKSHOP | typeof ONE_BY_ONE | typeof CLAUDE_V1;
  savedPartsListId?: string;
}

export const DEFAULT_PIP_OPTIONS: PipBuilderOptions = {
  model: DEFAULT_LLM_MODEL,
  authMode: 'api_key',
};

export interface PipBuildRequest extends PipBuilderOptions {
  partsInventory?: PartsInventory;
  inventorySources?: InventorySource[];
  sourceGenerationId?: string;
  prompt?: string;
  imageBase64?: string;
  imageMediaType?: string;
  referencePhotos?: ReferencePhoto[];
  detailLevel?: number;
}

const API_MODE = import.meta.env.VITE_API_MODE || 'local';
export const BUILDER_API_BASE_URL = API_MODE === 'local'
  ? import.meta.env.VITE_LOCAL_API_URL || 'http://127.0.0.1:8002'
  : API_MODE === 'railway_staging'
    ? import.meta.env.VITE_RAILWAY_API_URL_STAGING || 'https://brickai-backend-staging.up.railway.app'
    : import.meta.env.VITE_RAILWAY_API_URL || 'https://brickai-backend-production.up.railway.app';

export class InstructionPlanError extends Error {
  constructor() {
    super('Some pieces have no verified connection or cannot be inserted in order. Edit the model to repair those connections or placements, then reopen instructions.');
    this.name = 'InstructionPlanError';
  }
}

export class PipAgentApiService {
  /** The agents this account may choose, in the order to offer them. */
  static async buildingAgents(authToken: string | undefined, signal: AbortSignal): Promise<BuildingAgentChoices> {
    const response = await apiFetch(`${BUILDER_API_BASE_URL}/generation-settings/building-agents`, {
      headers: authToken ? { Authorization: `Bearer ${authToken}` } : undefined, signal, cache: 'no-store',
    });
    if (!response.ok) return { agents: [DEFAULT_BUILDING_AGENT], models: {}, examples: [] };
    const data = await response.json();
    const agents: BuildingAgent[] = [DEFAULT_BUILDING_AGENT];
    const models: BuildingAgentChoices['models'] = {};
    const offered = data.models && typeof data.models === 'object' ? data.models as Record<string, unknown> : {};
    for (const agent of agents) {
      const choices = Array.isArray(offered[agent]) ? (offered[agent] as unknown[]).filter(isAgentModel) : [];
      if (choices.length) models[agent] = choices;
    }
    const examples = Array.isArray(data.examples)
      ? (data.examples as unknown[]).filter(isBuildingAgent).filter(agent => agents.includes(agent)) : [];
    const versions = Array.isArray(data.premium_versions) ? data.premium_versions : [];
    return {
      agents, models, examples,
      ...(versions.includes(CLAUDE_V1) && { premiumVersions: [CLAUDE_V1] }),
      ...(versions.includes(LEGACY_WORKSHOP) && { legacyPremiumDefault: LEGACY_WORKSHOP }),
    };
  }
  static async instructions(generationId: string, signal?: AbortSignal): Promise<string> {
    const key = getInstructionKey(generationId);
    const response = await authenticatedApiFetch(`${BUILDER_API_BASE_URL}/generation/${encodeURIComponent(generationId)}/build-instructions.ldr`,
      { signal, ...(key && { headers: { 'X-Instruction-Key': key } }) });
    if (response.status === 409) {
      const error = await response.json().catch(() => ({}));
      if (['Repair disconnected parts before opening instructions.',
        'Repair disconnected or blocked parts before opening instructions.'].includes(error.detail)) throw new InstructionPlanError();
    }
    if (!response.ok) throw new Error('Unable to load construction steps. Please try again.');
    return response.text();
  }

  static async instructionAccess(generationId: string, key: string): Promise<boolean> {
    const response = await apiFetch(`${BUILDER_API_BASE_URL}/generation/${encodeURIComponent(generationId)}/instruction-access`,
      { cache: 'no-store', headers: { 'X-Instruction-Key': key } });
    if (!response.ok) throw new Error('Could not verify this instruction link.');
    return (await response.json()).allowed === true;
  }

  static async validateDraft(id: string, guidance = '', photos: ReferencePhoto[] = []): Promise<string> {
    const response = await authenticatedApiFetch(`${BUILDER_API_BASE_URL}/generation/${encodeURIComponent(id)}/validate`, {
      method: 'POST',
      ...(guidance || photos.length ? {
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ guidance, reference_images: referencePhotoPayload(photos) }),
      } : {}),
    });
    const data = await response.json();
    if (response.status === 409 && data.detail?.validation_status && typeof data.detail.message === 'string') {
      throw new DraftValidationConflict(data.detail.message);
    }
    if (!response.ok || !data.generation_id) throw new Error(typeof data.detail === 'string' ? data.detail : 'Unable to start validation.');
    return data.generation_id;
  }

  static async downloadDraft(generationId: string): Promise<Blob> {
    const response = await authenticatedApiFetch(`${BUILDER_API_BASE_URL}/generation/${encodeURIComponent(generationId)}/draft-archive`);
    if (!response.ok) {
      throw new Error(response.status === 403 ? 'Only the owner can download this draft.'
        : response.status === 404 ? 'The draft archive is unavailable for this model.'
        : 'Unable to download the draft. Please try again.');
    }
    return response.blob();
  }

  static async edit(generationId: string, prompt: string, authToken?: string, image?: Pick<PipBuildRequest, 'imageBase64' | 'imageMediaType' | 'referencePhotos'>, options: PipBuilderOptions = DEFAULT_PIP_OPTIONS): Promise<LlmToBricksResponse> {
    return this.generate({ ...options, sourceGenerationId: generationId, prompt, ...image }, authToken);
  }

  static async generate(request: PipBuildRequest, authToken?: string): Promise<LlmToBricksResponse> {
    validateMaxParts(request.maxParts);
    if (!request.prompt?.trim() && !request.imageBase64 && !request.referencePhotos?.length) throw new Error('A prompt or image is required');
    const headers: Record<string, string> = { 'Content-Type': 'application/json' };
    if (authToken) headers.Authorization = `Bearer ${authToken}`;
    const endpoint = 'pipModelCall';
    const inventory = request.partsInventory;
    const premiumVersion = request.agentModel === 'claude-opus-5-6-premium'
      ? request.premiumVersion ?? DEFAULT_PREMIUM_VERSION : undefined;
    const response = await (authToken ? apiFetch : authenticatedApiFetch)(`${BUILDER_API_BASE_URL}/${endpoint}`, {
      method: 'POST', headers,
      body: JSON.stringify({
        source_generation_id: request.sourceGenerationId,
        inventory_sources: request.inventorySources,
        parts_inventory: inventory ? { name: inventory.name, source: inventory.source, parts: inventory.parts } : undefined,
        saved_parts_list_id: request.savedPartsListId ?? inventory?.savedListId,
        prompt: request.prompt?.trim() || undefined,
        image_base64: request.imageBase64,
        image_media_type: request.imageMediaType || 'image/png',
        reference_images: referencePhotoPayload(request.referencePhotos),
        detail_level: request.detailLevel ?? 40,
        max_parts: request.maxParts,
        building_agent: DEFAULT_BUILDING_AGENT,
        agent_model: request.agentModel,
        use_examples: request.useExamples || undefined,
        review_references: request.reviewReferences && !request.sourceGenerationId &&
          (premiumVersion === DEFAULT_PREMIUM_VERSION || premiumVersion === LEGACY_WORKSHOP) || undefined,
        premium_version: premiumVersion,
        use_larger_parts: premiumVersion === ONE_BY_ONE && request.useLargerParts ? true : undefined,
      }),
    });
    if (!response.ok) {
      const data = await response.json().catch(() => ({}));
      throw new Error(typeof data.detail === 'string' ? data.detail : typeof data.error === 'string' ? data.error : 'Unable to start the full set agent');
    }
    const data: LlmToBricksResponse = await response.json();
    if (!data.generation_id) throw new Error('The server did not return a generation ID');
    return data;
  }
}
