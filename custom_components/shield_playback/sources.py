"""Zusatzinfos aus anderen Integrationen: Jellyfin und AV-Receiver."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant.components.media_player import DOMAIN as MEDIA_PLAYER_DOMAIN
from homeassistant.core import HomeAssistant, State, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.selector import (
    BooleanSelector,
    EntitySelector,
    EntitySelectorConfig,
)

from .const import (
    CONF_JELLYFIN_EXCLUDED,
    CONF_JELLYFIN_PLAYERS,
    CONF_RECEIVER,
    CONF_USE_JELLYFIN,
    CONF_USE_RECEIVER,
)

JELLYFIN = "jellyfin"
DENON = "denonavr"


@callback
def find_players(hass: HomeAssistant) -> list[str]:
    """Jellyfin-Player mit "Shield" im Namen suchen.

    Gesucht wird in der Registry, damit auch Player gefunden werden, die gerade
    nichts abspielen und deshalb nicht verfügbar sind.
    """
    devices = dr.async_get(hass)
    found = []
    for entry in er.async_get(hass).entities.values():
        if (
            entry.platform != JELLYFIN
            or entry.domain != MEDIA_PLAYER_DOMAIN
            or entry.disabled
        ):
            continue
        names = [entry.entity_id, entry.name, entry.original_name]
        if entry.device_id and (device := devices.async_get(entry.device_id)):
            names += [device.name, device.name_by_user]
        if any("shield" in name.lower() for name in names if isinstance(name, str)):
            found.append(entry.entity_id)
    return sorted(found)


@callback
def find_receiver(hass: HomeAssistant) -> str | None:
    """Hauptzone eines Denon- oder Marantz-Receivers suchen."""
    zones = [
        entry
        for entry in er.async_get(hass).entities.values()
        if entry.platform == DENON
        and entry.domain == MEDIA_PLAYER_DOMAIN
        and not entry.disabled
    ]
    main = [e.entity_id for e in zones if str(e.unique_id).endswith("-Main")]
    return min(main or [e.entity_id for e in zones], default=None)


@callback
def effective_options(
    hass: HomeAssistant, options: Mapping[str, Any]
) -> dict[str, Any]:
    """Gespeicherte Einstellungen, sonst die Automatik."""
    if CONF_USE_JELLYFIN in options:
        use_jellyfin = options[CONF_USE_JELLYFIN]
        # Jellyfin legt für neue Sitzungen neue Player an. Die kommen dazu,
        # abgewählte bleiben draußen.
        excluded = options.get(CONF_JELLYFIN_EXCLUDED, [])
        players = list(options.get(CONF_JELLYFIN_PLAYERS, []))
        players += [
            player
            for player in find_players(hass)
            if player not in players and player not in excluded
        ]
    else:
        players = find_players(hass)
        use_jellyfin = bool(players)
    if CONF_USE_RECEIVER in options:
        use_receiver = options[CONF_USE_RECEIVER]
        receiver = options.get(CONF_RECEIVER)
    else:
        receiver = find_receiver(hass)
        use_receiver = receiver is not None
    result = {
        CONF_USE_JELLYFIN: use_jellyfin,
        CONF_JELLYFIN_PLAYERS: players,
        CONF_USE_RECEIVER: use_receiver,
    }
    if receiver:
        result[CONF_RECEIVER] = receiver
    return result


@callback
def active_receiver(hass: HomeAssistant, options: Mapping[str, Any]) -> str | None:
    """Receiver, der genutzt werden soll. None, wenn er aus ist."""
    current = effective_options(hass, options)
    return current.get(CONF_RECEIVER) if current[CONF_USE_RECEIVER] else None


@callback
def active_players(hass: HomeAssistant, options: Mapping[str, Any]) -> list[str]:
    """Player, die genutzt werden sollen. Leer, wenn Jellyfin aus ist."""
    current = effective_options(hass, options)
    return current[CONF_JELLYFIN_PLAYERS] if current[CONF_USE_JELLYFIN] else []


@callback
def current_session(hass: HomeAssistant, players: list[str]) -> State | None:
    """Der Player, der gerade läuft oder pausiert ist."""
    states = [
        state
        for player in players
        if (state := hass.states.get(player)) and state.state in ("playing", "paused")
    ]
    return max(states, key=lambda state: state.last_updated, default=None)


OPTIONS_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_USE_JELLYFIN, default=False): BooleanSelector(),
        vol.Optional(CONF_JELLYFIN_PLAYERS): EntitySelector(
            EntitySelectorConfig(
                domain=MEDIA_PLAYER_DOMAIN, integration=JELLYFIN, multiple=True
            )
        ),
        vol.Required(CONF_USE_RECEIVER, default=False): BooleanSelector(),
        vol.Optional(CONF_RECEIVER): EntitySelector(
            EntitySelectorConfig(
                filter=[
                    {"domain": MEDIA_PLAYER_DOMAIN, "integration": DENON},
                    {"domain": MEDIA_PLAYER_DOMAIN, "device_class": "receiver"},
                ]
            )
        ),
    }
)


@callback
def options_to_save(hass: HomeAssistant, user_input: dict[str, Any]) -> dict[str, Any]:
    """Eingaben ergänzen um gefundene Player, die abgewählt wurden."""
    selected = user_input.get(CONF_JELLYFIN_PLAYERS, [])
    excluded = [player for player in find_players(hass) if player not in selected]
    return {**user_input, CONF_JELLYFIN_EXCLUDED: excluded}


def check_options(user_input: dict[str, Any]) -> dict[str, str]:
    """Eingeschaltet, aber nichts ausgewählt?"""
    errors = {}
    if user_input[CONF_USE_JELLYFIN] and not user_input.get(CONF_JELLYFIN_PLAYERS):
        errors[CONF_JELLYFIN_PLAYERS] = "no_player"
    if user_input[CONF_USE_RECEIVER] and not user_input.get(CONF_RECEIVER):
        errors[CONF_RECEIVER] = "no_receiver"
    return errors
