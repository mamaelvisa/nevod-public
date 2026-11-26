#ifndef BRIDGE_INPUTS_MQH
#define BRIDGE_INPUTS_MQH

sinput bool   SupervisorBridgeEnabled = false;    // master switch, off by default
sinput string SupervisorCommandFileName = "";     // empty = auto "setka_supervisor_<symbol>.json" in Common\Files
sinput int    SupervisorCommandPollingSec = 2;     // how often to re-read the command file

sinput bool   SupervisorReplayEnabled = false;    // backtest-only, off by default
sinput string SupervisorReplayFileName = "";      // empty = auto "setka_replay_<symbol>.jsonl" in Common\Files

string bridge_command_file_path()
{
	if ( StringLen ( SupervisorCommandFileName ) > 0 ) {
		return SupervisorCommandFileName;
	}

	return StringFormat ( "setka_supervisor_%s.json", CURRENT_SYMBOL );
}

string bridge_replay_file_path()
{
	if ( StringLen ( SupervisorReplayFileName ) > 0 ) {
		return SupervisorReplayFileName;
	}

	return StringFormat ( "setka_replay_%s.jsonl", CURRENT_SYMBOL );
}

#endif
