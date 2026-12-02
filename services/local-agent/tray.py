"""Windows system-tray launcher for the FORGE AI Local Workspace Agent.

Runs ``ForgeAgent`` in a background asyncio thread while presenting a minimal
system-tray icon (when ``pystray`` and ``Pillow`` are installed) with quick
actions to open Forge Web, open the config folder, or quit cleanly. Falls back
to standard CLI execution if optional tray dependencies are not installed.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
import threading
import webbrowser
from pathlib import Path

from app.main import ForgeAgent


def _build_tray_icon_image():
    from PIL import Image, ImageDraw

    size = 64
    img = Image.new("RGBA", (size, size), (12, 12, 19, 255))
    draw = ImageDraw.Draw(img)
    # Forge ember badge
    draw.rounded_rectangle([6, 6, size - 6, size - 6], radius=14, fill=(249, 115, 22, 255))
    draw.rectangle([22, 18, 44, 24], fill=(12, 12, 19, 255))
    draw.rectangle([22, 18, 28, 46], fill=(12, 12, 19, 255))
    draw.rectangle([22, 30, 40, 36], fill=(12, 12, 19, 255))
    return img


def _open_folder(folder: Path) -> None:
    try:
        if sys.platform == "win32":
            os.startfile(str(folder))  # type: ignore[attr-defined]
        else:
            webbrowser.open(folder.as_uri())
    except Exception:
        pass


def main() -> None:
    parser = argparse.ArgumentParser(description="FORGE AI Local Agent (System Tray)")
    parser.add_argument("--config", default="forge-agent.toml", help="Path to forge-agent.toml")
    parser.add_argument("--server", default=None, help="Override WebSocket server URL")
    parser.add_argument("--web-url", default="http://localhost:3000", help="Forge Web URL for tray shortcut")
    parser.add_argument("--debug", action="store_true", help="Enable debug logging")
    args = parser.parse_args()

    agent = ForgeAgent(config_path=args.config, server_url=args.server, debug=args.debug)

    try:
        import pystray
        from PIL import Image  # noqa: F401
    except ImportError:
        print(
            "Optional tray dependencies (pystray, pillow) not installed; "
            "starting FORGE AI Local Agent in standard console mode."
        )
        try:
            asyncio.run(agent.run())
        except KeyboardInterrupt:
            print("\nShutting down...")
        return

    loop = asyncio.new_event_loop()

    def _run_agent_loop() -> None:
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(agent.run())
        except Exception as exc:
            print(f"FORGE AI Local Agent stopped: {exc}")
        finally:
            loop.close()

    worker = threading.Thread(target=_run_agent_loop, name="forge-local-agent", daemon=True)
    worker.start()

    config_dir = Path(args.config).resolve().parent

    def _on_quit(icon, _item) -> None:
        if not loop.is_closed():
            for task in asyncio.all_tasks(loop):
                loop.call_soon_threadsafe(task.cancel)
        icon.stop()

    menu = pystray.Menu(
        pystray.MenuItem("FORGE AI Local Agent (Running)", None, enabled=False),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Open Forge AI Web", lambda _icon, _item: webbrowser.open(args.web_url)),
        pystray.MenuItem("Open Config Folder", lambda _icon, _item: _open_folder(config_dir)),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Quit Agent", _on_quit),
    )

    icon = pystray.Icon(
        "forge-local-agent",
        _build_tray_icon_image(),
        "FORGE AI Local Agent",
        menu,
    )
    icon.run()


if __name__ == "__main__":
    main()
