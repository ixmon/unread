package importer

// Spark paths from the 2026-12-13 data spec. The snapshot is the Dec 9
// corpus (license tags, blocklist, held-out). It is opened read-only.
const (
	DefaultSnapshot = "/home/darkstar/cursor/unread-db/snapshots/corpus-20261209-layers-cdli6edae20f-tlh22d6132b-cdlion.sqlite"
	DefaultAtlas    = "/home/darkstar/cursor/new-cuneiform-translations/scripts/atlas/atlas.json"
	DefaultArticles = "/home/darkstar/cursor/new-cuneiform-translations/scripts/atlas/content/articles"
	DefaultGodLinks = "/home/darkstar/cursor/unread-db/staging/greek-20261210/god_links_seed.csv"

	DefaultNamesEPSD2 = "/mnt/alpaca/cuneiform-raw/oracc/zips/epsd2-names.zip"
	DefaultNamesAdmin = "/mnt/alpaca/cuneiform-raw/oracc/zips/epsd2-admin-names.zip"
	DefaultNamesGeo   = "/mnt/alpaca/cuneiform-raw/oracc/zips/geonames.zip"

	DefaultGate     = "/home/darkstar/cursor/atf-translate-test/runs/loop-pilot/design-v3/fair_split.json"
	DefaultValSite  = "/home/darkstar/cursor/atf-translate-test/data/na/b4-rebuild-v1/val_site.json"
	DefaultValMix   = "/home/darkstar/cursor/atf-translate-test/runs/valmix-20261213/data-v2-valmix/val_mix.json"
	DefaultBlocked  = "/home/darkstar/cursor/atf-translate-test/runs/fair-eval-v1/blocked_tablets.json"
	DefaultAffected = "/home/darkstar/cursor/aws-cunei-search/out/blocklist-20261108/affected-ids.txt"
	DefaultBlockSQL = "/home/darkstar/cursor/aws-cunei-search/out/blocklist-20261108/blocklist.sql"

	DefaultOut = "/home/darkstar/cursor/unread-db/unread.sqlite"
)
