import argparse, json, sys
from pathlib import Path
from . import scan as S

def main(argv=None):
    ap = argparse.ArgumentParser(prog="portscout", description="Find what stops Linux C/C++ code building on QNX 8.0, and how to fix it.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("scan"); a.add_argument("path"); a.add_argument("--json"); a.add_argument("--md"); a.add_argument("--html")
    a.add_argument("--no-color", action="store_true"); a.add_argument("--limit", type=int, default=40)
    a.add_argument("--fail-on", choices=["block", "warn", "never"], default="never", help="exit 1 for CI gating")
    k = sub.add_parser("kit"); k.add_argument("path"); k.add_argument("--out", default="qnx")
    v = sub.add_parser("verify"); v.add_argument("path"); v.add_argument("--cc", help="compiler command for a dry run, e.g. 'gcc'")
    args = ap.parse_args(argv)
    rep = S.scan(args.path)
    if args.cmd == "scan":
        print(S.term(rep, color=not args.no_color and sys.stdout.isatty() or False, limit=args.limit))
        if args.json: Path(args.json).write_text(json.dumps(rep, indent=1))
        if args.md: Path(args.md).write_text(S.markdown(rep))
        if args.html: Path(args.html).write_text(S.html(rep))
        if args.fail_on == "block" and rep["counts"]["block"]: return 1
        if args.fail_on == "warn" and (rep["counts"]["block"] or rep["counts"]["warn"]): return 1
    elif args.cmd == "kit":
        out = S.emit_kit(rep, Path(args.path) / args.out if not Path(args.out).is_absolute() else args.out)
        print(f"wrote {out}/qnx-aarch64le.cmake, qnx-x86_64.cmake, PORTING.md, TODO.md, report.json")
    elif args.cmd == "verify":
        res = S.verify(rep, cc=args.cc.split() if args.cc else None)
        tag = "QNX target" if not args.cc else f"DRY RUN with {args.cc} (host, not QNX)"
        print(f"link probes ({tag}):")
        for n, ok in res.items(): print(f"  {'links ' if ok else 'MISSING'} {n}")
    return 0

if __name__ == "__main__":
    sys.exit(main())
