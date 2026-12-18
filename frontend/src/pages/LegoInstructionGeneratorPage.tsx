import { LegoDesignCallout } from '../components/LegoDesignCallout';
import React, { useEffect, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { FileBox, Upload } from 'lucide-react';
import posthog from 'posthog-js';
import { BrickBuilderWordmark } from '../components/BrickBuilderWordmark';
import { ProfileMenu } from '../components/ProfileMenu';
import { SEO } from '../components/SEO';
import { SiteFooter } from '../components/SiteFooter';
import { useAuth } from '../contexts/AuthContext';
import { useBilling } from '../contexts/BillingContext';
import { openGenerationSubscription, openGenerationCreditOffer } from '../utils/generationSubscription';
import { LDRAW_UPLOAD_ACCEPT, UploadLdrawApiService, validateLdrawFile } from '../services/uploadLdrawApi';

const path = '/lego-instruction-generator';
const url = 'https://brickbuilder.ai' + path;
const description = 'Generate step-by-step LEGO building instructions from a BrickLink Studio IO, LDR or MPD file. Pip checks the assembly order and AI writes directions for each step.';
const examples = ['Start with a dark gray 4 × 4 plate.', 'Center the red 2 × 2 brick on the plate.', 'Press the white 2 × 2 tile onto the brick.'];
const questions = [
  ['Which model files can I upload?', 'Use a BrickLink Studio .io file, an LDraw .ldr file, or a self-contained .mpd with its submodels included. Choose one connected build with up to 1,000 standard parts and a file size of up to 16 MB.'],
  ['How does the automatic LEGO instruction generator choose the steps?', 'Pip plans fresh steps from the connections between your pieces, even if your file already contains instructions. AI then writes a short direction for each step. Select “Generate anyway” to get suggested steps when Pip cannot confirm a connection. Check the order before building or printing.'],
  ['Where can I find my instructions?', 'When the build is ready, the 3D viewer opens the first step. Move forward one step at a time to see the new pieces and their placement. You can reopen the build from your dashboard.'],
];
const schema = [
  { '@context': 'https://schema.org', '@type': 'WebApplication', name: 'LEGO Instruction Generator',
    alternateName: 'AI LEGO Instruction Generator', url, description, applicationCategory: 'DesignApplication',
    operatingSystem: 'Web Browser', isAccessibleForFree: false },
  { '@context': 'https://schema.org', '@type': 'FAQPage', mainEntity: questions.map(([name, answer]) => ({
    '@type': 'Question', name, acceptedAnswer: { '@type': 'Answer', text: answer },
  })) },
];
const capture = (event: string, properties = {}) => posthog.capture(event, { page: path, ...properties });

function InstructionUpload() {
  const { user, session, loading: authLoading } = useAuth();
  const { account, featureAccess, retryAccess } = useBilling();
  const navigate = useNavigate();
  const [file, setFile] = useState<File | null>(null);
  const [error, setError] = useState('');
  const [allowApproximate, setAllowApproximate] = useState<boolean | null>(null);
  const [busy, setBusy] = useState(false);
  const [dragging, setDragging] = useState(false);
  const picker = useRef<HTMLInputElement>(null);
  const requestId = useRef('');
  const active = useRef<AbortController | null>(null);
  useEffect(() => () => active.current?.abort(), []);
  const select = (chosen: File | undefined, source: string) => {
    if (!chosen || active.current) return;
    try {
      validateLdrawFile(chosen);
      setFile(chosen);
      setAllowApproximate(null);
      requestId.current = crypto.randomUUID();
      setError('');
      capture('instruction_generator_file_selected', { source, input_format: chosen.name.split('.').pop()?.toLowerCase() });
    } catch (e) {
      setFile(null);
      setError(e instanceof Error ? e.message : 'Choose a supported model file.');
    }
  };
  const subscribed = account?.has_subscription && account.enabled && featureAccess === 'allowed';
  const availableCredits = (account?.monthly_remaining ?? 0) + (account?.apple_remaining ?? 0);
  const submit = async () => {
    if (active.current || authLoading) return;
    if (!session || !subscribed) {
      capture('instruction_generator_subscription_prompted');
      openGenerationSubscription();
      return;
    }
    if (availableCredits < 20) {
      capture('instruction_generator_credits_clicked');
      openGenerationCreditOffer();
      return;
    }
    if (!file || allowApproximate === null) return;
    const controller = new AbortController();
    active.current = controller;
    setBusy(true);
    setError('');
    capture('instruction_generator_submitted', { allow_approximate: allowApproximate });
    try {
      const { generation_id } = await UploadLdrawApiService.generateInstructions(file, requestId.current, session.access_token, controller.signal, allowApproximate);
      if (!controller.signal.aborted) {
        capture('generation_started', { input_type: 'ldraw', generation_id });
        navigate('/?id=' + encodeURIComponent(generation_id) + '&instructions=1&exact=1');
      }
    } catch (e) {
      if (!controller.signal.aborted) {
        setError(e instanceof Error ? e.message : 'Could not start the instruction generator.');
        capture('instruction_generator_failed');
      }
    } finally {
      active.current = null;
      if (!controller.signal.aborted) setBusy(false);
    }
  };
  const primary = 'mt-4 inline-flex min-h-12 w-full items-center justify-center rounded-xl bg-[#d9382f] px-5 py-3 font-semibold text-white hover:bg-[#bf3029] disabled:cursor-default disabled:opacity-55';
  return <section aria-label="Generate building instructions" className="rounded-3xl border border-slate-200 bg-white p-5 shadow-sm sm:p-7">
    <h2 className="text-xl font-bold">Upload your model</h2>
    <p className="mt-1 text-sm text-slate-600">Subscription required · 20 credits per model</p>
    <input ref={picker} type="file" aria-label="Model file" className="hidden" accept={LDRAW_UPLOAD_ACCEPT} disabled={busy}
      onChange={event => { select(event.target.files?.[0], 'picker'); event.target.value = ''; }} />
    <button type="button" disabled={busy} onClick={() => { capture('instruction_generator_picker_opened'); picker.current?.click(); }}
      onDragOver={event => { event.preventDefault(); setDragging(true); }} onDragLeave={() => setDragging(false)}
      onDrop={event => { event.preventDefault(); setDragging(false); select(event.dataTransfer.files[0], 'drop'); }}
      className={'mt-5 flex min-h-40 w-full flex-col items-center justify-center gap-2 rounded-2xl border-2 border-dashed px-4 text-center ' +
        (dragging ? 'border-red-400 bg-red-50' : 'border-slate-300 bg-slate-50 hover:border-red-300')}>
      {file ? <FileBox aria-hidden="true" className="text-red-600" /> : <Upload aria-hidden="true" className="text-red-600" />}
      <span className="max-w-full break-words font-semibold">{file?.name || 'Choose a file or drop it here'}</span>
      <span className="text-xs text-slate-600">{file ? 'Choose another file' : '.io, .ldr or .mpd · Up to 16 MB'}</span>
    </button>
    {file && <fieldset className="mt-4 space-y-2 text-sm text-slate-800" disabled={busy}>
      <legend className="font-semibold">If Pip can’t verify every connection</legend>
      {[true, false].map(allow => <label key={String(allow)} className="flex cursor-pointer items-start gap-3 rounded-xl bg-slate-50 p-3">
        <input type="radio" name="verification" value={String(allow)} className="mt-0.5 h-5 w-5 shrink-0 accent-red-600"
          checked={allowApproximate === allow} onChange={() => {
            setAllowApproximate(allow);
            capture('instruction_generator_generate_anyway_toggled', { enabled: allow });
          }} />
        <span><strong>{allow ? 'Generate anyway' : 'Stop and show the issue'}</strong>
          <span className="mt-1 block text-slate-600">{allow
            ? 'Get suggested steps for uncertain connections, common with Technic gears and chains. Review before building.'
            : 'Only generate instructions if all checks pass.'}</span>
        </span>
      </label>)}
    </fieldset>}
    {authLoading || (user && featureAccess === 'loading') ? <button className={primary} disabled>Checking subscription…</button>
      : user && featureAccess === 'unavailable' ? <button className={primary} onClick={() => { capture('instruction_generator_billing_retry'); void retryAccess(); }}>Retry subscription check</button>
      : <button type="button" className={primary} onClick={submit} disabled={busy || (subscribed && availableCredits >= 20 && (!file || allowApproximate === null))}>{busy ? 'Starting generation…' : 'Generate instructions · 20 credits'}</button>}
    {error && <p role="alert" className="mt-3 text-sm text-red-700">{error}</p>}
  </section>;
}

export default function LegoInstructionGeneratorPage() {
  return <div className="min-h-screen bg-white text-slate-900">
    <SEO title="LEGO Instruction Generator | AI Building Instructions for Studio & LDraw" description={description}
      keywords="AI LEGO instruction generator, automatic LEGO instruction generator, BrickLink Studio instructions, LDraw building instructions, MPD to LEGO instructions"
      url={url} structuredData={schema} />
    <div className="mx-auto max-w-6xl px-5 sm:px-8">
      <header className="flex items-center justify-between py-5">
        <Link to="/" onClick={() => capture('instruction_generator_home_clicked')} className="flex items-center gap-2"><img src="/brickbuilder-logo.PNG" alt="" width="32" height="32" /><BrickBuilderWordmark className="text-sm font-extrabold" /></Link>
        <ProfileMenu />
      </header>
      <main className="mx-auto max-w-5xl pb-14">
        <div className="grid items-center gap-8 py-8 sm:py-14 md:grid-cols-[1.15fr_1fr] md:gap-14">
          <div><h1 className="max-w-xl text-5xl font-extrabold leading-none tracking-tight sm:text-6xl">LEGO Instruction Generator</h1>
            <p className="mt-5 max-w-lg text-lg leading-relaxed text-slate-600">Turn your Studio or LDraw model into step-by-step building instructions. Pip checks the order of your pieces, and AI writes directions you can follow in 3D.</p>
          </div>
          <InstructionUpload />
        </div>
        <LegoDesignCallout page={path} />
        <section aria-label="Example building instructions">
          <h2 className="mb-4 text-2xl font-bold">Inside a set of instructions</h2>
          <ol className="grid gap-3 sm:grid-cols-3">{examples.map((example, index) => <li key={example} className="rounded-2xl bg-[#f3f5f7] p-5">
            <p className="text-sm font-bold text-slate-600">Step {index + 1}</p>
            <img className="mx-auto my-3 h-28 w-full object-contain" src={'/assets/instruction-generator/step-' + (index + 1) + '.webp'} alt="" width="348" height="227" />
            <p className="text-sm font-medium">{example}</p></li>)}</ol>
        </section>
        <section className="mt-12 max-w-3xl"><h2 className="text-2xl font-bold">Using the AI LEGO instruction generator</h2>
          {questions.map(([question, answer]) => <article key={question} className="mt-5"><h3 className="font-semibold">{question}</h3><p className="mt-1 leading-relaxed text-slate-600">{answer}</p></article>)}
        </section>
      </main>
      <SiteFooter designLinkAbove />
    </div>
  </div>;
}
