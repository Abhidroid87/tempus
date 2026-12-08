#!/usr/bin/env python3
"""Tiny TCP relay: lets the Tempus containers read ActivityWatch, which only listens on 127.0.0.1.

Started by `tempus up` and stopped by `tempus down` (no service, nothing at boot). Binds only to
the tempus0 bridge gateway, refuses any peer outside the Tempus Docker subnet, and forwards
bytes to 127.0.0.1:5600 unchanged. Idle cost: one sleeping asyncio loop (a few MB of RAM).

usage: aw-bridge.py LISTEN_IP SUBNET   e.g. aw-bridge.py 172.30.0.1 172.30.0.0/24
"""
import asyncio
import ipaddress
import sys

LISTEN_IP, SUBNET = sys.argv[1], ipaddress.ip_network(sys.argv[2])
PORT, TARGET = 5600, ("127.0.0.1", 5600)


async def pipe(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        while chunk := await reader.read(65536):
            writer.write(chunk)
            await writer.drain()
    except (ConnectionError, asyncio.CancelledError):
        pass
    finally:
        writer.close()


async def handle(client_r: asyncio.StreamReader, client_w: asyncio.StreamWriter) -> None:
    peer = client_w.get_extra_info("peername")[0]
    if ipaddress.ip_address(peer) not in SUBNET:
        client_w.close()
        return
    try:
        aw_r, aw_w = await asyncio.wait_for(asyncio.open_connection(*TARGET), timeout=5)
    except (OSError, asyncio.TimeoutError):
        client_w.close()
        return
    await asyncio.gather(pipe(client_r, aw_w), pipe(aw_r, client_w))


async def main() -> None:
    server = await asyncio.start_server(handle, LISTEN_IP, PORT)
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    asyncio.run(main())
