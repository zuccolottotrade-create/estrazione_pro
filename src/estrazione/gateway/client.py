from __future__ import annotations

import logging
from typing import Any, Dict, Optional
from urllib.parse import urljoin

import requests
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

from .auth import AuthConfig, build_auth_headers
from .errors import GatewayResponseError

log = logging.getLogger(__name__)


class GatewayClient:
    def __init__(self, base_url: str, timeout_seconds: int, auth: AuthConfig):
        self.base_url = base_url.rstrip("/") + "/"
        self.timeout_seconds = timeout_seconds
        self.session = requests.Session()
        self.auth_headers = build_auth_headers(auth)

    def _url(self, path: str) -> str:
        # path può essere "/v1/..." o "v1/..."
        return urljoin(self.base_url, path.lstrip("/"))

    @retry(
        reraise=True,
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        retry=retry_if_exception_type((requests.Timeout, requests.ConnectionError)),
    )
    def request(
        self,
        method: str,
        path: str,
        *,
        params: Optional[Dict[str, Any]] = None,
        json: Optional[Dict[str, Any]] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> requests.Response:
        url = self._url(path)
        h = {"Accept": "application/json", **self.auth_headers}
        if headers:
            h.update(headers)

        log.info("gateway request %s %s", method.upper(), url)
        resp = self.session.request(
            method=method.upper(),
            url=url,
            params=params,
            json=json,
            headers=h,
            timeout=self.timeout_seconds,
        )

        if resp.status_code >= 400:
            # tenta di estrarre messaggio utile
            msg = resp.text[:1000] if resp.text else "<empty>"
            raise GatewayResponseError(resp.status_code, msg)

        return resp
