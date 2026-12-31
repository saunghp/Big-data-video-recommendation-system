"""
Limits per visitor, for when the website is public. Set LIMIT_VISITORS=1 to turn them on.

A visitor is an IP address, so people on one network share a limit. The counts are only in
memory: nothing about addresses is written to a disk, and a restart starts at zero. This
needs the API to run as one process, which it does.
"""

import ipaddress
import os
import threading
import time

ON = os.environ.get("LIMIT_VISITORS") == "1"


class Limiter:
    """Allows each visitor `limit` times per period, for example per hour on the clock."""

    def __init__(self, limit, seconds):
        self.limit, self.seconds = limit, seconds
        self.period, self.counts = 0, {}
        self.lock = threading.Lock()

    def forget_old(self):
        period = int(time.time() // self.seconds)
        if period != self.period:
            self.period, self.counts = period, {}

    def allow(self, visitor):
        with self.lock:
            self.forget_old()
            count = self.counts.get(visitor, 0)
            if count >= self.limit:
                return False
            self.counts[visitor] = count + 1
            return True


# While Spark works on a like, the website asks for the list up to 4 times a second
api_requests = Limiter(600, 60)
page_requests = Limiter(1200, 60)  # pages and photos. The home page alone has about 80 photos
new_guests = Limiter(10, 3600)
all_new_guests = Limiter(1000, 24 * 3600)


def visitor(request):
    """
    The visitor's address, or None if there is no limit for this request. Caddy replaces any
    X-Forwarded-For that a visitor sends. Requests without it come from our own website server.
    """
    forwarded = request.headers.get("x-forwarded-for")
    if not ON or not forwarded:
        return None
    try:
        address = ipaddress.ip_address(forwarded.split(",")[0].strip())
    except ValueError:
        return forwarded
    if address.version == 6:  # one home gets a whole /64 network
        return str(ipaddress.ip_network((address, 64), strict=False))
    return str(address)


def may_create_guest(request):
    who = visitor(request)
    return who is None or (new_guests.allow(who) and all_new_guests.allow("everyone"))
