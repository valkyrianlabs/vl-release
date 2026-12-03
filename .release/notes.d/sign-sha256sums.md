## Signed release checksums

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
