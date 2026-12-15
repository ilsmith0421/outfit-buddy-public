"""Runs the closet server: python3 -m outfit_buddy --port 8791 --data DIR (from the server/ folder).

It listens on 127.0.0.1 only; Caddy on your computer is what the phone reaches.
"""

import argparse
import os

from . import app

DEFAULT_PORT = 8791
DEFAULT_DATA_DIR = os.path.join("~", ".local", "share", "outfit-buddy")


def main(argv=None):
    parser = argparse.ArgumentParser(prog="outfit_buddy", description="Outfit Buddy closet server")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="port on 127.0.0.1 (default %(default)s)")
    parser.add_argument("--data", default=DEFAULT_DATA_DIR,
                        help="data dir with closet.db and photos/ (default %(default)s)")
    parser.add_argument("--quiet", action="store_true", help="no request log")
    args = parser.parse_args(argv)
    data_dir = os.path.abspath(os.path.expanduser(args.data))
    server = app.make_server(data_dir, args.port, quiet=args.quiet)
    host, port = server.server_address[:2]
    print("outfit-buddy closet server on http://%s:%d, data in %s" % (host, port, data_dir), flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        server.closet.close()


if __name__ == "__main__":
    main()
