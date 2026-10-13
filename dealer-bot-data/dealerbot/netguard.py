"""Safe outbound HTTP for Dealer Bot: public-IP-only (checked on every hop, connection pinned to the
validated IP), robots.txt + Crawl-delay obeyed, cross-process per-host throttle, size caps.
Fetched content is only parsed as data (json / regex); it is never executed."""
import socket, ssl, ipaddress, http.client, gzip, zlib, time, os, fcntl, json, urllib.parse, urllib.robotparser, threading

UA = os.environ.get("DEALERBOT_USER_AGENT") or ("DealerBotPriceCheck/1.0 (dealer competitive-price research; honors robots.txt and Crawl-delay; contact: " + (os.environ.get("DEALERBOT_CONTACT") or "Dealer Bot, Ryder Davis, founder") + ")")
STATE = os.environ.get("DEALERBOT_HOSTS_STATE") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "state", "hosts")
MAX_BYTES = 40 * 1024 * 1024
MIN_DELAY = 3.0
BLOCKED_NETS = [ipaddress.ip_network(n) for n in (
    "0.0.0.0/8", "10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8", "169.254.0.0/16", "172.16.0.0/12",
    "192.0.0.0/24", "192.0.2.0/24", "192.168.0.0/16", "198.18.0.0/15", "198.51.100.0/24", "203.0.113.0/24",
    "224.0.0.0/4", "240.0.0.0/4", "255.255.255.255/32", "::1/128", "::/128", "fc00::/7", "fe80::/10",
    "ff00::/8", "64:ff9b::/96", "100::/64", "2001:db8::/32", "fd00:ec2::254/128")]

class FetchError(Exception):
    pass

class Blocked(FetchError):
    pass

def ip_is_public(ip):
    ip = ipaddress.ip_address(ip)
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    if not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_loopback or ip.is_link_local or ip.is_private:
        return False
    return not any(ip in n for n in BLOCKED_NETS if n.version == ip.version)

def validate_url(url):
    """Returns (parsed, host, port, [public ips]) or raises Blocked."""
    if not isinstance(url, str) or len(url) > 2048:
        raise Blocked("invalid url")
    p = urllib.parse.urlsplit(url.strip())
    if p.scheme not in ("http", "https") or not p.hostname:
        raise Blocked("only http(s) URLs with a hostname are allowed")
    if p.username or p.password:
        raise Blocked("credentials in URL not allowed")
    try:
        port = p.port or (443 if p.scheme == "https" else 80)
    except ValueError:
        raise Blocked("bad port")
    if port not in (80, 443):
        raise Blocked("only ports 80/443 allowed")
    host = p.hostname.lower().rstrip(".")
    if host in ("localhost",) or host.endswith((".local", ".internal", ".localhost")):
        raise Blocked("non-public hostname")
    try:
        ipaddress.ip_address(host)
        raise Blocked("IP-literal URLs are not allowed; use a public hostname")
    except ValueError:
        pass
    try:
        infos = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
    except socket.gaierror:
        raise Blocked("hostname does not resolve")
    ips = sorted({i[4][0] for i in infos})
    if not ips or not all(ip_is_public(ip) for ip in ips):
        raise Blocked("hostname resolves to a non-public address")
    return p, host, port, ips

class _PinnedHTTPS(http.client.HTTPSConnection):
    def __init__(self, host, ip, port, timeout):
        super().__init__(host, port, timeout=timeout, context=ssl.create_default_context())
        self._ip = ip
    def connect(self):
        sock = socket.create_connection((self._ip, self.port), self.timeout)
        self.sock = self._context.wrap_socket(sock, server_hostname=self.host)

class _PinnedHTTP(http.client.HTTPConnection):
    def __init__(self, host, ip, port, timeout):
        super().__init__(host, port, timeout=timeout)
        self._ip = ip
    def connect(self):
        self.sock = socket.create_connection((self._ip, self.port), self.timeout)

def _raw_get(url, accept, timeout=60, max_redirects=5, max_bytes=MAX_BYTES):
    for _ in range(max_redirects + 1):
        p, host, port, ips = validate_url(url)
        cls = _PinnedHTTPS if p.scheme == "https" else _PinnedHTTP
        conn = cls(host, ips[0], port, timeout)
        path = (p.path or "/") + ("?" + p.query if p.query else "")
        try:
            conn.request("GET", path, headers={"Host": p.netloc.split("@")[-1], "User-Agent": UA, "Accept": accept,
                                               "Accept-Language": "en-US,en;q=0.9", "Accept-Encoding": "gzip, deflate"})
            r = conn.getresponse()
            if r.status in (301, 302, 303, 307, 308):
                loc = r.getheader("Location")
                r.read(65536); conn.close()
                if not loc:
                    raise FetchError("redirect without location")
                url = urllib.parse.urljoin(url, loc)
                continue
            data = bytearray()
            while True:
                chunk = r.read(65536)
                if not chunk:
                    break
                data += chunk
                if len(data) > max_bytes:
                    raise FetchError("response too large")
            enc = (r.getheader("Content-Encoding") or "").lower()
            if enc == "gzip":
                data = gzip.decompress(bytes(data))
            elif enc == "deflate":
                data = zlib.decompress(bytes(data))
            if len(data) > max_bytes * 3:
                raise FetchError("response too large")
            return r.status, url, r.getheader("Content-Type") or "", bytes(data)
        finally:
            conn.close()
    raise FetchError("too many redirects")

class Fetcher:
    """One per job/store sync. Enforces robots.txt, crawl delay (shared across processes via lock files),
    and a page budget."""
    _robots_cache = {}
    _lock = threading.Lock()

    def __init__(self, max_requests=400, log=None):
        self.max_requests = max_requests
        self.requests = 0
        self.log = log or (lambda *a: None)

    def _robots(self, scheme, netloc):
        key = scheme + "://" + netloc
        with self._lock:
            c = self._robots_cache.get(key)
            if c and time.time() - c[0] < 3600:
                return c[1]
        rp = urllib.robotparser.RobotFileParser()
        try:
            self._throttle(netloc, MIN_DELAY)
            st, _, _, body = _raw_get(key + "/robots.txt", "text/plain", timeout=30, max_bytes=2 * 1024 * 1024)
            self.requests += 1
            if st >= 500:
                rp.disallow_all = True  # be conservative when robots is erroring
            elif st >= 400:
                rp.allow_all = True
            else:
                rp.parse(body.decode("utf-8", "replace").splitlines())
        except Blocked:
            raise
        except Exception as e:
            self.log(f"robots.txt fetch failed for {key}: {e}; treating as allow with default delay")
            rp.allow_all = True
        with self._lock:
            self._robots_cache[key] = (time.time(), rp)
        return rp

    def _throttle(self, netloc, delay):
        os.makedirs(STATE, exist_ok=True)
        fn = os.path.join(STATE, netloc.replace(":", "_") + ".lock")
        with open(fn, "a+") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            f.seek(0)
            try:
                last = float(f.read().strip() or 0)
            except ValueError:
                last = 0
            wait = last + delay - time.time()
            if wait > 0:
                time.sleep(wait)
            f.seek(0); f.truncate(); f.write(str(time.time())); f.flush()
            fcntl.flock(f, fcntl.LOCK_UN)

    def get(self, url, accept="text/html,application/xhtml+xml"):
        if self.requests >= self.max_requests:
            raise FetchError(f"page budget of {self.max_requests} requests exhausted")
        p, host, port, ips = validate_url(url)
        rp = self._robots(p.scheme, p.netloc)
        if not rp.can_fetch(UA, url):
            raise Blocked(f"robots.txt disallows {p.path}")
        delay = max(float(rp.crawl_delay(UA) or rp.crawl_delay("*") or 0), MIN_DELAY)
        for attempt in range(3):
            self._throttle(p.netloc, delay * (1 + attempt))
            self.requests += 1
            t0 = time.time()
            try:
                st, final, ctype, body = _raw_get(url, accept)
            except (socket.timeout, TimeoutError, ConnectionError, ssl.SSLError, http.client.HTTPException) as e:
                self.log(f"GET {url} -> {type(e).__name__}: {e}")
                if attempt == 2:
                    raise FetchError(f"network error for {url}: {type(e).__name__}")
                continue
            self.log(f"GET {url} -> {st} {len(body)}B {time.time()-t0:.1f}s")
            if st < 500 or attempt == 2 or self.requests >= self.max_requests:
                break
        if st in (401, 403, 429):
            raise Blocked(f"HTTP {st} from {host} (blocked or rate-limited)")
        if st >= 400:
            raise FetchError(f"HTTP {st} for {url}")
        return final, ctype, body

    def get_text(self, url, accept="text/html,application/xhtml+xml"):
        final, ctype, body = self.get(url, accept)
        return final, body.decode("utf-8", "replace")

    def get_json(self, url):
        final, ctype, body = self.get(url, "application/json")
        return json.loads(body.decode("utf-8", "replace"))
