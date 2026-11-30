"""Executable entry point for the packaged audio engine and setup checks."""
import argparse

from muter.maintenance import check_cable, self_check


def main():
    parser = argparse.ArgumentParser()
    operation = parser.add_mutually_exclusive_group()
    operation.add_argument("--check-cable", metavar="REPORT")
    operation.add_argument("--self-check", metavar="REPORT")
    operation.add_argument("--snapshot-audio", metavar="STATE")
    operation.add_argument("--restore-audio", metavar="STATE")
    args = parser.parse_args()
    if args.check_cable:
        return check_cable(args.check_cable)
    if args.self_check:
        return self_check(args.self_check)
    if args.snapshot_audio or args.restore_audio:
        from muter.routing import system_snapshot
        system_snapshot(args.snapshot_audio or args.restore_audio, bool(args.restore_audio))
        return 0
    from muter.engine_ipc import serve
    serve()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
