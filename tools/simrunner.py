"""Run the cluster with the dbus-fast transport (ntorq/gatt/fastserver.py).

For BlueZ versions that reject the RegisterService-based server in
ntorq/gatt/server.py. Usage:
    python3 tools/simrunner.py
Console on http://127.0.0.1:8765/ (same /api/command surface, plus
`music` for injecting cluster MUSIC button frames toward the phone).
"""
import argparse
import asyncio
import os
import sys
import traceback
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ntorq.cli import build_cluster
from ntorq.gatt.fastserver import FastGattServer
from ntorq.sim import TICK_INTERVAL
from ntorq.web.app import ConsoleServer


async def main():
    args = argparse.Namespace(name='TVSBT800450', odometer=17746.0, fuel=5.0, no_startup_frames=False)
    cluster = build_cluster(args)
    server = ConsoleServer(cluster, host='127.0.0.1', port=8765)
    server.start_background()
    print('console:', server.url, flush=True)

    gatt = FastGattServer(
        cluster,
        on_connect=lambda: None,
        on_disconnect=lambda: None,
        name=cluster.state.name,
    )
    await gatt.start()
    print('REGISTERED', flush=True)

    try:
        while True:
            with server.app.lock:
                produced = cluster.poll()
                for raw in produced:
                    cluster.record_out(raw)
                injected = getattr(cluster, "injected_frames", None)
                pending = list(injected) if injected else []
                if injected:
                    injected.clear()
                for raw in pending:
                    cluster.record_out(raw)
                connected = cluster.connected
            if connected:
                for raw in produced:
                    gatt.notify(raw)
                for raw in pending:
                    gatt.notify(raw)
            await asyncio.sleep(TICK_INTERVAL)
    except asyncio.CancelledError:
        pass
    finally:
        await gatt.stop()
        server.stop()


if __name__ == '__main__':
    try:
        asyncio.run(main())
    except Exception:
        traceback.print_exc()
        sys.exit(1)
