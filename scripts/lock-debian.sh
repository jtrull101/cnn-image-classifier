#!/usr/bin/env bash
# Run inside the pinned libs image. Emit only the authenticated APT transaction on stdout.
set -euo pipefail
export LC_ALL=C
if [[ ! ${DEBIAN_SNAPSHOT:-} =~ ^[0-9]{8}T[0-9]{6}Z$ ]]; then
    echo "Set DEBIAN_SNAPSHOT to a recent UTC timestamp (YYYYMMDDThhmmssZ)." >&2
    exit 1
fi

sources=/etc/apt/sources.list.d/debian.sources
sed -i -E "s|http://deb.debian.org/(debian[^ ]*)|https://snapshot.debian.org/archive/\\1/$DEBIAN_SNAPSHOT|" "$sources"
apt-get update -o APT::Update::Error-Mode=any >&2

# Include patches for packages already in the base as well as OpenCV's dependency closure.
apt-get -s upgrade > /tmp/updates
mapfile -t updates < <(awk '/^Inst / {print $2}' /tmp/updates)
apt-get --print-uris -o Acquire::ForceHash=SHA256 -y --no-install-recommends install \
    libglib2.0-0t64 libsm6 libxext6 libxrender1 libgomp1 libgl1 "${updates[@]}" \
    | awk -v stamp="$DEBIAN_SNAPSHOT" '
        /^\047/ {
            url = substr($1, 2, length($1) - 2)
            if (url !~ /^https:\/\/snapshot\.debian\.org\/archive\/debian(-security)?\// ||
                !index(url, "/" stamp "/pool/") || $4 !~ /^SHA256:[a-f0-9]+$/ || length($4) != 71)
                exit 1
            print substr($4, 8), $2, url
            count++
        }
        END { if (!count) exit 1 }
    ' | sort -k2,2
