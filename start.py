"""One-command start: python start.py [--demo] [--port N] [--no-browser]."""
import argparse
import os
import shutil
import tempfile
import webbrowser

from fbwms import db, demo, web


def main(argv=None):
    p = argparse.ArgumentParser(description="Start the food bank stock page.")
    p.add_argument("--demo", action="store_true", help="load synthetic data into a temp file")
    p.add_argument("--port", type=int, default=8080)
    p.add_argument("--db", default="fbwms.db", help="data file (default fbwms.db)")
    p.add_argument("--no-browser", action="store_true", help="do not open the browser")
    args = p.parse_args(argv)

    tmp = None
    today = None
    if args.demo:
        tmp = tempfile.mkdtemp(prefix="fbwms-demo-")
        path = os.path.join(tmp, "demo.db")
        demo.run(path)
        today = demo.TODAY
    else:
        path = args.db
        db.connect(path).close()  # create the file if missing; load no data

    server = web.make_server(path, args.port, today)
    url = f"http://{web.HOST}:{server.server_address[1]}"
    print(f"Open {url} (press Ctrl+C to stop)", flush=True)
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
