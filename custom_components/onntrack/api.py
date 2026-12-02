"""API-client voor het Onntrack platform."""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import re

import aiohttp
from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from .const import (
    API_DEVICE_LIST,
    API_LOGIN,
    API_MONITOR,
    API_STATISTICS,
    USER_TYPE_END_USER,
    CODE_ALT_SUCCESS,
    CODE_CAPTCHA_REQUIRED,
    CODE_RATE_LIMITED,
    CODE_SUCCESS,
    CODE_TOKEN_INVALID,
    CODE_TOKEN_MISSING,
)

_LOGGER = logging.getLogger(__name__)

REQUEST_TIMEOUT = 10

# De website versleutelt het wachtwoord met AES-ECB/PKCS7 en deze vaste,
# openbare sleutel (VUE_APP_AES_KEY in de frontend-code van het platform).
_AES_KEY = b"p.*d]*gQ3pp5=y5#"
# Al versleutelde waarde (64 hex, gekopieerd uit de browser) ongewijzigd doorgeven.
_ENCRYPTED = re.compile(r"[0-9a-fA-F]{64}")


def encrypt_password(password: str) -> str:
    """Versleutel het wachtwoord zoals de Onntrack-website dat doet."""
    padder = padding.PKCS7(128).padder()
    data = padder.update(password.encode()) + padder.finalize()
    encryptor = Cipher(algorithms.AES(_AES_KEY), modes.ECB()).encryptor()
    return (encryptor.update(data) + encryptor.finalize()).hex()


class OnntrackError(Exception):
    """Algemene Onntrack API-fout."""


class OnntrackAuthError(OnntrackError):
    """Authenticatie geweigerd door de Onntrack API."""


class OnntrackRateLimitError(OnntrackError):
    """Platform blokkeert tijdelijk (captcha vereist of te veel pogingen)."""


class OnntrackApi:
    """Dunne client rond de Onntrack HTTP API."""

    def __init__(
        self, session: aiohttp.ClientSession, username: str, password: str
    ) -> None:
        """Initialiseer de client met een gedeelde aiohttp-sessie."""
        self._session = session
        self._username = username
        if _ENCRYPTED.fullmatch(password):
            self._password_hash = password.lower()
        else:
            self._password_hash = encrypt_password(password)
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
                "password": self._password_hash,
                "language": "en",
                "validCode": "",
                "nodeId": "",
            },
            authorized=False,
        )
        code = data.get("code")
        if code in (CODE_CAPTCHA_REQUIRED, CODE_RATE_LIMITED):
            raise OnntrackRateLimitError(
                f"Onntrack blokkeert inloggen tijdelijk (code {code}): {data.get('msg')}"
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

    def _user_id(self) -> int:
        """Lees het account-ID uit de JWT-claim 'accountId' van het token."""
        try:
            payload = str(self._token).split(".")[1]
            claims = json.loads(
                base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4))
            )
            return int(claims["accountId"])
        except (IndexError, KeyError, TypeError, ValueError) as err:
            raise OnntrackError("Geen account-ID in het token") from err

    async def get_devices(self) -> list[dict[str, str]]:
        """Geef alle trackers van het account als [{'imei', 'name'}].

        Keten zoals de website: token -> userId -> groepen (orgId) -> apparaten.
        """
        if self._token is None:
            await self.login()
        user = {"userId": self._user_id(), "userType": USER_TYPE_END_USER}

        stats = await self._post(
            API_STATISTICS,
            {**user, "type": "NORMAL", "keyword": "", "isNewMcType": "0"},
        )
        if stats.get("code") not in (CODE_SUCCESS, CODE_ALT_SUCCESS):
            raise OnntrackError(f"API-fout (code {stats.get('code')}): {stats.get('msg')}")
        org_ids = list(((stats.get("data") or {}).get("groupStatisMap") or {}))

        devices: list[dict[str, str]] = []
        for org_id in org_ids:
            data = await self._post(
                API_DEVICE_LIST,
                {
                    **user,
                    "orgId": org_id,
                    "imei": "",
                    "startRow": "0",
                    "siftType": "",
                    "sortType": "",
                    "sortRule": "",
                    "isNewMcType": "0",
                    "videoEntry": "",
                    "type": "NORMAL",
                    "searchStatus": "ALL",
                },
            )
            if data.get("code") not in (CODE_SUCCESS, CODE_ALT_SUCCESS):
                raise OnntrackError(f"API-fout (code {data.get('code')}): {data.get('msg')}")
            for dev in data.get("data") or []:
                if isinstance(dev, dict) and dev.get("imei"):
                    imei = str(dev["imei"])
                    devices.append(
                        {"imei": imei, "name": str(dev.get("deviceName") or imei)}
                    )
        return devices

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

