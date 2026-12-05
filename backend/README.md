# BrickBuilder Backend

## Running locally

Install Python 3.10+ and Node.js 18+.
From the repository root:

```bash
npm install
npm run start:backend
```

The installer creates `backend/.venv` with Python's built-in `venv` and installs
`requirements.txt` with pip. Set `PYTHON` to your Python executable path if needed.
Pip is the default local building agent. The installer downloads the official LDraw
parts library to `~/ldraw` if needed. Set `LDRAW_DIR` to use another library folder.
The local app can save an OpenAI project key in `backend/.env`, or you can set `OPENAI_API_KEY` there before startup. For explicit Nova testing,
see the [Nova setup guide](../docs/nova-agent-builder.md).
The uv lockfile remains available for the existing Docker and CI workflows.
Keep `requirements.txt` in sync with `pyproject.toml` when changing dependencies.
The direct Python examples below use `.venv/bin/python`; on Windows use
`.venv\Scripts\python.exe`.

Pip uses worked construction [recipes](fable_agent/recipes/README.md) for
generation, editing, and draft validation. The recipe guide lists the catalogue,
search inputs, and how to test a new entry.

## Endpoints
Developer API keys are for local curl and server-side callers only. Browser clients should authenticate with Supabase JWT bearer tokens instead of sending `X-API-Key`.

### Build buddy conversation

Set `TYPESAFE_API_KEY` in the backend environment for Jev intent detection, and
`OPENAI_API_KEY` for conversational replies and gift planning. Keys stay on the
server. `BUILD_BUDDY_INTENT_MODEL` defaults to `jev-1.13.0`;
`BUILD_BUDDY_MODEL` selects the reply model.

The landing page calls `/build-buddy/intent` before acting on a message. Jev
classifies it as generation, image upload, a question, casual chat, gift planning,
or clarification using [TypeSafe's Choice API](https://docs.typesafe.ai/primitives/choice).
A bare noun such as “castle” implies generation. Questions and chat go to
`/build-buddy/reply`; upload commands offer the existing image picker. Gift
planning keeps its conversation and explicit build-prompt handoff. Decisions
below 0.5 confidence ask for clarification. Failed or invalid classification
preserves the draft and never starts a build. Both endpoints share the existing
per-identity short-window rate limit. If Jev is unavailable (including exhausted
account credits), the configured chat provider performs the same structured
intent classification. If both providers fail, no build starts.

Returning greetings are chosen once per visit from 1,000 local invitations in
`frontend/src/data/buddy-welcome-greetings.json`. Each mentions LEGO or bricks;
the current user's profile name is inserted after authentication settles.

### Brick Generation
#### /imageToBricks
```bash
image_base64=$(base64 -i test-files/png/pikachu.png) && 
curl -X POST http://localhost:8002/imageToBricks \
-H "Content-Type: application/json" \
-H "X-API-Key: <your DEVELOPER_API_KEY>" \
-d "{\"image_base64\": \"$image_base64\", \"detail_level\": 32}" \
-o pikachu_response.json
```
#### /textToBricks
```bash
curl -X POST http://localhost:8002/textToBricks \
  -H "Content-Type: application/json" \
  -H "X-API-Key: <your DEVELOPER_API_KEY>" \
  -d '{"prompt": "a cute pikachu", "model_option": "a", "detail_level": "32"}' \
  -o pikachu_response.json
```
Response with .ldr and .mpd will be in pikachu_response.json. Extract them like this:
```bash
jq -r '.ldr_content' pikachu_response.json > pikachu.ldr
```
```bash
jq -r '.mpd_content' pikachu_response.json > pikachu.mpd
```
### Brick Owl Wishlist Creation
#### /ldrToBrickOwl
```bash
curl -X POST http://localhost:8002/ldrToBrickOwl \
  -H "Content-Type: application/json" \
  -H "X-API-Key: <your DEVELOPER_API_KEY>" \
  -d '{
    "ldr_content": "<your LDR file content here>",
    "brickowl_api_key": "your_brickowl_api_key",
    "user_email": "your_email@example.com"
  }' \
  -o brickowl_response.json
```
### LDR and MPD functions
#### /partToMpd
```bash
curl -X POST "http://localhost:8002/partToMpd" \
  -H "Content-Type: application/json" \
  -H "X-API-Key: <your DEVELOPER_API_KEY>" \
  -d '{"part_number": "3006", "color": 147}' \
  -o part_output.json
```
#### /ldrToMpd
```bash
curl -X POST "http://localhost:8002/ldrToMpd" \
  -H "Content-Type: application/json" \
  -H "X-API-Key: <your DEVELOPER_API_KEY>" \
  -d "$(jq -n --arg ldr_content "$(cat test-files/ldr/pikachu.ldr)" '{ldr_content: $ldr_content}')" \
  -o mpd_output.json
```
#### /resizeModel  
```bash
curl -X POST "http://localhost:8002/resizeModel" \
  -H "Content-Type: application/json" \
  -H "X-API-Key: <your DEVELOPER_API_KEY>" \
  -d '{"generation_id": "your_generation_id", "detail_level": 16}' \
  -o resize_output.json
```
#### /promptEditModel
```bash
curl -X POST http://localhost:8002/promptEditModel \
  -H "Content-Type: application/json" \
  -H "X-API-Key: <your DEVELOPER_API_KEY>" \
  -d '{"generation_id": "your_generation_id_here", "edit_prompt": "make it red and add a hat"}' \
  -o edited_model_response.json
```
#### /llmRender
Recolor an existing xyzrgb file to better match one or more reference images. Requires
`OPENAI_API_KEY` and, when the generation does not already have all directional
references, `FAL_KEY`.

The model is first split server-side into up to `max_segments` (default 16) contiguous
segments. Splitting combines colour structure (clustered in CIELAB with lightness
down-weighted, so shading does not split a part) with geometry (a distance-transform
watershed that separates thick cores joined by thin necks, so same-coloured parts such as
a head and torso still split). Small high-contrast features (eyes, mouth, buttons, logos,
jewelry, shirt patterns) are protected from speckle removal, and same-coloured pieces of
one feature (both eyes, all buttons) share a single segment; the scene summary flags these
with `is_detail` and `island_count`. Unless `check_segmentation` is false, the LLM then
reviews the labelled preview against the reference image(s) and may merge segments that
are fragments of one part or ask for a segment spanning several parts to be re-split
deterministically. This runs as a verification loop: after each round's adjustments the
preview is re-rendered and reviewed again (with the earlier rounds' changes in the prompt)
until the LLM returns `good`, a round changes nothing, the segmentation repeats an earlier
one, or `max_segmentation_rounds` (default 3, max 5) is reached. Applied changes are
reported in `segmentation_adjustments` (each tagged with its `round`; segment ids there
refer to the segmentation the LLM reviewed in that round), alongside `segmentation_rounds`
and `segmentation_stop_reason` (`good` | `no_change` | `cycle` | `max_rounds` | `error`).
Before rendering, the endpoint also loads any saved front, back, side, and top reference
images for the generation. Missing views are created with Nano Banana Lite Edit, copied to
Supabase Storage, saved in `generations.reference_images`, and included alongside the
request's reference image(s). A labelled multi-view preview of the final segments plus
every reference image (request-supplied and generated) is sent to OpenAI, which returns
one colour per segment. `applied_rules` in the response lists each segment's inferred part
name, reason and colour. Reference images can be given as `reference_image_url`,
`reference_image_urls` (max 4 combined), or both.

Optional env vars: `OPENAI_LLM_RENDER_MODEL`, `OPENAI_LLM_RENDER_REASONING_EFFORT`
(default `medium`), `OPENAI_LLM_RENDER_TIMEOUT_SECONDS` (default `240`). Set the
model per-request instead via the `model` field. Any OpenAI model name is sent
to OpenAI; a `claude-...` model name (e.g. `claude-fable-5`) is sent to
Anthropic's Messages API instead, and requires `ANTHROPIC_API_KEY` (see also
`ANTHROPIC_LLM_RENDER_MAX_TOKENS`, default `8192`, and
`ANTHROPIC_LLM_RENDER_TIMEOUT_SECONDS`, default `240`). If the Anthropic key is
scoped to a workspace, also set `ANTHROPIC_WORKSPACE_ID` (from the Anthropic
Console under Settings > Workspaces), or requests fail with
"API key is not scoped to a workspace".

`POST /llmToBricks` ("LLM Render" in the app) accepts a text prompt, a base64
image, or both, plus an optional `model`, and asks that Claude or OpenAI model to
design a brick model. The asynchronous generation then follows the normal
artifact flow: LDR validation, MPD packing, parts-list creation, Supabase
upload, and `/generation/{id}` polling.

`model` must be one of the allow-listed IDs in `SUPPORTED_MODELS`
(`src/requests/llmToBricks.py`): `gpt-6-astra` (default), `claude-opus-5-5`, `claude-opus-5`,
`claude-sonnet-5`, `claude-fable-5`, `gpt-5.6-sol`, `gpt-5.6-terra` or `gpt-5.5`.
Claude models use `ANTHROPIC_API_KEY` (and optional `ANTHROPIC_WORKSPACE_ID`)
through the Messages API; OpenAI models use `OPENAI_API_KEY` through the
Responses API. Both go through the same provider-neutral tool conversation in
`src/utils/llm_tool_conversation.py`. Configure it with `LLM_TO_BRICKS_MODEL`
(default model when the request omits one), `LLM_TO_BRICKS_MAX_TOKENS` (default
`65536`), `LLM_TO_BRICKS_TIMEOUT_SECONDS` (default `600`, per model call) and
`LLM_TO_BRICKS_OPENAI_REASONING_EFFORT` (default `medium`).

Generation cards display a single 1–8 word activity summary of newly streamed
text, provider-exposed reasoning summaries, and streamed design arguments. Claude
uses `thinking.display=summarized` so its thinking text is actually delivered.
Claude tool arguments also use `eager_input_streaming` to deliver shapes as they
are written instead of waiting for the complete shape array.
A separate worker requests an update when new output forms a useful thought or
shape specification, without a fixed refresh interval or blocking the design stream.
The latest summary is saved in the private output snapshot and replayed on reconnect.
Server reads use fresh, short-lived signed downloads to bypass stale CDN upsert
caches; these URLs are never sent to browser clients. Failures retain
the last summary; cancellation stops the summary worker. `GENERATION_PROGRESS_MODEL`
overrides the summary model: by default it uses `gpt-5.6-terra` with reasoning off
when an OpenAI key is configured, otherwise `claude-fable-5` with low effort and
the Anthropic key. Each request uses at most the latest 4,000 characters of new
output, 1,500 characters of subject/design context, and an eight-second deadline.
Automatic model names use 1–3 words describing the subject, without construction
terms such as “brick-built.” Existing saved and user-edited names are preserved.
Active cards calculate “Building for …” from the generation's stored `created_at`
timestamp, so the elapsed time continues through navigation and page reloads.
The activity icon follows the current summary (painting, shaping, measuring,
checking, connecting, rendering, packing or saving).
Apply `20261001000001_generation_duration.sql` to store
`generations.generation_duration_seconds` at the first successful completion.
The database trigger covers all pipelines and preserves the recorded duration
through later metadata updates or resizing. Historical completed rows remain
null because their original completion time cannot be inferred from `updated_at`.

By default (`LLM_TO_BRICKS_MODE=design`) the model does not write LDraw
coordinates. It submits a voxel design (boxes, ellipsoids, cylinders and
per-layer pixel maps on a stud grid, in brick or plate layers, using only colors
from `gobrick_colors.csv`). This skips image-to-3D reconstruction and mesh
voxelization, while still using colored voxels internally.

`src/utils/brick_design.py` builds a draft for validation and LLM review:

1. rasterize the shapes; reject parts that float (reported in design coordinates)
2. hollow solid volumes to a 2-stud shell (open bottom)
3. pack voxels into standard bricks/plates layer by layer, alternating bond
   direction, placing overhangs and one-stud columns first and preferring
   bricks that bond to the grounded structure
4. back-fill hidden interior around anything still floating and re-pack; with
   `base_color`, a plate base is packed last to tie separate parts together
5. report loose bricks, weak joints and separate pieces back to the model, with
   two isometric preview renders for a review round
6. order the build steps with the voxel2brick stability reordering so no step
   contains a floating part (overhangs are placed after what they hang from)

The accepted design's solid voxels are then passed to
`_convert_design_voxels()` in `src/requests/llmToBricks.py`. It writes an XYZRGB
file and calls the shared `glb2brick` / `voxel2brick` pipeline with
`xyzrgb_path`, bypassing GLB voxelization. This converter performs the final
brick packing and support repair used by image-based builds; its LDR, rather
than the draft packer's output, becomes the final artifact. The LLM review
receives the converter's actual brick count to check the requested budget.

The model's solid voxels (un-hollowed, without the plate base; plate layers
merged three to a brick layer) are saved in the voxel pipeline's xyzrgb format
as both `xyzrgb_url`, which the block editor loads and its saves replace, and
`design_voxels_url`, the untouched source `/resizeModel` rescales (up or down)
for later resizes. `detail_level` is updated to the voxels' longest axis so the
resize slider starts at the model's real size.

Overlapping or off-grid bricks can't occur in this mode. Build errors go back to
the model as tool errors (`LLM_TO_BRICKS_DESIGN_MAX_ATTEMPTS`, default `3`); on
the last attempt unsupported bricks are recolored or dropped instead of failing.
The model then reviews the renders and accepts or revises
(`LLM_TO_BRICKS_DESIGN_REVIEW_ROUNDS`, default `1`; `0` skips the review).
`detail_level` supplies a size reference in studs (clamped to 12-64); the model
may choose a smaller grid to meet the brick budget.

`LLM_TO_BRICKS_MODE=direct` keeps the original raw-LDraw path. Its output is
audited with `audit_ldraw` (overlaps, off-grid and floating bricks/plates) and
the model gets `LLM_TO_BRICKS_DIRECT_FIX_ROUNDS` (default `1`) chances to
correct it.
```bash
curl -X POST http://localhost:8002/llmRender \
  -H "Content-Type: application/json" \
  -H "X-API-Key: <your DEVELOPER_API_KEY>" \
  -d '{
    "generation_id": "00000000-0000-0000-0000-000000000000",
    "xyzrgb_url": "https://example.com/model.xyzrgb",
    "reference_image_urls": ["https://example.com/reference.png", "https://example.com/reference-side.png"],
    "prompt": "match the character colors, preserving the model shape",
    "max_segments": 16,
    "check_segmentation": true,
    "max_segmentation_rounds": 3,
    "include_preview": false
  }' \
  -o llm_render_response.json
```
#### /estimatePrice
```bash
curl -X POST http://localhost:8002/estimatePrice \
  -H "Content-Type: application/json" \
  -H "X-API-Key: <your DEVELOPER_API_KEY>" \
  -d @test-files/json/estimate_price_test_request.json \
  -o price_estimate_response.json
```

## Testing
### Run LLM render against the local backend

Start the backend first with `npm run start:backend` from the repository root. Its `.env` must contain
`OPENAI_API_KEY`, `FAL_KEY`, and your Supabase settings. Then pass the UUID of an
existing completed generation; the command automatically uses that generation's
`xyzrgb_url` and processed reference image:

```bash
.venv/bin/python -m src.cli.llm_render YOUR_GENERATION_UUID
```

If `DEVELOPER_API_KEY` is set in `backend/.env` or your shell, it is sent
automatically. Otherwise, pass it explicitly with `--api-key`. Successful runs create
`llm_render_response.json` and `llm_render_output.xyzrgb` in the current directory.

You can override the saved inputs or target a deployed backend:

```bash
.venv/bin/python -m src.cli.llm_render YOUR_GENERATION_UUID \
  --api-url https://your-backend.example.com \
  --api-key "$DEVELOPER_API_KEY" \
  --xyzrgb-url https://example.com/model.xyzrgb \
  --reference-image-url https://example.com/reference.png \
  --include-preview
```

Run `.venv/bin/python -m src.cli.llm_render --help` for all output, prompt, and
segment options.

### Run glb2brick from cmd line to bypass .glb generation
```bash
.venv/bin/python -m src.utils.conversions.glb2brick ./test-files/glb/pikachu.glb --voxel-size 30
```
### Run glb2brick with xyzrgb file (bypassing glb voxelization)
```bash
.venv/bin/python -m src.utils.conversions.glb2brick ./test-files/glb/pikachu.glb --voxel-size 36 --xy
zrgb ./lambo-no-bottom.xyzrgb 
```
### Stripe Webhook testing
```bash
stripe login
```
```bash
stripe listen --forward-to localhost:8002/stripeWebhook
```
Read output and make sure STRIPE_WEBHOOK_SECRET is correct in `.env`. Restart local server if necessary
```bash
.venv/bin/python local_run.py
```
```bash
stripe trigger checkout.session.completed
```
can view events at `https://dashboard.stripe.com/acct_1SRdqKBSm75IitZv/test/workbench/events`

## Parts Used
### Colors
Colors used are in `gobrick_colors.csv`
### Part Types
Part types used are in `brick_library.json`

## ChatGPT and Claude MCP connector

The optional authenticated `/mcp` endpoint exposes the existing LLM generation
and edit pipeline to remote AI clients. See [deployment, OAuth, and client setup](../docs/mcp-connector.md).
It is disabled until `MCP_ENABLED=true` and the documented Supabase/Railway
configuration is complete.

## Support form emails

Tools → Support sends to `support@brickbuilder.ai` through `POST /support-email`.
It uses `RESEND_API_KEY` and `SUPPORT_EMAIL_FROM`, falling back to
`GENERATION_NOTIFICATION_FROM` for the sender. The entered address is Reply-To.
No database migration is needed.

The backend derives the user ID from account or guest authentication and includes
the currently viewed accessible generation, or the latest three owned models.
Model lookup failures do not block support mail. Provider failures return a
retryable error; the form retains the draft and offers the direct email link.
Tests mock the email provider and do not send real messages.

## Generation completion emails

Landing cards let each owner request one email for an active generation. Signed-in
owners use their account email; guests enter an address without signing in or
joining a newsletter. Apply
`supabase/migrations/20261005010000_generation_notification_email.sql` before
deploying the API. The new notification columns and durable outbox are private
to the backend service role; public model responses never include the address.

Set these on the BrickBuilder **API service**, not the Nova service:

- `RESEND_API_KEY`: existing Resend sending key.
- `GENERATION_NOTIFICATION_FROM`: `BrickBuilder <no-reply@info.brickbuilder.ai>`.
- `GENERATION_NOTIFICATION_ORIGIN`: `https://brickbuilder.ai` in production; the staging frontend URL in staging.
- `GENERATION_NOTIFICATION_WORKER=true` on hosted API instances. Local previews
  default to disabled so they cannot consume shared staging/production mail.

Verify the notification subdomain in Resend with its requested DNS records and
disable open/link tracking for that domain. Keep links on the real BrickBuilder
frontend domain. No emails are sent until the sender and key are configured.
The outbox snapshots the recipient, title and frontend origin on completion,
leases delivery across API replicas, retries transient errors, and uses one
Resend idempotency key per generation. Retries stop before Resend's 24-hour
idempotency window expires. Permanent errors/suppressions stop retries. Requests
are limited to three generations per recipient per rolling day.

Completion emails display the saved finished-model preview, linked to the exact
generation. Apply `20261005140000_generation_email_preview.sql` after deploying
the image-aware worker: it freezes the preview URL on the first delivery attempt
so subsequent model edits cannot change retry payloads. When a preview is
unavailable, the email still includes the model link.

## Guest generation allowances

Hosted guests receive **75 lifetime credits** per browser identity and network:
**5 All parts builds or 75 Basic builds, or a mix**. Basic builds/AI edits cost 1;
All parts and AI mesh generations/edits cost 15. Either exhausted balance requires
sign-in. Failed/canceled builds refund credits once without erasing provider spend.
Imports and manual edits consume no guest credits. Deleting or claiming models
and moving into another month do not renew the trial. Supabase anonymous-auth
JWTs are not accepted as signed-in accounts. One active job and the global AI
spending guard still apply; billing-enabled guest access has no extra daily cap.

Apply `20261023020000_guest_credit_allowance.sql` and then
`20261023030000_generation_retry_guard.sql` after the existing billing and
personal-provider-key migrations. Deploy the API first so it recognizes the new
quota error, then apply/record the migration and verify the frontend messaging.
The standalone embedded development store keeps its older attempt-based limits;
this hosted billing migration is tested separately against real PostgreSQL.

The guest-session bearer secret proves ownership of private models. Its hash is
the generation's `user_id`. The new `guest_credit_usage` and
`guest_credit_charges` tables are service-only and preserve allowance usage after
ownership changes or deletion. Each reservation atomically charges both the
browser and network identities before admitting the generation. The transport
field `generations.guest_ip_hash` is cleared before storage; the private charge
ledger retains its HMAC for refunds, never for authorization or model access.

The old `generation_guest_usage` and `anonymous_users` counters remain for audit.
Known historical model modes are weighted at 1/15 credits. Attempts without a
remaining mode record retain one credit each, including historical network counts
whose hashes were not stored on models. Old non-network identities remain legacy
records and are never reinterpreted as current network hashes. No allowance is
reset by this migration.

### Failed/canceled build guard

Five unsuccessful AI attempts within a rolling 24 hours pause new
BrickBuilder-funded AI work. The pause applies to all account plans, internal
accounts and guest browser/network identities. Credits still refund, but provider
spend remains reserved. Personal API-key work and non-AI tools are exempt.
`generation_retry_attempts` is a private ledger independent of model deletion,
ownership and billing resets; a claimed guest model also carries its history to
the account. Deleting active work counts as unsuccessful. Completed work releases
its slot, and pending work reserves remaining slots to prevent parallel bypasses.

The database enforces both admission and status/deletion updates under consistent
identity locks. Rejected admission rolls back all reservations. The API returns
429 with `Retry-After` for a cooldown and localized pet guidance in the frontend;
temporary pending-slot rejections ask the user to wait for running work. Neither
offers an upgrade as a way around the pause. Failures after admission count even
when provider cost is unknown; rejected requests before admission do not count.
Historical failed jobs use their admission time. This guard does not establish a
person's identity across separate accounts, so the global budget remains necessary.

`start.sh` selects `GUEST_IP_SOURCE=railway` when `RAILWAY_ENVIRONMENT_ID` is set.
It disables Uvicorn's proxy-header rewriting and validates Railway's single
`X-Real-IP` header, which its public HTTP edge overwrites. Never expose this
listener through a public TCP proxy, and treat other services on Railway's
private network as trusted: they bypass the HTTP edge. On other deployments,
`GUEST_IP_SOURCE=peer` (default) uses the socket peer and ignores forwarding
headers; configure a trusted ingress before using another reverse proxy.
See [Railway's ingress contract](https://station.railway.com/questions/security-clarification-x-forwarded-for-fb0bba28)
and [public networking specifications](https://docs.railway.com/networking/public-networking/specs-and-limits).

Set a stable random `GUEST_IP_HASH_SECRET` on every API replica. If omitted, the
existing `SUPABASE_SERVICE_ROLE_KEY` is used. Rotating that key changes network
identities unless a dedicated stable secret was already configured. IPv4-mapped
IPv6 is normalized; IPv6 addresses share a /64 counter to prevent privacy-address
rotation from refreshing the trial. No raw IP is persisted. Missing/invalid
network identity fails closed. Local embedded development uses a local-only
fallback key when neither secret is configured.

Shared Wi-Fi users share the free allowance but can sign in independently.
Switching both network and browser can still obtain another anonymous trial;
these controls do not establish a person's identity.

### Request limit analytics

`request_limit_hit` is emitted once per rejected generation admission, including
`guest_lifetime_credits` (75 credits), `daily` (10 by default), `concurrent` (3),
`generation_retry_cooldown` / `generation_retry_pending` (5 attempts), account
credit exhaustion and global AI capacity. Older attempt-based guest
errors retain their `guest_lifetime` event type. It counts blocked attempts, not
the successful request that uses the last allowance. Repeated blocked requests
count again; use unique distinct IDs for affected identities. Guest IDs represent
browser identities, not proven people. Guest events do not distinguish browser
from network exhaustion because the database intentionally returns one error.

Set `POSTHOG_API_KEY` and `POSTHOG_HOST` to the frontend's analytics project.
Environment comes from `RAILWAY_ENVIRONMENT_NAME`, then `ENVIRONMENT`, otherwise
`development`. Filter charts to `environment = production`, `service = brickai-api`.
Properties: `limit_type`, `limit_value`, `http_status`, `user_type`, `endpoint`,
`metric_version = 1`. No prompt, email, IP, network hash or exception is sent.
Legacy trackers stay disabled. Delivery is asynchronous/best effort and flushes
on shutdown; failures cannot alter admission responses. No historical backfill.

Chart: **Request limits hit per day**, event `request_limit_hit`, total count,
daily interval, last 30 days, production/service filters, breakdown `limit_type`.
A companion unique-users chart shows affected identities.

### Verified email signups

The production-only reconciliation worker runs at startup and every 15 minutes
using Supabase's paginated admin user list. It emits `verified_email_signup` for
non-anonymous users with primary provider `email` and `email_confirmed_at` set.
Event time is confirmation time, not account creation or last login. Google-primary
accounts and pending records are excluded. No emails, tokens or auth metadata are
exported. This measures verified accounts, not OTP submissions or login events.

Historical confirmations are reconciled too. Deterministic event UUIDs survive
restarts; the daily unique-user graph also prevents retry duplicates inflating
counts. A process-local delivered set avoids repeated sends during normal operation;
failed synchronous delivery retries on the next poll. The worker runs only with
`RAILWAY_ENVIRONMENT_NAME=production` and `POSTHOG_API_KEY` configured.
Chart: **Verified email signups per day**, event `verified_email_signup`, unique
users, daily interval, production/service filters. Deleted accounts cannot be
reconstructed; later provider/email changes can affect retained auth records.


### Personal OpenAI / Anthropic API billing

Apply `supabase/migrations/20261023010000_user_provider_keys.sql` before deploying
this API and frontend. Configure `PROVIDER_KEYS_ENCRYPTION_KEY` as a separate,
backend-only Fernet key (generate using `Fernet.generate_key()` from Python's
`cryptography.fernet`). Store it in the deployment secret manager, never a frontend
variable, repository, or database. Keep a protected backup: replacing it without
re-encrypting existing rows makes saved keys unreadable.

JWT-authenticated users can add/remove keys via `/provider-keys/{provider}` and
choose billing/confirmation preferences via `/provider-keys/preferences`. Reads
return provider availability and preferences only. Key ciphertext is bound to the
account and provider; both tables deny direct browser access. Keys are decrypted
only on the backend and passed to the private Nova runtime or provider client.
Nova's tenant configuration is private operational storage and must also be
protected with encrypted volumes/backups and service-only access.

Basic and All parts requests explicitly select `billing_source: personal` after
the browser's confirmation (or saved don't-ask preference). The server requires a
saved key for the selected model; it never falls back to a BrickBuilder key.
Personal jobs bypass wallet charges, platform AI reservations, and daily quotas,
but retain concurrency and per-generation safety limits. Legacy API clients that
omit the source continue using BrickBuilder billing. Jev retains the shared key;
image-to-3D providers and standalone buddy conversations retain existing billing.

Changing keys or billing sources on a completed Nova build imports its geometry
into a fresh private session. Unfinished builds require their original source/key
or a new build. No subscription OAuth credentials are accepted by this feature.
