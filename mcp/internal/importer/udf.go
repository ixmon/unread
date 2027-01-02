package importer

import (
	"database/sql/driver"
	"fmt"
	"strings"

	"github.com/ixmon/unread/mcp/internal/policy"
	"modernc.org/sqlite"
)

func init() {
	sqlite.MustRegisterDeterministicScalarFunction("unread_license_nc", 1, func(_ *sqlite.FunctionContext, args []driver.Value) (driver.Value, error) {
		return boolInt(policy.LicenseIsNC(asString(args[0]))), nil
	})
	sqlite.MustRegisterDeterministicScalarFunction("unread_has_word", 2, func(_ *sqlite.FunctionContext, args []driver.Value) (driver.Value, error) {
		return boolInt(policy.ContainsWord(strings.ToLower(asString(args[0])), strings.ToLower(asString(args[1])))), nil
	})
	sqlite.MustRegisterDeterministicScalarFunction("unread_hide_human_core", 5, func(_ *sqlite.FunctionContext, args []driver.Value) (driver.Value, error) {
		return boolInt(policy.HideHumanCore(asString(args[0]), asString(args[1]), asString(args[2]), asString(args[3]), asString(args[4]))), nil
	})
	sqlite.MustRegisterDeterministicScalarFunction("unread_hide_machine", 4, func(_ *sqlite.FunctionContext, args []driver.Value) (driver.Value, error) {
		return boolInt(policy.HideMachine(asString(args[0]), asString(args[1]), asString(args[2]), asString(args[3]))), nil
	})
}

func boolInt(v bool) int64 {
	if v {
		return 1
	}
	return 0
}

func asString(v driver.Value) string {
	switch t := v.(type) {
	case nil:
		return ""
	case string:
		return t
	case []byte:
		return string(t)
	default:
		return fmt.Sprint(t)
	}
}
