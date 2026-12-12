import numpy as np
import pytest

from raecn.models.mechanical import MassSpringDamper


def test_static_force_reaches_expected_equilibrium():
    model = MassSpringDamper(mass_kg=1.0, damping_n_s_m=8.0, stiffness_n_m=20.0)
    t = np.linspace(0.0, 5.0, 1001)
    _, x, _, _ = model.simulate(t, force_n=2.0)
    assert x[-1] == pytest.approx(2.0 / 20.0, abs=2e-3)


def test_rejects_nonpositive_mass():
    with pytest.raises(ValueError):
        MassSpringDamper(mass_kg=0.0, damping_n_s_m=1.0, stiffness_n_m=1.0)
