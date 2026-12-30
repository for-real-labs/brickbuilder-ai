import asyncio
import io
from pathlib import Path
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from fastapi import HTTPException, UploadFile
from pip_agent.ldraw import default_library_dir
from src.requests import generateInstructions as endpoint
from src.utils import instruction_generator as generator
from src.utils.ldraw_upload import normalize_ldraw_upload
from src.utils.pip_source_model import read_source_build

BRICK = '1 4 0 0 0 1 0 0 0 1 0 0 0 1 3003.dat'
STACK = ('0 FILE stack.mpd\n1 15 0 -24 0 1 0 0 0 1 0 0 0 1 top.ldr\n' + BRICK +
         '\n0 FILE top.ldr\n' + BRICK.replace('1 4', '1 16') + '\n')
IDENTITY = {'user_id': str(uuid4()), 'authenticated': True}


@pytest.mark.parametrize('name,expected', [('brick.io', 1), ('stack.MPD', 2), ('brick.LDR', 1)])
def test_imports_each_format_as_fixed_placements(name, expected):
    data = ((Path(__file__).parent / 'fixtures/studio-brick.io').read_bytes() if name.endswith('.io')
            else STACK.encode() if name.endswith('.MPD') else BRICK.encode())
    build = read_source_build(normalize_ldraw_upload(name, data), 1000, instruction_upload=True)
    assert len(build.placements) == expected
    if expected == 2:
        assert build.placements[0].color == 15
        assert build.placements[0].position == (0, -24, 0)


@pytest.mark.skipif(not (default_library_dir() / 'parts/3003.dat').is_file(), reason='Requires LDraw library')
def test_planner_reorders_the_uploaded_geometry_and_preserves_it():
    ldraw, steps = generator.plan_instructions(STACK, 'Stack')
    assert [step[0]['color'] for step in steps] == ['Red', 'White']
    with_text = generator.add_directions(ldraw, ['Start with red.', 'Add white.'])
    assert with_text.count('0 STEP') == 2
    assert generator.add_directions('0 Model 0 STEP Tower\n' + ldraw, ['One.', 'Two.']).startswith('0 Model 0 STEP Tower')
    assert [line for line in with_text.splitlines() if line.startswith('1 ')] == [
        BRICK, BRICK.replace('1 4 0 0', '1 15 0 -24')]


@pytest.mark.skipif(not (default_library_dir() / 'parts/3003.dat').is_file(), reason='Requires LDraw library')
def test_replans_an_ldr_with_existing_steps_and_directions():
    middle = BRICK.replace('1 4 0 0', '1 15 0 -24')
    top = BRICK.replace('1 4 0 0', '1 1 0 -48')
    source = '\n'.join([top, middle, '0 !BRICKBUILDER DIRECTION Start at the roof.', '0 STEP', BRICK])
    content = normalize_ldraw_upload('tower.ldr', source.encode())
    result, steps = generator.plan_instructions(content, 'Tower')
    assert [line for line in result.splitlines() if line.startswith('1 ')] == [BRICK, middle, top]
    assert [len(step) for step in steps] == [1, 1, 1]
    assert 'Start at the roof.' not in result


def test_caption_count_and_untrusted_text_cannot_change_geometry(monkeypatch):
    provider = AsyncMock(return_value={'output': [{'content': [{'type': 'output_text',
        'text': '{"directions":["One.\\n0 STEP"]}'}]}], 'usage': {'input_tokens': 5, 'output_tokens': 4}})
    monkeypatch.setattr(generator, 'post_json', provider)
    with pytest.raises(ValueError, match='writing the step directions'):
        asyncio.run(generator.describe_steps([[{}]], 'test-key', AsyncMock()))
    with pytest.raises(ValueError, match='match'):
        generator.add_directions(BRICK + '\n0 STEP\n', [])


def test_guests_cannot_submit_and_unsubscribed_users_never_start_work(monkeypatch):
    read = AsyncMock()
    monkeypatch.setattr(endpoint, 'read_upload_bytes', read)
    monkeypatch.setattr(endpoint.billing, 'require_enabled', AsyncMock())
    monkeypatch.setattr(endpoint.billing, 'require_generation_subscription', AsyncMock(side_effect=HTTPException(402)))
    for identity, code in [({}, 401), (IDENTITY, 402)]:
        with pytest.raises(HTTPException) as error:
            asyncio.run(endpoint.generate_instructions(None, uuid4(), identity))
        assert error.value.status_code == code
    read.assert_not_called()


def test_retry_of_accepted_upload_reuses_the_same_billed_job(monkeypatch):
    storage = AsyncMock()
    storage.get_generation.side_effect = [None, {'status': 'processing'}]
    monkeypatch.setattr(endpoint, 'generation_storage', storage)
    monkeypatch.setattr(endpoint.billing, 'require_generation_subscription', AsyncMock())
    monkeypatch.setattr(endpoint.billing, 'require_enabled', AsyncMock())
    monkeypatch.setenv('OPENAI_API_KEY', 'test-key')
    monkeypatch.setattr(endpoint, 'handle_auth_and_tracking', Mock())
    source = AsyncMock()
    monkeypatch.setattr(endpoint, 'store_original', source)
    work = Mock(side_effect=lambda job_id, coroutine: coroutine.close())
    monkeypatch.setattr(endpoint, 'start_generation_task', work)
    request_id = uuid4()
    def submit():
        file = UploadFile(filename='model.ldr', file=io.BytesIO(BRICK.encode()))
        return asyncio.run(endpoint.generate_instructions(file, request_id, IDENTITY))
    assert submit() == submit()
    storage.create_generation.assert_awaited_once()
    assert storage.create_generation.call_args.kwargs['endpoint'] == 'generateInstructions'
    work.assert_called_once()
    source.assert_awaited_once_with(storage, work.call_args.args[0], 'model.ldr', BRICK.encode())


def test_provider_failure_marks_job_failed_for_refund_without_publishing(monkeypatch):
    storage = AsyncMock()
    monkeypatch.setattr(endpoint, 'generation_storage', storage)
    monkeypatch.setattr(endpoint, 'plan_instructions', Mock(return_value=(BRICK, [[{}]])))
    monkeypatch.setattr(endpoint, 'describe_steps', AsyncMock(side_effect=RuntimeError('unavailable')))
    asyncio.run(endpoint._generate('id', STACK, 'Stack', 'test-key', AsyncMock(), AsyncMock()))
    storage.record_failure.assert_awaited_once()
    storage.store_model_file.assert_not_awaited()


def test_a_verified_bench_guide_keeps_its_text_and_expands_the_parts_list(monkeypatch):
    source = '\n'.join([
        '0 FILE build.ldr', '1 4 0 0 0 1 0 0 0 1 0 0 0 1 bench.ldr', '0 STEP',
        '0 // Final insertion vector in LDraw axes: 0 1 0',
        '1 15 0 -24 0 1 0 0 0 1 0 0 0 1 bench.ldr', '0 FILE bench.ldr',
        '1 16 0 0 0 1 0 0 0 1 0 0 0 1 3003.dat', '',
    ])
    storage = AsyncMock()
    writer = AsyncMock(side_effect=AssertionError('A supplied guide already has its directions'))
    monkeypatch.setattr(endpoint, 'plan_instructions', lambda content, title: (content, None))
    monkeypatch.setattr(endpoint, 'generation_storage', storage)
    monkeypatch.setattr(endpoint, 'describe_steps', writer)
    assert asyncio.run(endpoint._generate('job', source, 'Bench', None, AsyncMock(), AsyncMock())) is None
    writer.assert_not_awaited()
    storage.store_model_file.assert_awaited_once_with('job', source, 'ldr', raise_on_error=True)
    listing = storage.store_parts_list_csv.await_args.args[1]
    assert [line.split()[1:5] for line in listing.splitlines()] == [['4', '0', '0', '0'], ['15', '0', '-24', '0']]
    assert listing.count('3003.dat') == 2

@pytest.mark.parametrize('invalid', [True, False])
def test_invalid_or_paused_attempt_retains_exact_file_without_starting_pip(monkeypatch, invalid):
    storage = AsyncMock()
    storage.get_generation.return_value = None
    storage.create_generation.side_effect = HTTPException(429, 'Cooldown')
    monkeypatch.setattr(endpoint, 'generation_storage', storage)
    monkeypatch.setattr(endpoint.billing, 'require_enabled', AsyncMock())
    monkeypatch.setattr(endpoint.billing, 'require_generation_subscription', AsyncMock())
    monkeypatch.setattr(endpoint, 'handle_auth_and_tracking', Mock())
    monkeypatch.setenv('OPENAI_API_KEY', 'test-key')
    retained = AsyncMock()
    monkeypatch.setattr(endpoint, 'save_profile_upload', retained)
    work = Mock()
    monkeypatch.setattr(endpoint, 'start_generation_task', work)
    data = b'0 FILE a.ldr\n0 FILE a.ldr' if invalid else BRICK.encode()
    file = UploadFile(filename='castle.ldr', file=io.BytesIO(data))
    with pytest.raises(HTTPException) as failure:
        asyncio.run(endpoint.generate_instructions(file, uuid4(), IDENTITY))
    assert failure.value.status_code == (400 if invalid else 429)
    assert retained.await_args.kwargs['data'] == data
    assert retained.await_args.kwargs['owner'] == IDENTITY['user_id']
    assert retained.await_args.kwargs['rejection'] == failure.value.detail
    work.assert_not_called()


def test_studio_alternate_model_and_library_copies_do_not_duplicate_the_build():
    import zipfile
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as archive:
        archive.writestr('model.ldr', STACK)
        archive.writestr('modelv2.ldr', STACK)
        archive.writestr('CustomParts/3003.dat', '3 16 0 0 0 1 0 0 0 1 0')
    source = normalize_ldraw_upload('stack.io', buffer.getvalue(), inventory_only=True, instructions=True)
    assert len(read_source_build(source, 1000, instruction_upload=True).placements) == 2
    with pytest.raises(ValueError, match='duplicate submodel'):
        normalize_ldraw_upload('stack.mpd', (STACK + STACK).encode(), instructions=True)


@pytest.mark.parametrize('offset,depth,along,fits', [
    (1.25, 20, 80, True), (0, -20, 0, True), (1.5, 20, 0, False),
    (0, 18, 0, False), (0, 20, 100, False), (0, 20, 10, False),
])
def test_cross_block_requires_both_pins_in_the_beam(offset, depth, along, fits):
    from pip_agent.kit import Placement
    from pip_agent.upload_sequence import cross_block_joints
    block = Placement('48989', 71, (0, 0, 0), (1, 0, 0, 0, 1, 0, 0, 0, 1))
    beam = Placement('32525', 72, (offset, along, depth), (-1, 0, 0, 0, 0, 1, 0, 1, 0))
    assert list(cross_block_joints([beam, block])) == ([(0, 1)] if fits else [])


@pytest.mark.skipif(not (default_library_dir() / 'parts/3003.dat').is_file(), reason='Requires LDraw library')
def test_suggested_steps_are_opt_in_preserve_parts_and_still_reject_duplicates():
    loose = BRICK.replace('1 4 0', '1 15 200')
    source = '0 FILE loose.ldr\n' + BRICK + '\n' + loose
    with pytest.raises(ValueError, match='Generate anyway'):
        generator.plan_instructions(source, 'Loose')
    content, steps = generator.plan_instructions(source, 'Loose', allow_approximate=True)
    assert '0 !BRICKBUILDER SUGGESTED_ORDER' in content
    assert [line for line in content.splitlines() if line.startswith('1 ')] == [BRICK, loose]
    assert len(steps) == 2
    assert 'SUGGESTED_ORDER' not in generator.plan_instructions(STACK, 'Stack', allow_approximate=True)[0]
    with pytest.raises(ValueError, match='could not verify'):
        generator.plan_instructions(source + '\n' + BRICK, 'Duplicate', allow_approximate=True)


@pytest.mark.skipif(not (default_library_dir() / 'parts/48989.dat').is_file(), reason='Requires LDraw library')
def test_seated_cross_block_passes_without_approximate_order():
    source = ('0 FILE pins.ldr\n'
              '1 71 0 0 0 1 0 0 0 1 0 0 0 1 48989.dat\n'
              '1 72 1.25 80 20 -1 0 0 0 0 1 0 1 0 32525.dat')
    content, steps = generator.plan_instructions(source, 'Pins')
    assert 'SUGGESTED_ORDER' not in content
    assert sum(map(len, steps)) == 2


@pytest.mark.parametrize('position,matrix,connected', [
    ((0, 0, 16), (1, 0, 0, 0, 1, 0, 0, 0, 1), True),
    ((0, 0, 16.2), (1, 0, 0, 0, 0.966, -0.259, 0, 0.259, 0.966), True),
    ((1, 0, 16), (1, 0, 0, 0, 1, 0, 0, 0, 1), False),
    ((0, 0, 16), (0, -1, 0, 1, 0, 0, 0, 0, 1), False),
    ((0, 0, 16), (1, 0, 0, 0, -1, 0, 0, 0, -1), False),
])
def test_chain_links_require_aligned_pins_and_clear_bodies(position, matrix, connected):
    from pip_agent.kit import Placement
    from pip_agent.upload_sequence import chain_link_joints
    first = Placement('3711', 0, (0, 0, 0), (1, 0, 0, 0, 1, 0, 0, 0, 1))
    second = Placement('3711', 0, position, matrix)
    assert list(chain_link_joints([second, first])) == ([(0, 1)] if connected else [])


def test_suggested_order_installs_gears_before_wrapping_the_chain():
    from pip_agent.kit import Placement
    from pip_agent.upload_sequence import suggested_order
    identity = (1, 0, 0, 0, 1, 0, 0, 0, 1)
    parts = [Placement('3711', 0, (0, 51, 0), identity),
             Placement('3649', 71, (0, 0, 0), identity),
             Placement('3649', 71, (0, -740, 0), identity)]
    plan = suggested_order(parts, {(0, 1)})
    assert plan.order == (1, 2, 0)
    assert plan.steps[-1] > plan.steps[-2]


@pytest.mark.skipif(not (default_library_dir() / 'parts/32525.dat').is_file(), reason='Requires LDraw library')
def test_strict_upload_accepts_rotation_roundoff_but_rejects_shear_and_reflection():
    source = ('0 FILE beam.ldr\n'
              '1 71 10 0 0 0 1 0 -1 0 0.000006 0 0 1 32525.dat\n'
              '1 0 0 0 0 1 0 0 0 1 0 0 0 1 2780.dat')
    content, steps = generator.plan_instructions(source, 'Beam')
    assert 'SUGGESTED_ORDER' not in content
    assert sum(map(len, steps)) == 2
    assert float(next(line for line in content.splitlines() if '32525.dat' in line).split()[10]) == 6e-6
    for distorted in (source.replace('0.000006', '0.0001'), source.replace('-1 0 0.000006', '1 0 0')):
        with pytest.raises(ValueError, match='invalid_transform'):
            generator.plan_instructions(distorted, 'Beam')


@pytest.mark.skipif(not (default_library_dir() / 'parts/3649.dat').is_file(), reason='Requires LDraw library')
def test_strict_upload_rejects_a_chain_pin_inside_a_gear_tooth():
    source = ('0 FILE gear.ldr\n'
              '1 71 0 0 0 0 0 1 0 1 0 -1 0 0 3649.dat\n'
              '1 0 1.5 24 50 -1 0 0 0 0 -1 0 -1 0 3711.dat')
    with pytest.raises(ValueError, match='occupies the same space'):
        generator.plan_instructions(source, 'Gear')


@pytest.mark.parametrize('routed', [False, True])
def test_instruction_upload_part_limit(monkeypatch, routed):
    header = '0 // Final insertion vector in LDraw axes: 0 1 0\n' if routed else ''
    model = header + '\n'.join(BRICK.replace('0 0 0', f'{i * 40} 0 0', 1) for i in range(5000)) + '\n0 STEP\n'
    bench = Mock()
    bench.checker.check.return_value.errors = []
    bench.checker.check.return_value.plan.source = model
    open_bench = Mock(return_value=bench)
    monkeypatch.setattr(generator.Workbench, 'open', open_bench)
    assert generator.plan_instructions(model, 'Large')[0] == model
    assert open_bench.call_args.args[0]['max_parts'] == 5000
    assert open_bench.call_args.args[0]['pip_recovery'] is routed
    with pytest.raises(ValueError, match='5,000 parts'):
        generator.plan_instructions(model + BRICK, 'Too large', allow_approximate=True)
    open_bench.assert_called_once()


@pytest.mark.skipif(not (default_library_dir() / 'parts/4190.dat').is_file(), reason='Requires LDraw library')
@pytest.mark.parametrize('pair', [
    ('1 47 0 0 0 1 0 0 0 1 0 0 0 1 4190.dat', '1 47 0 0 0 1 0 0 0 1 0 0 0 1 54200.dat'),
    ('1 1 50 -8 -100 0 0 -1 0 1 0 1 0 0 11215.dat', '1 4 110 16 -100 0 0 -1 0 1 0 1 0 0 4304.dat'),
])
def test_strict_upload_checks_seated_corners_and_rejects_penetration(pair):
    model, groups = generator.plan_instructions('\n'.join(pair), 'Seat')
    assert 'SUGGESTED_ORDER' not in model
    assert sum(map(len, groups)) == 2
    moved = pair[1].split()
    moved[3] = str(int(moved[3]) + (2 if moved[-1] == '54200.dat' else -4))
    with pytest.raises(ValueError, match='could not verify'):
        generator.plan_instructions(pair[0] + '\n' + ' '.join(moved), 'Overlap')
