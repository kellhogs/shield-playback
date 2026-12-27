"""Nachgebaute Shield: Dump-Texte und ein kleiner ADB-Server."""

import asyncio, struct, time

NETFLIX = "com.netflix.ninja"
SPOTIFY = "com.spotify.tv.android"
PRIME = "com.amazon.amazonvideo.livingroom"


DISPLAY = """    mActiveModeId=2
  DisplayDeviceInfo{"HDMI": 3840 x 2160, modeId 2, defaultModeId 1, supportedModes [{id=1, width=3840, height=2160, fps=59.94006}, {id=2, width=3840, height=2160, fps=23.976025}]
    Current color mode: ColorMode::BT2100_PQ (11)
"""
AUDIO = """Output thread 0x7a1, name AudioOut_D, tid 1, type 0 (MIXER):
  Standby: no
  HAL format: 0x1 (AUDIO_FORMAT_PCM_16_BIT)
  Channel mask: 0x00000003 (front-left, front-right)
  Processing format: 0x5 (AUDIO_FORMAT_PCM_FLOAT)
Output thread 0x7a2, name AudioOut_1D, tid 2, type 1 (DIRECT):
  Standby: no
  HAL format: 0xa000000 (AUDIO_FORMAT_E_AC3)
  Channel mask: 0x0000003f (front-left, front-right, front-center, low freq, back-left, back-right)
  Processing format: 0xa000000 (AUDIO_FORMAT_E_AC3)
"""
SYSTEM = """##DF
Filesystem     1K-blocks    Used Available Use% Mounted on
/dev/block/dm-4 11000000 7000000   4000000  64% /data
##THERMAL
\tTemperature{mValue=48.5, mType=0, mName=CPU, mStatus=0}
\tTemperature{mValue=61.0, mType=1, mName=GPU, mStatus=0}
##ZONES
50000
##END
"""


def sess(
    pkg,
    code,
    title=None,
    active=True,
    fmt="old",
    pos=33000,
    upd=900000,
    speed=1.0,
    actions=0x37A,
):
    st = f"state=PlaybackState {{state={code}, position={pos}, buffered position=0, speed={speed}, updated={upd}, actions={actions}, custom actions=[], active item id=-1, error=null}}"
    if fmt == "new":
        st = st.replace(f"{{state={code},", f"{{state=PLAYING({code}),")
    if code is None:
        st = "state=null"
    return [
        f"      package={pkg}",
        f"      active={'true' if active else 'false'}",
        f"      {st}",
        f"      metadata: size=5, description={title or 'null'}, Artist, null",
    ]


def out(*sessions, awake="Awake", fg=NETFLIX, end=True):
    l = ["##POWER", f"  mWakefulness={awake}"]
    if fg:
        l += [
            "##FOREGROUND",
            f"    mResumedActivity: ActivityRecord{{1a2b u0 {fg}/.MainActivity t12}}",
        ]
    l += ["##UPTIME", "1000.5 5.0", "##MEDIA"]
    for s in sessions:
        l += s
    if end:
        l += ["##END"]
    return "\n".join(l) + "\n"


A = {
    n: struct.unpack("<I", n.encode())[0]
    for n in ("CNXN", "OPEN", "OKAY", "WRTE", "CLSE")
}


class Server:
    def __init__(s):
        s.output = out()
        s.commands = []
        s.sent = []
        s.conns = []
        s.t0 = time.monotonic()

    def answer(s, command):
        if b"##DF" in command:
            return SYSTEM
        if b"dumpsys display" in command:
            return DISPLAY
        if b"'Output thread" in command:
            return AUDIO
        if b"dumpsys power" not in command and b"dumpsys" in command:
            return "roh\n"
        if b"pm list" in command:
            return f"package:{NETFLIX}\npackage:{SPOTIFY}\npackage:android\n"
        if b"dumpsys" not in command:
            s.sent.append(command.decode().removeprefix("shell:").strip("\0"))
            return ""
        return s.render()

    def render(s):
        # Die Uhr der Shield läuft wie in echt weiter
        up = 1000.5 + time.monotonic() - s.t0
        return s.output.replace("1000.5 5.0", f"{up:.2f} 5.0")

    async def start(s):
        s.srv = await asyncio.start_server(s.h, "127.0.0.1", 0)
        s.port = s.srv.sockets[0].getsockname()[1]

    async def stop(s):
        for w in s.conns:
            w.close()
        s.srv.close()

    async def h(s, r, w):
        s.conns.append(w)

        def send(c, a, b, d=b""):
            w.write(
                struct.pack(
                    "<6I", A[c], a, b, len(d), sum(d) & 0xFFFFFFFF, A[c] ^ 0xFFFFFFFF
                )
                + d
            )

        try:
            while True:
                c, a, b, n, _, _ = struct.unpack("<6I", await r.readexactly(24))
                d = await r.readexactly(n) if n else b""
                if c == A["CNXN"]:
                    send("CNXN", 0x01000000, 4096, b"device::ro.product.name=foster;\0")
                elif c == A["OPEN"]:
                    s.commands.append(d)
                    send("OKAY", 7, a)
                    send("WRTE", 7, a, s.answer(d).encode())
                    send("CLSE", 7, a)
                await w.drain()
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
