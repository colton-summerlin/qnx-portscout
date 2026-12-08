# Codelab: port a Linux 10 ms control loop to QNX 8.0 pulses in 30 minutes

**You'll learn:** how to replace epoll, timerfd and eventfd with the QNX-native event loop (a private channel, a pulse-delivering timer and `MsgReceivePulse()`), and how to pin and name the thread the QNX way. **You need:** the free QNX Everywhere SDP 8.0, a QNX 8.0 target (QEMU x86_64 or a Raspberry Pi 5), and Python 3 for qnx-portscout.

Files: `examples/sensor-loop/sensor_loop_linux.c` (start) and `sensor_loop_qnx.c` (finish).

## Step 1: Find what breaks (2 min)

```
python -m portscout scan examples/sensor-loop
```

You get 13 blocker sites. They fall into four groups:

| Linux | Why it breaks on QNX 8.0 | QNX 8.0 replacement |
|---|---|---|
| `epoll_create1/ctl/wait` | Linux-only | a channel: `ChannelCreate()` + `MsgReceivePulse()` |
| `timerfd_create/settime` | Linux-only | `timer_create()` with a `SIGEV_PULSE` sigevent |
| `eventfd` (stop signal) | Linux-only | `MsgSendPulse()` with your own pulse code |
| `sched_setaffinity`, `prctl(PR_SET_NAME)` | not in the QNX C library | `ThreadCtl(_NTO_TCTL_RUNMASK)`, `pthread_setname_np()` |

The mental shift: on Linux, everything becomes a file descriptor and you wait on fds. On QNX, everything can become a **message or pulse** on a channel, and you wait on the channel. Pulses are tiny (a code and a value), never block the sender, and arrive in priority order.

## Step 2: Make a private channel (5 min)

```c
#include <sys/neutrino.h>
int chid = ChannelCreate(_NTO_CHF_PRIVATE);                 /* only we can attach */
int coid = ConnectAttach(0, 0, chid, _NTO_SIDE_CHANNEL, 0); /* our own connection to it */
```

`_NTO_CHF_PRIVATE` stops other processes from attaching. `_NTO_SIDE_CHANNEL` keeps the connection ID out of the file-descriptor space.

## Step 3: Turn the timer into pulses (8 min)

```c
#include <sys/siginfo.h>
#define PULSE_TICK (_PULSE_CODE_MINAVAIL + 0)
struct sigevent ev;
SIGEV_PULSE_INIT(&ev, coid, SIGEV_PULSE_PRIO_INHERIT, PULSE_TICK, 0);
timer_t timer;
timer_create(CLOCK_MONOTONIC, &ev, &timer);
struct itimerspec its = { {0, 10000000}, {0, 10000000} };   /* 10 ms period */
timer_settime(timer, 0, &its, NULL);
```

There's no fd to `read()` and no expiry counter to drain. Each expiry is one pulse with code `PULSE_TICK`. `SIGEV_PULSE_PRIO_INHERIT` makes the receiving thread run at the process's initial priority. Pick an explicit priority when the loop must preempt other work.

## Step 4: Replace epoll_wait with MsgReceivePulse (5 min)

```c
for (;;) {
    struct _pulse p;
    if (MsgReceivePulse(chid, &p, sizeof p, NULL) == -1) { if (errno == EINTR) continue; break; }
    if (p.code == PULSE_STOP) break;
    if (p.code == PULSE_TICK) control_step();
}
```

## Step 5: Replace eventfd "stop" with a pulse (2 min)

From any thread in the process: `MsgSendPulse(coid, -1, PULSE_STOP, 0);`. That's one call, with no fd, no 8-byte write and no read to drain.

## Step 6: Pin and name the thread (3 min)

```c
uint64_t runmask = 0x01;                       /* CPU 0 */
ThreadCtl(_NTO_TCTL_RUNMASK, (void *)runmask);
pthread_setname_np(pthread_self(), "sensor-loop");
```

## Step 7: Re-scan and build (5 min)

```
python -m portscout scan examples/sensor-loop     # sensor_loop_qnx.c contributes zero findings
source ~/qnx800/qnxsdp-env.sh
examples/sensor-loop/build-qnx.sh                 # builds x86_64 and aarch64le binaries
```

Copy the binary to your target and run `./sensor_loop_qnx.x86_64 500`. It prints the mean and worst tick jitter. Compare it with the Linux build on the same hardware (the Linux version prints the same line). We don't quote QNX numbers here. Measure on your own target.

## Going further

- Waiting on sockets or devices too? Use `ionotify()` so the resource manager delivers a pulse to the same channel when an fd becomes ready, and the whole loop stays on one `MsgReceivePulse()`.
- Gate regressions: `python -m portscout scan . --fail-on block` in CI fails a pull request that adds a new unguarded Linux-only call.

QNX 8.0 reference pages used: ChannelCreate, ConnectAttach, timer_create, timer_settime, sigevent (SIGEV_PULSE_INIT), MsgReceivePulse, MsgSendPulse, ThreadCtl, pthread_setname_np. All are at https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.lib_ref/topic/.
