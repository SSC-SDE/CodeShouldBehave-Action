# CodeShouldBehave Architecture Review

Review architectural changes in Rust pull requests directly in GitHub. See before/after components, changed static dependencies, inferred behavioural implications, risks and analysis gaps in the workflow summary. The Action is experimental; it does not build or run your code, authorize merges, or provide an independent accuracy or security certification.

## Install

Save as `.github/workflows/architecture-review.yml` in a **public** GitHub.com repository. The example pins [v0.1.0](https://github.com/SSC-SDE/CodeShouldBehave-Action/releases/tag/v0.1.0) by full commit.

```yaml
name: Architecture review
on:
  pull_request:
    types: [opened, synchronize, reopened]
permissions: {}
concurrency:
  group: csb-${{ github.workflow }}-${{ github.event.pull_request.number }}
  cancel-in-progress: true
jobs:
  review:
    runs-on: ubuntu-24.04
    timeout-minutes: 6
    steps:
      - uses: SSC-SDE/CodeShouldBehave-Action@ba32727b6a311d99e41972381a73e8fa8a0496c6 # v0.1.0
```

Open the PR's **Checks** tab, select the architecture review workflow, then open **Summary**. Findings are advisory and don't fail the job. Unsupported or incomplete coverage is labelled; an engine, containment or integrity failure fails the step. No checkout, API key, account, write permission, repository secrets, service or database setup is needed. Do not use `pull_request_target` or mark this advisory workflow as a required merge check.

[GitHub Marketplace](https://github.com/marketplace/actions/codeshouldbehave-architecture-review) · [Synthetic PR](https://github.com/SSC-SDE/CodeShouldBehave-Action/pull/1) · [Rendered review screenshot](https://github.com/SSC-SDE/CodeShouldBehave-Action/releases/download/v0.1.0/csb-marketplace-action-review.png)

### Summary on the development branch

The summary leads with build-time and runtime changes and a review question when supported. Expand the perspectives, architecture, or **Coverage and provenance** for detail. A supported early return adds a sequence and input comparison. These describe source paths, not measured execution.

The default link compares the exact commits on GitHub. If you already publish a report, set `report-url` to `https://OWNER.github.io/REPO/reports/${{ github.event.pull_request.head.sha }}/` using the lowercase owner and exact repository name. The Action validates the URL format, not availability. It does not upload or host a report. The v0.1.0 pin above retains the original summary.

### Scope and runner requirements

- GitHub.com public, same-repository PRs only. Cross-repository forks and private PRs are skipped, not silently passed as reviewed. GitHub can also withhold runs for merge conflicts or pending workflow permissions. Review trigger permissions and protect workflow files in your repository.
- The comparison is the two exact event snapshots, **not** a merge-base comparison or GitHub's synthetic merge commit. If the base diverged, the result can include changes introduced on the base side that are not present on the PR branch.
- Verified on standard GitHub-hosted Ubuntu Linux AMD64 (`ubuntu-24.04`) and ARM64 (`ubuntu-24.04-arm`). A compatible **trusted, disposable** Linux self-hosted runner needs Python 3, Git, native architecture, non-root job user and the local Docker Engine socket. It is not separately qualified. No macOS, Windows, GitHub Enterprise Server, remote/rootless Docker or emulated platform support is claimed.
- Rust static analysis only. The released v0.1.0 Action uses RC5. The development branch uses RC6 with the existing fetch, engine resource and report size limits. Unsupported and unresolved constructs can hide changes.

### Privacy and cost

No publisher-operated service, telemetry, account, external database, cache or artifact upload. The runner fetches public committed objects over HTTPS from the source repository on GitHub and downloads the pinned public image from GHCR. Analysis uses a read-only object store, no network, and temporary storage; a bounded projection is retained by GitHub as the workflow summary. See [privacy and security](SECURITY.md).

The Action is free; standard public GitHub-hosted runners are [eligible for free compute](https://docs.github.com/en/billing/concepts/product-billing/github-actions). Larger runners can cost money. Private repositories are not supported by this release; any private GitHub Actions usage otherwise remains subject to the repository owner's included usage and billing controls. Self-hosted machines can have operator costs.

[Support and non-sensitive bugs](https://github.com/SSC-SDE/CodeShouldBehave-Action/issues) · [engine release and Linux CLI](https://github.com/SSC-SDE/CodeShouldBehave/releases/tag/v0.2.0-rc.5) · [RC5 container](https://github.com/SSC-SDE/CodeShouldBehave/pkgs/container/csb) · [synthetic A2 demo](https://ssc-sde.github.io/csb-a2-demo/)
