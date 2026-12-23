# SPDX-License-Identifier: GPL-3.0-only
"""Still pictures from a USB webcam through V4L2 (step 3.6), against a stand-in driver."""

import asyncio
import ctypes
import errno
import logging
import threading
from pathlib import Path

import pytest

from fakevideo import MJPG, PICTURE, YUYV, FakeVideo, frame, kernel, tables, without_tables
from reifeos.hardware import CameraError, v4l2
from reifeos.hardware.v4l2 import (
    BUF_FLAG_ERROR,
    CAP_STREAMING,
    DHT,
    SOS,
    STANDARD_TABLES,
    Buffer,
    CameraBusyError,
    Capability,
    Format,
    FormatDescription,
    RequestBuffers,
    StreamParameters,
    complete_jpeg,
    device_paths,
    find_camera,
    fourcc,
    jpeg_size,
    list_cameras,
    segments,
    take_picture,
)
from reifeos.hardware.webcam import V4l2Camera

# --- the kernel interface ------------------------------------------------------------------


@pytest.mark.skipif(ctypes.sizeof(ctypes.c_long) != 8, reason="numbers of 64-bit Linux")
def test_ioctl_numbers_as_in_videodev2_h() -> None:
    assert [ctypes.sizeof(t) for t in (Capability, FormatDescription, Format, Buffer)] == [
        104,
        64,
        208,
        88,
    ]
    assert ctypes.sizeof(RequestBuffers) == 20
    assert ctypes.sizeof(StreamParameters) == 204
    assert v4l2.VIDIOC_QUERYCAP == 0x80685600
    assert v4l2.VIDIOC_ENUM_FMT == 0xC0405602
    assert v4l2.VIDIOC_S_FMT == 0xC0D05605
    assert v4l2.VIDIOC_REQBUFS == 0xC0145608
    assert v4l2.VIDIOC_QUERYBUF == 0xC0585609
    assert v4l2.VIDIOC_QBUF == 0xC058560F
    assert v4l2.VIDIOC_DQBUF == 0xC0585611
    assert v4l2.VIDIOC_STREAMON == 0x40045612
    assert v4l2.VIDIOC_STREAMOFF == 0x40045613
    assert v4l2.VIDIOC_S_PARM == 0xC0CC5616
    assert fourcc("MJPG") == 0x47504A4D


# --- JPEG ----------------------------------------------------------------------------------


def test_the_standard_tables_are_those_of_libjpeg() -> None:
    assert tables(PICTURE) == [(key, bits, symbols) for key, bits, symbols in STANDARD_TABLES]


def test_missing_tables_are_put_in() -> None:
    stripped = without_tables(PICTURE)
    assert tables(stripped) == []
    completed = complete_jpeg(stripped)
    assert tables(completed) == tables(PICTURE)
    markers = [marker for marker, _, _ in segments(completed)]
    assert markers.index(DHT) == markers.index(SOS) - 1
    assert completed.endswith(PICTURE[-200:])  # the picture data itself is untouched
    assert complete_jpeg(PICTURE) == PICTURE  # complete ones stay as they are


@pytest.mark.parametrize(
    ("picture", "message"),
    [
        (b"\x00\x01\x02", "kein gültiges JPEG"),
        (PICTURE[:20], "unvollständiges JPEG"),
        (b"\xff\xd8\x00\x00\x00\x00", "kein gültiges JPEG"),
    ],
)
def test_broken_pictures(picture: bytes, message: str) -> None:
    with pytest.raises(CameraError, match=message):
        complete_jpeg(picture)


# --- a picture -----------------------------------------------------------------------------


def test_the_picture_after_twenty_thrown_away() -> None:
    """Pi-Ager: ``fswebcam --fps 30 -r 640x480 -S 20``."""
    video = FakeVideo()
    system = kernel(video0=video)
    device, picture = take_picture(None, 640, 480, system=system, paths=lambda: ["/dev/video0"])
    assert device == "/dev/video0"
    assert picture == complete_jpeg(frame(21))
    assert video.asked == (640, 480, MJPG)
    assert video.frame_rate == (1, 30)
    assert (video.streaming, video.stops) == (False, 1)
    assert system.open_fds == {}  # closed again
    assert all(mapped.closed for mapped in system.mapped)
    assert len(system.mapped) == 3
    assert video.freed == [True]  # buffers given back after unmapping, before closing


def test_a_busy_webcam_is_asked_again(caplog: pytest.LogCaptureFixture) -> None:
    """At the cabinet a second picture right after the first found the webcam busy."""
    caplog.set_level(logging.INFO, "reifeos.hardware.v4l2")
    video, sleeps = FakeVideo(busy=3), list[float]()
    system = kernel(video0=video)
    _, picture = take_picture("/dev/video0", 640, 480, system=system, sleep=sleeps.append)
    assert picture == complete_jpeg(frame(21))
    assert sleeps == [v4l2.BUSY_RETRY_S] * 3
    assert video.opens == 4
    assert system.open_fds == {}
    assert caplog.text.count("Webcam /dev/video0 busy, trying again") == 3


def test_a_webcam_that_stays_busy() -> None:
    video, sleeps = FakeVideo(busy=100), list[float]()
    with pytest.raises(CameraBusyError, match="anderen Programm"):
        take_picture("/dev/video0", 640, 480, system=kernel(video0=video), sleep=sleeps.append)
    assert len(sleeps) == v4l2.BUSY_TRIES - 1
    assert sum(sleeps) == pytest.approx(4.5)


def test_a_webcam_without_frame_rate_setting_keeps_its_own() -> None:
    video = FakeVideo(parm_error=errno.ENOTTY)
    _, picture = take_picture("/dev/video0", 640, 480, system=kernel(video0=video))
    assert picture == complete_jpeg(frame(21))
    assert video.frame_rate is None


def test_a_slow_webcam_is_not_waited_for_long(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(v4l2, "SKIP_MAX_S", 0.0)
    _, picture = take_picture("/dev/video0", 640, 480, system=kernel(video0=FakeVideo()))
    assert picture == complete_jpeg(frame(2))


def test_picture_size() -> None:
    assert jpeg_size(PICTURE) == (160, 120)
    with pytest.raises(CameraError, match="keine Bildgröße"):
        jpeg_size(b"\xff\xd8\xff\xda\x00\x02")


def test_damaged_pictures_are_skipped() -> None:
    video = FakeVideo(flags={21: BUF_FLAG_ERROR, 22: BUF_FLAG_ERROR})
    _, picture = take_picture("/dev/video0", 640, 480, system=kernel(video0=video))
    assert picture == complete_jpeg(frame(23))

    video = FakeVideo(flags=dict.fromkeys(range(1, 100), BUF_FLAG_ERROR))
    with pytest.raises(CameraError, match="nur kaputte Bilder"):
        take_picture("/dev/video0", 640, 480, system=kernel(video0=video), skip=0)


@pytest.mark.parametrize(
    ("video", "message"),
    [
        (FakeVideo(formats=(YUYV,)), "liefert kein JPEG, nur YUYV"),
        (FakeVideo(caps=0x8000, formats=()), "/dev/video0 ist keine Kamera"),
        (FakeVideo(open_error=errno.EACCES), "Gruppe video"),
        (FakeVideo(open_error=errno.EBUSY), "anderen Programm"),
        (FakeVideo(streamon_error=errno.EBUSY), "anderen Programm"),
        (FakeVideo(dqbuf_error=errno.ENODEV), "nicht mehr da"),
        (FakeVideo(silent=True), "liefert keine Bilder"),
    ],
)
def test_problems(video: FakeVideo, message: str) -> None:
    system = kernel(video0=video)
    with pytest.raises(CameraError, match=message):
        take_picture("/dev/video0", 640, 480, system=system, sleep=lambda s: None)
    assert system.open_fds == {}
    assert not video.streaming
    assert all(mapped.closed for mapped in system.mapped)
    assert all(video.freed)  # each try gave its buffers back


def test_a_missing_device() -> None:
    with pytest.raises(CameraError, match="Keine Webcam unter /dev/video4"):
        take_picture("/dev/video4", 640, 480, system=kernel())


# --- finding the camera --------------------------------------------------------------------


def test_the_pis_own_devices_are_passed_over() -> None:
    codec = FakeVideo(driver="bcm2835-codec", caps=0x8000 | CAP_STREAMING, formats=())
    system = kernel(
        video10=codec,
        video13=FakeVideo(driver="bcm2835-isp", formats=(fourcc("YU12"),)),
        video0=FakeVideo(caps=0x00800000 | CAP_STREAMING, formats=()),  # UVC metadata
        video1=FakeVideo(open_error=errno.EACCES),
        video2=FakeVideo(card="HD Webcam"),
    )
    paths = ["/dev/video0", "/dev/video1", "/dev/video2", "/dev/video10", "/dev/video13"]
    assert find_camera(paths, system) == "/dev/video2"
    assert codec.opens == 0  # devices after the webcam stay closed
    entries = list_cameras(paths, system)
    assert isinstance(entries[1], CameraError)
    info = entries[2]
    assert not isinstance(info, CameraError)
    assert (info.driver, info.card, info.formats, info.jpeg) == (
        "uvcvideo",
        "HD Webcam",
        ("YUYV", "MJPG"),
        True,
    )
    with pytest.raises(CameraError, match="Keine Webcam mit JPEG-Bildern unter /dev/video10"):
        find_camera(["/dev/video10", "/dev/video1"], system)
    with pytest.raises(CameraError, match="kein Gerät /dev/video"):
        find_camera([], system)


def test_device_order(tmp_path: Path) -> None:
    for name in ("video10", "video2", "video0", "video-x", "vchiq"):
        (tmp_path / name).touch()
    assert device_paths(tmp_path) == [
        str(tmp_path / name) for name in ("video0", "video2", "video10", "video-x")
    ]


# --- in the service ------------------------------------------------------------------------


def test_requests_at_the_same_time_share_one_picture(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, "reifeos.hardware.webcam")
    calls: list[tuple[str | None, int, int]] = []
    release = threading.Event()

    def take(device: str | None, width: int, height: int) -> tuple[str, bytes]:
        calls.append((device, width, height))
        release.wait(5)
        return "/dev/video2", PICTURE

    camera = V4l2Camera(None, 320, 240, take=take)

    async def run() -> list[bytes]:
        waiting = [asyncio.create_task(camera.snapshot()) for _ in range(3)]
        await asyncio.sleep(0.05)
        release.set()
        pictures = await asyncio.gather(*waiting)
        pictures.append(await camera.snapshot())  # a new one afterwards
        return pictures

    assert asyncio.run(run()) == [PICTURE] * 4
    assert calls == [(None, 320, 240)] * 2
    assert caplog.text.count("Webcam on /dev/video2") == 1


def test_a_fresh_picture_is_not_the_one_already_being_taken() -> None:
    """The timelapse turns the light on first: a picture begun before that is dark."""
    begun: list[int] = []
    release = threading.Event()

    def take(device: str | None, width: int, height: int) -> tuple[str, bytes]:
        begun.append(len(begun) + 1)
        number = begun[-1]
        release.wait(5)
        return "/dev/video0", b"%d" % number

    camera = V4l2Camera("/dev/video0", take=take)

    async def run() -> list[bytes]:
        browser = asyncio.create_task(camera.snapshot())
        await asyncio.sleep(0.05)
        fresh = asyncio.create_task(camera.snapshot(fresh=True))
        await asyncio.sleep(0.05)
        assert begun == [1]  # one after the other, the webcam can do only one
        release.set()
        return [await browser, await fresh, await camera.snapshot(fresh=True)]

    assert asyncio.run(run()) == [b"1", b"2", b"3"]


def test_a_failure_reaches_every_caller() -> None:
    def take(device: str | None, width: int, height: int) -> tuple[str, bytes]:
        raise CameraError("Keine Webcam unter /dev/video0 (eingesteckt?).")

    camera = V4l2Camera("/dev/video0", take=take)

    async def run() -> tuple[BaseException | bytes, ...]:
        return await asyncio.gather(camera.snapshot(), camera.snapshot(), return_exceptions=True)

    results = asyncio.run(run())
    assert [str(r) for r in results] == ["Keine Webcam unter /dev/video0 (eingesteckt?)."] * 2
