"""Tests voor setup, entiteiten, adaptief pollen en blokkade-afhandeling."""
from __future__ import annotations

from datetime import timedelta
from unittest.mock import patch

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.onntrack.api import OnntrackAuthError, OnntrackRateLimitError
from custom_components.onntrack.const import CONF_IMEI, DOMAIN

MONITOR = "custom_components.onntrack.coordinator.OnntrackApi.get_monitor_info"


def _sections(status: str, acc: str = "0", positioning: str = "GPS") -> list:
    return [
        {
            "modeleName": "basic",
            "monitorBaseVOS": [
                {
                    "key": "status",
                    "value": [
                        {"key": "status", "value": status},
                        {"key": "acc", "value": acc},
                    ],
                },
                {"key": "speed", "value": [{"key": "speed", "value": "58"}]},
            ],
        },
        {
            "modeleName": "gpsDevice",
            "monitorBaseVOS": [{"key": "positioningType", "value": positioning}],
        },
        {
            "modeleName": "latestPosition",
            "monitorBaseVOS": [
                {
                    "key": "latlng",
                    "value": [{"key": "source_latlng", "value": "51.83,4.31"}],
                }
            ],
        },
    ]


def _entry(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="123456789082798",
        data={
            CONF_USERNAME: "user@example.com",
            CONF_PASSWORD: "geheim",
            CONF_IMEI: "123456789082798",
        },
    )
    entry.add_to_hass(hass)
    return entry


async def _setup(hass: HomeAssistant, sections: list) -> MockConfigEntry:
    entry = _entry(hass)
    with patch(MONITOR, return_value=sections):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    return entry


def _state(hass: HomeAssistant, domain: str, unique_id: str):
    from homeassistant.helpers import entity_registry as er

    entity_id = er.async_get(hass).async_get_entity_id(domain, DOMAIN, unique_id)
    assert entity_id, f"geen entiteit voor {unique_id}"
    return hass.states.get(entity_id)


async def test_parked_offline(hass: HomeAssistant) -> None:
    entry = await _setup(hass, _sections("OFFLINE"))
    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data.update_interval == timedelta(seconds=600)
    assert _state(hass, "binary_sensor", "123456789082798_online").state == "off"
    assert float(_state(hass, "sensor", "123456789082798_speed").state) == 0


async def test_moving(hass: HomeAssistant) -> None:
    entry = await _setup(hass, _sections("MOVE", acc="1", positioning="LBS"))
    assert entry.runtime_data.update_interval == timedelta(seconds=30)
    assert _state(hass, "binary_sensor", "123456789082798_online").state == "on"
    assert float(_state(hass, "sensor", "123456789082798_speed").state) == 58
    tracker = _state(hass, "device_tracker", "123456789082798_tracker")
    assert tracker.attributes["gps_accuracy"] == 1500


async def test_rate_limit_retries_without_reauth(hass: HomeAssistant) -> None:
    entry = _entry(hass)
    with patch(MONITOR, side_effect=OnntrackRateLimitError("blokkade")):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert not list(hass.config_entries.flow.async_progress_by_handler(DOMAIN))


async def test_auth_error_starts_reauth(hass: HomeAssistant) -> None:
    entry = _entry(hass)
    with patch(MONITOR, side_effect=OnntrackAuthError("fout")):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_ERROR
    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert flows and flows[0]["context"]["source"] == "reauth"
