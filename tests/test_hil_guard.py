"""The unverified hardware bridge will not open a port by accident."""
import pytest

from raecn.hil.bridge import HILBridge, HILConfig


def test_bridge_refuses_without_acknowledgement():
    with pytest.raises(RuntimeError, match="unverified"):
        HILBridge(HILConfig()).connect()
