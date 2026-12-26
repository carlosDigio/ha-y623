"""Status, network, usage and SD card sensors."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from homeassistant.components.sensor import (
    RestoreSensor,
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
    EntityCategory,
    UnitOfInformation,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .coordinator import Y623ConfigEntry, Y623Coordinator
from .entity import Y623Entity

DIAG = EntityCategory.DIAGNOSTIC
MEASURE = SensorStateClass.MEASUREMENT


def _stamp(seconds: int) -> datetime | None:
    return datetime.fromtimestamp(seconds, timezone.utc) if seconds else None


def _ago(seconds: float) -> datetime | None:
    return dt_util.utcnow() - timedelta(seconds=seconds) if seconds >= 0 else None


def _used_pct(sd: dict) -> float | None:
    if not sd["total_mb"]:
        return None
    return round(100 * (sd["total_mb"] - sd["free_mb"]) / sd["total_mb"], 1)


def _span_hours(sd: dict) -> float | None:
    if not sd["oldest"] or not sd["newest"]:
        return None
    return round((sd["newest"] - sd["oldest"]) / 3600, 1)


@dataclass(frozen=True, kw_only=True)
class Y623SensorDescription(SensorEntityDescription):
    value: Callable[[dict, Y623Coordinator], Any]


def _size(key: str, value, **kwargs) -> Y623SensorDescription:
    return Y623SensorDescription(
        key=key,
        device_class=SensorDeviceClass.DATA_SIZE,
        native_unit_of_measurement=UnitOfInformation.MEBIBYTES,
        suggested_unit_of_measurement=UnitOfInformation.GIBIBYTES,
        suggested_display_precision=1,
        value=value,
        **kwargs,
    )


def _traffic(key: str, field: str) -> Y623SensorDescription:
    return Y623SensorDescription(
        key=key,
        device_class=SensorDeviceClass.DATA_SIZE,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfInformation.BYTES,
        suggested_unit_of_measurement=UnitOfInformation.MEGABYTES,
        suggested_display_precision=1,
        entity_category=DIAG,
        value=lambda d, c: d["wg"][field],
    )


def _plain(key: str, value, **kwargs) -> Y623SensorDescription:
    kwargs.setdefault("entity_category", DIAG)
    return Y623SensorDescription(key=key, value=value, **kwargs)


def _time(key: str, value, **kwargs) -> Y623SensorDescription:
    return _plain(key, value, device_class=SensorDeviceClass.TIMESTAMP, **kwargs)


SENSORS = (
    Y623SensorDescription(
        key="health",
        device_class=SensorDeviceClass.ENUM,
        options=["ok", "error", "privacy", "warning"],
        value=lambda d, c: d["health"],
    ),
    _time("last_boot", lambda d, c: _ago(d["uptime"])),
    _time("handshake", lambda d, c: _ago(d["wg"]["handshake_age"])),
    _plain("latency", lambda d, c: c.latency_ms, state_class=MEASURE,
           device_class=SensorDeviceClass.DURATION,
           native_unit_of_measurement=UnitOfTime.MILLISECONDS),
    _plain("wifi", lambda d, c: d["wifi_dbm"] or None, state_class=MEASURE,
           device_class=SensorDeviceClass.SIGNAL_STRENGTH,
           native_unit_of_measurement=SIGNAL_STRENGTH_DECIBELS_MILLIWATT),
    _plain("cpu", lambda d, c: d["cpu"] if d["cpu"] >= 0 else None,
           state_class=MEASURE, native_unit_of_measurement=PERCENTAGE),
    _plain("memory", lambda d, c: d["mem_available_kib"], state_class=MEASURE,
           device_class=SensorDeviceClass.DATA_SIZE,
           native_unit_of_measurement=UnitOfInformation.KIBIBYTES,
           suggested_unit_of_measurement=UnitOfInformation.MEBIBYTES,
           suggested_display_precision=1),
    _plain("temperature", lambda d, c: d["temp_c"] if d["temp_c"] > -999 else None,
           state_class=MEASURE, device_class=SensorDeviceClass.TEMPERATURE,
           native_unit_of_measurement=UnitOfTemperature.CELSIUS),
    _plain("ip", lambda d, c: d["ip"] or None),
    _plain("vpn_ip", lambda d, c: d["vpn_ip"] or None),
    _plain("fps_now", lambda d, c: d["fps"], state_class=MEASURE,
           native_unit_of_measurement="fps"),
    _plain("skipped", lambda d, c: d["skipped"],
           state_class=SensorStateClass.TOTAL_INCREASING),
    _plain("clients", lambda d, c: d["clients"], state_class=MEASURE),
    _plain("firmware", lambda d, c: d["firmware"]),
    _traffic("vpn_rx", "rx"),
    _traffic("vpn_tx", "tx"),
    _size("sd_total", lambda d, c: d["sd"]["total_mb"] or None, entity_category=DIAG),
    _size("sd_free", lambda d, c: d["sd"]["free_mb"] if d["sd"]["mounted"] else None),
    _size("sd_used", lambda d, c: d["sd"]["total_mb"] - d["sd"]["free_mb"]
          if d["sd"]["mounted"] else None),
    _plain("sd_used_pct", lambda d, c: _used_pct(d["sd"]), state_class=MEASURE,
           native_unit_of_measurement=PERCENTAGE),
    _plain("segments", lambda d, c: d["sd"]["segments"], state_class=MEASURE),
    _time("last_segment", lambda d, c: _stamp(d["sd"]["newest"])),
    _time("oldest_recording", lambda d, c: _stamp(d["sd"]["oldest"])),
    _plain("history", lambda d, c: _span_hours(d["sd"]),
           device_class=SensorDeviceClass.DURATION,
           native_unit_of_measurement=UnitOfTime.HOURS),
    _plain("write_errors", lambda d, c: d["sd"]["errors"],
           state_class=SensorStateClass.TOTAL_INCREASING),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: Y623ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        [Y623Sensor(coordinator, d) for d in SENSORS]
        + [Y623MonthlyUsage(coordinator), Y623SilencedUntil(coordinator)]
    )


class Y623Sensor(Y623Entity, SensorEntity):
    entity_description: Y623SensorDescription

    def __init__(
        self, coordinator: Y623Coordinator, description: Y623SensorDescription
    ) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description
        self._last_time: datetime | None = None

    @property
    def native_value(self) -> Any:
        value = self.entity_description.value(self.coordinator.data, self.coordinator)
        if isinstance(value, datetime):
            # "now minus age" jitters by a second or two on every poll
            if self._last_time and abs(value - self._last_time) < timedelta(seconds=90):
                return self._last_time
            self._last_time = value.replace(microsecond=0)
            return self._last_time
        return value


class Y623MonthlyUsage(Y623Entity, RestoreSensor):
    """VPN traffic (both directions) since the first day of the month."""

    _attr_device_class = SensorDeviceClass.DATA_SIZE
    _attr_native_unit_of_measurement = UnitOfInformation.BYTES
    _attr_suggested_unit_of_measurement = UnitOfInformation.GIGABYTES
    _attr_suggested_display_precision = 2

    def __init__(self, coordinator: Y623Coordinator) -> None:
        super().__init__(coordinator, "monthly_usage")
        self._total = 0
        self._last: int | None = None
        self._month = dt_util.now().strftime("%Y-%m")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (state := await self.async_get_last_state()) is not None:
            attrs = state.attributes
            if attrs.get("month") == self._month:
                self._total = int(attrs.get("total_bytes", 0))
            self._last = attrs.get("counter")
        self._accumulate()

    def _accumulate(self) -> None:
        wg = self.coordinator.data["wg"]
        counter = wg["rx"] + wg["tx"]
        month = dt_util.now().strftime("%Y-%m")
        if month != self._month:
            self._month, self._total = month, 0
        if self._last is not None:
            # a smaller counter means the camera or the tunnel restarted
            self._total += counter - self._last if counter >= self._last else counter
        self._last = counter

    @callback
    def _handle_coordinator_update(self) -> None:
        if self.coordinator.last_update_success:
            self._accumulate()
        self.async_write_ha_state()

    @property
    def native_value(self) -> int:
        return self._total

    @property
    def extra_state_attributes(self) -> dict:
        return {"month": self._month, "total_bytes": self._total, "counter": self._last}


class Y623SilencedUntil(Y623Entity, SensorEntity):
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, coordinator: Y623Coordinator) -> None:
        super().__init__(coordinator, "silenced_until")

    @property
    def native_value(self) -> datetime | None:
        until = self.coordinator.silenced_until
        return until if until and until > dt_util.utcnow() else None
