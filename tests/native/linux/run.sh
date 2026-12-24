#!/bin/sh
# Unit tests and native adapter checks in a throwaway Debian container.
set -eu
root=$(cd "$(dirname "$0")/../../.." && pwd)
docker build -q -t kbaa-native-linux "$root/tests/native/linux"
docker run --rm -v "$root:/src:ro" -e PYTHONPATH=/src/src -e PYTHONDONTWRITEBYTECODE=1 \
  -w /src kbaa-native-linux sh -c '
    xvfb-run -a dbus-run-session -- sh -c "
      /usr/lib/at-spi2-core/at-spi-bus-launcher --launch-immediately >/dev/null 2>&1 &
      sleep 2
      python3 -m pytest -q -p no:cacheprovider
      python3 tests/native/linux/check.py"'
