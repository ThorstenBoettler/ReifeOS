#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
#
# Installiert oder aktualisiert ReifeOS auf Raspberry Pi OS Lite (64 Bit, Debian 13).
# Läuft auf dem Pi als root, normalerweise aufgerufen von deploy.sh:
#
#   sudo bash install.sh [--no-start] reifeos-<version>.whl [requirements.txt]
#
# Mit --image läuft es beim Bau des SD-Karten-Images (image/build.sh) in einer chroot-
# Umgebung: Es richtet alles für den ersten Start ein, startet aber nichts und lädt kein
# Kernelmodul.
#
# Das Update (reifeos update, Schritt 5.2) ruft es in zwei Teilen auf: --prepare legt nur
# die Python-Umgebung der neuen Version an, während die alte weiterläuft; --activate
# richtet danach alles Übrige ein und schaltet auf die neue Version um, startet sie aber
# nicht. Ohne diese Schalter macht es beides und startet den Dienst neu.
#
# Was passiert:
#   - Systembenutzer "reifeos" ohne Login, nur in den Gruppen gpio, i2c, spi, dialout.
#     Gibt es "reifeos" schon als normalen Login-Benutzer, bricht das Skript ab, ohne
#     etwas zu ändern: Der Name ist für den Dienst reserviert.
#   - Kernelmodul i2c-dev wird geladen, auch nach jedem Neustart (für /dev/i2c-3)
#   - Python-Umgebung /opt/reifeos/versions/<version> mit den Abhängigkeiten aus
#     requirements.txt (exakte, per Hash geprüfte Versionen aus uv.lock) und dem
#     ReifeOS-Paket. /opt/reifeos/current zeigt auf die Version, die läuft; die davor
#     bleibt daneben liegen, ältere werden gelöscht. Der Befehl reifeos liegt zusätzlich
#     unter /usr/local/bin. Die Umgebung /opt/reifeos/venv der Versionen vor 0.8.0 wird
#     ein Verweis auf current.
#   - Konfiguration /etc/reifeos/reifeos.toml (nur beim ersten Mal, wird nie überschrieben)
#   - systemd-Unit reifeos.service, aktiviert und (neu) gestartet
#   - reifeos-poweroff.path/.service: fährt den Pi herunter, wenn der Dienst es anfordert
#     (USV-Akku schwach), ohne dass der Dienst Root-Rechte braucht
#   - reifeos-helper.socket/.service: der Systemhelfer für WLAN, Hotspot, Uhrzeit, Neustart
#     und Backup auf eine Freigabe (Schritt 3.5), für NFS dazu nfs-common, falls es fehlt.
#     Der Dienst selbst bekommt keinen sudo-Eintrag; findet das Skript doch einen, warnt es.
#   - Das Journal bleibt über einen Neustart erhalten (höchstens 64 MB), und systemd meldet
#     sich beim Hardware-Wächter des Pi: Hängt der ganze Pi 15 s lang, startet er neu.
#   - Im Hotspot des Pi führt jede Webseite zu ReifeOS (Schritt 5.1): DNS über
#     NetworkManager, Port 80 auf 8080 mit nftables (reifeos-portal.service), dazu
#     nftables, falls es fehlt.
#
# Mehrfaches Ausführen ist gefahrlos und aktualisiert die Installation.

set -euo pipefail

PREFIX=/opt/reifeos
CONFIG_DIR=/etc/reifeos
UNIT=/etc/systemd/system/reifeos.service
SERVICE_USER=reifeos
HARDWARE_GROUPS=(gpio i2c spi dialout video)
# Only if the group exists: BlueZ lets this group use Bluetooth (MiThermometer, step 2.11)
OPTIONAL_GROUPS=(bluetooth)
MIN_PYTHON=3.13

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
start=1
image=0
mode=full
wheel=""
requirements=""

die() { echo "Fehler: $*" >&2; exit 1; }
info() { echo "==> $*"; }

for arg in "$@"; do
    case "$arg" in
        --no-start) start=0 ;;
        --image) image=1; start=0 ;;
        --prepare) mode=prepare; start=0 ;;
        --activate) mode=activate; start=0 ;;
        -h|--help) sed -n '3,41p' "${BASH_SOURCE[0]}"; exit 0 ;;
        *.whl) wheel="$arg" ;;
        *.txt) requirements="$arg" ;;
        *) die "Unbekanntes Argument: $arg" ;;
    esac
done

[[ $EUID -eq 0 ]] || die "bitte mit sudo ausführen"
[[ -n "$wheel" && -f "$wheel" ]] || die "ReifeOS-Paket (.whl) fehlt"
[[ -z "$requirements" || -f "$requirements" ]] || die "$requirements nicht gefunden"
version="$(basename "$wheel")"
version="${version#reifeos-}"
version="${version%%-*}"
[[ "$version" =~ ^[0-9][0-9A-Za-z.+_]*$ ]] || die "Keine Versionsnummer in $(basename "$wheel")"
VENV="$PREFIX/versions/$version"
# Each part checks and sets up only what it needs
prepare=1
activate=1
case "$mode" in
    prepare) activate=0 ;;
    activate) prepare=0 ;;
esac
for file in reifeos.service reifeos-poweroff.path reifeos-poweroff.service \
    reifeos-helper.socket reifeos-helper.service reifeos-journald.conf \
    reifeos-watchdog.conf reifeos-portal-dnsmasq.conf reifeos-portal.nft \
    reifeos-portal.service reifeos.toml; do
    [[ -f "$here/$file" ]] || die "$here/$file fehlt"
done

# --- System prüfen ---------------------------------------------------------------------

arch="$(uname -m)"
[[ "$arch" == "aarch64" ]] || echo "Warnung: Architektur $arch, erwartet ist aarch64 (64-Bit-Pi-OS)" >&2

python=/usr/bin/python3
[[ -x "$python" ]] || die "python3 fehlt (apt install python3)"
"$python" - "$MIN_PYTHON" <<'EOF' || die "Python $MIN_PYTHON oder neuer nötig, also Raspberry Pi OS auf Basis von Debian 13 (Trixie)"
import sys
need = tuple(int(part) for part in sys.argv[1].split("."))
sys.exit(0 if sys.version_info[:2] >= need else 1)
EOF

# Never take over a login account: usermod below replaces the groups of the user, a
# person's account named "reifeos" would lose sudo and the service would run with it.
if id "$SERVICE_USER" &> /dev/null; then
    uid_min="$(awk '$1 == "UID_MIN" { print $2 }' /etc/login.defs 2> /dev/null || true)"
    uid="$(id -u "$SERVICE_USER")"
    shell="$(getent passwd "$SERVICE_USER" | cut -d: -f7)"
    if (( uid >= ${uid_min:-1000} )) || [[ "$shell" != */nologin && "$shell" != */false ]]; then
        die "$SERVICE_USER ist schon ein normaler Login-Benutzer (UID $uid, Shell $shell)." \
            "Der Name ist für den Dienst reserviert. Bitte den Pi mit einem anderen" \
            "Benutzernamen einrichten (docs/einrichtung.md, Schritt 0.2). Es wurde nichts geändert."
    fi
fi

if [[ $activate -eq 1 ]]; then
    for group in "${HARDWARE_GROUPS[@]}"; do
        getent group "$group" > /dev/null || die "Gruppe $group fehlt. Ist das Raspberry Pi OS?"
    done
fi

if [[ $prepare -eq 1 ]]; then
    "$python" -c "import venv, ensurepip" 2>/dev/null || {
        info "Installiere python3-venv"
        apt-get update -qq
        apt-get install -y -qq python3-venv
    }
fi

# --- Python-Umgebung -------------------------------------------------------------------

if [[ $prepare -eq 1 ]]; then
    running="$(readlink "$PREFIX/current" 2> /dev/null || true)"
    if [[ -d "$VENV" && "$running" == "versions/$version" ]]; then
        # deploy.sh again with the same number (a build during development): in place
        info "ReifeOS $version läuft schon aus $VENV, installiere darüber"
    elif [[ -e "$VENV" ]]; then
        info "Lösche die unfertige oder alte Umgebung $VENV"
        rm -rf "$VENV"
    fi
    if [[ ! -x "$VENV/bin/python" ]]; then
        info "Lege Python-Umgebung $VENV an"
        install -d -m 0755 "$PREFIX/versions"
        "$python" -m venv "$VENV"
    fi
    info "Installiere $(basename "$wheel")"
    pip=("$VENV/bin/pip" install --quiet --disable-pip-version-check --no-cache-dir)
    if [[ -n "$requirements" ]]; then
        "${pip[@]}" --require-hashes --requirement "$requirements"
        # dev builds keep their version number, so force the new code in
        "${pip[@]}" --no-deps --force-reinstall "$wheel"
    else
        "${pip[@]}" --force-reinstall "$wheel"
    fi
    "$VENV/bin/reifeos" --version
    if [[ $activate -eq 0 ]]; then
        info "ReifeOS $version liegt bereit in $VENV (noch nicht aktiv)"
        exit 0
    fi
fi
[[ -x "$VENV/bin/reifeos" ]] || die "ReifeOS $version ist nicht installiert ($VENV), zuerst --prepare"

# --- Systempakete ----------------------------------------------------------------------

# mount.nfs for the backup on a NFS share (step 3.5); SMB needs no package (helper/smb.py)
if [[ ! -x /usr/sbin/mount.nfs && ! -x /sbin/mount.nfs ]]; then
    info "Installiere nfs-common (Backup auf ein NFS-Laufwerk)"
    apt-get update -qq
    apt-get install -y -qq --no-install-recommends nfs-common
fi

# nft for the captive portal in the hotspot (step 5.1)
if [[ ! -x /usr/sbin/nft ]]; then
    info "Installiere nftables (Webseiten im Hotspot zu ReifeOS leiten)"
    apt-get update -qq
    apt-get install -y -qq --no-install-recommends nftables
fi

# --- Benutzer --------------------------------------------------------------------------

if ! id "$SERVICE_USER" &> /dev/null; then
    info "Lege Systembenutzer $SERVICE_USER an"
    useradd --system --user-group --home-dir /var/lib/reifeos --no-create-home \
        --shell /usr/sbin/nologin --comment "ReifeOS" "$SERVICE_USER"
fi
groups=("${HARDWARE_GROUPS[@]}")
for group in "${OPTIONAL_GROUPS[@]}"; do
    if getent group "$group" > /dev/null; then
        groups+=("$group")
    fi
done
usermod --groups "$(IFS=,; echo "${groups[*]}")" "$SERVICE_USER"

# --- Kernelmodul für I2C ---------------------------------------------------------------

# /dev/i2c-3 for the climate sensors exists only with the module i2c-dev. raspi-config
# would load it, but I2C is deliberately not switched on there (see docs/einrichtung.md).
install -d -m 0755 /etc/modules-load.d
printf '%s\n' "# ReifeOS: /dev/i2c-N für die Klimasensoren" i2c-dev > /etc/modules-load.d/reifeos.conf
if [[ $image -eq 0 ]]; then
    modprobe i2c-dev || echo "Warnung: Kernelmodul i2c-dev ließ sich nicht laden" >&2
fi

# --- Protokoll und Hardware-Wächter ----------------------------------------------------

# Copies $1 to $2; true if $2 was missing or different (so that nothing restarts for nothing)
install_changed() {
    if [[ -f "$2" ]] && cmp -s "$1" "$2"; then
        return 1
    fi
    install -D -m 0644 "$1" "$2"
}

# Raspberry Pi OS keeps the journal in memory only: after a crash nobody could see what
# happened before. The drop-in sorts after the system's own ones and so wins. After the
# restart journald still writes to memory until it is told to flush: only then does this
# boot's journal move to the SD card (otherwise it is lost at the next restart).
if install_changed "$here/reifeos-journald.conf" /etc/systemd/journald.conf.d/90-reifeos.conf \
    && [[ $image -eq 0 ]]; then
    info "Protokoll bleibt ab jetzt über einen Neustart erhalten"
    { systemctl restart systemd-journald && journalctl --flush; } \
        || echo "Warnung: Das Protokoll landet erst nach einem Neustart auf der SD-Karte" >&2
fi

# A Pi that hangs as a whole leaves the relays as they are; the watchdog in the chip
# restarts it, and config.txt keeps the relays off until the service runs again.
watchdog_conf=/etc/systemd/system.conf.d/90-reifeos-watchdog.conf
if [[ $image -eq 1 ]]; then
    # every Raspberry Pi has the watchdog; the chroot on the build machine does not
    install_changed "$here/reifeos-watchdog.conf" "$watchdog_conf" || true
elif [[ -e /dev/watchdog0 ]]; then
    if install_changed "$here/reifeos-watchdog.conf" "$watchdog_conf"; then
        info "Hardware-Wächter: Hängt der Pi 15 s lang, startet er neu"
        systemctl daemon-reexec || echo "Warnung: systemd übernimmt den Wächter erst nach einem Neustart" >&2
    fi
else
    echo "Warnung: Kein Hardware-Wächter (/dev/watchdog0); ein hängender Pi startet nicht von selbst neu" >&2
fi

# --- Konfiguration und Dienst ----------------------------------------------------------

install -d -m 0755 "$CONFIG_DIR"
if [[ ! -f "$CONFIG_DIR/reifeos.toml" ]]; then
    info "Lege $CONFIG_DIR/reifeos.toml an"
    install -m 0644 "$here/reifeos.toml" "$CONFIG_DIR/reifeos.toml"
else
    info "$CONFIG_DIR/reifeos.toml bleibt unverändert"
fi
"$VENV/bin/reifeos" --config "$CONFIG_DIR/reifeos.toml" config > /dev/null \
    || die "$CONFIG_DIR/reifeos.toml ist ungültig"

layout() { "$VENV/bin/python" -m reifeos.update.layout --prefix "$PREFIX" "$@"; }
previous="$(layout current)"
if [[ "$previous" != "$version" ]]; then
    info "Schalte auf ReifeOS $version um${previous:+ (vorher $previous)}"
    layout switch "$version"
fi
# so that "reifeos relay test" and friends work for the login user without a path
ln -sfn "$PREFIX/current/bin/reifeos" /usr/local/bin/reifeos

install -m 0644 "$here/reifeos.service" "$UNIT"
install -m 0644 "$here/reifeos-poweroff.path" "$here/reifeos-poweroff.service" /etc/systemd/system/
install -m 0644 "$here/reifeos-helper.socket" "$here/reifeos-helper.service" /etc/systemd/system/
# Captive portal: every name in the hotspot points to the Pi, port 80 goes to the service.
# NetworkManager reads the DNS part each time a hotspot starts.
install_changed "$here/reifeos-portal-dnsmasq.conf" \
    /etc/NetworkManager/dnsmasq-shared.d/90-reifeos-portal.conf || true
portal_changed=0
install_changed "$here/reifeos-portal.nft" "$CONFIG_DIR/portal.nft" && portal_changed=1
install_changed "$here/reifeos-portal.service" /etc/systemd/system/reifeos-portal.service \
    && portal_changed=1
now=(--now)
if [[ $image -eq 1 ]]; then
    now=()  # nothing runs in the chroot; systemd starts everything at the first boot
else
    systemctl daemon-reload || true
fi
systemctl enable reifeos.service
systemctl enable "${now[@]}" reifeos-poweroff.path
systemctl enable "${now[@]}" reifeos-helper.socket
systemctl enable "${now[@]}" reifeos-portal.service
if [[ $image -eq 0 && $portal_changed -eq 1 ]]; then
    systemctl restart reifeos-portal.service \
        || echo "Warnung: Die Weiterleitung im Hotspot (reifeos-portal.service) läuft nicht" >&2
fi
# A helper that is still running has the old code; the next request starts the new one.
# systemd points out that the socket stays active: that is the point, so keep it quiet.
systemctl stop reifeos-helper.service 2> /dev/null || true

# The service gets everything that needs root from the helper. A sudo entry is not needed
# (and does not work anyway: the unit has NoNewPrivileges=yes).
sudo_rules=""
if command -v sudo > /dev/null; then
    sudo_rules="$(LC_ALL=C sudo -l -U "$SERVICE_USER" 2> /dev/null || true)"
fi
if [[ "$sudo_rules" == *"may run the following"* ]]; then
    echo "Warnung: $SERVICE_USER hat einen sudo-Eintrag. ReifeOS braucht keinen, bitte" \
        "entfernen (sudo -l -U $SERVICE_USER zeigt ihn, meist in /etc/sudoers.d/)." >&2
fi

if [[ $start -eq 1 ]]; then
    info "Starte reifeos.service neu"
    systemctl restart reifeos.service
    sleep 3
    if systemctl is-active --quiet reifeos.service; then
        info "ReifeOS läuft. Logs: journalctl -u reifeos -f"
    else
        journalctl -u reifeos.service -n 30 --no-pager || true
        die "reifeos.service ist nicht gestartet"
    fi
else
    info "Installiert, nicht gestartet"
fi

# The update tidies up itself once the new version runs (reifeos update)
if [[ "$mode" == full && $image -eq 0 ]]; then
    layout prune "$version" ${previous:+"$previous"}
    # only once the service runs from current: the old one may still run from venv
    if [[ $start -eq 1 ]]; then
        layout legacy
    fi
fi
