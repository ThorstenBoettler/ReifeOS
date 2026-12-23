#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
#
# Baut das SD-Karten-Image: Raspberry Pi OS Lite (64 Bit) mit vorinstalliertem ReifeOS
# (Schritt 5.1). Läuft als root auf einem Linux-PC, in GitHub Actions über
# .github/workflows/image.yml:
#
#   sudo image/build.sh <paket-ordner> <ausgabe-ordner>
#
# Im Paket-Ordner liegen reifeos-<version>-py3-none-any.whl und requirements.txt, so wie
# backend/deploy/deploy.sh sie baut. Nötig sind curl, xz, parted, e2fsprogs und
# qemu-user-binfmt (bis Debian 12 / Ubuntu 24.04: qemu-user-static), damit die Programme
# des Pi in der chroot-Umgebung laufen.
#
# Was passiert:
#   - Raspberry Pi OS Lite (64 Bit) laden und die Prüfsumme prüfen (image/raspios.conf)
#   - das Image um GROW_MB vergrößern, damit Python-Umgebung und Pakete Platz haben;
#     beim ersten Start wächst es ohnehin auf die ganze SD-Karte
#   - in der chroot-Umgebung backend/deploy/install.sh --image ausführen
#   - config.txt: Busse wie Pi-Ager (image/config.txt), serielle Konsole aus fürs Display
#   - Hostname "reifeos", Dienst mit echter Hardware statt Simulator
#   - packen: <ausgabe-ordner>/reifeos-<version>-raspios-arm64.img.xz und .sha256
#   - dazu die Datei für den Raspberry Pi Imager (.rpi-imager-manifest) und
#     imager-manifest.py, das sie am PC auf das ausgepackte Image zeigen lässt
#
# Benutzer, Passwort, SSH und WLAN stellt wie gewohnt der Raspberry Pi Imager ein: Das
# Image behält die Einrichtung von Raspberry Pi OS (cloud-init) beim ersten Start.

set -euo pipefail

GROW_MB=1024
HOSTNAME_DEFAULT=reifeos
LATEST=https://downloads.raspberrypi.com/raspios_lite_arm64_latest
CHROOT_PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo="$(cd "$here/.." && pwd)"

die() { echo "Fehler: $*" >&2; exit 1; }
info() { echo "==> $*"; }

[[ $EUID -eq 0 ]] || die "bitte mit sudo ausführen"
[[ $# -eq 2 ]] || die "Aufruf: sudo image/build.sh <paket-ordner> <ausgabe-ordner>"
for tool in curl xz parted losetup e2fsck resize2fs sha256sum chroot python3; do
    command -v "$tool" > /dev/null || die "$tool fehlt"
done
if [[ "$(uname -m)" != aarch64 ]]; then
    binfmt=/proc/sys/fs/binfmt_misc/qemu-aarch64
    [[ -e "$binfmt" ]] || die "Programme für aarch64 laufen hier nicht (apt install qemu-user-binfmt)"
    # F: the kernel keeps the emulator open, so it also works inside the chroot
    grep -q '^flags:.*F' "$binfmt" || die "qemu-aarch64 ist ohne Flag F eingetragen (statisches qemu nötig)"
fi

dist="$(cd "$1" && pwd)"
mkdir -p "$2"
out="$(cd "$2" && pwd)"
wheels=("$dist"/reifeos-*.whl)
[[ ${#wheels[@]} -eq 1 && -f "${wheels[0]}" ]] || die "genau ein reifeos-*.whl in $dist erwartet"
wheel="${wheels[0]}"
requirements="$dist/requirements.txt"
[[ -f "$requirements" ]] || die "$requirements fehlt"
version="$(basename "$wheel" | sed -E 's/^reifeos-([^-]+)-.*/\1/')"

# shellcheck source-path=SCRIPTDIR source=raspios.conf
source "$here/raspios.conf"

work="$(mktemp -d "${TMPDIR:-/var/tmp}/reifeos-image.XXXXXX")"
root="$work/root"
loops=()

cleanup() {
    set +e
    for mount in run dev/pts dev sys proc boot/firmware; do
        mountpoint -q "$root/$mount" && umount -l "$root/$mount"
    done
    mountpoint -q "$root" && umount -l "$root"
    for loop in "${loops[@]}"; do
        losetup -d "$loop"
    done
    rm -rf "$work"
}
trap cleanup EXIT

in_image() {
    chroot "$root" /usr/bin/env -i PATH="$CHROOT_PATH" HOME=/root LANG=C.UTF-8 \
        DEBIAN_FRONTEND=noninteractive "$@"
}

# --- Raspberry Pi OS laden -------------------------------------------------------------

url="${RASPIOS_URL:-}"
if [[ -z "$url" ]]; then
    url="$(curl -fsSIL --retry 3 -o /dev/null -w '%{url_effective}' "$LATEST")"
fi
info "Grundlage: $url"
curl -fsSL --retry 3 -o "$work/raspios.img.xz" "$url"
sha="${RASPIOS_SHA256:-}"
if [[ -z "$sha" ]]; then
    sha="$(curl -fsSL --retry 3 "$url.sha256" | cut -d' ' -f1)"
fi
echo "$sha  $work/raspios.img.xz" | sha256sum --check --status \
    || die "Prüfsumme von $url stimmt nicht"
info "Prüfsumme: $sha"

# --- Image vergrößern und einhängen ----------------------------------------------------

img="$work/reifeos.img"
xz -dc "$work/raspios.img.xz" > "$img"
rm "$work/raspios.img.xz"
truncate -s "+${GROW_MB}M" "$img"
parted -s "$img" resizepart 2 100%
# One loop device per partition, at its offset: works without udev (in a container, too)
attach() {
    local start size
    read -r start size < <(parted -s -m "$img" unit B print \
        | awk -F: -v n="$1" '$1 == n { sub(/B$/, "", $2); sub(/B$/, "", $4); print $2, $4 }')
    [[ -n "$start" && -n "$size" ]] || die "Partition $1 im Image nicht gefunden"
    losetup --find --show --offset "$start" --sizelimit "$size" "$img"
}
bootfs="$(attach 1)"
loops+=("$bootfs")
rootfs="$(attach 2)"
loops+=("$rootfs")
e2fsck -fy "$rootfs" > /dev/null || [[ $? -eq 1 ]]
resize2fs "$rootfs" > /dev/null

mkdir -p "$root"
mount "$rootfs" "$root"
mount "$bootfs" "$root/boot/firmware"
mount -t proc proc "$root/proc"
mount -t sysfs sys "$root/sys"
mount --bind /dev "$root/dev"
mount --bind /dev/pts "$root/dev/pts"
mount -t tmpfs tmpfs "$root/run"

# Name resolution for apt and pip in the chroot; the image's own file comes back at the end
if [[ -e "$root/etc/resolv.conf" || -L "$root/etc/resolv.conf" ]]; then
    mv "$root/etc/resolv.conf" "$work/resolv.conf.image"
fi
if [[ -f /run/systemd/resolve/resolv.conf ]]; then
    cp /run/systemd/resolve/resolv.conf "$root/etc/resolv.conf"
else
    cp -L /etc/resolv.conf "$root/etc/resolv.conf"
fi
# Debian's way to keep apt from starting services in a chroot
printf '#!/bin/sh\nexit 101\n' > "$root/usr/sbin/policy-rc.d"
chmod 0755 "$root/usr/sbin/policy-rc.d"

info "Was Raspberry Pi OS für den ersten Start mitbringt:"
for file in user-data meta-data network-config; do
    if [[ -f "$root/boot/firmware/$file" ]]; then
        echo "--- boot/firmware/$file"
        sed 's/^/    /' "$root/boot/firmware/$file"
    fi
done

# --- ReifeOS installieren --------------------------------------------------------------

stage=/tmp/reifeos-image
mkdir -p "$root$stage"
cp "$repo"/backend/deploy/* "$wheel" "$requirements" "$root$stage/"
in_image bash "$stage/install.sh" --image "$stage/$(basename "$wheel")" "$stage/requirements.txt"

# The image is for a cabinet: real hardware. What is built in is set in the browser
# ("Hardware" > "Verbaute Komponenten im Reifeschrank").
sed -i 's/^backend = "simulator"/backend = "raspberry_pi"/' "$root/etc/reifeos/reifeos.toml"
grep -q '^backend = "raspberry_pi"' "$root/etc/reifeos/reifeos.toml" \
    || die "backend in reifeos.toml nicht umgestellt"
in_image /opt/reifeos/current/bin/reifeos --config /etc/reifeos/reifeos.toml config > /dev/null \
    || die "reifeos.toml ist ungültig"

info "config.txt: Busse wie Pi-Ager, serielle Konsole aus"
cat "$here/config.txt" >> "$root/boot/firmware/config.txt"
sed -i -E 's/(^| )console=serial0,[0-9]+( |$)/\1/' "$root/boot/firmware/cmdline.txt"

info "Hostname $HOSTNAME_DEFAULT (der Raspberry Pi Imager kann ihn ändern)"
echo "$HOSTNAME_DEFAULT" > "$root/etc/hostname"
sed -i -E "s/^(127\.0\.1\.1[[:space:]]+).*/\1$HOSTNAME_DEFAULT/" "$root/etc/hosts"

cat > "$root/etc/reifeos/image" <<EOF
ReifeOS $version
Grundlage: $url
Gebaut: $(date -u +%Y-%m-%dT%H:%M:%SZ)
EOF

# --- Aufräumen und packen --------------------------------------------------------------

in_image apt-get clean
rm -rf "${root:?}$stage" "$root/usr/sbin/policy-rc.d" "$root"/var/lib/apt/lists/*
rm -f "$root/etc/resolv.conf"
if [[ -e "$work/resolv.conf.image" || -L "$work/resolv.conf.image" ]]; then
    mv "$work/resolv.conf.image" "$root/etc/resolv.conf"
fi

for mount in run dev/pts dev sys proc boot/firmware; do
    umount "$root/$mount"
done
umount "$root"
e2fsck -fy "$rootfs" > /dev/null || [[ $? -eq 1 ]]
if command -v zerofree > /dev/null; then
    zerofree "$rootfs"  # freed blocks become zeros, the image packs smaller
fi
for loop in "${loops[@]}"; do
    losetup -d "$loop"
done
loops=()

name="reifeos-$version-raspios-arm64.img.xz"
info "Packe $name"
xz -T0 -6 -c "$img" > "$out/$name"
(cd "$out" && sha256sum "$name" > "$name.sha256")

info "Datei für den Raspberry Pi Imager"
cp "$here/imager-manifest.py" "$out/"
python3 -I "$here/imager-manifest.py" --create "$out/$name" --base-url "$url" \
    --version "$version" --release-date "$(date -u +%F)" \
    || echo "Warnung: ohne Imager-Datei bietet der Imager keine Einstellungen an" >&2
info "Fertig: $out/$name ($(du -h "$out/$name" | cut -f1))"
