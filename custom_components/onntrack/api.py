"""API-client voor het Onntrack platform."""
from __future__ import annotations

import asyncio
import logging

import aiohttp
from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from .const import (
    API_LOGIN,
    API_MONITOR,
    CODE_ALT_SUCCESS,
    CODE_CAPTCHA_REQUIRED,
    CODE_SUCCESS,
    CODE_TOKEN_INVALID,
    CODE_TOKEN_MISSING,
    LOGIN_AES_KEY,
)

_LOGGER = logging.getLogger(__name__)

REQUEST_TIMEOUT = 10


class OnntrackError(Exception):
    """Algemene Onntrack API-fout."""


class OnntrackAuthError(OnntrackError):
    """Authenticatie geweigerd door de Onntrack API."""


class OnntrackCaptchaError(OnntrackError):
    """Onntrack vraagt een captcha (na te veel mislukte inlogpogingen).

    Geen authenticatiefout: het wachtwoord kan prima kloppen. De coordinator
    behandelt dit als tijdelijke fout, zodat HA niet om een nieuw wachtwoord vraagt.
    """


def encrypt_password(password: str) -> str:
    """Versleutel het wachtwoord zoals de inlogpagina van Onntrack dat doet.

    AES-128-ECB met PKCS7-padding en de vaste sleutel uit hun webcode,
    als hex (kleine letters). Vervangt de MD5-hash: sinds 1 december 2026
    weigert Onntrack die met code 20001 (TS.Common.AccountPasswordInvalid).
    """
    padder = padding.PKCS7(algorithms.AES.block_size).padder()
    data = padder.update(password.encode("utf-8")) + padder.finalize()
    encryptor = Cipher(algorithms.AES(LOGIN_AES_KEY), modes.ECB()).encryptor()
    return (encryptor.update(data) + encryptor.finalize()).hex()


class OnntrackApi:
    """Dunne client rond de Onntrack HTTP API."""

    def __init__(
        self, session: aiohttp.ClientSession, username: str, password: str
    ) -> None:
        """Initialiseer de client met een gedeelde aiohttp-sessie."""
        self._session = session
        self._username = username
        self._password_encrypted = encrypt_password(password)
        self._token: str | None = None

    async def _post(self, url: str, body: dict, authorized: bool = True) -> dict:
        """Voer een POST uit en geef de JSON-respons terug."""
        headers = {"Content-Type": "application/json"}
        if authorized and self._token:
            headers["Authorization"] = self._token
        try:
            async with asyncio.timeout(REQUEST_TIMEOUT):
                resp = await self._session.post(url, json=body, headers=headers)
                status = resp.status
                data = await resp.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError) as err:
            raise OnntrackError(f"Verbindingsfout: {err}") from err
        except ValueError as err:
            # Geen geldige JSON, bv. een HTML-storingspagina
            raise OnntrackError(f"Ongeldige API-respons (HTTP {resp.status})") from err
        if status >= 400:
            raise OnntrackError(f"HTTP-fout {status} van de Onntrack API")
        if not isinstance(data, dict):
            raise OnntrackError(f"Onverwachte API-respons: {data!r}")
        return data

    async def login(self) -> None:
        """Log in en bewaar het sessietoken."""
        data = await self._post(
            API_LOGIN,
            {
                "account": self._username,
                "password": self._password_encrypted,
                "language": "en",
                "validCode": "",
                "nodeId": "",
            },
            authorized=False,
        )
        code = data.get("code")
        if code == CODE_CAPTCHA_REQUIRED:
            raise OnntrackCaptchaError(
                "Onntrack vraagt een captcha na te veel mislukte inlogpogingen; "
                "log eenmalig in op platform.onntrack.nl en wacht even"
            )
        if code not in (CODE_SUCCESS, CODE_ALT_SUCCESS):
            raise OnntrackAuthError(
                f"Inloggen mislukt (code {code}): {data.get('msg')}"
            )

        # Het token zit in data.token, maar sommige API-versies geven
        # het token direct als string terug in het data-veld.
        raw = data.get("data")
        if isinstance(raw, dict):
            token = raw.get("token")
        elif isinstance(raw, str) and len(raw) > 20:
            token = raw
        else:
            token = None

        if not token:
            raise OnntrackAuthError("Geen token ontvangen na inloggen")
        self._token = token
        _LOGGER.debug("Onntrack token vernieuwd")

    async def get_monitor_info(self, imei: str) -> list:
        """Haal monitordata op; logt opnieuw in bij verlopen token."""
        if self._token is None:
            await self.login()

        data = await self._post(API_MONITOR, {"imei": imei})
        if data.get("code") in (CODE_TOKEN_MISSING, CODE_TOKEN_INVALID):
            _LOGGER.info("Onntrack token verlopen, opnieuw inloggen...")
            await self.login()
            data = await self._post(API_MONITOR, {"imei": imei})

        code = data.get("code")
        if code not in (CODE_SUCCESS, CODE_ALT_SUCCESS):
            raise OnntrackError(f"API-fout (code {code}): {data.get('msg')}")
        return data.get("data") or []

