#!/bin/sh
# Reproduce the whole pipeline from cached sources.
set -e
cd "$(dirname "$0")/.."
python3 tools/fetch.py --verify
python3 tools/normalize.py
python3 tools/diffsources.py > /dev/null
python3 tools/verify.py
python3 tools/build.py
python3 tools/build_site.py
if command -v node >/dev/null; then
  (cd site && node tests/test_core.js && node tests/test_app.js) \
    || echo "WARNING: site tests failed" >&2
fi
echo "done: build/md/{wikisource,sparkly}/, site/, reports/"
echo "serve the site:  cd site && python3 -m http.server 8000"