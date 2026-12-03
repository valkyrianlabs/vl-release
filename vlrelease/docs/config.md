# `release.toml` reference (schema 1)

`release.toml` lives at the Git root. Unknown keys are errors, paths are relative to the
repository and may not escape it. A minimal file:

```toml
schema_version = 1

[project]
name = "Demo"

[version]
canonical = "VERSION"
```

## Top level

| Key | Required | Meaning |
|---|---|---|
| `schema_version` | yes | `1` |

## `[tool]`

| Key | Default | Meaning |
|---|---|---|
| `requires` | – | vl-release versions this repository accepts, e.g. `">=0.1,<1"` (`>= <= > < == !=`, comma-separated). A mismatch fails every command with exit code 2. |

## `[project]`

| Key | Default | Meaning |
|---|---|---|
| `name` | required | Display name (release notes heading, skill, tag annotation) |
| `package` | `name` | Package name (`[a-z0-9][a-z0-9+.-]+`): source archive prefix, defaults |
| `repository` | – | GitHub `owner/name`; required for `[homebrew]` and used by `github-release` |

## `[version]`

| Key | Meaning |
|---|---|
| `canonical` | The source of truth: a path (plain version file) or a target table |
| `targets` | Every other file carrying the version |
| `policy` | `"semver"` (default) or `"debian-upstream"`: what a version looks like (below) |

Target tables: `{ kind = "...", path = "...", pattern = "..." }`

| `kind` | Reads/writes |
|---|---|
| `file` | the whole file is the version (`X.Y.Z\n`) |
| `meson` | `project(..., version: 'X.Y.Z')` |
| `package_json` | top-level `"version"` (formatting preserved) |
| `pyproject` | `version = "X.Y.Z"` inside `[project]` |
| `regex` | `pattern` with a `(?P<version>...)` group, e.g. `'VERSION = "(?P<version>[^"]+)"'` |
| `homebrew` | the version in the formula's `url` (or `version "..."`); a version change resets `sha256` to a placeholder |

`debian/changelog` is deliberately **not** a version target: it is published history, extended
only by `vlr prepare`.

### Version policies

**`semver`** (the default; every repository without a `policy` key): `MAJOR.MINOR.PATCH`.
`vlr version bump` / `vlr cut` take `patch|minor|major`; the Debian package version is
`VERSION-<debian.revision>` (e.g. `1.4.0-1`).

**`debian-upstream`**: for repositories that package someone else's software and need two
independent numbers, the upstream release and their own packaging revision.

```toml
[version]
canonical = "VERSION"     # contains e.g. 8.0.2-1
policy = "debian-upstream"
```

- The version is `UPSTREAM-REVISION`: `8.0.2-1` is upstream 8.0.2, first packaging revision. It
  is used unchanged everywhere: tag `v8.0.2-1`, release notes entry `8.0.2-1`, GitHub release
  title, and the Debian package version `8.0.2-1` (no extra `-1`).
- Ordering is Debian's (`dpkg --compare-versions`), never SemVer precedence, under which
  `8.0.2-1` would be a *prerelease* of 8.0.2: `8.0.2-1 < 8.0.2-2 < 8.0.2-10 < 8.0.3-1`.
- Advancing it is always explicit:

  | Change | Command | Example |
  |---|---|---|
  | packaging only | `vlr version bump revision`, `vlr cut revision` | `8.0.2-1` → `8.0.2-2` |
  | new upstream release | `vlr version upstream 8.0.3` (revision restarts at 1), then `vlr cut 8.0.3-1` | `8.0.2-2` → `8.0.3-1` |
  | explicit | `vlr version set 8.0.3-1`, `vlr cut 8.0.3-1` | |

  `patch|minor|major` are refused as ambiguous (upstream patch or packaging change?).
- Releases must move forward, and a release that changes the upstream version must restart the
  revision at 1: after `8.0.2-3`, `8.0.3-2` is refused (`vlr check`, `vlr cut`, `vlr prepare`).
  A skipped revision (`8.0.2-1` → `8.0.2-3`) is allowed.
- `prepare --allow-empty-patch` applies to packaging revisions of an already released upstream
  version.
- Syntax: upstream = alphanumeric components separated by `.` or `+`, starting with a digit, no
  leading zeros; revision = integer ≥ 1. No epochs and no `~` (neither is valid in a Git tag).
- Not combinable with `[npm]` or `[homebrew]` (npm reads `8.0.2-1` as a prerelease; Homebrew has
  its own revision) nor with `package_json`/`pyproject`/`homebrew` targets; `debian.revision` and
  `prepare --debian-revision` do not apply (the revision is part of the version).
- `vlr status --json` / `--github-output` add `version_policy`, `upstream_version` and
  `packaging_revision`.

Repositories that set `policy` should also require a vl-release that knows it:
`[tool] requires = ">=0.5,<1"`.

## `[release]`

| Key | Default | Meaning |
|---|---|---|
| `branch` | `"main"` | Release branch (`cut`, `finalize`) |
| `remote` | `"origin"` | Remote for `cut`/`finalize` |
| `tag` | `"v{version}"` | Tag format |
| `title` | `"v{version} — {title}"` | GitHub release title; placeholders `{version} {tag} {title} {name}` |
| `notes` | `"RELEASE_NOTES.md"` | Release-notes history |
| `notes_next` | `".release/RELEASE_NOTES_NEXT.md"` | Staged release notes |
| `changelog_next` | `".release/CHANGELOG_NEXT.md"` | Staged changelog (requires `[debian]`) |
| `notes_fragments` | `".release/notes.d"` | Per-change release-note fragments (`vlr help staging`) |
| `changelog_fragments` | `".release/changelog.d"` | Per-change changelog fragments (requires `[debian]`) |
| `output_dir` | `"release"` | Release assets (gitignore it) |
| `build_dir` | `"build"` | Isolated build trees (gitignore it) |
| `test_command` | `[]` | Run by `vlr cut` before tagging |
| `cut_commit_message` | `"chore(release): v{version}"` | |
| `finalize_commit_message` | `"chore(release): record v{version}"` | |

## `[debian]`

Enabled by its presence (`enabled = false` turns it off).

| Key | Default | Meaning |
|---|---|---|
| `changelog` | `"debian/changelog"` | |
| `distribution` / `urgency` | `"unstable"` / `"medium"` | Rendered stanza; env `RELEASE_DEBIAN_DISTRIBUTION`/`_URGENCY` override |
| `maintainer` | – | `Name <email>`; else `DEBFULLNAME`+`DEBEMAIL`, the previous entry, `debian/control` |
| `revision` | `1` | Debian revision for new stanzas (`prepare --debian-revision` overrides) |
| `build_command` | `["dpkg-buildpackage","-us","-uc","-b"]` | Run inside `build/deb/src` |
| `pre_build` | `[]` | Commands run in the repository root before the tree is copied (e.g. a web build) |
| `build_excludes` | `[]` | Extra top-level paths not copied into the build tree (`.git`, `build/`, `release/` never are) |
| `extra_artifacts` | `[]` | Globs copied into the output directory after the build |

### `[[debian.packages]]`: package contracts

One table per binary package. Every built `.deb` must have a contract and vice versa.

| Key | Meaning |
|---|---|
| `name` | Binary package name |
| `architecture` | Expected architecture (`all`, `amd64`, …) |
| `required_paths` | Globs that must match at least one member |
| `forbidden_paths` | Globs that must match nothing |
| `any_of` | Lists of globs; at least one per list must match |
| `identical_files` | `{ member, source }`: the packaged file must equal the work-tree file byte for byte |

Always checked: control `Package`/`Version` match the file name, the version is the prepared one,
and `usr/share/doc/<pkg>/changelog.Debian.gz` starts with the prepared stanza.

Also always checked: no `Depends` or `Pre-Depends` on `valkyrianlabs-archive-keyring`. A release
`.deb` must install on its own (a GitHub release asset, the clean-install smoke test in a stock
container), where the Valkyrian Labs repository is absent; `Recommends` gets the keyring installed by
default whenever the package comes from the repository.

## `[source_archive]`

| Key | Default | Meaning |
|---|---|---|
| `name` | `"{package}-{version}.tar.gz"` | Asset name |
| `exclude` | `[]` | Tracked paths/globs to leave out |

## `[publish.apt]`

Requires `[debian]`. Upload credentials and the upload URL come from the environment.

| Key | Default | Meaning |
|---|---|---|
| `repository_url` | – | Public APT base URL for reading `dists/<suite>/<component>/binary-<arch>/Packages` |
| `suite` / `components` / `architectures` | `"stable"` / `["main"]` / `["amd64"]` | Index locations (`all` packages appear in every `binary-*` index) |
| `verify_timeout` / `verify_interval` | `600` / `15` | Seconds to wait for reindexing; each poll first requests the suite's `InRelease` (falling back to `Release`), which makes repositories that rebuild lazily (Nexus apt-hosted) regenerate the index |

## `[npm]`

Enabled by its presence. `vlr build-npm` packs the package from the prepared work tree into the
output directory (plus one derived tarball per `[[npm.aliases]]` name, and the packages of any
`[[npm.packages]]` tables, below); those tarballs are
checksummed, validated, attached to the GitHub release and published unchanged. The package name and version come from `package_dir/package.json`, which
must be a version target (or the canonical version) and must not set `"private": true` or
`publishConfig.registry`.

| Key | Default | Meaning |
|---|---|---|
| `package_dir` | `"."` | Directory containing `package.json` |
| `packer` | `"npm"` | `npm` (`npm pack`) or `pnpm` (`pnpm pack`, which applies `publishConfig` overrides and rewrites `workspace:` ranges) |
| `pre_pack` | `[]` | Commands run in `package_dir` before packing, e.g. `[["pnpm", "build"]]` |
| `required_paths` / `forbidden_paths` / `any_of` | `[]` | Tarball contract, as for `[[debian.packages]]`; members start with `package/` |
| `identical_files` | `[]` | `{ member = "package/README.md", source = "README.md" }`: packaged bytes must equal the work tree |
| `dist_tag` | `"latest"` | dist-tag a release moves |
| `maintenance_dist_tag` | `"maintenance"` | dist-tag for `publish-npm --allow-older-version` releases below `dist_tag`, which never moves backwards |
| `access` | `"public"` | `public` or `restricted` (scoped packages) |
| `aliases` | `[]` | `[[npm.aliases]]` tables: more names the same build is published under (below) |

### `[[npm.aliases]]`

Publish the same build under more package names, e.g. a scoped `@org/tool` and an unscoped
`tool`. `vlr build-npm` packs once, then derives one tarball per alias **from the canonical
tarball's bytes** (never a second pack or build): the same members, modes and contents, except

- `package/package.json`, whose top-level `"name"` (and nothing else, formatting untouched) becomes
  the alias, and
- each `rewrite` member, in which every occurrence of the canonical name becomes the alias. Use it
  only for files that must carry the package's own import specifier (e.g. a generated
  `dist/package-name.js`); each listed member must exist and contain the canonical name.

| Key | Default | Meaning |
|---|---|---|
| `name` | required | The alias package name (unique, not the package.json name, and not sharing its tarball file name) |
| `rewrite` | `[]` | Exact tarball members (`package/...`, no globs, not `package/package.json`) to rename inside |

`validate-artifacts` applies the `[npm]` contract to every tarball and re-derives each alias from
the canonical tarball, failing on any difference in members, modes or bytes, so the packages
cannot drift apart. `publish-npm` plans every name on every registry before uploading anything
and uploads aliases before the canonical package (see `vlr help ci`).

```toml
[npm]
pre_pack = [["pnpm", "build"]]

[[npm.aliases]]
name = "tool"
rewrite = ["package/dist/package-name.js", "package/dist/package-name.js.map"]
```

### `[[npm.packages]]`

More npm packages built from the same repository, each **independently**: its own directory and
package.json, its own pre-pack commands, tarball contract, dist-tags, access and aliases. Use it
for packages with different contents (e.g. a plugin and a small client SDK released from one
repository); for the same build under another name use `[[npm.aliases]]`.

Each table takes every per-package `[npm]` key above (`packer`, `pre_pack`, `required_paths`,
`forbidden_paths`, `any_of`, `identical_files`, `dist_tag`, `maintenance_dist_tag`, `access`,
`aliases` as `[[npm.packages.aliases]]`, `enabled`), except that `package_dir` is **required**
and must differ from every other package's. Tables cannot nest further `packages`.

- Every package's `package_dir/package.json` must be a version target (or the canonical version),
  so all packages always carry the release version; `vlr check` reports one that is not.
- Package names, alias names and tarball file names must be unique across `[npm]` and every
  `[[npm.packages]]` (they share the output directory and the registries).
- `vlr build-npm` packs `[npm]` first, then each package in file order, running its `pre_pack`
  commands in its own `package_dir`. `validate-artifacts` checks every tarball against its own
  package's contract; checksums, `vlr artifacts` and `vlr github-release` cover them like any
  other asset.
- `vlr publish-npm` plans every name of every package on every registry before uploading
  anything, then uploads aliases, then the `[[npm.packages]]` packages, then the `[npm]`
  package last (see `vlr help ci`).

```toml
[version]
canonical = "VERSION"
targets = [
  { kind = "package_json", path = "package.json" },
  { kind = "package_json", path = "packages/client/package.json" },
]

[npm]
pre_pack = [["pnpm", "build"]]
required_paths = ["package/package.json", "package/dist/index.js"]

[[npm.packages]]
package_dir = "packages/client"
pre_pack = [["pnpm", "build"]]
required_paths = ["package/package.json", "package/dist/index.js"]
forbidden_paths = ["package/src/*", "package/node_modules/*"]
```

## `[[publish.npm]]`

One table per registry; requires `[npm]`. `vlr publish-npm` plans every registry against its
live packument before uploading anywhere: absent → upload, identical `dist.integrity` (sha512,
else `dist.shasum`) → skip, different → refuse (exit 3), unreadable → refuse. After uploading it
polls each registry until the version is listed with the expected integrity and the dist-tag
points at it. Uploads use `npm publish <tarball>` with any credentials in a temporary 0600
userconfig, never argv.

| Key | Default | Meaning |
|---|---|---|
| `name` | required | Label used by `--registry NAME` (`[a-z0-9-]`) |
| `auth` | required | `oidc`: npm trusted publishing from GitHub Actions (`id-token: write`, npm ≥ 11.5.1, no secret; the usual choice for npmjs.com). `token`: bearer token from `token_env`. `basic`: `username_env` + `password_env` (e.g. a private registry) |
| `registry` | – | Registry URL, e.g. `https://registry.npmjs.org/` |
| `registry_env` | – | Environment variable holding the URL instead (wins over `registry`) |
| `token_env` | `"NPM_TOKEN"` | Token variable for `auth = "token"` |
| `username_env` / `password_env` | – | Required for `auth = "basic"` (also used to read the packument) |
| `provenance` | `false` | Pass `--provenance` (trusted publishing adds provenance on its own) |
| `verify_timeout` / `verify_interval` | `300` / `10` | Seconds to wait for the registry to list the version |

Publication is gated by `RELEASE_PUBLISH_MODE`: `disabled` (default) skips it, `enabled`
publishes (`nexus`, set by APT workflows, also publishes).

npmjs.com with trusted publishing (configure the trusted publisher on npmjs.com for this
repository and workflow file):

```toml
[npm]
pre_pack = [["pnpm", "build"]]
required_paths = ["package/package.json", "package/dist/index.js"]
forbidden_paths = ["package/src/*", "package/node_modules/*"]
identical_files = [{ member = "package/README.md", source = "README.md" }]

[[publish.npm]]
name = "npmjs"
registry = "https://registry.npmjs.org/"
auth = "oidc"
```

A private registry instead of (or next to) npmjs.com:

```toml
[[publish.npm]]
name = "private"
registry_env = "PRIVATE_NPM_REGISTRY"
auth = "basic"
username_env = "PRIVATE_NPM_USER"
password_env = "PRIVATE_NPM_PASSWORD"
```

## `[signing]`

Signed release checksums (`vlr help signing`). With this table, `vlr sign` signs `SHA256SUMS`
into `SHA256SUMS.minisig` and `vlr github-release` refuses to publish unless that signature
verifies with a trusted key, for this project and tag. Without it, nothing changes.

| Key | Default | Meaning |
|---|---|---|
| `scheme` | `"minisign-ed25519"` | Scheme `vlr sign` signs with (minisign, Ed25519, prehashed; `SHA256SUMS.minisig`) |
| `policy` | `"pinned"` | Trust policy: `pinned` trusts exactly the keys below, until their `not_after` |
| `secret_key_env` | `"RELEASE_SIGNING_KEY"` | Variable holding the minisign secret key (the file, or its base64 line) |
| `password_env` | `"RELEASE_SIGNING_KEY_PASSWORD"` | Variable holding its password (required for a password-protected key) |
| `enabled` | `true` | `false` turns signing off |

### `[[signing.trusted_keys]]`

At least one, with the signing scheme. List two during a rotation; `vlr sign` signs with
whichever trusted key the environment holds.

| Key | Meaning |
|---|---|
| `scheme` | required: `"minisign-ed25519"` |
| `id` | required: the key id as minisign prints it (hex); must match `public_key` |
| `public_key` | required: the base64 line of the minisign public key (`minisign -P` takes it) |
| `not_after` | optional: a TOML date (trusted through that day, UTC) or an offset date-time; after it the key signs and publishes nothing |
| `comment` | optional: a note for humans |

```toml
[signing]

[[signing.trusted_keys]]
scheme = "minisign-ed25519"
id = "<the key id minisign printed>"
public_key = "<line 2 of release-signing.pub>"
not_after = 2027-12-31
```

## `[homebrew]`

| Key | Default | Meaning |
|---|---|---|
| `formula` | required | Formula template in this repository |
| `tap` | required | Tap repository, e.g. `valkyrianlabs/homebrew-tap` |
| `tap_branch` | `"main"` | |
| `tap_path` | `Formula/<template name>` | Path inside the tap |
| `source` | `"release-asset"` | `release-asset` (the source archive attached to the GitHub release; requires `[source_archive]`) or `tag-archive` (GitHub's tag tarball; does **not** contain prepared docs) |
