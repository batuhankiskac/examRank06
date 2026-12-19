#!/usr/bin/env python3
"""mini_serv tests. Usage: python3 test.py [./mini_serv] [port]  (default port: random)"""
import os, random, socket, subprocess, sys, time

BIN = sys.argv[1] if len(sys.argv) > 1 else "./mini_serv"
PORT = int(sys.argv[2]) if len(sys.argv) > 2 else random.randint(20000, 60000)
failed = 0


def check(name, cond, detail=""):
    global failed
    print(("OK   " if cond else "FAIL ") + name + ("" if cond else f"  -> {detail!r}"))
    if not cond:
        failed += 1


def start():
    p = subprocess.Popen([BIN, str(PORT)], stderr=subprocess.PIPE)
    for _ in range(50):
        if p.poll() is not None:
            sys.exit(f"server exited at start: {p.stderr.read()!r}")
        try:
            socket.create_connection(("127.0.0.1", PORT)).close()
            break
        except OSError:
            time.sleep(0.05)
    time.sleep(0.1)  # let the server process the probe connect/leave
    return p


def conn():
    s = socket.create_connection(("127.0.0.1", PORT))
    time.sleep(0.05)
    return s


def read(s, wait=0.3):
    s.settimeout(wait)
    data = b""
    try:
        while True:
            chunk = s.recv(65536)
            if not chunk:
                break
            data += chunk
    except socket.timeout:
        pass
    return data.decode()


def read_until(s, n_bytes, limit=5.0):
    s.settimeout(limit)
    data = b""
    end = time.time() + limit
    while len(data) < n_bytes and time.time() < end:
        chunk = s.recv(1 << 20)
        if not chunk:
            break
        data += chunk
    return data.decode()


# --- argument / startup errors ---
r = subprocess.run([BIN], capture_output=True)
check("no args", r.returncode == 1 and r.stderr == b"Wrong number of arguments\n", r)
r = subprocess.run([BIN, "1", "2"], capture_output=True)
check("two args", r.returncode == 1 and r.stderr == b"Wrong number of arguments\n", r)

p = start()  # probe client got id 0
try:
    r = subprocess.run([BIN, str(PORT)], capture_output=True, timeout=3)
    check("port in use -> Fatal error", r.returncode == 1 and r.stderr == b"Fatal error\n", r)

    # --- arrival ids ---
    a = conn()
    b = conn()
    c = conn()
    check("A sees B and C arrive", read(a) == "server: client 2 just arrived\nserver: client 3 just arrived\n")
    check("B sees C arrive", read(b) == "server: client 3 just arrived\n")
    check("C sees nothing", read(c) == "")

    # --- messages ---
    a.sendall(b"hello\n")
    exp = "client 1: hello\n"
    check("broadcast to others", read(b) == exp and read(c) == exp)
    check("sender gets nothing", read(a) == "")

    a.sendall(b"one\ntwo\nthree\n")
    check("multi-line prefix", read(b) == "client 1: one\nclient 1: two\nclient 1: three\n")
    read(c)

    a.sendall(b"par")
    check("no send before newline", read(b) == "")
    a.sendall(b"tial\nrest")
    check("joined partial line", read(b) == "client 1: partial\n")
    a.sendall(b"\n")
    check("tail completed", read(b) == "client 1: rest\n")
    read(c)

    a.sendall(b"\n")
    check("empty line", read(b) == "client 1: \n")
    read(c)

    big = "x" * 200000
    a.sendall((big + "\n").encode())
    exp = "client 1: " + big + "\n"
    got = read_until(b, len(exp))
    check("200KB single line", got == exp, len(got))
    read_until(c, len(exp))

    # --- leave + fd reuse must not leak leftover bytes ---
    c.sendall(b"leftover-without-newline")
    time.sleep(0.1)
    c.close()
    check("leave message", read(a) == "server: client 3 just left\n" and read(b) == "server: client 3 just left\n")
    d = conn()  # likely reuses C's fd
    read(a); read(b)
    d.sendall(b"fresh\n")
    check("new client on reused fd is clean", read(a) == "client 4: fresh\n")
    read(b)

    # --- lazy client: never reads, server must keep serving others ---
    lazy = conn()
    lazy.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
    read(a); read(b); read(d)
    if not os.environ.get("SKIP_LAZY"):
        line = ("y" * 1000 + "\n").encode()
        for _ in range(3000):  # ~3 MB, far beyond lazy's buffers
            a.sendall(line)
            for s in (b, d):
                s.settimeout(0)
                try:
                    while s.recv(1 << 20):
                        pass
                except (BlockingIOError, socket.timeout):
                    pass
        read(b, 0.5); read(d, 0.5)
        a.sendall(b"still alive\n")
        check("server not stuck by lazy client", read(b, 1.0).endswith("client 1: still alive\n"))
        check("lazy client not disconnected", p.poll() is None)
    lazy.close()
    read(a); read(b); read(d)

    # --- many clients ---
    many = [conn() for _ in range(100)]
    time.sleep(0.3)
    for s in many:
        read(s, 0.01)
    read(a, 0.3)
    many[0].sendall(b"to all\n")
    time.sleep(0.3)
    got = read(a)
    check("100 clients, others get it", all(read(s, 0.05) == "client 6: to all\n" for s in many[1:]))
    check("100 clients, broadcast reaches A", got == "client 6: to all\n", got)
    for s in many:
        s.close()
    time.sleep(0.5)
    left = read(a, 0.5)
    check("100 leave messages", left.count("just left\n") == 100, left.count("just left"))

    if sys.platform == "darwin":
        lk = subprocess.run(["leaks", str(p.pid)], capture_output=True, text=True)
        line = [l for l in lk.stdout.splitlines() if "leaks for" in l]
        check("no leaks (macOS leaks)", lk.returncode == 0, line)
    fd_dir = f"/proc/{p.pid}/fd"
    if os.path.isdir(fd_dir):
        # Count sockets only: emulators (e.g. Rosetta for amd64) keep extra non-socket fds open.
        socks = [f for f in os.listdir(fd_dir) if os.readlink(f"{fd_dir}/{f}").startswith("socket:")]
        # listening socket + a, b, d still open
        check("no fd leak", len(socks) == 4, len(socks))
    check("server still running", p.poll() is None)
finally:
    p.kill()
    p.wait()

print("\nALL PASSED" if failed == 0 else f"\n{failed} FAILED")
sys.exit(1 if failed else 0)
