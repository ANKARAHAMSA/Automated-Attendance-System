"""Command line: run the app, try the demo, bring in old data, reset a password."""

import argparse
import getpass
import logging
import sys
import threading
import webbrowser
from pathlib import Path

import uvicorn
from sqlalchemy import select

from attendance.config import Config
from attendance.db import Admin
from attendance.security import hash_password


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="attendance", description="Face-recognition attendance")
    commands = parser.add_subparsers(dest="command")
    run = commands.add_parser("run", help="start the app (the default)")
    demo = commands.add_parser("demo", help="start with made-up people, kept apart from real data")
    for command in (parser, run, demo):
        command.add_argument("--host", default="127.0.0.1", help="0.0.0.0 to allow other devices")
        command.add_argument("--port", type=int, default=8000)
        command.add_argument("--ssl-certfile", help="browsers need HTTPS to use a camera remotely")
        command.add_argument("--ssl-keyfile")
        command.add_argument("--no-browser", action="store_true", help="do not open a browser")
    legacy = commands.add_parser("import-legacy", help="bring in face-reco.db from version 1")
    legacy.add_argument("database", type=Path, nargs="?", default=Path("face-reco.db"))
    legacy.add_argument("--datasets", type=Path, default=Path("datasets"))
    reset = commands.add_parser("reset-password", help="set a new password for an administrator")
    reset.add_argument("username", nargs="?")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    if args.command == "import-legacy":
        _import_legacy(args.database, args.datasets)
    elif args.command == "reset-password":
        _reset_password(args.username)
    else:
        _serve(args, demo=args.command == "demo")


def _serve(args, demo: bool) -> None:
    from attendance.app import create_app
    from attendance.services import Services

    if demo:
        from attendance.demo import DEMO_PASSWORD, DEMO_USER, fill

        services = Services(Config(data_dir=Path("demo-data"), telegram_token=""))
        fill(services)
        print(f"\nDemo: sign in as {DEMO_USER} with the password {DEMO_PASSWORD}\n")
    else:
        services = Services(Config())
    scheme = "https" if args.ssl_certfile else "http"
    shown = "localhost" if args.host in ("127.0.0.1", "0.0.0.0") else args.host  # noqa: S104
    url = f"{scheme}://{shown}:{args.port}"
    print(f"Attendance is at {url}  (Ctrl+C to stop)")
    if not args.no_browser:
        threading.Timer(1.5, webbrowser.open, [url]).start()
    uvicorn.run(create_app(services=services), host=args.host, port=args.port,
                ssl_certfile=args.ssl_certfile, ssl_keyfile=args.ssl_keyfile,
                log_level="warning")  # fmt: skip


def _import_legacy(database: Path, datasets: Path) -> None:
    from attendance.legacy import import_legacy
    from attendance.services import Services

    if not database.is_file():
        sys.exit(f"There is no file at {database}.")
    services = Services(Config())
    with services.session() as db:
        result = import_legacy(db, database, datasets)
    print(f"Added {result.people} people and {result.records} days of attendance.")
    if result.skipped:
        print(f"Left out {result.skipped} rows that were duplicates or had no usable date.")
    print("Version 1 kept faces in a format too small to reuse, so enrol each person again.")


def _reset_password(username: str | None) -> None:
    from attendance.services import Services

    services = Services(Config())
    with services.session() as db:
        admins = list(db.scalars(select(Admin)))
        admin = next((a for a in admins if a.username == (username or "").lower()), None)
        if admin is None and username is None and len(admins) == 1:
            admin = admins[0]
        if admin is None:
            names = ", ".join(a.username for a in admins) or "none yet"
            sys.exit(f"No such administrator. Existing: {names}.")
        password = getpass.getpass(f"New password for {admin.username} (8 or more characters): ")
        if len(password) < 8:
            sys.exit("That is too short. Nothing changed.")
        admin.password_hash = hash_password(password)
        db.commit()
    print("Password changed.")
