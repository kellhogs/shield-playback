import asyncio
from unittest.mock import patch
import pytest, pytest_socket
from homeassistant.config_entries import ConfigEntryState
from pytest_homeassistant_custom_component.common import MockConfigEntry
from custom_components.shield_playback.session import *
from custom_components.shield_playback import adb as adbmod, monitor as mon
from tests.fake import *

D = "shield_playback"


def run(*outs):
    t = PlaybackTracker()
    return [
        (p.state, p.package, p.title) for p in (t.update(parse_output(o)) for o in outs)
    ]


STALE = sess(SPOTIFY, 2, "Pumped Up Kicks")


def test_netflix_without_title_beats_stale_spotify():
    r = run(
        out(STALE, fg="com.google.android.tvlauncher"),
        out(STALE, sess(NETFLIX, 3)),
        out(STALE, sess(NETFLIX, 2)),
        out(STALE, sess(NETFLIX, 3)),
        out(STALE, fg="com.google.android.tvlauncher"),
    )
    assert r == [
        ("idle", None, None),
        ("playing", NETFLIX, None),
        ("paused", NETFLIX, None),
        ("playing", NETFLIX, None),
        ("idle", None, None),
    ]


def test_buffer_keeps_state():
    assert [
        x[0]
        for x in run(
            out(sess(PRIME, 6), fg=PRIME),
            out(sess(PRIME, 3, "PrimeVideo")),
            out(sess(PRIME, 6)),
            out(sess(PRIME, 2)),
            out(sess(PRIME, 6)),
            out(sess(PRIME, 1)),
        )
    ] == ["buffering", "playing", "playing", "paused", "paused", "idle"]


def test_formats_inactive_null_sleep():
    assert run(out(sess(NETFLIX, 3, fmt="new")))[0][0] == "playing"
    assert run(out(sess(NETFLIX, 3, active=False)))[0][0] == "idle"
    assert run(out(sess(NETFLIX, None)))[0][0] == "idle"
    assert (
        run(out(sess(NETFLIX, 3)), out(sess(NETFLIX, 2), awake="Asleep"))[1][0] == "off"
    )
    assert run(out(awake="Dreaming"))[0][0] == "idle"


def test_spotify_playing_then_netflix():
    assert [
        x[1]
        for x in run(
            out(sess(SPOTIFY, 3, "Song"), fg=SPOTIFY),
            out(sess(SPOTIFY, 3, "Song"), fg=NETFLIX),
            out(sess(SPOTIFY, 2, "Song"), sess(NETFLIX, 3)),
        )
    ] == [SPOTIFY, SPOTIFY, NETFLIX]


def test_incomplete():
    assert (
        parse_output(out(end=False)) is None
        and parse_output(None) is None
        and parse_output("") is None
    )


async def wait(hass, f):
    for _ in range(300):
        s = hass.states.async_all("media_player")
        if s and f(s[0]):
            return s[0]
        await asyncio.sleep(0.02)
    raise AssertionError(
        [(x.state, x.attributes) for x in hass.states.async_all("media_player")]
    )


@pytest.fixture
async def server(socket_enabled):
    pytest_socket.socket_allow_hosts(["127.0.0.1"])
    s = Server()
    await s.start()
    yield s
    await s.stop()


@pytest.fixture(autouse=True)
def fast(tmp_path):
    signer = adbmod.load_signer(str(tmp_path))
    with (
        patch.object(mon, "POLL_AWAKE", 0.02),
        patch.object(mon, "POLL_ASLEEP", 0.02),
        patch.object(mon, "RETRY_MIN", 0.05),
        patch.object(mon, "UNAVAILABLE_AFTER", 0.4),
        patch("custom_components.shield_playback.load_signer", return_value=signer),
        patch(
            "custom_components.shield_playback.config_flow.load_signer",
            return_value=signer,
        ),
    ):
        yield


async def test_end_to_end(hass, server):
    MockConfigEntry(domain="androidtv_remote", data={"host": "127.0.0.1"}).add_to_hass(
        hass
    )
    server.output = out(STALE)
    f = await hass.config_entries.flow.async_init(D, context={"source": "user"})
    assert f["type"] == "form" and "127.0.0.1" in str(
        [k.description for k in f["data_schema"].schema]
    )
    f = await hass.config_entries.flow.async_configure(
        f["flow_id"], {"host": "127.0.0.1", "port": server.port}
    )
    assert f["type"] == "create_entry", f
    s = await wait(hass, lambda s: s.state == "idle")
    assert s.entity_id == "media_player.shield_playback"
    server.output = out(STALE, sess(NETFLIX, 3))
    s = await wait(hass, lambda s: s.state == "playing")
    assert s.attributes["app_id"] == NETFLIX
    server.output = out(STALE, sess(NETFLIX, 2))
    await wait(hass, lambda s: s.state == "paused")
    # Verbindungsabbruch: Status bleibt, danach Wiederverbindung
    seen = []
    hass.bus.async_listen(
        "state_changed", lambda e: seen.append(e.data["new_state"].state)
    )
    for w in server.conns:
        w.close()
    await asyncio.sleep(0.3)
    server.output = out(sess(NETFLIX, 3))
    await wait(hass, lambda s: s.state == "playing")
    assert "unavailable" not in seen
    port = server.port
    await server.stop()
    await wait(hass, lambda s: s.state == "unavailable")
    server.srv = await asyncio.start_server(server.h, "127.0.0.1", port)
    await wait(hass, lambda s: s.state == "playing")
    from custom_components.shield_playback.diagnostics import (
        async_get_config_entry_diagnostics as dg,
    )

    e = hass.config_entries.async_entries(D)[0]
    assert (await dg(hass, e))["playback"]["state"] == "playing"
    assert await hass.config_entries.async_unload(e.entry_id)
    await hass.async_block_till_done()
    assert e.state is ConfigEntryState.NOT_LOADED


async def test_flow_unreachable(hass, server):
    port = server.port
    await server.stop()
    f = await hass.config_entries.flow.async_init(
        D, context={"source": "user"}, data={"host": "127.0.0.1", "port": port}
    )
    assert f["errors"] == {"base": "cannot_connect"}


def test_key_reuse(tmp_path):
    a = adbmod.load_signer(str(tmp_path / "x"))
    (tmp_path / "x" / D).rename(tmp_path / "x" / "nvidia_shield")
    assert (
        adbmod.load_signer(str(tmp_path / "x")).pub_key == a.pub_key
        and not (tmp_path / "x" / D).exists()
    )


def test_description():
    from custom_components.shield_playback.session import split_description as f

    assert f("Pumped Up Kicks, ortoPilot, null") == ("Pumped Up Kicks", "ortoPilot")
    assert f("A, B, C, X, null") == ("A, B, C", "X")
    assert f("Film, null, null") == ("Film", None)
    assert f("null, null, null") == (None, None)
    assert f("Film, Sub, Text, mit Komma") == ("Film", None)


def test_position():
    t = PlaybackTracker()
    t.update(parse_output(out(sess(NETFLIX, 3))))
    assert t.position == pytest.approx(133.5)
    t.update(parse_output(out(sess(NETFLIX, 2))))
    assert t.position == 33
    t.update(parse_output(out(sess(NETFLIX, 3, pos=-1))))
    assert t.position is None
    t.update(parse_output(out(sess(NETFLIX, 3, upd=99999999))))
    assert t.position == 33


async def test_metadata(hass, server):
    from homeassistant.helpers import entity_registry as er

    moonfin = "org.moonfin.androidtv"
    me = "media_player.shield_playback"
    server.output = out(sess(SPOTIFY, 3, "Song"), fg=SPOTIFY)
    e = MockConfigEntry(
        domain=D,
        title="Shield Playback",
        data={"host": "127.0.0.1", "port": server.port},
    )
    e.add_to_hass(hass)
    assert await hass.config_entries.async_setup(e.entry_id)
    a = (await wait(hass, lambda s: s.state == "playing")).attributes
    assert (a["media_title"], a["media_artist"]) == ("Song", "Artist")
    assert a["app_name"] == "Spotify" and 133 <= a["media_position"] <= 135

    # Gleichmäßiges Weiterlaufen erzeugt keine neuen Zustände, ein Sprung schon
    seen = []
    hass.bus.async_listen("state_changed", lambda ev: seen.append(ev))
    await asyncio.sleep(0.3)
    assert not seen
    server.output = out(sess(SPOTIFY, 3, "Song", pos=500000), fg=SPOTIFY)
    await wait(hass, lambda s: s.attributes["media_position"] >= 600)

    server.output = out(sess(PRIME, 3, "PrimeVideo"))
    s = await wait(hass, lambda s: s.attributes.get("app_name") == "Prime Video")
    assert "media_title" not in s.attributes

    # Moonfin: Infos aus Jellyfin, Status und Position weiter von der Shield
    reg = er.async_get(hass)
    add = lambda uid, name: (
        reg.async_get_or_create(
            "media_player", "jellyfin", uid, suggested_object_id=name
        ).entity_id
    )
    jellyfin, other = add("1", "virtuell_shield"), add("2", "chrome")
    server.output = out(sess(moonfin, 3))
    await wait(hass, lambda s: s.attributes.get("app_id") == moonfin)
    hass.states.async_set(
        jellyfin,
        "playing",
        {
            "media_title": "Folge",
            "media_series_title": "Serie",
            "media_season": 2,
            "media_episode": 3,
            "media_duration": 3000,
            "media_content_type": "tvshow",
            "entity_picture": "/api/media_player_proxy/x",
        },
    )
    hass.states.async_set(other, "playing", {"media_title": "Falsch"})
    await asyncio.sleep(0.1)
    a = hass.states.get(me).attributes
    assert (a["media_title"], a["media_series_title"]) == ("Folge", "Serie")
    assert (a["media_season"], a["media_episode"]) == (2, 3)
    assert a["media_duration"] == 3000 and 133 <= a["media_position"] <= 140
    assert a["entity_picture"] == "/api/media_player_proxy/x"
    hass.states.async_set(jellyfin, "unavailable")
    await asyncio.sleep(0.1)
    a = hass.states.get(me).attributes
    assert "media_title" not in a and "entity_picture" not in a


async def test_controls(hass, server):
    from homeassistant.components.media_player import MediaPlayerEntityFeature as Feat
    from homeassistant.exceptions import HomeAssistantError
    from homeassistant.helpers import entity_registry as er
    from pytest_homeassistant_custom_component.common import async_mock_service

    me = "media_player.shield_playback"
    server.output = out(sess(NETFLIX, 3))
    e = MockConfigEntry(
        domain=D,
        title="Shield Playback",
        data={"host": "127.0.0.1", "port": server.port},
    )
    e.add_to_hass(hass)
    assert await hass.config_entries.async_setup(e.entry_id)
    s = await wait(hass, lambda s: s.attributes.get("source_list"))
    assert s.attributes["source_list"] == ["Netflix", "Spotify"]
    assert s.attributes["source"] == "Netflix"
    f = Feat(s.attributes["supported_features"])
    assert Feat.PAUSE in f and Feat.NEXT_TRACK in f and Feat.TURN_OFF in f
    assert Feat.STOP not in f and Feat.SEEK not in f

    async def call(name, **data):
        await hass.services.async_call(
            "media_player", name, {"entity_id": me, **data}, blocking=True
        )

    for name, code in {
        "media_pause": 127,
        "media_play": 126,
        "media_next_track": 87,
        "media_previous_track": 88,
        "turn_on": 224,
        "turn_off": 223,
    }.items():
        server.sent.clear()
        await call(name)
        assert server.sent == [f"input keyevent {code}"]
    server.sent.clear()
    await call("select_source", source="Spotify")
    assert len(server.sent) == 1 and f"monkey -p {SPOTIFY} " in server.sent[0]
    with pytest.raises(HomeAssistantError):
        await call("select_source", source="x; reboot")

    server.output = out(awake="Asleep")
    s = await wait(hass, lambda s: s.state == "off")
    assert Feat(s.attributes["supported_features"]) == Feat.TURN_ON

    # Springen läuft über Jellyfin
    jellyfin = (
        er.async_get(hass)
        .async_get_or_create(
            "media_player", "jellyfin", "1", suggested_object_id="virtuell_shield"
        )
        .entity_id
    )
    hass.states.async_set(jellyfin, "playing", {"supported_features": int(Feat.SEEK)})
    server.output = out(sess("org.moonfin.androidtv", 3))
    await wait(
        hass, lambda s: Feat.SEEK in Feat(s.attributes.get("supported_features", 0))
    )
    entity = hass.data["entity_components"]["media_player"].get_entity(me)
    calls = async_mock_service(hass, "media_player", "media_seek")
    await entity.async_media_seek(120)
    assert calls[0].data == {"entity_id": jellyfin, "seek_position": 120}


def test_system_parser():
    from custom_components.shield_playback import system as y

    from tests.fake import DISPLAY, SYSTEM

    assert y.parse_display(DISPLAY) == y.Display(3840, 2160, 23.976)
    assert y.parse_display("Unsinn") == y.Display()
    assert y.parse_system(SYSTEM) == y.System(4000000 * 1024, 48.5)
    assert y.parse_system("##DF\n##THERMAL\n##ZONES\n45500\n-127000\n##END") == (
        y.System(None, 45.5)
    )
    assert y.parse_system("") == y.System()


async def test_sensors(hass, server):
    from homeassistant.helpers import entity_registry as er

    receiver = "media_player.denon"
    hass.states.async_set(
        receiver, "on", {"sound_mode_raw": "Dolby Atmos", "sound_mode": "MOVIE"}
    )
    server.output = out(sess(NETFLIX, 3))
    e = MockConfigEntry(
        domain=D,
        title="Shield Playback",
        data={"host": "127.0.0.1", "port": server.port},
    )
    e.add_to_hass(hass)
    assert await hass.config_entries.async_setup(e.entry_id)
    flow = await hass.config_entries.options.async_init(e.entry_id)
    flow = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"receiver": receiver}
    )
    assert flow["type"] == "create_entry"
    await asyncio.sleep(0.3)
    reg = er.async_get(hass)

    def value(key, platform="sensor"):
        entity_id = reg.async_get_entity_id(platform, D, f"{e.entry_id}_{key}")
        return hass.states.get(entity_id).state

    assert value("resolution") == "3840x2160"
    assert value("refresh_rate") == "23.976"
    assert value("temperature") == "48.5"
    assert float(value("free_storage")) == pytest.approx(4.096)
    assert value("last_boot").startswith("20")
    assert value("sound_mode") == "Dolby Atmos"
    assert value("screensaver", "binary_sensor") == "off"
    hass.states.async_set(receiver, "off")
    await asyncio.sleep(0.05)
    assert value("sound_mode") == "unknown"
    server.output = out(awake="Dreaming", fg="com.google.android.backdrop")
    await asyncio.sleep(0.3)
    assert value("screensaver", "binary_sensor") == "on"
    from custom_components.shield_playback.diagnostics import (
        async_get_config_entry_diagnostics as dg,
    )

    assert (await dg(hass, e))["raw"]["surfaceflinger"] == ["roh"]
