"""Select entities for BYD seat heating."""

from __future__ import annotations

import logging
import time as _time
from dataclasses import dataclass

from homeassistant.components.select import SelectEntity, SelectEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from .pybyd_china.models.vehicle import Vehicle

from .const import DOMAIN
from .coordinator import BydDataUpdateCoordinator
from .entity import BydVehicleEntity
from .remote import (
    SEAT_HEAT_OPTIONS,
    build_seat_climate_params,
    seat_heat_command_level,
    seat_heat_option,
)

_LOGGER = logging.getLogger(__name__)

_OPTIMISTIC_TTL = 30.0


@dataclass(frozen=True, kw_only=True)
class BydSeatHeatDescription(SelectEntityDescription):
    """座椅加热档位选择。"""

    state_attr: str
    param_key: str


SEAT_HEAT_DESCRIPTIONS: tuple[BydSeatHeatDescription, ...] = (
    BydSeatHeatDescription(
        key="main_seat_heat",
        icon="mdi:car-seat-heater",
        state_attr="main_seat_heat_state",
        param_key="mainHeat",
    ),
    BydSeatHeatDescription(
        key="copilot_seat_heat",
        icon="mdi:car-seat-heater",
        state_attr="copilot_seat_heat_state",
        param_key="copilotHeat",
    ),
    BydSeatHeatDescription(
        key="lr_seat_heat",
        icon="mdi:car-seat-heater",
        state_attr="lr_seat_heat_state",
        param_key="lrSeatHeatState",
    ),
    BydSeatHeatDescription(
        key="rr_seat_heat",
        icon="mdi:car-seat-heater",
        state_attr="rr_seat_heat_state",
        param_key="rrSeatHeatState",
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    data = hass.data[DOMAIN][entry.entry_id]
    coordinators: dict[str, BydDataUpdateCoordinator] = data["coordinators"]

    entities: list[SelectEntity] = []
    for vin, coordinator in coordinators.items():
        vehicle = coordinator.vehicle
        for description in SEAT_HEAT_DESCRIPTIONS:
            entities.append(BydSeatHeatSelect(coordinator, vin, vehicle, description))

    async_add_entities(entities)


class BydSeatHeatSelect(BydVehicleEntity, SelectEntity):
    """通过 VENTILATIONHEATING 控制单个座椅加热档位。"""

    _attr_has_entity_name = True
    _attr_options = list(SEAT_HEAT_OPTIONS)
    entity_description: BydSeatHeatDescription

    def __init__(
        self,
        coordinator: BydDataUpdateCoordinator,
        vin: str,
        vehicle: Vehicle,
        description: BydSeatHeatDescription,
    ) -> None:
        self._vin = vin
        self._vehicle = vehicle
        self.entity_description = description
        self._attr_translation_key = description.key
        self._attr_unique_id = f"{vin}_select_{description.key}"
        super().__init__(coordinator)
        self._optimistic_option: str | None = None
        self._optimistic_until: float = 0.0

    def _is_optimistic_valid(self) -> bool:
        return _time.time() < self._optimistic_until

    def _cloud_option(self) -> str | None:
        snap = self._snapshot()
        hvac = getattr(snap, "hvac", None) if snap is not None else None
        realtime = getattr(snap, "realtime", None) if snap is not None else None
        return seat_heat_option(hvac, realtime, self.entity_description.state_attr)

    @property
    def current_option(self) -> str | None:
        if self._is_optimistic_valid() and self._optimistic_option is not None:
            return self._optimistic_option
        return self._cloud_option()

    async def async_select_option(self, option: str) -> None:
        self._optimistic_option = option
        self._optimistic_until = _time.time() + _OPTIMISTIC_TTL
        self.async_write_ha_state()
        snap = self._snapshot()
        hvac = getattr(snap, "hvac", None) if snap is not None else None
        realtime = getattr(snap, "realtime", None) if snap is not None else None
        params = build_seat_climate_params(
            hvac,
            realtime,
            seat_overrides={
                self.entity_description.param_key: seat_heat_command_level(option),
            },
        )
        try:
            await self.coordinator.execute_control("VENTILATIONHEATING", params)
        except Exception as exc:
            self._optimistic_option = None
            self._optimistic_until = 0.0
            _LOGGER.error("Seat heat %s failed: %s", self.entity_description.key, exc)
            raise
