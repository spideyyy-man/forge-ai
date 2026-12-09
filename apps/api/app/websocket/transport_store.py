"""Durable transport receipts for authenticated device WebSockets."""
import hashlib
import json
import logging
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from app.core import database
from app.core.security import decrypt_api_key, encrypt_api_key
from app.models.device_transport import (
    DeviceTransportMessage,
    TransportDirection,
    TransportStatus,
)

logger = logging.getLogger(__name__)


def _canonical_payload(payload: dict) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)


def _payload_hash(payload: dict) -> str:
    return hashlib.sha256(_canonical_payload(payload).encode("utf-8")).hexdigest()


async def persist_outbound(device_id: str, payload: dict, *, replay_safe: bool) -> None:
    """Commit an encrypted outbound message before attempting socket delivery."""
    message_id = payload.get("message_id")
    if not isinstance(message_id, str) or not message_id or len(message_id) > 64:
        raise ValueError("A valid v1 message_id is required for durable delivery")
    device_uuid = UUID(str(device_id))
    encoded = _canonical_payload(payload)
    digest = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
    encrypted = encrypt_api_key(encoded)
    async with database.AsyncSessionLocal() as db:
        await db.execute(
            DeviceTransportMessage.__table__.delete().where(
                DeviceTransportMessage.device_id == device_uuid,
                DeviceTransportMessage.direction == TransportDirection.OUTBOUND,
                DeviceTransportMessage.status == TransportStatus.ACKED,
                DeviceTransportMessage.created_at < datetime.now(timezone.utc) - timedelta(days=30),
            )
        )
        existing = await db.execute(select(DeviceTransportMessage).where(
            DeviceTransportMessage.device_id == device_uuid,
            DeviceTransportMessage.direction == TransportDirection.OUTBOUND,
            DeviceTransportMessage.message_id == message_id,
        ))
        row = existing.scalar_one_or_none()
        if row:
            if row.payload_hash != digest:
                raise ValueError("message_id was reused with a different payload")
            return
        db.add(DeviceTransportMessage(
            device_id=device_uuid,
            direction=TransportDirection.OUTBOUND,
            message_id=message_id,
            message_type=str(payload.get("type", "unknown"))[:80],
            payload_hash=digest,
            encrypted_payload=encrypted,
            status=TransportStatus.PENDING,
            replay_safe=replay_safe,
        ))
        try:
            await db.commit()
        except IntegrityError:
            await db.rollback()
            existing = await db.execute(select(DeviceTransportMessage).where(
                DeviceTransportMessage.device_id == device_uuid,
                DeviceTransportMessage.direction == TransportDirection.OUTBOUND,
                DeviceTransportMessage.message_id == message_id,
            ))
            row = existing.scalar_one_or_none()
            if row is None or row.payload_hash != digest:
                raise ValueError("Conflicting concurrent transport message_id")


async def record_outbound_attempt(device_id: str, message_id: str) -> None:
    async with database.AsyncSessionLocal() as db:
        await db.execute(update(DeviceTransportMessage).where(
            DeviceTransportMessage.device_id == UUID(str(device_id)),
            DeviceTransportMessage.direction == TransportDirection.OUTBOUND,
            DeviceTransportMessage.message_id == message_id,
            DeviceTransportMessage.status == TransportStatus.PENDING,
        ).values(
            attempts=DeviceTransportMessage.attempts + 1,
            last_sent_at=datetime.now(timezone.utc),
        ))
        await db.commit()


async def acknowledge_outbound(device_id: str, message_id: str, status: str) -> bool:
    if status not in {"processed", "duplicate"}:
        if status == "uncertain":
            async with database.AsyncSessionLocal() as db:
                result = await db.execute(update(DeviceTransportMessage).where(
                    DeviceTransportMessage.device_id == UUID(str(device_id)),
                    DeviceTransportMessage.direction == TransportDirection.OUTBOUND,
                    DeviceTransportMessage.message_id == message_id,
                    DeviceTransportMessage.status == TransportStatus.PENDING,
                ).values(status=TransportStatus.UNCERTAIN))
                await db.commit()
                return bool(result.rowcount)
        return False
    async with database.AsyncSessionLocal() as db:
        result = await db.execute(update(DeviceTransportMessage).where(
            DeviceTransportMessage.device_id == UUID(str(device_id)),
            DeviceTransportMessage.direction == TransportDirection.OUTBOUND,
            DeviceTransportMessage.message_id == message_id,
            DeviceTransportMessage.status == TransportStatus.PENDING,
        ).values(
            status=TransportStatus.ACKED,
            acknowledged_at=datetime.now(timezone.utc),
        ))
        await db.commit()
        return bool(result.rowcount)


async def claim_inbound(device_id: str, payload: dict) -> str:
    """Claim an inbound ID once. PROCESSING after a crash is deliberately not replayed."""
    message_id = payload.get("message_id")
    if not isinstance(message_id, str) or not message_id or len(message_id) > 64:
        return "invalid"
    device_uuid = UUID(str(device_id))
    digest = _payload_hash(payload)
    async with database.AsyncSessionLocal() as db:
        await db.execute(
            DeviceTransportMessage.__table__.delete().where(
                DeviceTransportMessage.device_id == device_uuid,
                DeviceTransportMessage.direction == TransportDirection.INBOUND,
                DeviceTransportMessage.status == TransportStatus.ACKED,
                DeviceTransportMessage.created_at < datetime.now(timezone.utc) - timedelta(days=90),
            )
        )
        result = await db.execute(select(DeviceTransportMessage).where(
            DeviceTransportMessage.device_id == device_uuid,
            DeviceTransportMessage.direction == TransportDirection.INBOUND,
            DeviceTransportMessage.message_id == message_id,
        ))
        row = result.scalar_one_or_none()
        if row:
            if row.payload_hash != digest:
                await db.commit()
                return "conflict"
            claim_status = "processed" if row.status == TransportStatus.ACKED else "uncertain"
            await db.commit()
            return claim_status
        db.add(DeviceTransportMessage(
            device_id=device_uuid,
            direction=TransportDirection.INBOUND,
            message_id=message_id,
            message_type=str(payload.get("type", "unknown"))[:80],
            payload_hash=digest,
            encrypted_payload=None,
            status=TransportStatus.PROCESSING,
            replay_safe=False,
        ))
        try:
            await db.commit()
            return "new"
        except IntegrityError:
            await db.rollback()
            return "uncertain"


async def complete_inbound(device_id: str, message_id: str) -> None:
    async with database.AsyncSessionLocal() as db:
        await db.execute(update(DeviceTransportMessage).where(
            DeviceTransportMessage.device_id == UUID(str(device_id)),
            DeviceTransportMessage.direction == TransportDirection.INBOUND,
            DeviceTransportMessage.message_id == message_id,
            DeviceTransportMessage.status == TransportStatus.PROCESSING,
        ).values(
            status=TransportStatus.ACKED,
            acknowledged_at=datetime.now(timezone.utc),
        ))
        await db.commit()


async def replayable_outbound(device_id: str, limit: int = 100) -> list[dict]:
    """Return only explicitly replay-safe messages and messages never attempted."""
    async with database.AsyncSessionLocal() as db:
        result = await db.execute(select(DeviceTransportMessage).where(
            DeviceTransportMessage.device_id == UUID(str(device_id)),
            DeviceTransportMessage.direction == TransportDirection.OUTBOUND,
            DeviceTransportMessage.status == TransportStatus.PENDING,
            (
                (DeviceTransportMessage.replay_safe.is_(True))
                | (DeviceTransportMessage.attempts == 0)
            ),
        ).order_by(DeviceTransportMessage.created_at.asc()).limit(limit))
        rows = result.scalars().all()
        messages = []
        for row in rows:
            if not row.encrypted_payload:
                continue
            try:
                messages.append(json.loads(decrypt_api_key(row.encrypted_payload)))
            except (ValueError, TypeError, json.JSONDecodeError):
                logger.exception("Could not decrypt queued device message %s", row.message_id)
                await db.execute(update(DeviceTransportMessage).where(
                    DeviceTransportMessage.id == row.id
                ).values(status=TransportStatus.UNCERTAIN))
        await db.commit()
        return messages


async def mark_ambiguous_outbound(device_id: str) -> None:
    """Non-replay-safe messages attempted before a disconnect require reconciliation."""
    async with database.AsyncSessionLocal() as db:
        await db.execute(update(DeviceTransportMessage).where(
            DeviceTransportMessage.device_id == UUID(str(device_id)),
            DeviceTransportMessage.direction == TransportDirection.OUTBOUND,
            DeviceTransportMessage.status == TransportStatus.PENDING,
            DeviceTransportMessage.replay_safe.is_(False),
            DeviceTransportMessage.attempts > 0,
        ).values(status=TransportStatus.UNCERTAIN))
        await db.commit()
