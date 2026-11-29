"""Exercise the restored complete workflow with real construction and rendering."""
import asyncio
import io
import json
import logging
import os
import tempfile
import uuid
import zipfile
from pathlib import Path

import httpx
from fastapi import HTTPException
from litellm.types.utils import ChatCompletionDeltaToolCall, Delta, Function, ModelResponseStream, StreamingChoices, Usage

logging.disable(logging.WARNING)
root = Path(tempfile.mkdtemp(prefix='nova-standard-runtime-'))
root.chmod(0o755)
os.environ.update(LDRAW_NOVA_DATA_DIR=str(root / 'data'), LDRAW_NOVA_WEB_CONFIG_DIR=str(root / 'config'),
                  NOVA_PARTS_CATALOG='none', NOVA_SERVICE_TOKEN='smoke-local-only')
import agent
import llm_config
import main
import model_discovery
import parts_policy
import tools
import sandbox
os.environ['LDRAW_NOVA_AGENT_USER'] = sandbox.AGENT_USER
from store import get_store
from brickbuilder_integration.cost_limits import current_usage_id

async def offline(*args, **kwargs):
    raise RuntimeError('Offline smoke test')
model_discovery._fetch_json = offline
calls = []
responses = [
    ('check_assembly', {'path': 'output/disconnected.mpd'}),
    ('run_toolkit', {'arguments': ['build', 'output/plan.json', '--output', 'output/model.mpd', '--report', 'output/build.json']}),
    ('check_assembly', {'path': 'output/model.mpd'}),
    ('publish_model', {'path': 'output/model.mpd'}),
    ('view_image', {}),
    (None, 'Visual review complete. Done.'),
]

async def provider(**kwargs):
    name, body = responses[len(calls)]
    if name == 'view_image':
        body = {'path': str(next((root / 'data/output').rglob('publication/*/home.png')))}
    calls.append(kwargs)
    delta = Delta(tool_calls=[ChatCompletionDeltaToolCall(index=0, id='call-' + str(len(calls)), type='function',
        function=Function(name=name, arguments=json.dumps(body)))]) if name else Delta(content=body)
    async def stream():
        yield ModelResponseStream(id='smoke', model='fake', choices=[StreamingChoices(index=0, delta=delta)])
        yield ModelResponseStream(id='smoke', model='fake', choices=[], usage=Usage(prompt_tokens=100, completion_tokens=10, total_tokens=110))
    return stream()
agent.litellm.acompletion = provider
# Install the normal cost guard around the scripted provider.
from brickbuilder_integration import gateway, worker

async def run():
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=gateway.app), base_url='http://nova',
        headers={'Authorization': 'Bearer smoke-local-only', 'X-Nova-Tenant': 'a' * 64}) as client:
        runtime = (await client.get('/integration/runtime')).json()
        assert runtime == worker.runtime()
        assert 'preview_build_version' not in runtime and 'build_review_version' not in runtime
        assert runtime['instruction_plan_version'] == 5 and runtime['instruction_publication_version'] == 3
        assert runtime['generation_cost_limit_usd'] == 20 and runtime['parts_catalog_version'] == 1
    store = get_store()
    entry = llm_config.create({'litellm_params': {'model': 'openai/gpt-5.5', 'api_key': 'smoke-fake-key'},
                              'capabilities': {'tools': True, 'vision': True}})
    chat = store.create_chat(llm_model_id=entry['id'])
    work = store.work_dir(chat['id'])
    plan = {'version': 1, 'author': 'Runtime test', 'sections': [{'name': 'model.ldr', 'description': 'Stacked bricks', 'steps': [
        [{'id': 'base', 'purpose': 'Foundation', 'ref': '3001.dat', 'colour': 4, 'at': [0, 0, 0]}],
        [{'id': 'top', 'purpose': 'Upper brick', 'ref': '3001.dat', 'colour': 4, 'on': 'base'}],
    ]}]}
    (work / 'disconnected.mpd').write_text('0 FILE model.ldr\n0 Repair regression\n'
        '1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n'
        '1 4 400 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n')
    (work / 'plan.json').write_text(json.dumps(plan))
    parts_policy.policy.configure(store, chat['id'], 'part_id,color_id,max_quantity\n3001,4,2\n')
    generation = uuid.uuid4()
    token = current_usage_id.set(str(generation))
    try:
        await main.chats_send(chat['id'], main.NewMessage(text='Build stacked bricks', llm_model_id=entry['id'],
            options={'mode': 'agent', 'permissions': 'full', 'build_mode': 'preview'}))
    finally:
        current_usage_id.reset(token)
    await agent._runs[chat['id']].task
    messages = store.messages(chat['id'])
    assert not any(m.get('_error') for m in messages), messages
    assert messages[-1]['content'] == 'Visual review complete. Done.' and len(calls) == len(responses)
    assert 'PREVIEW WORKFLOW OVERRIDE' not in calls[0]['messages'][0]['content']
    failed, repaired = [json.loads(m['content']) for m in messages if m.get('name') == 'check_assembly']
    assert failed['passed'] is False and failed['group_count'] == 2
    assert repaired['passed'] is True
    publication = json.loads(next(m['content'] for m in messages if m.get('name') == 'publish_model'))
    assert publication['checks_passed'] and publication['validation'] and publication['preview'] and publication['bom']
    assert json.loads((work / 'build.json').read_text())['geometry']['complete']
    assert any(m.get('_images_for_llm') for m in messages)
    [model] = store.models(chat['id'])
    data = await asyncio.to_thread(worker.export_sources, chat['id'], model['id'])
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        assert archive.read('model.mpd') == (work / 'model.mpd').read_bytes()
        assert archive.read('preview.png') and archive.read('nova-bom.csv')
        display = archive.read('model.ldr').decode()
        assert len([line for line in display.splitlines() if line.startswith('1 ')]) == 2
        assert 'export-mode.json' not in archive.namelist()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=gateway.app), base_url='http://nova',
        headers={'Authorization': 'Bearer smoke-local-only', 'X-Nova-Tenant': 'a' * 64}) as client:
        response = await client.post('/integration/instructions', content=(work / 'model.mpd').read_bytes())
        assert response.status_code == 200, response.text
        assert b'0 STEP' in response.content
        def placement(x, y, z, ref):
            return f'1 4 {x} {y} {z} 1 0 0 0 1 0 0 0 1 {ref}\n'
        source = '0 FILE main.ldr\n' + placement(0, 0, 0, '3031.dat') + '0 STEP\n'
        source += ''.join(placement(x, -8, z, '3024.dat') for z in (-30, -10, 10) for x in (-30, -10, 10, 30))
        response = await client.post('/integration/instructions', content=source.encode())
        assert response.status_code == 200, response.text
        counts = [sum(line.startswith('1 ') for line in step.splitlines()) for step in response.text.split('0 STEP')]
        assert [count for count in counts if count] == [1, 5, 5, 2], counts
        # The cover is reachable through a side wall, but must wait until the
        # axle mount is seated on the base instead of enclosing its empty slot.
        source = '0 FILE main.ldr\n' + placement(0, 0, 0, '3031.dat')
        source += placement(0, -24, 10, '3004.dat')
        cover = placement(0, -32, 0, '3031.dat')
        mount = placement(0, -24, -10, '32064a.dat')
        source += cover + mount
        response = await client.post('/integration/instructions', content=source.encode())
        assert response.status_code == 200, response.text
        assert response.text.index(mount.strip()) < response.text.index(cover.strip())
        assert sum(line.startswith('1 ') for line in response.text.splitlines()) == 4
        # An overhanging brick and the plate on its underside are built together.
        # Exercise real stud metadata, export grouping and the public marker.
        foundation = placement(0, 0, 0, '3001.dat')
        bridge = placement(40, -24, 0, '3001.dat')
        foot = placement(70, 0, 10, '3024.dat')
        response = await client.post('/integration/instructions',
            content=('0 FILE main.ldr\n' + foundation + bridge + foot).encode())
        assert response.status_code == 200, response.text
        assembly_steps = response.text.split('0 STEP')
        assert 'BUILD_TOGETHER' not in assembly_steps[0]
        assert '0 !BRICKBUILDER BUILD_TOGETHER' in assembly_steps[1]
        assert bridge.strip() in assembly_steps[1] and foot.strip() in assembly_steps[1]
        assert sum(line.startswith('1 ') for line in response.text.splitlines()) == 3
        # Two separate bottom plates must be seated on a baseplate before the
        # bridge connects them, rather than inserted underneath it afterward.
        left = placement(-20, -8, 0, '3024.dat')
        right = placement(20, -8, 0, '3024.dat')
        bridge = placement(0, -16, 0, '3623.dat')
        response = await client.post('/integration/instructions',
            content=('0 FILE main.ldr\n' + left + bridge + right).encode())
        assert response.status_code == 200, response.text
        assert response.text.index(right.strip()) < response.text.index(bridge.strip())
        assert 'BUILD_TOGETHER' not in response.text
        # A tile spans two sideways plates. Each underlying bracket also seats vertically.
        brackets = [placement(x, -24, 0, '87087.dat') for x in (-10, 10)]
        plates = [f'1 4 {x} -14 -18 1 0 0 0 0 -1 0 1 0 3024.dat\n' for x in (-10, 10)]
        tile = '1 4 0 -14 -26 1 0 0 0 0 -1 0 1 0 3069b.dat\n'
        source = ('0 FILE main.ldr\n' + placement(0, 0, 0, '3023.dat')
                  + brackets[0] + plates[0] + tile + plates[1] + brackets[1])
        response = await client.post('/integration/instructions', content=source.encode())
        assert response.status_code == 200, response.text
        steps = {line: step for step, chunk in enumerate(response.text.split('0 STEP')) for line in chunk.splitlines()}
        for bracket, plate in zip(brackets, plates):
            assert steps[bracket.strip()] < steps[plate.strip()] < steps[tile.strip()]
        disconnected = '0 FILE main.ldr\n' + placement(0, 0, 0, '3001.dat') + placement(400, 0, 0, '3001.dat')
        response = await client.post('/integration/instructions', content=disconnected.encode())
        assert response.status_code == 422 and 'Repair disconnected' in response.text
    # Check the publication gate with the actual parts library.
    from brickbuilder_integration.instruction_policy import review_instructions, TOOLKIT_ROOT
    import settings
    header = '0 FILE main.ldr\n0 Collision regression\n0 Name: main.ldr\n0 Author: Runtime test\n0 !LDRAW_ORG Model\n'
    regressions = [
        '1 85 -30 -96 30 0 0 1 0 1 0 -1 0 0 27925.dat\n'
        '1 85 -10 -96 30 0 0 1 0 1 0 -1 0 0 27925.dat\n',
        '1 323 -40 -120 50 1 0 0 0 1 0 0 0 1 22885.dat\n'
        '1 322 -30 -88 20 1 0 0 0 1 0 0 0 1 3021.dat\n',
        '1 0 -60 -416 40 0 0 1 0 1 0 -1 0 0 4079.dat\n'
        '1 0 -40 -416 80 -1 0 0 0 1 0 0 0 -1 4079.dat\n',
        '1 226 -50 -526 -96 1 0 0 0 0 -1 0 1 0 3960.dat\n'
        '1 78 0 -512 -100 1 0 0 0 1 0 0 0 1 4740.dat\n',
        placement(0, 0, 0, '4079.dat') + placement(0, -30, 27, '3062b.dat'),
    ]
    for placements in regressions:
        feedback = await asyncio.to_thread(review_instructions, (header + placements).encode(), TOOLKIT_ROOT, settings.LDRAW_DIR)
        assert feedback['passed'] is False, feedback
        assert any(d['code'] == 'assembly.material_overlap' for d in feedback['diagnostics']), feedback
    row = (header + placement(0, 0, 0, '3020.dat') + placement(-20, -8, 0, '4079.dat')
           + placement(20, -8, 0, '4079.dat'))
    feedback = await asyncio.to_thread(review_instructions, row.encode(), TOOLKIT_ROOT, settings.LDRAW_DIR)
    assert feedback['passed'] is True, feedback
    shaft = '1 0 0 0 0 1 0 0 0 1 0 0 0 1 44294.dat\n'
    def sprocket(y):
        return f'1 0 0 {y} 0 0 0 1 0 1 0 -1 0 0 57519.dat\n'
    bearing = '1 14 30 -10 0 0 0 1 0 1 0 -1 0 0 3703.dat\n'
    for offset, expected in [(0, True), (12, False)]:
        source = (header + shaft + sprocket(offset) + bearing).encode()
        feedback = await asyncio.to_thread(review_instructions, source, TOOLKIT_ROOT, settings.LDRAW_DIR)
        assert feedback['passed'] is expected, feedback
    assert len(worker.generation_usage(chat['id'], generation)['calls']) == len(responses)
    # Historical preview metadata survives the rollback, but cannot be
    # exported through the restored complete-generation contract.
    legacy = {**model, 'id': 'legacy-preview', 'validation_status': 'preview'}
    with (store.chat_dir(chat['id']) / 'models.jsonl').open('a') as history:
        history.write(json.dumps(legacy) + '\n')
    try:
        worker.export_sources(chat['id'], legacy['id'])
    except HTTPException as exc:
        assert exc.status_code == 409
    else:
        raise AssertionError('An old unchecked preview was exported as a complete generation')
    print('Standard runtime: full build/geometry, publication render/BOM, visual review, final response, source export, instructions and usage: PASS', flush=True)

asyncio.run(run())
