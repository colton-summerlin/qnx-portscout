"""qnx-portscout: find the Linux-isms that stop C/C++ code from building on QNX 8.0."""
import json, os, re, shutil, subprocess, sys, tempfile
from pathlib import Path
from . import rules as R

HERE = Path(__file__).resolve().parent
INDEX = json.loads((HERE / "data" / "qnx80_libc_index.json").read_text())
SRC_EXT = {".c", ".h", ".cc", ".cpp", ".cxx", ".hpp", ".hh", ".hxx", ".inl"}
BUILD_FILES = {"makefile", "gnumakefile", "cmakelists.txt", "configure.ac", "meson.build"}
BUILD_EXT = {".mk", ".cmake", ".am", ".in"}
SKIP_DIRS = {".git", "node_modules", "build", "out", "third_party_build"}
GUARD_RE = re.compile(r"__linux__|__linux\b|\bLINUX\b|__GLIBC__|_GNU_SOURCE|HAVE_[A-Z0-9_]+|USE_[A-Z0-9_]+|WITH_[A-Z0-9_]+|ENABLE_[A-Z0-9_]+|__APPLE__|_WIN32|__FreeBSD__|__ANDROID__|__sun|__NetBSD__|__OpenBSD__|__DragonFly__|__CYGWIN__|__HAIKU__|_AIX|__hpux|__EMSCRIPTEN__")
QNX_RE = re.compile(r"__QNX__|__QNXNTO__|__nto__")
IDENT_CALL = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*\(")
INCLUDE_RE = re.compile(r'^\s*#\s*include\s*([<"])([^>"]+)[>"]')
ALIASES = {"getline": "getdelim"}
PLATFORM_DIRS = {"linux", "darwin", "macos", "freebsd", "openbsd", "netbsd", "dragonflybsd", "solaris", "windows", "win32", "android", "aix", "hpux", "haiku", "cygwin"}
UAPI = set()  # project-local linux/*.h are skipped; angle-bracket <linux/...> is always the kernel UAPI
SEV_W = {"block": 5, "warn": 2, "info": 0, "verify": 1}

def doc_for(name):
    p = INDEX.get(name)
    return R.DOC + p if p else None

def strip_code(text):
    """Blank out comments and string/char literals (keep newlines and length)."""
    out, i, n = [], 0, len(text)
    while i < n:
        c = text[i]
        if text.startswith("//", i):
            j = text.find("\n", i); j = n if j < 0 else j
            out.append(" " * (j - i)); i = j
        elif text.startswith("/*", i):
            j = text.find("*/", i + 2); j = n if j < 0 else j + 2
            out.append(re.sub(r"[^\n]", " ", text[i:j])); i = j
        elif c in "\"'":
            j = i + 1
            while j < n and text[j] != c and text[j] != "\n":
                j += 2 if text[j] == "\\" else 1
            j = min(j + 1, n)
            out.append(c + " " * max(0, j - i - 2) + (c if j - i >= 2 else "")); i = j
        else:
            out.append(c); i += 1
    return "".join(out)

class Guards:
    """Track #if nesting so we know when a Linux-ism already sits behind a platform guard."""
    def __init__(self): self.stack = []  # list of [cond_text, in_else]
    def feed(self, line):
        s = line.strip()
        m = re.match(r"#\s*(if|ifdef|ifndef|elif|else|endif)\b(.*)", s)
        if not m: return
        kw, rest = m.group(1), m.group(2)
        if kw in ("if", "ifdef", "ifndef"):
            neg = kw == "ifndef" or rest.strip().startswith("!")
            self.stack.append([rest, neg])
        elif kw == "elif" and self.stack: self.stack[-1] = [rest, rest.strip().startswith("!")]
        elif kw == "else" and self.stack: self.stack[-1][1] = not self.stack[-1][1]
        elif kw == "endif" and self.stack: self.stack.pop()
    def state(self):
        """'qnx' if inside a QNX-specific branch, 'guarded' if inside a positive platform/feature guard."""
        for cond, neg in reversed(self.stack):
            if QNX_RE.search(cond) and not neg: return "qnx"
            if GUARD_RE.search(cond) and not neg: return "guarded"
        return None

def finding(kind, name, sev, why, fix, docs, path, line, snippet, guard):
    eff = sev
    if guard == "qnx": return None
    if guard == "guarded" and sev in ("block", "warn"): eff = "guarded"
    return dict(kind=kind, name=name, severity=eff, raw_severity=sev, why=why, fix=fix, docs=docs,
                file=str(path), line=line, snippet=snippet.strip()[:160], guard=guard)

def scan_source(path, rel):
    text = path.read_text(errors="ignore")
    code = strip_code(text)
    raw_lines, code_lines = text.split("\n"), code.split("\n")
    g, out, used_qnx, c_includes = Guards(), [], set(), []
    for ln, (raw, cl) in enumerate(zip(raw_lines, code_lines), 1):
        if cl.lstrip().startswith("#"):
            g.feed(cl)
            m = INCLUDE_RE.match(raw)
            if m:
                q, h = m.group(1), m.group(2)
                if q == '"' and h.endswith((".c", ".cc", ".cpp")):
                    c_includes.append((h, g.state()))
                if q == '"' and ((path.parent / h).exists() or h.startswith("linux/") and not (h.startswith("linux/") and h[6:] in UAPI)):
                    continue
                rule = R.HEADERS.get(h) or next((v for k, v in R.HEADER_PREFIX.items() if h.startswith(k)), None)
                if rule:
                    f = finding("header", h, rule[0], rule[1], rule[2], [], rel, ln, raw, g.state())
                    if f: out.append(f)
            continue
        st = g.state()
        for m in IDENT_CALL.finditer(cl):
            name = m.group(1)
            pre = cl[:m.start()].rstrip()
            if pre.endswith(("->", ".")) or re.search(r"\b(struct|define)\s*$", pre): continue
            if name in R.SYMBOLS:
                r = R.SYMBOLS[name]
                f = finding("symbol", name, r["severity"], r["why"], r["fix"], r["docs"], rel, ln, raw, st)
            elif name in R.SOCKET_EXTRA:
                s, why, fix = R.SOCKET_EXTRA[name]
                f = finding("symbol", name, s, why, fix, [], rel, ln, raw, st)
            elif name in R.SOCKET_FUNCS:
                used_qnx.add("__socket__"); continue
            elif name in R.VERIFY_CANDIDATES and name not in INDEX and ALIASES.get(name) not in INDEX:
                f = finding("symbol", name, "verify", "Not in the QNX 8.0 C Library Reference index; it may be missing or live in another library.",
                            "Run `portscout verify` against your SDP, or provide a fallback.", [], rel, ln, raw, st)
            else:
                if name in INDEX: used_qnx.add(name)
                continue
            if f: out.append(f)
        for p, (s, why, fix) in R.PATHS.items():
            if p in raw and ('"' + p) in raw:
                f = finding("path", p, s, why, fix, [], rel, ln, raw, st)
                if f: out.append(f)
    return out, used_qnx, c_includes

def scan_build(path, rel):
    out = []
    for ln, raw in enumerate(path.read_text(errors="ignore").split("\n"), 1):
        for flag, (s, why, fix) in R.LINK.items():
            if re.search(re.escape(flag) + r"\b", raw):
                out.append(finding("build", flag, s, why, fix, [], rel, ln, raw, None))
    return out

def scan(root):
    root = Path(root)
    findings, used, nfiles, nlines, socket, guarded_files = [], set(), 0, 0, False, {}
    for dp, dns, fns in os.walk(root):
        dns[:] = sorted(x for x in dns if x not in SKIP_DIRS)
        for fn in sorted(fns):
            p = Path(dp) / fn; rel = p.relative_to(root)
            low = fn.lower()
            if p.suffix.lower() in SRC_EXT:
                nfiles += 1; nlines += p.read_text(errors="ignore").count("\n")
                f, u, ci = scan_source(p, rel); findings += f
                for h, st in ci:
                    if st: guarded_files[(Path(rel).parent / h).as_posix()] = st
                if "__socket__" in u: socket = True; u.discard("__socket__")
                used |= u
            elif low in BUILD_FILES or p.suffix.lower() in BUILD_EXT:
                findings += scan_build(p, rel)
    # files that are only compiled when #included under a platform guard (e.g. redis ae.c -> ae_epoll.c)
    # and files in a Linux platform-layer directory (e.g. htop linux/) are already isolated
    for f in findings:
        fp = Path(f["file"]).as_posix()
        if f["severity"] in ("block", "warn"):
            if fp in guarded_files:
                f["severity"], f["guard"] = "guarded", "included-under-guard"
            elif any(x.lower() in PLATFORM_DIRS for x in Path(fp).parts[:-1]):
                f["severity"], f["guard"] = "guarded", "platform-dir"
    # platform layers: which existing OS directory is the best template for a new qnx/ sibling?
    pd = {}
    for f in findings:
        if f.get("guard") == "platform-dir":
            parts = Path(f["file"]).parts
            i = next(k for k, x in enumerate(parts[:-1]) if x.lower() in PLATFORM_DIRS)
            key = "/".join(parts[:i + 1])
            pd.setdefault(key, 0)
            if f["raw_severity"] == "block": pd[key] += 1
    platform_dirs = dict(sorted(pd.items(), key=lambda kv: kv[1]))
    if socket:
        findings.append(dict(kind="build", name="-lsocket", severity="info", raw_severity="info",
            why="This code uses the BSD socket API; on QNX 8.0 it lives in libsocket (io-sock).",
            fix="Add -lsocket to the QNX link line (the generated toolchain file does this).", docs=[],
            file="(project)", line=0, snippet="", guard=None))
    counts = {k: sum(1 for f in findings if f["severity"] == k) for k in ("block", "warn", "verify", "guarded", "info")}
    penalty = sum(SEV_W.get(f["severity"], 0) for f in findings)
    score = max(0, round(100 * (1 - penalty / (penalty + 25 + nfiles * 0.5))))
    if penalty and score == 100: score = 99
    return dict(tool="qnx-portscout", target="QNX SDP 8.0", root=str(root), files=nfiles, lines=nlines,
                counts=counts, readiness=score, platform_dirs=platform_dirs, qnx_apis_used=sorted(used), uses_sockets=socket, findings=findings)

# ---------- reports ----------
C = dict(block="\033[1;31m", warn="\033[1;33m", verify="\033[1;36m", guarded="\033[0;32m", info="\033[0;37m", end="\033[0m", b="\033[1m")

def term(rep, color=True, limit=40):
    c = C if color else {k: "" for k in C}
    L = [f"{c['b']}qnx-portscout{c['end']}  target: QNX SDP 8.0   project: {rep['root']}",
         f"{rep['files']} source files, {rep['lines']:,} lines   QNX readiness: {c['b']}{rep['readiness']}/100{c['end']}",
         "  ".join(f"{c[k]}{k.upper()} {v}{c['end']}" for k, v in rep["counts"].items()), ""]
    if rep.get("platform_dirs"):
        best = next(iter(rep["platform_dirs"]))
        L.insert(3, f"platform layers found: {', '.join(rep['platform_dirs'])}. Port = add a qnx/ sibling; best template: {best} ({rep['platform_dirs'][best]} QNX blockers)")
    order = {"block": 0, "warn": 1, "verify": 2, "info": 3, "guarded": 4}
    seen = {}
    for f in sorted(rep["findings"], key=lambda f: (order[f["severity"]], f["name"], f["file"], f["line"])):
        key = (f["severity"], f["name"]); seen.setdefault(key, []).append(f)
    for (sev, name), fs in list(seen.items())[:limit]:
        f = fs[0]
        where = ", ".join(f"{x['file']}:{x['line']}" for x in fs[:2]) + (f" (+{len(fs)-2} more)" if len(fs) > 2 else "")
        L.append(f"{c[sev]}{sev.upper():8}{c['end']} {c['b']}{name}{c['end']}  {where}")
        if sev != "guarded":
            L.append(f"         why: {f['why']}")
            L.append(f"         fix: {f['fix']}")
    return "\n".join(L)

def markdown(rep):
    L = [f"# QNX 8.0 port report: `{Path(rep['root']).name}`", "",
         f"Generated by qnx-portscout. {rep['files']} source files, {rep['lines']:,} lines. **QNX readiness {rep['readiness']}/100.**", "",
         "| Blockers | Warnings | Verify | Already guarded | Info |", "|---|---|---|---|---|",
         "| " + " | ".join(str(rep["counts"][k]) for k in ("block", "warn", "verify", "guarded", "info")) + " |", "",
         "## Fix list (unguarded first)", ""]
    if rep.get("platform_dirs"):
        best = next(iter(rep["platform_dirs"]))
        L[-2:-2] = ["## Platform layers", "", "This project keeps OS code in separate directories. The QNX port is a new `qnx/` sibling. Blockers per existing layer (fewest = best template):", ""] + [f"- `{k}`: {v}" for k, v in rep["platform_dirs"].items()] + ["", f"Start from `{best}`.", ""]
    groups = {}
    for f in rep["findings"]:
        groups.setdefault((f["severity"], f["name"]), []).append(f)
    order = {"block": 0, "warn": 1, "verify": 2, "info": 3, "guarded": 4}
    for (sev, name), fs in sorted(groups.items(), key=lambda kv: (order[kv[0][0]], kv[0][1])):
        f = fs[0]
        L.append(f"### `{name}` ({sev}, {len(fs)} site{'s' if len(fs) > 1 else ''})")
        L.append(f"- Why: {f['why']}")
        L.append(f"- Fix: {f['fix']}")
        for u in f["docs"]: L.append(f"- QNX 8.0 docs: {u}")
        for x in fs[:5]: L.append(f"- `{x['file']}:{x['line']}`: `{x['snippet']}`")
        L.append("")
    L.append(f"QNX 8.0 C library APIs already used by this code (documented in the 8.0 reference): {len(rep['qnx_apis_used'])}.")
    return "\n".join(L)

TOOLCHAIN = """# Generated by qnx-portscout for QNX SDP 8.0 ({arch}).
# Usage: source ~/qnx800/qnxsdp-env.sh && cmake -B build-qnx-{arch} -DCMAKE_TOOLCHAIN_FILE=qnx/qnx-{arch}.cmake
set(CMAKE_SYSTEM_NAME QNX)
set(CMAKE_SYSTEM_PROCESSOR {proc})
set(CMAKE_C_COMPILER qcc)
set(CMAKE_C_COMPILER_TARGET gcc_nto{arch})
set(CMAKE_CXX_COMPILER q++)
set(CMAKE_CXX_COMPILER_TARGET gcc_nto{arch})
set(CMAKE_SYSROOT $ENV{{QNX_TARGET}})
set(CMAKE_FIND_ROOT_PATH_MODE_PROGRAM NEVER)
set(CMAKE_FIND_ROOT_PATH_MODE_LIBRARY ONLY)
set(CMAKE_FIND_ROOT_PATH_MODE_INCLUDE ONLY)
{socket}"""

def emit_kit(rep, out):
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    sock = "set(CMAKE_EXE_LINKER_FLAGS_INIT \"-lsocket\")\n" if rep["uses_sockets"] else ""
    for arch, proc in (("aarch64le", "aarch64"), ("x86_64", "x86_64")):
        (out / f"qnx-{arch}.cmake").write_text(TOOLCHAIN.format(arch=arch, proc=proc, socket=sock))
    (out / "PORTING.md").write_text(markdown(rep))
    (out / "report.json").write_text(json.dumps(rep, indent=1))
    todo = ["# QNX 8.0 porting checklist (tick as you go)", ""]
    for f in rep["findings"]:
        if f["severity"] in ("block", "warn", "verify"):
            todo.append(f"- [ ] `{f['file']}:{f['line']}` {f['name']}: {f['fix']}")
    (out / "TODO.md").write_text("\n".join(todo) + "\n")
    return out

def verify(rep, cc=None, extra=None):
    """Autoconf-style link probes: does each flagged symbol actually link against the target libc?"""
    if cc is None:
        cc = ["qcc", "-Vgcc_ntoaarch64le"] if os.environ.get("QNX_HOST") else None
    if not cc: raise SystemExit("verify needs the QNX SDP environment (source qnxsdp-env.sh) or --cc")
    names = sorted({f["name"] for f in rep["findings"] if f["kind"] == "symbol"})
    res, tmp = {}, Path(tempfile.mkdtemp(prefix="portscout-"))
    try:
        for n in names:
            src = tmp / f"p_{n}.c"
            src.write_text(f"char {n}(void);\nint main(void){{ return (int)(long)&{n}; }}\n")
            cmd = list(cc) + [str(src), "-o", str(tmp / f"p_{n}")] + (extra or []) + (["-lsocket"] if rep["uses_sockets"] and os.environ.get("QNX_HOST") else [])
            r = subprocess.run(cmd, capture_output=True, text=True)
            res[n] = r.returncode == 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return res

def html(rep):
    import html as H
    rows = []
    for f in sorted(rep["findings"], key=lambda f: ({"block":0,"warn":1,"verify":2,"info":3,"guarded":4}[f["severity"]], f["name"])):
        rows.append(f"<tr class='{f['severity']}'><td>{f['severity']}</td><td><code>{H.escape(f['name'])}</code></td>"
                    f"<td><code>{H.escape(f['file'])}:{f['line']}</code></td><td>{H.escape(f['fix'])}</td></tr>")
    return f"""<!doctype html><meta charset=utf-8><title>QNX 8.0 port report</title>
<style>body{{font:15px system-ui;background:#0b0f14;color:#e6edf3;margin:2rem}}td,th{{padding:.35rem .6rem;border-bottom:1px solid #222}}
.block td:first-child{{color:#ff6b6b}}.warn td:first-child{{color:#ffd166}}.verify td:first-child{{color:#4cc9f0}}.guarded td:first-child{{color:#06d6a0}}
code{{color:#9ecbff}}</style><h1>QNX 8.0 readiness {rep['readiness']}/100: {H.escape(Path(rep['root']).name)}</h1>
<p>{rep['files']} files, {rep['lines']:,} lines. {rep['counts']}</p><table><tr><th>severity</th><th>API</th><th>where</th><th>fix</th></tr>{''.join(rows)}</table>"""
