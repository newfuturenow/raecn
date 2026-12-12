"""EXPERIMENTAL and UNVERIFIED: reconstructed serial hardware-in-the-loop bridge scaffold.

Nothing in RAECN uses this module. It refuses to open a port unless
HILConfig(acknowledge_unverified=True) is set, because the frame format below is a
reconstruction that has never been tested against real hardware.

Protocol details are intentionally conservative: prior project notes mention
COM3 at 115200 baud and an RA/CN framing convention, but the exact original
packet layout/checksum was not preserved in the available context. Verify
against the device firmware before connecting hardware.
"""
from __future__ import annotations

from dataclasses import dataclass

try:
    import serial
except ImportError:  # Allows the simulation package to run without pyserial.
    serial = None


@dataclass
class HILConfig:
    port: str = "COM3"
    baudrate: int = 115200
    timeout: float = 1.0
    acknowledge_unverified: bool = False   # must be set True to open a port (see module doc)


class HILBridge:
    """Small serial bridge with explicit, replaceable frame encoding."""

    START = b"RA"
    END = b"CN"

    def __init__(self, config: HILConfig | None = None):
        self.config = config or HILConfig()
        self._serial = None

    def connect(self) -> None:
        if not self.config.acknowledge_unverified:
            raise RuntimeError("the HIL frame format is unverified; set "
                               "HILConfig(acknowledge_unverified=True) only after checking it "
                               "against your device's firmware")
        if serial is None:
            raise RuntimeError("pyserial is required for hardware mode")
        self._serial = serial.Serial(
            port=self.config.port,
            baudrate=self.config.baudrate,
            timeout=self.config.timeout,
        )

    def close(self) -> None:
        if self._serial is not None and self._serial.is_open:
            self._serial.close()
        self._serial = None

    @classmethod
    def encode_frame(cls, payload: bytes) -> bytes:
        """Encode a provisional RA + payload + CN frame.

        This is a reconstructed placeholder, not a verified device protocol.
        """
        return cls.START + payload + cls.END

    def send(self, payload: bytes) -> None:
        if self._serial is None or not self._serial.is_open:
            raise RuntimeError("HIL bridge is not connected")
        self._serial.write(self.encode_frame(payload))

    def read(self, size: int = 256) -> bytes:
        if self._serial is None or not self._serial.is_open:
            raise RuntimeError("HIL bridge is not connected")
        return self._serial.read(size)

    def __enter__(self):
        self.connect()
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()
