# Contributing

Start with the [development guide](docs/build.md) and [architecture and decisions](docs/decisions.md). Agents should also follow [AGENTS.md](AGENTS.md).

- Work is tracked in GitHub issues; the [roadmap epic](https://github.com/gregose/esp-of-the-beholder/issues/22) links current work. Use one issue per change and reference it in the branch, commits and pull request (`Closes #N` when appropriate).
- Build and run host tests in the pinned SBX environment described in the development guide. In the pull request, describe the behavior change and validation, including which board was tested and what remains unverified.
- For changes to vendored ScummVM, follow the [ScummVM workflow](docs/scummvm.md) and record them in the [downstream modifications record](docs/scummvm-downstream.md).
- Never commit or attach DOS game files, extracted game assets, personal saves, unreviewed serial logs, credentials or device identifiers. Use the [neutral screenshot saves](docs/build.md#screenshot-save-neutral-party) for captures.
- Contributions are accepted under the project's existing license, GPL-3.0-or-later (see [LICENSE](LICENSE) and [third-party notices](THIRD_PARTY_NOTICES.md)).

Report suspected vulnerabilities privately as described in [SECURITY.md](SECURITY.md), not in a public issue.
