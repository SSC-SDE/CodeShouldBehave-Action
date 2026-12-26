# Changelog

## 0.1.0

- First experimental GitHub Action for public, same-repository Rust pull requests.
- Compare exact PR base and head using the digest-pinned CodeShouldBehave `v0.2.0-rc.5` engine, in a network-disabled container.
- Publish a bounded architecture, dependency and inferred-behaviour review as a GitHub job summary. No checkout, secrets, hosted backend, or retained artifact is required.
