#include <stdio.h>
#ifdef __linux__
#include <sys/epoll.h>
static int mk(void) { return epoll_create1(0); }
#else
#include <poll.h>
static int mk(void) { return 0; }
#endif
#if defined(__QNX__)
#include <sys/neutrino.h>
static void pin(void) { ThreadCtl(_NTO_TCTL_RUNMASK, (void *)1); }
#endif
/* epoll_wait( in a comment must be ignored */
static const char *s = "timerfd_create( in a string must be ignored";
struct ops { int (*eventfd)(int); };
static int call(struct ops *o) { return o->eventfd(0); }
int main(void) { printf("%s %d\n", s, mk()); return 0; }
