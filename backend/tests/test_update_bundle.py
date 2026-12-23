# SPDX-License-Identifier: GPL-3.0-only
"""The update file of a release (step 5.2)."""

import io
import json
import re
import tarfile
from pathlib import Path

import pytest

from reifeos.update.bundle import BundleError, bundle_name, create, main, unpack

DEPLOY = Path(__file__).parents[1] / "deploy"


def make_bundle(tmp_path: Path, version: str = "0.8.1") -> Path:
    """An update file as the release workflow builds it, with a made-up package."""
    wheel = tmp_path / "dist" / f"reifeos-{version}-py3-none-any.whl"
    wheel.parent.mkdir(parents=True, exist_ok=True)
    wheel.write_bytes(b"PK wheel " + version.encode())
    requirements = wheel.parent / "requirements.txt"
    requirements.write_text("fastapi==1.0 --hash=sha256:00\n", encoding="utf-8")
    return create(
        tmp_path / "release",
        version=version,
        wheel=wheel,
        requirements=requirements,
        deploy_dir=DEPLOY,
    )


def rewrite(archive: Path, change: dict[str, bytes | None]) -> None:
    """Replace (or with ``None`` drop) members of the archive, keeping the rest."""
    members = []
    with tarfile.open(archive) as old:
        for member in old.getmembers():
            data = old.extractfile(member).read() if member.isfile() else None  # type: ignore[union-attr]
            members.append((member, data))
    with tarfile.open(archive, "w:gz") as new:
        for member, data in members:
            if member.name in change:
                data = change.pop(member.name)
                if data is None:
                    continue
                member.size = len(data)
            new.addfile(member, None if data is None else io.BytesIO(data))
        for name, data in change.items():
            assert data is not None
            info = tarfile.TarInfo(name)
            info.size = len(data)
            new.addfile(info, io.BytesIO(data))


def test_a_built_bundle_unpacks_and_checks(tmp_path: Path) -> None:
    archive = make_bundle(tmp_path)
    assert archive.name == bundle_name("0.8.1") == "reifeos-0.8.1-update.tar.gz"

    bundle = unpack(archive, tmp_path / "unpacked")
    assert bundle.version == "0.8.1"
    assert bundle.wheel.name == "reifeos-0.8.1-py3-none-any.whl"
    assert bundle.requirements.read_text("utf-8").startswith("fastapi==1.0")
    assert bundle.install_script.stat().st_mode & 0o111
    shipped = {path.name for path in DEPLOY.iterdir()} - {"deploy.sh"}
    assert {path.name for path in bundle.deploy.iterdir()} == shipped


def test_deploy_sh_stays_on_the_pc(tmp_path: Path) -> None:
    with tarfile.open(make_bundle(tmp_path)) as archive:
        names = archive.getnames()
    assert "reifeos-0.8.1/deploy/install.sh" in names
    assert not any(name.endswith("deploy.sh") for name in names)


def test_a_changed_file_is_refused(tmp_path: Path) -> None:
    archive = make_bundle(tmp_path)
    rewrite(archive, {"reifeos-0.8.1/deploy/install.sh": b"#!/bin/sh\nrm -rf /\n"})
    with pytest.raises(BundleError, match=re.escape("Prüfsumme von deploy/install.sh")):
        unpack(archive, tmp_path / "unpacked")


def test_an_extra_file_is_refused(tmp_path: Path) -> None:
    archive = make_bundle(tmp_path)
    rewrite(archive, {"reifeos-0.8.1/deploy/evil.service": b"[Service]\n"})
    with pytest.raises(BundleError, match=re.escape("zu viel: deploy/evil.service")):
        unpack(archive, tmp_path / "unpacked")


def test_a_missing_file_is_refused(tmp_path: Path) -> None:
    archive = make_bundle(tmp_path)
    rewrite(archive, {"reifeos-0.8.1/requirements.txt": None})
    with pytest.raises(BundleError, match=re.escape("fehlt: requirements.txt")):
        unpack(archive, tmp_path / "unpacked")


def test_links_are_refused(tmp_path: Path) -> None:
    rebuilt = tmp_path / "links.tar.gz"
    with tarfile.open(rebuilt, "w:gz") as new:
        link = tarfile.TarInfo("reifeos-0.8.1/deploy/install.sh")
        link.type = tarfile.SYMTYPE
        link.linkname = "/bin/sh"
        new.addfile(link)
    with pytest.raises(BundleError, match="Unerwarteter Eintrag"):
        unpack(rebuilt, tmp_path / "unpacked")


@pytest.mark.parametrize("name", ["../evil", "/etc/evil", "reifeos-0.8.1/../../evil"])
def test_paths_outside_are_refused(tmp_path: Path, name: str) -> None:
    archive = tmp_path / "evil.tar.gz"
    with tarfile.open(archive, "w:gz") as new:
        info = tarfile.TarInfo(name)
        info.size = 1
        new.addfile(info, io.BytesIO(b"x"))
    with pytest.raises(BundleError, match="Unerwarteter Pfad"):
        unpack(archive, tmp_path / "unpacked")
    assert not (tmp_path / "evil").exists()


def test_an_unknown_format_is_refused(tmp_path: Path) -> None:
    archive = make_bundle(tmp_path)
    with tarfile.open(archive) as old:
        manifest = json.load(old.extractfile("reifeos-0.8.1/manifest.json"))  # type: ignore[arg-type]
    manifest["format"] = 2
    rewrite(archive, {"reifeos-0.8.1/manifest.json": json.dumps(manifest).encode()})
    with pytest.raises(BundleError, match="unbekanntes Format"):
        unpack(archive, tmp_path / "unpacked")


def test_the_folder_must_match_the_version(tmp_path: Path) -> None:
    archive = make_bundle(tmp_path)
    with tarfile.open(archive) as old:
        manifest = json.load(old.extractfile("reifeos-0.8.1/manifest.json"))  # type: ignore[arg-type]
    manifest["version"] = "0.9.0"
    rewrite(archive, {"reifeos-0.8.1/manifest.json": json.dumps(manifest).encode()})
    with pytest.raises(BundleError, match=re.escape("passt nicht zur Version 0.9.0")):
        unpack(archive, tmp_path / "unpacked")


def test_not_an_archive(tmp_path: Path) -> None:
    archive = tmp_path / "reifeos-0.8.1-update.tar.gz"
    archive.write_bytes(b"<html>Not Found</html>")
    with pytest.raises(BundleError, match="beschädigt"):
        unpack(archive, tmp_path / "unpacked")


def test_create_wants_the_matching_package(tmp_path: Path) -> None:
    wheel = tmp_path / "reifeos-0.8.0-py3-none-any.whl"
    wheel.write_bytes(b"PK")
    with pytest.raises(BundleError, match=re.escape("nicht das ReifeOS-Paket für 0.8.1")):
        create(tmp_path, version="0.8.1", wheel=wheel, requirements=wheel, deploy_dir=DEPLOY)
    with pytest.raises(BundleError, match="keine Versionsnummer"):
        create(tmp_path, version="v0.8", wheel=wheel, requirements=wheel, deploy_dir=DEPLOY)


def test_command_line_of_the_release_workflow(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    wheel = tmp_path / "reifeos-0.8.1-py3-none-any.whl"
    wheel.write_bytes(b"PK")
    requirements = tmp_path / "requirements.txt"
    requirements.write_text("", encoding="utf-8")
    out = tmp_path / "release"
    args = ["--version", "0.8.1", "--wheel", str(wheel), "--requirements", str(requirements)]
    assert main([*args, "--deploy", str(DEPLOY), "--out", str(out)]) == 0
    assert "reifeos-0.8.1-update.tar.gz" in capsys.readouterr().out
    assert [path.name for path in out.iterdir()] == ["reifeos-0.8.1-update.tar.gz"]
    assert main([*args, "--deploy", str(tmp_path / "nothing"), "--out", str(out)]) == 1
