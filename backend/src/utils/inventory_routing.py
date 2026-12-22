"""Resolve stock for new Pip builds and keep user choices distinct from inferred sources."""
import asyncio
import re
from collections import Counter
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, Field

from .auth import require_account_mfa
from .database import execute_query
from .lego_sets import CATALOG_TABLE, set_inventory
from .parts_inventory import InventoryPart, PartsInventory
from .saved_parts_inventory import load_owned_parts_list


class InventorySource(BaseModel):
    kind: Literal['set', 'saved_list', 'upload', 'order']
    name: str = Field(min_length=1, max_length=200)
    copies: int = Field(default=1, ge=1, le=100000, strict=True)
    set_num: str | None = Field(default=None, pattern=r'^[a-zA-Z0-9_-]{1,40}$')
    list_id: UUID | None = None


def describe(inventory, list_id=None, copies=1):
    number = re.search(r'\(([\w-]+)\)$', inventory.name) if inventory.source == 'set' else None
    return InventorySource(kind='saved_list' if list_id else inventory.source, name=inventory.name,
                           list_id=list_id, copies=copies, set_num=number[1] if number else None)


def design_fields(selected, used=None):
    def fields(prefix, sources):
        return {prefix + '_design_mode': 'existing_parts' if sources else 'regular',
                prefix + '_inventory_sources': [s.model_dump(mode='json', exclude_none=True) for s in sources]}
    return {**fields('selected', selected), **(fields('pip', used) if used is not None else {})}


WORDS = 'one two three four five six seven eight nine ten eleven twelve'.split()
COUNT = r'(\d{1,3}|' + '|'.join(WORDS) + ')'
QUANTITY = re.compile(r'\b' + COUNT + r'\s*(?:[x×]|(?:full |complete )?(?:copies|sets|kits)(?: of)?|of (?:them|these|those))\b', re.I)
NUMBER = re.compile(r'(?<![\w-])(?:#\s*i?)?(\d{3,7}(?:-\d{1,3})?)(?![\w-]|\s*(?:lego\s+)?(?:pieces?|parts?|bricks?|studs?|mm|cm|pcs)\b)', re.I)
LIST = re.compile(r'\b(?:(?:my|saved|account)\s+(?:[\w-]+\s+){0,5}lists?|parts?\s*lists?)\b', re.I)
SET = re.compile(r'\b(?:sets?|rebrickable)\b|\blego\s+\d{4,7}\b|#\s*i?\d', re.I)
NEGATIVE = re.compile(r"\b(?:don['’]t use|do not use|without|ignore|instead of|inspired by|unrestricted)\b", re.I)


def copies(text, start, single):
    before = text[max(0, start-65):start]
    match = re.search(r'\b' + COUNT + r'\s*(?:[x×]\s*|(?:full |complete )?(?:copies|sets|kits)\s+(?:of\s+)?)?(?:of |the |lego |set |#)*$', before, re.I)
    if not match:
        match = re.match(r'(?:#\s*i?)?\d{3,7}(?:-\d{1,3})?\s*[x×]\s*' + COUNT + r'\b', text[start:], re.I)
    if not match and single:
        match = QUANTITY.search(text)
    if not match:
        return 1
    token = match[1].lower()
    if token.isdigit() and int(token) == 0:
        raise HTTPException(422, 'Choose at least one copy of each set.')
    return int(token) if token.isdigit() else WORDS.index(token) + 1


def named_matches(prompt, rows):
    # Prefer "Medieval Horse Knight Castle" over a nested "Castle".
    matches = []
    for row in sorted(rows, key=lambda row: -len(row['name'])):
        match = re.search(r'(?<!\w)' + re.escape(row['name']) + r'(?!\w)', prompt, re.I)
        if not match or any(start < match.end() and end > match.start() and end - start > len(row['name'])
                            for start, end, _ in matches):
            continue
        matches.append((*match.span(), row))
    matches.sort(key=lambda item: item[0])
    if any(left[1] > right[0] for left, right in zip(matches, matches[1:])):
        return []  # multiple editions or lists with the same name
    return [(start, row) for start, _, row in matches]


async def set_matches(storage, prompt):
    numbers = list(NUMBER.finditer(prompt))
    if not SET.search(prompt) and not re.search(r'\b(?:use|using|from|have|own)\s+\d{4,7}\b', prompt, re.I):
        return []
    if numbers:
        return [(m.start(), m[1] if '-' in m[1] else m[1] + '-1') for m in numbers]
    if not re.search(r'\bsets?\b', prompt, re.I) or not hasattr(storage.client, 'rpc'):
        return []
    rows = (await execute_query(storage.client.rpc('match_lego_set_names', {'brief': prompt}))).data
    return [(start, row['set_num']) for start, row in named_matches(prompt, rows)
            if len(row['name'].split()) >= 2 or re.search(r'\b' + re.escape(row['name']) + r' set\b', prompt, re.I)]


async def list_matches(client, prompt, auth):
    if not (auth.get('authenticated') and auth.get('user_id')) or auth.get('is_anonymous') or auth.get('is_developer'):
        return []
    await require_account_mfa(auth, required=True)
    rows = (await execute_query(client.table('saved_parts_lists').select('id,name')
                                .eq('owner_id', auth['user_id']).limit(501))).data
    if len(rows) > 500:
        return []
    matches = named_matches(prompt, rows)
    generic = re.search(r'\bmy (?:saved )?(?:parts? )?list\b(?=\s*(?:$|[.,!?]|(?:to|for|and|from|in|on|only|with)\b))',
                        prompt, re.I)
    if generic and not matches and len(rows) == 1:
        return [(generic.start(), rows[0])]
    return matches


async def infer_inventory(storage, prompt, auth):
    if not prompt or len(prompt) > 4000 or NEGATIVE.search(prompt):
        return None, []
    wants_list = LIST.search(prompt)
    sets = await set_matches(storage, prompt)
    lists = await list_matches(storage.client, prompt, auth) if wants_list else []
    size = len(sets) + len(lists)
    if not 1 <= size <= 12 or (wants_list and not lists) or (SET.search(prompt) and not sets):
        return None, []
    inputs = []
    if sets:
        rows = (await execute_query(storage.client.table(CATALOG_TABLE).select('*')
                                    .in_('set_num', [number for _, number in sets]))).data
        catalog = {row['set_num']: row for row in rows}
        for start, number in sets:
            if number not in catalog:
                return None, []
            try:
                result = await asyncio.to_thread(set_inventory, catalog[number])
            except ValueError:
                return None, []
            inputs.append((PartsInventory.model_validate(result['inventory']), None, start))
    for start, row in lists:
        snapshot = await load_owned_parts_list(storage, UUID(row['id']), auth)
        inputs.append((snapshot.inventory, snapshot.saved_list.id, start))
    counts = Counter()
    sources = []
    for inventory, list_id, start in inputs:
        count = copies(prompt, start, size == 1)
        sources.append(describe(inventory, list_id, count))
        for part in inventory.parts:
            counts[part.part_id, part.color_id] += count * part.quantity
    try:
        combined = PartsInventory(name=inputs[0][0].name if size == 1 else 'Combined parts',
                                  source=inputs[0][0].source if size == 1 else 'upload',
                                  parts=[InventoryPart(part_id=p, color_id=c, quantity=q) for (p, c), q in counts.items()])
    except ValueError as exc:
        raise HTTPException(422, 'Check the number of copies and the size of your combined parts list.') from exc
    return combined, sources
