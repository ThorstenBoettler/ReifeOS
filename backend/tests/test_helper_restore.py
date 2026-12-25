# SPDX-License-Identifier: GPL-3.0-only
"""The helper starts putting back a backup in a unit of its own (0.16.0)."""

from pathlib import Path

import pytest

from fakesystem import FakeSystem
from reifeos.helper.protocol import HelperError, Kind
from reifeos.helper.restore import Restorer


def restorer(fake: FakeSystem) -> Restorer:
    prefix = Path("/opt/reifeos/versions/0.16.0")
    return Restorer(fake, prefix=prefix, config_file=Path("/etc/reifeos/reifeos.toml"))


@pytest.mark.parametrize("config", [False, True])
def test_start(config: bool) -> None:
    fake = FakeSystem().on("systemctl", "is-active", returncode=3).on("systemd-run")
    assert restorer(fake).start({"config": config}, []).result == {"unit": "reifeos-restore"}
    [command] = fake.ran("systemd-run")
    assert command[:3] == ["systemd-run", "--unit=reifeos-restore", "--collect"]
    assert command[command.index("--") + 1 :] == [
        "/opt/reifeos/versions/0.16.0/bin/reifeos",
        *("--config", "/etc/reifeos/reifeos.toml", "restore", "run"),
        *(["--with-config"] if config else []),
    ]


@pytest.mark.parametrize("unit", ["reifeos-update", "reifeos-restore"])
def test_not_beside_another_job(unit: str) -> None:
    fake = FakeSystem().on("systemctl", "is-active", returncode=3)
    fake.on("systemctl", "is-active", "--quiet", f"{unit}.service", returncode=0)
    with pytest.raises(HelperError) as caught:
        restorer(fake).start({"config": False}, [])
    assert caught.value.kind is Kind.CONFLICT
    assert not fake.ran("systemd-run")


@pytest.mark.parametrize("value", [None, "yes", 1])
def test_only_yes_or_no(value: object) -> None:
    fake = FakeSystem()
    with pytest.raises(HelperError) as caught:
        restorer(fake).start({"config": value}, [])
    assert caught.value.kind is Kind.INVALID
    assert fake.calls == []


def test_systemd_refusing_is_an_error() -> None:
    fake = FakeSystem().on("systemctl", "is-active", returncode=3)
    fake.on("systemd-run", returncode=1, stderr="Failed to start transient service unit")
    with pytest.raises(HelperError, match="Failed to start transient service unit"):
        restorer(fake).start({"config": False}, [])
