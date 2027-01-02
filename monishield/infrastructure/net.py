"""The parts of an outgoing request whose address somebody typed in, shared by the endpoint check (http_check.py) and the AI
client (ai_client.py): one time budget with a watchdog, one lookup, and a connection to an address that was checked."""
import errno, socket, threading, time

UNREACHABLE = (errno.ENETUNREACH, errno.EHOSTUNREACH, errno.ENETDOWN, errno.EHOSTDOWN, errno.EADDRNOTAVAIL)


class Refused(Exception):
    """A request that ends with a reason code."""
    def __init__(self, reason): super().__init__(reason); self.reason = reason


class Budget:
    """The time left for one request, and the watchdog that shuts its connections down when it is used up."""
    def __init__(self, seconds):
        self.end, self.expired, self.sockets, self.lock = time.monotonic() + seconds, False, [], threading.Lock()
        self.timer = threading.Timer(seconds, self._expire)
        self.timer.daemon = True
        self.timer.start()

    def left(self):
        s = self.end - time.monotonic()
        if s <= 0 or self.expired: raise Refused('timeout')
        return s

    def watch(self, sock):
        """A copy of the descriptor, because wrapping in TLS (and http.client) take the socket object away."""
        with self.lock: self.sockets.append(sock.dup())

    def _expire(self):
        with self.lock:
            self.expired = True
            for s in self.sockets:
                try: s.shutdown(socket.SHUT_RDWR)
                except OSError: pass

    def close(self):
        self.timer.cancel()
        with self.lock:
            for s in self.sockets: s.close()
            self.sockets = []


def resolve(resolver, budget, host, port):
    """-> [(family, sockaddr)]. The lookup runs aside, so that a slow name server cannot use more than the budget."""
    found = []

    def look():
        try: found.append(resolver(host, port, type=socket.SOCK_STREAM))
        except (OSError, UnicodeError): found.append([])
    t = threading.Thread(target=look, name='outgoing-dns', daemon=True)
    t.start()
    t.join(budget.left())
    if not found: raise Refused('timeout')
    if not found[0]: raise Refused('dns')
    return [(a[0], a[4]) for a in found[0]]


def connect(budget, addresses):
    """A connection to the first of the checked addresses that answers -> (socket, (family, address))."""
    last = None
    for i, (family, address) in enumerate(addresses):
        left = budget.left()
        sock = socket.socket(family, socket.SOCK_STREAM)
        try:
            sock.settimeout(left / (len(addresses) - i))   # an address that does not answer leaves time for the next
            sock.connect(address)
            budget.watch(sock)
            return sock, (family, address)
        except OSError as e:
            sock.close()
            last = e
    raise last
