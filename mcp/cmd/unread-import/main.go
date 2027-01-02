// Command unread-import builds unread.sqlite from the Dec 9 corpus snapshot
// and the side files in the data spec. The snapshot is opened read-only.
package main

import (
	"context"
	"flag"
	"log"
	"os"
	"strings"

	"github.com/ixmon/unread/mcp/internal/importer"
)

func main() {
	log.SetOutput(os.Stderr)
	var names multi
	cfg := importer.Config{}
	flag.StringVar(&cfg.Out, "o", importer.DefaultOut, "output unread.sqlite (written via a .building file, then renamed)")
	flag.StringVar(&cfg.Snapshot, "snapshot", importer.DefaultSnapshot, "Dec 9 corpus snapshot, opened read-only")
	flag.StringVar(&cfg.Atlas, "atlas", importer.DefaultAtlas, "atlas.json")
	flag.StringVar(&cfg.ArticlesDir, "articles", importer.DefaultArticles, "directory of article HTML")
	flag.StringVar(&cfg.GodLinks, "god-links", importer.DefaultGodLinks, "god_links_seed.csv")
	flag.Var(&names, "names", "ORACC name zip (repeatable). Default: epsd2-names, epsd2-admin-names, geonames")
	flag.StringVar(&cfg.Gate, "gate", importer.DefaultGate, "fair_split.json; only gate_tablets ids are read")
	flag.StringVar(&cfg.ValSite, "val-site", importer.DefaultValSite, "val_site.json; only tablet ids are read")
	flag.StringVar(&cfg.ValMix, "val-mix", importer.DefaultValMix, "val_mix.json; only tablet ids are read")
	flag.StringVar(&cfg.BlockedTablets, "blocked-tablets", importer.DefaultBlocked, "blocked_tablets.json key test_site_final (ids only). test_site_final.json is refused")
	flag.StringVar(&cfg.EtcslIDs, "etcsl-ids", "", "extra ETCSL-linked tablet ids, one per line. etcsl_composite tags always apply")
	flag.StringVar(&cfg.AffectedIDs, "affected-ids", importer.DefaultAffected, "blocklist affected-ids.txt. Missing default is skipped when text_tags.blocklist is the source of truth")
	flag.StringVar(&cfg.AuthorBlock, "author-block", "", "extra author denials, lines of 'substr PATTERN' or 'word PATTERN'. Wasserman, AkkLove, and seal always apply")
	flag.StringVar(&cfg.BlocklistSQL, "blocklist-sql", importer.DefaultBlockSQL, "blocklist.sql used as a tripwire that the compiled predicate still matches")
	flag.Parse()

	if names == nil {
		cfg.NameZips = []string{importer.DefaultNamesEPSD2, importer.DefaultNamesAdmin, importer.DefaultNamesGeo}
	} else {
		cfg.NameZips = names
	}
	cfg.AffectedIDs = optionalDefault(cfg.AffectedIDs, importer.DefaultAffected)
	cfg.BlocklistSQL = optionalDefault(cfg.BlocklistSQL, importer.DefaultBlockSQL)

	if err := importer.Run(context.Background(), cfg); err != nil {
		log.Fatal(err)
	}
}

// optionalDefault drops a missing default path. An explicit path that is
// missing still fails inside Run.
func optionalDefault(path, def string) string {
	if path == "" {
		return ""
	}
	if path == def {
		if _, err := os.Stat(path); err != nil {
			log.Printf("warning: %s not found (%v); continuing", path, err)
			return ""
		}
	}
	return path
}

type multi []string

func (m *multi) String() string { return strings.Join(*m, ",") }
func (m *multi) Set(v string) error {
	*m = append(*m, v)
	return nil
}
