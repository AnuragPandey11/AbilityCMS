"""The Tag Mapping screen's suggestion for an unmapped key depends on the Device's Type.

The route read the global alias table alone, so an Inverter's PV string keys
(`I1`..`I28`, `P1`..`P28` — aliased on INVERTER and SMB only) were shown as
"no matching Tag", and an Inverter's `VRY` was offered as the 11 kV Tag.
"""

from __future__ import annotations

import pytest

from solarcms.api.routers.devices import _suggestion


@pytest.mark.parametrize(
    ("type_code", "key", "expected"),
    [
        ("INVERTER", "I1", "PV1_CURRENT"),
        ("INVERTER", "P10", "PV10_ACTIVE_POWER"),
        ("SMB", "I24", "PV24_CURRENT"),
        # The same word on a meter is not a PV string.
        ("MFM", "I1", None),
        # An Inverter's VRY is the LT bus in volts, a feeder meter's is kV.
        ("INVERTER", "VRY", "AC_VOLTAGE_RY"),
        ("MFM", "VRY", "HV_VOLTAGE_RY"),
        # Keys with no Type-specific entry still use the global table.
        ("INVERTER", "PAC", "AC_ACTIVE_POWER"),
        ("INVERTER", "NOT_A_KEY", None),
    ],
)
def test_suggestion_takes_the_device_type_into_account(
    type_code: str, key: str, expected: str | None,
) -> None:
    assert _suggestion(key, type_code) == expected
