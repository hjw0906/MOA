"""Encrypted transport helper for MOA P2P LAN Sync."""
from __future__ import annotations

import json
from typing import List
from core.security.crypto import DeviceAuth, LocalCrypto
from shared.protocols.sync_protocol import (
    SYNC_PROTOCOL_VERSION,
    SyncEnvelope,
    SyncRecord,
)
from shared.schemas.models import utc_now_iso


class SyncCryptoTransport:
    def __init__(self, shared_secret: str) -> None:
        self.shared_secret = shared_secret
        self.crypto = LocalCrypto(DeviceAuth.derive_sync_key(shared_secret))

    def pack(
        self,
        sender_device_id: str,
        sender_name: str,
        sender_platform: str,
        records: List[SyncRecord],
    ) -> SyncEnvelope:
        plaintext = json.dumps(
            [r.to_dict() for r in records], ensure_ascii=False
        ).encode("utf-8")
        nonce_b64, ct_b64 = self.crypto.encrypt_bytes(
            plaintext, associated_data=sender_device_id.encode("utf-8")
        )
        mac = DeviceAuth.sign_envelope(self.shared_secret, sender_device_id, nonce_b64, ct_b64)
        return SyncEnvelope(
            protocol_version=SYNC_PROTOCOL_VERSION,
            sender_device_id=sender_device_id,
            sender_name=sender_name,
            sender_platform=sender_platform,
            sent_at=utc_now_iso(),
            nonce_b64=nonce_b64,
            ciphertext_b64=ct_b64,
            mac_hex=mac,
        )

    def unpack(self, envelope: SyncEnvelope) -> List[SyncRecord]:
        if not DeviceAuth.verify_envelope(
            self.shared_secret,
            envelope.sender_device_id,
            envelope.nonce_b64,
            envelope.ciphertext_b64,
            envelope.mac_hex,
        ):
            raise ValueError("Invalid HMAC signature on incoming MOA sync envelope.")
        plaintext = self.crypto.decrypt_bytes(
            envelope.nonce_b64,
            envelope.ciphertext_b64,
            associated_data=envelope.sender_device_id.encode("utf-8"),
        )
        raw_list = json.loads(plaintext.decode("utf-8"))
        return [SyncRecord.from_dict(item) for item in raw_list]
