"""Link a phone: whose it is, a square code to scan, then a yes. In Settings, Devices and
services, where only an administrator can go, beside the children's stickers. Each phone that's
linked is listed there by name. Reconfigure chooses what it may work, and deleting it there
takes it back."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import HomeAssistant, callback
from homeassistant.data_entry_flow import section
from homeassistant.helpers import area_registry as ar, issue_registry as ir
from homeassistant.helpers.selector import (
    AreaSelector,
    AreaSelectorConfig,
    BooleanSelector,
    EntitySelector,
    EntitySelectorConfig,
    QrCodeSelector,
    QrCodeSelectorConfig,
    QrErrorCorrectionLevel,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)

from .const import (
    CONF_PHONE_ADULT,
    CONF_PHONE_KINDS,
    CONF_PHONE_NAME,
    CONF_PHONE_PERSON,
    CONF_PHONE_THINGS,
    CONF_PHONES_ON,
    CONF_PHONES_SPOKEN,
    CONF_PHONES_TAKE_DOWN,
    CONF_PHONES_WHO_COUNTS,
    DOMAIN,
    PHONE,
)
from .groups import room_of
from .home_link import AUTOMATIONS, BLIND, EXTRAS, HEATING, LIGHT, MUSIC, SCENE
from .home_link_door import RESTORED, Link, Offer, async_addresses, childrens_names, is_private
from .link_shared import LINK
from .names import everyone
from .phone_pins import every_label
from .planner import shown

_CODE, _ADDRESS = "code", "address"
KINDS = (LIGHT, MUSIC, HEATING, BLIND, SCENE, AUTOMATIONS, *EXTRAS)


def phones_form(hass: HomeAssistant, kept: Mapping[str, Any]) -> section:
    """With the pictures phones have pinned, while there are any. Ticking one takes it down, and
    isn't kept as a setting."""
    up = every_label(hass)
    return section(
        vol.Schema(
            {
                vol.Required(CONF_PHONES_ON, default=kept.get(CONF_PHONES_ON, False)): BooleanSelector(),
                vol.Optional(CONF_PHONES_SPOKEN, default=kept.get(CONF_PHONES_SPOKEN, [])): AreaSelector(AreaSelectorConfig(multiple=True)),
                vol.Optional(CONF_PHONES_WHO_COUNTS, default=kept.get(CONF_PHONES_WHO_COUNTS, [])): EntitySelector(EntitySelectorConfig(domain="person", multiple=True)),
                **({vol.Optional(CONF_PHONES_TAKE_DOWN, default=[]): SelectSelector(
                    SelectSelectorConfig(options=[SelectOptionDict(value=its, label=label) for its, label in up.items()], multiple=True, mode=SelectSelectorMode.LIST)
                )} if up else {}),
            }
        ),
        {"collapsed": True},
    )


def _people(hass: HomeAssistant, entry: config_entries.ConfigEntry) -> list[str]:
    linked = [each.data[CONF_PHONE_PERSON] for each in entry.subentries.values() if each.subentry_type == PHONE]
    return list({name.casefold(): name for name in [*everyone(hass, entry.options), *linked]}.values())


class PhoneFlow(config_entries.ConfigSubentryFlow):
    """Nothing is linked until somebody says yes. The code is in this page, and the page may have
    crossed the network where somebody can read it. So whoever used the code is only waiting
    until the owner has looked at the phone in their hand."""

    _offer: Offer | None = None

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> config_entries.SubentryFlowResult:
        entry, link = self._get_entry(), self._link()
        if link is None:
            return self.async_abort(reason="phones_off")
        if not (there := await async_addresses(self.hass)):
            return self.async_abort(reason="no_address")
        errors: dict[str, str] = {}
        given = user_input or {}
        if user_input is not None:
            person, adult = shown(user_input[CONF_PHONE_PERSON], 30), user_input[CONF_PHONE_ADULT]
            if not person:
                errors[CONF_PHONE_PERSON] = "no_name"
            elif adult and person.casefold() in childrens_names(entry):
                errors[CONF_PHONE_ADULT] = "a_child"
            else:
                address = user_input.get(_ADDRESS, there[0])
                away = next((each for each in there if is_private(each)), None)
                offer = await link.async_offer(person, adult, address, None if is_private(address) else away)
                if isinstance(offer, str):
                    return self.async_abort(reason=offer)
                self._offer = offer
                return await self.async_step_scan()
        fields: dict[Any, Any] = {
            vol.Required(CONF_PHONE_PERSON, default=given.get(CONF_PHONE_PERSON, vol.UNDEFINED)): SelectSelector(
                SelectSelectorConfig(options=_people(self.hass, entry), custom_value=True, mode=SelectSelectorMode.DROPDOWN)
            ),
            vol.Required(CONF_PHONE_ADULT, default=given.get(CONF_PHONE_ADULT, False)): BooleanSelector(),
        }
        if len(there) > 1:
            fields[vol.Required(_ADDRESS, default=given.get(_ADDRESS, there[0]))] = SelectSelector(SelectSelectorConfig(options=there, mode=SelectSelectorMode.LIST))
        return self.async_show_form(step_id="user", errors=errors, data_schema=vol.Schema(fields))

    async def async_step_scan(self, user_input: dict[str, Any] | None = None) -> config_entries.SubentryFlowResult:
        offer = self._offer
        if offer is None or not offer.is_open():
            return self.async_abort(reason="too_late")
        if offer.phone is not None:
            return await self.async_step_asked()
        return self.async_show_form(
            step_id="scan",
            errors={"base": "not_yet"} if user_input is not None else {},
            description_placeholders={CONF_PHONE_PERSON: offer.person, _CODE: offer.text},
            data_schema=vol.Schema(
                {vol.Optional(_CODE): QrCodeSelector(QrCodeSelectorConfig(data=offer.text, scale=5, error_correction_level=QrErrorCorrectionLevel.LOW))}
            ),
        )

    async def async_step_asked(self, user_input: dict[str, Any] | None = None) -> config_entries.SubentryFlowResult:
        offer, link = self._offer, self._link()
        if offer is None or link is None or offer.phone is None:
            return self.async_abort(reason="too_late")
        return self.async_show_menu(
            step_id="asked", menu_options=["yes", "no"],
            description_placeholders={CONF_PHONE_NAME: offer.name, CONF_PHONE_PERSON: offer.person, "home": link.home_name},
        )

    async def async_step_yes(self, user_input: dict[str, Any] | None = None) -> config_entries.SubentryFlowResult:
        link, offer = self._link(), self._offer
        if link is None or offer is None or not await link.async_yes(offer):
            return self.async_abort(reason="too_late")
        about = {CONF_PHONE_NAME: offer.name, CONF_PHONE_PERSON: offer.person}
        return self.async_abort(reason="linked" if offer.adult else "linked_child", description_placeholders=about)

    async def async_step_no(self, user_input: dict[str, Any] | None = None) -> config_entries.SubentryFlowResult:
        self.async_remove()
        return self.async_abort(reason="not_linked")

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> config_entries.SubentryFlowResult:
        """What this phone may work. Nothing, until something's ticked."""
        from .home_control import choices, ticked, ticks

        entry, its = self._get_entry(), self._get_reconfigure_subentry()
        about = {CONF_PHONE_NAME: its.data[CONF_PHONE_NAME], CONF_PHONE_PERSON: its.data[CONF_PHONE_PERSON]}
        if its.data.get(CONF_PHONE_ADULT) is not True or its.data[CONF_PHONE_PERSON].casefold() in childrens_names(entry):
            return self.async_abort(reason="a_childs", description_placeholders=about)
        if (link := self._link()) is None:
            return self.async_abort(reason="phones_off")
        there = choices(self.hass)
        if user_input is not None:
            may = {
                CONF_PHONE_KINDS: [kind for kind in KINDS if kind in user_input.get(CONF_PHONE_KINDS, ())],
                CONF_PHONE_THINGS: ticks(self.hass, [each for each, _name, _kind in there if each in user_input.get(CONF_PHONE_THINGS, ())]),
            }
            await link.async_looked_at(its.unique_id)
            ir.async_delete_issue(self.hass, DOMAIN, RESTORED)
            return self.async_update_and_abort(entry, its, data={**its.data, **may})
        now = ticked(self.hass, its.data.get(CONF_PHONE_THINGS) or {})
        fields: dict[Any, Any] = {
            vol.Optional(CONF_PHONE_KINDS, default=list(its.data.get(CONF_PHONE_KINDS, ()))): SelectSelector(
                SelectSelectorConfig(options=list(KINDS), multiple=True, mode=SelectSelectorMode.LIST, translation_key="phone_kinds")
            )
        }
        if there:
            fields[vol.Optional(CONF_PHONE_THINGS, default=[each for each, _name, _kind in there if each in now])] = SelectSelector(
                SelectSelectorConfig(options=[SelectOptionDict(value=each, label=label) for each, label in self._labels(there).items()], multiple=True, mode=SelectSelectorMode.LIST)
            )
        return self.async_show_form(step_id="reconfigure", description_placeholders=about, data_schema=vol.Schema(fields))

    def _labels(self, there: list[tuple[str, str, str]]) -> dict[str, str]:
        """Two front doors in different rooms have to look different here."""
        areas = ar.async_get(self.hass)
        rooms = {each: area.name for each, _name, _kind in there if (room := room_of(self.hass, each)) and (area := areas.async_get_area(room))}
        return {each: f"{name}, {rooms[each]}" if each in rooms else name for each, name, _kind in there}

    def _link(self) -> Link | None:
        return self.hass.data.get(LINK)

    @callback
    def async_remove(self) -> None:
        """The window's been closed, or the answer was no. The code stops working."""
        if self._offer and (link := self._link()):
            link.close_offer(self._offer)
