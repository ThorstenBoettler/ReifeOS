# SPDX-License-Identifier: GPL-3.0-only
"""A stand-in for the kernel's video devices, for the tests of the webcam (step 3.6)."""

import errno
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from reifeos.hardware import v4l2
from reifeos.hardware.v4l2 import (
    CAP_DEVICE_CAPS,
    CAP_STREAMING,
    CAP_VIDEO_CAPTURE,
    DHT,
    Buffer,
    Capability,
    Format,
    FormatDescription,
    RequestBuffers,
    StreamParameters,
    fourcc,
    segments,
)

PICTURE = (Path(__file__).parent / "data" / "webcam-160x120.jpg").read_bytes()
MJPG, YUYV = fourcc("MJPG"), fourcc("YUYV")
CAPTURE = CAP_VIDEO_CAPTURE | CAP_STREAMING
BUFFER_SIZE = 65536


def without_tables(picture: bytes) -> bytes:
    """``picture`` as many webcams send it: without Huffman tables."""
    out, last = bytearray(), 0
    for marker, start, end in segments(picture):
        if marker == DHT:
            out += picture[last:start]
            last = end
    return bytes(out + picture[last:])


def tables(picture: bytes) -> list[tuple[int, tuple[int, ...], bytes]]:
    found = []
    for marker, start, end in segments(picture):
        if marker != DHT:
            continue
        body, position = picture[start + 4 : end], 0
        while position < len(body):
            bits = tuple(body[position + 1 : position + 17])
            symbols = body[position + 17 : position + 17 + sum(bits)]
            found.append((body[position], bits, symbols))
            position += 17 + sum(bits)
    return found


def frame(number: int) -> bytes:
    """A webcam picture that says which one it is (a comment segment)."""
    stripped = without_tables(PICTURE)
    comment = b"\xff\xfe" + (len(str(number)) + 2).to_bytes(2, "big") + str(number).encode()
    return stripped[:2] + comment + stripped[2:]


@dataclass
class FakeVideo:
    driver: str = "uvcvideo"
    card: str = "USB Camera"
    caps: int = CAPTURE
    formats: tuple[int, ...] = (YUYV, MJPG)
    frames: Iterator[bytes] = field(default_factory=lambda: map(frame, range(1, 1000)))
    flags: dict[int, int] = field(default_factory=dict)
    """Buffer flags for the picture with this number (counted from 1)."""
    open_error: int | None = None
    streamon_error: int | None = None
    dqbuf_error: int | None = None
    busy: int = 0
    """So often ``VIDIOC_S_FMT`` fails with EBUSY first (another program has it)."""
    silent: bool = False
    size: tuple[int, int] = (640, 480)
    asked: tuple[int, int, int] | None = None
    frame_rate: tuple[int, int] | None = None
    """Time per picture asked for (numerator, denominator)."""
    parm_error: int | None = None
    streaming: bool = False
    stops: int = 0
    freed: list[bool] = field(default_factory=list)
    """Each ``VIDIOC_REQBUFS`` with 0 buffers: were all buffers unmapped by then?"""
    opens: int = 0
    queued: list[int] = field(default_factory=list)
    maps: dict[int, bytearray] = field(default_factory=dict)
    delivered: int = 0


class FakeMap:
    def __init__(self, memory: bytearray) -> None:
        self.memory = memory
        self.closed = False

    def __getitem__(self, index: slice, /) -> bytes:
        return bytes(self.memory[index])

    def close(self) -> None:
        self.closed = True


class FakeKernel:
    def __init__(self, devices: dict[str, FakeVideo]) -> None:
        self.devices = devices
        self.open_fds: dict[int, FakeVideo] = {}
        self.mapped: list[FakeMap] = []
        self._next = 10

    def open(self, path: str) -> int:
        video = self.devices.get(path)
        if video is None:
            raise FileNotFoundError(errno.ENOENT, "No such file or directory", path)
        if video.open_error is not None:
            raise OSError(video.open_error, "error", path)
        self._next += 1
        video.opens += 1
        self.open_fds[self._next] = video
        return self._next

    def close(self, fd: int) -> None:
        del self.open_fds[fd]

    def map(self, fd: int, length: int, offset: int) -> FakeMap:
        video = self.open_fds[fd]
        memory = video.maps[offset // BUFFER_SIZE] = bytearray(length)
        mapped = FakeMap(memory)
        self.mapped.append(mapped)
        return mapped

    def wait(self, fd: int, timeout_s: float) -> bool:
        return not self.open_fds[fd].silent

    def ioctl(self, fd: int, request: int, arg: Any) -> None:
        video = self.open_fds[fd]
        if request == v4l2.VIDIOC_QUERYCAP:
            assert isinstance(arg, Capability)
            arg.driver, arg.card = video.driver.encode(), video.card.encode()
            arg.bus_info = b"usb-0000:01:00.0-1.2"
            arg.capabilities, arg.device_caps = video.caps | CAP_DEVICE_CAPS, video.caps
        elif request == v4l2.VIDIOC_ENUM_FMT:
            assert isinstance(arg, FormatDescription)
            if arg.index >= len(video.formats):
                raise OSError(errno.EINVAL, "Invalid argument")
            arg.pixelformat = video.formats[arg.index]
        elif request == v4l2.VIDIOC_S_FMT:
            assert isinstance(arg, Format)
            if video.busy:
                video.busy -= 1
                raise OSError(errno.EBUSY, "Device or resource busy")
            pix = arg.fmt.pix
            video.asked = (pix.width, pix.height, pix.pixelformat)
            pix.width, pix.height = video.size
        elif request == v4l2.VIDIOC_S_PARM:
            assert isinstance(arg, StreamParameters) and arg.type == v4l2.BUF_TYPE_VIDEO_CAPTURE
            assert video.asked is not None and not video.streaming  # after the format
            if video.parm_error is not None:
                raise OSError(video.parm_error, "error")
            per_frame = arg.parm.capture.timeperframe
            video.frame_rate = (per_frame.numerator, per_frame.denominator)
        elif request == v4l2.VIDIOC_REQBUFS:
            assert isinstance(arg, RequestBuffers)
            if arg.count == 0:
                assert not video.streaming
                video.freed.append(all(mapped.closed for mapped in self.mapped))
                return
            arg.count = min(arg.count, 3)
        elif request == v4l2.VIDIOC_QUERYBUF:
            assert isinstance(arg, Buffer)
            arg.length, arg.m.offset = BUFFER_SIZE, arg.index * BUFFER_SIZE
        elif request == v4l2.VIDIOC_QBUF:
            assert isinstance(arg, Buffer)
            video.queued.append(arg.index)
        elif request == v4l2.VIDIOC_DQBUF:
            assert isinstance(arg, Buffer) and video.streaming
            if video.dqbuf_error is not None:
                raise OSError(video.dqbuf_error, "error")
            index = video.queued.pop(0)
            data = next(video.frames)
            video.delivered += 1
            video.maps[index][: len(data)] = data
            arg.index, arg.bytesused = index, len(data)
            arg.flags = video.flags.get(video.delivered, 0)
        elif request == v4l2.VIDIOC_STREAMON:
            if video.streamon_error is not None:
                raise OSError(video.streamon_error, "error")
            video.streaming = True
        elif request == v4l2.VIDIOC_STREAMOFF:
            video.streaming = False
            video.stops += 1
        else:  # pragma: no cover - the code asks for nothing else
            raise AssertionError(f"unexpected ioctl {request:#x}")


def kernel(**devices: FakeVideo) -> FakeKernel:
    return FakeKernel({f"/dev/{name}": video for name, video in devices.items()})
