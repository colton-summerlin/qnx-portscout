# qnx-portscout

**Point it at a Linux C/C++ codebase. It tells you exactly what will stop it building on QNX 8.0, which of those are already fenced off behind a platform guard, and the QNX-native replacement for each, with a link to the QNX 8.0 doc page.**

Built for the QNX Global Hackathon 2026, category **Developer Tooling & Host Tools**. Runs on any Linux, macOS or Windows host with Python 3.9+. No dependencies.

```
$ python -m portscout scan examples/sensor-loop
qnx-portscout  target: QNX SDP 8.0   project: examples/sensor-loop
2 source files, 96 lines   QNX readiness: 29/100
BLOCK 13  WARN 0  VERIFY 0  GUARDED 0  INFO 0

BLOCK    epoll_create1  sensor_loop_linux.c:25
         why: epoll is a Linux-only API; QNX 8.0 does not provide <sys/epoll.h>.
         fix: Use poll()/select() for small fd sets, or ionotify() to have the resource manager
              deliver a pulse to your channel when an fd is ready ...
BLOCK    timerfd_create  sensor_loop_linux.c:26
         fix: timer_create() with a SIGEV_PULSE event delivers each expiry as a pulse ...
```

## Why

Porting to QNX usually starts the same way: run `make`, read a wall of compiler errors, and google each Linux-only call one at a time. Most of that wall is the same two dozen Linux-isms (epoll, timerfd, eventfd, signalfd, CPU-affinity calls, prctl, /proc and /sys paths, sendfile, raw syscalls). portscout finds them all in seconds, before you install a toolchain, and hands you the fix list.

## What it does

| Command | Output |
|---|---|
| `portscout scan <dir>` | Terminal report, plus `--md`, `--html`, `--json`. `--fail-on block` gives CI a non-zero exit. |
| `portscout kit <dir>` | A port kit in `<dir>/qnx/`: CMake toolchain files for both QNX 8.0 targets (`aarch64le`, `x86_64`), `PORTING.md`, a `TODO.md` checklist with file:line, and `report.json`. |
| `portscout verify <dir>` | With the QNX SDP environment sourced, links a tiny probe for every flagged symbol against the real QNX 8.0 libraries (the autoconf `AC_CHECK_FUNC` trick), so "maybe missing" becomes "missing" or "present". `--cc gcc` does a host dry run. |

How it decides:

1. **Rules from the QNX 8.0 docs, not guesses.** The shipped index (`portscout/data/qnx80_libc_index.json`, 1,489 functions) was built from the QNX SDP 8.0 C Library Reference on qnx.com. A unit test fails if any rule flags a function that *is* documented in 8.0, or links to a doc page that isn't in 8.0.
2. **It reads code, not text.** Comments and string literals are blanked first, struct-member calls (`ops->eventfd()`) are skipped, and quoted project headers named `linux/...` aren't mistaken for kernel headers.
3. **It knows when you already handled it.** A Linux call inside `#ifdef __linux__`, `HAVE_EPOLL`, `WITH_EPOLL`, `__ANDROID__` and friends is reported as *guarded*, not as a blocker. So is a whole `.c` file that is only `#include`d under a guard (Redis compiles `ae_epoll.c` only `#ifdef HAVE_EPOLL`). Code inside `#ifdef __QNX__` is skipped.
4. **It finds the platform layer.** Projects like htop keep OS code in `linux/`, `freebsd/`, `solaris/`. portscout spots those, and the port becomes "add a `qnx/` sibling, starting from the layer with the fewest QNX blockers".
5. **Three honest levels.** *block* = not in QNX 8.0 and the fix is known. *verify* = a glibc/BSD extension that isn't in the 8.0 C Library Reference, which might live in another library, so run `verify`. *info* = build-file tips (`-lpthread`, `-ldl` and `-lrt` are in libc on QNX; sockets need `-lsocket`).

## Real projects (scanned Dec 7, 2026, shallow clones of upstream `main`)

| Project | Files | Lines | Readiness | Blockers | Already guarded | What portscout found |
|---|---|---|---|---|---|---|
| Eclipse Mosquitto | 605 | 116,819 | 99 | 0 | 19 | epoll mux already behind `WITH_EPOLL`; `getrandom()` to verify; drop `-ldl`/`-lrt`, add `-lsocket` |
| htop | 283 | 49,047 | 98 | 0 | 37 | Linux, Solaris and DragonFly layers found; port = new `qnx/` platform dir |
| Redis (+ bundled jemalloc, Lua) | 856 | 433,760 | 93 | 3 | 66 | jemalloc falls through to `pthread_setaffinity_np()` when `sched_setaffinity` is absent, which is exactly the QNX case; fix is `ThreadCtl(_NTO_TCTL_RUNMASK)` |

Full reports: `docs/demo-reports/`. "Readiness" is a quick heuristic (blockers weigh 5, warnings 2, verify 1, scaled by project size), meant to compare before and after, not to grade a project.

## The worked example: a 10 ms control loop

`examples/sensor-loop/sensor_loop_linux.c` is a typical Linux control loop: epoll + timerfd for the tick, eventfd for stop, `sched_setaffinity` + `prctl` for placement. portscout flags 13 blocker sites across 12 APIs and headers. `sensor_loop_qnx.c` is the same loop written the QNX way: `timer_create()` with `SIGEV_PULSE_INIT` on a private channel, `MsgReceivePulse()`, `ThreadCtl(_NTO_TCTL_RUNMASK)`, `pthread_setname_np()`. portscout reports zero blockers, and every call is in the 8.0 reference. The step-by-step tutorial is `docs/CODELAB.md`.

## QNX version, target, toolchain

- QNX SDP 8.0 (QNX Everywhere, non-commercial licence).
- Tool host: Linux (tested on Ubuntu with Python 3.12). Pure Python, so macOS and Windows hosts work too.
- Targets for generated kits and the example: `x86_64` (QEMU) and `aarch64le` (Raspberry Pi 5), toolchain `qcc -Vgcc_ntox86_64` / `-Vgcc_ntoaarch64le`.
- Build the QNX example: `source ~/qnx800/qnxsdp-env.sh && examples/sensor-loop/build-qnx.sh`.

## Tests

`python -m unittest discover -s tests -v` (7 tests: the Linux loop's blockers, the QNX loop is clean, guards, comments, strings and member calls, every rule's doc link is a real 8.0 page, no rule flags a documented 8.0 function, the kit and CLI exit codes, and the verify probe mechanism).

## Limits

- portscout is a static scanner with curated rules. It doesn't run the preprocessor, so heavily macro-generated calls can slip past. `verify` against the real SDP is the ground truth.
- The *verify* level means "not in the QNX 8.0 C Library Reference", never "definitely missing".
- Socket APIs live in QNX's networking docs, not the C Library Reference, so portscout treats them as present and only reminds you about `-lsocket`.

## How it was made

Colton Summerlin built this with an AI coding assistant (Grok Bot), which helped write the code, tests and docs. The rule set was checked against the QNX 8.0 documentation pages it links to.

MIT licence.
