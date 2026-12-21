#!/usr/bin/env bash
# The remote commands are deliberately expanded on this side:
# shellcheck disable=SC2029
# SPDX-License-Identifier: GPL-3.0-only
#
# Spielt den aktuellen Stand vom PC auf den Test-Pi und startet den Dienst neu.
#
#   backend/deploy/deploy.sh [benutzer@]host      (Standard: reifeos-test.local)
#
# Voraussetzungen: uv am PC, SSH-Zugang zum Pi mit sudo-Recht (siehe docs/einrichtung.md).

set -euo pipefail

host="${1:-reifeos-test.local}"
backend="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
dist="$(mktemp -d)"
trap 'rm -rf "$dist"' EXIT
remote_dir=/tmp/reifeos-deploy

echo "==> Baue das Paket"
uv build --quiet --wheel --out-dir "$dist" "$backend"
uv export --quiet --project "$backend" --frozen --no-dev --no-emit-project \
    --format requirements.txt --output-file "$dist/requirements.txt"
wheel="$(basename "$(ls "$dist"/reifeos-*.whl)")"

echo "==> Kopiere nach $host"
ssh "$host" "rm -rf $remote_dir && mkdir -p $remote_dir"
scp -q "$dist/$wheel" "$dist/requirements.txt" \
    "$backend/deploy/install.sh" "$backend/deploy/reifeos.service" \
    "$backend/deploy/reifeos.toml" "$host:$remote_dir/"

echo "==> Installiere auf $host"
ssh -t "$host" "sudo bash $remote_dir/install.sh $remote_dir/$wheel $remote_dir/requirements.txt \
    && rm -rf $remote_dir"
