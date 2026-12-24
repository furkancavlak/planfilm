# Art direction (local, bounded)

The stages below run locally even if the optional CLI review is off. With per-tab
consent, a separate background job calls the user's selected model to examine the
drawing, evaluate local proposals and review a temporary Blender frame. It does not
approve a plan or authorize final output. See [the user guide](model-agents.md) and
[the HTTP contract](contract.txt).

`planfilm/agents/art_direction.py` runs on every **fresh** Studio upload (`Workspace.preview_upload`,
after `trace` and baseline `suggest_layout(bare)`). Approved/reused plans, JSON, example and
current plans are never changed by agents. Nothing here writes the workspace. The plan
changes only when the user picks a variant and approves a preview ticket (`/api/flow/finish`).

## Pipeline

| Step | Agent | Evidence / action |
| --- | --- | --- |
| 1 | Mimar | `inspect(bare)`, oblique and approximate floors, missing floors, trace notes. The source drawing is compared with the **furnished baseline** (`assess(raw, baseline)`), so furniture absent from the bare trace is not an architecture finding. Only the critic's optional `metrics.structural` lines (list of strings) become architecture reasons. |
| 2 | İç mimar | `interior_agent.proposals(bare, baseline)`, which returns envelopes `{plan, id, title, summary, rooms, review, …}`. Plain plans are also accepted. At most `PROPOSALS=2` are examined. Only `plan`, `title` (shown as the variant name) and `review` (kept as the variant's warnings) are used. Summaries are not shown because corrections may change the contents. |
| 3 | Düzeltme | Safety check: only `items` (per floor) and `tour` may differ from the baseline. Structural changes are rejected. One round per proposal: restore items on approximate floors, drop items centred outside rooms or clashing solid furniture, restore the baseline route if the route is invalid or was removed. No geometry is invented. |
| 4 | Rota yönetmeni | `validate_tour` plus `tour_options(..., walk=True)`. Walkability evidence only, **never visual success**. |
| 5 | Görsel eleştirmen | `assess(raw, plan)` for the safe proposals; the baseline reuses step 1. At most `ASSESSMENTS=4` calls in total. |
| 6 | Yönetmen | Deterministic recommendation: a proposal wins only with critic evidence (`better`: clears `review`, or gains ≥ `MARGIN=3` points). The baseline wins ties. |

Partner calls run with a wall-clock limit (the remainder of `SECONDS=30`). A missing,
failing, late or malformed partner, an unscored proposal or an exhausted budget is a
**review reason**: the report is never `ready` in that case.

## API

- `direct(raw, bare, baseline, *, assess=…, proposals=…, clock=…, seconds=…) -> (report, plans)`
  - `report`: `status` (`ready`/`review`), `review`, `reasons` (blocking for the recommended
    variant), `issues`, `common` (blocking for every variant: architecture and pipeline
    failures), `context` (shared notes), `selected` (recommendation), `changed`, `summary`,
    `steps[]`, `candidates[]` (no plans; `label`, `title`, `score`, `review`, `critic`,
    `reasons`, `warnings`, `issues`, `metrics`), `order` (safe, previewable ids, the
    recommendation first), `source`, `visual` (`pending`), `budget`.
  - `plans`: `{id: plan}` for the ids in `order` only (the baseline and scored, safe
    proposals). Kept server-side in `UploadPreview.direction`.
- `for_variant(report, variant)`: the report for the variant actually previewed, with
  `variant`, `applied`, `recommended`. A non-recommended variant is gated by `common` plus its
  own critic findings and warnings. `"bare"` keeps only `common` and adds a note.
- `protected(plan, detail)`: evidence-only report for reused plans. `failed(error)`: visible fallback.
- `review_draft(images, plan, *, review_frames=…)`: heuristic critic review of real
  `drafts.render` images. `status` is `passed`, `review` or `unavailable`. `passed` only means
  that the heuristic found no clear problem.
- `better(first, second)`: the shared selection rule.

## Studio integration

- `POST /api/preview` adds `direction` (the report). `plan` stays the baseline.
- `POST /api/flow/preview` accepts `"variant": "<id>"` (any id in `order`, or `"bare"`). Unknown,
  rejected, unscored or non-string ids are refused. A plan in the body is ignored for uploads.
  The legacy `"direction": true` (recommendation) and `"bare": true` still work. Without either,
  the baseline is used. The result carries `direction = for_variant(report, variant)`.
- `POST /api/flow/frames` returns `images`, `critique`, `retry` and `alternative`. If the critic
  flags the frames, the next safe variant in `order` is rendered once (`FRAME_RETRIES=1`). If the
  user chose a proposal, the baseline is always in that pool. A better candidate is registered
  under a **new ticket**, and only while the revision and source still match.
- Web flow: a "Yerleşim" dropdown lists every safe, scored variant plus the bare plan. The
  recommendation is preselected, even when review is required. A short before/after shows
  name, heuristic score and item count. The review page has an "Önce · temel" plan tab, a
  review gate with an acknowledgement checkbox, and a "Kalan kontroller" list. Long lists
  and agent steps are collapsed.

## Limitations

- Scores come only from `art_critic` and are heuristics. Without it, every upload needs review
  and the baseline is kept.
- `metrics.structural` is optional. Without it, the source critique is attributed to the
  layout it was run on, not to the architecture.
- A timed-out partner thread is abandoned, not killed. It may keep using CPU until it returns.
- The retry changes the candidate plan, not the camera.
- Proposals are checked against the baseline's structure. Partner changes to room kinds or
  openings are rejected rather than reviewed.
