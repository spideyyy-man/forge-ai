import uuid
from unittest.mock import AsyncMock

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.core.database as db_mod
import app.models  # noqa: F401 - register all metadata
from app.models.device import Device, DeviceStatus
from app.models.user import User
from app.websocket.manager import ConnectionManager


@pytest.mark.asyncio
async def test_heartbeat_closes_socket_of_device_revoked_elsewhere(tmp_path, monkeypatch):
    engine = create_async_engine(f"sqlite+aiosqlite:///{(tmp_path / 'revoke.sqlite3').as_posix()}")
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(db_mod, "AsyncSessionLocal", sessions)
    async with engine.begin() as connection:
        await connection.run_sync(db_mod.Base.metadata.create_all)
    user = User(id=uuid.uuid4(), email="revoke@example.test", username="revoke", hashed_password="unused")
    device = Device(id=uuid.uuid4(), user_id=user.id, name="laptop", status=DeviceStatus.ACTIVE)
    async with sessions() as db:
        db.add(user)
        await db.flush()
        db.add(device)
        await db.commit()

    manager, socket = ConnectionManager(), AsyncMock()
    await manager.connect_device(socket, str(device.id))
    await manager.touch_device(str(device.id))
    assert manager.is_device_connected(str(device.id))

    async with sessions() as db:  # another worker revokes the device
        (await db.get(Device, device.id)).status = DeviceStatus.REVOKED
        await db.commit()
    await manager.touch_device(str(device.id))

    assert not manager.is_device_connected(str(device.id))
    socket.close.assert_awaited_once()
    await engine.dispose()
