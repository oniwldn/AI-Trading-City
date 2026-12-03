# AI Trading City — master on/off switch.
#
# The city only records demo/paper trades while the switch is ON.
# Andy turns it on by saying "fire up Mordor" and off by saying
# "shut down Mordor". Oni flips the flag by editing
# data/city_state.json and pushing to GitHub — the deployed
# Streamlit app picks it up on its automatic redeploy.
#
# When OFF:
#   - live prices, bias, War Council, 3D city and AT A GLANCE
#     all keep showing (the city is dormant, not dead)
#   - NO new demo trade is recorded, even on TRADE_APPROVED
#   - any demo trade already open still closes out normally
#     against the live bid (so nothing is stranded mid-trade)
#
# Default is OFF when the file is missing or unreadable, so a
# fresh checkout never trades without Andy asking for it.

import json
from pathlib import Path

CITY_STATE_PATH = Path(__file__).resolve().parent / "city_state.json"


def is_city_on():
    """Return True only when data/city_state.json says city_on: true."""
    try:
        state = json.loads(CITY_STATE_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return bool(state.get("city_on", False))


def set_city_on(on):
    """Write the flag (used by local tooling, not by the app)."""
    CITY_STATE_PATH.write_text(
        json.dumps({"city_on": bool(on)}, indent=2) + "\n",
        encoding="utf-8",
    )
    return bool(on)
