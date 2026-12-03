"""`vlr sign` / `vlr verify-signature`: the release's SHA256SUMS, signed and checked before publication.

`vlr sign` signs `SHA256SUMS` into `SHA256SUMS.minisig` (the scheme's suffix) with the private key
from the environment (`[signing] secret_key_env`, default RELEASE_SIGNING_KEY, plus
`password_env`, default RELEASE_SIGNING_KEY_PASSWORD). The key is decoded in memory and never
written to disk or logged; both variables are removed from this process's environment as soon
as they are read, and every child process (git) runs before that.

The fresh signature is written only after it verifies against the trusted keys pinned in
release.toml (`[[signing.trusted_keys]]`, through the configured trust policy), never against a
key derived from the private key. `vlr github-release` repeats that check before it publishes
anything and refuses a missing, untrusted or failing signature.

The signed trusted comment binds the signature to the release: `file:SHA256SUMS`,
`project:<package>` and `tag:<tag>` must match the release being published. Its timestamp is the
release commit's (or SOURCE_DATE_EPOCH), and Ed25519 is deterministic, so a re-run signs
byte-identical files and the immutable GitHub asset check passes.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable, MutableMapping

from vlrelease.checksums import SHA256SUMS_NAME, verify_sha256sums
from vlrelease.config import Config, SigningConfig
from vlrelease.errors import ConfigError, ReleaseError
from vlrelease.fsutil import atomic_write_text
from vlrelease.trust import SignatureInvalid, TrustedKey, Verification, get_scheme, make_policy, verify_detached

UNTRUSTED_COMMENT = "signature from vl-release secret key {key_id}"
BINDING_FIELDS = ("file", "project", "tag")


def require_signing(config: Config) -> SigningConfig:
    if config.signing is None:
        raise ConfigError(
            "release signing is not configured: add [signing] and [[signing.trusted_keys]] to release.toml "
            "(`vlr help signing`)"
        )
    return config.signing


def signature_path(config: Config) -> Path:
    scheme = get_scheme(require_signing(config).scheme)
    return config.output_dir / f"{SHA256SUMS_NAME}{scheme.signature_suffix}"


def release_binding(config: Config) -> dict[str, str]:
    from vlrelease.versioning import read_state

    version = read_state(config).canonical
    if version is None:
        raise ReleaseError(f"cannot read the canonical version ({config.version.canonical.path})")
    return {"file": SHA256SUMS_NAME, "project": config.project.package, "tag": config.tag_for(version)}


def release_metadata(config: Config) -> dict[str, str]:
    """The signed trusted comment: minisign's `timestamp` and `file`, plus the release identity."""
    from vlrelease.state import release_datetime

    binding = release_binding(config)
    return {"timestamp": str(int(release_datetime(config).timestamp())), **binding}


def _take_secret(signing: SigningConfig, environ: MutableMapping[str, str]) -> tuple[str, str | None]:
    secret = environ.pop(signing.secret_key_env, None)
    password = environ.pop(signing.password_env, None)
    if not secret or not secret.strip():
        raise ReleaseError(
            f"{signing.secret_key_env} is not set: this repository signs its release checksums ([signing] in "
            f"release.toml), so the signing job must provide the private key there (and its password in "
            f"{signing.password_env}); see `vlr help signing`"
        )
    if password is not None:
        password = password.rstrip("\r\n")  # minisign itself strips the newline a password prompt leaves
    return secret, password or None


def _verify(config: Config, message: bytes, signature: bytes, *, now: datetime | None) -> Verification:
    signing = require_signing(config)
    verification = verify_detached(
        message,
        signature,
        scheme=get_scheme(signing.scheme),
        policy=make_policy(signing.policy, signing.trusted_keys),
        at=now,
    )
    expected = release_binding(config)
    for name in BINDING_FIELDS:
        actual = verification.metadata.get(name)
        if actual != expected[name]:
            raise SignatureInvalid(
                f"the signature was made for {name} {actual!r}, but this release is {name} {expected[name]!r} "
                "(a signature of another release or project)"
            )
    return verification


@dataclass
class SignatureResult:
    path: Path
    key: TrustedKey
    metadata: dict[str, str]
    policy: str

    def as_dict(self) -> dict:
        return {
            "signature": self.path.name,
            "path": str(self.path),
            "scheme": self.key.scheme,
            "key_id": self.key.id,
            "policy": self.policy,
            "not_after": self.key.not_after.isoformat() if self.key.not_after else None,
            "trusted_comment": self.metadata,
        }


def sign_release(
    config: Config,
    *,
    environ: MutableMapping[str, str] | None = None,
    now: datetime | None = None,
    log: Callable[[str], None] = print,
) -> SignatureResult:
    signing = require_signing(config)
    scheme = get_scheme(signing.scheme)
    issues = verify_sha256sums(config.output_dir)
    if issues:
        raise ReleaseError(f"refusing to sign {SHA256SUMS_NAME}: " + "; ".join(issues))
    message = (config.output_dir / SHA256SUMS_NAME).read_bytes()
    metadata = release_metadata(config)  # runs git, before the key is read: no child process ever sees it
    secret, password = _take_secret(signing, os.environ if environ is None else environ)
    try:
        signature = scheme.sign(secret, password, message, metadata, UNTRUSTED_COMMENT)
    finally:
        secret = password = None  # noqa: F841 - drop the references as early as possible
    # The gate: the trusted keys pinned in release.toml, never the key derived from the secret.
    verification = _verify(config, message, signature, now=now)
    path = signature_path(config)
    atomic_write_text(path, signature.decode("ascii"))
    path.chmod(0o644)
    log(f"signed {SHA256SUMS_NAME} -> {path.name} with {verification.key.scheme} key {verification.key.id}; "
        f"verified against the trusted keys ({verification.policy})")
    return SignatureResult(path, verification.key, verification.metadata, verification.policy)


def verify_release_signature(config: Config, *, now: datetime | None = None) -> SignatureResult:
    """SHA256SUMS matches the assets, its signature exists and verifies with a trusted key, and it
    was made for this release. Raises otherwise."""
    sums = config.output_dir / SHA256SUMS_NAME
    path = signature_path(config)
    if not sums.is_file():
        raise ReleaseError(f"{SHA256SUMS_NAME} is missing under {config.output_dir} (run `vlr checksums`)")
    if not path.is_file():
        raise ReleaseError(
            f"{path.name} is missing under {config.output_dir}: this repository signs its release checksums "
            f"([signing] in release.toml); run `vlr sign` in the signing job and pass its output on before publishing"
        )
    issues = verify_sha256sums(config.output_dir)
    if issues:
        raise ReleaseError(f"{SHA256SUMS_NAME} does not match the release assets: " + "; ".join(issues))
    verification = _verify(config, sums.read_bytes(), path.read_bytes(), now=now)
    return SignatureResult(path, verification.key, verification.metadata, verification.policy)
