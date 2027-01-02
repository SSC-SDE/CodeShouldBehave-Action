# Changelog

## 0.2.2 (candidate)

- Report incomplete coverage when RC6 records comparison warnings, file notes or truncated findings. Show counts rather than private messages.
- Keep the same RC6 platform digests, workflow permissions and advisory behaviour. Engine failures still fail the step.

## 0.2.1

- Lead with the behaviour change and a review question. Show supported before/after sequences inline, followed by build-time and runtime consequences.
- Keep coverage warnings visible. Expand input comparisons, paired perspectives, architecture and provenance on demand. No engine or permission changes.

## 0.2.0

- Lead with build-time and runtime changes and a review question. Expand perspectives, supported before/after sequences, architecture and coverage as needed.
- Compare exact commits by default, or link to an existing revision-specific GitHub Pages report with `report-url`.
- Use the pinned CodeShouldBehave `v0.2.0-rc.6` engine. No new workflow permissions or report uploads.

## 0.1.0

- First experimental GitHub Action for public, same-repository Rust pull requests.
- Compare exact PR base and head using the digest-pinned CodeShouldBehave `v0.2.0-rc.5` engine, in a network-disabled container.
- Publish a bounded architecture, dependency and inferred-behaviour review as a GitHub job summary. No checkout, secrets, hosted backend, or retained artifact is required.
