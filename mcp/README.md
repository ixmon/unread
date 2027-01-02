# Unread Atlas MCP

Read-only [MCP](https://modelcontextprotocol.io) server for the Unread Atlas cuneiform corpus. It searches ATF, English, tablet metadata, Atlas articles, and ORACC name lists. It does not write to the corpus, and it does not serve text the license policy excludes.

Two binaries:

| Binary | Role |
| --- | --- |
| `unread-import` | Reads the Dec 9 corpus snapshot and the side files below, and writes one `unread.sqlite` with FTS5 indexes. |
| `unread-mcp` | Serves that database over stdio, or over streamable HTTP. HTTP binds localhost unless `-allow-lan` is set. |

Both are pure Go (`modernc.org/sqlite`, `CGO_ENABLED=0`) and cross-compile for `linux/amd64` and `linux/arm64` (DGX Spark). The MCP SDK is `github.com/modelcontextprotocol/go-sdk`.

The snapshot is opened read-only. The importer writes `unread.sqlite.building` and renames it into place. Build the database on local disk. The ORACC name zips live on `/mnt/alpaca` (CIFS); do not put `unread.sqlite` there.

## Build

From this directory, on the machine that will run the server:

```sh
cd mcp
CGO_ENABLED=0 go build -o unread-import ./cmd/unread-import
CGO_ENABLED=0 go build -o unread-mcp ./cmd/unread-mcp
```

Cross-compile (no C compiler required):

```sh
CGO_ENABLED=0 GOOS=linux GOARCH=arm64 go build -o unread-mcp-arm64 ./cmd/unread-mcp
CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go build -o unread-mcp-amd64 ./cmd/unread-mcp
```

`go test ./...` uses a synthetic corpus of obviously fake strings. It does not need the Spark paths.

## Build unread.sqlite on the Spark

Defaults are the 2026-12-13 data-spec paths. The snapshot is the Dec 9 corpus. Held-out files contribute tablet ids only; the importer refuses a path whose name is `test_site_final.json` and does not read reference English or ATF from eval or gate files.

```sh
cd mcp
CGO_ENABLED=0 go build -o unread-import ./cmd/unread-import
CGO_ENABLED=0 go build -o unread-mcp ./cmd/unread-mcp
./unread-import -o /home/darkstar/cursor/unread-db/unread.sqlite
./unread-mcp -db /home/darkstar/cursor/unread-db/unread.sqlite
```

`unread-import` with no flags reads:

| Flag | Default |
| --- | --- |
| `-snapshot` | `/home/darkstar/cursor/unread-db/snapshots/corpus-20261209-layers-cdli6edae20f-tlh22d6132b-cdlion.sqlite` |
| `-atlas` | `/home/darkstar/cursor/new-cuneiform-translations/scripts/atlas/atlas.json` |
| `-articles` | `.../scripts/atlas/content/articles` |
| `-god-links` | `/home/darkstar/cursor/unread-db/staging/greek-20261210/god_links_seed.csv` |
| `-names` | `/mnt/alpaca/cuneiform-raw/oracc/zips/epsd2-names.zip`, `epsd2-admin-names.zip`, `geonames.zip` (repeat the flag to replace the set) |
| `-gate` | `.../atf-translate-test/runs/loop-pilot/design-v3/fair_split.json` (`gate_tablets` only) |
| `-val-site` | `.../data/na/b4-rebuild-v1/val_site.json` (`pairs[].tablet` only) |
| `-val-mix` | `.../runs/valmix-20261213/data-v2-valmix/val_mix.json` (`pairs[].tablet` only) |
| `-blocked-tablets` | `.../runs/fair-eval-v1/blocked_tablets.json` (key `test_site_final` only) |
| `-affected-ids` | `.../aws-cunei-search/out/blocklist-20261108/affected-ids.txt` |
| `-blocklist-sql` | `.../blocklist-20261108/blocklist.sql` (tripwire; the predicate is compiled into the importer) |

A missing default for `-affected-ids` or `-blocklist-sql` is a warning. Any other missing input fails the build. Pass `-etcsl-ids` (one tablet id per line) and `-author-block` (`substr PATTERN` or `word PATTERN`, one per line) to extend the built-in ETCSL and author lists. Those files add ids and rules; they do not turn the built-in rules off.

Known `etcsl_composite` ids in the Dec 9 snapshot, for documentation only (the importer reads the tag table, it does not hardcode these): `P262964`, `P345364`, `P345525`. Add further ETCSL-linked ids with `-etcsl-ids`.

The same Q or P id can sit in more than one ORACC project. The tablet row stays the catalogue edition (`texts.extra_json.project`, otherwise that text's own project). Human and machine English from every other licensed project is kept on that tablet. Each English row stores its project, author, and license. That project is the pair's edition, or, when this text has no pair row, the author credit `ORACC project …`. It is not `text_tags.licence_project` and not `pair_tags.licence_project`. A pair row for a different text does not count. A licence status recorded against the text's licence project does not deny a different edition. A registry child such as `etcsri/proj` is not substituted for the author token `etcsri`. The author project is kept when `licence_registry` approves it and the row is not NC. License, blocklist, ETCSL, author-block, and held-out rules are applied to that row's project: an excluded or blocklisted sibling does not drop another project's English, and it does not inherit the catalogue project's permission. `etcsl_composite`, the etcsl id list, and `test_site_final` stay properties of the whole id. `affected-ids` blocks human English on the catalogue and on pair editions. It does not block an author credit that has no text tag and no pair tag of its own. `text_tags.heldout_hash` is not an exclusion list. `text_tags.heldout_id` is. A range `line_ref` that spans several ATF lines stays in the table with no line id. A named author project is not stored under the catalogue project. The import log line `n_tablets_gained_english` is how many tablets kept English from a project other than the catalogue project.

## Run the server

Stdio is the default. Logging goes to stderr so it does not share the MCP stream.

```sh
./unread-mcp -db /home/darkstar/cursor/unread-db/unread.sqlite
```

Streamable HTTP listens on localhost only unless `-allow-lan` is set. `:8765` and `8765` become `127.0.0.1:8765`. Any other host is rejected.

```sh
./unread-mcp -db /home/darkstar/cursor/unread-db/unread.sqlite -http 127.0.0.1:8765
```

### Container on a LAN host

`-allow-lan` allows a bind such as `0.0.0.0`. Startup logs a warning that the server is reachable beyond localhost. The database is still opened read-only, and `translate` stays off unless `-enable-translate` is set. Publish the port on one host address, and mount the database read-only:

```sh
docker run --rm \
  -p 10.11.12.35:8766:8766 \
  -v /home/darkstar/cursor/unread-db/unread.sqlite:/data/unread.sqlite:ro \
  unread-mcp \
  -db /data/unread.sqlite \
  -http 0.0.0.0:8766 \
  -allow-lan
```

`unread-mcp` in that command is the container image. Inside the container the process listens on `0.0.0.0:8766`. The host publishes that port only on `10.11.12.35`.

`-api-keys` is a comma-separated allowlist, checked before the x402 hook. On HTTP send `X-API-Key` or `Authorization: Bearer`. An empty allowlist leaves the server open. Stdio has no HTTP headers, so the local process is allowed even when an allowlist is set; the x402 hook still runs. This version's x402 hook allows everyone. There is no payment layer.

```sh
./unread-mcp -db /home/darkstar/cursor/unread-db/unread.sqlite -http 127.0.0.1:8765 -api-keys "$UNREAD_MCP_KEY"
```

### MCP client (stdio)

```json
{
  "mcpServers": {
    "unread-atlas": {
      "command": "/home/darkstar/cursor/unread-db/unread-mcp",
      "args": ["-db", "/home/darkstar/cursor/unread-db/unread.sqlite"]
    }
  }
}
```

## Tools

All corpus tools are read-only. Empty text means the policy withheld it.

| Tool | What it returns |
| --- | --- |
| `search_tablets` | Full-text search over ATF, English, and metadata. Filters: `period`, `genre`, `provenience`, `source`, `language`. `limit` default 20, max 50, plus `offset`. Each hit includes `english_projects`, the project of each kept English row. |
| `get_tablet` | One tablet by id, canonical id, or museum number. ATF lines, human English when it can be displayed, machine English, source, period, genre, provenience, license, attribution, and CDLI / ORACC / eBL / site links. Each English row includes its `project`. An ORACC link is included only for a real ORACC project (`saao/saa01`). An internal slug such as `src:cdli:human_en` is not used; a P-number is linked on CDLI. |
| `find_names` | Person, god, and place lookup across the ORACC name lists and `god_links_seed.csv`, plus tablet attestations. `kind` is `person`, `god`, `place`, or `any`. |
| `find_parallels` | Lines similar to an ATF line. SQL ranks a phrase match, then lines with every query token, by bm25. A larger pool is then reranked by character trigrams. |
| `get_article` | One Atlas article by slug, with the full plain text and linked tablet ids. |
| `search_articles` | Full-text search over Atlas articles. Title and slug matches rank above body matches. Each hit is a snippet of about 300 characters. |
| `corpus_stats` | Counts, policy version, and the machine-English label. |
| `translate` | **Off unless `-enable-translate` is set.** POSTs `{atf}` or `{lines}` to the local translate server (`api/translate_server.py`, default `http://127.0.0.1:42226/api/translate`). It does not read or write the corpus. The reply is labeled with the d871547 draft label. |

```sh
./unread-mcp -db /home/darkstar/cursor/unread-db/unread.sqlite -enable-translate
./unread-mcp -db /home/darkstar/cursor/unread-db/unread.sqlite -enable-translate -translate-url http://127.0.0.1:42226/api/translate
```

Machine English in the corpus is only the d871547 draft. The label is exactly:

`Machine draft: Unread Atlas ATF-to-English model (version d871547), not reviewed by a specialist`

## License policy

Display uses `can_republish`, not `can_train`. The importer applies every rule below so excluded text is never written to `unread.sqlite`. The server applies the same row checks again on read. `held_out` is internal and is never selected or returned.

| Rule | What is stored | Test |
| --- | --- | --- |
| eBL (`source_id='ebl'` or `sources.can_republish_atf=0`) | Metadata and links only. No ATF, human English, or machine English. | `TestDecideText`, `TestImportLicenseRules`, `TestToolsHideLicensedText` |
| ETCSL: `can_republish=0`, blocklist `etcsl` test, `etcsl_composite` tag, and the configurable `-etcsl-ids` list | No ATF and no English for composite and listed ids. A human row whose author, license, edition, or version contains `etcsl` is dropped; ATF stays. ETCSRI is kept, because `etcsri` does not contain `etcsl`. | `TestDecideText`, `TestHideHumanRules`, `TestImportLicenseRules`, `TestToolsHideLicensedText` |
| `text_tags.blocklist` and `affected-ids.txt` | Human English dropped for that project. `affected-ids` drops catalogue and pair-edition human English. An author credit with no tag of its own stays when the registry approves it. ATF and d871547 machine English stay. | `TestImportLicenseRules`, `TestToolsHideLicensedText` |
| Same id in more than one ORACC project | Catalogue project stays on the tablet. Each other project's English is kept or dropped on its own license, blocklist, ETCSL, and author rules. | `TestImportLicenseRules`, `TestToolsHideLicensedText` |
| `blocklist.sql` predicate, re-applied to human rows: `saao/%`, `rinap/%`, author `Tadmor, Hayim & Yamada%`, `Novotny, Jamie & Jeffers%`, `Weiersh%Novotny%` | Human English dropped. ATF stays. | `TestHideHumanRules`, `TestImportLicenseRules` |
| Author block: substring `Wasserman` and `AkkLove`, whole word `seal` (so "sealed" is kept), plus `-author-block` | Human English dropped. | `TestContainsWordSeal`, `TestDefaultAuthorRulesAlwaysPresent`, `TestAuthorRules`, `TestImportLicenseRules`, `TestToolsHideLicensedText` |
| `hayden_pairs` | Human and machine English dropped. ATF stays when the source allows it. | `TestHideMachineRules`, `TestImportLicenseRules` |
| CDLI `automated-translation` rows, B2c machine English, and any machine version other than the `d871547` prefix | Not imported. | `TestHideMachineRules`, `TestImportLicenseRules` |
| License NC (`NC` flag or a NonCommercial / CC BY-NC string), or registry status unverified, copyright-only, under review, excluded, or reserved | Metadata only, `eval_only` and `restricted`. | `TestDecideText`, `TestLicenseIsNC`, `TestImportLicenseRules`, `TestToolsHideLicensedText` |
| Registry `display-only` and `train_approval_needed` | Text stays when the row's `can_republish=1`. A registry `can_republish=0` on a display-only row does not withhold text. | `TestDecideText`, `TestImportLicenseRules` |
| `can_republish=0` on a human row | That human row is dropped. `can_train=1` does not bring it back. | `TestImportLicenseRules` |
| d871547 machine English | Imported and served with the label above. | `TestMachineLabelExact`, `TestImportLicenseRules`, `TestToolsHideLicensedText` |
| `test_site_final` ids from `blocked_tablets.json` (and the same tag) | Tablet omitted entirely. The content file `test_site_final.json` is refused. | `TestLoadIDsOnly`, `TestRefuseContentFile`, `TestImportLicenseRules`, `TestToolsHideLicensedText` |
| `gate`, `val_site`, `val_mix` | Included. Internal `held_out` flag, never returned by a tool. Reference English in those files is not read. | `TestLoadIDsOnly`, `TestImportLicenseRules`, `TestToolsHideLicensedText` |
| `translations_detached_edition_mismatch`, `lines_history`, `atf_segment`, `can_train` | Not read. | `TestQueriesDoNotReadForbiddenColumns`, `TestImportLicenseRules` |
| Atlas `love-texts` pages | Not ingested. | `TestImportLicenseRules` |
| Non-English human rows (`de`, and anything other than `en` / `eng` / `english` / `en-*`) | Dropped. An empty language is kept. | `TestImportLicenseRules` |
| Rows inserted after import that the policy would hide (eBL line, Wasserman, etcsl, non-d871547 machine) | Hidden again at read time. | `TestToolsHideLicensedText` |
| API-key allowlist before x402; HTTP bound to localhost unless `-allow-lan` | Access hook, no payment in this version. | `TestAllowlistBeforeX402`, `TestListenAddr`, `TestListenAddrAllowLAN` |
| stdio MCP | `initialize`, tool list, search, eBL get, disabled translate. | `TestStdioSmoke` |

Policy version stored in the database: `2026-12-13.2`.
