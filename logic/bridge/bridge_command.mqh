#ifndef BRIDGE_COMMAND_MQH
#define BRIDGE_COMMAND_MQH

#include "bridge_apply.mqh"

/*
Supervisor command file, schema_version = 1. Written by the Python
supervisor, read by this EA. The EA never writes this file.

{
  "schema_version": 1,
  "seq": 42,
  "issued_at": 1751500000,   // unix epoch seconds, UTC — Python: int(time.time())
  "ttl_sec": 30,             // command is stale if now - issued_at > ttl_sec
  "long":  { <side overrides> },
  "short": { <side overrides> }
}

<side overrides> — all fields optional. A field left out means "no opinion,
keep whatever value is currently set" for as long as the command stays fresh:

  "open_positions":    bool    // allow opening additional grid levels
  "open_first_order":  bool    // allow opening a brand-new base position
  "grid_step":         int     // pips (converted to points internally)
  "take_proffit":      int     // pips (converted to points internally)
  "multi_lots_factor": double  // lot multiplier applied per grid level
  "mult_stop":         int     // grid level at which the multiplier stops growing (0 = no cap)
  "max_lot":           double  // coefficient against the base lot, NOT an absolute lot size

Writer contract (Python side): write to a temp file in the same directory,
then rename/replace it over the target — never modify the target file in
place. Refresh issued_at well before ttl_sec elapses (heartbeat). If the file
goes missing, becomes unreadable/malformed, or its lease expires, the EA
reverts every field above to the value captured at OnInit and holds that
until a fresh, valid command arrives.

Values arriving outside the clamp ranges (bridge_apply.mqh) are rejected
field-by-field (the previous value is kept and an error is logged) — a bad
number from the supervisor must not block the boolean kill-switch fields
from applying.
*/

#define SUP_MAX_CLOCK_SKEW_SEC 5

class bridge_side_defaults_t : public disposable_obj {
public:
	bool   open_positions;
	bool   open_first_order;
	int    grid_step;
	int    take_proffit;
	double multi_lots_factor;
	int    mult_stop;
	double max_lot;

	static bridge_side_defaults_t *capture ( setting_t *settings ) {
		bridge_side_defaults_t *result = new bridge_side_defaults_t();
		result.open_positions    = settings.open_positions;
		result.open_first_order  = settings.open_first_order;
		result.grid_step         = settings.grid_step;
		result.take_proffit      = settings.take_proffit;
		result.multi_lots_factor = settings.multi_lots_factor;
		result.mult_stop         = settings.mult_stop;
		result.max_lot           = settings.max_lot;
		return result;
	}

	void restore ( setting_t *settings ) {
		settings.open_positions    = open_positions;
		settings.open_first_order  = open_first_order;
		settings.grid_step         = grid_step;
		settings.take_proffit      = take_proffit;
		settings.multi_lots_factor = multi_lots_factor;
		settings.mult_stop         = mult_stop;
		settings.max_lot           = max_lot;
	}
};

logic_handler          *_bridge_long_handler    = NULL;
logic_handler           *_bridge_short_handler   = NULL;
bridge_side_defaults_t  *_bridge_long_defaults   = NULL;
bridge_side_defaults_t  *_bridge_short_defaults  = NULL;

class bridge {
private:
	static bool _override_active;
	static long _last_applied_seq;

	static bool read_file ( string file_path, string &out_content ) {
		if ( !FileIsExist ( file_path, FILE_COMMON ) ) {
			return false;
		}

		int handle = FileOpen ( file_path,
								 FILE_READ | FILE_TXT | FILE_ANSI | FILE_COMMON | FILE_SHARE_READ | FILE_SHARE_WRITE );

		if ( handle == INVALID_HANDLE ) {
			return false;
		}

		out_content = "";

		while ( !FileIsEnding ( handle ) ) {
			out_content += FileReadString ( handle );
		}

		FileClose ( handle );
		return StringLen ( out_content ) > 0;
	}

public:
	static void register_long ( logic_handler *handler ) {
		_bridge_long_handler = handler;
		GC_DISPOSE_IF ( _bridge_long_defaults );
		_bridge_long_defaults = bridge_side_defaults_t::capture ( handler._settings );
	}

	static void register_short ( logic_handler *handler ) {
		_bridge_short_handler = handler;
		GC_DISPOSE_IF ( _bridge_short_defaults );
		_bridge_short_defaults = bridge_side_defaults_t::capture ( handler._settings );
	}

	static void deinit() {
		GC_DISPOSE_IF ( _bridge_long_defaults );
		GC_DISPOSE_IF ( _bridge_short_defaults );
		_bridge_long_handler = NULL;
		_bridge_short_handler = NULL;
		_override_active = false;
	}

	static void revert_if_needed() {
		if ( !_override_active ) {
			return;
		}

		if ( _bridge_long_handler != NULL && _bridge_long_defaults != NULL && _bridge_long_handler.can_update_params() ) {
			_bridge_long_defaults.restore ( _bridge_long_handler._settings );
		}

		if ( _bridge_short_handler != NULL && _bridge_short_defaults != NULL && _bridge_short_handler.can_update_params() ) {
			_bridge_short_defaults.restore ( _bridge_short_handler._settings );
		}

		log_alert ( "[bridge] supervisor command missing/stale - reverted to input defaults" );
		_override_active = false;
	}

	static void process ( string file_path ) {
		string content;

		if ( !read_file ( file_path, content ) ) {
			revert_if_needed();
			return;
		}

		long schema_version = 0;

		if ( !bridge_json::get_int ( content, "schema_version", schema_version ) || schema_version != 1 ) {
			log_error ( "[bridge] missing/unsupported schema_version, ignoring command file" );
			revert_if_needed();
			return;
		}

		long issued_at = 0, ttl_sec = 0, seq = -1;

		if ( !bridge_json::get_int ( content, "issued_at", issued_at )
				|| !bridge_json::get_int ( content, "ttl_sec", ttl_sec )
				|| ttl_sec <= 0 ) {
			log_error ( "[bridge] malformed issued_at/ttl_sec, ignoring command file" );
			revert_if_needed();
			return;
		}

		bridge_json::get_int ( content, "seq", seq );

		long now = ( long ) TimeGMT();

		if ( now - issued_at > ttl_sec || issued_at - now > SUP_MAX_CLOCK_SKEW_SEC ) {
			revert_if_needed();
			return;
		}

		if ( seq != _last_applied_seq ) {
			log_info ( StringFormat ( "[bridge] applying command seq=%d (age=%ds)", seq, ( int ) ( now - issued_at ) ) );
		}

		string side_json;

		if ( bridge_json::get_object ( content, "long", side_json ) ) {
			bridge_apply::side ( _bridge_long_handler, side_json );
		}

		if ( bridge_json::get_object ( content, "short", side_json ) ) {
			bridge_apply::side ( _bridge_short_handler, side_json );
		}

		_override_active = true;
		_last_applied_seq = seq;
	}
};

bool bridge::_override_active = false;
long bridge::_last_applied_seq = -1;

#endif
