import React, { useEffect, useState, type FormEvent } from 'react';
import posthog from 'posthog-js';
import { InvalidLocalOpenAiKeyError, LocalProvidersApiService } from '../services/localProvidersApi';
import { PipApiKeyLink } from './PipApiKeyLink';

const INVALID_KEY_MESSAGE = 'OpenAI rejected this API key. Enter a valid OpenAI project key.';

export function LocalOpenAiSetup() {
  const [needsKey, setNeedsKey] = useState(false);
  const [key, setKey] = useState('');
  const [jevKey, setJevKey] = useState('');
  const [openAiSaved, setOpenAiSaved] = useState(false);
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
    if ((!key.trim() && !openAiSaved) || saving) return;
    setSaving(true);
    setError('');
    posthog.capture('landing_local_openai_key_submitted');
    let savedOpenAi = openAiSaved;
    try {
      if (!savedOpenAi) {
        await LocalProvidersApiService.saveApiKey('openai', key, true);
        setOpenAiSaved(true);
        savedOpenAi = true;
      }
      if (jevKey.trim()) {
        posthog.capture('landing_local_jev_key_submitted');
        await LocalProvidersApiService.saveApiKey('jev', jevKey);
      }
      setJevKey('');
      setNeedsKey(false);
    } catch (reason) {
      setError(reason instanceof InvalidLocalOpenAiKeyError
        ? INVALID_KEY_MESSAGE : savedOpenAi
          ? 'OpenAI key saved. Check the Jev key, or clear it to continue with keyword search.'
          : 'Could not save the OpenAI API key. Check the key and try again.');
    } finally {
      if (savedOpenAi) setKey('');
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
        <div className="flex flex-wrap items-center justify-between gap-x-3">
          <label htmlFor="local-openai-key" className="text-sm font-medium text-slate-700">OpenAI API key</label>
          <PipApiKeyLink provider="openai" />
        </div>
        <input id="local-openai-key" type="password" autoComplete="off" spellCheck={false} data-private="true"
          className="mt-1 min-h-11 w-full rounded-lg border border-slate-300 px-3 text-sm focus:outline-none focus:ring-2 focus:ring-red-200"
          value={key} onChange={event => setKey(event.target.value)} disabled={saving || openAiSaved}
          placeholder={openAiSaved ? 'Saved' : undefined} />
        <div className="mt-3 flex flex-wrap items-center justify-between gap-x-3">
          <label htmlFor="local-jev-key" className="text-sm font-medium text-slate-700">Jev API key <span className="font-normal text-slate-500">(optional)</span></label>
          <PipApiKeyLink provider="jev" />
        </div>
        <input id="local-jev-key" type="password" autoComplete="off" spellCheck={false} data-private="true" aria-describedby="local-jev-help"
          className="mt-1 min-h-11 w-full rounded-lg border border-slate-300 px-3 text-sm focus:outline-none focus:ring-2 focus:ring-red-200"
          value={jevKey} onChange={event => setJevKey(event.target.value)} disabled={saving} />
        <p id="local-jev-help" className="mt-1 text-sm leading-6 text-slate-600">
          Jev helps Pip find more relevant build examples. Leave it blank to use keyword search. You can add a Jev key later in Settings.
        </p>
        <button type="submit" disabled={saving || (!key.trim() && !openAiSaved)}
          className="mt-3 min-h-11 rounded-lg bg-slate-900 px-4 text-sm font-medium text-white disabled:opacity-50">
          {saving ? 'Saving…' : 'Save keys locally'}
        </button>
        {error && <p role="alert" className="mt-2 text-sm text-red-700">{error}</p>}
      </form>
    </section>
  );
}
