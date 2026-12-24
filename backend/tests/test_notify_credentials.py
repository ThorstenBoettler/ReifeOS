# SPDX-License-Identifier: GPL-3.0-only
"""The access data file: only for the service, written atomically (step 3.4)."""

import json
import logging
import stat
from pathlib import Path

import pytest

from reifeos.notify.channels import Channel, Channels, PushoverChannel, TelegramChannel
from reifeos.notify.credentials import CredentialsError, CredentialStore

PUSHOVER = PushoverChannel(user_key="u" * 30, api_token="sehr-geheim")


def mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def test_without_a_file_no_channel_is_set_up(tmp_path: Path) -> None:
    assert CredentialStore(tmp_path / "credentials.json").load() == Channels()


def test_saved_only_for_the_service_and_read_back(tmp_path: Path) -> None:
    path = tmp_path / "credentials.json"
    store = CredentialStore(path)
    channels = Channels().with_channel(Channel.PUSHOVER, PUSHOVER)
    store.save(channels)
    assert mode(path) == 0o600
    content = json.loads(path.read_text())
    assert content["format"] == 1
    assert content["channels"] == {"pushover": PUSHOVER.model_dump(mode="json")}
    assert store.load() == channels
    assert [p.name for p in tmp_path.iterdir()] == ["credentials.json"]  # nothing left over

    store.save(
        channels.with_channel(Channel.TELEGRAM, TelegramChannel(bot_token="1:x", chat_id="7"))
    )
    assert mode(path) == 0o600
    assert store.load().configured() == [Channel.PUSHOVER, Channel.TELEGRAM]


def test_the_login_of_the_backup_and_the_channels_keep_each_other(tmp_path: Path) -> None:
    path = tmp_path / "credentials.json"
    store = CredentialStore(path)
    assert store.load_backup() is None
    store.save_backup(None)
    assert not path.exists()  # nothing to store
    login = {"user": "reifeos", "password": "geheim"}
    store.save_backup(login)
    assert mode(path) == 0o600
    assert store.load() == Channels()
    channels = Channels().with_channel(Channel.PUSHOVER, PUSHOVER)
    store.save(channels)
    assert store.load_backup() == login
    store.save_backup(None)
    assert store.load_backup() is None
    assert store.load() == channels


def test_a_file_others_can_read_is_made_private(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    path = tmp_path / "credentials.json"
    CredentialStore(path).save(Channels().with_channel(Channel.PUSHOVER, PUSHOVER))
    path.chmod(0o644)
    with caplog.at_level(logging.WARNING):
        assert CredentialStore(path).load().pushover == PUSHOVER
    assert mode(path) == 0o600
    assert "could be read by others" in caplog.text


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("{kaputt", "kein gültiges JSON"),
        ('{"channels": {}}', "unbekanntes Format"),
        (
            '{"format": 1, "channels": {"pushover": {"user_key": "x", "api_token": "sehr-geheim"}}'
            "}",
            "pushover.user_key",
        ),
    ],
)
def test_an_unusable_file_is_named_without_its_secrets(
    tmp_path: Path, content: str, message: str
) -> None:
    path = tmp_path / "credentials.json"
    path.write_text(content)
    path.chmod(0o600)
    with pytest.raises(CredentialsError, match=message) as error:
        CredentialStore(path).load()
    assert "sehr-geheim" not in str(error.value)


def test_a_failed_write_leaves_the_old_file(tmp_path: Path) -> None:
    path = tmp_path / "credentials.json"
    store = CredentialStore(path)
    store.save(Channels().with_channel(Channel.PUSHOVER, PUSHOVER))
    (tmp_path / ".credentials.json.new").mkdir()  # blocks the new file
    with pytest.raises(CredentialsError, match="lässt sich nicht schreiben"):
        store.save(Channels())
    assert store.load().pushover == PUSHOVER
