#!/bin/sh
# Builds mini_serv and runs test.py against it.
# The exam tester makes send() non-blocking after select(); real sockets are blocking.
# So the lazy-client test runs on a copy with the subject's hint applied
# (fcntl O_NONBLOCK after accept). mini_serv.c itself is never modified.
set -e
cd "$(dirname "$0")"
ulimit -n 1024
cc -Wall -Wextra -Werror mini_serv.c -o mini_serv
sed -e 's|#include <netinet/in.h>|#include <netinet/in.h>\n#include <fcntl.h>|' \
    -e 's|if (client < 0)|fcntl(client, F_SETFL, O_NONBLOCK);\n\t\t\t\tif (client < 0)|' \
    mini_serv.c > /tmp/mini_serv_nb.c
cc -Wall -Wextra -Werror /tmp/mini_serv_nb.c -o /tmp/mini_serv_nb

echo "== exam binary (lazy-client test skipped)"
SKIP_LAZY=1 python3 test.py ./mini_serv
echo "== exam-like non-blocking copy (all tests)"
python3 test.py /tmp/mini_serv_nb
