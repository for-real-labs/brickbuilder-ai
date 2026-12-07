import React, { lazy, Suspense, useEffect, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import posthog from 'posthog-js';
import { useBilling } from '../contexts/BillingContext';
import { openGenerationSubscription } from '../utils/generationSubscription';
import { GetGenerationApiService } from '../services/getGenerationApi';
import { LlmToBricksApiService } from '../services/llmToBricksApi';
import { useAuth } from '../contexts/AuthContext';
import { convertMeshToVoxels, submitVoxelGrid } from '../services/meshToVoxelsApi';
import { readVoxelFile, validateGrid } from '../utils/voxelGrid';
import { getGeneratedModelPath } from '../utils/generationRoutes';
import type { VoxelTool } from '../voxelTools';

const Editor = lazy(() => import('./VoxelViewer').then(module => ({ default: module.VoxelViewer })));
const BrickViewer = lazy(() => import('./ThreeLDRViewer').then(module => ({ default: module.ThreeLDRViewer })));
const primary = 'min-h-11 rounded-xl bg-red-600 px-5 py-2 font-semibold text-white hover:bg-red-700 disabled:opacity-50';
const secondary = 'min-h-11 rounded-xl border border-slate-300 bg-white px-4 py-2 font-semibold hover:bg-slate-50 disabled:opacity-50';

export function VoxelWorkbench({ tool }: { tool: VoxelTool }) {
  const { session } = useAuth();
  const { account, featureAccess } = useBilling();
  const navigate = useNavigate();
  const input = tool.input;
  const mesh = input === 'glb' || input === 'obj';
  const [result, setResult] = useState<{ id: string; content: string } | null>(null);
  const [editPrompt, setEditPrompt] = useState('');
  const [file, setFile] = useState<File | null>(null);
  const [source, setSource] = useState('');
  const [revision, setRevision] = useState(0);
  const [resolution, setResolution] = useState(32);
  const [format, setFormat] = useState<'vox' | 'xyzrgb'>('vox');
  const [progress, setProgress] = useState('');
  const [error, setError] = useState('');
  const grid = useRef<(() => string) | null>(null);
  const active = useRef(false);
  const polling = useRef<AbortController | null>(null);
  const mounted = useRef(false);
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; polling.current?.abort(); }; }, []);
  const track = (action: string) => posthog.capture('voxel_workspace_' + action, { page: tool.path, resolution, format });
  const run = async (action: string, label: string, execute: () => Promise<void>) => {
    if (active.current) return;
    active.current = true; setProgress(label); setError(''); track(action);
    try { await execute(); }
    catch (e) { if (mounted.current) setError(e instanceof Error ? e.message : 'Please try again.'); }
    finally { active.current = false; if (mounted.current) setProgress(''); }
  };
  const select = (chosen?: File) => {
    if (!chosen) return;
    void run('file_selected', 'Reading file…', async () => {
      if (mesh && (!chosen.name.toLowerCase().endsWith('.' + input) || !chosen.size || chosen.size > 50 * 1024 * 1024)) throw new Error('Choose a nonempty .' + input + ' file up to 50 MB.');
      const text = mesh ? '' : await readVoxelFile(chosen);
      if (mounted.current) { setFile(chosen); setSource(text); setRevision(value => value + 1); setResult(null); setEditPrompt(''); }
    });
  };
  const voxelize = () => {
    if (!file || !mesh) return;
    void run('voxelize', 'Voxelizing mesh…', async () => {
      const blob = await convertMeshToVoxels(file, input, 'xyzrgb', resolution, session?.access_token);
      const text = validateGrid(await blob.text());
      if (mounted.current) { setSource(text); setRevision(value => value + 1); setResult(null); setEditPrompt(''); }
    });
  };
  const output = (lego: boolean) => {
    void run(lego ? 'convert_to_lego' : 'export', lego ? 'Starting LEGO conversion…' : 'Preparing export…', async () => {
      const text = validateGrid(grid.current?.() ?? source);
      const name = file?.name.replace(/\.[^.]+$/, '') || 'voxels';
      if (lego) {
        const response = await submitVoxelGrid(text, name, 'lego', session?.access_token);
        const { generation_id } = await response.json();
        if (!generation_id) throw new Error('The conversion did not return a model.');
        if (!mounted.current) return;
        setProgress('Building your LEGO model…');
        polling.current = new AbortController();
        const model = await GetGenerationApiService.pollUntilComplete(generation_id, undefined, undefined, undefined, polling.current.signal);
        if (mounted.current) { setResult({ id: generation_id, content: model.ldr_content }); setEditPrompt(''); }
        return;
      }
      const blob = format === 'vox' ? await (await submitVoxelGrid(text, name, 'vox', session?.access_token)).blob() : new Blob([text], {type: 'text/plain'});
      if (!mounted.current) return;
      const link = document.createElement('a');
      link.href = URL.createObjectURL(blob); link.download = name + '.' + format; link.click();
      window.setTimeout(() => URL.revokeObjectURL(link.href), 1000);
    });
  };
  return <section aria-label="Voxel workspace" className="mt-6 space-y-4 rounded-2xl border border-slate-200 bg-white p-4 text-left shadow-sm sm:p-6">
    <label className="block font-semibold">Upload {mesh ? input.toUpperCase() : 'a VOX or XYZRGB file'}
      <input type="file" accept={mesh ? '.' + input : '.vox,.xyzrgb'} disabled={!!progress}
        className="mt-2 block w-full min-w-0 text-sm file:mr-3 file:rounded-lg file:border-0 file:bg-slate-100 file:px-4 file:py-3 file:font-semibold"
        onChange={e => { select(e.target.files?.[0]); e.target.value = ''; }} /></label>
    {file && <p className="break-all text-sm text-slate-600">{file.name}</p>}
    {mesh && <div className="flex flex-wrap items-end gap-4">
      <label className="min-w-40 flex-1 text-sm font-semibold">Voxel resolution · {resolution}
        <input type="range" className="mt-2 block w-full accent-red-600" min="8" max="64" value={resolution} disabled={!!progress}
          onChange={e => setResolution(Number(e.target.value))} onPointerUp={() => track('resolution_changed')} onKeyUp={() => track('resolution_changed')}/></label>
      <button className={primary} disabled={!file || !!progress} onClick={voxelize}>Voxelize {input.toUpperCase()}</button></div>}
    {source && <>
      <div className="relative h-[65vh] min-h-96 overflow-hidden rounded-xl bg-slate-100">
        <Suspense fallback={<p role="status">Loading voxel editor…</p>}><Editor key={revision} cubes xyzrgbContent={source} readGridRef={grid} /></Suspense>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <label className="text-sm">File format <select className={secondary} value={format} onChange={e => { setFormat(e.target.value as typeof format); track('format_selected'); }}><option value="vox">.vox</option><option value="xyzrgb">.xyzrgb</option></select></label>
        <button className={secondary} disabled={!!progress} onClick={() => output(false)}>Export</button>
        <button className={primary} disabled={!!progress} onClick={() => output(true)}>Convert to LEGO</button>
      </div>
    </>}
    {result && <section aria-label="LEGO result" className="space-y-3 border-t border-slate-200 pt-5">
      <h2 className="text-xl font-bold">Your LEGO build</h2>
      <div className="h-80 overflow-hidden rounded-xl"><Suspense fallback={<p>Loading brick preview…</p>}><BrickViewer modelContent={result.content} generationId={result.id} showModelControls={false} /></Suspense></div>
      <Link className="font-semibold text-red-700 underline" target="_blank" rel="noopener" to={getGeneratedModelPath(result.id, true)} onClick={() => track('open_build')}>Open build and parts list</Link>
      <form className="space-y-2" onSubmit={e => {
        e.preventDefault();
        if (!session || !account?.has_subscription || featureAccess !== 'allowed') { track('edit_subscription'); openGenerationSubscription(); return; }
        void run('ai_edit', 'Starting AI edit…', async () => {
          const edit = await LlmToBricksApiService.generate({ sourceGenerationId: result.id, prompt: editPrompt.trim() }, session.access_token);
          if (mounted.current) navigate(getGeneratedModelPath(edit.generation_id, true));
        });
      }}>
        <label className="block font-semibold">Edit your LEGO build with AI
          <input value={editPrompt} maxLength={2000} onChange={e => setEditPrompt(e.target.value)} placeholder="Describe a change to your build" className="mt-2 block w-full rounded-lg border border-slate-300 px-3 py-2 font-normal" /></label>
        <button className={secondary} disabled={!editPrompt.trim() || !!progress}>Apply AI edit</button>
      </form>
    </section>}
    {progress && <p role="status">{progress}</p>}
    {error && <p role="alert" className="text-red-700">{error}</p>}
  </section>;
}
