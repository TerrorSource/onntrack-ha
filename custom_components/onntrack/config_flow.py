"""Config flow voor Onntrack integratie."""
from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntry, ConfigFlowResult
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
)

from .api import (
    OnntrackApi,
    OnntrackAuthError,
    OnntrackError,
    OnntrackRateLimitError,
)
from .const import (
    CONF_IMEI,
    CONF_VEHICLE_TYPE,
    DEFAULT_VEHICLE_TYPE,
    DOMAIN,
    VEHICLE_TYPES,
)

_LOGGER = logging.getLogger(__name__)

STEP_USER_DATA_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_USERNAME): str,
        vol.Required(CONF_PASSWORD): str,
    }
)

STEP_IMEI_DATA_SCHEMA = vol.Schema({vol.Required(CONF_IMEI): str})

STEP_REAUTH_DATA_SCHEMA = vol.Schema({vol.Required(CONF_PASSWORD): str})


class OnntrackConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Verwerk een config flow voor Onntrack."""

    VERSION = 1

    def __init__(self) -> None:
        """Bewaar inloggegevens en apparaten tussen de stappen."""
        self._username = ""
        self._password = ""
        self._devices: dict[str, str] = {}  # imei -> naam

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: ConfigEntry,
    ) -> OnntrackOptionsFlow:
        """Geef de options flow terug."""
        return OnntrackOptionsFlow()

    async def _async_login(
        self, username: str, password: str
    ) -> tuple[OnntrackApi | None, str | None]:
        """Probeer in te loggen; geeft (api, None) of (None, error-key)."""
        api = OnntrackApi(async_get_clientsession(self.hass), username, password)
        try:
            await api.login()
        except OnntrackAuthError:
            return None, "invalid_auth"
        except OnntrackRateLimitError:
            return None, "rate_limited"
        except OnntrackError:
            return None, "cannot_connect"
        except Exception:  # noqa: BLE001
            return None, "cannot_connect"
        return api, None

    async def _async_validate_login(self, username: str, password: str) -> str | None:
        """Probeer in te loggen; geeft een error-key terug of None bij succes."""
        return (await self._async_login(username, password))[1]

    def _create_entry(self, imei: str) -> ConfigFlowResult:
        """Maak de config entry voor één tracker."""
        return self.async_create_entry(
            title=self._devices.get(imei, f"Onntrack {imei[-5:]}"),
            data={
                CONF_USERNAME: self._username,
                CONF_PASSWORD: self._password,
                CONF_IMEI: imei,
            },
        )

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Stap 1: inloggen; daarna tracker kiezen of IMEI invullen."""
        errors: dict[str, str] = {}

        if user_input is not None:
            self._username = user_input[CONF_USERNAME].strip()
            self._password = user_input[CONF_PASSWORD]
            api, error = await self._async_login(self._username, self._password)
            if error:
                errors["base"] = error
            else:
                try:
                    devices = await api.get_devices()
                except Exception:  # noqa: BLE001
                    # Ander accounttype of API-wijziging: val terug op invoerveld
                    _LOGGER.debug("Apparatenlijst ophalen mislukt", exc_info=True)
                    return await self.async_step_imei()
                configured = self._async_current_ids(include_ignore=False)
                self._devices = {
                    d["imei"]: d["name"]
                    for d in devices
                    if d["imei"] not in configured
                }
                if self._devices:
                    return await self.async_step_device()
                if devices:
                    return self.async_abort(reason="already_configured")
                return await self.async_step_imei()

        return self.async_show_form(
            step_id="user",
            data_schema=STEP_USER_DATA_SCHEMA,
            errors=errors,
        )

    async def async_step_device(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Stap 2: kies een tracker uit het account."""
        if user_input is not None:
            imei = user_input[CONF_IMEI]
            await self.async_set_unique_id(imei)
            self._abort_if_unique_id_configured()
            return self._create_entry(imei)

        options = [
            SelectOptionDict(value=imei, label=f"{name} (…{imei[-5:]})")
            for imei, name in self._devices.items()
        ]
        return self.async_show_form(
            step_id="device",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_IMEI): SelectSelector(
                        SelectSelectorConfig(options=options)
                    )
                }
            ),
        )

    async def async_step_imei(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Terugval: IMEI handmatig invullen."""
        if user_input is not None:
            imei = user_input[CONF_IMEI].strip()
            await self.async_set_unique_id(imei)
            self._abort_if_unique_id_configured()
            return self._create_entry(imei)

        return self.async_show_form(step_id="imei", data_schema=STEP_IMEI_DATA_SCHEMA)

    async def async_step_reauth(
        self, entry_data: dict[str, Any]
    ) -> ConfigFlowResult:
        """Start herauthenticatie bij verlopen of gewijzigde inloggegevens."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Vraag het nieuwe wachtwoord en werk de bestaande entry bij."""
        errors: dict[str, str] = {}
        entry = self._get_reauth_entry()

        if user_input is not None:
            password = user_input[CONF_PASSWORD]
            error = await self._async_validate_login(
                entry.data[CONF_USERNAME], password
            )
            if error:
                errors["base"] = error
            else:
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_PASSWORD: password}
                )

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=STEP_REAUTH_DATA_SCHEMA,
            description_placeholders={"username": entry.data[CONF_USERNAME]},
            errors=errors,
        )


class OnntrackOptionsFlow(config_entries.OptionsFlow):
    """Opties voor een bestaande Onntrack entry."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Toon en verwerk het optieformulier."""
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        options = self.config_entry.options
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_VEHICLE_TYPE,
                    default=options.get(CONF_VEHICLE_TYPE, DEFAULT_VEHICLE_TYPE),
                ): SelectSelector(
                    SelectSelectorConfig(
                        options=VEHICLE_TYPES,
                        translation_key="vehicle_type",
                    )
                ),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
