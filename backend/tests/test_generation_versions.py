"""Exercise migration/backfill/version allocation against real PostgreSQL."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import pgserver
import psycopg
import pytest

DURATION_MIGRATION = (Path(__file__).resolve().parents[2] / "supabase/migrations/20261001000001_generation_duration.sql").read_text()
MIGRATION = (Path(__file__).resolve().parents[2] / "supabase/migrations/20261001000002_generation_versions.sql").read_text()
REMOVE_SOURCE = (Path(__file__).resolve().parents[2] / "supabase/migrations/20261001000003_remove_generation_source.sql").read_text()
RESTORE = (Path(__file__).resolve().parents[2] / "supabase/migrations/20261118010000_restore_generation_revision.sql").read_text()
FORK_HISTORY = (Path(__file__).resolve().parents[2] / "supabase/migrations/20261119020000_fork_generation_history.sql").read_text()
DELETE = (Path(__file__).resolve().parents[2] / "supabase/migrations/20261118020000_delete_generation_revision.sql").read_text()


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    instance = pgserver.get_server(tmp_path_factory.mktemp("versions-postgres"), cleanup_mode="delete")
    yield instance
    instance.cleanup()


@pytest.fixture
def db(server):
    with psycopg.connect(server.get_uri(), autocommit=True) as conn:
        conn.execute("drop view if exists public.latest_generations")
        conn.execute("drop table if exists public.test_order")
        conn.execute("drop table if exists public.generations cascade")
        conn.execute("drop function if exists public.assign_generation_version()")
        conn.execute("drop function if exists public.finalize_generation_restore()")
        conn.execute("drop function if exists public.guard_generation_fork_source()")
        conn.execute("drop function if exists public.delete_generation_revision(uuid, text, text, boolean)")
        for role in ["anon", "authenticated", "service_role"]:
            if not conn.execute("select 1 from pg_roles where rolname = %s", (role,)).fetchone():
                conn.execute(f"create role {role}")
        conn.execute("""create table public.generations (
            id uuid primary key, user_id text not null, user_type text not null default 'authenticated',
            source_generation_id uuid references public.generations(id),
            prompt text, endpoint text, processed_image_url text, status text default 'completed',
            created_at timestamptz default now(), is_community boolean default false
        )""")
        yield conn


def insert(db, *, id=None, parent=None, prompt="model", endpoint="llmToBricks", image=None, owner="owner", date="2026-09-30", status="completed", community=False):
    id = id or uuid4()
    db.execute("""insert into public.generations
        (id, source_generation_id, prompt, endpoint, processed_image_url, user_id, created_at, status, is_community)
        values (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
        (id, parent, prompt, endpoint, image, owner, date, status, community))
    return id


def migrate(db):
    with db.transaction():
        db.execute(DURATION_MIGRATION)
        db.execute(MIGRATION)


def versions(db):
    return {id: (group, version) for id, group, version in db.execute(
        "select id, generation_id, version from public.generations")}


def test_restore_validates_owner_and_keeps_geometry_type_and_version_order(db):
    root = insert(db, endpoint="novaToBricks", date="2026-09-01")
    latest = insert(db, parent=root, endpoint="novaToBricks", date="2026-09-02")
    migrate(db)
    db.execute(REMOVE_SOURCE)
    db.execute("alter table generations add column ldr_url text default 'geometry', add column mode text default 'all_parts'")
    db.execute(RESTORE)
    db.execute("""create function check_restore_admission() returns trigger language plpgsql as $$
        begin
          if new.restored_from_id is not null and new.endpoint <> 'updateModel' then
            raise exception 'restore would use credits';
          end if;
          return new;
        end; $$""")
    db.execute("create trigger check_restore_admission before insert on generations for each row execute function check_restore_admission()")

    def restore(source, model=root):
        return db.execute("""insert into generations (id, generation_id, user_id, endpoint, restored_from_id)
            values (%s, %s, 'owner', 'updateModel', %s) returning id, version, endpoint, mode, restored_from_id""",
            (uuid4(), model, source)).fetchone()

    with pytest.raises(psycopg.errors.RaiseException, match="BB_RESTORE_NOT_OLDER"):
        restore(latest)
    other = db.execute("insert into generations (id,user_id) values (%s,'other') returning id", (uuid4(),)).fetchone()[0]
    with pytest.raises(psycopg.errors.RaiseException, match="BB_RESTORE_SOURCE_CHANGED"):
        restore(other)
    db.execute("grant select, insert on generations to authenticated")
    with pytest.raises(psycopg.errors.RaiseException, match="BB_RESTORE_FORBIDDEN"), db.transaction():
        db.execute("set local role authenticated")
        restore(root)

    restored = restore(root)
    assert restored[1:] == (3, "novaToBricks", "all_parts", root)
    assert restore(latest)[1] == 4
    assert restore(restored[0])[1:] == (5, "novaToBricks", "all_parts", root)
    assert versions(db)[root] == (root, 1) and versions(db)[latest] == (root, 2)
    with pytest.raises(psycopg.errors.RaiseException, match="BB_RESTORE_FORBIDDEN"):
        db.execute("update generations set restored_from_id = %s where id = %s", (other, restored[0]))


def test_restore_verified_version_after_a_failed_pip_draft(db):
    root = insert(db)
    migrate(db)
    db.execute(REMOVE_SOURCE)
    db.execute("""alter table generations add column ldr_url text default 'geometry',
        add column mode text, add column model_used_3d text, add column error_message text""")
    db.execute(RESTORE)
    db.execute("alter table generations add column notification_seen boolean not null default false")
    db.execute(DELETE)
    db.execute((Path(__file__).resolve().parents[2]
                / "supabase/migrations/20261201000000_restore_before_failed_pip_draft.sql").read_text())

    draft = db.execute("""insert into generations (id, generation_id, user_id, endpoint, status, model_used_3d)
        values (%s, %s, 'owner', 'pipModelCall', 'failed', 'pip-agent') returning id""",
        (uuid4(), root)).fetchone()[0]

    def restore():
        return db.execute("""insert into generations (id, generation_id, user_id, endpoint, restored_from_id)
            values (%s, %s, 'owner', 'updateModel', %s) returning status, version, restored_from_id""",
            (uuid4(), root, root)).fetchone()

    with pytest.raises(psycopg.errors.RaiseException, match="BB_RESTORE_NOT_OLDER"):
        restore()
    from src.utils.pip_drafts import DRAFT_ERROR
    db.execute("update generations set error_message = %s where id = %s", (DRAFT_ERROR, draft))
    assert restore() == ("completed", 3, root)
    assert db.execute("select status from generations where id = %s", (draft,)).fetchone() == ("failed",)


def test_model_deletion_is_private_atomic_and_preserves_versions_and_orders(db):
    root = insert(db, date="2026-09-01", community=True)
    latest = insert(db, parent=root, date="2026-09-02", community=True)
    pending = insert(db, parent=root, date="2026-09-03", status="processing")
    migrate(db)
    db.execute(REMOVE_SOURCE)
    db.execute("alter table generations add column notification_seen boolean not null default false")
    db.execute(DELETE)
    db.execute("create table test_order (generation_id uuid references generations(id))")
    db.execute("insert into test_order values (%s)", (latest,))
    db.execute("alter table generations enable row level security")
    db.execute("create policy allow_read on generations for select using (true)")
    db.execute("grant select on generations to authenticated")

    def delete(id, whole_model=False, owner="owner"):
        return db.execute("select public.delete_generation_revision(%s, %s, 'authenticated', %s)",
                          (id, owner, whole_model)).fetchone()[0]

    with pytest.raises(psycopg.errors.RaiseException, match="BB_DELETE_NOT_FOUND"):
        delete(latest, owner="other")
    with pytest.raises(psycopg.errors.RaiseException, match="BB_DELETE_ACTIVE"):
        delete(root, whole_model=True)
    assert db.execute("select count(*) from generations where deleted_at is not null").fetchone() == (0,)
    assert delete(latest) == {"next_generation_id": str(root)}
    assert delete(latest) == {"next_generation_id": str(root)}
    assert db.execute("select generation_id from test_order").fetchone() == (latest,)
    with db.transaction():
        db.execute("set local role authenticated")
        assert db.execute("select id from generations where id = %s", (latest,)).fetchone() is None
    db.execute("update generations set status = 'cancelled' where id = %s", (pending,))
    assert delete(root, whole_model=True) == {"next_generation_id": None}
    assert db.execute("select id from latest_generations").fetchall() == []
    assert db.execute("select count(*) from generations where deleted_at is not null and not is_community").fetchone() == (3,)
    with pytest.raises(psycopg.errors.RaiseException, match="Model not found for this owner"):
        db.execute("insert into generations (id, generation_id, user_id) values (%s, %s, 'owner')", (uuid4(), root))


def test_backfill_mixed_edits_and_independent_models_with_identical_images(db):
    root = insert(db, image="same", date="2026-09-01")
    independent = insert(db, image="same", date="2026-09-02")
    manual = insert(db, prompt=f"Updated model from {root}", endpoint="updateModel", image="same", date="2026-09-03")
    llm = insert(db, parent=manual, date="2026-09-04")
    resize = insert(db, prompt=f"Resized model from {llm}", endpoint="resizeModel", date="2026-09-05")
    image_edit = insert(db, prompt=f"Edited from {resize}: blue roof", endpoint="promptEditModel", image="new-image", date="2026-09-06")
    other_owner = insert(db, image="same", owner="other", date="2026-09-07")
    migrate(db)
    saved = versions(db)
    assert [saved[id] for id in [root, manual, llm, resize, image_edit]] == [(root, v) for v in range(1, 6)]
    assert saved[independent] == (independent, 1)
    assert saved[other_owner] == (other_owner, 1)
    assert set(row[0] for row in db.execute("select id from public.latest_generations")) == {image_edit, independent, other_owner}


def test_legacy_image_fallback_is_only_for_owned_derived_rows(db):
    root = insert(db, image="same", date="2026-09-01")
    edit = insert(db, image="same", endpoint="updateModel", date="2026-09-02")
    other = insert(db, image="same", endpoint="updateModel", owner="other", date="2026-09-03")
    migrate(db)
    assert versions(db) == {root: (root, 1), edit: (root, 2), other: (other, 1)}


def test_concurrent_edits_of_old_version_allocate_unique_numbers(db, server):
    migrate(db)
    root = insert(db)
    insert(db, parent=root, status="cancelled")
    def save(_):
        with psycopg.connect(server.get_uri(), autocommit=True) as conn:
            return insert(conn, parent=root, endpoint="updateModel")
    with ThreadPoolExecutor(max_workers=4) as pool:
        edits = list(pool.map(save, range(8)))
    saved = versions(db)
    assert sorted(saved[id][1] for id in edits) == list(range(3, 11))
    assert all(saved[id][0] == root for id in edits)
    assert db.execute("select version from public.latest_generations").fetchall() == [(10,)]


def test_private_cross_owner_edits_rejected_and_community_forks_are_separate(db):
    migrate(db)
    root = insert(db)
    with pytest.raises(psycopg.errors.RaiseException, match="another owner"):
        insert(db, parent=root, owner="other")
    published = insert(db, community=True)
    fork = insert(db, parent=published, owner="other")
    assert versions(db)[fork] == (fork, 1)


@pytest.mark.parametrize("remove_source", [False, True])
def test_latest_view_honors_rls_and_version_before_pagination(db, remove_source):
    migrate(db)
    root = insert(db, date="2026-09-01")
    latest = insert(db, parent=root, date="2026-09-02")
    insert(db, parent=root, date="2026-09-01")  # highest version despite older timestamp
    private = insert(db, owner="other", date="2026-10-01")
    if remove_source:
        with db.transaction():
            db.execute(REMOVE_SOURCE)
    db.execute("alter table public.generations enable row level security")
    db.execute("create policy owner_read on public.generations for select using (user_id = current_setting('app.test_owner', true))")
    db.execute("grant select on public.generations to authenticated")
    with db.transaction():
        db.execute("set local role authenticated")
        db.execute("select set_config('app.test_owner', 'owner', true)")
        rows = db.execute("select id, version from public.latest_generations order by created_at desc limit 1").fetchall()
        assert rows[0][1] == 3 and rows[0][0] not in [latest, private]


def test_removal_preserves_backfilled_history_and_allocates_without_parent_column(db, server):
    root = insert(db, date="2026-09-01")
    old_edit = insert(db, parent=root, date="2026-09-02")
    migrate(db)
    def save_revision(conn, owner="owner"):
        return conn.execute("""insert into generations (id, generation_id, user_id, version)
            values (%s, %s, %s, 999) returning id, generation_id, version""",
            (uuid4(), root, owner)).fetchone()
    # New code can run during rollout while the legacy column still exists.
    assert save_revision(db)[2] == 3
    with db.transaction():
        db.execute(REMOVE_SOURCE)
    assert not db.execute("""select 1 from information_schema.columns
        where table_name = 'generations' and column_name = 'source_generation_id'""").fetchone()
    assert versions(db)[old_edit] == (root, 2)
    assert save_revision(db)[2] == 4
    with pytest.raises(psycopg.errors.RaiseException, match="this owner"):
        save_revision(db, owner="other")
    def concurrent_save(_):
        with psycopg.connect(server.get_uri(), autocommit=True) as conn:
            return save_revision(conn)
    with ThreadPoolExecutor(max_workers=4) as pool:
        rows = list(pool.map(concurrent_save, range(8)))
    assert sorted(row[2] for row in rows) == list(range(5, 13))
    assert all(row[1] == root for row in rows)
    assert db.execute("select version from latest_generations").fetchall() == [(12,)]



def test_generation_mode_backfills_nova_revisions_and_is_saved_by_legacy_and_current_writers(db):
    nova = insert(db, endpoint='novaToBricks', date='2026-09-01')
    manual = insert(db, parent=nova, endpoint='updateModel', date='2026-09-02')
    basic = insert(db, endpoint='llmToBricks', date='2026-09-03')
    migrate(db)
    db.execute('drop function if exists public.assign_generation_mode() cascade')
    migration = (Path(__file__).resolve().parents[2] / 'supabase/migrations/20261005000000_generation_mode.sql').read_text()
    with db.transaction(): db.execute(migration)
    saved = dict(db.execute('select id, mode from public.generations'))
    assert saved[nova] == saved[manual] == 'all_parts'
    assert saved[basic] == 'basic_bricks'
    assert db.execute('select mode from public.latest_generations where id=%s', (manual,)).fetchone()[0] == 'all_parts'
    current = insert(db, endpoint='novaToBricks')
    derived = insert(db, parent=current, endpoint='promptEditModel')
    saved = dict(db.execute('select id, mode from public.generations'))
    assert saved[current] == saved[derived] == 'all_parts'
    with db.transaction(): db.execute(REMOVE_SOURCE)
    revision = uuid4()
    db.execute("insert into generations (id, generation_id, user_id, endpoint, mode) values (%s,%s,'owner','resizeModel','all_parts')", (revision, current))
    assert db.execute('select mode from generations where id=%s', (revision,)).fetchone()[0] == 'all_parts'
    with pytest.raises(psycopg.errors.CheckViolation):
        db.execute("update public.generations set mode='unknown' where id=%s", (basic,))


def test_input_attribution_backfill_and_revision_inheritance(db):
    db.execute('alter table generations add column original_image_url text')
    image = insert(db, endpoint='novaToBricks', date='2026-09-01')
    db.execute("update generations set original_image_url='reference' where id=%s", (image,))
    edit = insert(db, parent=image, endpoint='novaToBricks', date='2026-09-02')
    text = insert(db, endpoint='textToBricks')
    db.execute("update generations set original_image_url='generated-output' where id=%s", (text,))
    glb = insert(db, endpoint='glbToBricks')
    ldraw = insert(db, endpoint='uploadLdraw')
    unknown = insert(db, endpoint='novaToBricks', status='failed')
    migrate(db)
    db.execute(REMOVE_SOURCE)
    db.execute('drop function if exists public.assign_generation_input() cascade')
    db.execute((Path(__file__).resolve().parents[2] / 'supabase/migrations/20261011000000_generation_input_attribution.sql').read_text())
    saved = dict(db.execute('select id, input_type from generations'))
    assert saved[image] == saved[edit] == 'image'
    assert saved[text] == 'text' and saved[glb] == 'glb' and saved[ldraw] == 'ldraw'
    assert saved[unknown] == 'unknown'
    new_id = uuid4()
    db.execute("insert into generations (id, generation_id, user_id, endpoint, input_type) values (%s,%s,'owner','novaToBricks','text')", (new_id, image))
    assert db.execute('select input_type from latest_generations where id=%s', (new_id,)).fetchone()[0] == 'image'
    with pytest.raises(psycopg.errors.CheckViolation):
        db.execute("update generations set input_type='invalid' where id=%s", (glb,))
    with pytest.raises(psycopg.errors.CheckViolation):
        db.execute("update generations set entry_page='/image-to-lego?secret=1' where id=%s", (glb,))


def test_deleting_fork_removes_it_from_dashboard_and_preserves_the_original(db):
    original = insert(db, owner="creator", community=True)
    legacy_fork = insert(db, owner="legacy-editor", endpoint="updateModel", prompt=f"Updated model from {original}")
    migrate(db)
    db.execute(REMOVE_SOURCE)
    db.execute("alter table generations add column notification_seen boolean not null default false")
    db.execute(DELETE)
    db.execute(FORK_HISTORY)
    assert db.execute("select forked_from_id from generations where id=%s", (legacy_fork,)).fetchone() == (original,)

    fork, next_edit = uuid4(), uuid4()
    db.execute("insert into generations (id, user_id, forked_from_id) values (%s, 'editor', %s)", (fork, original))
    db.execute("insert into generations (id, generation_id, user_id) values (%s, %s, 'editor')", (next_edit, fork))
    assert versions(db)[fork] == (fork, 1) and versions(db)[next_edit] == (fork, 2)
    assert db.execute("select id from latest_generations where user_id='editor'").fetchone() == (next_edit,)
    with pytest.raises(psycopg.errors.RaiseException, match="BB_FORK_SOURCE_FORBIDDEN"):
        db.execute("update generations set forked_from_id=null where id=%s", (fork,))
    with pytest.raises(psycopg.errors.RaiseException, match="BB_DELETE_NOT_FOUND"):
        db.execute("select delete_generation_revision(%s, 'editor', 'authenticated', true)", (original,))
    assert db.execute("select delete_generation_revision(%s, 'editor', 'authenticated', true)",
                      (next_edit,)).fetchone()[0] == {"next_generation_id": None}
    assert db.execute("select id from latest_generations where user_id='editor'").fetchone() is None
    assert db.execute("select is_community, deleted_at from generations where id=%s", (original,)).fetchone() == (True, None)


def test_pip_edit_fork_can_reference_failed_draft_geometry(db):
    from src.utils.pip_drafts import DRAFT_ERROR

    draft = insert(db, owner="creator", status="failed", endpoint="pipModelCall")
    private = insert(db, owner="creator", status="failed", endpoint="pipModelCall")
    migrate(db)
    db.execute(REMOVE_SOURCE)
    db.execute("alter table generations add column notification_seen boolean not null default false")
    db.execute(DELETE)
    db.execute(FORK_HISTORY)
    db.execute("alter table generations add column validation_source_id uuid, add column if not exists model_used_3d text, add column if not exists error_message text")
    db.execute("update generations set model_used_3d='pip-agent' where id in (%s,%s)", (draft, private))
    db.execute("update generations set error_message=%s where id=%s", (DRAFT_ERROR, draft))
    migration = Path(__file__).resolve().parents[2] / "supabase/migrations/20261205220000_pip_draft_edit_forks.sql"
    db.execute(migration.read_text())

    def fork(source, endpoint="pipModelCall"):
        id = uuid4()
        db.execute("insert into generations (id, user_id, endpoint, forked_from_id) values (%s,'editor',%s,%s)",
                   (id, endpoint, source))
        return id

    edit = fork(draft)
    assert versions(db)[edit] == (edit, 1)
    assert db.execute("select user_id, status from generations where id=%s", (draft,)).fetchone() == ("creator", "failed")
    for source, endpoint in ((private, "pipModelCall"), (draft, "resizeModel")):
        with pytest.raises(psycopg.errors.RaiseException, match="BB_FORK_SOURCE_FORBIDDEN"):
            fork(source, endpoint)
    db.execute("update generations set deleted_at=now() where id=%s", (draft,))
    with pytest.raises(psycopg.errors.RaiseException, match="BB_FORK_SOURCE_FORBIDDEN"):
        fork(draft)


def test_profile_upload_filename_is_visible_on_failed_jobs_and_null_on_older_models(db):
    old = insert(db)
    failed = insert(db, endpoint='generateInstructions', status='failed')
    migrate(db)
    db.execute("alter table generations add column deleted_at timestamptz")
    upload_migration = Path(__file__).resolve().parents[2] / 'supabase/migrations/20261210200000_profile_uploads.sql'
    db.execute(upload_migration.read_text())
    db.execute("update generations set uploaded_filename='House.io' where id=%s", (failed,))
    assert dict(db.execute("select id, uploaded_filename from latest_generations")) == {old: None, failed: 'House.io'}
    db.execute("update generations set deleted_at=now() where id=%s", (failed,))
    assert db.execute("select id from latest_generations").fetchall() == [(old,)]
