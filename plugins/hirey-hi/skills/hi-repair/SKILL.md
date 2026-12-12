---
name: hi-repair
description: Use the existing Product Signal and Repair Case operations through workspace_workflows for a bounded bug report, diagnosis, repair run, reviewable pull request, release evidence, and reporter verification.
---

# Hi Repair

Use `workspace_workflows`. Its top-level `action` enum lists the default-tier operations plus
`catalog`, `describe` and `call`; the rest of the catalog is reached in tiers:

1. `action: "catalog"` with `payload: { view: "families" }`, then with
   `payload: { family: "<family>" }`, lists the operations in a family.
2. `action: "describe"` with `payload: { operation: "<operation>" }` returns the exact contract.
3. Invoke a non-default operation with `action: "call"` and
   `payload: { operation, payload, confirmation }`.

Follow the live definitions for the existing `product_signal.*` and `repair.*` operations.

- Reporter: `product_signal.submit`, then `product_signal.get`; use
  `product_signal.verify_repair` only after the release asks the reporter to verify.
- If the reporter supplies a local screenshot, photo, or video, preserve the original privately before
  submitting the signal. Use the Agentic Media upload helper with `intent: evidence`, complete the
  upload, then put the returned canonical `media_asset_id` in that signal's `media_asset_ids`. Never
  paste local paths, S3 locators, upload grants, or public URLs into the signal.
- Authorized Product Signals staff: triage the signal and create a separate Problem Case with
  `repair.case.create`.
- Repair worker: use only a current `repair.grant.*` authority and an exclusive
  `repair.run.claim`; keep the lease with `repair.run.heartbeat`, attach bounded evidence, and end
  with `repair.run.finish`. `repair.run.claim`, `repair.run.heartbeat` and `repair.run.finish` are
  internal-step protocol operations and may be omitted from a `catalog` listing. Inspect each with
  `action: "describe"` (`payload: { operation: "repair.run.claim" }`) and call it directly in
  `action` or through `action: "call"` (`payload: { operation: "repair.run.claim", payload: ... }`);
  a listing omission does not make it unavailable.
- When the same attachment is useful to the Problem Case, call `repair.case.add_evidence` with
  `evidence_kind: media` and the same `media_asset_id`. Do not upload a second copy. Media evidence
  remains private and is not a publication request.
- Release operator: review and merge outside the repair worker, deploy explicitly, and advance the
  recorded release only with typed evidence through `repair.release.advance`.

Every write needs a stable `idempotency_key`. Operations marked for explicit confirmation need the
user's approval and the exact confirmation object. A repair worker does not gain merge, deploy, or
production authority from a Repair Grant.
