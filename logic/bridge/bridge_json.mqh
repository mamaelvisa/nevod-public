#ifndef BRIDGE_JSON_MQH
#define BRIDGE_JSON_MQH

// Minimal, purpose-built reader for the flat, two-level JSON shape used by the
// supervisor command file (see bridge_command.mqh for the schema). This is
// NOT a general JSON parser: no arrays, no unicode escapes, no nesting beyond
// one level ("long"/"short" objects inside the top-level object).
class bridge_json {
private:
	static int skip_ws ( string s, int pos ) {
		int len = StringLen ( s );

		while ( pos < len ) {
			ushort c = StringGetCharacter ( s, pos );

			if ( c != ' ' && c != '\t' && c != '\r' && c != '\n' ) {
				break;
			}

			pos++;
		}

		return pos;
	}

	// Position right after the ':' that follows a top-level "key" in s, or -1.
	static int find_value_start ( string s, string key ) {
		string needle = "\"" + key + "\"";
		int len = StringLen ( s );
		int search_from = 0;

		while ( true ) {
			int at = StringFind ( s, needle, search_from );

			if ( at < 0 ) {
				return -1;
			}

			int after_key = at + StringLen ( needle );
			int colon_pos = skip_ws ( s, after_key );

			if ( colon_pos < len && StringGetCharacter ( s, colon_pos ) == ':' ) {
				return skip_ws ( s, colon_pos + 1 );
			}

			search_from = at + 1;
		}
	}

	// Raw (untyped) value token starting at pos: a quoted string (returned
	// without quotes), an object (returned including braces), or a bare
	// literal (number/true/false) up to the next , } or whitespace.
	static string read_raw_value ( string s, int pos ) {
		int len = StringLen ( s );

		if ( pos >= len ) {
			return "";
		}

		ushort first = StringGetCharacter ( s, pos );

		if ( first == '"' ) {
			// Unescapes \n \r \t \" \\ - needed for multi-line blobs (e.g. a
			// full Tester settings text) carried as a JSON string value.
			// Untouched for every existing caller: none of the live/replay
			// bridge fields ever contained an escape sequence to begin with.
			string result = "";
			int i = pos + 1;
			int segment_start = i;

			while ( i < len ) {
				ushort c = StringGetCharacter ( s, i );

				if ( c == '\\' && i + 1 < len ) {
					result += StringSubstr ( s, segment_start, i - segment_start );
					ushort next = StringGetCharacter ( s, i + 1 );

					if ( next == 'n' ) {
						result += "\n";
					} else if ( next == 'r' ) {
						result += "\r";
					} else if ( next == 't' ) {
						result += "\t";
					} else if ( next == '"' ) {
						result += "\"";
					} else if ( next == '\\' ) {
						result += "\\";
					} else {
						result += StringSubstr ( s, i + 1, 1 );
					}

					i += 2;
					segment_start = i;
					continue;
				}

				if ( c == '"' ) {
					result += StringSubstr ( s, segment_start, i - segment_start );
					return result;
				}

				i++;
			}

			return result;
		}

		if ( first == '{' ) {
			int depth = 0;
			int i = pos;

			while ( i < len ) {
				ushort c = StringGetCharacter ( s, i );

				if ( c == '"' ) {
					i++;

					while ( i < len ) {
						ushort cc = StringGetCharacter ( s, i );

						if ( cc == '\\' ) {
							i += 2;
							continue;
						}

						if ( cc == '"' ) {
							break;
						}

						i++;
					}
				} else if ( c == '{' ) {
					depth++;
				} else if ( c == '}' ) {
					depth--;

					if ( depth == 0 ) {
						return StringSubstr ( s, pos, i - pos + 1 );
					}
				}

				i++;
			}

			return "";
		}

		int i = pos;

		while ( i < len ) {
			ushort c = StringGetCharacter ( s, i );

			if ( c == ',' || c == '}' || c == ' ' || c == '\t' || c == '\r' || c == '\n' ) {
				break;
			}

			i++;
		}

		return StringSubstr ( s, pos, i - pos );
	}

	static bool get_raw ( string s, string key, string &out_value ) {
		int pos = find_value_start ( s, key );

		if ( pos < 0 ) {
			return false;
		}

		string raw = read_raw_value ( s, pos );

		if ( StringLen ( raw ) == 0 ) {
			return false;
		}

		out_value = raw;
		return true;
	}

public:
	// Extracts the substring of a nested object value (e.g. "long": { ... }).
	static bool get_object ( string s, string key, string &out_value ) {
		return get_raw ( s, key, out_value );
	}

	static bool get_bool ( string s, string key, bool &out_value ) {
		string raw;

		if ( !get_raw ( s, key, raw ) ) {
			return false;
		}

		if ( raw != "true" && raw != "false" ) {
			return false;
		}

		out_value = ( raw == "true" );
		return true;
	}

	static bool get_int ( string s, string key, long &out_value ) {
		string raw;

		if ( !get_raw ( s, key, raw ) ) {
			return false;
		}

		out_value = StringToInteger ( raw );
		return true;
	}

	static bool get_double ( string s, string key, double &out_value ) {
		string raw;

		if ( !get_raw ( s, key, raw ) ) {
			return false;
		}

		out_value = StringToDouble ( raw );
		return true;
	}
};

#endif
