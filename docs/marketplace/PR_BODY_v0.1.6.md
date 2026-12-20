# Plugin Submission

## Plugin information

- **Author**: AlexMultiAgent
- **Plugin name**: myweather
- **Version**: 0.1.6
- **Source repository**: https://github.com/AlexMultiAgent/dify-plugin-myweather
- **Contact**: AlexMultiAgent@users.noreply.github.com

## Submission type

- [ ] New plugin
- [x] Version update

## What changed

- Fixed Japanese kana romanization so a doubled `i` is preserved
  (`にいがた` -> `niigata`, `ふじい` -> `fujii`) while doubled `o` still collapses.
- Fixed Korean compound administrative suffix stripping
  (`서울특별시` -> `서울`, `부산광역시` -> `부산`,
  `세종특별자치시` -> `세종`, `제주특별자치도` -> `제주`).
- Error responses now cap the echoed location at 200 characters, and an explicit
  `language` value is honored when the location is empty.
- Added a Linux CI package smoke test through the official Dify plugin CLI using
  deterministic missing-location, oversized-location, and unsupported-units cases.
- Hardened package verification and `.difyignore` against extra local artifacts,
  pinned the Dify CLI download checksum, and expanded Dependabot coverage to
  development dependencies.
- Repository README now displays the OpenSSF Best Practices Passing badge
  (project 18415); the packaged `README.md` includes this update.
- Relicensed the plugin under the Apache License 2.0 (previously MIT); the
  packaged `LICENSE`, `README.md`, `readme/README_zh_Hans.md`, and
  `pyproject.toml` carry the update.

## Risk level

- [ ] Low risk
- [x] Medium risk
- [ ] High risk

The plugin sends the user-entered place name to fixed Open-Meteo and wttr.in HTTPS
endpoints. It does not request device geolocation, execute code or commands, access
files, proxy arbitrary URLs, or perform write actions in third-party services. This
release fixes input normalization and error-path handling only; network behavior and
permissions are unchanged.

## Required checks

- [x] I have read and followed the [Marketplace submission requirements](https://github.com/langgenius/dify-plugins/blob/main/docs/plugin-submission-requirements.md).
- [x] I have read and comply with the [Plugin Development Guidelines](https://docs.dify.ai/en/develop-plugin/publishing/standards/contributor-covenant-code-of-conduct).
- [x] I tested this plugin on Dify Community Edition and Dify Cloud, or documented any limitation below.
- [x] The package contains only files needed at runtime.
- [x] The package does not contain secrets, local credentials, `.env` files, `.git` directories, virtual environments, caches, logs, or IDE files.
- [x] The package does not contain executables or bundled binaries, or I explained why they are required below.
- [x] The plugin README includes setup steps, usage instructions, required APIs or credentials, connection requirements, and the source repository link.
- [x] The plugin includes `PRIVACY.md` or a hosted privacy policy, and `manifest.yaml` references it.
- [x] All user-facing text is primarily in English, with any localized README files following the [i18n guidance](https://docs.dify.ai/en/develop-plugin/features-and-specs/plugin-types/multilingual-readme).

## Security and privacy notes

The plugin requires no credentials. It sends only the submitted place name to the
three domains declared in `manifest.yaml`. Queries and responses are not persisted by
the plugin. Routine plugin logs omit raw location text.

## Local validation

```text
pytest: 301 passed
ruff check: passed
ruff format --check: 27 files already formatted
pyright: 0 errors, 0 warnings
uv lock --check: passed
pip-audit (runtime requirements): no known vulnerabilities
requirements.txt matches uv export: yes (104 requirement lines)
package verification: 19 runtime entries verified
GitHub Actions Linux CI (tag v0.1.6 at 3e0bbcf): quality, Package smoke, and release jobs passed
package verification (tag v0.1.6): 19 runtime entries verified
```

The package attached to the GitHub Release (built by CI from tag `v0.1.6`, which
was moved to main commit `3e0bbcf` so the tagged source includes the Apache-2.0
relicense and the README badge) was downloaded and verified against the tagged
source tree. Its SHA-256 is
`920afa9bd5fcd88ea027ab5fd31903740ee727a5e735b967bf6ab7c20677a0ac`, and its build
provenance was verified with `gh attestation verify` against the attached
`myweather-0.1.6.sigstore.json` bundle.

The package submitted in this PR is byte-identical to that release asset (same
SHA-256, `920afa9bd5fcd88ea027ab5fd31903740ee727a5e735b967bf6ab7c20677a0ac`). It
contains the README badge from `51d95bc` and the Apache-2.0 relicense from
`5a67e1d`, and was verified against the tagged source tree with
`scripts/verify_package.py`.

Dify Community Edition and Dify Cloud were not re-exercised from this local
environment. The v0.1.6 `.difypkg` was smoke-tested in Linux CI through the
official Dify plugin CLI with three deterministic invocations (missing location,
oversized location, unsupported units). The PR package is byte-identical to the
tagged release package, and its runtime file bytes were verified against the
source tree. The full suite runs against mocked providers; the network
endpoints and permissions are unchanged from 0.1.5.

## Reviewer notes

This is a version-update PR and contains only:

```text
AlexMultiAgent/myweather/myweather-0.1.6.difypkg
```

Tagged 0.1.6 release asset (CI build from tag `v0.1.6` at `3e0bbcf`):

```text
https://github.com/AlexMultiAgent/dify-plugin-myweather/releases/download/v0.1.6/myweather-0.1.6.difypkg
```

Tagged release SHA-256:

```text
920afa9bd5fcd88ea027ab5fd31903740ee727a5e735b967bf6ab7c20677a0ac
```

PR package SHA-256 (byte-identical to the tagged release asset):

```text
920afa9bd5fcd88ea027ab5fd31903740ee727a5e735b967bf6ab7c20677a0ac
```

Compared with 0.1.5, eight packaged files differ: the runtime fixes in
`tools/transliteration.py` and `tools/weather_lookup.py`, the version strings in
`manifest.yaml`, `pyproject.toml`, and `tools/weather_logic.py`, the
development-check documentation in `README.md` and `readme/README_zh_Hans.md`, and
the Apache-2.0 relicense in `LICENSE` (with the matching license lines in both
READMEs and the `license` field in `pyproject.toml`). The
0.1.6 release also carries a signed build-provenance bundle
(`myweather-0.1.6.sigstore.json`) as a GitHub Release asset; it attests the tagged
release package, which is byte-identical to the package in this PR.

## Source repository update

The source repository README now displays the OpenSSF Best Practices Passing badge (project 18415):
https://www.bestpractices.dev/projects/18415

Commit: https://github.com/AlexMultiAgent/dify-plugin-myweather/commit/51d95bc

After the original 0.1.6 release, the repository was also relicensed from MIT to
the Apache License 2.0:

Commit: https://github.com/AlexMultiAgent/dify-plugin-myweather/commit/5a67e1d

Because these updates were made after the original 0.1.6 release, tag `v0.1.6`
now points to main commit `3e0bbcf`, which includes both updates. The
release CI rebuilt the package from that tagged source, regenerated the build
provenance bundle, refreshed the release notes from `CHANGELOG.md`, and replaced
the release assets. The package in this PR is byte-identical to the rebuilt
release asset; runtime code and dependencies are unchanged from the original
0.1.6 build.
