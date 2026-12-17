"""Sensor platform for Marco Vacuum."""

from __future__ import annotations

from datetime import time, timedelta
from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_track_time_change
from homeassistant.util import dt as dt_util

from . import _map_catalog
from .const import CONF_VACUUM, DOMAIN


def _tomorrow_map(schedules: list[dict[str, Any]]) -> int | None:
    """Return the map from the earliest enabled schedule planned for tomorrow."""
    tomorrow_weekday = (dt_util.now().date() + timedelta(days=1)).weekday()
    candidates: list[tuple[time, int, int]] = []

    for index, schedule in enumerate(schedules):
        if not isinstance(schedule, dict) or schedule.get("enabled") is not True:
            continue

        days = schedule.get("days", [])
        if not isinstance(days, list):
            continue
        try:
            scheduled_days = {int(day) for day in days}
            map_id = int(schedule["map_id"])
            scheduled_time = time.fromisoformat(str(schedule["time"]))
        except (KeyError, TypeError, ValueError):
            continue

        if tomorrow_weekday in scheduled_days:
            # The list index provides a deterministic tie-breaker for schedules
            # configured for the same time.
            candidates.append((scheduled_time, index, map_id))

    if not candidates:
        return None

    return min(candidates)[2]


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the Marco Vacuum sensor."""
    runtime = hass.data[DOMAIN][entry.entry_id]
    vacuum_object_id = runtime["vacuum_entity"].split(".", 1)[1]
    target_entity_id = f"sensor.marco_vacuum_data_{vacuum_object_id}"
    registry = er.async_get(hass)
    unique_id = f"{entry.data[CONF_VACUUM]}_groups"
    current_entity_id = registry.async_get_entity_id("sensor", DOMAIN, unique_id)
    if current_entity_id and current_entity_id != target_entity_id and registry.async_get(target_entity_id) is None:
        registry.async_update_entity(current_entity_id, new_entity_id=target_entity_id)

    sensor = MarcoVacuumSensor(hass, entry, runtime)
    runtime["sensor"] = sensor
    async_add_entities([sensor])

    @callback
    def refresh_tomorrow_map(_now) -> None:
        """Refresh the planned map when the local calendar day changes."""
        sensor.async_write_ha_state()

    entry.async_on_unload(
        async_track_time_change(
            hass, refresh_tomorrow_map, hour=0, minute=0, second=0
        )
    )


class MarcoVacuumSensor(SensorEntity):
    """Expose the current map/room catalog and saved groups."""

    _attr_has_entity_name = False
    _attr_icon = "mdi:robot-vacuum"

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, runtime: dict[str, Any]) -> None:
        self.hass = hass
        self._entry = entry
        self._runtime = runtime
        vacuum_object_id = runtime["vacuum_entity"].split(".", 1)[1]
        self._attr_name = f"Marco Vacuum Data {vacuum_object_id.replace('_', ' ').title()}"
        self._attr_unique_id = f"{entry.data[CONF_VACUUM]}_groups"

    @property
    def native_value(self) -> int:
        """Return the number of saved groups."""
        return len(self._runtime["groups"])

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return maps, rooms, saved groups and tomorrow's planned map."""
        vacuum_state = self.hass.states.get(self._runtime["vacuum_entity"])
        return {
            "vacuum_entity": self._runtime["vacuum_entity"],
            "maps": _map_catalog(vacuum_state),
            "groups": self._runtime["groups"],
            "schedules": self._runtime.get("schedules", []),
            "tomorrow_map": _tomorrow_map(self._runtime.get("schedules", [])),
            "daily_history": self._runtime.get("daily_history", []),
            "daily_history_date": self._runtime.get("daily_history_date"),
            "daily_history_updated": self._runtime.get("daily_history_updated"),
            "daily_history_error": self._runtime.get("daily_history_error"),
        }
