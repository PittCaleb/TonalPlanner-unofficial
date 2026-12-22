"""`tonalweb` command: runs the web app with uvicorn."""

import argparse

import uvicorn


def main() -> None:
    parser = argparse.ArgumentParser(description="Run TonalPlanner-unofficial.")
    parser.add_argument("--host", default="127.0.0.1", help="Address to listen on (default: 127.0.0.1).")
    parser.add_argument("--port", type=int, default=8000, help="Port to listen on (default: 8000).")
    parser.add_argument("--reload", action="store_true", help="Restart on code changes (development).")
    parser.add_argument("--no-access-log", action="store_true",
                        help="Don't print each request (and its IP address), for when a web server in front logs them.")
    args = parser.parse_args()
    uvicorn.run("tonalweb.app:app", host=args.host, port=args.port, reload=args.reload, proxy_headers=True,
                access_log=not args.no_access_log)


if __name__ == "__main__":
    main()
