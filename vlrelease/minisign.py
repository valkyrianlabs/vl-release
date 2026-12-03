"""minisign signatures and keys, implemented natively (https://jedisct1.github.io/minisign/).

Only the file formats are implemented here. The primitives come from reviewed libraries:
Ed25519 from pyca/cryptography (OpenSSL), imported only when a key is used, so that nothing else
in vl-release needs it; BLAKE2b and scrypt from the standard library's hashlib. The output
verifies with the stock tool: `minisign -Vm SHA256SUMS -P <public key>`.

Formats (integers little-endian, binary blobs base64 on one line):

    public key   untrusted comment: <text>
                 base64( "Ed" | key_id[8] | ed25519_public[32] )

    secret key   untrusted comment: <text>
                 base64( "Ed" | kdf[2] | "B2" | salt[32] | opslimit[8] | memlimit[8]
                         | (key_id[8] | ed25519_secret[64] | checksum[32]) XOR stream[104] )
                 kdf "Sc": stream = scrypt(password, salt) with libsodium's parameters for
                 opslimit/memlimit (crypto_pwhash_scryptsalsa208sha256); kdf 0x0000: no
                 password (`minisign -G -W`), the stream is all zeros and the stock tool
                 leaves the checksum zeroed.
                 ed25519_secret = seed[32] | public[32];
                 checksum = BLAKE2b-256("Ed" | key_id | ed25519_secret)

    signature    untrusted comment: <text>
                 base64( alg[2] | key_id[8] | signature[64] )
                 trusted comment: <text>
                 base64( global_signature[64] )
                 alg "ED" (minisign's default, the only one written here):
                     signature = Ed25519(BLAKE2b-512(message))
                 alg "Ed" (legacy, accepted when verifying): signature = Ed25519(message)
                 global_signature = Ed25519(signature | trusted comment), so the trusted
                 comment is authenticated and the untrusted one is not.

The key id is displayed the way minisign prints it: uppercase hexadecimal of the little-endian
64-bit integer, without leading zeros.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import os
from dataclasses import dataclass

from vlrelease.errors import ReleaseError

SIG_ALG = b"Ed"
PREHASHED_ALG = b"ED"
KDF_SCRYPT = b"Sc"
KDF_NONE = b"\x00\x00"
CHK_ALG = b"B2"

KEY_ID_BYTES = 8
PUBLIC_KEY_BYTES = 32
SECRET_KEY_BYTES = 64
SIGNATURE_BYTES = 64
CHECKSUM_BYTES = 32
SALT_BYTES = 32
KEYNUM_SK_BYTES = KEY_ID_BYTES + SECRET_KEY_BYTES + CHECKSUM_BYTES  # 104

PUBLIC_KEY_BLOB = len(SIG_ALG) + KEY_ID_BYTES + PUBLIC_KEY_BYTES  # 42
SECRET_KEY_BLOB = 2 + 2 + 2 + SALT_BYTES + 8 + 8 + KEYNUM_SK_BYTES  # 158
SIGNATURE_BLOB = 2 + KEY_ID_BYTES + SIGNATURE_BYTES  # 74

UNTRUSTED_PREFIX = "untrusted comment: "
TRUSTED_PREFIX = "trusted comment: "
# minisign's limits (COMMENTMAXBYTES, TRUSTEDCOMMENTMAXBYTES), including the prefix.
UNTRUSTED_COMMENT_MAX = 1024
TRUSTED_COMMENT_MAX = 8192

# libsodium's crypto_pwhash_scryptsalsa208sha256 *_SENSITIVE limits: what `minisign -G` uses.
OPSLIMIT_SENSITIVE = 33554432
MEMLIMIT_SENSITIVE = 1073741824
# hashlib.scrypt refuses maxmem above INT_MAX; minisign's own keys need about 1 GiB.
_SCRYPT_MAXMEM_CAP = 2**31 - 1


class MinisignError(ReleaseError):
    """A malformed minisign key or signature, a wrong password, or a signature that does not verify."""


class CryptoUnavailable(ReleaseError):
    pass


_BACKEND: tuple | None = None
_BACKEND_ERROR: str | None = None


def _ed25519():
    """pyca/cryptography's Ed25519, imported on first use (only signing repositories need it)."""
    global _BACKEND, _BACKEND_ERROR
    if _BACKEND is not None:
        return _BACKEND
    if _BACKEND_ERROR is None:
        try:
            from cryptography.exceptions import InvalidSignature
            from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
            from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
        except ImportError:
            _BACKEND_ERROR = (
                "Release signing needs the Python package `cryptography` (pyca) for Ed25519: "
                "`apt install python3-cryptography` (Debian/Ubuntu) or `pip install cryptography`."
            )
        except (KeyboardInterrupt, SystemExit):
            raise
        except BaseException as exc:  # noqa: BLE001 - pyo3's PanicException is a BaseException
            # A build for another Python, e.g. Ubuntu's python3-cryptography (made for the system
            # Python) found by a newer interpreter, panics on import instead of failing cleanly.
            _BACKEND_ERROR = (
                f"The installed Python package `cryptography` does not load in this Python "
                f"({type(exc).__name__}: {exc}); run vl-release with the Python it was built for "
                "(Debian/Ubuntu python3-cryptography: /usr/bin/python3) or install a matching build."
            )
        else:
            _BACKEND = (InvalidSignature, Ed25519PrivateKey, Ed25519PublicKey, Encoding, PublicFormat)
            return _BACKEND
    raise CryptoUnavailable(_BACKEND_ERROR)


def crypto_available() -> bool:
    try:
        _ed25519()
    except CryptoUnavailable:
        return False
    return True


def format_key_id(key_id: bytes) -> str:
    return format(int.from_bytes(key_id, "little"), "X")


def parse_key_id(text: str) -> bytes:
    """`9D92931126AE543F` (any case, leading zeros optional) -> the 8 key-id bytes."""
    value = text.strip()
    if not value or len(value) > 16 or any(ch not in "0123456789abcdefABCDEF" for ch in value):
        raise MinisignError(f"{text!r} is not a minisign key id (up to 16 hexadecimal digits)")
    return int(value, 16).to_bytes(KEY_ID_BYTES, "little")


def _b64(line: str, size: int, what: str) -> bytes:
    try:
        blob = base64.b64decode(line.strip(), validate=True)
    except (binascii.Error, ValueError):
        raise MinisignError(f"the {what} is not valid base64") from None
    if len(blob) != size:
        raise MinisignError(f"the {what} has {len(blob)} bytes, expected {size}")
    return blob


def _blake2b(data: bytes, size: int) -> bytes:
    return hashlib.blake2b(data, digest_size=size).digest()


# --- public keys ----------------------------------------------------------------------------------


@dataclass(frozen=True)
class PublicKey:
    key_id: bytes
    key: bytes

    @property
    def id(self) -> str:
        return format_key_id(self.key_id)

    def encode(self) -> str:
        """The base64 line (what `minisign -P` takes)."""
        return base64.b64encode(SIG_ALG + self.key_id + self.key).decode("ascii")

    def file_text(self, comment: str | None = None) -> str:
        """A minisign.pub file."""
        return f"{UNTRUSTED_PREFIX}{comment or f'minisign public key {self.id}'}\n{self.encode()}\n"


def parse_public_key(text: str) -> PublicKey:
    """A public key: the base64 line alone, or a minisign.pub file (comment line + base64 line)."""
    lines = [line.strip() for line in text.strip().splitlines() if line.strip()]
    if len(lines) == 2 and lines[0].startswith(UNTRUSTED_PREFIX):
        lines = lines[1:]
    if len(lines) != 1:
        raise MinisignError("a minisign public key is one base64 line (optionally after its untrusted comment)")
    blob = _b64(lines[0], PUBLIC_KEY_BLOB, "public key")
    if blob[:2] != SIG_ALG:
        raise MinisignError(f"unsupported public key algorithm {blob[:2]!r} (only Ed25519, \"Ed\")")
    return PublicKey(key_id=blob[2:10], key=blob[10:])


# --- secret keys ----------------------------------------------------------------------------------


@dataclass(frozen=True, repr=False)
class SecretKey:
    key_id: bytes
    seed: bytes
    public: bytes

    def __repr__(self) -> str:  # never print key material
        return f"SecretKey(id={format_key_id(self.key_id)})"

    @property
    def id(self) -> str:
        return format_key_id(self.key_id)

    @property
    def public_key(self) -> PublicKey:
        return PublicKey(self.key_id, self.public)


def scrypt_params(opslimit: int, memlimit: int) -> tuple[int, int, int]:
    """libsodium's pickparams(): (N, r, p) for crypto_pwhash_scryptsalsa208sha256."""
    opslimit = max(opslimit, 32768)
    r = 8
    if opslimit < memlimit // 32:
        p = 1
        max_n = opslimit // (r * 4)
    else:
        max_n = memlimit // (r * 128)
    n_log2 = 1
    while n_log2 < 63 and (1 << n_log2) <= max_n // 2:
        n_log2 += 1
    if not opslimit < memlimit // 32:
        max_rp = min((opslimit // 4) // (1 << n_log2), 0x3FFFFFFF)
        p = max_rp // r
    return 1 << n_log2, r, p


def _scrypt_stream(password: bytes, salt: bytes, opslimit: int, memlimit: int) -> bytes:
    n, r, p = scrypt_params(opslimit, memlimit)
    if p < 1:
        raise MinisignError("the secret key's scrypt parameters are invalid")
    needed = 128 * r * (n + 2 + p)
    if needed > _SCRYPT_MAXMEM_CAP:
        raise MinisignError("the secret key's scrypt parameters need more memory than vl-release allows (2 GiB)")
    try:
        return hashlib.scrypt(password, salt=salt, n=n, r=r, p=p, maxmem=min(needed + (1 << 20), _SCRYPT_MAXMEM_CAP),
                              dklen=KEYNUM_SK_BYTES)
    except (ValueError, MemoryError) as exc:
        raise MinisignError(f"cannot derive the secret key's decryption key (scrypt N={n}, r={r}, p={p}): {exc}") from None


def _xor(data: bytes, stream: bytes) -> bytearray:
    return bytearray(a ^ b for a, b in zip(data, stream, strict=True))


def _secret_checksum(key_id: bytes, secret: bytes) -> bytes:
    return _blake2b(SIG_ALG + key_id + secret, CHECKSUM_BYTES)


def is_encrypted_secret_key(text: str) -> bool:
    return _secret_blob(text)[2:4] == KDF_SCRYPT


def _secret_blob(text: str) -> bytes:
    lines = [line.strip() for line in text.strip().splitlines() if line.strip()]
    if len(lines) == 2 and lines[0].startswith(UNTRUSTED_PREFIX):
        lines = lines[1:]
    if len(lines) != 1:
        raise MinisignError("a minisign secret key is one base64 line (optionally after its untrusted comment)")
    return _b64(lines[0], SECRET_KEY_BLOB, "secret key")


def parse_secret_key(text: str, password: str | None) -> SecretKey:
    """Decode (and decrypt) a minisign secret key. Errors never contain key material."""
    blob = _secret_blob(text)
    sig_alg, kdf, chk_alg = blob[0:2], blob[2:4], blob[4:6]
    if sig_alg != SIG_ALG:
        raise MinisignError(f"unsupported secret key algorithm {sig_alg!r} (only Ed25519, \"Ed\")")
    if chk_alg != CHK_ALG:
        raise MinisignError(f"unsupported secret key checksum algorithm {chk_alg!r} (only BLAKE2b, \"B2\")")
    salt = blob[6:38]
    opslimit = int.from_bytes(blob[38:46], "little")
    memlimit = int.from_bytes(blob[46:54], "little")
    sealed = blob[54:]
    if kdf == KDF_SCRYPT:
        if not password:
            raise MinisignError("the secret key is password-protected, but no password was given")
        plain = _xor(sealed, _scrypt_stream(password.encode("utf-8"), salt, opslimit, memlimit))
    elif kdf == KDF_NONE:
        plain = bytearray(sealed)
    else:
        raise MinisignError(f"unsupported secret key encryption {kdf!r} (only scrypt, \"Sc\", or none)")
    try:
        key_id, secret, checksum = bytes(plain[:8]), bytes(plain[8:72]), bytes(plain[72:])
        # `minisign -G -W` (0.11) leaves a passwordless key's checksum zeroed and does not check it;
        # the public-half check below still catches a corrupted key.
        unchecked = kdf == KDF_NONE and checksum == bytes(CHECKSUM_BYTES)
        if not unchecked and not hmac.compare_digest(checksum, _secret_checksum(key_id, secret)):
            if kdf == KDF_SCRYPT:
                raise MinisignError("wrong password for the secret key (or the key is corrupted)")
            raise MinisignError("the secret key is corrupted (checksum mismatch)")
        seed, public = secret[:32], secret[32:]
        if derive_public(seed) != public:
            raise MinisignError("the secret key is corrupted (its public half does not match the seed)")
        return SecretKey(key_id=key_id, seed=seed, public=public)
    finally:
        plain[:] = bytes(len(plain))  # best effort: Python may keep other copies


def derive_public(seed: bytes) -> bytes:
    _invalid, private_cls, _public_cls, encoding, public_format = _ed25519()
    return private_cls.from_private_bytes(seed).public_key().public_bytes(encoding.Raw, public_format.Raw)


def generate_secret_key() -> SecretKey:
    """A fresh Ed25519 key with a random key id (as `minisign -G` makes them)."""
    seed = os.urandom(32)
    return SecretKey(key_id=os.urandom(KEY_ID_BYTES), seed=seed, public=derive_public(seed))


def encode_secret_key(
    key: SecretKey,
    password: str | None,
    *,
    opslimit: int = OPSLIMIT_SENSITIVE,
    memlimit: int = MEMLIMIT_SENSITIVE,
    salt: bytes | None = None,
    comment: str = "minisign encrypted secret key",
) -> str:
    """A minisign secret key file. Used by the tests for throwaway keys; real release keys are
    made offline with the stock tool (`minisign -G`)."""
    salt = salt if salt is not None else os.urandom(SALT_BYTES)
    secret = key.seed + key.public
    plain = key.key_id + secret + _secret_checksum(key.key_id, secret)
    if password:
        kdf, sealed = KDF_SCRYPT, bytes(_xor(plain, _scrypt_stream(password.encode("utf-8"), salt, opslimit, memlimit)))
    else:
        kdf, sealed, opslimit, memlimit, salt = KDF_NONE, plain, 0, 0, bytes(SALT_BYTES)
    blob = (
        SIG_ALG + kdf + CHK_ALG + salt + opslimit.to_bytes(8, "little") + memlimit.to_bytes(8, "little") + sealed
    )
    return f"{UNTRUSTED_PREFIX}{comment}\n{base64.b64encode(blob).decode('ascii')}\n"


# --- signatures -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class Signature:
    algorithm: bytes
    key_id: bytes
    signature: bytes
    trusted_comment: str
    global_signature: bytes
    untrusted_comment: str = ""

    @property
    def key_id_text(self) -> str:
        return format_key_id(self.key_id)

    def encode(self) -> str:
        return (
            f"{UNTRUSTED_PREFIX}{self.untrusted_comment}\n"
            f"{base64.b64encode(self.algorithm + self.key_id + self.signature).decode('ascii')}\n"
            f"{TRUSTED_PREFIX}{self.trusted_comment}\n"
            f"{base64.b64encode(self.global_signature).decode('ascii')}\n"
        )


def _check_comment(comment: str, limit: int, what: str) -> None:
    if "\n" in comment or "\r" in comment:
        raise MinisignError(f"the {what} must be a single line")
    if len(comment.encode("utf-8")) >= limit:
        raise MinisignError(f"the {what} is longer than minisign accepts")


def parse_signature(data: bytes | str) -> Signature:
    """Parse a .minisig file without verifying it."""
    try:
        text = data.decode("utf-8") if isinstance(data, bytes) else data
    except UnicodeDecodeError:
        raise MinisignError("the signature file is not UTF-8 text") from None
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    lines = [line.rstrip("\r") for line in lines]
    if len(lines) != 4:
        raise MinisignError(f"a minisign signature file has 4 lines, this one has {len(lines)}")
    untrusted, sig_line, trusted, global_line = lines
    if not untrusted.startswith(UNTRUSTED_PREFIX):
        raise MinisignError(f"line 1 of the signature must start with {UNTRUSTED_PREFIX!r}")
    if not trusted.startswith(TRUSTED_PREFIX):
        raise MinisignError(f"line 3 of the signature must start with {TRUSTED_PREFIX!r}")
    if len(trusted.encode("utf-8")) > TRUSTED_COMMENT_MAX:
        raise MinisignError("the trusted comment is longer than minisign accepts")
    blob = _b64(sig_line, SIGNATURE_BLOB, "signature")
    if blob[:2] not in (PREHASHED_ALG, SIG_ALG):
        raise MinisignError(f"unsupported signature algorithm {blob[:2]!r} (\"ED\" or \"Ed\")")
    return Signature(
        algorithm=blob[:2],
        key_id=blob[2:10],
        signature=blob[10:],
        trusted_comment=trusted[len(TRUSTED_PREFIX):],
        global_signature=_b64(global_line, SIGNATURE_BYTES, "global signature"),
        untrusted_comment=untrusted[len(UNTRUSTED_PREFIX):],
    )


def prehash(message: bytes) -> bytes:
    return _blake2b(message, 64)


def sign(key: SecretKey, message: bytes, *, trusted_comment: str, untrusted_comment: str | None = None) -> Signature:
    """A prehashed ("ED") signature, the format `minisign -S` writes by default."""
    _check_comment(trusted_comment, TRUSTED_COMMENT_MAX - len(TRUSTED_PREFIX), "trusted comment")
    untrusted = untrusted_comment if untrusted_comment is not None else f"signature from minisign secret key {key.id}"
    _check_comment(untrusted, UNTRUSTED_COMMENT_MAX - len(UNTRUSTED_PREFIX), "untrusted comment")
    _invalid, private_cls, *_ = _ed25519()
    private = private_cls.from_private_bytes(key.seed)
    signature = private.sign(prehash(message))
    global_signature = private.sign(signature + trusted_comment.encode("utf-8"))
    return Signature(PREHASHED_ALG, key.key_id, signature, trusted_comment, global_signature, untrusted)


def verify(public: PublicKey, message: bytes, signature: Signature) -> str:
    """Check `signature` over `message` with `public`, as `minisign -V` does; returns the
    (now authenticated) trusted comment. Raises MinisignError otherwise."""
    if not hmac.compare_digest(signature.key_id, public.key_id):
        raise MinisignError(
            f"the signature was made with key {signature.key_id_text}, not with the key {public.id} it is checked against"
        )
    invalid, _private_cls, public_cls, *_ = _ed25519()
    try:
        verifier = public_cls.from_public_bytes(public.key)
    except ValueError:
        raise MinisignError(f"public key {public.id} is not a valid Ed25519 key") from None
    signed = prehash(message) if signature.algorithm == PREHASHED_ALG else message
    try:
        verifier.verify(signature.signature, signed)
    except invalid:
        raise MinisignError(f"the signature does not verify with key {public.id}: the file was modified or signed by another key") from None
    try:
        verifier.verify(signature.global_signature, signature.signature + signature.trusted_comment.encode("utf-8"))
    except invalid:
        raise MinisignError(f"the trusted comment's signature does not verify with key {public.id}: the comment was modified") from None
    return signature.trusted_comment
