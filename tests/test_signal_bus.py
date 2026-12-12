import numpy as np
import pytest

from raecn.signals import Signal, SignalBus


def _sig(name="a", n=101, fs=100.0):
    t = np.arange(n) / fs
    return Signal(name, "m", t, np.sin(t))


def test_signal_validation():
    with pytest.raises(ValueError):
        Signal("x", "m", [0, 1, 2], [0, 1])
    with pytest.raises(ValueError):
        Signal("x", "m", [0, 1, 1], [0, 1, 2])
    with pytest.raises(ValueError):
        Signal("x", "m", [0, 1, 2], [0, np.nan, 2])


def test_signal_is_immutable():
    s = _sig()
    with pytest.raises(ValueError):
        s.values[0] = 5.0


def test_sample_rate_and_nonuniform():
    assert _sig(fs=250.0).sample_rate_hz == pytest.approx(250.0)
    s = Signal("x", "m", [0.0, 0.1, 0.3], [0.0, 1.0, 2.0])
    assert not s.is_uniform
    with pytest.raises(ValueError):
        _ = s.sample_rate_hz


def test_bus_publish_get_and_duplicates():
    bus = SignalBus()
    bus.publish(_sig("a"))
    bus.publish(_sig("b"))
    assert bus.names == ["a", "b"] and "a" in bus and len(bus) == 2
    with pytest.raises(KeyError):
        bus.publish(_sig("a"))
    bus.publish(_sig("a"), overwrite=True)
    with pytest.raises(KeyError):
        bus.get("missing")


def test_bus_dataframe_has_units():
    pytest.importorskip("pandas")
    bus = SignalBus()
    bus.publish(_sig("a"))
    df = bus.to_dataframe()
    assert list(df.columns) == ["t [s]", "a [m]"]


def test_bus_hdf5_round_trip(tmp_path):
    h5py = pytest.importorskip("h5py")
    bus = SignalBus(metadata={"run": "test"})
    bus.publish(_sig("mass.displacement"))
    path = tmp_path / "run.h5"
    bus.to_hdf5(path)
    with h5py.File(path) as f:
        assert f.attrs["run"] == "test"
        assert f["mass.displacement"].attrs["unit"] == "m"
        np.testing.assert_allclose(f["mass.displacement/values"][:],
                                   bus["mass.displacement"].values)
