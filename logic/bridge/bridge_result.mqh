#ifndef BRIDGE_RESULT_MQH
#define BRIDGE_RESULT_MQH

/*
Backtest result handoff to Python, written once by OnTester() at the end of
a single Strategy Tester pass. The search loop (python_bridge/optimize_
supervisor_config.py) launches exactly one Tester pass at a time and waits
for the terminal process to exit before reading this file, so there is no
concurrent-writer race to guard against here (unlike the live command file,
which genuinely has two independent, overlapping processes involved).

{"recovery_factor": 1.23, "profit": 456.7, "equity_dd": 123.4, "trades": 42,
 "sharpe_ratio": 0.85}

Fixed file name, not per-symbol - only one Tester pass ever runs at a time
in this workflow. Overwritten every pass, so run_backtest_pass()'s polling
always reads exactly the pass it just triggered.

A second, append-only file (setka_pass_history.jsonl) keeps every pass's
numbers instead of just the last one - optuna's own Study is in-memory only
(see optimize_supervisor_config.py), so without this the aggregate numbers
for all but the best trial are lost the moment the search script exits.
*/

#define BRIDGE_RESULT_FILE_NAME "setka_tester_result.json"
#define BRIDGE_RESULT_HISTORY_FILE_NAME "setka_pass_history.jsonl"

class bridge_result {
public:
	static void write ( double recovery_factor ) {
		string json = StringFormat (
						   "{\"recovery_factor\": %s, \"profit\": %s, \"equity_dd\": %s, \"trades\": %d, "
						   "\"sharpe_ratio\": %s}",
						   DoubleToString ( recovery_factor, 6 ),
						   DoubleToString ( TesterStatistics ( STAT_PROFIT ), 2 ),
						   DoubleToString ( TesterStatistics ( STAT_EQUITY_DD ), 2 ),
						   ( int ) TesterStatistics ( STAT_TRADES ),
						   DoubleToString ( TesterStatistics ( STAT_SHARPE_RATIO ), 3 ) );

		int handle = FileOpen ( BRIDGE_RESULT_FILE_NAME,
								 FILE_WRITE | FILE_TXT | FILE_ANSI | FILE_COMMON );
		if ( handle != INVALID_HANDLE ) {
			FileWriteString ( handle, json );
			FileClose ( handle );
		}

		int history_handle = FileOpen ( BRIDGE_RESULT_HISTORY_FILE_NAME,
										 FILE_READ | FILE_WRITE | FILE_TXT | FILE_ANSI | FILE_COMMON );
		if ( history_handle != INVALID_HANDLE ) {
			FileSeek ( history_handle, 0, SEEK_END );
			FileWriteString ( history_handle, json + "\n" );
			FileClose ( history_handle );
		}
	}
};

#endif
