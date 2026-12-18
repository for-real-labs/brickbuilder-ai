import { authenticatedApiFetch } from '../services/apiFetch';
import { BUILDER_API_BASE_URL } from '../services/pipAgentApi';
import type { Artwork, Revision } from './design';

async function revisions(path = '', init?: RequestInit) {
  const res = await authenticatedApiFetch(
    BUILDER_API_BASE_URL + '/minifig/revisions' + path,
    init
  );
  if (!res.ok)
    throw new Error('Could not access your saved revisions. Please try again.');
  return res.json();
}
export async function accountHistory(): Promise<Revision[]> {
  const list = await revisions();
  return list
    .reverse()
    .map(
      (r: {
        id: string;
        parent: string | null;
        title: string;
        created_at: string;
      }) => ({
        id: r.id,
        parent: r.parent,
        title: r.title,
        time: Date.parse(r.created_at),
        artwork: {},
      })
    );
}
export async function accountArt(id: string): Promise<Artwork> {
  return (await revisions('/' + encodeURIComponent(id))).artwork;
}
export async function saveManual(row: Revision) {
  await revisions('', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(row),
  });
}
