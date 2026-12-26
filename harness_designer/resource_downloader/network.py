# © 2025-2026 Kevin G. Schlosser

"""
HTTP requests for the resource downloader, with the cookies the sites hand out.
"""

import requests
import requests.exceptions
from urllib.parse import urlsplit
import http.cookiejar

from .. import check_types as _check_types
from . import constants as _constants
from . import exceptions as _exceptions


COOKIES = {}


@_check_types.do
def handle_cookie(response: requests.Response) -> None:
    """
    Remember the cookies of a response, by domain.

    Only cookies that specify a domain are kept, in :data:`COOKIES`.

    :param response: HTTP response returned by :mod:`requests`.
    :type response: :class:`~requests.Response`
    """

    for cookie in response.cookies:
        if not cookie.domain_specified:
            continue

        domain = cookie.domain
        if domain:
            if cookie.domain.startswith('.'):
                domain = domain[1:]

            if domain not in COOKIES:
                COOKIES[domain] = {}

            COOKIES[domain][cookie.name] = cookie


@_check_types.do
def requests_get(
    url: str,
    is_retry: bool = False,
    **kwargs
) -> tuple[requests.Response, str | None, str]:

    """
    Fetch a URL with browser like headers and the cookies remembered for it.

    TE URLs have a doubled slash fixed, and a 503 from ``api.te.com`` is retried
    on ``www.te.com``. A request that raises is tried once more. The response
    cookies are remembered.

    :param url: Resource URL to request.
    :type url: str

    :param is_retry: Whether this is the second attempt. Used internally, for
                     requests to TE need the cookie of the first.
    :type is_retry: bool

    :param kwargs: Extra keyword arguments passed to :func:`requests.get`.
    :type kwargs: 

    :returns: The response, the content type without its parameters
              (``None`` if there is none) and the URL actually used.
    :rtype: tuple[:class:`~requests.Response`, str | None, str]

    :raises RequestsError: If the second attempt fails as well.
    """

    if 'api.te.com' in url or 'www.te.com' in url:
        url = url.replace('//content', '/content')

    split_url = urlsplit(url)

    cookies = http.cookiejar.CookieJar()
    domain = split_url.netloc
    path = split_url.path

    for cookie_domain in COOKIES.keys():
        if domain.endswith(cookie_domain):
            domain_cookies = COOKIES[cookie_domain]
            for cookie in domain_cookies.values():
                if cookie.path_specified:
                    if path.startswith(cookie.path):
                        cookies.set_cookie(cookie)
                else:
                    cookies.set_cookie(cookie)
    try:
        response = requests.get(url, headers=_constants.header, cookies=cookies, **kwargs)

        if response.status_code == 503:
            if 'api.te.com' in url:
                url = url.replace('api.te.com', 'www.te.com')

                return requests_get(url, is_retry=False, **kwargs)

    except requests.exceptions.RequestException as err:
        if err.response.status_code == 503:
            if 'api.te.com' in url:
                url = url.replace('api.te.com', 'www.te.com')

                return requests_get(url, is_retry=False, **kwargs)

        if is_retry:
            new_err = _exceptions.RequestsError(
                err.response.reason, err.response.status_code, url)

            raise new_err from err
        else:
            return requests_get(url, is_retry=True, **kwargs)

    handle_cookie(response)

    content_type = response.headers.get(
        'content-type', response.headers.get('Content-Type', ''))

    if content_type:
        content_type = content_type.split(';')[0]
    else:
        content_type = None

    return response, content_type, url
