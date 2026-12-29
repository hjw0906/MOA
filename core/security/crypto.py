"""Local data encryption (AES-256-GCM) and device pairing authentication (HMAC-SHA256)."""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
from typing import Tuple
from cryptography.hazmat.primitives.ciphers.aead import AESGCM


class LocalCrypto:
    """AES-256-GCM authenticated encryption for local secrets, memory, and sync payloads."""

    def __init__(self, key: bytes) -> None:
        if len(key) != 32:
            raise ValueError("AES-256 key must be exactly 32 bytes.")
        self._aesgcm = AESGCM(key)
        self._key = key

    @classmethod
    def from_passphrase(cls, passphrase: str, salt: bytes) -> "LocalCrypto":
        key = hashlib.pbkdf2_hmac(
            "sha256", passphrase.encode("utf-8"), salt, iterations=200_000, dklen=32
        )
        return cls(key)

    @classmethod
    def generate_key(cls) -> bytes:
        return os.urandom(32)

    def encrypt_bytes(self, plaintext: bytes, associated_data: bytes = b"") -> Tuple[str, str]:
        nonce = os.urandom(12)
        ciphertext = self._aesgcm.encrypt(nonce, plaintext, associated_data or None)
        return (
            base64.b64encode(nonce).decode("ascii"),
            base64.b64encode(ciphertext).decode("ascii"),
        )

    def decrypt_bytes(self, nonce_b64: str, ciphertext_b64: str, associated_data: bytes = b"") -> bytes:
        nonce = base64.b64decode(nonce_b64)
        ciphertext = base64.b64decode(ciphertext_b64)
        return self._aesgcm.decrypt(nonce, ciphertext, associated_data or None)

    def encrypt_text(self, text: str) -> str:
        nonce_b64, ct_b64 = self.encrypt_bytes(text.encode("utf-8"))
        return f"enc:v1:{nonce_b64}:{ct_b64}"

    def decrypt_text(self, token: str) -> str:
        if not token.startswith("enc:v1:"):
            return token
        _, _, nonce_b64, ct_b64 = token.split(":", 3)
        return self.decrypt_bytes(nonce_b64, ct_b64).decode("utf-8")


class DeviceAuth:
    """Device-to-device shared-secret pairing and request MAC verification."""

    @staticmethod
    def hash_secret(shared_secret: str) -> str:
        return hashlib.sha256(shared_secret.encode("utf-8")).hexdigest()

    @staticmethod
    def derive_sync_key(shared_secret: str) -> bytes:
        return hashlib.pbkdf2_hmac(
            "sha256",
            shared_secret.encode("utf-8"),
            b"MOA_P2P_SYNC_V1_SALT",
            iterations=100_000,
            dklen=32,
        )

    @staticmethod
    def sign_envelope(shared_secret: str, sender_id: str, nonce_b64: str, ciphertext_b64: str) -> str:
        msg = f"{sender_id}|{nonce_b64}|{ciphertext_b64}".encode("utf-8")
        return hmac.new(shared_secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()

    @staticmethod
    def verify_envelope(
        shared_secret: str, sender_id: str, nonce_b64: str, ciphertext_b64: str, mac_hex: str
    ) -> bool:
        expected = DeviceAuth.sign_envelope(shared_secret, sender_id, nonce_b64, ciphertext_b64)
        return hmac.compare_digest(expected, mac_hex)
