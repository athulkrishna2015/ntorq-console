"""Run the cluster with the dbus-fast transport (ntorq/gatt/fastserver.py).

For BlueZ versions that reject the RegisterService-based server in
ntorq/gatt/server.py. Usage:
    python3 tools/simrunner.py                 # Ntorq 125 (default)
    python3 tools/simrunner.py --model tft     # Ntorq 150 TFT
Console on http://127.0.0.1:8765/ (same /api/command surface, including
`music` for cluster MUSIC button frames and, in TFT mode, `call-accept` /
`call-reject` for the cluster's call buttons).
"""
import os
import sys
import argparse
import asyncio
import traceback
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ntorq.cli import build_cluster
from ntorq.sim import Model


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--model", choices=[m.value for m in Model],
                        default=Model.NTORQ_125.value,
                        help="125 (default) or tft (Ntorq 150 TFT)")
    parser.add_argument("--name", default="TVSBT800450",
                        help="advertised Bluetooth name")
    parser.add_argument("--odometer", type=float, default=17746.0)
    parser.add_argument("--fuel", type=float, default=5.0)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-startup-frames", action="store_true")
    return parser.parse_args(argv)


async def main(args):
    from ntorq.gatt.fastserver import FastGattServer
    from ntorq.web.app import ConsoleServer

    cluster = build_cluster(args)
    server = ConsoleServer(cluster, host='127.0.0.1', port=args.port)
    server.start_background()
    print('console:', server.url, flush=True)
    print('model:', cluster.model.value, flush=True)

    gatt = FastGattServer(cluster, on_connect=lambda: None,
                          on_disconnect=lambda: None, name=args.name)
    await gatt.start()
    print('REGISTERED', flush=True)

    try:
        while True:
            # poll() also returns frames the console injected (music, call
            # buttons). Frames are plain until to_wire(), which scrambles them
            # in TFT mode.
            for raw in cluster.poll():
                cluster.record_out(raw)
                if cluster.connected:
                    gatt.notify(cluster.to_wire(raw))
            await asyncio.sleep(0.1)
    except asyncio.CancelledError:
        pass
    finally:
        await gatt.stop()


if __name__ == '__main__':
    try:
        asyncio.run(main(parse_args()))
    except Exception:
        traceback.print_exc()
        sys.exit(1)
