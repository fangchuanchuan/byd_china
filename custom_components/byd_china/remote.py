"""Helpers for BYD remote-control entities.

Kept free of Home Assistant imports so tests can load this module.
"""

from __future__ import annotations

from typing import Any

from .pybyd_china.models.realtime import (
    DoorOpenState,
    SeatHeatVentState,
    StearingWheelHeat,
    WindowState,
)

SIDE_WINDOW_ATTRS: tuple[str, ...] = (
    "left_front_window",
    "right_front_window",
    "left_rear_window",
    "right_rear_window",
)

# DiLink DOWNWINDOW 取值：5=打开，2=关闭，0=不操作
WINDOW_PARAM_OPEN = "5"
WINDOW_PARAM_CLOSE = "2"
WINDOW_PARAM_HOLD = "0"

SEAT_PARAM_ATTRS: tuple[tuple[str, str], ...] = (
    ("main_seat_heat_state", "mainHeat"),
    ("main_seat_ventilation_state", "mainVentilation"),
    ("copilot_seat_heat_state", "copilotHeat"),
    ("copilot_seat_ventilation_state", "copilotVentilation"),
    ("lr_seat_heat_state", "lrSeatHeatState"),
    ("lr_seat_ventilation_state", "lrSeatVentilationState"),
    ("rr_seat_heat_state", "rrSeatHeatState"),
    ("rr_seat_ventilation_state", "rrSeatVentilationState"),
)

SEAT_HEAT_OPTION_OFF = "off"
SEAT_HEAT_OPTION_LOW = "low"
SEAT_HEAT_OPTION_HIGH = "high"
SEAT_HEAT_OPTIONS: tuple[str, ...] = (
    SEAT_HEAT_OPTION_OFF,
    SEAT_HEAT_OPTION_LOW,
    SEAT_HEAT_OPTION_HIGH,
)

_SEAT_STATE_TO_OPTION: dict[int, str] = {
    int(SeatHeatVentState.OFF): SEAT_HEAT_OPTION_OFF,
    int(SeatHeatVentState.LOW): SEAT_HEAT_OPTION_LOW,
    int(SeatHeatVentState.HIGH): SEAT_HEAT_OPTION_HIGH,
}

_SEAT_OPTION_TO_COMMAND: dict[str, int] = {
    SEAT_HEAT_OPTION_OFF: int(SeatHeatVentState.OFF.to_command_level()),
    SEAT_HEAT_OPTION_LOW: int(SeatHeatVentState.LOW.to_command_level()),
    SEAT_HEAT_OPTION_HIGH: int(SeatHeatVentState.HIGH.to_command_level()),
}


def _enum_int(value: Any) -> int | None:
    if value is None:
        return None
    raw = getattr(value, "value", value)
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def windows_are_closed(realtime: Any | None) -> bool | None:
    """Return True when all known side windows are closed."""
    if realtime is None:
        return None
    known: list[bool] = []
    for attr in SIDE_WINDOW_ATTRS:
        state = getattr(realtime, attr, None)
        if state is None:
            continue
        if state == WindowState.OPEN or _enum_int(state) == int(WindowState.OPEN):
            return False
        if state == WindowState.CLOSED or _enum_int(state) == int(WindowState.CLOSED):
            known.append(True)
    return True if known else None


def trunk_is_closed(realtime: Any | None) -> bool | None:
    """Return True when the trunk lid is closed."""
    if realtime is None:
        return None
    state = getattr(realtime, "trunk_lid", None)
    if state is None:
        return None
    if state == DoorOpenState.OPEN or _enum_int(state) == int(DoorOpenState.OPEN):
        return False
    if state == DoorOpenState.CLOSED or _enum_int(state) == int(DoorOpenState.CLOSED):
        return True
    return None


def build_window_params(*, open_windows: bool, include_sunroof: bool = False) -> dict[str, str]:
    """构造 DOWNWINDOW 的 controlParamsMap。

    官方 App 开窗走 commandType=DOWNWINDOW，而不是 OPENWINDOW。
    侧窗默认全开/全关；天窗和遮阳帘默认保持不变。
    """
    value = WINDOW_PARAM_OPEN if open_windows else WINDOW_PARAM_CLOSE
    sunroof = value if include_sunroof else WINDOW_PARAM_HOLD
    return {
        "downWindowsZq": value,
        "downWindowsYq": value,
        "downWindowsZh": value,
        "downWindowsYh": value,
        "downWindowsTc": sunroof,
        "downWindowsZyl": sunroof,
    }


def _pick_attr(hvac: Any | None, realtime: Any | None, attr: str) -> Any | None:
    for source in (hvac, realtime):
        if source is None:
            continue
        value = getattr(source, attr, None)
        if value is not None:
            return value
    return None


def _seat_command_level(value: Any) -> int:
    if value is None:
        return 0
    if hasattr(value, "to_command_level"):
        try:
            return int(value.to_command_level())
        except (TypeError, ValueError):
            return 0
    raw = _enum_int(value)
    if raw is None:
        return 0
    try:
        return int(SeatHeatVentState(raw).to_command_level())
    except ValueError:
        return 0


def _wheel_command_level(value: Any) -> int:
    if value is None:
        return int(StearingWheelHeat.OFF.to_command_level())
    if hasattr(value, "to_command_level"):
        try:
            return int(value.to_command_level())
        except (TypeError, ValueError):
            return int(StearingWheelHeat.OFF.to_command_level())
    raw = _enum_int(value)
    if raw is None:
        return int(StearingWheelHeat.OFF.to_command_level())
    try:
        return int(StearingWheelHeat(raw).to_command_level())
    except ValueError:
        return int(StearingWheelHeat.OFF.to_command_level())


def seat_heat_option(
    hvac: Any | None = None,
    realtime: Any | None = None,
    attr: str = "main_seat_heat_state",
) -> str | None:
    """把座椅加热状态映射成 off/low/high。"""
    raw = _enum_int(_pick_attr(hvac, realtime, attr))
    if raw is None:
        return None
    return _SEAT_STATE_TO_OPTION.get(raw)


def seat_heat_command_level(option: str) -> int:
    """把 HA 选项转成 VENTILATIONHEATING 指令档位。"""
    try:
        return _SEAT_OPTION_TO_COMMAND[option]
    except KeyError as exc:
        raise ValueError(f"Unsupported seat heat option: {option}") from exc


def build_seat_climate_params(
    hvac: Any | None = None,
    realtime: Any | None = None,
    *,
    steering_on: bool | None = None,
    seat_overrides: dict[str, int] | None = None,
) -> dict[str, Any]:
    """Build VENTILATIONHEATING controlParamsMap payload."""
    params: dict[str, Any] = {
        "remoteMode": 1,
        "chairType": "5",
    }
    for attr, key in SEAT_PARAM_ATTRS:
        params[key] = _seat_command_level(_pick_attr(hvac, realtime, attr))
    if steering_on is True:
        params["steeringWheelHeatState"] = int(StearingWheelHeat.ON.to_command_level())
    elif steering_on is False:
        params["steeringWheelHeatState"] = int(StearingWheelHeat.OFF.to_command_level())
    else:
        params["steeringWheelHeatState"] = _wheel_command_level(
            _pick_attr(hvac, realtime, "steering_wheel_heat_state")
        )
    if seat_overrides:
        params.update(seat_overrides)
    return params


def build_battery_heat_params(on: bool) -> dict[str, int]:
    """Build BATTERYHEAT controlParamsMap payload."""
    return {"batteryHeatSwitch": 1 if on else 0}


def infer_hvac_mode(is_on: bool, interior: float | None, target: float | None) -> str:
    """Return HA HVAC mode name for Bemfa-friendly climate reporting."""
    if not is_on:
        return "off"
    if interior is not None and target is not None:
        if target > interior + 1:
            return "heat"
        if target < interior - 1:
            return "cool"
    return "cool"
