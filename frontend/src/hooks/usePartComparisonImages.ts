import { useEffect, useMemo, useState } from 'react';
import { gunzipSync, strFromU8 } from 'fflate';
import { useInstructionPartImages } from '../components/InstructionPartImages';
import { authenticatedApiFetch } from '../services/apiFetch';
import { BUILDER_API_BASE_URL } from '../services/pipAgentApi';

const definitions = new Map<string, string>();

async function loadPart(id: string, signal: AbortSignal) {
  const cached = definitions.get(id);
  if (cached) return cached;
  if (!/^[a-z0-9][a-z0-9_-]{0,79}$/.test(id)) return '';

  let content = '';
  const asset = await fetch(`/assets/generation-parts/${id}.mpd.gz`, { signal });
  if (asset.ok && !asset.headers.get('content-type')?.includes('text/html')) {
    const bytes = new Uint8Array(await asset.arrayBuffer());
    content = strFromU8(bytes[0] === 0x1f && bytes[1] === 0x8b ? gunzipSync(bytes) : bytes);
  }
  if (!content) {
    const packed = await authenticatedApiFetch(`${BUILDER_API_BASE_URL}/partToMpd`, {
      method: 'POST', signal, headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ part_number: id, color: 16 }),
    });
    if (!packed.ok) return '';
    const body = await packed.json();
    content = typeof body.mpd_content === 'string' ? body.mpd_content : '';
  }
  if (content && !signal.aborted) {
    if (definitions.size >= 50) definitions.delete(definitions.keys().next().value!);
    definitions.set(id, content);
  }
  return content;
}

export function usePartComparisonImages(parts: { filename: string; colorCode: number }[], active: boolean) {
  const key = [...new Set(parts.map(part => part.filename.replace(/\.dat$/, '')))].sort().join(',');
  const [packed, setPacked] = useState({ key: '', files: [] as string[] });
  useEffect(() => {
    if (!active || !key) return;
    const controller = new AbortController();
    const ids = key.split(',');
    const files: string[] = [];
    let index = 0;
    const workers = Array.from({ length: Math.min(4, ids.length) }, async () => {
      while (!controller.signal.aborted && index < ids.length) {
        const position = index++;
        files[position] = await loadPart(ids[position], controller.signal).catch(() => '');
      }
    });
    void Promise.all(workers).then(() => {
      if (!controller.signal.aborted) setPacked({ key, files });
    });
    return () => controller.abort();
  }, [active, key]);

  const source = useMemo(() => {
    const files = new Map<string, string>();
    const colors = new Set<string>();
    for (const packedPart of packed.files) {
      for (const color of packedPart.match(/^0 !COLOUR .+$/gm) ?? []) colors.add(color);
      for (const section of packedPart.split(/(?=^0 FILE )/gm)) {
        const filename = section.match(/^0 FILE (.+)/)?.[1].trim().toLowerCase();
        if (filename) files.set(filename, section);
      }
    }
    return { header: [...colors].join('\n'), files: [...files.values()].join('\n') };
  }, [packed.files]);
  return useInstructionPartImages(parts, source.header, source.files, active && packed.key === key);
}
