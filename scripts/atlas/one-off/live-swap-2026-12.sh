#!/usr/bin/env bash
# Swap the live encyclopedia from /sumeripedia/ to /atlas/.  Dry run by default; pass --execute to act.
#   upload-keys.txt   every key written under atlas/ plus sitemap-atlas.xml (from ../out-live and ./sitemap-atlas.xml)
#   site-keys.txt     the site pages (nav link, research/curated descriptions) + js/site-nav.js + sitemap.xml, overwritten from ./site-patched
#   site-etags.txt    their S3 ETags when site-patched was made; the run stops if any changed since
#   delete-keys.txt   the live sumeripedia/ keys and sitemap-sumeripedia.xml (deleted last, after /atlas/ checks 200)
#   invalidate-paths.txt  one CloudFront invalidation
# No --delete, no IAM/WAF/Lambda/CloudFront config changes.
set -euo pipefail
cd "$(dirname "$0")"
B=unread-atlas-site-474665692465; DIST=E1KPD0GVW3J49N; P="aws --profile unread-atlas"
DRY=1; [ "${1:-}" = "--execute" ] && DRY=0
run() { if [ "$DRY" = 1 ]; then echo "DRY: $*"; else "$@"; fi; }
ctype() { case "$1" in *.html) echo "text/html; charset=utf-8";; *.css) echo "text/css";; *.js) echo "application/javascript";;
  *.json) echo "application/json";; *.xml) echo "application/xml";; *.jpg) echo "image/jpeg";; *.webp) echo "image/webp";; *.png) echo "image/png";; *) echo "binary/octet-stream";; esac; }
cache() { case "$1" in atlas/media/*) echo "public, max-age=86400";; *) echo "public, max-age=300";; esac; }

echo "== preflight"
NU=$(wc -l < upload-keys.txt); NS=$(wc -l < site-keys.txt); ND=$(wc -l < delete-keys.txt); echo "upload $NU · site pages $NS · delete $ND"
if grep -v -E '^(sumeripedia/.+|sitemap-sumeripedia\.xml)$' delete-keys.txt; then echo "delete list has a key outside sumeripedia/"; exit 1; fi
while read -r k; do
  case "$k" in sitemap-atlas.xml) f=sitemap-atlas.xml;; atlas/*) f="../out-live/${k#atlas/}";; *) echo "bad upload key $k"; exit 1;; esac
  [ -f "$f" ] || { echo "missing local file for $k"; exit 1; }
done < upload-keys.txt
[ -n "${RESUME:-}" ] || while read -r k e; do
  cur=$($P s3api head-object --bucket "$B" --key "$k" --query ETag --output text | tr -d '"')
  [ "$cur" = "$e" ] || { echo "live $k changed since the patch was made; rebuild site-patched"; exit 1; }
done < site-etags.txt
n=$( ($P s3 ls "s3://$B/atlas/" --recursive || true) | wc -l); echo "existing atlas/ keys: $n"

if [ -z "${RESUME:-}" ]; then
echo "== 1. upload atlas/ ($NU keys)"
while read -r k; do
  case "$k" in sitemap-atlas.xml) f=sitemap-atlas.xml;; *) f="../out-live/${k#atlas/}";; esac
  echo "$f|$k"
done < upload-keys.txt | if [ "$DRY" = 1 ]; then awk 'NR<=5{print "DRY: put " $0} END{print "DRY: … " NR " puts"}'; else
  while IFS='|' read -r f k; do printf '%s\0%s\0%s\0%s\0' "$f" "$k" "$(ctype "$k")" "$(cache "$k")"; done |
  xargs -0 -n4 -P8 sh -c 'aws --profile unread-atlas s3 cp "$1" "s3://'"$B"'/$2" --content-type "$3" --cache-control "$4" --only-show-errors' _; fi
if [ "$DRY" = 0 ]; then
  got=$($P s3 ls "s3://$B/atlas/" --recursive | wc -l); echo "atlas/ keys now: $got"; [ "$got" -ge $((NU-1)) ] || { echo "upload incomplete"; exit 1; }
fi

echo "== 2. site pages, nav script, sitemap index ($NS keys)"
while read -r k; do run $P s3 cp "site-patched/$k" "s3://$B/$k" --content-type "$(ctype "$k")" --cache-control "public, max-age=300" --only-show-errors; done < site-keys.txt

fi

echo "== 3. check /atlas/ before deleting the old prefix"
if [ "$DRY" = 0 ]; then
  for u in /atlas/index.html /atlas/enki/index.html /atlas/gods/index.html /atlas/old-babylonian/gods/index.html /sitemap-atlas.xml; do
    c=$(curl -s -o /dev/null -w '%{http_code}' "https://unreadatlas.com$u"); echo "$u $c"; [ "$c" = 200 ] || { echo "stop: $u not 200; nothing deleted"; exit 1; }
  done
fi

echo "== 4. delete sumeripedia/ and sitemap-sumeripedia.xml ($ND keys)"
python3 - "$DRY" <<'PY'
import json, subprocess, sys
dry = sys.argv[1] == "1"
keys = open("delete-keys.txt").read().split()
for i in range(0, len(keys), 1000):
    batch = {"Objects": [{"Key": k} for k in keys[i:i + 1000]], "Quiet": True}
    if dry:
        print(f"DRY: delete-objects {len(batch['Objects'])} keys ({keys[i]} … {keys[min(i + 999, len(keys) - 1)]})")
        continue
    r = subprocess.run(["aws", "--profile", "unread-atlas", "s3api", "delete-objects", "--bucket", "unread-atlas-site-474665692465",
                        "--delete", json.dumps(batch)], capture_output=True, text=True)
    print(r.stdout.strip() or f"deleted {len(batch['Objects'])}", r.stderr.strip())
    if r.returncode: sys.exit(r.returncode)
PY

echo "== 5. invalidate"
mapfile -t paths < invalidate-paths.txt
run $P cloudfront create-invalidation --distribution-id "$DIST" --paths "${paths[@]}" --query 'Invalidation.[Id,Status]' --output text
echo "done (dry=$DRY)"
