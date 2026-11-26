#ifndef BRIDGE_REPLAY_MQH
#define BRIDGE_REPLAY_MQH

#include "bridge_command.mqh"

/*
Backtest replay schedule (JSON Lines — one flat JSON object per line),
consumed only when layer_account::is_testing() and SupervisorReplayEnabled
are both true. Produced by python_bridge/precompute_backtest_overrides.py
from the exact same regime.py/policy.py code path used live — this lets a
backtest reproduce what the live supervisor would have decided, without a
live Python process (the Strategy Tester cannot talk to one at all) and
without any wall-clock TTL/heartbeat semantics, which don't mean anything
once time is simulated.

Each line:
{"time": 1751500000, "long": { <same fields as bridge_command.mqh> }, "short": { ... }}

"time" is the close time of the bar the decision was made on, in the same
epoch MT5 stores history in — directly comparable to TimeCurrent() during a
backtest (unlike the live bridge, which deliberately uses TimeGMT() to stay
independent of broker time; here we WANT broker/history time, because that's
exactly what TimeCurrent() replays). Lines must be sorted ascending by time.

There is no staleness/TTL concept here — the table is a precomputed, static
fact, not a live lease:
  - before the first entry's time, nothing is overridden (the EA keeps its
    own input defaults, since the schedule has no opinion yet);
  - after the last entry's time, the last known entry keeps being applied. A
    schedule ending before the tested date range is a config mistake on the
    Python side, not something the EA should paper over by silently
    reverting mid-test — a one-time log line flags it instead.
*/

string  _bridge_replay_long_json[];
string  _bridge_replay_short_json[];
datetime _bridge_replay_times[];
int     _bridge_replay_count = 0;
int     _bridge_replay_cursor = 0;
bool    _bridge_replay_enabled = false;
bool    _bridge_replay_past_end_warned = false;

class bridge_replay {
private:
	static bool read_all_lines ( string file_path, string &lines[] ) {
		if ( !FileIsExist ( file_path, FILE_COMMON ) ) {
			return false;
		}

		int handle = FileOpen ( file_path,
								 FILE_READ | FILE_TXT | FILE_ANSI | FILE_COMMON | FILE_SHARE_READ | FILE_SHARE_WRITE );

		if ( handle == INVALID_HANDLE ) {
			return false;
		}

		string content = "";

		while ( !FileIsEnding ( handle ) ) {
			content += FileReadString ( handle ) + "\n";
		}

		FileClose ( handle );

		int found = StringSplit ( content, '\n', lines );
		return found > 0;
	}

public:
	static void init ( string file_path ) {
		_bridge_replay_count = 0;
		_bridge_replay_cursor = 0;
		_bridge_replay_enabled = false;
		_bridge_replay_past_end_warned = false;

		string lines[];

		if ( !read_all_lines ( file_path, lines ) ) {
			log_error ( StringFormat ( "[bridge_replay] schedule file not found or empty: %s", file_path ) );
			return;
		}

		int line_count = ArraySize ( lines );
		ArrayResize ( _bridge_replay_times, line_count );
		ArrayResize ( _bridge_replay_long_json, line_count );
		ArrayResize ( _bridge_replay_short_json, line_count );

		for ( int i = 0; i < line_count; i++ ) {
			string line = lines[i];

			if ( StringLen ( line ) == 0 ) {
				continue;
			}

			long time_value;

			if ( !bridge_json::get_int ( line, "time", time_value ) ) {
				continue;
			}

			string long_obj = "", short_obj = "";
			bridge_json::get_object ( line, "long", long_obj );
			bridge_json::get_object ( line, "short", short_obj );

			_bridge_replay_times[_bridge_replay_count] = ( datetime ) time_value;
			_bridge_replay_long_json[_bridge_replay_count] = long_obj;
			_bridge_replay_short_json[_bridge_replay_count] = short_obj;
			_bridge_replay_count++;
		}

		ArrayResize ( _bridge_replay_times, _bridge_replay_count );
		ArrayResize ( _bridge_replay_long_json, _bridge_replay_count );
		ArrayResize ( _bridge_replay_short_json, _bridge_replay_count );

		_bridge_replay_enabled = _bridge_replay_count > 0;

		log_info ( StringFormat ( "[bridge_replay] loaded %d schedule entries from %s", _bridge_replay_count, file_path ) );
	}

	static void process() {
		if ( !_bridge_replay_enabled || _bridge_replay_count == 0 ) {
			return;
		}

		datetime now = TimeCurrent();

		if ( now < _bridge_replay_times[0] ) {
			return; // before the first entry — keep the EA's own input defaults
		}

		while ( _bridge_replay_cursor + 1 < _bridge_replay_count
				&& _bridge_replay_times[_bridge_replay_cursor + 1] <= now ) {
			_bridge_replay_cursor++;
		}

		if ( _bridge_replay_cursor == _bridge_replay_count - 1
				&& now > _bridge_replay_times[_bridge_replay_cursor]
				&& !_bridge_replay_past_end_warned ) {
			log_error ( "[bridge_replay] backtest ran past the end of the precomputed schedule - holding the last known entry, regenerate a longer schedule for this range" );
			_bridge_replay_past_end_warned = true;
		}

		bridge_apply::side ( _bridge_long_handler, _bridge_replay_long_json[_bridge_replay_cursor] );
		bridge_apply::side ( _bridge_short_handler, _bridge_replay_short_json[_bridge_replay_cursor] );
	}
};

#endif
