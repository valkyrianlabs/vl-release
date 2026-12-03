# Signed release checksums

A repository with `[signing]` in its `release.toml` publishes `SHA256SUMS.minisig` next to
`SHA256SUMS` on every GitHub release: a [minisign](https://jedisct1.github.io/minisign/) Ed25519
signature of the checksums file, made with a dedicated release-signing key. `SHA256SUMS` covers
every asset vl-release built (packages, source archive, npm tarballs, the rendered formula), so
one signature authenticates all of them.

The release-signing key is its own key. It is never the APT repository's OpenPGP key and never
a Sparkle update key, and those are never used for this.

## Verify a release (offline)

You need `minisign` (`apt install minisign`, `brew install minisign`, or the release binaries)
and the release-signing **public key from a source other than the release page** (see "Where the
key is published"). After downloading, no network access is needed.

```sh
# In a directory with SHA256SUMS, SHA256SUMS.minisig and the assets you downloaded:
minisign -Vm SHA256SUMS -P 'RWQ...the public key...'      # or: -p release-signing.pub
sha256sum -c SHA256SUMS --ignore-missing                   # macOS: shasum -a 256 -c SHA256SUMS --ignore-missing
```

- `minisign` must print `Signature and comment signature verified`. Then read the `Trusted
  comment` line it prints: `project:` and `tag:` name the release the signature was made for
  (e.g. `timestamp:1764720000 file:SHA256SUMS prehashed project:vaulthalla tag:v1.32.0`). A
  valid signature for a different project or tag means you were served the wrong files.
- `sha256sum -c` must report `OK` for every file you downloaded. Only then are the files the
  ones the release pipeline built and signed.
- During a key rotation two keys are trusted; a release verifies with exactly one of them (the
  signature names its key id, which `minisign -V` checks).

In a checkout of the repository, `vlr verify-signature` does the same for `release/` against
the keys pinned in `release.toml` (and checks the project and tag).

## Where the key is published

The key `vlr` enforces is the one pinned in the repository's `release.toml`
(`[[signing.trusted_keys]]`); `vlr signing-keys` lists the trusted keys and
`vlr signing-keys --pub KEY_ID` prints one as a `minisign.pub` file.

Users must not take the key from the release they are verifying. Publish every trusted key, before
its first release, in at least two places that do not depend on GitHub releases:

1. **A stable HTTPS URL outside GitHub**, served from its own source of truth. For Valkyrian Labs
   repositories: `https://keys.valkyrianlabs.com/minisign/<KEY_ID>.pub` (the gpg-keyserver
   service, which already publishes the APT repository key as
   `https://apt.vaulthalla.sh/pubkey.asc`), with `release.pub` for the current key and retired
   keys kept, marked retired, so old releases stay verifiable.
2. **The repository's own documentation** (README or installation docs): the public key line,
   its key id, and the commands above.

## Setting it up (maintainer, once per key)

1. Generate the key **offline**, on a trusted machine, with the stock tool:
   `minisign -G -p release-signing.pub -s release-signing.key` (password-protected; scrypt).
   Keep an encrypted offline backup of the secret key and its password. vl-release never
   generates real keys.
2. Pin the public key in `release.toml` (`vlr help config`, `[signing]`):

   ```toml
   [signing]

   [[signing.trusted_keys]]
   scheme = "minisign-ed25519"
   id = "<the key id minisign printed>"
   public_key = "<line 2 of release-signing.pub>"
   not_after = 2027-12-31          # optional: trusted through that day (UTC)
   ```

3. In GitHub, create the environment `release` and store, as **environment** secrets (never
   repository or organization secrets): `RELEASE_SIGNING_KEY` (the secret key file's base64 line;
   the whole two-line file also works) and `RELEASE_SIGNING_KEY_PASSWORD`. Restrict the environment
   to the release tags (`vlr help ci`).
4. Add the signing job to the release workflow (`vlr help ci`).
5. Publish the public key (above).

## Rotation

Planned rotation overlaps two keys, so no release is ever signed with a key users cannot yet
check:

1. Generate the new key offline (as above).
2. **Publish the new public key first**: the HTTPS key location and the repository docs.
3. Add it to `[[signing.trusted_keys]]` next to the old key, and give the old key a `not_after`
   at the end of the overlap. Merge.
4. Replace `RELEASE_SIGNING_KEY` and `RELEASE_SIGNING_KEY_PASSWORD` in the `release` environment
   with the new key. `vlr sign` signs with whichever trusted key the environment holds, so the next
   release is signed with the new key.
5. After the overlap, remove the old entry from `release.toml` (an expired entry is no longer
   trusted anyway), mark the old key retired at the key location (keep serving it: releases it
   signed stay verifiable with it), and destroy the old secret key and its backups.

`vlr check` warns 30 days before a trusted key's `not_after` and fails once no trusted key of the
signing scheme is valid, so an expiry never surprises a release.

**Compromise**: remove the key from `release.toml` at once, rotate the environment secrets to a
new key (steps 1 to 4 without the overlap), and publish a notice at the key location naming the
compromised key id and the time from which its signatures must not be trusted. minisign has no
revocation mechanism; published signatures cannot be withdrawn, only distrusted.

## What vl-release guarantees

- `vlr sign` signs `SHA256SUMS` only if it matches the assets, and writes the signature only after
  it verifies against the trusted keys pinned in `release.toml`, never against a key derived from
  the private key. An untrusted, expired or wrong key, a wrong password or a missing variable is a
  hard failure, and no signature file is written.
- `vlr github-release` verifies `SHA256SUMS` against the assets and the signature against the
  trusted keys, for this project and tag, before it creates or changes anything on GitHub; a
  missing, failing, expired or foreign signature stops the release. Without `[signing]` it refuses
  a stray signature file, which it could not check.
- The private key reaches vl-release only through `RELEASE_SIGNING_KEY` and
  `RELEASE_SIGNING_KEY_PASSWORD` (`[signing] secret_key_env` / `password_env` rename them). It is
  decoded in memory, never written to disk, never logged; the variables are removed from the
  process environment when read, after the only child process (git) has run. Run `vlr sign` in a
  step of its own, so no other command sees them.
- The trusted comment carries the release commit's timestamp and Ed25519 is deterministic: a
  re-run signs byte-identical bytes, which the immutable GitHub asset check accepts.
- Not covered: files a workflow uploads to the release outside vl-release (they are not in
  `SHA256SUMS`).

## Implementation

The minisign file formats are implemented natively in `vlrelease/minisign.py`. Ed25519 comes from
[pyca/cryptography](https://cryptography.io) (OpenSSL), which is imported only for signing and
verification, so repositories without `[signing]` need nothing beyond the standard library;
BLAKE2b and scrypt come from Python's `hashlib`. Install `python3-cryptography` (Debian/Ubuntu;
the vl-release package recommends it) or `pip install cryptography` wherever `vlr sign`,
`vlr verify-signature` or a signed `vlr github-release` runs (`vlr doctor` reports it).
Signatures are minisign's default prehashed format and verify with the stock tool.

## Trust policies and algorithm agility (design note)

Trust is data, in `vlrelease/trust.py`:

- **scheme**: how signatures are made and checked, and the signature file's suffix.
  `minisign-ed25519` writes `SHA256SUMS.minisig`. A new algorithm is a new entry in `SCHEMES`;
  during a migration `[signing] scheme` can become a list and each scheme writes its own
  `SHA256SUMS<suffix>`, both verified before publication.
- **key id**: scheme-specific, carried inside each signature.
- **trusted keys**: a list (rotation overlaps), each with scheme, id, public key, `not_after`.
- **policy**: decides which key is trusted for a parsed, not yet verified signature at a given
  moment (`TrustPolicy.resolve`). Every caller does `policy.resolve()` then `scheme.verify()` with
  the key it returned (`verify_detached`); nothing else decides trust.

`pinned` is the only policy: trusted because listed in `release.toml`, until `not_after`.

A later **offline root** that authorizes short-lived release-signing keys is one more policy,
`delegated`, without changing callers, signature files or file names:

- `release.toml` gains `[[signing.root_keys]]` (same shape as `trusted_keys`; the root's secret
  key stays offline) and `policy = "delegated"`.
- A delegation is a small statement (scheme, key id, public key, `not_before`, `not_after`),
  signed offline by a root key when a short-lived release-signing key is issued.
- `vlr sign` puts the delegation into the signature's trusted comment (`delegation:<base64>`):
  it travels inside `SHA256SUMS.minisig`, so the file layout stays the same, and is signed by the
  release key in addition to the root's own signature over it.
- `DelegatedKeys.resolve()` reads the delegation from the parsed signature, verifies the root's
  signature over it with the same `SCHEMES`, checks its validity window, and returns the delegated
  key as a `TrustedKey`; `scheme.verify()` then checks the release signature as today.
- Plain `minisign -V` keeps working for users, with the current release key published as today
  (or the delegated key published with each delegation).

GitHub artifact attestations may complement these signatures later; they are a separate
mechanism and not part of this one.
