/* sensor_loop_qnx.c: the same 10 ms control loop, the QNX 8.0 way.
 * timer_create() delivers each tick as a pulse on a private channel; MsgReceivePulse() waits for it.
 * "Stop" is just another pulse (MsgSendPulse). Placement uses ThreadCtl(_NTO_TCTL_RUNMASK) and
 * pthread_setname_np(). Every API below is in the QNX SDP 8.0 C Library Reference.
 * Build: source ~/qnx800/qnxsdp-env.sh && qcc -Vgcc_ntox86_64 -o sensor_loop_qnx sensor_loop_qnx.c */
#include <errno.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#include <sys/neutrino.h>
#include <sys/siginfo.h>

#define PULSE_TICK (_PULSE_CODE_MINAVAIL + 0)
#define PULSE_STOP (_PULSE_CODE_MINAVAIL + 1)

static double now_us(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec * 1e6 + t.tv_nsec / 1e3; }

int main(int argc, char **argv) {
    int ticks = argc > 1 ? atoi(argv[1]) : 200;
    uint64_t runmask = 0x01;
    ThreadCtl(_NTO_TCTL_RUNMASK, (void *)runmask);       /* pin to CPU 0 */
    pthread_setname_np(pthread_self(), "sensor-loop");   /* name the thread */

    int chid = ChannelCreate(_NTO_CHF_PRIVATE);          /* our private event loop */
    int coid = ConnectAttach(0, 0, chid, _NTO_SIDE_CHANNEL, 0);
    if (chid == -1 || coid == -1) { perror("channel"); return 1; }

    struct sigevent ev;
    SIGEV_PULSE_INIT(&ev, coid, SIGEV_PULSE_PRIO_INHERIT, PULSE_TICK, 0);
    timer_t timer;
    if (timer_create(CLOCK_MONOTONIC, &ev, &timer) == -1) { perror("timer_create"); return 1; }
    struct itimerspec its = { {0, 10 * 1000 * 1000}, {0, 10 * 1000 * 1000} };
    timer_settime(timer, 0, &its, NULL);

    double last = now_us(), worst = 0, sum = 0; int n = 0;
    while (n < ticks) {
        struct _pulse p;
        if (MsgReceivePulse(chid, &p, sizeof p, NULL) == -1) { if (errno == EINTR) continue; perror("MsgReceivePulse"); return 1; }
        if (p.code == PULSE_STOP) break;                 /* another thread: MsgSendPulse(coid, -1, PULSE_STOP, 0) */
        if (p.code != PULSE_TICK) continue;
        double t = now_us(), jitter = t - last - 10000.0; last = t;
        if (n > 0) { double a = jitter < 0 ? -jitter : jitter; if (a > worst) worst = a; sum += a; }
        n++;
    }
    printf("qnx: %d ticks of 10 ms, mean |jitter| %.1f us, worst %.1f us\n", n, sum / (n - 1), worst);
    timer_delete(timer); ConnectDetach(coid); ChannelDestroy(chid);
    return 0;
}
