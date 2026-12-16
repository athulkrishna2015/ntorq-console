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
from ntorq.web.app import ConsoleServer


async def main():
    args = argparse.Namespace(name='TVSBT800450', odometer=17746.0, fuel=5.0, no_startup_frames=False)
    cluster = build_cluster(args)
    server = ConsoleServer(cluster, host='127.0.0.1', port=8765)
    server.start_background()
    print('console:', server.url, flush=True)

    gatt = FastGattServer(cluster, on_connect=lambda: None, on_disconnect=lambda: None)
    await gatt.start()
    print('REGISTERED', flush=True)

    try:
        while True:
            for raw in cluster.poll():
                cluster.record_out(raw)
                if cluster.connected:
                    gatt.notify(raw)
            injected = getattr(cluster, "injected_frames", None)
            if injected:
                pending = list(injected)
                injected.clear()
                for raw in pending:
                    cluster.record_out(raw)
                    if cluster.connected:
                        gatt.notify(raw)
            await asyncio.sleep(0.1)
    except asyncio.CancelledError:
        pass
    finally:
        await gatt.stop()


if __name__ == '__main__':
    try:
        asyncio.run(main())
    except Exception:
        traceback.print_exc()
        sys.exit(1)
