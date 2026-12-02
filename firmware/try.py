"""Call one of the clock's actions straight from this machine, without Home Assistant.

  .venv/bin/python firmware/try.py ulanzi.local notify message="Hei äö 21°C" color="#ff8800"
  .venv/bin/python firmware/try.py ulanzi.local set_page id=a message="A long text that has to scroll" seconds=5
  .venv/bin/python firmware/try.py ulanzi.local set_page id=b message="42 %" bar=42 effect=rainbow
  .venv/bin/python firmware/try.py ulanzi.local indicator index=1 color="#ff0000" blink=true
  .venv/bin/python firmware/try.py ulanzi.local clear
"""
import asyncio
import re
import sys
from pathlib import Path

from aioesphomeapi import APIClient, UserServiceArgType


async def main(host, action, *pairs):
    key = re.search(r'^api_key:\s*"(.+)"', Path(__file__).with_name("secrets.yaml").read_text(), re.M)[1]
    cli = APIClient(host, 6053, None, noise_psk=key)
    await cli.connect(login=True)
    _, services = await cli.list_entities_services()
    service = next((s for s in services if s.name == action), None)
    if not service:
        sys.exit(f"no action '{action}', the clock has: {', '.join(s.name for s in services)}")
    given = dict(p.split("=", 1) for p in pairs)
    # Home Assistant fills in an action's defaults; here anything left out is sent empty
    kinds = {UserServiceArgType.INT: int, UserServiceArgType.BOOL: lambda v: v in ("1", "true", "on"), UserServiceArgType.STRING: str}
    empty = {UserServiceArgType.INT: -1 if action == "set_page" else 0, UserServiceArgType.BOOL: False, UserServiceArgType.STRING: ""}
    data = {a.name: kinds[a.type](given[a.name]) if a.name in given else empty[a.type] for a in service.args}
    await cli.execute_service(service, data)
    await asyncio.sleep(0.5)
    await cli.disconnect()


asyncio.run(main(*sys.argv[1:]))
