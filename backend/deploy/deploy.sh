#!/usr/bin/env bash
# The remote commands are deliberately expanded on this side:
# shellcheck disable=SC2029
# SPDX-License-Identifier: GPL-3.0-only
#
# Spielt den aktuellen Stand vom PC auf den Test-Pi und startet den Dienst neu.
#
#   backend/deploy/deploy.sh [benutzer@]host      (Standard: reifeos-test.local)
#
# Voraussetzungen: uv und Node.js am PC, SSH-Zugang zum Pi mit sudo-Recht (siehe docs/einrichtung.md).

set -euo pipefail

host="${1:-reifeos-test.local}"
backend="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
frontend="$(cd "$backend/../frontend" && pwd)"
dist="$(mktemp -d)"
trap 'rm -rf "$dist"' EXIT
remote_dir=/tmp/reifeos-deploy

echo "==> Baue die Oberfläche"
if ! command -v npm > /dev/null; then
    echo "Fehler: npm fehlt. Am Mac: brew install node (siehe docs/einrichtung.md)." >&2
    exit 1
fi
# npm ci only when package-lock.json changed since the last install
if [[ ! -f "$frontend/node_modules/.package-lock.json" \
    || "$frontend/package-lock.json" -nt "$frontend/node_modules/.package-lock.json" ]]; then
    npm --prefix "$frontend" ci --no-audit --no-fund --loglevel=error
fi
npm --prefix "$frontend" run --silent build

echo "==> Baue das Paket"
uv build --quiet --wheel --out-dir "$dist" "$backend"
uv export --quiet --project "$backend" --frozen --no-dev --no-emit-project \
    --format requirements.txt --output-file "$dist/requirements.txt"
wheel="$(basename "$(ls "$dist"/reifeos-*.whl)")"

echo "==> Kopiere nach $host"
remote_user="$(ssh "$host" "id -un && rm -rf $remote_dir && mkdir -p $remote_dir")"
if [[ "$remote_user" == reifeos ]]; then
    echo "Fehler: Der Login-Benutzer auf dem Pi heißt reifeos. Der Name ist für den Dienst" \
        "reserviert; bitte den Pi mit einem anderen Benutzer einrichten (docs/einrichtung.md, 0.2)." >&2
    exit 1
fi
scp -q "$dist/$wheel" "$dist/requirements.txt" \
    "$backend/deploy/install.sh" "$backend/deploy/reifeos.service" \
    "$backend/deploy/reifeos-poweroff.path" "$backend/deploy/reifeos-poweroff.service" \
    "$backend/deploy/reifeos-helper.socket" "$backend/deploy/reifeos-helper.service" \
    "$backend/deploy/reifeos-journald.conf" "$backend/deploy/reifeos-watchdog.conf" \
    "$backend/deploy/reifeos-portal-dnsmasq.conf" "$backend/deploy/reifeos-portal.nft" \
    "$backend/deploy/reifeos-portal.service" \
    "$backend/deploy/reifeos.toml" "$host:$remote_dir/"

echo "==> Installiere auf $host"
ssh -t "$host" "sudo bash $remote_dir/install.sh $remote_dir/$wheel $remote_dir/requirements.txt \
    && rm -rf $remote_dir"
