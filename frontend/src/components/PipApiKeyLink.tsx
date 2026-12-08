import React from 'react';
import posthog from 'posthog-js';

const keyPages = {
  openai: { label: 'Get an OpenAI key', url: 'https://platform.openai.com/api-keys' },
  anthropic: { label: 'Get an Anthropic key', url: 'https://console.anthropic.com/settings/keys' },
  jev: { label: 'Get a Jev key', url: 'https://console.typesafe.ai/api-keys' },
};

export function PipApiKeyLink({ provider }: { provider: keyof typeof keyPages }) {
  const { label, url } = keyPages[provider];
  return <a href={url} target="_blank" rel="noopener noreferrer"
    className="inline-flex min-h-8 shrink-0 items-center rounded text-xs font-semibold text-red-700 underline underline-offset-2 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2"
    onClick={() => posthog.capture('pip_api_key_page_opened', { provider })}>{label}</a>;
}
