#!/bin/bash
# Install the cron entry points into the Hermes scripts directory.
#
# Cron resolves script names under ${HERMES_HOME:-$HOME/.hermes}/scripts/ and the
# engine refuses paths outside it, so the deployed file is a real copy, not a
# symlink. Re-run this after editing either script. The canonical files are the
# ones in this directory, versioned with the procedures they implement.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
dest="${HERMES_HOME:-$HOME/.hermes}/scripts"

mkdir -p "$dest"

install_one() {
  local name="$1"
  cp -L "$here/$name" "$dest/$name"
  chmod +x "$dest/$name"
  local src got
  src=$(shasum -a 256 "$here/$name" | cut -d' ' -f1)
  got=$(shasum -a 256 "$dest/$name" | cut -d' ' -f1)
  if [ "$src" != "$got" ]; then
    echo "copy mismatch: $here/$name != $dest/$name" >&2
    exit 1
  fi
  echo "installed $dest/$name ($src)"
}

install_one wiki-ingest.sh
install_one wiki-lint-weekly.sh
