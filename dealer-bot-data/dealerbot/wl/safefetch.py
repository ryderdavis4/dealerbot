"""Small, strict outbound GET for onboarding (brand colors from the dealer's own website, inventory feed URLs).
- public hosts only: every hop (including redirects) is resolved and checked by netguard.validate_url, and the socket is
  pinned to the validated IP, so DNS rebinding / redirects to 127.0.0.1, 10/8, 169.254.169.254, ::1 ... are refused;
- http(s) on ports 80/443 only, no credentials in URLs, no IP-literal URLs;
- short per-socket timeout + an overall deadline, at most 3 redirects;
- a hard size cap on the bytes read AND on the decompressed size (no gzip bombs).
Fetched bytes are only parsed as data; nothing is executed."""
import time, zlib, urllib.parse, socket, ssl, http.client
from .. import netguard

UA = "DealerBotOnboarding/1.0 (reads one page or feed at the dealer's own request during setup)"

class FetchError(Exception):
    pass

class Blocked(FetchError):
    pass

def _decode(data, enc, cap):
    if enc not in ("gzip", "x-gzip", "deflate"):
        return data
    d = zlib.decompressobj(16 + zlib.MAX_WBITS if "gzip" in enc else zlib.MAX_WBITS)
    try:
        out = d.decompress(data, cap + 1)
    except zlib.error:
        if enc == "deflate":                         # raw deflate without zlib header
            d = zlib.decompressobj(-zlib.MAX_WBITS); out = d.decompress(data, cap + 1)
        else:
            raise FetchError("could not decompress the response")
    if len(out) > cap or d.unconsumed_tail:
        raise FetchError(f"response is larger than {cap // 1024} KB")
    return out

def fetch(url, max_bytes=1_500_000, accept="text/html,application/xhtml+xml,*/*;q=0.5", timeout=8.0, deadline=15.0, max_redirects=3):
    """Returns (final_url, content_type, bytes). Raises Blocked (not allowed) or FetchError (could not read)."""
    t0 = time.time()
    for _ in range(max_redirects + 1):
        try:
            p, host, port, ips = netguard.validate_url(url)
        except netguard.Blocked as e:
            raise Blocked(str(e))
        cls = netguard._PinnedHTTPS if p.scheme == "https" else netguard._PinnedHTTP
        conn = cls(host, ips[0], port, timeout)
        path = (p.path or "/") + ("?" + p.query if p.query else "")
        try:
            conn.request("GET", path, headers={"Host": p.netloc, "User-Agent": UA, "Accept": accept,
                                               "Accept-Language": "en-US,en;q=0.8", "Accept-Encoding": "gzip, deflate"})
            r = conn.getresponse()
            if r.status in (301, 302, 303, 307, 308):
                loc = r.getheader("Location")
                if not loc: raise FetchError("redirect without a location")
                url = urllib.parse.urljoin(url, loc); continue
            if r.status >= 400:
                raise FetchError(f"the site answered HTTP {r.status}" + (" (it may block automated readers)" if r.status in (401, 403, 429, 503) else ""))
            data = bytearray()
            while True:
                if time.time() - t0 > deadline: raise FetchError(f"timed out after {deadline:.0f} s")
                chunk = r.read(65536)
                if not chunk: break
                data += chunk
                if len(data) > max_bytes: raise FetchError(f"response is larger than {max_bytes // 1024} KB")
            body = _decode(bytes(data), (r.getheader("Content-Encoding") or "").lower().strip(), max_bytes)
            return url, (r.getheader("Content-Type") or "").lower(), body
        except (socket.timeout, TimeoutError):
            raise FetchError(f"timed out after {timeout:.0f} s")
        except (ConnectionError, ssl.SSLError, http.client.HTTPException, OSError) as e:
            if isinstance(e, FetchError): raise
            raise FetchError(f"could not connect ({type(e).__name__})")
        finally:
            conn.close()
        if time.time() - t0 > deadline: raise FetchError(f"timed out after {deadline:.0f} s")
    raise FetchError("too many redirects")
