#!/bin/sh
set -eu

source_directory=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
runtime_directory="$HOME/.local/lib/theos-image-retention"
unit_directory="$HOME/.config/systemd/user"
if systemctl --user cat theos-image-retention.service >/dev/null 2>&1; then
    systemctl --user stop theos-image-retention.service
fi
mkdir -p "$runtime_directory" "$unit_directory"
install -m 0644 "$source_directory/scripts/image_retention.py" "$runtime_directory/image_retention.py"
install -m 0644 "$source_directory/config/systemd/theos-image-retention.service" "$unit_directory/"
# Seed the current image set before the next deployment replaces any containers.
/usr/bin/python3 "$runtime_directory/image_retention.py" --once
systemctl --user daemon-reload
systemctl --user enable --now theos-image-retention.service
