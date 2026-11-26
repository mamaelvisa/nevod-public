#ifndef BRIDGE_GRID_STATS_MQH
#define BRIDGE_GRID_STATS_MQH

/*
Diagnostic-only: reconstructs per-cycle grid statistics (how many levels a
grid reached, how long it lived) from the just-finished Strategy Tester
pass's deal history, and appends them to a growing JSONL file so a whole
optuna search's worth of grids can be studied afterward in one place.

One line per cycle, appended (not overwritten) every pass:
{"schema_version": 2, "pass_end": "2025.03.14 10:00:00", "direction": 1, "levels": 3,
 "closed": true, "open_time": "...", "close_time": "...", "lifetime_hours": 12.5, "profit": 42.3}

schema_version was added alongside the 2026-07-05 cycle-grouping rewrite
below - rows from before that rewrite have no schema_version field at all,
so python_bridge/analyze_grid_stats.py treats its absence as "legacy,
possibly mis-grouped" and excludes those rows from summaries by default.

"profit" is the net PnL (profit + swap + commission) summed over every deal
in the cycle - grouping/percentage-of-total-by-level-count is left to the
Python side (python_bridge/analyze_grid_stats.py), which can slice this
however's useful without another MQL5 recompile each time.

2026-07-05 rewrite: the previous version grouped a cycle's orders by parsing
each order's comment for a "base ticket" embedded by
logic_handler.mqh::create_order_comment() and matching it against the level-1
order's own DEAL_POSITION_ID. Found (via directly parsing a real Tester
pass's log and comparing against this file's own output on the identical
pass) to silently MERGE distinct real cycles into fewer reported rows -
total profit stayed correct (it's additive regardless of grouping), but
cycle count and level distribution were wrong, undermining every level-
distribution conclusion drawn from this file across the whole project.

This version groups cycles WITHOUT touching comments or tickets at all:
per direction (buy/sell), the EA only ever has one grid "cycle" open at a
time - is_can_open_first_order() requires lvl==0 (see logic_handler.mqh),
i.e. no first order for that side until the previous cycle has fully
closed. So a cycle boundary is simply "the open position count for this
direction goes from 0 to 1" (start) and "back to 0" (end) - tracked purely
from each position's own entry/exit deals in chronological order, which
HistoryDealsTotal() always returns deals in.

open_buy[]/open_sell[] are two separate flat dynamic arrays rather than one
2D array - MQL5's ArrayResize only resizes a 2D array's first dimension,
keeping every row the same length in the second, so two independently-sized
per-direction dynamic arrays can't be modeled as one 2D array here.
*/

#define BRIDGE_GRID_STATS_FILE_NAME "setka_grid_stats.jsonl"

class bridge_grid_stats {
public:
	static void write() {
		HistorySelect ( 0, TimeCurrent() );
		int total = HistoryDealsTotal();

		int handle = INVALID_HANDLE;
		string pass_end = TimeToString ( TimeCurrent(), TIME_DATE | TIME_SECONDS );

		long   open_buy[];
		long   open_sell[];
		int    cycle_levels[2] = {0, 0};
		long   cycle_open[2] = {0, 0};
		double cycle_profit[2] = {0.0, 0.0};

		// position_id -> direction index, so an OUT deal (whose own deal_type
		// is the OPPOSITE of the position it closes) can be attributed correctly
		long position_ids[];
		int  position_dir[];
		int  position_count = 0;

		for ( int i = 0; i < total; i++ ) {
			ulong deal_ticket = HistoryDealGetTicket ( i );
			if ( deal_ticket == 0 ) {
				continue;
			}

			int deal_type = ( int ) HistoryDealGetInteger ( deal_ticket, DEAL_TYPE );
			if ( deal_type != DEAL_TYPE_BUY && deal_type != DEAL_TYPE_SELL ) {
				continue;   // skip balance/credit/correction deals
			}

			long position_id = ( long ) HistoryDealGetInteger ( deal_ticket, DEAL_POSITION_ID );
			int  deal_entry  = ( int ) HistoryDealGetInteger ( deal_ticket, DEAL_ENTRY );
			long deal_time   = ( long ) HistoryDealGetInteger ( deal_ticket, DEAL_TIME );
			double deal_pnl  = HistoryDealGetDouble ( deal_ticket, DEAL_PROFIT )
								+ HistoryDealGetDouble ( deal_ticket, DEAL_SWAP )
								+ HistoryDealGetDouble ( deal_ticket, DEAL_COMMISSION );

			if ( deal_entry == DEAL_ENTRY_IN ) {
				int dir = ( deal_type == DEAL_TYPE_BUY ) ? 0 : 1;
				int n = ( dir == 0 ) ? ArraySize ( open_buy ) : ArraySize ( open_sell );

				if ( n == 0 ) {
					// new cycle for this direction
					cycle_open[dir]   = deal_time;
					cycle_levels[dir] = 0;
					cycle_profit[dir] = 0.0;
				}

				if ( dir == 0 ) {
					ArrayResize ( open_buy, n + 1 );
					open_buy[n] = position_id;
				} else {
					ArrayResize ( open_sell, n + 1 );
					open_sell[n] = position_id;
				}

				cycle_levels[dir]++;
				cycle_profit[dir] += deal_pnl;

				ArrayResize ( position_ids, position_count + 1 );
				ArrayResize ( position_dir, position_count + 1 );
				position_ids[position_count] = position_id;
				position_dir[position_count] = dir;
				position_count++;

			} else if ( deal_entry == DEAL_ENTRY_OUT || deal_entry == DEAL_ENTRY_OUT_BY ) {
				int dir = -1;
				for ( int p = 0; p < position_count; p++ ) {
					if ( position_ids[p] == position_id ) {
						dir = position_dir[p];
						break;
					}
				}
				if ( dir < 0 ) {
					continue;   // position opened outside the visible history window
				}

				cycle_profit[dir] += deal_pnl;

				bool removed = ( dir == 0 ) ? remove_id ( open_buy, position_id ) : remove_id ( open_sell, position_id );
				if ( !removed ) {
					continue;   // already removed (duplicate OUT_BY leg of a close-by pair)
				}

				int remaining = ( dir == 0 ) ? ArraySize ( open_buy ) : ArraySize ( open_sell );
				if ( remaining == 0 ) {
					double lifetime_hours = ( double ) ( deal_time - cycle_open[dir] ) / 3600.0;
					string line = StringFormat (
									  "{\"schema_version\": 2, \"pass_end\": \"%s\", \"direction\": %d, \"levels\": %d, \"closed\": true, "
									  "\"open_time\": \"%s\", \"close_time\": \"%s\", \"lifetime_hours\": %s, \"profit\": %s}",
									  pass_end,
									  dir == 0 ? 1 : -1,
									  cycle_levels[dir],
									  TimeToString ( ( datetime ) cycle_open[dir], TIME_DATE | TIME_SECONDS ),
									  TimeToString ( ( datetime ) deal_time, TIME_DATE | TIME_SECONDS ),
									  DoubleToString ( lifetime_hours, 2 ),
									  DoubleToString ( cycle_profit[dir], 2 ) );

					if ( handle == INVALID_HANDLE ) {
						handle = FileOpen ( BRIDGE_GRID_STATS_FILE_NAME,
											FILE_READ | FILE_WRITE | FILE_TXT | FILE_ANSI | FILE_COMMON );
						if ( handle == INVALID_HANDLE ) {
							return;
						}
						FileSeek ( handle, 0, SEEK_END );
					}
					FileWriteString ( handle, line + "\n" );
				}
			}
		}

		// any direction still holding open positions at pass-end is an
		// unfinished cycle - log it too (closed=false), same as before
		for ( int dir = 0; dir < 2; dir++ ) {
			int remaining = ( dir == 0 ) ? ArraySize ( open_buy ) : ArraySize ( open_sell );
			if ( remaining == 0 ) {
				continue;
			}
			string line = StringFormat (
							  "{\"schema_version\": 2, \"pass_end\": \"%s\", \"direction\": %d, \"levels\": %d, \"closed\": false, "
							  "\"open_time\": \"%s\", \"close_time\": \"\", \"lifetime_hours\": 0.0, \"profit\": %s}",
							  pass_end,
							  dir == 0 ? 1 : -1,
							  cycle_levels[dir],
							  TimeToString ( ( datetime ) cycle_open[dir], TIME_DATE | TIME_SECONDS ),
							  DoubleToString ( cycle_profit[dir], 2 ) );

			if ( handle == INVALID_HANDLE ) {
				handle = FileOpen ( BRIDGE_GRID_STATS_FILE_NAME,
									FILE_READ | FILE_WRITE | FILE_TXT | FILE_ANSI | FILE_COMMON );
				if ( handle == INVALID_HANDLE ) {
					return;
				}
				FileSeek ( handle, 0, SEEK_END );
			}
			FileWriteString ( handle, line + "\n" );
		}

		if ( handle != INVALID_HANDLE ) {
			FileClose ( handle );
		}
	}

private:
	static bool remove_id ( long &ids[], long value ) {
		int n = ArraySize ( ids );
		for ( int i = 0; i < n; i++ ) {
			if ( ids[i] == value ) {
				for ( int j = i; j < n - 1; j++ ) {
					ids[j] = ids[j + 1];
				}
				ArrayResize ( ids, n - 1 );
				return true;
			}
		}
		return false;
	}
};

#endif
