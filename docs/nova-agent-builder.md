# Nova mode

Nova mode runs the real upstream Nova agent. BrickBuilder supplies the existing
composer, generation jobs, notifications, viewer and saved model collection.
Nova owns prompts, tools, provider conversations, script execution, search,
validation, rendering and publication. Follow-up edits continue the same Nova
conversation and workspace.

All parts mode now uses Brickwith's exact part/color catalog. See
[Supplier parts restrictions and pricing](nova-parts-catalog.md) for catalog
sources, refresh instructions, the publication gate and custom inventory input.

## Local setup

Install Docker Desktop, then run:

```sh
npm install
npm start
```

Both Nova repositories must be installed together, and the Nova runtime must be
running for **All parts** generations and AI edits to work. The toolkit is a
dependency of the Docker/web app; it is not a second server to start separately.
This follows [Nova's installation instructions](https://github.com/jjohnson5253/ldraw-nova#installation):
combine compatible repositories, build their Docker image, then run the app.

The root `npm install` fetches two immutable fork revisions into ignored
`backend/.nova/toolkit` and `backend/.nova/web`. It builds the upstream Dockerfile
with the toolkit as its additional build context. BrickBuilder adds the
private tenant gateway, generation cost guard, and artifact export adapter in `backend/nova-service`.
Generic palette enforcement is native to the pinned Nova forks. Supplier catalogs
and prices stay in BrickBuilder; only availability is sent to Nova.
LeoCAD, the official parts library, Jev, provider SDKs and Nova's sandbox come
from the upstream image. The first build can take several minutes and several
GB of disk space. `npm start` starts or reuses the managed container, waits for
its authenticated runtime endpoint, and then starts the BrickBuilder API. It
does not rebuild or replace a healthy matching container on every API restart.
`npm run install:nova` builds just Nova; `npm run start:nova` starts just its
runtime. `npm run setup:nova` and `npm run update:nova` build and start the
configured pins. `npm run nova:status` inspects status without rebuilding.
Ctrl+C stops the BrickBuilder dev servers but leaves Nova running with its
persistent sessions/settings, matching upstream's detached Docker startup.

The runtime listens on `127.0.0.1:8778`; set `NOVA_SERVICE_PORT` before install/start to
choose another port. The generated `connection.json` and `service.env` contain
a random server token and are owner-readable and ignored by Git. They are never
sent to the browser. Setup preserves session data and the protected provider
configuration across rebuilds. It replaces only this installation's managed
container, whose name is derived from the installation directory. Other Nova
installations are never stopped. If using a remote service, set both
`NOVA_SERVICE_URL` and `NOVA_SERVICE_TOKEN` in `backend/.env`; npm checks that
service instead of building/starting another container. For Basic bricks only,
set `NOVA_SKIP_SETUP=true` for both install and start.

Choose **All parts (beta)** in the mode dropdown below the landing-page prompt.
**Basic bricks** uses the standard BrickBuilder LLM-to-bricks workflow. The model
dropdown applies to either mode, and **Upload image** adds a reference for either
workflow. Press **Create** inside the prompt bar to start a build. The selected API key
is forwarded from the backend to the private Nova provider configuration.
**Local provider connections** signs into Nova's own provider session once the
runtime is installed. OpenAI uses Nova's device login; Claude uses Nova's SDK
browser login and optional manual code. Native connections are localhost-only.
No host provider credential directory is mounted into the runtime.

On a local install, choosing **All parts** or another model checks that provider's
connection. If no account is connected, a login modal opens using Nova's own
ChatGPT/Claude login flow. Once connected, later builds reuse the saved session.
An existing project API key can be selected explicitly instead. Basic bricks
and hosted website builds retain their existing API-key flow. Nova stores OAuth
sessions in its protected per-tenant configuration volume, not in browser storage
or the Supabase generations table. Closing the modal preserves the model/prompt;
press **Create** after connecting to start the build.

The generation adapter selects Nova's **Agent** mode with **Full** tool
permissions so builds run automatically in their isolated workspace. Nova's
own step limit and model defaults apply. BrickBuilder has no default wall-clock
cutoff for Nova; builds continue until Nova finishes or the owner cancels them.
An operator can explicitly set `NOVA_TIMEOUT_SECONDS` (60–86400 seconds);
unset or `0` disables that limit. Progress labels come directly from Nova,
without additional Claude or OpenAI summarization calls. Failed or cancelled
Nova cards offer **Resume build**, preserving the original conversation,
workspace and provider settings instead of starting over.
Describe scale and part preferences in the prompt. BrickBuilder adds shared design guidance to the build request: create a 3D LEGO
model, including for uploaded references, unless the user explicitly requests a
mosaic or another flat format. Existing-model edits preserve the established format.
There are no separate BrickBuilder planning prompts, tool schemas, render loop or acceptance rules.

Set `TYPESAFE_API_KEY` in the ignored backend environment to configure Jev in
Nova's protected settings. Nova chooses its own search workflow and fallback.
Other BrickBuilder generation modes and fal connections remain available.

## Generation limits

OpenAI and Claude generations in Basic bricks and All parts share an owner limit
of 10 running generations. Admission is serialized in PostgreSQL across API workers;
completed, failed, and cancelled jobs free their slots. An eleventh request receives
HTTP 429 with a message to wait or cancel a running job. Apply
`20261005000001_generation_concurrency_limit.sql` before deploying the backend.
Local embedded PostgreSQL installs the matching trigger automatically.

Each generation, including each follow-up edit or resumed Nova turn, has a $20 USD
AI budget across all provider/tool rounds. Direct API calls reserve conservative
input costs and cap output tokens before each call, then account for reported
input, cached input, cache writes, and output (including reasoning). Missing usage
or unknown pricing fails closed. Nova's API bridge uses the same accounting and
disables automatic provider retries; its Claude SDK receives `max_budget_usd=20`
and rejects over-budget results. SDK budget checks can stop a turn after its final
provider response, so any already-incurred provider charges cannot be reversed.
Over-budget generations fail and do not deduct the user's generation credit.

Rebuild Nova with `npm run setup:nova` after upgrading the cost guard, and deploy
the rebuilt Nova image alongside the API. The API refuses to start All parts
generations on an older runtime without the $20 guard. Prices in
`backend/src/utils/generation_budget.py` are the standard API rates verified on
October 5, 2026 and need updating when provider prices change.

The model dropdown also exposes **SAM3D** and **Trellis** under **Other**. Those
models use the existing image/text-to-3D pipeline rather than an LLM mode.

## Saved generations and edits

On publication, the adapter imports the original hierarchical MPD, Nova's
preview, and a flat physical-placement export for existing viewer/parts-list
consumers. Flattening uses Nova's own parser, part classification and occurrence
transforms. The canonical MPD keeps the original hierarchy, construction steps
and embedded part source. BrickBuilder packs that MPD with library dependencies
for its existing download/instructions workflow.

Every run creates a normal `generations` row. A successful edit creates another
revision in the existing generation family. Completed revisions remain usable
while Nova works. The **Edit** composer sends a follow-up message to Nova; it
does not send Nova models through the voxel builder.
Request size changes in that composer too; the voxel resize controls are hidden
for Nova models so subsequent edits keep using their original Nova workspace.

**Building Instructions** uses BrickBuilder's existing step-by-step viewer,
including Previous/Next, highlighting new parts, the per-step parts panel and
PDF exports. The installed Nova parser expands the original MPD hierarchy into
physical placements while retaining the subassemblies' authored steps, world
transforms and inherited colors. Embedded part definitions remain available
but are not counted as building placements. Existing Nova models recover their
instructions from the saved source archive on first use; completed instruction
geometry can be shared while conversations and provider configuration stay private.

**Edit with AI** continues the original Nova conversation. The completed model
stays visible during the edit; progress, cancellation and “This can take up to
30 min. You can close this window safely.” appear in the top-left corner of the
3D view. Manual voxel editing is unavailable for All parts models.

The private `generation-output` bucket retains:

- `nova-instructions-reviewed-v6.ldr`: connected physical placements with at most five pieces per step, including marked underside assemblies.
- `nova-session.json`: tenant/session identity, published model identity, model
  connection settings and exact upstream source revisions; no credentials.
- `nova-source.zip`: the original MPD, flat export, preview, original Nova BOM,
  conversation and bounded workspace source/review files.

These files are read only through owner-checked backend operations. Public model
links do not expose Nova sessions, conversations or private source archives.
The `generations.mode` column stores `basic_bricks` or `all_parts`, including
follow-up revisions. Apply `20261005000000_generation_mode.sql` before deploying
the application update; it backfills existing models and keeps older API
deployments assigning the correct mode through a database trigger. Cancellation and timeout
also cancel the active Nova turn; its durable session remains available.
Old generations from the previous PR implementation retain source downloads but
do not have a resumable Nova session.

## Hosted runtime

The API and Nova service are separate containers. The API Dockerfile does not
install a second agent. Keep the Nova service private and configure:

```dotenv
# On the BrickBuilder API:
NOVA_SERVICE_URL=http://nova.railway.internal:8000
NOVA_SERVICE_TOKEN=<same-random-secret-as-the-runtime>

# On the Nova service:
NOVA_SERVICE_TOKEN=<same-random-secret-as-the-api>
```

Use a persistent volume mounted at `/data` for conversations/workspaces and
another at `/config` for protected provider configuration. The Nova container
can use one volume instead: set `NOVA_CONFIG_ROOT=/data/provider-config` on the
service, with the volume mounted at `/data`. Provider config remains root-only.
The container
listens on port 8000 and must run as root so upstream Nova can drop tool
subprocesses to separate unprivileged accounts. The gateway gives each
BrickBuilder owner a separate upstream backend process, provider config, Unix
sandbox user and toolkit cache; immutable code/reference resources are shared.
Native local sessions use a separate local tenant. Do not expose the upstream
single-user backend directly to the internet.

On Railway, add a `nova` service in the same environment, using the BrickBuilder
repository and the `staging` branch. Set its Dockerfile path to
`backend/nova-service/Dockerfile`, with the repository root as build context.
Set `NOVA_BIND_HOST=::` for Railway's private IPv6 network and keep the service
private. The generated Dockerfile fetches the two pinned forks and follows
their build recipe; no separate deployment of either Nova repository or private
registry credentials are needed. Add a `/data` volume and set
`NOVA_CONFIG_ROOT=/data/provider-config`.

The hosted image runs the upstream entrypoint under Tini so orphaned render and
tool processes are reaped. Keep this init process enabled: unreaped children
consume Railway's process limit and can cause the Claude runtime to abort.
Local Docker startup supplies the same cleanup through `--init`.

The staging API already deploys automatically from its `staging` branch. This
Nova service can do the same for changes to `backend/setup_nova.cjs` and
`backend/nova-service/**`. After updating pins, run `node scripts/nova.cjs
--prepare` and commit the regenerated Dockerfile before pushing.

Build the deployment image with the same installer:

```sh
node scripts/nova.cjs --prepare
docker build --platform linux/amd64 \
  --build-context nova=backend/.nova/toolkit \
  -f backend/.nova/Dockerfile.service -t your-registry/brickbuilder-nova:VERSION \
  backend/.nova/web
```

The fork's Dockerfile supplies its dependency versions and checksums. The
Nova application source comes from the pinned fork. Hosted Claude API-key models select the fork's opt-in Claude Agent SDK path, matching browser-login Nova's agent loop while retaining API-key billing. OpenAI retains its upstream transport. The `Nova runtime image` GitHub
workflow builds the hosted recipe and publishes commit-tagged images on main,
staging or explicit dispatch. PR builds validate without publishing.

Set the selected provider API key on the BrickBuilder API. The adapter provisions
it only in that owner's protected Nova config. Native account connections remain
local. Each service replica needs the persistent volumes for the sessions it
serves; route a session consistently to its volume. `NOVA_MAX_WORKERS` bounds
concurrent resident workers (default 16); capacity errors fail visibly instead
of bypassing the isolation boundary.

### Shared reference indexes and cache retention

The public LDraw reference catalog, filtered candidate databases, and Jev text
indexes live once per toolkit revision under `/data/reference-cache`, rather
than once per owner. A local Unix socket broker authenticates callers using their
Unix identity and accepts only bounded reference indexing, search, and inventory
operations. It runs the pinned immutable toolkit, serializes index writes, and
gives agents read-only access to the public indexes. Custom libraries/indexes
remain owner-local. Shared Jev databases do not store private query scores;
query-bearing search results are cached inside each owner's private toolkit cache.

The gateway checks hourly for seven days of inactivity. Owner search caches are
removed only after any resident worker is confirmed idle and stopped. Shared
filtered search indexes expire independently after seven days without use, and
private cached result files also expire individually after seven days without use.
an entire shared toolkit revision expires after seven days without reference
activity, once all resident workers are confirmed idle. The indexes/results are
rebuilt on demand when an owner returns. This preserves conversations, models,
workspaces, provider configuration, and embedded model parts.

On container startup, before any owner workers start, the gateway removes legacy
duplicated discovery/Jev caches to reclaim space for the shared indexes. It does
not migrate private query scores into shared storage. The first reference search
after deployment or eviction can take longer while the public indexes rebuild.
Seven-day retention bounds idle cache growth; it is not a hard 5 GB limit on
active references, private workspaces, or output files.

## Upgrading and attribution

For the repeatable shared staging workflow and per-PR Vercel connection, see
[Testing Nova through BrickBuilder staging](nova-staging.md). Run
`npm run nova:pin-staging` on a feature branch to select both forks' latest staging
commits and regenerate the deployment recipe before opening the consumer PR.

The two repository pins are in `backend/setup_nova.cjs`:

- https://github.com/jjohnson5253/ldraw-nova, AGPL-3.0, forked from anteloc/ldraw-nova.
- https://github.com/jjohnson5253/ldraw-nova-docker, forked from anteloc/ldraw-nova-docker,
  including its runtime dependencies.

The pins select compatible immutable revisions merged into the forks' `staging`
branches. Updates are taken from the forks so changes merged there can flow into
BrickBuilder.

Update the compatible pins, run setup, verify the adapter contracts and a real
Nova generation/edit, then rebuild and deploy the service image. Clean managed
checkouts update in place. Local source changes are preserved by refusing the
update. Session volumes are independent of source checkouts. Nova's new agent
behavior, manuals, tools and renderer arrive through the dependency update;
they do not need to be rewritten in BrickBuilder.

Preserve upstream licenses, attribution and corresponding-source obligations
when distributing/hosting the combined integration. Source models and official
LDraw parts retain their own attribution and licensing. Nova's checks and
renders are review evidence; generated models still need human build review.

### Connected instruction steps

Instruction export grows one assembly using Nova's complete connector graph,
starting from a low foundation, preferring lower available attachments and
then authored order. Every placement must connect to the existing assembly. Steps
add
at most five pieces. An upright upper support and the consecutive underside
pieces it unlocks share a step when they form an assembly of at most five parts.
The support must attach to the existing model through vertical studs below it;
each lower piece must attach only to pieces above it within the new assembly,
with no connection to the earlier model. Larger assemblies, sideways connections,
and other placements retain their authored and height boundaries. Grouping keeps
the independently verified placement order. `0 !BRICKBUILDER BUILD_TOGETHER` marks
these steps for an assemble-first note in the viewer and PDF; the parts panel
shows the connected pieces together. Geometry, transforms,
colors, embedded parts, and the canonical source MPD remain unchanged.

Stud contacts between upright parts also constrain insertion order when the
matched connector axes are vertical in world space: an upper cover cannot
close over a missing part or chain of parts whose lower support is installed.
The same check applies when a lower support would close a gap beneath an
installed cover. Blocked covers wait for the missing parts. This places axle
mounts before the plates above them while allowing accessible underside
attachments and retaining every placement. The exported sequence is checked
again independently of the planner queue.

Before growing the model, upright stud receivers on the complete model's lowest
geometry plane are seated on the displayed baseplate. Receivers must share a
20-LDU stud grid; their transformed socket positions, rather than part origins,
determine ground contact. All such foundation pieces precede upper pieces, even
when they only connect to each other later through a bridge. Wheels lower the
geometry plane below the chassis, so elevated chassis receivers do not become
baseplate supports. The original model must still be connected without the
virtual baseplate. Stud connections also carry a world-space mounting direction.
Side-mounted plates that span multiple backing pieces wait for those pieces. Loose
backing can be assembled with its cover off the model in a marked step. Face
tiles wait for the plates they span. The exporter separates interdependent
studded placements into different steps unless it marks them for preassembly.

Disconnected models, blocked placement sequences, or incomplete evidence return
repair feedback;
no piece is force-placed or deleted. Connector evidence does not prove balance
or general insertion clearance for axles, clips, sideways parts, or other
mechanisms. The same connected insertion review now gates Nova's publication
tool. A rejected candidate returns remaining occurrence IDs, part numbers and
positions to the agent for repair in the same turn. The publisher uses the exact
captured source bytes that passed review and retains Nova's palette, geometry,
render and BOM workflow. The API independently rechecks the exported MPD before
saving a completed generation or charging a credit, then saves the verified
instructions with the model.

The toolkit also recognizes LDCad's shallow, capped `R 6 5` stud sockets on
65426/65429 wings, which pyldraw 1.7 otherwise labels as pin holes. This changes
connector query evidence only; part geometry and transforms are preserved.
Long or uncapped pin holes retain their original interpretation.

Deploy the rebuilt Nova runtime with the API. Instruction export requires
`instruction_plan_version: 5`, and generation requires
`instruction_publication_version: 3`. The
`nova-instructions-reviewed-v6.ldr` cache is regenerated from the saved source
on first request.

Opus 5.5 builds using an API key automatically request Anthropic fast mode.
This keeps the same model quality and speeds up model output at twice the
standard token price. The $20 generation cap includes the fast-mode premium,
and each API usage record includes the speed used. If Anthropic rejects a fast
request for capacity (429 or 529) before streaming starts, Nova tries once at
standard speed. Other models and native Claude login sessions keep their existing
settings. See [Anthropic fast mode](https://platform.claude.com/docs/en/build-with-claude/fast-mode).

## Physical collision publication checks

Publication policy v3 independently validates the captured MPD with the immutable
Nova toolkit. Validation errors block publication and return repair evidence to
the agent. The API requires policy v3 for new builds and edits.

The material review checks the curved tile 27925, hollow side studs on 11211 and
22885, and the skins and walls of curated rectangular parts. It also checks the
pan and flared back of minifig seat 4079, the cap of round tile 98138, and the
faceted rims of dishes 3960 and 4740. For the seat and dish volumes it tests
nearby parts' LDraw faces even when the neighbor has no material profile.
Inscribed volumes and a contact tolerance preserve the space inside sockets,
hollow studs and dishes. The agent receives both part IDs and world positions
for each reported intersection and must repair the model before publication.

Regression cases cover the Peacock Car's seat tiles and backrest studs, and
the Bearded Griffin's six chair-to-chair, six chair-to-trim and two dish-rim
intersections. Review includes inherited geometry during color-only edits.
Coverage depends on the modeled features. Existing saved revisions keep their
published instructions.
