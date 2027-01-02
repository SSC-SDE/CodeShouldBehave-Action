# Qualification scope

## Released v0.2.1

[Hosted qualification](https://github.com/SSC-SDE/CodeShouldBehave-Action/actions/runs/53285322272) passed on Linux AMD64 and ARM64 for `0c0d4874f857f40a31e90ce2937b7bbe32ac966d`. Both GitHub summaries rendered the inline sequence. The [synthetic comparison](https://github.com/SSC-SDE/CodeShouldBehave-Action/pull/4/files) exercises an early return before a direct call. The engine is unchanged: RC6 index `sha256:a04f547c4e765174ab1142dfe48a46207b607fcb37b335c34f389512c75d3970` (platform digests in `run_review.py`).

## Released v0.1.0

This experimental Action uses the published RC5 Rust engine (`34727978fa72bac19cadc61161115e710c9b14d5`), not the hosted Checks-only branch (`bafc8117ba875ec293ba6ea7e575ec8f39160f1a`). The wrapper uses the Checks-only presentation principles (bounded rows, guarded labels, fixed inference language) with the verified RC5 local artifact schema. The root composite supplies metadata and one invocation; the engine runs inside the existing pinned OCI image to avoid an unbounded bare CLI process. A JavaScript Action would add a runtime and dependency bundle without improving this boundary. A Docker-only Action would not give the wrapper the same explicit fetch-then-network-off boundary.

Published OCI index: `sha256:9f8218b1961cc0edfc2318f561b2ab934db32aa6bcf8045cfb2bc36a23283030`.

| Platform | Engine manifest (SHA-256) |
| --- | --- |
| Linux AMD64 | `1a78e6b06e57c45023cae389895d8f7db4bb913718f46ddadd4d66ce9aaccfe9` |
| Linux ARM64 | `5d7d6f13e3e0e46fb8f51af4957ad824f2583eb0d327a1a5681da9cc0673d333` |

Pin the platform manifests and verify the embedded engine version at run time. RC5 licenses, third-party notices and SBOMs ship with the [original binaries and images](https://github.com/SSC-SDE/CodeShouldBehave/releases/tag/v0.2.0-rc.5); nothing is rebuilt or repackaged into this Action.

## Gate disposition

- Still applicable: exact-input provenance, immutable engine distribution, security/containment, bounded output, truthful incomplete/failure states, real GitHub Actions and rendered summary evidence, no new publisher spending, and supported-platform qualification.
- Hosted-profile only, deferred rather than waived: App registration/installation consent, Checks API write authorization, hosted private viewer, polling/webhook admission, OAuth, entitlement/seller lifecycle, on-call availability and operational SQLite. No App registration, grants, marketplace draft, or RC5 artifacts change.
- ADR-005 independent M1 ground truth and held-out acceptance remain incomplete. This Action does not grant production or accuracy qualification and is not represented as a substitute for independently benchmarked analysis.
