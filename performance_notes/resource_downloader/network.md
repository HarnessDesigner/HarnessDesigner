# harness_designer/resource_downloader/network.py

HTTP requests. None of this is on a per-frame path; the concern is blocking the calling thread.

## Line 135-202 (`requests_get`) — builds a CookieJar and scans every stored cookie per request
For each request it creates a new `CookieJar` and loops over `COOKIES` by domain, copying matching cookies in. Fine at the request rates used (one per catalog part download). It calls `requests.get` (a new connection each time) rather than a shared `requests.Session`, so it does not reuse TLS connections: a batch of downloads from one host pays the handshake each time. A `Session` per host would cut that; the TE site needs its cookies handled by hand here, so test any change against it.

A latent bug sits next to it: the `except RequestException` branch reads `err.response.status_code`, and `err.response` is `None` for a connection error or a timeout, so the handler itself raises `AttributeError`. Not a performance point, but it turns a retryable network error into a crash on a worker thread.
