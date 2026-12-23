# SPDX-License-Identifier: GPL-3.0-only
"""Still pictures from a USB webcam through Video4Linux2, without extra programs (step 3.6).

Pi-Ager calls ``fswebcam --fps 30 -r 640x480 -S 20`` through sudo. ReifeOS talks to the
camera itself, with the kernel's camera interface V4L2 and nothing but ``fcntl``,
``mmap`` and ``ctypes``: open ``/dev/videoN``, ask the camera for JPEG pictures (MJPEG,
which nearly every USB webcam delivers) at :data:`FRAMES_PER_S` pictures a second like
fswebcam, let it run for :data:`SKIP_FRAMES` pictures like
``fswebcam -S 20`` so that exposure and white balance settle, keep the next one, close.
The camera thus only runs while a picture is taken, and no picture has to be encoded on
the Pi.

USB webcams often leave the Huffman tables out of their MJPEG pictures, because they are
always the standard ones (JPEG standard, appendix K.3). Such a file is no complete JPEG and
not every program shows it, so :func:`complete_jpeg` puts the standard tables in, like
ffmpeg's ``mjpeg2jpeg``.

Without a configured device the first camera that offers JPEG pictures is taken
(:func:`find_camera`); the Pi's own video devices (codec, ISP, camera port) offer none.
The service user needs the group ``video``.
"""

import contextlib
import ctypes
import errno
import fcntl
import logging
import mmap
import os
import select
import time
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, Protocol

from reifeos.hardware.interfaces import CameraError

logger = logging.getLogger(__name__)

DEVICE_GLOB: Final = "video*"
DEVICE_DIR: Final = Path("/dev")
SKIP_FRAMES: Final = 20
"""Pictures thrown away before the one kept (Pi-Ager: ``fswebcam -S 20``)."""
SKIP_MAX_S: Final = 5.0
"""Throw pictures away for at most this long: a webcam in the dark can get slow."""
BUFFERS: Final = 4
FRAMES_PER_S: Final = 30
"""Asked for like ``fswebcam --fps 30``; in the dark a webcam gets slower by itself."""
FRAME_TIMEOUT_S: Final = 10.0
"""At most this long for one picture (fswebcam: 10 s)."""
BAD_FRAMES_MAX: Final = 10
"""Damaged pictures in a row before giving up."""
BUSY_TRIES: Final = 10
BUSY_RETRY_S: Final = 0.5
"""A webcam that is busy is asked again this often, this far apart (5 s in all)."""


# --- the kernel interface (linux/videodev2.h) ----------------------------------------------

_IOC_WRITE: Final = 1
_IOC_READ: Final = 2


def _ioc(direction: int, number: int, size: int) -> int:
    return (direction << 30) | (size << 16) | (ord("V") << 8) | number


def fourcc(code: str) -> int:
    a, b, c, d = (ord(char) for char in code)
    return a | b << 8 | c << 16 | d << 24


def fourcc_text(value: int) -> str:
    return "".join(chr((value >> shift) & 0xFF) for shift in (0, 8, 16, 24)).strip()


BUF_TYPE_VIDEO_CAPTURE: Final = 1
MEMORY_MMAP: Final = 1
FIELD_ANY: Final = 0
CAP_VIDEO_CAPTURE: Final = 0x00000001
CAP_STREAMING: Final = 0x04000000
CAP_DEVICE_CAPS: Final = 0x80000000
BUF_FLAG_ERROR: Final = 0x00000040
JPEG_FORMATS: Final = (fourcc("MJPG"), fourcc("JPEG"))
"""Formats that are already JPEG, in this order."""


class Capability(ctypes.Structure):
    _fields_ = (
        ("driver", ctypes.c_char * 16),
        ("card", ctypes.c_char * 32),
        ("bus_info", ctypes.c_char * 32),
        ("version", ctypes.c_uint32),
        ("capabilities", ctypes.c_uint32),
        ("device_caps", ctypes.c_uint32),
        ("reserved", ctypes.c_uint32 * 3),
    )


class FormatDescription(ctypes.Structure):
    _fields_ = (
        ("index", ctypes.c_uint32),
        ("type", ctypes.c_uint32),
        ("flags", ctypes.c_uint32),
        ("description", ctypes.c_char * 32),
        ("pixelformat", ctypes.c_uint32),
        ("mbus_code", ctypes.c_uint32),
        ("reserved", ctypes.c_uint32 * 3),
    )


class PixFormat(ctypes.Structure):
    _fields_ = (
        ("width", ctypes.c_uint32),
        ("height", ctypes.c_uint32),
        ("pixelformat", ctypes.c_uint32),
        ("field", ctypes.c_uint32),
        ("bytesperline", ctypes.c_uint32),
        ("sizeimage", ctypes.c_uint32),
        ("colorspace", ctypes.c_uint32),
        ("priv", ctypes.c_uint32),
        ("flags", ctypes.c_uint32),
        ("ycbcr_enc", ctypes.c_uint32),
        ("quantization", ctypes.c_uint32),
        ("xfer_func", ctypes.c_uint32),
    )


class _FormatUnion(ctypes.Union):
    _fields_ = (
        ("pix", PixFormat),
        ("raw_data", ctypes.c_uint8 * 200),
        ("_align", ctypes.c_void_p),  # v4l2_window holds pointers
    )


class Format(ctypes.Structure):
    _fields_ = (("type", ctypes.c_uint32), ("fmt", _FormatUnion))


class Fraction(ctypes.Structure):
    _fields_ = (("numerator", ctypes.c_uint32), ("denominator", ctypes.c_uint32))


class CaptureParameters(ctypes.Structure):
    _fields_ = (
        ("capability", ctypes.c_uint32),
        ("capturemode", ctypes.c_uint32),
        ("timeperframe", Fraction),
        ("extendedmode", ctypes.c_uint32),
        ("readbuffers", ctypes.c_uint32),
        ("reserved", ctypes.c_uint32 * 4),
    )


class _StreamParameterUnion(ctypes.Union):
    _fields_ = (("capture", CaptureParameters), ("raw_data", ctypes.c_uint8 * 200))


class StreamParameters(ctypes.Structure):
    _fields_ = (("type", ctypes.c_uint32), ("parm", _StreamParameterUnion))


class RequestBuffers(ctypes.Structure):
    _fields_ = (
        ("count", ctypes.c_uint32),
        ("type", ctypes.c_uint32),
        ("memory", ctypes.c_uint32),
        ("capabilities", ctypes.c_uint32),
        ("flags", ctypes.c_uint8),
        ("reserved", ctypes.c_uint8 * 3),
    )


class _Timeval(ctypes.Structure):
    _fields_ = (("tv_sec", ctypes.c_long), ("tv_usec", ctypes.c_long))


class _Timecode(ctypes.Structure):
    _fields_ = (
        ("type", ctypes.c_uint32),
        ("flags", ctypes.c_uint32),
        ("frames", ctypes.c_uint8),
        ("seconds", ctypes.c_uint8),
        ("minutes", ctypes.c_uint8),
        ("hours", ctypes.c_uint8),
        ("userbits", ctypes.c_uint8 * 4),
    )


class _BufferMemory(ctypes.Union):
    _fields_ = (
        ("offset", ctypes.c_uint32),
        ("userptr", ctypes.c_ulong),
        ("planes", ctypes.c_void_p),
        ("fd", ctypes.c_int32),
    )


class Buffer(ctypes.Structure):
    _fields_ = (
        ("index", ctypes.c_uint32),
        ("type", ctypes.c_uint32),
        ("bytesused", ctypes.c_uint32),
        ("flags", ctypes.c_uint32),
        ("field", ctypes.c_uint32),
        ("timestamp", _Timeval),
        ("timecode", _Timecode),
        ("sequence", ctypes.c_uint32),
        ("memory", ctypes.c_uint32),
        ("m", _BufferMemory),
        ("length", ctypes.c_uint32),
        ("reserved2", ctypes.c_uint32),
        ("request_fd", ctypes.c_int32),
    )


VIDIOC_QUERYCAP: Final = _ioc(_IOC_READ, 0, ctypes.sizeof(Capability))
VIDIOC_ENUM_FMT: Final = _ioc(_IOC_READ | _IOC_WRITE, 2, ctypes.sizeof(FormatDescription))
VIDIOC_S_FMT: Final = _ioc(_IOC_READ | _IOC_WRITE, 5, ctypes.sizeof(Format))
VIDIOC_REQBUFS: Final = _ioc(_IOC_READ | _IOC_WRITE, 8, ctypes.sizeof(RequestBuffers))
VIDIOC_QUERYBUF: Final = _ioc(_IOC_READ | _IOC_WRITE, 9, ctypes.sizeof(Buffer))
VIDIOC_QBUF: Final = _ioc(_IOC_READ | _IOC_WRITE, 15, ctypes.sizeof(Buffer))
VIDIOC_DQBUF: Final = _ioc(_IOC_READ | _IOC_WRITE, 17, ctypes.sizeof(Buffer))
VIDIOC_S_PARM: Final = _ioc(_IOC_READ | _IOC_WRITE, 22, ctypes.sizeof(StreamParameters))
VIDIOC_STREAMON: Final = _ioc(_IOC_WRITE, 18, ctypes.sizeof(ctypes.c_int))
VIDIOC_STREAMOFF: Final = _ioc(_IOC_WRITE, 19, ctypes.sizeof(ctypes.c_int))


# --- what the device code needs from the system (replaced in the tests) -------------------


class Mapped(Protocol):
    """A mapped buffer of the driver (:class:`mmap.mmap`)."""

    def __getitem__(self, index: slice, /) -> bytes: ...

    def close(self) -> None: ...


class System(Protocol):
    def open(self, path: str) -> int: ...

    def close(self, fd: int) -> None: ...

    def ioctl(self, fd: int, request: int, arg: Any) -> None: ...

    def map(self, fd: int, length: int, offset: int) -> Mapped: ...

    def wait(self, fd: int, timeout_s: float) -> bool:
        """``True`` once a picture is ready, ``False`` after ``timeout_s``."""
        ...


class LinuxSystem:
    def open(self, path: str) -> int:
        return os.open(path, os.O_RDWR | os.O_NONBLOCK | os.O_CLOEXEC)

    def close(self, fd: int) -> None:
        os.close(fd)

    def ioctl(self, fd: int, request: int, arg: Any) -> None:
        fcntl.ioctl(fd, request, arg)

    def map(self, fd: int, length: int, offset: int) -> Mapped:
        # trackfd=False: no copy of the descriptor that could keep the webcam open
        return mmap.mmap(fd, length, mmap.MAP_SHARED, mmap.PROT_READ, offset=offset, trackfd=False)

    def wait(self, fd: int, timeout_s: float) -> bool:
        readable, _, _ = select.select([fd], [], [], timeout_s)
        return bool(readable)


# --- one device ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CameraInfo:
    path: str
    driver: str
    card: str
    bus: str
    formats: tuple[str, ...]
    """Picture formats as four letters (``MJPG``, ``YUYV``)."""

    @property
    def jpeg(self) -> bool:
        return any(fourcc_text(code) in self.formats for code in JPEG_FORMATS)


class VideoDevice:
    """An open ``/dev/videoN``; :meth:`snapshot` takes one JPEG picture."""

    def __init__(self, path: str, system: System) -> None:
        self.path = path
        self.system = system
        try:
            self.fd = system.open(path)
        except OSError as exc:
            raise _open_error(path, exc) from exc
        self._maps: list[Mapped] = []
        self._requested = False
        self._streaming = False

    def close(self) -> None:
        """Stop, unmap and free the buffers, then close: the next picture finds it free."""
        try:
            with contextlib.suppress(OSError):
                self._stop()
            maps, self._maps = self._maps, []
            for mapped in maps:
                mapped.close()
            if self._requested:
                self._requested = False
                free = RequestBuffers(count=0, type=BUF_TYPE_VIDEO_CAPTURE, memory=MEMORY_MMAP)
                with contextlib.suppress(OSError):
                    self.system.ioctl(self.fd, VIDIOC_REQBUFS, free)
        finally:
            self.system.close(self.fd)

    def __enter__(self) -> "VideoDevice":
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def _ioctl(self, request: int, arg: Any, doing: str) -> None:
        try:
            self.system.ioctl(self.fd, request, arg)
        except OSError as exc:
            raise _ioctl_error(self.path, doing, exc) from exc

    # --- what it is ------------------------------------------------------------------

    def info(self) -> CameraInfo:
        cap = Capability()
        self._ioctl(VIDIOC_QUERYCAP, cap, "abfragen")
        caps = cap.device_caps if cap.capabilities & CAP_DEVICE_CAPS else cap.capabilities
        formats: tuple[str, ...] = ()
        if caps & CAP_VIDEO_CAPTURE and caps & CAP_STREAMING:
            formats = tuple(fourcc_text(code) for code in self._formats())
        return CameraInfo(
            self.path,
            cap.driver.decode("ascii", "replace"),
            cap.card.decode("utf-8", "replace"),
            cap.bus_info.decode("ascii", "replace"),
            formats,
        )

    def _formats(self) -> Iterator[int]:
        for index in range(64):
            description = FormatDescription(index=index, type=BUF_TYPE_VIDEO_CAPTURE)
            try:
                self.system.ioctl(self.fd, VIDIOC_ENUM_FMT, description)
            except OSError as exc:
                if exc.errno == errno.EINVAL:
                    return  # no more formats
                raise _ioctl_error(self.path, "abfragen", exc) from exc
            yield description.pixelformat

    # --- a picture -------------------------------------------------------------------

    def snapshot(self, width: int, height: int, skip: int = SKIP_FRAMES) -> bytes:
        """One JPEG picture after ``skip`` thrown away; raises :class:`CameraError`."""
        info = self.info()
        if not info.formats:
            raise CameraError(f"{self.path} ist keine Kamera ({info.card or info.driver}).")
        code = next((c for c in JPEG_FORMATS if fourcc_text(c) in info.formats), None)
        if code is None:
            raise CameraError(
                f"Die Webcam unter {self.path} liefert kein JPEG, nur {', '.join(info.formats)}. "
                "ReifeOS braucht eine Webcam mit MJPEG (das können fast alle USB-Webcams)."
            )
        self._set_format(code, width, height)
        self._set_frame_rate(FRAMES_PER_S)
        self._start()
        try:
            until = time.monotonic() + SKIP_MAX_S
            for _ in range(skip):
                self._frame()
                if time.monotonic() >= until:
                    break
            return complete_jpeg(self._frame())
        finally:
            self._stop()

    def _set_format(self, code: int, width: int, height: int) -> None:
        wanted = Format(type=BUF_TYPE_VIDEO_CAPTURE)
        wanted.fmt.pix.width = width
        wanted.fmt.pix.height = height
        wanted.fmt.pix.pixelformat = code
        wanted.fmt.pix.field = FIELD_ANY
        self._ioctl(VIDIOC_S_FMT, wanted, "einstellen")
        if wanted.fmt.pix.pixelformat != code:
            raise CameraError(f"Die Webcam unter {self.path} lässt sich nicht auf JPEG stellen.")

    def _set_frame_rate(self, per_s: int) -> None:
        """Like ``fswebcam --fps``; a webcam that cannot be asked keeps its own rate."""
        wanted = StreamParameters(type=BUF_TYPE_VIDEO_CAPTURE)
        wanted.parm.capture.timeperframe = Fraction(1, per_s)
        with contextlib.suppress(OSError):
            self.system.ioctl(self.fd, VIDIOC_S_PARM, wanted)

    def _start(self) -> None:
        request = RequestBuffers(count=BUFFERS, type=BUF_TYPE_VIDEO_CAPTURE, memory=MEMORY_MMAP)
        self._ioctl(VIDIOC_REQBUFS, request, "vorbereiten")
        self._requested = True
        if request.count < 1:
            raise CameraError(f"Die Webcam unter {self.path} gibt keinen Bildspeicher.")
        for index in range(request.count):
            buffer = Buffer(index=index, type=BUF_TYPE_VIDEO_CAPTURE, memory=MEMORY_MMAP)
            self._ioctl(VIDIOC_QUERYBUF, buffer, "vorbereiten")
            try:
                mapped = self.system.map(self.fd, buffer.length, buffer.m.offset)
            except OSError as exc:
                raise _ioctl_error(self.path, "vorbereiten", exc) from exc
            self._maps.append(mapped)
            self._ioctl(VIDIOC_QBUF, buffer, "vorbereiten")
        self._ioctl(VIDIOC_STREAMON, ctypes.c_int(BUF_TYPE_VIDEO_CAPTURE), "starten")
        self._streaming = True

    def _stop(self) -> None:
        if not self._streaming:
            return
        self._streaming = False
        self.system.ioctl(self.fd, VIDIOC_STREAMOFF, ctypes.c_int(BUF_TYPE_VIDEO_CAPTURE))

    def _frame(self) -> bytes:
        """The next good picture."""
        for _ in range(BAD_FRAMES_MAX):
            if not self.system.wait(self.fd, FRAME_TIMEOUT_S):
                raise CameraError(
                    f"Die Webcam unter {self.path} liefert keine Bilder "
                    f"(nichts in {FRAME_TIMEOUT_S:.0f} s)."
                )
            buffer = Buffer(type=BUF_TYPE_VIDEO_CAPTURE, memory=MEMORY_MMAP)
            try:
                self.system.ioctl(self.fd, VIDIOC_DQBUF, buffer)
            except BlockingIOError:
                continue
            except OSError as exc:
                raise _ioctl_error(self.path, "auslesen", exc) from exc
            index, used = int(buffer.index), int(buffer.bytesused)
            data = self._maps[index][0:used] if index < len(self._maps) else b""
            self._ioctl(VIDIOC_QBUF, buffer, "auslesen")
            if not buffer.flags & BUF_FLAG_ERROR and data.startswith(SOI):
                return data
        raise CameraError(f"Die Webcam unter {self.path} liefert nur kaputte Bilder.")


class CameraBusyError(CameraError):
    """Another program has the webcam (or a picture before is not quite finished)."""


def _busy(path: str) -> CameraBusyError:
    return CameraBusyError(
        f"Die Webcam unter {path} wird gerade von einem anderen Programm benutzt."
    )


def _open_error(path: str, exc: OSError) -> CameraError:
    match exc.errno:
        case errno.ENOENT | errno.ENODEV | errno.ENXIO:
            return CameraError(f"Keine Webcam unter {path} (eingesteckt?).")
        case errno.EACCES | errno.EPERM:
            return CameraError(f"Kein Zugriff auf {path}: Der Dienst braucht die Gruppe video.")
        case errno.EBUSY:
            return _busy(path)
    return CameraError(f"Die Webcam unter {path} lässt sich nicht öffnen: {exc.strerror or exc}.")


def _ioctl_error(path: str, doing: str, exc: OSError) -> CameraError:
    match exc.errno:
        case errno.EBUSY:
            return _busy(path)
        case errno.ENODEV | errno.ENXIO | errno.EIO:
            return CameraError(f"Die Webcam unter {path} ist nicht mehr da (abgezogen?).")
    return CameraError(f"Die Webcam unter {path} lässt sich nicht {doing}: {exc.strerror or exc}.")


# --- finding the camera -------------------------------------------------------------------


def device_paths(directory: Path = DEVICE_DIR) -> list[str]:
    """``/dev/video0``, ``/dev/video1``, ... in the order of their numbers."""

    def number(path: Path) -> int:
        digits = path.name.removeprefix("video")
        return int(digits) if digits.isdigit() else 1 << 30

    return [str(path) for path in sorted(directory.glob(DEVICE_GLOB), key=number)]


def list_cameras(paths: Sequence[str], system: System) -> list[CameraInfo | CameraError]:
    """What each device is, or why it cannot be asked."""
    found: list[CameraInfo | CameraError] = []
    for path in paths:
        try:
            with VideoDevice(path, system) as device:
                found.append(device.info())
        except CameraError as exc:
            found.append(exc)
    return found


def find_camera(paths: Sequence[str], system: System) -> str:
    """The first device that delivers JPEG pictures; :class:`CameraError` without one.

    Devices after it stay closed: the Pi's own (codec, ISP) set up the graphics chip on
    every open.
    """
    problems: list[str] = []
    for path in paths:
        try:
            with VideoDevice(path, system) as device:
                info = device.info()
        except CameraError as exc:
            problems.append(str(exc))
            continue
        if info.jpeg:
            return path
    if not paths:
        raise CameraError("Keine Webcam gefunden (kein Gerät /dev/video*). Eingesteckt?")
    detail = f" {problems[0]}" if problems else ""
    raise CameraError(f"Keine Webcam mit JPEG-Bildern unter {', '.join(paths)}.{detail}")


def take_picture(
    path: str | None,
    width: int,
    height: int,
    *,
    system: System | None = None,
    paths: Callable[[], list[str]] = device_paths,
    skip: int = SKIP_FRAMES,
    sleep: Callable[[float], None] = time.sleep,
) -> tuple[str, bytes]:
    """One picture from ``path`` (``None``: the first camera found) and where it came from.

    Busy is tried again for a few seconds: at the cabinet (23.12.2026) a second picture
    right after the first one found the webcam busy, a little later it was free again.
    """
    system = system or LinuxSystem()
    device = path or find_camera(paths(), system)
    for attempt in range(1, BUSY_TRIES + 1):
        try:
            with VideoDevice(device, system) as camera:
                return device, camera.snapshot(width, height, skip)
        except CameraBusyError:
            if attempt == BUSY_TRIES:
                raise
            logger.info("Webcam %s busy, trying again in %.1f s", device, BUSY_RETRY_S)
            sleep(BUSY_RETRY_S)
    raise AssertionError("unreachable")  # pragma: no cover


# --- JPEG ---------------------------------------------------------------------------------

SOI: Final = b"\xff\xd8"
SOS: Final = 0xDA
DHT: Final = 0xC4
EOI: Final = 0xD9
STANDALONE: Final = frozenset({0x01, *range(0xD0, 0xD8)})
"""Markers without a length (TEM, RST0 to RST7)."""

# The standard Huffman tables, JPEG standard (ITU-T T.81) appendix K.3: (class and id,
# number of codes per length 1..16, symbols)
STANDARD_TABLES: Final = (
    (0x00, (0, 1, 5, 1, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0, 0, 0), bytes(range(12))),
    (
        0x10,
        (0, 2, 1, 3, 3, 2, 4, 3, 5, 5, 4, 4, 0, 0, 1, 0x7D),
        bytes.fromhex(
            "01020300041105122131410613516107227114328191a1082342b1c11552d1f0"
            "2433627282090a161718191a25262728292a3435363738393a43444546474849"
            "4a535455565758595a636465666768696a737475767778797a83848586878889"
            "8a92939495969798999aa2a3a4a5a6a7a8a9aab2b3b4b5b6b7b8b9bac2c3c4c5"
            "c6c7c8c9cad2d3d4d5d6d7d8d9dae1e2e3e4e5e6e7e8e9eaf1f2f3f4f5f6f7f8"
            "f9fa"
        ),
    ),
    (0x01, (0, 3, 1, 1, 1, 1, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0), bytes(range(12))),
    (
        0x11,
        (0, 2, 1, 2, 4, 4, 3, 4, 7, 5, 4, 4, 0, 1, 2, 0x77),
        bytes.fromhex(
            "000102031104052131061241510761711322328108144291a1b1c109233352f0"
            "156272d10a162434e125f11718191a262728292a35363738393a434445464748"
            "494a535455565758595a636465666768696a737475767778797a828384858687"
            "88898a92939495969798999aa2a3a4a5a6a7a8a9aab2b3b4b5b6b7b8b9bac2c3"
            "c4c5c6c7c8c9cad2d3d4d5d6d7d8d9dae2e3e4e5e6e7e8e9eaf2f3f4f5f6f7f8"
            "f9fa"
        ),
    ),
)


def standard_dht() -> bytes:
    """One DHT segment with the four standard tables."""
    body = b"".join(bytes([key, *bits]) + symbols for key, bits, symbols in STANDARD_TABLES)
    return bytes([0xFF, DHT]) + (len(body) + 2).to_bytes(2, "big") + body


def segments(picture: bytes) -> Iterator[tuple[int, int, int]]:
    """``(marker, start, end)`` of each segment up to and including SOS."""
    position = len(SOI)
    while position + 4 <= len(picture):
        if picture[position] != 0xFF:
            raise CameraError("Die Webcam liefert kein gültiges JPEG.")
        marker = picture[position + 1]
        if marker == 0xFF:  # fill byte
            position += 1
            continue
        if marker in STANDALONE:
            yield marker, position, position + 2
            position += 2
            continue
        length = int.from_bytes(picture[position + 2 : position + 4], "big")
        end = position + 2 + length
        yield marker, position, end
        if marker in (SOS, EOI):
            return
        position = end


def complete_jpeg(picture: bytes) -> bytes:
    """``picture`` with the standard Huffman tables if the webcam left them out."""
    if not picture.startswith(SOI):
        raise CameraError("Die Webcam liefert kein gültiges JPEG.")
    for marker, start, _ in segments(picture):
        if marker == DHT:
            return picture
        if marker == SOS:
            return picture[:start] + standard_dht() + picture[start:]
    raise CameraError("Die Webcam liefert ein unvollständiges JPEG.")


SOF: Final = frozenset(range(0xC0, 0xD0)) - {DHT, 0xC8, 0xCC}
"""Start-of-frame markers: they carry the size of the picture."""


def jpeg_size(picture: bytes) -> tuple[int, int]:
    """Width and height of a JPEG picture; raises :class:`CameraError` if there is none."""
    for marker, start, end in segments(picture):
        if marker in SOF and end - start >= 9:
            height = int.from_bytes(picture[start + 5 : start + 7], "big")
            width = int.from_bytes(picture[start + 7 : start + 9], "big")
            return width, height
    raise CameraError("Das JPEG der Webcam hat keine Bildgröße.")
