- Add signed release checksums: [signing] in release.toml, `vlr sign`,
  `vlr verify-signature` and `vlr signing-keys`; `vlr github-release` verifies and
  uploads SHA256SUMS.minisig (minisign, Ed25519) and refuses to publish without it.
  - Native minisign format; Ed25519 from python3-cryptography, BLAKE2b and scrypt
    from hashlib.
  - Trusted keys are pinned in release.toml (scheme, id, optional not_after) behind
    a trust-policy seam; the key comes only from RELEASE_SIGNING_KEY and
    RELEASE_SIGNING_KEY_PASSWORD.
- Recommend python3-cryptography.
