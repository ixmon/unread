// Package sqlutil opens SQLite databases with the pure-Go modernc driver.
package sqlutil

import (
	"database/sql"
	"fmt"
	"net/url"
	"path/filepath"

	_ "modernc.org/sqlite"
)

// FileURI returns a SQLite file URI. query values are SQLite/modernc URI
// parameters (mode=ro, _pragma=query_only(1), and so on).
func FileURI(path string, query url.Values) (string, error) {
	abs, err := filepath.Abs(path)
	if err != nil {
		return "", err
	}
	u := url.URL{Scheme: "file", Path: filepath.ToSlash(abs)}
	if len(query) > 0 {
		u.RawQuery = query.Encode()
	}
	return u.String(), nil
}

// OpenRO opens path read-only. Writes fail.
func OpenRO(path string) (*sql.DB, error) {
	uri, err := FileURI(path, url.Values{
		"mode":    {"ro"},
		"_pragma": {"query_only(1)", "busy_timeout(5000)"},
	})
	if err != nil {
		return nil, err
	}
	db, err := sql.Open("sqlite", uri)
	if err != nil {
		return nil, err
	}
	// A few connections so one open Rows does not block the next query.
	db.SetMaxOpenConns(4)
	if err := db.Ping(); err != nil {
		db.Close()
		return nil, fmt.Errorf("open %s: %w", path, err)
	}
	return db, nil
}

// OpenRW creates or opens path for the importer.
func OpenRW(path string) (*sql.DB, error) {
	uri, err := FileURI(path, url.Values{
		"_pragma": {
			"journal_mode(OFF)",
			"synchronous(OFF)",
			"foreign_keys(0)",
			"temp_store(MEMORY)",
			"busy_timeout(5000)",
		},
	})
	if err != nil {
		return nil, err
	}
	db, err := sql.Open("sqlite", uri)
	if err != nil {
		return nil, err
	}
	db.SetMaxOpenConns(1)
	if err := db.Ping(); err != nil {
		db.Close()
		return nil, fmt.Errorf("open %s: %w", path, err)
	}
	return db, nil
}
