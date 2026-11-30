import argparse
import sys

from muter.maintenance import check_cable, self_check


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--self-check", metavar="REPORT_JSON")
    parser.add_argument("--route-watch", nargs=2, metavar=("PID", "STATE"))
    parser.add_argument("--snapshot-audio")
    parser.add_argument("--restore-audio")
    parser.add_argument("--check-cable", metavar="REPORT_LOG")
    parser.add_argument("--login-start", action="store_true")
    parser.add_argument("--auto-meeting", action="store_true")
    args = parser.parse_args()
    if args.check_cable:
        sys.exit(check_cable(args.check_cable))
    if args.snapshot_audio or args.restore_audio:
        from muter.routing import system_snapshot
        system_snapshot(args.snapshot_audio or args.restore_audio, bool(args.restore_audio))
        sys.exit(0)
    if args.route_watch:
        from muter.routing import watch_route
        watch_route(int(args.route_watch[0]), args.route_watch[1])
        sys.exit(0)
    if args.self_check:
        sys.exit(self_check(args.self_check))
    from muter.legacy.app import main
    main(args.login_start, args.auto_meeting)
