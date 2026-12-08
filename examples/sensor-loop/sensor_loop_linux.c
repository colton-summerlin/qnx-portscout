/* sensor_loop_linux.c: a 10 ms control loop the "Linux way".
 * epoll + timerfd for the tick, eventfd for "stop", sched_setaffinity + prctl for placement.
 * Builds and runs on Linux. Run portscout on this folder to see why it will not build on QNX 8.0. */
#define _GNU_SOURCE
#include <sched.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include <sys/epoll.h>
#include <sys/eventfd.h>
#include <sys/prctl.h>
#include <sys/timerfd.h>

static double now_us(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec * 1e6 + t.tv_nsec / 1e3; }

int main(int argc, char **argv) {
    int ticks = argc > 1 ? atoi(argv[1]) : 200;
    cpu_set_t set; CPU_ZERO(&set); CPU_SET(0, &set);
    sched_setaffinity(0, sizeof set, &set);              /* pin to CPU 0 */
    prctl(PR_SET_NAME, "sensor-loop");                   /* name the thread */

    int ep = epoll_create1(0);
    int tfd = timerfd_create(CLOCK_MONOTONIC, 0);
    int stop = eventfd(0, 0);
    struct itimerspec its = { {0, 10 * 1000 * 1000}, {0, 10 * 1000 * 1000} };
    timerfd_settime(tfd, 0, &its, NULL);
    struct epoll_event e1 = { .events = EPOLLIN, .data.fd = tfd }, e2 = { .events = EPOLLIN, .data.fd = stop };
    epoll_ctl(ep, EPOLL_CTL_ADD, tfd, &e1);
    epoll_ctl(ep, EPOLL_CTL_ADD, stop, &e2);

    double last = now_us(), worst = 0, sum = 0; int n = 0;
    while (n < ticks) {
        struct epoll_event ev;
        if (epoll_wait(ep, &ev, 1, -1) != 1) continue;
        if (ev.data.fd == stop) break;
        uint64_t exp; if (read(tfd, &exp, sizeof exp) != sizeof exp) continue;
        double t = now_us(), jitter = t - last - 10000.0; last = t;
        if (n > 0) { double a = jitter < 0 ? -jitter : jitter; if (a > worst) worst = a; sum += a; }
        n++;
    }
    printf("linux: %d ticks of 10 ms, mean |jitter| %.1f us, worst %.1f us\n", n, sum / (n - 1), worst);
    return 0;
}
