"""Tests voor de Onntrack config flow, reauth en options flow."""
from __future__ import annotations

from unittest.mock import patch

import pytest
from homeassistant import config_entries
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.onntrack.api import (
    OnntrackAuthError,
    OnntrackError,
    OnntrackRateLimitError,
)
from custom_components.onntrack.const import CONF_IMEI, CONF_VEHICLE_TYPE, DOMAIN

LOGIN = "custom_components.onntrack.config_flow.OnntrackApi.login"
DEVICES = "custom_components.onntrack.config_flow.OnntrackApi.get_devices"
SETUP = "custom_components.onntrack.async_setup_entry"
IMEI = "123456789082798"
USER_INPUT = {CONF_USERNAME: " user@example.com ", CONF_PASSWORD: "geheim"}
TWO_DEVICES = [
    {"imei": IMEI, "name": "Motor"},
    {"imei": "999999999911111", "name": "Auto"},
]


async def _login_step(hass: HomeAssistant, devices) -> dict:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    kwargs = {"side_effect": devices} if isinstance(devices, Exception) else {
        "return_value": devices
    }
    with patch(LOGIN, return_value=None), patch(DEVICES, **kwargs):
        return await hass.config_entries.flow.async_configure(
            result["flow_id"], USER_INPUT
        )


async def test_user_flow_pick_device_from_list(hass: HomeAssistant) -> None:
    result = await _login_step(hass, TWO_DEVICES)
    assert result["step_id"] == "device"

    with patch(SETUP, return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_IMEI: IMEI}
        )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Motor"
    assert result["data"] == {
        CONF_USERNAME: "user@example.com",  # gestript
        CONF_PASSWORD: "geheim",
        CONF_IMEI: IMEI,
    }
    assert result["result"].unique_id == IMEI


async def test_device_list_hides_configured_trackers(hass: HomeAssistant) -> None:
    MockConfigEntry(domain=DOMAIN, unique_id=IMEI).add_to_hass(hass)
    result = await _login_step(hass, TWO_DEVICES)
    assert result["step_id"] == "device"
    flow = hass.config_entries.flow._progress[result["flow_id"]]
    assert list(flow._devices) == ["999999999911111"]


async def test_all_trackers_configured_aborts(hass: HomeAssistant) -> None:
    MockConfigEntry(domain=DOMAIN, unique_id=IMEI).add_to_hass(hass)
    result = await _login_step(hass, [{"imei": IMEI, "name": "Motor"}])
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_fallback_to_manual_imei(hass: HomeAssistant) -> None:
    result = await _login_step(hass, OnntrackError("lijst kapot"))
    assert result["step_id"] == "imei"

    with patch(SETUP, return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_IMEI: f" {IMEI} "}
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Onntrack 82798"
    assert result["data"][CONF_IMEI] == IMEI


async def test_empty_list_falls_back_to_manual_imei(hass: HomeAssistant) -> None:
    result = await _login_step(hass, [])
    assert result["step_id"] == "imei"


@pytest.mark.parametrize(
    ("side_effect", "error"),
    [
        (OnntrackAuthError("fout"), "invalid_auth"),
        (OnntrackRateLimitError("blokkade"), "rate_limited"),
        (OnntrackError("weg"), "cannot_connect"),
        (RuntimeError("onverwacht"), "cannot_connect"),
    ],
)
async def test_user_flow_errors(
    hass: HomeAssistant, side_effect: Exception, error: str
) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    with patch(LOGIN, side_effect=side_effect):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], USER_INPUT
        )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": error}


async def test_manual_imei_already_configured(hass: HomeAssistant) -> None:
    MockConfigEntry(domain=DOMAIN, unique_id=IMEI).add_to_hass(hass)
    result = await _login_step(hass, OnntrackError("lijst kapot"))
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_IMEI: IMEI}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_reauth_updates_password(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="123456789082798",
        data={
            CONF_USERNAME: "user@example.com",
            CONF_PASSWORD: "oud",
            CONF_IMEI: "123456789082798",
        },
    )
    entry.add_to_hass(hass)

    result = await entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"

    with patch(LOGIN, return_value=None), patch(
        "custom_components.onntrack.async_setup_entry", return_value=True
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_PASSWORD: "nieuw"}
        )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data[CONF_PASSWORD] == "nieuw"


async def test_reauth_wrong_password_shows_error(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="123456789082798",
        data={
            CONF_USERNAME: "user@example.com",
            CONF_PASSWORD: "oud",
            CONF_IMEI: "123456789082798",
        },
    )
    entry.add_to_hass(hass)
    result = await entry.start_reauth_flow(hass)
    with patch(LOGIN, side_effect=OnntrackAuthError("fout")):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_PASSWORD: "fout"}
        )
    assert result["errors"] == {"base": "invalid_auth"}
    assert entry.data[CONF_PASSWORD] == "oud"


async def test_options_flow_vehicle_type(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(domain=DOMAIN, unique_id="123456789082798")
    entry.add_to_hass(hass)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM

    with patch("custom_components.onntrack.async_setup_entry", return_value=True):
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {CONF_VEHICLE_TYPE: "motorbike"}
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options == {CONF_VEHICLE_TYPE: "motorbike"}
