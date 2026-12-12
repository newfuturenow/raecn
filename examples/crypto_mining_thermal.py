"""Illustrative vibration environment based on prior RAECN scenario notes."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Environment:
    name: str
    temperature_c: float
    vibration_frequency_hz: float


CRYPTO_MINING_FARM = Environment(
    name="Crypto Mining Farm",
    temperature_c=75.0,
    vibration_frequency_hz=950.0,
)


if __name__ == "__main__":
    print(CRYPTO_MINING_FARM)
