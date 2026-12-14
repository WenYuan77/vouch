#!/bin/sh
# Builds the browser extension against a Vouch site and zips it for the Chrome Web Store.
#
#   tools/package-extension.sh https://your-vouch-site
#
# The zip lands in dist/ with the manifest at its top level, which is what the store expects.
set -eu
SITE="${1:?usage: tools/package-extension.sh https://your-vouch-site}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
case "$SITE" in https://*) ;; *) echo "The published extension must talk to an https address." >&2; exit 1 ;; esac

cd "$ROOT/frontend"
VITE_API_BASE="$SITE" npm run build:extension
VERSION="$(python3 -c "import json; print(json.load(open('$ROOT/dist-extension/manifest.json'))['version'])")"
mkdir -p "$ROOT/dist"
OUT="$ROOT/dist/vouch-extension-$VERSION.zip"
rm -f "$OUT"
(cd "$ROOT/dist-extension" && python3 -m zipfile -c "$OUT" .)
echo "Wrote $OUT"
python3 -c "
import json, zipfile
z = zipfile.ZipFile('$OUT')
m = json.loads(z.read('manifest.json'))
print(' ', len(z.namelist()), 'files;', 'permissions:', m['permissions'], '; talks to', m['homepage_url'])
assert 'tabs' not in m['permissions'], 'this is a dev build'
"
