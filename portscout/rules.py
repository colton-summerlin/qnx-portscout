"""Curated Linux -> QNX 8.0 porting rules.

Every replacement API named here was checked against the QNX SDP 8.0 C Library
Reference index (portscout/data/qnx80_libc_index.json, built from qnx.com/developers/docs/8.0
on 2026-12-07). Severity: 'block' = will not compile/link on QNX 8.0,
'warn' = compiles but behaves differently or needs a build change, 'info' = tip.
"""
DOC = "https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.lib_ref/topic/"

def d(page):
    return DOC + page

# symbol rules: name -> (severity, area, why, fix, [doc pages])
SYMBOLS = {}
def _sym(names, sev, area, why, fix, docs):
    for n in names.split():
        SYMBOLS[n] = dict(severity=sev, area=area, why=why, fix=fix, docs=[d(x) for x in docs])

_sym("epoll_create epoll_create1 epoll_ctl epoll_wait epoll_pwait", "block", "event loop",
     "epoll is a Linux-only API; QNX 8.0 does not provide <sys/epoll.h>.",
     "Use poll()/select() for small fd sets, or ionotify() to have the resource manager deliver a pulse "
     "to your channel when an fd is ready (the QNX-native, message-passing event loop).",
     ["p/poll.html", "s/select.html", "i/ionotify.html", "c/channelcreate.html", "m/msgreceivepulse.html"])
_sym("eventfd eventfd_read eventfd_write", "block", "wakeups",
     "eventfd is Linux-only.",
     "Send yourself a pulse with MsgSendPulse() on a ChannelCreate() channel, or use a pipe2() pair "
     "if the wakeup must look like an fd for poll().",
     ["m/msgsendpulse.html", "c/channelcreate.html", "p/pipe2.html"])
_sym("timerfd_create timerfd_settime timerfd_gettime", "block", "timers",
     "timerfd is Linux-only.",
     "timer_create() with a SIGEV_PULSE event delivers each expiry as a pulse; receive it with "
     "MsgReceivePulse(). This gives deterministic, priority-aware timer delivery.",
     ["t/timer_create.html", "t/timer_settime.html", "m/msgreceivepulse.html"])
_sym("signalfd", "block", "signals",
     "signalfd is Linux-only.",
     "Block the signals and call sigwaitinfo()/sigtimedwait() from a dedicated thread, or map them to pulses.",
     ["s/sigwaitinfo.html", "s/sigtimedwait.html"])
_sym("sched_setaffinity sched_getaffinity pthread_setaffinity_np pthread_getaffinity_np pthread_attr_setaffinity_np", "block", "CPU affinity",
     "Linux CPU-affinity calls are not in the QNX 8.0 C library.",
     "Use ThreadCtl(_NTO_TCTL_RUNMASK, ...) or _NTO_TCTL_RUNMASK_GET_AND_SET_INHERIT for runmasks.",
     ["t/threadctl.html"])
_sym("prctl", "block", "process control",
     "prctl() is Linux-only.",
     "For PR_SET_NAME use pthread_setname_np(); for privileges use procmgr_ability().",
     ["p/pthread_setname_np.html", "p/procmgr_ability.html"])
_sym("sendfile splice tee vmsplice copy_file_range", "block", "zero-copy I/O",
     "Linux zero-copy calls are not in the QNX 8.0 C library.",
     "Fall back to a read()/write() loop (keep the existing non-Linux path if the project has one).",
     ["r/read.html", "w/write.html"])
_sym("memfd_create", "block", "shared memory",
     "memfd_create() is Linux-only.",
     "shm_open(SHM_ANON, ...) creates an anonymous shared-memory object on QNX; shm_ctl() sets special attributes.",
     ["s/shm_open.html", "s/shm_ctl.html"])
_sym("clone clone3 unshare setns", "block", "process model",
     "Linux namespaces and clone() do not exist on QNX.",
     "Use posix_spawn() or fork()/exec*(); isolate with separate processes and abilities (procmgr_ability()).",
     ["p/posix_spawn.html", "f/fork.html", "p/procmgr_ability.html"])
_sym("vfork", "warn", "process model",
     "vfork() is not in the QNX 8.0 C Library Reference.",
     "posix_spawn() is the efficient way to start a child on QNX.",
     ["p/posix_spawn.html"])
_sym("ptrace", "block", "debugging",
     "QNX has no ptrace(); debuggers use the /proc filesystem with devctl().",
     "Open /proc/<pid>/as and use devctl() DCMD_PROC_* commands, or drive pdebug/gdb instead.",
     ["d/devctl.html"])
_sym("iopl ioperm", "block", "hardware I/O",
     "iopl()/ioperm() are Linux x86-only.",
     "Request I/O privileges with ThreadCtl(_NTO_TCTL_IO, 0) and map ports with mmap_device_io().",
     ["t/threadctl.html", "m/mmap_device_io.html"])
_sym("InterruptAttach", "block", "interrupts",
     "InterruptAttach() is not in the QNX 8.0 C library (ISR-in-kernel handlers are gone in 8.0).",
     "Use InterruptAttachThread() (interrupt service thread) or InterruptAttachEvent() + InterruptWait().",
     ["i/interruptattachthread.html", "i/interruptattachevent.html", "i/interruptwait.html"])
_sym("sysinfo get_nprocs get_nprocs_conf", "block", "system info",
     "sysinfo()/get_nprocs() are glibc/Linux-only.",
     "Read the CPU count from the system page (_syspage_ptr->num_cpu, <sys/syspage.h>) and memory from the as/proc interfaces.",
     ["s/syspage_entry.html"])
_sym("getauxval", "block", "system info",
     "getauxval() is glibc-only.",
     "Detect CPU features at build time or from the system page; there is no auxv on QNX.",
     [])
_sym("mremap", "block", "memory",
     "mremap() is Linux-only.",
     "mmap() a new region, copy, then munmap() the old one.",
     ["m/mmap.html", "m/munmap.html"])
_sym("statfs fstatfs", "block", "filesystems",
     "statfs() is Linux/BSD-specific.",
     "Use the POSIX statvfs()/fstatvfs().",
     ["s/statvfs.html", "f/fstatvfs.html"])
_sym("backtrace backtrace_symbols backtrace_symbols_fd", "warn", "diagnostics",
     "<execinfo.h> backtrace() is a glibc extension and is not in the QNX 8.0 C Library Reference.",
     "Guard it behind #ifdef __linux__ (crash dumps on QNX come from dumper), or use the QNX backtrace library from your SDP.",
     [])
_sym("syscall", "block", "raw syscalls",
     "syscall(SYS_...) uses Linux syscall numbers that do not exist on QNX.",
     "Call the libc wrapper instead (e.g. gettid() instead of syscall(SYS_gettid)).",
     ["g/gettid.html"])
_sym("pthread_tryjoin_np pthread_timedjoin_np", "warn", "threads",
     "glibc _np join extensions are not in the QNX 8.0 C Library Reference.",
     "Use pthread_join() with your own completion flag/condvar, or pthread_timedjoin() if your SDP headers provide it.",
     ["p/pthread_join.html"])
_sym("malloc_trim malloc_usable_size", "warn", "memory",
     "glibc malloc extensions are not in the QNX 8.0 C Library Reference.",
     "Drop the call on QNX (#ifdef __QNX__) or use mallinfo() for statistics.",
     ["m/mallinfo.html"])

# headers: header -> (severity, why, fix)
HEADERS = {
    "sys/epoll.h": ("block", "Linux-only header.", "Use <poll.h>/<sys/select.h>, or <sys/neutrino.h> + ionotify()."),
    "sys/eventfd.h": ("block", "Linux-only header.", "Use pulses (<sys/neutrino.h>) or pipe2()."),
    "sys/timerfd.h": ("block", "Linux-only header.", "Use <time.h> timer_create() with SIGEV_PULSE."),
    "sys/signalfd.h": ("block", "Linux-only header.", "Use sigwaitinfo() (<signal.h>)."),
    "sys/prctl.h": ("block", "Linux-only header.", "Use pthread_setname_np() / procmgr_ability()."),
    "sys/sysinfo.h": ("block", "glibc/Linux-only header.", "Use <sys/syspage.h>."),
    "sys/sendfile.h": ("block", "Linux-only header.", "Use a read()/write() loop."),
    "sys/vfs.h": ("block", "Linux-only header.", "Use <sys/statvfs.h>."),
    "sys/auxv.h": ("block", "glibc-only header.", "No auxv on QNX; see getauxval()."),
    "sys/syscall.h": ("warn", "Linux SYS_* syscall numbers do not apply on QNX.", "Use the libc wrappers (e.g. gettid()) instead of syscall(SYS_...)."),
    "sys/klog.h": ("block", "Linux kernel log.", "Use slog2 / slogf() on QNX."),
    "execinfo.h": ("warn", "glibc extension.", "Guard with #ifdef __linux__."),
    "malloc.h": ("info", "Exists on QNX, but glibc-only functions in it (malloc_trim etc.) do not.", "Check the specific calls."),
    "features.h": ("warn", "glibc-internal header.", "Remove; use _POSIX_C_SOURCE / _QNX_SOURCE feature macros."),
    "mntent.h": ("warn", "glibc mount-table API.", "QNX has getfsent()/<fstab.h> style interfaces; check your use."),
}
HEADER_PREFIX = {"linux/": ("block", "Linux kernel UAPI header.", "Replace with the QNX equivalent (devctl() commands, <sys/neutrino.h>, io-sock headers).")}

# filesystem paths that are Linux-specific
PATHS = {
    "/proc/self/exe": ("warn", "QNX exposes the executable path as /proc/self/exefile.", "Read /proc/self/exefile (or use argv[0] + _cmdname())."),
    "/proc/cpuinfo": ("block", "No /proc/cpuinfo on QNX.", "Use the system page (<sys/syspage.h>)."),
    "/proc/meminfo": ("block", "No /proc/meminfo on QNX.", "Use the system page or /proc/vm interfaces of your SDP."),
    "/proc/self/maps": ("block", "No Linux-format maps file on QNX.", "Use devctl() DCMD_PROC_MAPINFO on /proc/self/as."),
    "/proc/self/status": ("block", "No Linux-format status file on QNX.", "Use devctl() DCMD_PROC_INFO on /proc/self/as."),
    "/sys/": ("block", "No sysfs on QNX.", "Query the driver/resource manager with devctl()."),
    "/dev/shm": ("warn", "QNX shared memory lives under /dev/shmem, not /dev/shm.", "Use shm_open() names instead of a hard-coded path."),
}

# link flags in build files
LINK = {
    "-lpthread": ("info", "pthreads are part of libc on QNX.", "Not needed; drop it if the QNX link step complains."),
    "-ldl": ("info", "dlopen() is part of libc on QNX.", "Not needed; drop it if the QNX link step complains."),
    "-lrt": ("info", "Realtime functions are part of libc on QNX.", "Not needed; drop it if the QNX link step complains."),
}

# socket API lives in libsocket on QNX (io-sock); not in the C Library Reference index
SOCKET_FUNCS = set("socket bind listen accept accept4 connect getaddrinfo freeaddrinfo getnameinfo gai_strerror "
                   "setsockopt getsockopt send sendto sendmsg recv recvfrom recvmsg shutdown getpeername getsockname "
                   "inet_pton inet_ntop inet_addr inet_ntoa gethostbyname getifaddrs freeifaddrs if_nametoindex if_indextoname socketpair".split())
SOCKET_EXTRA = {"accept4": ("warn", "accept4() is a Linux/BSD extension; confirm it in your io-sock headers.", "accept() then fcntl(F_SETFL/F_SETFD).")}

# glibc / Linux extensions often seen in code; if not in the QNX 8.0 index and not covered above,
# report as 'verify' (we do not claim they are missing, only that they are not in the C Library Reference)
VERIFY_CANDIDATES = set("strlcpy strlcat explicit_bzero getrandom getentropy arc4random arc4random_buf secure_getenv "
                        "qsort_r dup3 renameat2 statx syncfs sync_file_range fallocate madvise sched_getcpu "
                        "pthread_getname_np strchrnul memrchr rawmemchr mempcpy getline canonicalize_file_name "
                        "program_invocation_name pthread_mutexattr_setrobust gettid".split())
