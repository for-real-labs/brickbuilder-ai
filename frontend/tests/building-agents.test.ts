import { afterEach, describe, expect, it, vi } from 'vitest';
import { AGENT_MODEL_LABELS, BUILDING_AGENT_LABELS, inProcessAgent, isAgentModel, isBuildingAgent } from '../src/utils/buildingAgents';
import { PipAgentApiService } from '../src/services/pipAgentApi';

describe('building agents', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('rejects the retired agent and recognizes saved agent labels', () => {
    expect(BUILDING_AGENT_LABELS['fable-claude-fable-5-2']).toBe('Fable · Claude Fable 5.2');
    expect(BUILDING_AGENT_LABELS['fable-lean-gpt-6.1-sol']).toBe('Fable Lean · GPT-6.1 Sol');
    expect(BUILDING_AGENT_LABELS['fable-lean-gpt-6.2-sol']).toBe('Fable Lean · GPT-6.2 Sol');
    expect(BUILDING_AGENT_LABELS['fable-thorough-v2-gpt-6.2-sol']).toBe('Fable Thorough v2 · GPT-6.2 Sol');
    expect(BUILDING_AGENT_LABELS['pip-agent']).toBe('Pip agent');
    expect(BUILDING_AGENT_LABELS['fable-lean-v2-gpt-6.2-sol']).toBe('Pip agent (first release)');
    expect(inProcessAgent('pip-agent')).toBe('pip-agent');
    expect(Object.keys(AGENT_MODEL_LABELS)).toEqual(['gpt-6.2-sol', 'gpt-6.3-astra', 'claude-opus-5-6', 'gpt-6.2-astra', 'claude-opus-5-5', 'claude-sonnet-5-5', 'claude-fable-5-2', 'claude-opus-5-6-premium']);
    expect(isAgentModel('claude-opus-5-5')).toBe(true);
    expect(isAgentModel('gpt-6.1-sol')).toBe(false);
    expect(isAgentModel('toString')).toBe(false);
    expect(BUILDING_AGENT_LABELS['fable-gpt-6.2-sol']).toBe('Fable · GPT-6.2 Sol');
    expect(BUILDING_AGENT_LABELS['fable-lean-low-claude-fable-5-2']).toBe('Fable Lean · Claude Fable 5.2 (low effort)');
    expect(Object.keys(BUILDING_AGENT_LABELS).filter(agent => agent.startsWith('fable-'))).toHaveLength(9);
    expect(Object.keys(BUILDING_AGENT_LABELS)).toHaveLength(11);
    expect(inProcessAgent('astrology')).toBe('astrology');
    expect(inProcessAgent('fable-gpt-6.2-sol')).toBe('fable-gpt-6.2-sol');
    for (const other of ['nova', 'toString', 'fable-unknown', undefined, null, 7]) {
      expect(inProcessAgent(other)).toBeUndefined();
    }
    expect(isBuildingAgent('nova')).toBe(false);
    expect(isBuildingAgent('constructor')).toBe(false);
  });

  it('offers Pip even when a server returns retired agents', async () => {
    const reply = (body: unknown, ok = true) => vi.stubGlobal('fetch', vi.fn(async () => ({
      ok, status: ok ? 200 : 500, json: async () => body, headers: new Headers(),
    })));
    const signal = new AbortController().signal;

    reply({ agents: ['nova', 'astrology', 'fable-gpt-6.1-sol', 'agent-from-the-future', 42] });
    expect(await PipAgentApiService.buildingAgents('token', signal)).toEqual({ agents: ['pip-agent'], models: {}, examples: [] });
    const [url, init] = vi.mocked(fetch).mock.calls[0];
    expect(String(url)).toContain('/generation-settings/building-agents');
    expect(new Headers(init?.headers).get('Authorization')).toBe('Bearer token');

    reply({ agents: ['fable-gpt-6.2-sol'] });
    expect(await PipAgentApiService.buildingAgents('token', signal)).toEqual({ agents: ['pip-agent'], models: {}, examples: [] });
    await PipAgentApiService.buildingAgents(undefined, signal);
    expect(new Headers(vi.mocked(fetch).mock.lastCall?.[1]?.headers).has('Authorization')).toBe(false);
    reply({ agents: 'nova' });
    expect(await PipAgentApiService.buildingAgents('token', signal)).toEqual({ agents: ['pip-agent'], models: {}, examples: [] });
    reply({}, false);
    expect(await PipAgentApiService.buildingAgents('token', signal)).toEqual({ agents: ['pip-agent'], models: {}, examples: [] });
    // Models are kept only for listed agents, and only models this app knows.
    reply({ agents: ['nova', 'pip-agent'], models: {
      'pip-agent': ['gpt-6.2-sol', 'claude-opus-5-5', 'model-from-the-future'], 'fable-gpt-6.1-sol': ['gpt-6.2-sol'],
    } });
    expect(await PipAgentApiService.buildingAgents('token', signal)).toEqual({
      agents: ['pip-agent'], models: { 'pip-agent': ['gpt-6.2-sol', 'claude-opus-5-5'] }, examples: [] });
    reply({ agents: ['pip-agent'], models: 'all' });
    expect(await PipAgentApiService.buildingAgents('token', signal)).toEqual({ agents: ['pip-agent'], models: {}, examples: [] });
    // Example builds are offered only for listed agents this app knows.
    reply({ agents: ['nova', 'pip-agent'], examples: ['pip-agent', 'fable-gpt-6.1-sol', 'agent-from-the-future', 7] });
    expect(await PipAgentApiService.buildingAgents('token', signal)).toEqual({
      agents: ['pip-agent'], models: {}, examples: ['pip-agent'] });
    reply({ agents: ['nova', 'pip-agent'], examples: 'all' });
    expect((await PipAgentApiService.buildingAgents('token', signal)).examples).toEqual([]);
    // An extra Premium version is offered only when the server names one this app knows.
    reply({ agents: ['pip-agent'], premium_versions: ['pip-premium-claude-v1', 'pip-premium-chatgpt', 'version-from-the-future', 7] });
    const oldServer = await PipAgentApiService.buildingAgents('token', signal);
    expect(oldServer.premiumVersions).toEqual(['pip-premium-claude-v1']);
    expect(oldServer.legacyPremiumDefault).toBe('pip-premium-chatgpt');
    reply({ agents: ['pip-agent'], premium_versions: ['pip-premium-claude-v1'] });
    expect(await PipAgentApiService.buildingAgents('token', signal)).toEqual({
      agents: ['pip-agent'], models: {}, examples: [], premiumVersions: ['pip-premium-claude-v1'],
    });
    for (const versions of [undefined, 'pip-premium-claude-v1', [], ['pip-one-by-one-subassemblies']]) {
      reply({ agents: ['pip-agent'], premium_versions: versions });
      expect('premiumVersions' in await PipAgentApiService.buildingAgents('token', signal)).toBe(false);
    }
  });

  it('only sends the selected version and larger parts for an opted-in Premium build or edit', async () => {
    const sent = vi.fn(async () => ({ ok: true, status: 200, json: async () => ({ generation_id: 'g' }), headers: new Headers() }));
    vi.stubGlobal('fetch', sent);
    const request = { prompt: 'Boat', model: 'claude-opus-5-5', agentModel: 'claude-opus-5-6-premium' as const,
      authMode: 'api_key' as const, buildingAgent: 'pip-agent' as const };
    await PipAgentApiService.generate({ ...request, useLargerParts: true }, 'token');
    const focused = { ...request, premiumVersion: 'pip-one-by-one-subassemblies' as const, useLargerParts: true };
    await PipAgentApiService.generate(focused, 'token');
    await PipAgentApiService.generate({ ...focused, agentModel: 'gpt-6.2-sol' }, 'token');
    await PipAgentApiService.generate({ ...focused, sourceGenerationId: 'source' }, 'token');
    const bodies = sent.mock.calls.map(call => JSON.parse(String((call as unknown as [string, RequestInit])[1].body)));
    expect(bodies.map(body => body.use_larger_parts)).toEqual([undefined, true, undefined, true]);
    expect(bodies.map(body => body.premium_version)).toEqual(['pip-premium', 'pip-one-by-one-subassemblies', undefined, 'pip-one-by-one-subassemblies']);
    const claudeV1 = { ...request, premiumVersion: 'pip-premium-claude-v1' as const };
    await PipAgentApiService.generate(claudeV1, 'token');
    await PipAgentApiService.generate({ ...claudeV1, sourceGenerationId: 'source' }, 'token');
    expect(sent.mock.calls.slice(4).map(call => JSON.parse(String((call as unknown as [string, RequestInit])[1].body)).premium_version))
      .toEqual(['pip-premium-claude-v1', 'pip-premium-claude-v1']);
  });

  it('sends the examples setting only when it is on', async () => {
    const sent = vi.fn(async () => ({ ok: true, status: 200, json: async () => ({ generation_id: 'g', message: 'ok' }), headers: new Headers() }));
    vi.stubGlobal('fetch', sent);
    const request = { model: 'claude-opus-5-5', authMode: 'api_key' as const, prompt: 'A red boat', buildingAgent: 'pip-agent' as const };
    await PipAgentApiService.generate({ ...request, useExamples: true }, 'token');
    await PipAgentApiService.generate(request, 'token');
    const bodies = sent.mock.calls.map(call => JSON.parse(String((call as unknown as [string, RequestInit])[1].body)));
    expect(sent.mock.calls.map(call => (call as unknown as [string])[0])).toEqual([expect.stringMatching(/\/pipModelCall$/), expect.stringMatching(/\/pipModelCall$/)]);
    expect(bodies[0].use_examples).toBe(true);
    expect('use_examples' in bodies[1]).toBe(false);
  });
  it('sends Pip for edits even when a saved build identifies a retired agent', async () => {
    const sent = vi.fn(async () => ({ ok: true, status: 200, json: async () => ({ generation_id: 'g' }), headers: new Headers() }));
    vi.stubGlobal('fetch', sent);
    await PipAgentApiService.edit('old-build', 'Add a brick');
    await PipAgentApiService.generate({ prompt: 'Build a tower', model: 'claude-opus-5-5', authMode: 'api_key', buildingAgent: 'pip-agent' });
    expect(sent.mock.calls.map(call => JSON.parse(String((call as unknown as [string, RequestInit])[1].body)).building_agent))
      .toEqual(['pip-agent', 'pip-agent']);
  });

});
