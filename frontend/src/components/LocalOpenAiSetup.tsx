import React, { useEffect, useState, type FormEvent } from 'react';
import posthog from 'posthog-js';
import { InvalidLocalOpenAiKeyError, LocalProvidersApiService } from '../services/localProvidersApi';

const INVALID_KEY_MESSAGE = 'OpenAI rejected this API key. Enter a valid OpenAI project key.';

export function LocalOpenAiSetup() {
  const [needsKey, setNeedsKey] = useState(false);
  const [key, setKey] = useState('');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    const controller = new AbortController();
    let timer: number | undefined;

    async function checkStatus() {
      try {
        const status = await LocalProvidersApiService.getApiKeyStatus('openai', controller.signal);
        if (!controller.signal.aborted) {
          setNeedsKey(status.api_key_configured === false || status.api_key_rejected === true);
          if (status.api_key_rejected) setError(INVALID_KEY_MESSAGE);
        }
      } catch (error) {
        // A cold Python startup can take longer than Vite. Retry network failures until it is reachable.
        if (!controller.signal.aborted && error instanceof TypeError) {
          timer = window.setTimeout(() => void checkStatus(), 2_000);
        }
      }
    }

    void checkStatus();
    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, []);

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!key.trim() || saving) return;
    setSaving(true);
    setError('');
    posthog.capture('landing_local_openai_key_submitted');
    try {
      await LocalProvidersApiService.saveApiKey('openai', key, true);
      setKey('');
      setNeedsKey(false);
    } catch (reason) {
      setError(reason instanceof InvalidLocalOpenAiKeyError
        ? INVALID_KEY_MESSAGE : 'Could not save the OpenAI API key. Check the key and try again.');
    } finally {
      setSaving(false);
    }
  }

  if (!needsKey) return null;

  return (
    <section aria-labelledby="local-openai-heading" className="w-full max-w-xl rounded-2xl border border-slate-200 bg-white p-4 text-left">
      <h2 id="local-openai-heading" className="text-base font-semibold text-slate-900">Add your OpenAI API key</h2>
      <p className="mt-1 text-sm leading-6 text-slate-600">
        Pip (the brick building agent) needs an OpenAI project key. Saving it here writes it to <code>backend/.env</code> and uses it on your local server.
        You can also add <code>OPENAI_API_KEY</code> to that file yourself and restart the app.
      </p>
      <form className="ph-no-capture mt-3" onSubmit={save}>
        <label htmlFor="local-openai-key" className="block text-sm font-medium text-slate-700">OpenAI API key</label>
        <div className="mt-1 flex flex-col gap-2 sm:flex-row">
          <input id="local-openai-key" type="password" autoComplete="off" spellCheck={false} data-private="true"
            className="min-h-11 min-w-0 flex-1 rounded-lg border border-slate-300 px-3 text-sm focus:outline-none focus:ring-2 focus:ring-red-200"
            value={key} onChange={event => setKey(event.target.value)} disabled={saving} />
          <button type="submit" disabled={saving || !key.trim()}
            className="min-h-11 rounded-lg bg-slate-900 px-4 text-sm font-medium text-white disabled:opacity-50">
            {saving ? 'Saving…' : 'Save key locally'}
          </button>
        </div>
        {error && <p role="alert" className="mt-2 text-sm text-red-700">{error}</p>}
      </form>
    </section>
  );
}
