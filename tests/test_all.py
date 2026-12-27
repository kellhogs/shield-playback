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
