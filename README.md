# examRank06 — mini_serv

A minimal solution to 42 Exam Rank 06 (`mini_serv`): a chat server on 127.0.0.1 that relays each line from one client to all others, using `select()`.

The goal is the simplest code that passes the subject. It reuses `extract_message` and `str_join` exactly as given in the exam's `main.c`, so most of what you have to remember is the main loop (about 80 lines).

## How it works

- `all_fds` holds the listening socket and every client. Each loop copies it into `read_fds` and `write_fds` and calls `select()`.
- New connection: the client gets the next id, and the others receive `server: client %d just arrived\n`.
- Data from a client is appended to that client's buffer (`str_join`). Each complete line is taken out (`extract_message`) and sent to the others with a `client %d: ` prefix.
- `recv() <= 0`: the others receive `server: client %d just left\n`, then the buffer is freed and the fd closed.
- `send()` only goes to fds that `select()` reported writable, so a client that never reads is skipped and stays connected.

## Error handling (as the subject asks)

- Wrong argument count: `Wrong number of arguments\n` on stderr, exit 1.
- `socket`, `bind` or `listen` fails, or `malloc` fails: `Fatal error\n` on stderr, exit 1.

## One thing other solutions miss: `MSG_NOSIGNAL`

Most published solutions call `send(fd, ..., 0)`. On Linux, when many clients disconnect at once, the server can `send` to a socket whose peer has already closed. The process then receives `SIGPIPE` and dies (exit status 141). Passing `MSG_NOSIGNAL` makes that `send` fail quietly instead. It is a flag, not a function, so the allowed-function list is still respected.

## Build and run

```sh
cc -Wall -Wextra -Werror mini_serv.c -o mini_serv
./mini_serv 8081
nc 127.0.0.1 8081   # in two or more other terminals
```

## Tests

```sh
./run_tests.sh
```

`test.py` runs 23 checks: argument and bind errors, ids, multi-line and partial messages, a 200 KB line, leave messages, fd reuse, a client that never reads, 100 clients at once, and leaks (`leaks` on macOS, socket count under `/proc` on Linux).

The exam tester sets the sockets so that `send()` after `select()` never blocks. Real sockets do block. So the never-reading-client test runs on a copy built with the subject's hint `fcntl(fd, F_SETFL, O_NONBLOCK)`. `mini_serv.c` itself is not changed.

Verified on macOS, and on Ubuntu 24.04 (arm64 and amd64) with gcc 13. Valgrind on Ubuntu reports 0 bytes in use at exit, 0 errors, and no client fds left open.
