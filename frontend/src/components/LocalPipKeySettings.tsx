import React, { useEffect, useId, useState } from 'react';
import posthog from 'posthog-js';
import { InvalidLocalOpenAiKeyError, LocalProvidersApiService } from '../services/localProvidersApi';
import { PipApiKeyLink } from './PipApiKeyLink';

const providers = [
  { id: 'openai', label: 'OpenAI API key' },
  { id: 'anthropic', label: 'Anthropic API key' },
  { id: 'jev', label: 'Jev API key (optional)' },
] as const;

export function LocalPipKeySettings() {
  return <section aria-label="Local Pip API keys" className="my-4 w-full max-w-xl rounded-2xl border border-slate-200 bg-white p-4 text-left sm:p-5">
    <h2 className="text-base font-semibold text-slate-900">Local Pip API keys</h2>
    <p className="mt-2 text-sm leading-6 text-slate-600">GPT models use an OpenAI key. Claude models use an Anthropic key. Jev helps Pip find more relevant examples. Without a Jev key, Pip uses keyword search. Keys are saved in <code>backend/.env</code>.</p>
    {providers.map(provider => <LocalKeyField key={provider.id} provider={provider} />)}
  </section>;
}

function LocalKeyField({ provider: { id: provider, label } }: { provider: typeof providers[number] }) {
  const id = useId();
  const [configured, setConfigured] = useState<boolean | null>(null);
  const [key, setKey] = useState('');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    const controller = new AbortController();
    void LocalProvidersApiService.getApiKeyStatus(provider, controller.signal)
      .then(status => {
        if (controller.signal.aborted) return;
        setConfigured(status.api_key_configured);
        if (status.api_key_rejected) setError('OpenAI rejected the saved key. Enter a valid OpenAI project key.');
      })
      .catch(() => { if (!controller.signal.aborted) setError('Could not check the key. You can still enter a new one.'); });
    return () => controller.abort();
  }, [provider]);

  async function update(remove: boolean) {
    setSaving(true);
    setError('');
    posthog.capture(remove ? 'local_pip_key_remove_clicked' : 'local_pip_key_save_clicked', { provider });
    try {
      const status = remove
        ? await LocalProvidersApiService.removeApiKey(provider)
        : await LocalProvidersApiService.saveApiKey(provider, key, provider === 'openai');
      setConfigured(status.api_key_configured);
      setKey('');
    } catch (reason) {
      setError(reason instanceof InvalidLocalOpenAiKeyError ? 'OpenAI rejected this API key.' : 'Could not update the key. Check the local server and try again.');
    } finally {
      setSaving(false);
    }
  }

  return <form className="ph-no-capture mt-4 rounded-xl bg-slate-50 p-3" onSubmit={event => {
    event.preventDefault();
    event.stopPropagation();
    if (key.trim() && !saving) void update(false);
  }}>
    <div className="flex flex-wrap items-center justify-between gap-x-3">
      <label htmlFor={id} className="text-sm font-medium text-slate-800">{label}</label>
      <PipApiKeyLink provider={provider} />
    </div>
    <input id={id} type="password" autoComplete="off" spellCheck={false} data-private="true" disabled={saving}
      value={key} onChange={event => setKey(event.target.value)} placeholder={configured ? 'Saved on this computer' : 'Paste API key'}
      className="mt-2 min-h-11 w-full min-w-0 rounded-xl border border-slate-300 px-3 text-sm" />
    <div className="mt-2 flex flex-wrap gap-2">
      <button type="submit" disabled={saving || !key.trim()} className="min-h-11 rounded-full bg-slate-900 px-4 text-sm font-medium text-white disabled:opacity-50">Save key</button>
      {configured && <button type="button" disabled={saving} onClick={() => void update(true)} className="min-h-11 rounded-full px-4 text-sm text-red-700">Remove key</button>}
    </div>
    {error && <p role="alert" className="mt-2 text-sm text-red-700">{error}</p>}
  </form>;
}
