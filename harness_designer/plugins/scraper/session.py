# © 2025-2026 Kevin G. Schlosser

"""The web session a parts provider makes its requests with.

It behaves like a well mannered client:

* cookies the site sets are kept, sent back, and saved between runs;
* requests are paced (``delay`` seconds apart);
* a refused request (403 / 429) is followed by a wait, ONE fresh session and one
  more try. A second refusal raises :class:`~.data.BlockedError`, and further
  requests are turned down locally until the same wait has passed again. Nothing
  here disguises the client or works around a block;
* server errors and lost connections are retried a few times, a little later
  each time;
* a 401 signs in again once, when the provider can.

Credentials' headers are only sent to the provider's own hosts. Cookie values
and credentials are never logged. Safe to use from worker threads; one request
runs at a time.
"""

from typing import Any
from collections.abc import Callable

import json
import os
import threading
import time
from urllib import parse as _urlparse

import requests

from ...utils import paths as _paths
from ... import logger as _logger
from ... import check_types as _check_types
from . import data as _data


DEFAULT_HEADERS = {
    'User-Agent': 'Mozilla/5.0 (HarnessDesigner)',
    'Accept': 'application/json, text/plain, */*',
    'Accept-Language': 'en-US,en;q=0.9'
}

_REFUSED = (403, 429)
# a site's Retry-After is honoured up to this many seconds
_MAX_WAIT = 300.0


@_check_types.do
def host_matches(url: str, hosts: tuple[str, ...]) -> bool:
    """``url`` is on one of ``hosts`` or a subdomain of one."""
    host = _urlparse.urlsplit(url).hostname or ''
    return any(host == name or host.endswith('.' + name) for name in hosts)


class ProviderSession:

    @_check_types.do
    def __init__(self, storage_id: str, headers: dict[str, str] | None = None, hosts: tuple[str, ...] = (),
                 delay: float = 0.05, timeout: float = 30.0, refusal_wait: float = 60.0, retries: int = 3):
        """
        :param storage_id: Names the folder the cookies are saved in (the
            plugin's id). Empty: cookies are not saved.
        :param headers: Sent with every request, over :data:`DEFAULT_HEADERS`.
        :param hosts: The provider's own hosts; only they get credential headers.
        :param delay: The least seconds between two requests.
        :param refusal_wait: Seconds to wait after a refused request.
        """

        self._storage_id = storage_id
        self._headers = dict(DEFAULT_HEADERS)
        self._headers.update(headers or {})
        self._hosts = hosts
        self.delay = delay
        self.timeout = timeout
        self.refusal_wait = refusal_wait
        self.retries = retries

        #: told what the session is doing while the user waits; called on the requesting thread
        self.on_notice: Callable[[str], None] | None = None
        #: run on every new web session, e.g. to open a landing page that sets cookies
        self.prepare: Callable[['ProviderSession'], None] | None = None
        #: signs in again; returns whether it did
        self.authorize: Callable[[], bool] | None = None
        #: the headers that carry credentials
        self.credential_headers: Callable[[], dict[str, str]] | None = None

        self._session: requests.Session | None = None
        # re-entrant: preparing or signing in makes requests from inside a request
        self._lock = threading.RLock()
        self._interrupted = threading.Event()
        self._last = 0.0
        self._blocked_until = 0.0
        self._authorizing = False
        self._saved: str = ''

    # ------------------------------------------------------------------ cookies
    @property
    def _cookie_path(self) -> str:
        return os.path.join(_paths.get_appdata(), 'plugin_data', self._storage_id, 'cookies.json')

    @_check_types.do
    def _web(self) -> requests.Session:
        with self._lock:
            if self._session is None:
                self._session = requests.Session()
                self._session.headers.update(self._headers)
                self._load_cookies()

                if self.prepare is not None:
                    self.prepare(self)

            return self._session

    @property
    def cookies(self) -> requests.cookies.RequestsCookieJar:
        return self._web().cookies

    @_check_types.do
    def set_cookie(self, name: str, value: str, domain: str, path: str = '/') -> None:
        with self._lock:
            self._web().cookies.set(name, value, domain=domain, path=path)
            self.save_cookies()

    @_check_types.do
    def _load_cookies(self) -> None:
        if not self._storage_id or not os.path.isfile(self._cookie_path):
            return

        try:
            with open(self._cookie_path, 'r', encoding='utf-8') as f:
                saved = json.load(f)

            now = time.time()

            for cookie in saved:
                if cookie.get('expires') and cookie['expires'] < now:
                    continue

                self._session.cookies.set(
                    cookie['name'], cookie['value'], domain=cookie['domain'], path=cookie['path'],
                    expires=cookie.get('expires'), secure=cookie.get('secure', False))
        except Exception as err:  # NOQA -- a damaged cookie file only means starting without cookies
            _logger.traceback(err, 'saved cookies could not be read')

    @_check_types.do
    def save_cookies(self) -> None:
        if not self._storage_id or self._session is None:
            return

        with self._lock:
            cookies = [dict(name=c.name, value=c.value, domain=c.domain, path=c.path, expires=c.expires,
                            secure=c.secure) for c in self._session.cookies]
            text = json.dumps(cookies)

            if text == self._saved:
                return

            try:
                path = self._cookie_path
                os.makedirs(os.path.dirname(path), exist_ok=True)

                with open(path + '.tmp', 'w', encoding='utf-8') as f:
                    f.write(text)

                os.replace(path + '.tmp', path)
                self._saved = text
            except OSError as err:
                _logger.traceback(err, 'cookies could not be saved')

    @_check_types.do
    def reset(self) -> None:
        """Drop the web session and its cookies; the next request starts a fresh one."""
        with self._lock:
            if self._session is not None:
                self._session.close()
                self._session = None

            self._saved = ''

            if self._storage_id and os.path.isfile(self._cookie_path):
                try:
                    os.remove(self._cookie_path)
                except OSError as err:
                    _logger.traceback(err, 'saved cookies could not be removed')

    @_check_types.do
    def interrupt(self) -> None:
        """End a wait that is running; the request it belongs to fails."""
        self._interrupted.set()

    # ------------------------------------------------------------------ requests
    @_check_types.do
    def _notice(self, message: str) -> None:
        if self.on_notice is None:
            return

        try:
            self.on_notice(message)
        except Exception as err:  # NOQA -- whoever listens may be gone
            _logger.traceback(err, 'session notice failed')

    @_check_types.do
    def _wait(self, seconds: float) -> None:
        if self._interrupted.wait(max(0.0, seconds)):
            raise _data.ScraperError('The request was cancelled.')

    @_check_types.do
    def request(self, method: str, url: str, allow: tuple[int, ...] = (), **kwargs: dict[str, Any]
                ) -> requests.Response:
        """
        Make a request. The response is returned for a 2xx / 3xx status and for
        the statuses in ``allow``; everything else raises a
        :class:`~.data.ScraperError`.
        """

        host = _urlparse.urlsplit(url).hostname or url
        extra = dict(kwargs.pop('headers', None) or {})
        timeout = kwargs.pop('timeout', self.timeout)

        with self._lock:
            self._interrupted.clear()

            if time.monotonic() < self._blocked_until:
                raise _data.BlockedError(f'{host} refused requests a moment ago. Try again in a little while.')

            attempt = 0
            refreshed = False
            signed_in = False

            while True:
                headers = dict(extra)

                if self.credential_headers is not None and host_matches(url, self._hosts):
                    headers.update(self.credential_headers())

                web = self._web()
                self._wait(self.delay - (time.monotonic() - self._last))
                self._last = time.monotonic()

                try:
                    response = web.request(method, url, headers=headers, timeout=timeout, **kwargs)
                except requests.RequestException as err:
                    attempt += 1

                    if attempt >= self.retries:
                        raise _data.ScraperError(f'{host} could not be reached.') from err

                    self._wait(2 ** attempt)
                    continue

                status = response.status_code

                if status < 400 or status in allow:
                    self.save_cookies()
                    return response

                if status in _REFUSED:
                    wait = self.refusal_wait
                    retry_after = response.headers.get('Retry-After', '')

                    if retry_after.isdigit():
                        wait = min(max(wait, float(retry_after)), _MAX_WAIT)

                    if refreshed:
                        self._blocked_until = time.monotonic() + wait
                        raise _data.BlockedError(
                            f'{host} refused the request ({status}), also with a fresh session. Try again later.')

                    refreshed = True
                    self._notice(f'{host} refused the request ({status}). Waiting {wait:.0f} seconds, then trying '
                                 'once more with a fresh session…')
                    self._wait(wait)
                    self.reset()

                    if self.authorize is not None and not self._authorizing:
                        self._sign_in()

                    continue

                if status == 401:
                    if self.authorize is not None and not self._authorizing and not signed_in:
                        signed_in = True

                        if self._sign_in():
                            continue

                    raise _data.AuthenticationError(f'{host} wants you to sign in.')

                if status >= 500:
                    attempt += 1

                    if attempt < self.retries:
                        self._wait(2 ** attempt)
                        continue

                raise _data.ScraperError(f'{host} answered with error {status}.')

    @_check_types.do
    def _sign_in(self) -> bool:
        self._authorizing = True

        try:
            return self.authorize()
        finally:
            self._authorizing = False

    @_check_types.do
    def get(self, url: str, **kwargs: dict[str, Any]) -> requests.Response:
        return self.request('GET', url, **kwargs)

    @_check_types.do
    def post(self, url: str, **kwargs: dict[str, Any]) -> requests.Response:
        return self.request('POST', url, **kwargs)

    @_check_types.do
    def get_json(self, url: str, params: dict | None = None) -> Any:
        response = self.get(url, params=params)

        try:
            return response.json()
        except ValueError as err:
            host = _urlparse.urlsplit(url).hostname or url
            raise _data.ScraperError(f'{host} answered with something that is not data.') from err
