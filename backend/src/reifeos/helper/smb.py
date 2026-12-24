# SPDX-License-Identifier: GPL-3.0-only
"""Mounting an SMB share with a user name and password (0.10.0).

SMB is what Windows, Synology, QNAP, TrueNAS and the FRITZ!Box call a shared folder.
Unlike NFS, which trusts the address of the Pi, the NAS asks for a user and a password.

The Linux kernel speaks SMB itself (module ``cifs``). The usual ``mount.cifs`` only
resolves the host name and puts the options together, but it needs the package cifs-utils
and two more root capabilities for the helper. So the helper does those two things here and
calls ``mount(2)`` directly: nothing to install, and the password goes straight to the
kernel, never onto a command line or into a file.
"""

import ctypes
import errno
import logging
import os
import socket
from collections.abc import Callable
from pathlib import Path
from typing import Final

from reifeos.helper.protocol import HelperError

logger = logging.getLogger(__name__)

PORT: Final = 445
MS_NOSUID: Final = 2
MS_NODEV: Final = 4
MS_NOEXEC: Final = 8
MS_NOATIME: Final = 1024
FLAGS: Final = {
    "rw": 0,
    "nosuid": MS_NOSUID,
    "nodev": MS_NODEV,
    "noexec": MS_NOEXEC,
    "noatime": MS_NOATIME,
}
"""Options that ``mount(2)`` takes as flags, not as text."""
ALWAYS: Final = MS_NOSUID | MS_NODEV | MS_NOEXEC
DATA_BYTES: Final = 4096
"""The kernel reads one page of options."""
UNREACHABLE: Final = frozenset(
    {
        errno.EHOSTDOWN,
        errno.EHOSTUNREACH,
        errno.ENETUNREACH,
        errno.ECONNREFUSED,
        errno.ECONNRESET,
        errno.ECONNABORTED,
        errno.ETIMEDOUT,
        errno.EINPROGRESS,
        errno.EAGAIN,
    }
)

Mount = Callable[[str, Path, int, bytes], None]
"""Source, target, flags and options; raises :class:`OSError`."""
Resolve = Callable[[str], list[str]]


def kernel_mount(source: str, target: Path, flags: int, data: bytes) -> None:
    """``mount(2)`` with the file system type ``cifs``."""
    libc = ctypes.CDLL(None, use_errno=True)
    libc.mount.argtypes = (
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_ulong,
        ctypes.c_void_p,
    )
    options = ctypes.create_string_buffer(data, DATA_BYTES)
    try:
        failed = libc.mount(source.encode(), os.fsencode(target), b"cifs", flags, options)
        code = ctypes.get_errno()
    finally:
        ctypes.memset(options, 0, DATA_BYTES)  # the password was in there
    if failed:
        raise OSError(code, os.strerror(code))


def resolve(host: str) -> list[str]:
    """The addresses of ``host``; the kernel only takes addresses."""
    try:
        found = socket.getaddrinfo(host, PORT, type=socket.SOCK_STREAM)
    except OSError as exc:
        logger.warning("Cannot resolve %s: %s", host, exc)
        found = []
    # a link-local IPv6 address needs its interface, which the kernel wants as a number
    addresses = dict.fromkeys(str(entry[4][0]) for entry in found)
    usable = [address for address in addresses if "%" not in address]
    if not usable:
        raise HelperError(
            f"Das NAS „{host}“ ist im Netz nicht zu finden. Stimmt der Name? "
            "Seine IP-Adresse geht auch."
        )
    return usable


def split_user(user: str) -> tuple[str, str]:
    """``DOMAIN\\name`` as Windows writes it: domain (or ``""``) and name."""
    domain, separator, name = user.partition("\\")
    return (domain, name) if separator else ("", user)


def mount_data(address: str, user: str, password: str, options: list[str]) -> tuple[int, bytes]:
    """The flags and the option text for ``mount(2)``."""
    flags = ALWAYS
    fields = [f"ip={address}"]
    domain, name = split_user(user)
    fields.append(f"user={name}")
    if domain:
        fields.append(f"domain={domain}")
    fields.append("iocharset=utf8")
    for option in options:
        if option in FLAGS:
            flags |= FLAGS[option]
        else:
            fields.append(option)
    # last, as mount.cifs does: only there a comma at its end is unambiguous
    fields.append("pass=" + password.replace(",", ",,"))
    data = ",".join(fields).encode()
    if len(data) >= DATA_BYTES:
        raise HelperError("Die Mount-Optionen sind zu lang.")
    return flags, data


def reason(code: int | None) -> str:
    """Why mounting failed, from the error number of the kernel."""
    if code in (errno.EACCES, errno.EPERM):
        return (
            "Das NAS lehnt die Anmeldung ab. Stimmen Benutzer und Passwort, und darf der "
            "Benutzer auf diese Freigabe?"
        )
    if code in (errno.EKEYEXPIRED, errno.EKEYREVOKED, errno.EKEYREJECTED, errno.ENOKEY):
        return "Das NAS lehnt das Passwort ab. Es ist abgelaufen oder muss geändert werden."
    if code in (errno.ENOENT, errno.ENXIO, errno.ENOTDIR, errno.EREMOTE):
        return "Die Freigabe oder den Ordner darin gibt es auf dem NAS so nicht."
    if code == errno.EHOSTDOWN:
        return (
            "Das NAS antwortet nicht auf SMB. Ist SMB dort eingeschaltet, mindestens in "
            "Version 2.1?"
        )
    if code in UNREACHABLE:
        return "Das NAS antwortet nicht."
    if code == errno.EOPNOTSUPP:
        return "Das NAS kann diese SMB-Version oder Anmeldeart nicht."
    if code == errno.EINVAL:
        return "Das NAS oder der Pi nimmt eine der Mount-Optionen nicht an."
    if code == errno.ENODEV:
        return (
            "Dem Pi fehlt die Unterstützung für SMB (Kernelmodul cifs). Nach einem "
            "Systemupdate hilft oft ein Neustart."
        )
    detail = os.strerror(code) if code is not None else "unbekannter Fehler"
    return f"Die SMB-Freigabe ließ sich nicht einhängen: {detail}"


def mount_share(
    share: str,
    target: Path,
    user: str,
    password: str,
    options: list[str],
    *,
    mount: Mount = kernel_mount,
    find: Resolve = resolve,
) -> None:
    """Mount ``//host/share[/folder]`` on ``target``; tries each address of the host."""
    host = share.removeprefix("//").partition("/")[0]
    code: int | None = None
    for address in find(host):
        flags, data = mount_data(address, user, password, options)
        try:
            mount(share, target, flags, data)
        except OSError as exc:
            code = exc.errno
            logger.warning("Mounting %s at %s failed: %s", share, address, exc)
            if code not in UNREACHABLE:
                break
        else:
            return
    raise HelperError(reason(code))
