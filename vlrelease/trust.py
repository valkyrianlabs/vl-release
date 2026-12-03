"""Signature schemes and trust policies for signed release checksums: the agility seam.

Three things are data, never constants:

- **Scheme** (`[signing] scheme`, `[[signing.trusted_keys]] scheme`): how a signature is made,
  encoded and checked, and the suffix of the signature file next to SHA256SUMS. One scheme exists
  today, `minisign-ed25519` (`SHA256SUMS.minisig`). Another algorithm is a new entry in SCHEMES.
- **Key id**: scheme-specific (minisign's 64-bit key number), carried inside every signature.
- **Trusted keys** (`[[signing.trusted_keys]]`): a list, so a rotation can overlap two keys,
  each with its scheme, id, public key and optional `not_after`.

A **trust policy** answers one question for a parsed, not yet verified signature: which key, if
any, is trusted to have made it at a given moment. Callers only ever call `policy.resolve()` and
then `scheme.verify()` with the key it returned (see `verify_detached`).

`pinned` (the only policy today) trusts exactly the keys listed in release.toml, until their
`not_after`. A later `delegated` policy (an offline root key that signs short-lived delegations
for release-signing keys) slots in as another entry in POLICIES: its `resolve()` would find the
delegation for the signature's key id (carried in the signed trusted comment, or committed next
to release.toml), check the root's signature over it with the same SCHEMES and its validity
window, and return the delegated key as a TrustedKey. Callers, signature files and release.toml's
existing keys stay as they are; the design note is in `vlr help signing`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable, Protocol

from vlrelease import minisign
from vlrelease.errors import ReleaseError


class UntrustedKey(ReleaseError):
    """The signature's key is not trusted (not pinned, expired, or of another scheme)."""


class SignatureInvalid(ReleaseError):
    """The signature does not verify, or does not cover what it must."""


@dataclass(frozen=True)
class TrustedKey:
    scheme: str
    id: str  # canonical, scheme-specific display form (minisign: uppercase hex, no leading zeros)
    public_key: str  # scheme-specific encoding (minisign: the base64 line `minisign -P` takes)
    not_after: datetime | None = None  # aware; the key is trusted up to and including this instant
    comment: str | None = None

    def expired(self, at: datetime) -> bool:
        return self.not_after is not None and at > self.not_after

    def as_dict(self) -> dict:
        return {
            "scheme": self.scheme,
            "id": self.id,
            "public_key": self.public_key,
            "not_after": self.not_after.isoformat() if self.not_after else None,
            "comment": self.comment,
        }


@dataclass(frozen=True)
class ParsedSignature:
    """A signature file decoded but not verified: `key_id` and `metadata` are claims until
    `Scheme.verify` succeeds."""

    scheme: str
    key_id: str
    metadata: dict[str, str]
    raw: object = field(repr=False, compare=False)


# --- schemes --------------------------------------------------------------------------------------


class Scheme(Protocol):
    name: str
    signature_suffix: str  # appended to the signed file's name

    def canonical_key(self, public_key: str) -> tuple[str, str]:
        """(canonical id, canonical encoding) of a public key; raises ReleaseError if malformed."""

    def canonical_id(self, key_id: str) -> str:
        ...

    def sign(self, secret: str, password: str | None, message: bytes, metadata: dict[str, str], untrusted: str) -> bytes:
        ...

    def parse(self, signature: bytes) -> ParsedSignature:
        ...

    def verify(self, key: TrustedKey, message: bytes, signature: ParsedSignature) -> dict[str, str]:
        """The authenticated metadata; raises SignatureInvalid."""


def encode_metadata(metadata: dict[str, str]) -> str:
    """`key:value` pairs separated by tabs: the trusted-comment convention minisign itself uses
    (`timestamp:...\tfile:...`). Values may not contain tabs or newlines."""
    parts = []
    for key, value in metadata.items():
        if not key or any(ch in key for ch in ":\t\r\n") or any(ch in value for ch in "\t\r\n"):
            raise ReleaseError(f"invalid signature metadata {key!r}: {value!r}")
        parts.append(f"{key}:{value}" if value != "" else key)
    return "\t".join(parts)


def decode_metadata(comment: str) -> dict[str, str]:
    metadata: dict[str, str] = {}
    for part in comment.split("\t"):
        key, _sep, value = part.partition(":")
        metadata.setdefault(key, value)
    return metadata


class MinisignEd25519:
    name = "minisign-ed25519"
    signature_suffix = ".minisig"

    def canonical_key(self, public_key: str) -> tuple[str, str]:
        key = minisign.parse_public_key(public_key)
        return key.id, key.encode()

    def canonical_id(self, key_id: str) -> str:
        return minisign.format_key_id(minisign.parse_key_id(key_id))

    def sign(self, secret: str, password: str | None, message: bytes, metadata: dict[str, str], untrusted: str) -> bytes:
        key = minisign.parse_secret_key(secret, password)
        # minisign's own trusted comment is `timestamp:<t>\tfile:<name>\tprehashed`; keep that shape.
        items = list(metadata.items())
        position = next((index + 1 for index, (name, _value) in enumerate(items) if name == "file"), len(items))
        items.insert(position, ("prehashed", ""))
        signature = minisign.sign(
            key, message, trusted_comment=encode_metadata(dict(items)), untrusted_comment=untrusted.format(key_id=key.id)
        )
        return signature.encode().encode("utf-8")

    def parse(self, signature: bytes) -> ParsedSignature:
        parsed = minisign.parse_signature(signature)
        return ParsedSignature(self.name, parsed.key_id_text, decode_metadata(parsed.trusted_comment), parsed)

    def verify(self, key: TrustedKey, message: bytes, signature: ParsedSignature) -> dict[str, str]:
        if not isinstance(signature.raw, minisign.Signature):
            raise SignatureInvalid(f"not a {self.name} signature")
        try:
            comment = minisign.verify(minisign.parse_public_key(key.public_key), message, signature.raw)
        except minisign.MinisignError as exc:
            raise SignatureInvalid(str(exc)) from None
        return decode_metadata(comment)


SCHEMES: dict[str, Scheme] = {scheme.name: scheme for scheme in (MinisignEd25519(),)}


def get_scheme(name: str) -> Scheme:
    try:
        return SCHEMES[name]
    except KeyError:
        raise ReleaseError(f"unknown signature scheme {name!r}; known: {', '.join(SCHEMES)}") from None


# --- trust policies -------------------------------------------------------------------------------


class TrustPolicy(Protocol):
    name: str

    def resolve(self, signature: ParsedSignature, *, at: datetime) -> TrustedKey:
        """The key trusted to have made `signature` at `at`; raises UntrustedKey."""


class PinnedKeys:
    """Trusted because pinned: exactly the keys listed in release.toml, until their not_after."""

    name = "pinned"

    def __init__(self, keys: tuple[TrustedKey, ...]) -> None:
        self.keys = keys

    def resolve(self, signature: ParsedSignature, *, at: datetime) -> TrustedKey:
        candidates = [key for key in self.keys if key.scheme == signature.scheme and key.id == signature.key_id]
        if not candidates:
            pinned = ", ".join(f"{key.id} ({key.scheme})" for key in self.keys) or "none"
            raise UntrustedKey(
                f"the signature was made with {signature.scheme} key {signature.key_id}, which is not a trusted key "
                f"in release.toml [[signing.trusted_keys]] (trusted: {pinned})"
            )
        valid = [key for key in candidates if not key.expired(at)]
        if not valid:
            expiry = max(key.not_after for key in candidates if key.not_after is not None)
            raise UntrustedKey(
                f"trusted key {signature.key_id} expired at {expiry.isoformat()} (now {at.isoformat(timespec='seconds')}); "
                "sign with its successor (`vlr help signing`: rotation)"
            )
        return valid[0]


POLICIES: dict[str, Callable[[tuple[TrustedKey, ...]], TrustPolicy]] = {"pinned": PinnedKeys}


def make_policy(name: str, keys: tuple[TrustedKey, ...]) -> TrustPolicy:
    try:
        factory = POLICIES[name]
    except KeyError:
        raise ReleaseError(f"unknown trust policy {name!r}; known: {', '.join(POLICIES)}") from None
    return factory(keys)


@dataclass(frozen=True)
class Verification:
    key: TrustedKey
    metadata: dict[str, str]
    policy: str


def verify_detached(
    message: bytes, signature: bytes, *, scheme: Scheme, policy: TrustPolicy, at: datetime | None = None
) -> Verification:
    """Parse, find the trusted key through the policy, verify. The only verification path."""
    when = at or datetime.now(timezone.utc)
    try:
        parsed = scheme.parse(signature)
    except minisign.MinisignError as exc:
        raise SignatureInvalid(f"malformed {scheme.name} signature: {exc}") from None
    key = policy.resolve(parsed, at=when)
    return Verification(key=key, metadata=scheme.verify(key, message, parsed), policy=policy.name)
