#!/bin/bash
# Install the cron entry point into the Hermes scripts directory.
#
# Cron resolves script names under ${HERMES_HOME:-$HOME/.hermes}/scripts/ and the
# engine refuses paths outside it, so the deployed file is a real copy, not a
# symlink. Re-run this after editing wiki-ingest.sh. The canonical file is the one
# in this directory, versioned with the procedure it implements.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
dest="${HERMES_HOME:-$HOME/.hermes}/scripts"

mkdir -p "$dest"
cp -L "$here/wiki-ingest.sh" "$dest/wiki-ingest.sh"
chmod +x "$dest/wiki-ingest.sh"

src=$(shasum -a 256 "$here/wiki-ingest.sh" | cut -d' ' -f1)
got=$(shasum -a 256 "$dest/wiki-ingest.sh" | cut -d' ' -f1)
if [ "$src" != "$got" ]; then
  echo "copy mismatch: $here/wiki-ingest.sh != $dest/wiki-ingest.sh" >&2
  exit 1
fi
echo "installed $dest/wiki-ingest.sh ($src)"
