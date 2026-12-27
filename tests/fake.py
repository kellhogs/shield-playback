"""Nachgebaute Shield: Dump-Texte und ein kleiner ADB-Server."""

import asyncio, struct, time

NETFLIX = "com.netflix.ninja"
SPOTIFY = "com.spotify.tv.android"
PRIME = "com.amazon.amazonvideo.livingroom"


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
