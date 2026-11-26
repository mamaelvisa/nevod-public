#ifndef BRIDGE_APPLY_MQH
#define BRIDGE_APPLY_MQH

#include "bridge_json.mqh"

// Shared clamp ranges + field whitelist used by both the live file-based
// bridge (bridge_command.mqh) and the backtest replay loader
// (bridge_replay.mqh) — kept in one place so live and backtest can never
// silently disagree on what a safe override value is.
#define SUP_MIN_GRID_STEP_PIPS 5
#define SUP_MAX_GRID_STEP_PIPS 2000
#define SUP_MIN_TAKE_PROFFIT_PIPS 1
#define SUP_MAX_TAKE_PROFFIT_PIPS 5000
#define SUP_MIN_MULT_STOP 0
#define SUP_MAX_MULT_STOP 20
#define SUP_MIN_MULTI_LOTS_FACTOR 1.0
#define SUP_MAX_MULTI_LOTS_FACTOR 3.0
#define SUP_MIN_MAX_LOT_COEF 0.0
#define SUP_MAX_MAX_LOT_COEF 50.0

class bridge_apply {
private:
	static void log_rejected ( string field, string raw_value ) {
		log_error ( StringFormat ( "[bridge] rejected out-of-range %s=%s, keeping current value", field, raw_value ) );
	}

public:
	// Applies whichever recognized fields are present in side_json onto
	// handler's live settings. Missing fields are left untouched. Numeric
	// fields outside their clamp range are rejected individually (logged,
	// previous value kept) so one bad number can't block the boolean
	// kill-switch fields from applying.
	static void side ( logic_handler *handler, string side_json ) {
		if ( handler == NULL || StringLen ( side_json ) == 0 || !handler.can_update_params() ) {
			return;
		}

		setting_t *settings = handler._settings;

		bool b_value;

		if ( bridge_json::get_bool ( side_json, "open_positions", b_value ) ) {
			settings.open_positions = b_value;
		}

		if ( bridge_json::get_bool ( side_json, "open_first_order", b_value ) ) {
			settings.open_first_order = b_value;
		}

		long i_value;

		if ( bridge_json::get_int ( side_json, "grid_step", i_value ) ) {
			if ( i_value >= SUP_MIN_GRID_STEP_PIPS && i_value <= SUP_MAX_GRID_STEP_PIPS ) {
				settings.grid_step = ( int ) i_value * layer_account::bit_multiplier();
			} else {
				log_rejected ( "grid_step", IntegerToString ( ( int ) i_value ) );
			}
		}

		if ( bridge_json::get_int ( side_json, "take_proffit", i_value ) ) {
			if ( i_value >= SUP_MIN_TAKE_PROFFIT_PIPS && i_value <= SUP_MAX_TAKE_PROFFIT_PIPS ) {
				settings.take_proffit = ( int ) i_value * layer_account::bit_multiplier();
			} else {
				log_rejected ( "take_proffit", IntegerToString ( ( int ) i_value ) );
			}
		}

		if ( bridge_json::get_int ( side_json, "mult_stop", i_value ) ) {
			if ( i_value >= SUP_MIN_MULT_STOP && i_value <= SUP_MAX_MULT_STOP ) {
				settings.mult_stop = ( int ) i_value;
			} else {
				log_rejected ( "mult_stop", IntegerToString ( ( int ) i_value ) );
			}
		}

		double d_value;

		if ( bridge_json::get_double ( side_json, "multi_lots_factor", d_value ) ) {
			if ( d_value >= SUP_MIN_MULTI_LOTS_FACTOR && d_value <= SUP_MAX_MULTI_LOTS_FACTOR ) {
				settings.multi_lots_factor = d_value;
			} else {
				log_rejected ( "multi_lots_factor", DoubleToString ( d_value, 4 ) );
			}
		}

		if ( bridge_json::get_double ( side_json, "max_lot", d_value ) ) {
			if ( d_value >= SUP_MIN_MAX_LOT_COEF && d_value <= SUP_MAX_MAX_LOT_COEF ) {
				settings.max_lot = d_value;
			} else {
				log_rejected ( "max_lot", DoubleToString ( d_value, 4 ) );
			}
		}
	}
};

#endif
