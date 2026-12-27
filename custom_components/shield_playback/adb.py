"""ADB-Verbindung zur Shield."""

from __future__ import annotations

import asyncio
from pathlib import Path

from adb_shell.adb_device_async import AdbDeviceTcpAsync
from adb_shell.auth.keygen import keygen
from adb_shell.auth.sign_pythonrsa import PythonRSASigner
from adb_shell.exceptions import DeviceAuthError

from .const import COMMAND_TIMEOUT, DOMAIN
from .session import Reading, build_command, parse_output


class ShieldAdbError(Exception):
    """Die Shield ist nicht erreichbar oder antwortet nicht brauchbar."""


class ShieldAuthError(ShieldAdbError):
    """Die Shield hat die ADB-Verbindung nicht freigegeben."""


def load_signer(storage_dir: str) -> PythonRSASigner:
    """ADB-Schlüssel laden (blockierend, im Executor aufrufen).

    Nutzt den Schlüssel der Integration "NVIDIA Shield" mit, weil die Shield
    ihn schon kennt. Sonst wird ein eigener erzeugt.
    """
    shared = Path(storage_dir) / "nvidia_shield" / "adbkey"
    own = Path(storage_dir) / DOMAIN / "adbkey"
    for path in (own, shared):
        if path.exists() and path.with_name("adbkey.pub").exists():
            return PythonRSASigner.FromRSAKeyPath(str(path))
    own.parent.mkdir(parents=True, exist_ok=True)
    keygen(str(own))
    own.chmod(0o600)
    return PythonRSASigner.FromRSAKeyPath(str(own))


class ShieldAdb:
    """Eine dauerhafte ADB-Verbindung."""

    def __init__(self, host: str, port: int, signer: PythonRSASigner) -> None:
        self._host = host
        self._port = port
        self._signer = signer
        self._device: AdbDeviceTcpAsync | None = None
        self._lock = asyncio.Lock()
        self.last_output: str | None = None

    async def connect(self, auth_timeout: float = 5.0) -> None:
        """Verbinden. auth_timeout gibt Zeit für die Freigabe am Fernseher."""
        await self.close()
        device = AdbDeviceTcpAsync(
            self._host, self._port, default_transport_timeout_s=COMMAND_TIMEOUT
        )
        try:
            async with asyncio.timeout(COMMAND_TIMEOUT + auth_timeout):
                connected = await device.connect(
                    rsa_keys=[self._signer], auth_timeout_s=auth_timeout
                )
        except DeviceAuthError as err:
            await _close(device)
            raise ShieldAuthError(str(err)) from err
        except asyncio.CancelledError:
            await _close(device)
            raise
        except Exception as err:  # adb-shell wirft sehr unterschiedliche Fehler
            await _close(device)
            raise ShieldAdbError(f"{type(err).__name__}: {err}") from err
        if not connected:
            await _close(device)
            raise ShieldAdbError("Verbindung abgelehnt")
        self._device = device

    async def read(self, with_foreground: bool) -> Reading:
        """Den Wiedergabestatus abfragen."""
        self.last_output = await self.shell(build_command(with_foreground))
        reading = parse_output(self.last_output)
        if reading is None:
            await self.close()
            raise ShieldAdbError("Unvollständige Antwort")
        return reading

    async def shell(self, command: str) -> str:
        """Einen Befehl ausführen. Verbindet bei Bedarf neu."""
        async with self._lock:
            if self._device is None:
                await self.connect()
            assert self._device is not None
            try:
                async with asyncio.timeout(COMMAND_TIMEOUT):
                    output = await self._device.shell(command)
            except asyncio.CancelledError:
                await self.close()
                raise
            except Exception as err:
                await self.close()
                raise ShieldAdbError(f"{type(err).__name__}: {err}") from err
            return output if isinstance(output, str) else ""

    async def key(self, code: int) -> None:
        """Eine Taste der Fernbedienung drücken."""
        await self.shell(f"input keyevent {code}")

    async def start_app(self, package: str) -> None:
        """Eine App in den Vordergrund holen. Nur bekannte Paketnamen übergeben."""
        start = f"monkey -p {package} -c android.intent.category"
        await self.shell(
            f"{start}.LEANBACK_LAUNCHER 1 >/dev/null 2>&1"
            f" || {start}.LAUNCHER 1 >/dev/null 2>&1"
        )

    async def installed_packages(self) -> set[str]:
        """Paketnamen aller installierten Apps."""
        output = await self.shell("pm list packages")
        return {
            line.strip().removeprefix("package:")
            for line in output.splitlines()
            if line.startswith("package:")
        }

    async def close(self) -> None:
        """Verbindung schließen."""
        device, self._device = self._device, None
        if device is not None:
            await _close(device)


async def _close(device: AdbDeviceTcpAsync) -> None:
    try:
        async with asyncio.timeout(3):
            await device.close()
    except Exception:  # noqa: BLE001 - beim Schließen egal
        pass
