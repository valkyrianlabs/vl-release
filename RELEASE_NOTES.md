# vl-release release notes

<!-- vl-release:entry version=0.8.1 -->
## 0.8.1 — Signed vl-release releases

_Released 2026-12-03_

vl-release now signs its own releases: every release from this one on carries `SHA256SUMS.minisig`, made with the
Valkyrian Labs release-signing key (key id `8AFA8F425EA5D71E`, also published at
<https://keys.valkyrianlabs.com/minisign/8AFA8F425EA5D71E.pub>). The README's "Verify a release" has the key and the two commands.

### Release CI

- A job that runs after the publishing job (a Homebrew tap update, `finalize`) needs its own `if:` when the signing
  job can be skipped. GitHub skips a job whose ancestor was skipped, at any depth, so without it those jobs never run
  in a repository that has no `[signing]`. `vlr help ci` shows the condition.
- The signing job of this repository runs on a GitHub-hosted runner, straight from the tag's checkout.

<!-- vl-release:entry version=0.8.0 -->
## 0.8.0 — Signed release checksums

_Released 2026-12-03_

### Signed release checksums

Repositories can now sign their release checksums. With a `[signing]` table in `release.toml`,
`vlr sign` signs `SHA256SUMS` with a dedicated minisign (Ed25519) release-signing key and writes
`SHA256SUMS.minisig`, which `vlr github-release` publishes next to `SHA256SUMS`. Anyone can check a
release offline with the stock tools: `minisign -Vm SHA256SUMS -P <public key>`, then
`sha256sum -c SHA256SUMS`.

- **Verified before publication.** `vlr sign` writes the signature only after it verifies against
  the public keys pinned in `release.toml`, never against the private key itself, and
  `vlr github-release` checks it again (for this project and tag) before it creates or changes
  anything on GitHub. A missing, untrusted, expired or failing signature stops the release.
- **The key stays in its environment.** The private key and its password reach vl-release only
  through `RELEASE_SIGNING_KEY` and `RELEASE_SIGNING_KEY_PASSWORD`, meant as secrets of a GitHub
  environment `release` that only the signing job uses. The key is decoded in memory, never written
  to disk and never logged.
- **Rotation without gaps.** Trusted keys are a list with an optional `not_after`, so two keys can
  overlap during a rotation; `vlr check` warns 30 days before a key expires. `vlr signing-keys`
  lists them and prints a `minisign.pub` file for publishing the key outside GitHub releases.
- **Ready for an offline root.** Schemes and trust policies are data; a later policy can trust
  short-lived signing keys delegated by an offline root key without changing the file layout.
- `vlr help signing` covers offline verification, where to publish the key, key generation,
  rotation and the design. Signing needs Python's `cryptography` package (`python3-cryptography`,
  now recommended by the Debian package); repositories without `[signing]` behave exactly as before.

<!-- vl-release:entry version=0.7.0 -->
## 0.7.0 — Release-doc fragments: parallel pull requests stop conflicting

_Released 2026-11-05_

- Changes can now stage their release notes and changelog entries as **fragments**: one new file per change in
  `.release/notes.d/` and `.release/changelog.d/`, instead of editing the shared `RELEASE_NOTES_NEXT.md` and
  `CHANGELOG_NEXT.md`. Every pull request that edited those files conflicted with every other one on GitHub (which
  ignores `merge=union`), so each merge left the rest of the queue conflicting. New files never conflict.
- `vlr prepare` assembles the fragments after the `_NEXT` content, in file-name order. A notes fragment that starts
  with `## Section` is grouped under that section; changelog bullets of the same section are merged. The prepared
  fragments are deleted, and `vlr finalize` removes exactly the released ones from the release branch, keeping
  fragments merged after the cut for the next release.
- The release title stays on line 1 of `RELEASE_NOTES_NEXT.md`; with fragments staged, its body may be empty.
  Fragments without a title leave the release in `missing-docs`, and `vlr cut` and `vlr prepare` say so.
- `vlr status --json` lists the staged fragments. Fragment directories are configurable
  (`[release] notes_fragments`, `changelog_fragments`); `vlr help staging`, the agent skill and the README
  document the workflow. Repositories without fragment directories behave exactly as before.

<!-- vl-release:entry version=0.6.0 -->
## 0.6.0 — Release several npm packages from one repository

_Released 2026-10-18_

A repository can now publish more than one independently built npm package in the same release.
Each `[[npm.packages]]` table describes one more package next to `[npm]`: its own `package_dir`
and package.json (which must be a version target, so every package carries the release version),
its own `pre_pack` commands, tarball contract, dist-tags, access and aliases.

```toml
[[npm.packages]]
package_dir = "packages/client"
pre_pack = [["pnpm", "build"]]
required_paths = ["package/package.json", "package/dist/index.js"]
forbidden_paths = ["package/src/*"]
```

- `vlr build-npm` packs every package, each in its own directory. `vlr validate-artifacts` checks
  each tarball against its own contract. Checksums, `vlr artifacts` and `vlr github-release`
  include every tarball.
- `vlr publish-npm` and `vlr verify-npm` cover every package with that package's dist-tag and
  access. Every name is planned on every registry before anything is uploaded. Aliases go first,
  then the `[[npm.packages]]` packages, then the `[npm]` package, so a name that cannot be
  published stops the run before the main package moves.
- `vlr check` rejects a package.json that is not a version target, and names or tarball file
  names that clash across packages. `vlr status --json` lists the package directories under
  `channels.npm_package_dirs`.
- Existing `[npm]` configurations behave exactly as before. A brand-new package on npmjs.com
  needs the same one-time trusted-publishing bootstrap as a new alias (`vlr help ci`).

<!-- vl-release:entry version=0.5.1 -->
## 0.5.1 — The archive keyring is recommended, never required

_Released 2026-10-16_

- vl-release now **recommends** `valkyrianlabs-archive-keyring`, which keeps the repository's signing
  key current through normal upgrades (it owns `/usr/share/keyrings/valkyrianlabs.gpg` and links an
  unmodified `/etc/apt/keyrings/valkyrianlabs.gpg` to it). APT installs it by default when vl-release
  comes from the repository, and the `.deb` from a GitHub release still installs on its own.
- **`vlr validate-artifacts` refuses a `.deb` that Depends (or Pre-Depends) on
  `valkyrianlabs-archive-keyring`.** Such a package fails to install anywhere the repository is not
  configured, including the clean-install smoke test every release runs in a stock container. The
  message says what to do: make it a Recommends.

<!-- vl-release:entry version=0.5.0 -->
## 0.5.0 — Upstream versions with packaging revisions

_Released 2026-10-10_

Repositories that package someone else's software can now version their releases the way Debian
does: the upstream release plus their own packaging revision.

```toml
[version]
canonical = "VERSION"        # 8.0.2-1
policy = "debian-upstream"
```

- `8.0.2-1` is upstream 8.0.2, first packaging revision. The same string is the tag (`v8.0.2-1`),
  the release-notes entry, the GitHub release title and the Debian package version.
- `vlr version bump revision` / `vlr cut revision` make a packaging-only release (`8.0.2-2`);
  `vlr version upstream 8.0.3` adopts a new upstream release and restarts the revision at 1
  (`8.0.3-1`). `patch|minor|major` are refused under this policy because they are ambiguous.
- Versions are ordered like `dpkg --compare-versions` (`8.0.2-10` is newer than `8.0.2-9`), never
  by SemVer precedence. `vlr check`, `vlr cut` and `vlr prepare` refuse releases that go
  backwards or change upstream without restarting the revision.

**Nothing changes for existing repositories.** SemVer stays the default, and repositories
without `policy` behave exactly as with 0.4.0: same versions, tags, changelogs, artifacts and
command output. `vlr help config` has the details. Repositories that adopt the policy should
require `vl-release >= 0.5`.

<!-- vl-release:entry version=0.4.0 -->
## 0.4.0 — Release commits must be pure version bumps

_Released 2026-10-10_

`vlr cut` now publishes a release commit only when it is exactly the version bump `vlr version` makes: the canonical
version file and the configured version targets, each changed by nothing but the version substitution. Resuming an
interrupted cut used to push whatever commit was at HEAD, so a release commit amended with other changes (or a
hand-tagged commit) shipped under the release subject without its own review or CI. Now `vlr cut` refuses before
tagging or pushing and says what else the commit changes and how to split it out.

- The check is exact, not a pattern match: each version file must equal its previous content with the version
  replaced, other paths, renames, deletions and mode changes are refused, and the canonical version must change.
- It fails closed: a version file that can't be read or parsed refuses the release.
- Nothing is left half done. A refused resume creates no tag and pushes nothing. A fresh cut checks its staged bump
  before committing.
- Pure version bumps release exactly as before, fresh or resumed.

<!-- vl-release:entry version=0.3.0 -->
## 0.3.0 — One build, several npm names

_Released 2026-10-07_

An npm package can now be published under more than one name from a single build, for example a
scoped `@org/tool` and an unscoped `tool`, at the same version and in the same release:

```toml
[[npm.aliases]]
name = "tool"
rewrite = ["package/dist/package-name.js"]   # optional: files that must carry the package's own name
```

- **One build, identical bytes.** `vlr build-npm` packs once and derives each alias tarball from
  the canonical tarball. Only the package.json `"name"` changes, plus the canonical name inside any
  `rewrite` members you list.
- **No drift.** `vlr validate-artifacts` applies the tarball contract to every package and
  re-derives each alias. Any difference in members, file modes or bytes fails the release.
- **All-or-nothing publication with safe re-runs.** `vlr publish-npm` plans every name on every
  registry before uploading anything. It uploads the aliases before the canonical package, so a
  failing alias stops the release before the canonical version moves. A re-run skips whatever is
  already published with identical bytes. `vlr verify-npm` checks every name.
- **New names on npmjs.com.** Trusted publishing can only be configured for a package that
  exists. `vlr help ci` describes the one-time bootstrap: publish the CI-built alias tarball by
  hand, add the trusted publisher, and re-run the job.

`vlr publish-npm --json` keeps its existing fields for the canonical package and adds a `packages`
list covering every name. Repositories without `[[npm.aliases]]` behave exactly as before.

<!-- vl-release:entry version=0.2.2 -->
## 0.2.2 — Package builds are fast again

_Released 2026-10-05_

The Debian package build runs the test suite, and since 0.2.0 that took about four minutes on
GitHub runners instead of about half a minute. 0.2.1 blamed npm; the test durations it added to
the build log showed the real cost: the Debian build tests, which run a nested
`dpkg-buildpackage` and take minutes inside the package build. Those tests are now skipped there
(the regular test runs, including CI, still run them), so building the package is quick again.

<!-- vl-release:entry version=0.2.1 -->
## 0.2.1 — Quieter npm builds, Python 3.12

_Released 2026-10-05_

- `vlr build-npm --json` prints clean JSON again: the output of the build commands and of
  `npm pack` now goes to stderr.
- `vlr build-npm` packs with npm's update check, audit and funding notices turned off.
- The Debian package build no longer lets the test suite's `npm pack` calls touch the network or
  the npm cache. In v0.2.0 the package build took over three minutes on GitHub runners instead of
  about half a minute. The build log now lists the slowest tests.
- vl-release now requires Python 3.12 or newer (Ubuntu 24.04, Debian 13 and current Homebrew
  all ship newer versions).

<!-- vl-release:entry version=0.2.0 -->
## 0.2.0 — npm packages, from build to npmjs.com

_Released 2026-10-05_

vl-release can now release npm packages with the same guarantees as Debian packages, so a JavaScript
repository gets version sync, staged release notes, GitHub releases and publication from one
`release.toml`.

- `[npm]` describes the package: where `package.json` lives, `npm` or `pnpm` packing, commands to
  run before packing (for example the build), and a tarball contract: paths the package must ship,
  paths it must never ship, and files that must be byte-identical to the work tree.
- `vlr build-npm` packs the package from the prepared work tree into the release directory. That
  tarball is checksummed, validated by `vlr validate-artifacts`, attached to the GitHub release
  and published unchanged.
- `[[publish.npm]]` lists the registries. npmjs.com works with npm trusted publishing
  (`auth = "oidc"`, no token secret); `token` and `basic` auth cover private registries.
- `vlr publish-npm` checks every registry before uploading anywhere: an identical version
  (proven by `dist.integrity`) is skipped, a different one is refused, and a version older than
  `latest` is refused unless `--allow-older-version` publishes it under a maintenance tag. It then
  waits until each registry lists the exact tarball. `vlr verify-npm` repeats the verification.
- `vlr check` fails when `package.json` is not a version target, is `private`, or sets
  `publishConfig.registry`.

Debian and APT publication are unchanged. Run `vlr install-skill` to update the agent skill.

<!-- vl-release:entry version=0.1.4 -->
## 0.1.4 — Publication verification no longer waits on a lazily rebuilt APT index

_Released 2026-10-04_

`vlr publish-deb` and `vlr verify-published` now request the suite's `InRelease` (falling back to `Release`) before
each read of the `Packages` indexes. Repository managers that rebuild their `dists/` metadata only when a client asks
for the Release files, such as Sonatype Nexus apt-hosted repositories, regenerate the index right away instead of
leaving a successful upload unlisted until some other client runs `apt-get update`. Previously a release could publish
its package and still fail verification after `verify_timeout`.

<!-- vl-release:entry version=0.1.3 -->
## 0.1.3 — No more stale-skill warnings after every release

_Released 2026-10-03_

`vlr check` used to report the agent skill and `PROJECT.md` as stale after every version bump or
vl-release upgrade, even when nothing in them had changed. Skills are now only stale when their
content actually differs. Run `vlr install-skill` and `vlr install-local-skill` once to switch
existing files to the new format.

<!-- vl-release:entry version=0.1.2 -->
## 0.1.2 — Agent skills that work before a repository is set up

_Released 2026-10-03_

Adopting vl-release no longer has a chicken-and-egg problem.

- `vlr install-skill` now works in any Git repository, with or without a `release.toml`. It
  installs a generic skill that teaches agents both the release workflow and how to set a
  repository up: run `vlr init`, fill in `release.toml`, get `vlr check` passing, and ask before
  choosing publication targets.
- `vlr install-local-skill` adds `PROJECT.md` next to that skill: this repository's staged-doc
  paths, version targets, packages, channels and checks, generated from `release.toml`.
  `vlr check` tells you when it is out of date.
- The references now ship with the tool and work offline: `vlr help config`,
  `vlr help staging` and `vlr help ci`.
- `vlr cut 0.1.0 --push` can release the version already in the version file when it has never
  been released, so a freshly set-up repository no longer has to skip its first version.

<!-- vl-release:entry version=0.1.1 -->
## 0.1.1 — One release toolkit for every ValkyrianLabs project

_Released 2026-10-03_

vl-release replaces the release tooling that was copied into each repository with a single
installed tool, `vl-release` (or `vlr`), configured per repository by `release.toml`.

### Highlights

- **Agents write the release docs as they work.** Changes are staged in
  `.release/CHANGELOG_NEXT.md` and `.release/RELEASE_NOTES_NEXT.md`; release CI promotes them
  deterministically with `vlr prepare`. There is no AI in the release pipeline.
- **Transactional releases.** CI prepares, builds, publishes and verifies; only after
  publication succeeds does `vlr finalize` commit the promoted history back. A failed release
  loses nothing and can simply be re-run.
- **Safe publication.** APT uploads, GitHub release assets and Homebrew formulas are
  idempotent and immutable: identical re-publication is skipped, different bytes for an
  already-published version are refused.
- **Thin CI.** Release semantics live in testable `vlr` commands instead of workflow scripts.

### Install

```sh
sudo apt install vl-release              # from the ValkyrianLabs APT repository
brew install valkyrianlabs/tap/vl-release
```
