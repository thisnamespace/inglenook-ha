"""Reads what a thing is from Home Assistant, and everything inside it. It only looks."""
from __future__ import annotations

from homeassistant.components.climate import ClimateEntityFeature as ClimateCan
from homeassistant.const import UnitOfTemperature
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import entity_registry as er

from .covers import MAY_MOVE
from .groups import parts_of
from .scene_rules import Seen

_DEEPEST = 5  # groups in groups


def seen(hass: HomeAssistant, entity_id: str, deep: int = _DEEPEST) -> Seen | None:
    state, entry = hass.states.get(entity_id), er.async_get(hass).async_get(entity_id)
    if state is None or deep < 0:
        return None
    parts = parts_of(state)
    names = [each for each in entry.aliases if isinstance(each, str)] if entry else []
    if state.domain == "switch":  # its own name for itself may say what it works
        names += [each for each in (entry and entry.original_name, entity_id.partition(".")[2].replace("_", " ")) if each]
    if relay := bool(entry and entry.platform == "switch_as_x"):
        names += _behind(hass, entry)
    return Seen(
        state.domain, state.name, tuple(names),
        shows=state.attributes.get("device_class"),
        made_as=entry.original_device_class if entry else None,
        heats=_heats(hass, state),
        relay=relay,
        by_a_way_in=state.domain == "switch" and _by_a_way_in(hass, entry),
        parts=None if parts is None else tuple(seen(hass, part, deep - 1) for part in parts),
    )


def _by_a_way_in(hass: HomeAssistant, entry: er.RegistryEntry | None) -> bool:
    """The switch on a garage door opener is often one thing with the door."""
    if entry is None or entry.device_id is None:
        return False
    beside = er.async_entries_for_device(er.async_get(hass), entry.device_id, include_disabled_entities=True)
    return any(
        each.domain in ("lock", "alarm_control_panel", "siren", "valve")
        or each.domain == "cover" and (each.device_class or each.original_device_class) not in MAY_MOVE
        for each in beside
    )


def _behind(hass: HomeAssistant, entry: er.RegistryEntry) -> list[str]:
    """What the switch behind it is called. Somebody may have renamed only the light."""
    registry, made = er.async_get(hass), hass.config_entries.async_get_entry(entry.config_entry_id or "")
    its = er.async_resolve_entity_id(registry, made.options.get("entity_id", "")) if made else None
    if its is None:
        return ["a door, for all anybody can tell"]
    there, state = registry.async_get(its), hass.states.get(its)
    called = [state and state.name, there and there.name, there and there.original_name, its.partition(".")[2].replace("_", " ")]
    return [each for each in called if isinstance(each, str)]


def _heats(hass: HomeAssistant, state: State) -> bool:
    """The limits are in Celsius, so a home that isn't has no heating here."""
    return (
        state.domain == "climate"
        and hass.config.units.temperature_unit == UnitOfTemperature.CELSIUS
        and bool(ClimateCan.TARGET_TEMPERATURE & (state.attributes.get("supported_features") or 0))
        and bool({"heat", "auto", "heat_cool"} & set(state.attributes.get("hvac_modes") or ()))
    )
