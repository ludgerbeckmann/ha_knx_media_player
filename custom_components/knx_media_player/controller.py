"""Controller: verbindet KNX-Gruppenadressen mit einem Media Player.

Setzt auf der offiziellen KNX-Integration auf (Dienste `knx.event_register` und
`knx.send`, Ereignis `knx_event`); es wird keine eigene Busverbindung aufgebaut.
Der Media Player wird nur über die Standarddienste von `media_player` gesteuert,
funktioniert also mit Sonos, Music Assistant und jeder anderen Integration.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
import logging
from typing import Any

from homeassistant.components import media_source
from homeassistant.components.media_player.browse_media import async_process_play_media_url
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_PLAYING, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import (
    async_call_later,
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    ACT_MUTE_SET,
    ACT_REPEAT_SET,
    ACT_SHUFFLE_SET,
    ACT_NEXT,
    ACT_PAUSE,
    ACT_PLAY,
    ACT_PLAY_PAUSE,
    ACT_PLAY_CONTENT,
    ACT_SCENE_TOGGLE,
    ACT_UNGROUP,
    ACT_PREVIOUS,
    ACT_STOP,
    ACT_VOLUME_DIM,
    ACT_VOLUME_DOWN,
    ACT_VOLUME_SET,
    ACT_VOLUME_UP,
    CONF_ADDR_MUTE,
    CONF_ADDR_NEXT_PREV,
    CONF_ADDR_PLAY_PAUSE,
    CONF_ADDR_REPEAT,
    CONF_ADDR_SHUFFLE,
    CONF_ADDR_SCENE,
    CONF_ADDR_STOP,
    CONF_ADDR_TOGGLE,
    CONF_ADDR_VOLUME,
    CONF_ADDR_VOLUME_DIM,
    CONF_ADDR_VOLUME_STEP,
    CONF_IDLE_TEXT,
    CONF_MAX_VOLUME,
    CONF_MEDIA_URIS,
    CONF_PLAYER,
    CONF_START_MEDIA,
    CONF_START_MEDIA_TYPE,
    CONF_START_SOURCE,
    CONF_START_STATION,
    CONF_STATION_URIS,
    CONF_START_UNGROUP,
    CONF_START_VOLUME,
    CONF_STATUS_ALBUM,
    CONF_STATUS_ARTIST,
    CONF_STATUS_MUTED,
    CONF_STATUS_NEXT_TITLE,
    CONF_STATUS_REPEAT,
    CONF_STATUS_SHUFFLE,
    CONF_STATUS_PAUSED,
    CONF_STATUS_PLAYING,
    CONF_STATUS_SOURCE,
    CONF_STATUS_TITLE,
    CONF_STATUS_VOLUME,
    CONF_PAUSE_MODE,
    CONF_STOP_INSTEAD,
    CONF_TOGGLE_TRIGGER,
    CONF_VOLUME_STEP,
    DEFAULT_MAX_VOLUME,
    START_CHECK_SECONDS,
    DEFAULT_VOLUME_STEP,
    DOMAIN,
    MEDIA_TYPE_AUTO,
    PAUSE_AUTO,
    PAUSE_MODES,
    PAUSE_PAUSE,
    PAUSE_STOP,
    PLAY_MEDIA_AUTO_TYPE,
    DPT_DIMMING,
    DPT_PERCENT,
    DPT_SCENE,
    DPT_SWITCH,
    K_ACTION,
    K_ADDRESS,
    K_DPT,
    K_ID,
    K_IDLE_TEXT,
    K_MEDIA,
    K_MEDIA_TYPE,
    K_SCENE,
    K_SOURCE,
    K_SCENE_NO,
    K_SOURCE_NAME,
    K_STEPS,
    K_STATION,
    K_VOLUME,
    K_WHEN,
    SCENE_COUNT,
    SRC_ALBUM,
    SRC_ARTIST,
    SRC_MUTED,
    SRC_NEXT_TITLE,
    SRC_REPEAT,
    SRC_SHUFFLE,
    SRC_PAUSED,
    SRC_PLAYING,
    SRC_SOURCE,
    SRC_TITLE,
    SRC_VOLUME,
    TEXT_SOURCES,
    TOGGLE_ANY,
    WHEN_ANY,
    WHEN_OFF,
    WHEN_ON,
    scene_key,
    signal_update,
)
from .helpers import KIND_MUSIC_ASSISTANT, KIND_SONOS, match_source, player_kind
from .knx_codec import (
    decode_dimming,
    decode_percent,
    decode_scene,
    decode_switch,
    normalize_ga,
    truncate_text,
)
from .stations import STATIONS

_LOGGER = logging.getLogger(__name__)

STORE_VERSION = 1
KNX_DOMAIN = "knx"
KNX_EVENT = "knx_event"
KNX_RELOADED_EVENT = "event_knx_reloaded"
REREGISTER_INTERVAL = timedelta(minutes=5)
_UNKNOWN = (STATE_UNAVAILABLE, STATE_UNKNOWN)
QUEUE_TIMEOUT = 10  # Sekunden für die Abfrage der Warteschlange (nächster Titel)
# Befehle, die dem Telegrammwert folgen (1 = ein, 0 = aus) und deshalb keine Bedingung haben
_VALUE_ACTIONS = (ACT_MUTE_SET, ACT_SHUFFLE_SET, ACT_REPEAT_SET)
SONOS_RADIO_PREFIX = "x-rincon-mp3radio://"  # Sonos spielt die Adresse als Radio-Stream

# KNX-Datentyp der Rückmeldung je Quelle (Kennung für `knx.send`)
_STATUS_DPT = {
    SRC_PLAYING: "1.001",
    SRC_PAUSED: "1.001",
    SRC_MUTED: "1.001",
    SRC_VOLUME: "5.001",
    SRC_TITLE: "16.001",
    SRC_ARTIST: "16.001",
    SRC_ALBUM: "16.001",
    SRC_SOURCE: "16.001",
    SRC_SHUFFLE: "1.001",
    SRC_REPEAT: "1.001",
    SRC_NEXT_TITLE: "16.001",
}

# Feste Felder -> Befehle: (Feld, Datentyp, [(Aktion, Bedingung)])
_FIELD_COMMANDS: list[tuple[str, str, list[tuple[str, str | None]]]] = [
    (CONF_ADDR_PLAY_PAUSE, DPT_SWITCH, [(ACT_PLAY, WHEN_ON), (ACT_PAUSE, WHEN_OFF)]),
    (CONF_ADDR_NEXT_PREV, DPT_SWITCH, [(ACT_NEXT, WHEN_ON), (ACT_PREVIOUS, WHEN_OFF)]),
    (CONF_ADDR_STOP, DPT_SWITCH, [(ACT_STOP, WHEN_ON)]),
    (CONF_ADDR_TOGGLE, DPT_SWITCH, [(ACT_PLAY_PAUSE, WHEN_ON)]),
    (CONF_ADDR_VOLUME, DPT_PERCENT, [(ACT_VOLUME_SET, None)]),
    (CONF_ADDR_VOLUME_STEP, DPT_SWITCH, [(ACT_VOLUME_UP, WHEN_ON), (ACT_VOLUME_DOWN, WHEN_OFF)]),
    (CONF_ADDR_VOLUME_DIM, DPT_DIMMING, [(ACT_VOLUME_DIM, None)]),
    (CONF_ADDR_MUTE, DPT_SWITCH, [(ACT_MUTE_SET, None)]),
    (CONF_ADDR_SHUFFLE, DPT_SWITCH, [(ACT_SHUFFLE_SET, None)]),
    (CONF_ADDR_REPEAT, DPT_SWITCH, [(ACT_REPEAT_SET, None)]),
]

# Feste Felder -> Rückmeldungen
_FIELD_STATUS = [
    (CONF_STATUS_PLAYING, SRC_PLAYING),
    (CONF_STATUS_PAUSED, SRC_PAUSED),
    (CONF_STATUS_VOLUME, SRC_VOLUME),
    (CONF_STATUS_MUTED, SRC_MUTED),
    (CONF_STATUS_TITLE, SRC_TITLE),
    (CONF_STATUS_ARTIST, SRC_ARTIST),
    (CONF_STATUS_ALBUM, SRC_ALBUM),
    (CONF_STATUS_SOURCE, SRC_SOURCE),
    (CONF_STATUS_SHUFFLE, SRC_SHUFFLE),
    (CONF_STATUS_REPEAT, SRC_REPEAT),
    (CONF_STATUS_NEXT_TITLE, SRC_NEXT_TITLE),
]

# Attribut des Media Players je Textquelle
_TEXT_ATTRIBUTE = {
    SRC_TITLE: "media_title",
    SRC_ARTIST: "media_artist",
    SRC_ALBUM: "media_album_name",
    SRC_SOURCE: "source",
}


def build_commands(get: Any) -> list[dict[str, Any]]:
    """Befehle aus den Feldern der Konfigurationsseite.

    Jede Adresse ergibt einen oder zwei Befehle (z. B. Play/Pause: 1 = Wiedergabe, 0 = Pause).
    Eine Szene mit Quelle und/oder Lautstärke ergibt Befehle auf der Szenenadresse (17.001)
    und, falls gesetzt, auf der eigenen 1-Bit-Adresse, dort mit „0 = Pause“."""
    commands: list[dict[str, Any]] = []
    toggle_any = get(CONF_TOGGLE_TRIGGER) == TOGGLE_ANY
    for field, dpt, actions in _FIELD_COMMANDS:
        if not get(field):
            continue
        for action, when in actions:
            command: dict[str, Any] = {
                K_ID: f"{field}:{action}",
                K_ADDRESS: get(field),
                K_DPT: dpt,
                K_ACTION: action,
            }
            if field == CONF_ADDR_TOGGLE and toggle_any:
                when = WHEN_ANY
            if when:
                command[K_WHEN] = when
            commands.append(command)
    for number in range(1, SCENE_COUNT + 1):
        station = get(scene_key(number, "station"))
        source = get(scene_key(number, "source"))
        media = get(scene_key(number, "media"))
        volume = get(scene_key(number, "volume"))
        bit_address = get(scene_key(number, "address"))
        bit_toggles_on_any = False
        triggers = []
        if get(CONF_ADDR_SCENE):
            triggers.append((get(CONF_ADDR_SCENE), DPT_SCENE))
        if bit_address:
            triggers.append((bit_address, DPT_SWITCH))
        for address, dpt in triggers:
            base: dict[str, Any] = {K_ADDRESS: address, K_DPT: dpt}
            if dpt == DPT_SCENE:
                base[K_SCENE] = number
            else:
                base[K_WHEN] = WHEN_ON
            steps: list[dict[str, Any]] = []
            # Gruppe zuerst verlassen, damit Lautstärke und Inhalt nur diesen Player betreffen
            # (je Szene oder allgemein über den Haken der Wiedergabeoption)
            if (get(scene_key(number, "ungroup")) or get(CONF_START_UNGROUP)) and (
                volume is not None or source or media or station
            ):
                steps.append(
                    {**base, K_ID: f"scene_{number}:{dpt}:ungroup", K_ACTION: ACT_UNGROUP}
                )
            # Lautstärke zuerst, damit die Quelle nicht kurz mit der alten Lautstärke startet
            if volume is not None:
                steps.append(
                    {**base, K_ID: f"scene_{number}:{dpt}:vol", K_ACTION: ACT_VOLUME_SET,
                     K_VOLUME: float(volume)}
                )
            # Ein Befehl mit allem, was gesetzt ist. Vorrang und Ersatz: Quelle (Sonos-Favorit), dann Medium
            # (Music-Assistant-Bibliothek), dann Sender; siehe `_async_play_content`.
            if source or media or station:
                steps.append(
                    {**base, K_ID: f"scene_{number}:{dpt}:content", K_ACTION: ACT_PLAY_CONTENT,
                     K_SCENE_NO: number, K_SOURCE_NAME: source, K_MEDIA: media,
                     K_MEDIA_TYPE: get(scene_key(number, "media_type"), MEDIA_TYPE_AUTO),
                     K_STATION: station}
                )
            if dpt == DPT_SWITCH and get(scene_key(number, "toggle")) and steps:
                # Umschalten: ein Befehl mit allen Schritten; läuft diese Szene schon, pausiert er
                if toggle_any:
                    base = {**base, K_WHEN: WHEN_ANY}
                    bit_toggles_on_any = True
                commands.append(
                    {**base, K_ID: f"scene_{number}:{dpt}:toggle", K_ACTION: ACT_SCENE_TOGGLE,
                     K_SCENE_NO: number, K_STEPS: steps}
                )
            else:
                commands.extend(steps)
        if bit_address and not bit_toggles_on_any:
            commands.append(
                {K_ID: f"scene_{number}:off", K_ADDRESS: bit_address, K_DPT: DPT_SWITCH,
                 K_ACTION: ACT_PAUSE, K_WHEN: WHEN_OFF}
            )
    return commands


def build_status(get: Any) -> list[dict[str, Any]]:
    """Rückmeldungen aus den Feldern der Konfigurationsseite."""
    statuses = []
    for field, source in _FIELD_STATUS:
        if get(field):
            status = {K_ID: field, K_SOURCE: source, K_ADDRESS: get(field)}
            if source in TEXT_SOURCES:
                status[K_IDLE_TEXT] = get(CONF_IDLE_TEXT) or ""
            statuses.append(status)
    return statuses


class KnxMediaPlayerController:
    """Verbindet KNX-Gruppenadressen mit einem Media Player."""

    model = "KNX Media Player"

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.enabled = True
        self.last_command: dict[str, Any] | None = None
        self._active_scene: int | None = None  # zuletzt gestartete Szene (für „Umschalten“)
        self._started = False  # der laufende Befehl hat einen Start ausgelöst (für die Prüfung danach)
        self._last_content: str | None = None  # womit zuletzt gestartet wurde (für die Warnung)
        self._start_check: CALLBACK_TYPE | None = None
        self.player: str = entry.data[CONF_PLAYER]
        self._settings: dict[str, Any] = {**entry.data, **entry.options}
        self._store = Store(hass, STORE_VERSION, f"{DOMAIN}.{entry.entry_id}")
        self._unsubs: list[CALLBACK_TYPE] = []
        self._commands_by_ga: dict[str, list[dict[str, Any]]] = {}
        self._status_by_ga: dict[str, list[dict[str, Any]]] = {}
        self._last_sent: dict[str, Any] = {}
        self._knx_available = False
        self._next_title: str | None = None  # None = noch nicht abgefragt
        self._next_title_key: tuple | None = None
        self._next_title_lock = asyncio.Lock()

    # --- Hilfen ------------------------------------------------------------

    def _get(self, key: str, default: Any = None) -> Any:
        value = self._settings.get(key)
        return default if value is None else value

    @property
    def _max_volume(self) -> float:
        return float(self._get(CONF_MAX_VOLUME, DEFAULT_MAX_VOLUME))

    @property
    def _volume_step(self) -> float:
        return float(self._get(CONF_VOLUME_STEP, DEFAULT_VOLUME_STEP))

    def _notify(self) -> None:
        async_dispatcher_send(self.hass, signal_update(self.entry.entry_id))

    async def _async_save(self) -> None:
        await self._store.async_save(
            {"enabled": self.enabled, "last_command": self.last_command}
        )
        self._notify()

    def _player_state(self):
        state = self.hass.states.get(self.player)
        if state is None or state.state in _UNKNOWN:
            return None
        return state

    # --- Lebenszyklus --------------------------------------------------------

    async def async_start(self) -> None:
        stored = await self._store.async_load() or {}
        self.enabled = bool(stored.get("enabled", True))
        self.last_command = stored.get("last_command")

        for command in build_commands(self._get):
            if ga := normalize_ga(command.get(K_ADDRESS)):
                self._commands_by_ga.setdefault(ga, []).append(command)
        for status in build_status(self._get):
            if ga := normalize_ga(status.get(K_ADDRESS)):
                self._status_by_ga.setdefault(ga, []).append(status)

        self._unsubs.append(self.hass.bus.async_listen(KNX_EVENT, self._on_knx_event))
        self._unsubs.append(
            self.hass.bus.async_listen(KNX_RELOADED_EVENT, self._on_knx_reloaded)
        )
        self._unsubs.append(
            async_track_state_change_event(self.hass, [self.player], self._on_player_change)
        )
        self._unsubs.append(
            async_track_time_interval(
                self.hass, self._on_reregister_interval, REREGISTER_INTERVAL
            )
        )
        await self._async_register()
        await self._async_refresh_next_title()

    def async_stop(self) -> None:
        self._cancel_start_check()
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()

    async def async_remove_data(self) -> None:
        await self._store.async_remove()

    async def async_set_enabled(self, enabled: bool) -> None:
        self.enabled = enabled
        await self._async_save()
        if enabled:
            await self._async_send_status(force=True)

    # --- Dienstaufrufe ---------------------------------------------------------

    async def _async_call(
        self, domain: str, service: str, data: dict[str, Any], *, quiet: bool = False
    ) -> Exception | None:
        """Dienst aufrufen; ein Fehler darf die übrige Verarbeitung nicht stoppen.

        Gibt None bei Erfolg zurück, sonst den Fehler. Mit `quiet` meldet der Aufrufer ihn selbst
        (z. B. beim Wechsel auf einen Ersatz), hier steht er nur im Debug-Protokoll."""
        _LOGGER.debug("%s: Aufruf %s.%s %s", self.entry.title, domain, service, data)
        try:
            await self.hass.services.async_call(domain, service, data, blocking=True)
        except Exception as err:  # noqa: BLE001
            if quiet:
                _LOGGER.debug("Aufruf von %s.%s fehlgeschlagen", domain, service, exc_info=True)
            else:
                _LOGGER.exception("Aufruf von %s.%s fehlgeschlagen", domain, service)
            return err
        return None

    async def _async_player_call(
        self, service: str, *, quiet: bool = False, **data: Any
    ) -> Exception | None:
        return await self._async_call(
            "media_player", service, {"entity_id": self.player, **data}, quiet=quiet
        )

    # --- KNX-Anbindung ---------------------------------------------------------

    async def _async_register(self) -> None:
        """Gruppenadressen bei der KNX-Integration anmelden (idempotent).

        Die Anmeldung gilt nur zur Laufzeit und geht beim Neuladen der
        KNX-Integration verloren, daher wird sie regelmäßig wiederholt.
        """
        if not self.hass.services.has_service(KNX_DOMAIN, "event_register"):
            self._knx_available = False
            return
        addresses = sorted({*self._commands_by_ga, *self._status_by_ga})
        if addresses:
            await self._async_call(KNX_DOMAIN, "event_register", {"address": addresses})
        if not self._knx_available:
            self._knx_available = True
            await self._async_send_status(force=True)

    async def _on_knx_reloaded(self, event: Event) -> None:
        self._knx_available = False
        await self._async_register()

    async def _on_reregister_interval(self, _now: datetime) -> None:
        await self._async_register()

    async def _async_knx_send(
        self, address: str, payload: Any, dpt: str, *, response: bool = False
    ) -> None:
        if not self.hass.services.has_service(KNX_DOMAIN, "send"):
            return
        data: dict[str, Any] = {"address": address, "payload": payload, "type": dpt}
        if response:
            data["response"] = True
        await self._async_call(KNX_DOMAIN, "send", data)

    # --- Befehle (KNX -> Media Player) -----------------------------------------

    async def _on_knx_event(self, event: Event) -> None:
        data = event.data
        # Ausgehende Telegramme (auch unsere eigenen Rückmeldungen) nie auswerten
        if data.get("direction") != "Incoming":
            return
        ga = normalize_ga(data.get("destination"))
        if ga is None:
            return
        telegram_type = data.get("telegramtype")
        if telegram_type == "GroupValueRead":
            await self._async_answer_read(ga)
            return
        if telegram_type != "GroupValueWrite" or not self.enabled:
            return
        for command in self._commands_by_ga.get(ga, []):
            await self._async_run_command(command, data.get("data"))

    @staticmethod
    def _decode(command: dict[str, Any], raw: Any) -> tuple[Any, bool] | None:
        """Rohdaten dekodieren und Bedingung prüfen: (Wert, erfüllt) oder None."""
        dpt = command.get(K_DPT)
        if dpt == DPT_SWITCH:
            value = decode_switch(raw)
            if value is None:
                return None
            # Stumm, Zufall und Wiederholen folgen dem Telegrammwert, haben also keine Bedingung
            when = (
                WHEN_ANY
                if command.get(K_ACTION) in _VALUE_ACTIONS
                else command.get(K_WHEN, WHEN_ON)
            )
            ok = (
                when == WHEN_ANY
                or (when == WHEN_ON and value)
                or (when == WHEN_OFF and not value)
            )
            return value, bool(ok)
        if dpt == DPT_PERCENT:
            value = decode_percent(raw)
            return (None, False) if value is None else (value, True)
        if dpt == DPT_SCENE:
            value = decode_scene(raw)
            if value is None:
                return None
            return value, value == int(command.get(K_SCENE, 0))
        if dpt == DPT_DIMMING:
            dim = decode_dimming(raw)
            if dim is None:
                return None
            increase, step = dim
            return increase, step != 0  # Schrittcode 0 = Stopp
        return None

    async def _async_run_command(self, command: dict[str, Any], raw: Any) -> None:
        decoded = self._decode(command, raw)
        if decoded is None:
            _LOGGER.debug(
                "%s: Telegramm auf %s nicht lesbar (%r), Befehl %s", self.entry.title,
                command.get(K_ADDRESS), raw, command.get(K_ACTION),
            )
            return
        if not decoded[1]:
            _LOGGER.debug(
                "%s: Telegramm %s=%r löst %s nicht aus (Bedingung nicht erfüllt)",
                self.entry.title, command.get(K_ADDRESS), decoded[0], command.get(K_ACTION),
            )
            return
        value = decoded[0]
        state = self._player_state()
        if state is None:
            _LOGGER.debug("%s: Media Player %s nicht verfügbar", self.entry.title, self.player)
            return
        _LOGGER.debug(
            "%s: Telegramm %s=%r -> %s (Player: %s)", self.entry.title,
            command.get(K_ADDRESS), value, command.get(K_ACTION), state.state,
        )
        self._cancel_start_check()  # ein neuer Befehl (z. B. Pause) gilt vor der Prüfung
        self._started = False
        await self._async_do(command.get(K_ACTION), command, value, state)
        if self._started:
            self._schedule_start_check(command)
        self.last_command = {
            "time": dt_util.utcnow().isoformat(),
            "address": command.get(K_ADDRESS),
            "action": command.get(K_ACTION),
            "value": value if isinstance(value, (bool, int, float, str)) else None,
        }
        await self._async_save()

    # --- Prüfung nach dem Start -----------------------------------------------------

    def _cancel_start_check(self) -> None:
        if self._start_check is not None:
            self._start_check()
            self._start_check = None

    def _schedule_start_check(self, command: dict[str, Any]) -> None:
        """Nach einem Startbefehl prüfen, ob der Player spielt; sonst Warnung mit dem, was lief."""
        address, action = command.get(K_ADDRESS), command.get(K_ACTION)
        content = self._last_content

        @callback
        def _check(_now: datetime) -> None:
            self._start_check = None
            state = self._player_state()
            if state is not None and state.state == STATE_PLAYING:
                return
            _LOGGER.warning(
                "%s: Start über %s (%s) ohne Wirkung: %s steht nach %s s auf %r%s. Das Telegramm kam an und "
                "der Befehl lief ohne Fehler durch; der Player hat nicht gestartet (Player oder Netzwerk prüfen).",
                self.entry.title, address, action, self.player, START_CHECK_SECONDS,
                state.state if state is not None else "nicht verfügbar",
                f", zuletzt aufgerufen: {content}" if content else "",
            )

        self._start_check = async_call_later(self.hass, START_CHECK_SECONDS, _check)

    def _clamp(self, percent: float) -> float:
        return max(0.0, min(float(percent), self._max_volume))

    async def _async_set_volume(self, percent: float) -> None:
        await self._async_player_call(
            "volume_set", volume_level=round(self._clamp(percent) / 100, 2)
        )

    @staticmethod
    def _current_volume_percent(state) -> float | None:
        level = state.attributes.get("volume_level")
        return None if level is None else float(level) * 100

    def _pause_mode(self) -> str:
        """Einstellung „Pause-Befehl“; ältere Einträge kennen nur den Haken „Stoppen statt Pause“."""
        mode = self._get(CONF_PAUSE_MODE)
        if mode in PAUSE_MODES:
            return mode
        if (legacy := self._settings.get(CONF_STOP_INSTEAD)) is not None:
            return PAUSE_STOP if legacy else PAUSE_PAUSE
        return PAUSE_AUTO

    @staticmethod
    def _is_live_stream(state) -> bool:
        """Livestream (z. B. Radio): der Player meldet keine Dauer des laufenden Inhalts."""
        return not state.attributes.get("media_duration")

    async def _async_pause(self, state) -> None:
        mode = self._pause_mode()
        stop = mode == PAUSE_STOP or (mode == PAUSE_AUTO and self._is_live_stream(state))
        await self._async_player_call("media_stop" if stop else "media_pause")

    async def _async_play_media(self, media: str, media_type: str | None) -> Exception | None:
        """Medium (Name, URI oder Sonos-/MA-Favorit) über `media_player.play_media` abspielen.

        Gibt None bei Erfolg zurück, sonst den Fehler (siehe `_async_play_content`)."""
        content_type = (
            PLAY_MEDIA_AUTO_TYPE if media_type in (None, MEDIA_TYPE_AUTO) else media_type
        )
        return await self._async_player_call(
            "play_media", quiet=True, media_content_id=media, media_content_type=content_type
        )

    def _media_address(self, value: str) -> str:
        """Adresse eines gewählten Medientitels (Music Assistant); sonst der Wert selbst (Name oder Adresse)."""
        return (self._get(CONF_MEDIA_URIS) or {}).get(value, value)

    async def _async_play_station(self, station: str) -> Exception | None:
        """Sender abspielen: feste Liste (Name), Radio Browser (Titel oder `media-source://…`) oder eine Adresse.

        Gibt None bei Erfolg zurück, sonst den Fehler (siehe `_async_play_content`)."""
        if url := STATIONS.get(station):
            return await self._async_play_media(self._stream_address(url), None)
        station = (self._get(CONF_STATION_URIS) or {}).get(station, station)
        if media_source.is_media_source_id(station):
            if player_kind(self.hass, self.player) in (KIND_SONOS, KIND_MUSIC_ASSISTANT):
                # Sonos (behandelt Radio Browser als Radio) und Music Assistant lösen selbst auf
                return await self._async_play_media(station, None)
            try:
                media = await media_source.async_resolve_media(self.hass, station, self.player)
            except Exception as err:  # noqa: BLE001 - Sender nicht mehr verfügbar o. ä.
                _LOGGER.debug("Sender %s nicht auflösbar", station, exc_info=True)
                return err
            return await self._async_player_call(
                "play_media",
                quiet=True,
                media_content_id=async_process_play_media_url(self.hass, media.url),
                media_content_type=media.mime_type or PLAY_MEDIA_AUTO_TYPE,
            )
        if station.startswith(("http://", "https://")):
            return await self._async_play_media(self._stream_address(station), None)
        return ValueError("nicht in der Senderliste")

    def _stream_address(self, url: str) -> str:
        """Stream-Adresse für den Player: bei Sonos mit Radio-Vorsatz `x-rincon-mp3radio://`.

        Ohne Vorsatz behandelt Sonos die Adresse als Titel und lehnt Streams ohne Dateiendung
        (z. B. `…/stream/mp3?aggregator=…`) mit „UPnP Error 714: Illegal MIME-Type“ ab.
        Andere Player bekommen die Adresse unverändert."""
        if player_kind(self.hass, self.player) == KIND_SONOS and url.startswith(("http://", "https://")):
            return f"{SONOS_RADIO_PREFIX}{url}"
        return url

    async def _async_play_content(
        self,
        state,
        source: str | None,
        media: str | None,
        media_type: str | None,
        station: str | None,
    ) -> bool:
        """Inhalt starten: Quelle, sonst Medium, sonst Sender.

        Die Reihenfolge ist der Vorrang: Sonos-Favoriten (Quelle) und die Music-Assistant-Bibliothek
        (Medium) liefern Cover und Metadaten, ein direkter Stream oft nicht. Lässt sich ein Eintrag
        nicht starten (z. B. Favorit fehlt, weil Sonos die Liste nicht geladen hat), geht es mit dem
        nächsten gesetzten weiter; der Grund steht als Warnung im Protokoll."""
        steps = [
            (kind, value)
            for kind, value in (("Quelle", source), ("Medium", media), ("Sender", station))
            if value
        ]
        for index, (kind, value) in enumerate(steps):
            if kind == "Quelle":
                sources = state.attributes.get("source_list") or []
                matched, reason = match_source(value, sources) if sources else (value, None)
                if matched is None:
                    error: Exception | None = ValueError(reason)
                else:
                    if matched != value:
                        _LOGGER.debug("%s: Quelle %r als %r in der Quellenliste gefunden", self.entry.title, value, matched)
                    error = await self._async_player_call("select_source", quiet=True, source=matched)
            elif kind == "Medium":
                error = await self._async_play_media(self._media_address(value), media_type)
            else:
                error = await self._async_play_station(value)
            if error is None:
                self._last_content = f"{kind} {value!r}"
                _LOGGER.debug("%s: %s %r aufgerufen", self.entry.title, kind, value)
                return True
            later = steps[index + 1 :]
            _LOGGER.warning(
                "%s: %s %r lässt sich auf %s nicht starten (%s); %s",
                self.entry.title, kind, value, self.player, error,
                f"weiter mit {later[0][0]} {later[0][1]!r}" if later else "kein Ersatz eingestellt",
            )
        return False

    async def _async_ungroup(self, state) -> None:
        """Player aus seiner Gruppe lösen, wenn er mit anderen gruppiert ist (`group_members`).

        Schlägt `unjoin` fehl, folgt nur eine Warnung; der Start läuft trotzdem weiter."""
        members = state.attributes.get("group_members")
        if not isinstance(members, (list, tuple)) or not any(m != self.player for m in members):
            return
        error = await self._async_player_call("unjoin", quiet=True)
        if error is not None:
            _LOGGER.warning(
                "%s: %s lässt sich nicht aus der Gruppe lösen (%s); Start mit Gruppe",
                self.entry.title, self.player, error,
            )

    async def _async_start(self, state) -> None:
        """Wiedergabe starten; spielt der Player noch nicht, zuerst Startlautstärke und Startquelle/-medium/-sender."""
        if state.state != STATE_PLAYING:
            self._started = True
            self._last_content = None
            self._active_scene = None
            if self._get(CONF_START_UNGROUP):
                await self._async_ungroup(state)
            volume = self._get(CONF_START_VOLUME)
            if volume is not None:
                await self._async_set_volume(float(volume))
            source = self._get(CONF_START_SOURCE)
            media = self._get(CONF_START_MEDIA)
            station = self._get(CONF_START_STATION)
            if source or media or station:
                await self._async_play_content(
                    state, source, media, self._get(CONF_START_MEDIA_TYPE), station
                )
                return
        await self._async_player_call("media_play")

    async def _async_do(self, action: str, command: dict[str, Any], value: Any, state) -> None:
        if action == ACT_PLAY:
            await self._async_start(state)
        elif action == ACT_PAUSE:
            await self._async_pause(state)
        elif action == ACT_PLAY_PAUSE:
            if state.state == STATE_PLAYING:
                await self._async_pause(state)
            else:
                await self._async_start(state)
        elif action == ACT_STOP:
            await self._async_player_call("media_stop")
        elif action == ACT_NEXT:
            await self._async_player_call("media_next_track")
        elif action == ACT_PREVIOUS:
            await self._async_player_call("media_previous_track")
        elif action == ACT_VOLUME_SET:
            if command.get(K_DPT) == DPT_PERCENT:
                await self._async_set_volume(value)
            elif command.get(K_VOLUME) is not None:
                await self._async_set_volume(float(command[K_VOLUME]))
        elif action in (ACT_VOLUME_UP, ACT_VOLUME_DOWN, ACT_VOLUME_DIM):
            current = self._current_volume_percent(state)
            if current is None:
                return
            up = action == ACT_VOLUME_UP or (action == ACT_VOLUME_DIM and value)
            step = self._volume_step
            await self._async_set_volume(current + step if up else current - step)
        elif action == ACT_MUTE_SET:
            await self._async_player_call("volume_mute", is_volume_muted=bool(value))
        elif action == ACT_SHUFFLE_SET:
            await self._async_player_call("shuffle_set", shuffle=bool(value))
        elif action == ACT_REPEAT_SET:
            await self._async_player_call("repeat_set", repeat="all" if value else "off")
        elif action == ACT_UNGROUP:
            await self._async_ungroup(state)
        elif action == ACT_SCENE_TOGGLE:
            if state.state == STATE_PLAYING and self._active_scene == command.get(K_SCENE_NO):
                await self._async_pause(state)
            else:
                self._started = True
                self._last_content = None
                for step in command.get(K_STEPS, []):
                    await self._async_do(step.get(K_ACTION), step, value, state)
        elif action == ACT_PLAY_CONTENT:
            self._started = True
            self._last_content = None
            if command.get(K_SCENE_NO) is not None:
                self._active_scene = command[K_SCENE_NO]
            await self._async_play_content(
                state,
                command.get(K_SOURCE_NAME),
                command.get(K_MEDIA),
                command.get(K_MEDIA_TYPE),
                command.get(K_STATION),
            )

    # --- Rückmeldungen (Media Player -> KNX) -----------------------------------

    def _status_value(self, status: dict[str, Any]) -> Any:
        """Aktuellen Wert der Quelle bestimmen (None = nicht senden)."""
        state = self._player_state()
        if state is None:
            return None
        source = status.get(K_SOURCE)
        attrs = state.attributes
        if source == SRC_PLAYING:
            return state.state == STATE_PLAYING
        if source == SRC_PAUSED:
            return state.state == "paused"
        if source == SRC_MUTED:
            return bool(attrs.get("is_volume_muted"))
        if source == SRC_SHUFFLE:
            return bool(attrs.get("shuffle"))
        if source == SRC_REPEAT:
            return attrs.get("repeat") in ("all", "one")
        if source == SRC_VOLUME:
            level = attrs.get("volume_level")
            return None if level is None else round(float(level) * 100)
        if source in TEXT_SOURCES:
            if state.state != STATE_PLAYING:
                return truncate_text(status.get(K_IDLE_TEXT, ""))
            if source == SRC_NEXT_TITLE:
                if self._next_title is None:
                    return None  # Abfrage läuft noch
                return truncate_text(self._next_title or status.get(K_IDLE_TEXT, ""))
            return truncate_text(attrs.get(_TEXT_ATTRIBUTE[source]))
        return None

    async def _async_send_status(self, force: bool = False) -> None:
        if not self.enabled or not self._knx_available:
            return
        for statuses in self._status_by_ga.values():
            for status in statuses:
                value = self._status_value(status)
                if value is None:
                    continue
                key = status[K_ID]
                if not force and self._last_sent.get(key) == value:
                    continue
                self._last_sent[key] = value
                await self._async_knx_send(
                    status[K_ADDRESS], value, _STATUS_DPT[status[K_SOURCE]]
                )

    async def _async_answer_read(self, ga: str) -> None:
        if not self.enabled:
            return
        for status in self._status_by_ga.get(ga, []):
            value = self._status_value(status)
            if value is None:
                continue
            await self._async_knx_send(
                status[K_ADDRESS], value, _STATUS_DPT[status[K_SOURCE]], response=True
            )

    # --- Nächster Titel (Warteschlange) -----------------------------------------

    async def _async_refresh_next_title(self) -> None:
        """Nächsten Titel aus der Warteschlange holen (nur, wenn die Rückmeldung belegt ist).

        Abgefragt wird nur, wenn sich Titel, Position, Zufall oder Wiederholen ändern."""
        if not self._get(CONF_STATUS_NEXT_TITLE):
            return
        async with self._next_title_lock:
            state = self._player_state()
            if state is None or state.state != STATE_PLAYING:
                self._next_title_key = None
                return
            attrs = state.attributes
            key = tuple(
                attrs.get(name)
                for name in ("media_title", "media_content_id", "queue_position", "shuffle", "repeat")
            )
            if key == self._next_title_key:
                return
            try:
                async with asyncio.timeout(QUEUE_TIMEOUT):
                    title = await self._async_query_next_title(state)
            except Exception:  # noqa: BLE001 - beim nächsten Zustandswechsel erneut
                _LOGGER.debug("%s: Warteschlange nicht abfragbar", self.entry.title, exc_info=True)
                self._next_title = ""
                self._next_title_key = None
            else:
                self._next_title = title
                self._next_title_key = key
        await self._async_send_status()

    async def _async_query_next_title(self, state) -> str:
        """Name des nächsten Titels; "" wenn es keinen gibt oder er sich nicht bestimmen lässt."""
        kind = player_kind(self.hass, self.player)
        if kind not in (KIND_SONOS, KIND_MUSIC_ASSISTANT):
            return ""
        response = await self.hass.services.async_call(
            kind, "get_queue", {"entity_id": self.player}, blocking=True, return_response=True
        )
        queue = (response or {}).get(self.player)
        if kind == KIND_MUSIC_ASSISTANT:
            item = (queue or {}).get("next_item") or {}
            return (item.get("media_item") or {}).get("name") or item.get("name") or ""
        attrs = state.attributes
        position = attrs.get("queue_position")  # ab 1
        if not queue or not isinstance(position, int) or not 0 < position <= len(queue):
            return ""
        # Bei Radio bleibt eine alte Warteschlange stehen: nur werten, wenn der laufende Titel dazu passt
        if queue[position - 1].get("media_title") != attrs.get("media_title"):
            return ""
        if attrs.get("repeat") == "one":
            return attrs.get("media_title") or ""
        if attrs.get("shuffle"):
            return ""  # die Reihenfolge bei Zufall kennt die Warteschlange nicht
        if position < len(queue):
            return queue[position].get("media_title") or ""
        return (queue[0].get("media_title") or "") if attrs.get("repeat") == "all" else ""

    @callback
    def _on_player_change(self, event: Event) -> None:
        self.hass.async_create_task(self._async_send_status())
        if self._get(CONF_STATUS_NEXT_TITLE):
            self.hass.async_create_task(self._async_refresh_next_title())
