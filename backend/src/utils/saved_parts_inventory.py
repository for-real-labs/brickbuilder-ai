"""Store the exact set inventory with its generation and reload it for owner edits."""
import asyncio
import json
from dataclasses import dataclass
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, Field, ValidationError

from .auth import require_account_mfa
from .database import execute_query
from .parts_inventory import PartsInventory
from .storage_upload import upload_artifact


class SavedListReference(BaseModel):
    id: UUID
    revision: int = Field(ge=1)


@dataclass(frozen=True)
class InventorySnapshot:
    inventory: PartsInventory
    saved_list: SavedListReference | None = None


async def load_owned_parts_list(storage, list_id: UUID, identity: dict) -> InventorySnapshot:
    owner = identity.get('user_id')
    if not owner or not identity.get('authenticated') or identity.get('is_anonymous') or identity.get('is_developer'):
        raise HTTPException(401, 'Sign in to use a saved parts list.')
    # The service client bypasses RLS. Apply the same MFA requirement and owner filter as the table policy.
    await require_account_mfa(identity, required=True)
    try:
        result = await execute_query(storage.client.table('saved_parts_lists').select('name,parts,revision')
                                     .eq('id', str(list_id)).eq('owner_id', owner).limit(1))
    except Exception as exc:
        raise HTTPException(503, 'Could not load the saved parts list. Try again.') from exc
    if not result.data:
        raise HTTPException(409, 'The saved parts list is unavailable. Choose another parts list to continue.')
    row = result.data[0]
    try:
        return InventorySnapshot(PartsInventory(name=row['name'], parts=row['parts']),
                                 SavedListReference(id=list_id, revision=row['revision']))
    except (KeyError, ValidationError) as exc:
        raise HTTPException(409, 'The saved parts list is unavailable. Choose another parts list to continue.') from exc


async def save_inventory(storage, generation_id: str, inventory: PartsInventory | None, *,
                         saved_list: SavedListReference | None = None):
    if inventory is None:
        return
    try:
        bucket = storage.client.storage.from_('generation-output')
        data = inventory.model_dump(mode='json')
        if saved_list is not None:
            data['saved_list'] = saved_list.model_dump(mode='json')
        await upload_artifact(bucket, path=f'{generation_id}/parts-inventory.json',
                              file=json.dumps(data, separators=(',', ':')).encode(), content_type='application/json')
        await asyncio.to_thread(lambda: storage.client.table('generations').update({
            'has_parts_inventory': True
        }).eq('id', generation_id).execute())
    except Exception:
        message = 'Could not save the parts inventory. Please try again.'
        await storage.update_status(generation_id, 'failed', message)
        raise HTTPException(503, message) from None


async def load_inventory_snapshot(storage, artifact_id: str) -> InventorySnapshot:
    try:
        bucket = storage.client.storage.from_('generation-output')
        data = await asyncio.to_thread(bucket.download, f'{artifact_id}/parts-inventory.json')
        if len(data) > 2 * 1024 * 1024:
            raise ValueError('Oversized inventory')
        payload = json.loads(data)
        reference = payload.pop('saved_list', None)
        saved_list = SavedListReference.model_validate(reference) if reference is not None else None
        return InventorySnapshot(PartsInventory.model_validate(payload), saved_list)
    except Exception:
        raise HTTPException(409, 'The original parts inventory is unavailable. Upload it again to start a new build.') from None


async def load_inventory(storage, artifact_id: str) -> PartsInventory:
    return (await load_inventory_snapshot(storage, artifact_id)).inventory
