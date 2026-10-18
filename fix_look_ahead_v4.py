from pathlib import Path
from datetime import datetime
import shutil


# ============================================================
# AI TRADING CITY
# LOOK-AHEAD ENGINE V4.0 - PRICE EXTRACTION FIX
# ============================================================

ROOT = Path(__file__).resolve().parent

TARGET = ROOT / "agents" / "look_ahead_engine.py"

if not TARGET.exists():
    print()
    print("=" * 72)
    print("ERROR")
    print("=" * 72)
    print()
    print(f"Could not find:")
    print(TARGET)
    print()
    print("Make sure this fixer is inside:")
    print("AI Trading City")
    print()
    raise SystemExit(1)


# ============================================================
# BACKUP
# ============================================================

timestamp = datetime.now().strftime(
    "%Y%m%d_%H%M%S"
)

BACKUP = TARGET.with_name(
    f"look_ahead_engine_BACKUP_{timestamp}.py"
)

shutil.copy2(
    TARGET,
    BACKUP,
)

print()
print("=" * 72)
print("AI TRADING CITY")
print("LOOK-AHEAD ENGINE V4.0 FIX")
print("=" * 72)
print()

print("Target:")
print(TARGET)

print()
print("Backup created:")
print(BACKUP)

print()


# ============================================================
# READ FILE
# ============================================================

text = TARGET.read_text(
    encoding="utf-8"
)


# ============================================================
# 1. ADD ROBUST CURRENT PRICE HELPER
# ============================================================

old_safe_float = '''def safe_float(
    value: Any,
    default: float = 0.0,
) -> float:

    try:
        return float(value)
    except (TypeError, ValueError):
        return default
'''


new_safe_float = '''def safe_float(
    value: Any,
    default: float = 0.0,
) -> float:

    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def extract_current_price(
    snapshot: Dict[str, Any],
) -> float:
    """
    Extract the live NAS100 bid price from the MT5 snapshot.

    The MT5 market-data engine may expose price information in
    more than one format.

    Supported formats include:

        {
            "bid": 29790.9,
            "ask": 29791.9
        }

    or:

        {
            "current_price": {
                "bid": 29790.9,
                "ask": 29791.9
            }
        }

    The nested current_price format is the existing MT5
    snapshot structure used by the AI Trading City market-data
    engine.

    The Look-Ahead Engine uses the bid as its live reference.
    """

    if not isinstance(
        snapshot,
        dict,
    ):
        return 0.0

    # --------------------------------------------------------
    # 1. Preferred: top-level bid
    # --------------------------------------------------------

    value = safe_float(
        snapshot.get(
            "bid"
        )
    )

    if value > 0:
        return value

    # --------------------------------------------------------
    # 2. Existing MT5 structure:
    #
    #    current_price = {
    #        "bid": ...,
    #        "ask": ...
    #    }
    # --------------------------------------------------------

    current_price = snapshot.get(
        "current_price"
    )

    if isinstance(
        current_price,
        dict,
    ):

        value = safe_float(
            current_price.get(
                "bid"
            )
        )

        if value > 0:
            return value

        # ----------------------------------------------------
        # Additional scalar fields, if supplied by a future
        # market-data version.
        # ----------------------------------------------------

        value = safe_float(
            current_price.get(
                "price"
            )
        )

        if value > 0:
            return value

        value = safe_float(
            current_price.get(
                "value"
            )
        )

        if value > 0:
            return value

    # --------------------------------------------------------
    # 3. Fallback: current_price itself is already numeric.
    # --------------------------------------------------------

    value = safe_float(
        current_price
    )

    if value > 0:
        return value

    # --------------------------------------------------------
    # 4. Final fallback: ask price.
    # --------------------------------------------------------

    value = safe_float(
        snapshot.get(
            "ask"
        )
    )

    if value > 0:
        return value

    return 0.0
'''


if old_safe_float not in text:
    print("ERROR: Could not locate safe_float() function.")
    print("The file may already have been modified.")
    print()
    print("No changes were made.")
    print()
    raise SystemExit(1)


text = text.replace(
    old_safe_float,
    new_safe_float,
    1,
)


print("✓ Added robust MT5 current-price extractor.")


# ============================================================
# 2. FIX MAIN ANALYSIS PRICE EXTRACTION
# ============================================================

old_main_price = '''    current_price = safe_float(
        snapshot.get(
            "bid",
            snapshot.get(
                "current_price",
                snapshot.get(
                    "ask",
                    0.0,
                ),
            ),
        )
    )
'''


new_main_price = '''    current_price = extract_current_price(
        snapshot
    )
'''


if old_main_price not in text:
    print()
    print(
        "ERROR: Could not locate the main "
        "current_price extraction block."
    )
    print()
    print("No further changes were made.")
    print()
    raise SystemExit(1)


text = text.replace(
    old_main_price,
    new_main_price,
    1,
)


print(
    "✓ Fixed main analyze_look_ahead() "
    "price extraction."
)


# ============================================================
# 3. FIX FUTURE SCENARIO DISCOVERY PRICE EXTRACTION
# ============================================================

old_discovery_price = '''    bid = safe_float(
        snapshot.get(
            "bid",
            snapshot.get(
                "current_price",
                0.0,
            ),
        )
    )

    if bid <= 0:
        bid = safe_float(
            snapshot.get(
                "ask",
                0.0,
            )
        )

    if bid <= 0:
        return []
'''


new_discovery_price = '''    bid = extract_current_price(
        snapshot
    )

    if bid <= 0:
        return []
'''


if old_discovery_price not in text:
    print()
    print(
        "ERROR: Could not locate the "
        "discover_future_scenarios() "
        "price extraction block."
    )
    print()
    print("No further changes were made.")
    print()
    raise SystemExit(1)


text = text.replace(
    old_discovery_price,
    new_discovery_price,
    1,
)


print(
    "✓ Fixed discover_future_scenarios() "
    "price extraction."
)


# ============================================================
# WRITE CORRECTED FILE
# ============================================================

TARGET.write_text(
    text,
    encoding="utf-8",
)


# ============================================================
# VALIDATE PYTHON SYNTAX
# ============================================================

print()
print("Checking Python syntax...")

try:

    compile(
        text,
        str(TARGET),
        "exec",
    )

except SyntaxError as exc:

    print()
    print("=" * 72)
    print("SYNTAX ERROR")
    print("=" * 72)
    print()
    print(exc)
    print()
    print(
        "Restoring the original file "
        "from the backup..."
    )

    shutil.copy2(
        BACKUP,
        TARGET,
    )

    print()
    print("Original file restored.")
    print()
    raise SystemExit(1)


# ============================================================
# COMPLETE
# ============================================================

print()
print("=" * 72)
print("FIX COMPLETE")
print("=" * 72)
print()

print("Look-Ahead Engine V4.0 has been updated.")
print()

print("Backup:")
print(BACKUP)

print()
print("The following was fixed:")
print()
print("  1. Robust MT5 current-price extraction")
print("  2. Main Look-Ahead price extraction")
print("  3. Future scenario discovery price extraction")
print()

print("Python syntax check: PASSED")
print()

print("=" * 72)
print("NEXT STEP")
print("=" * 72)
print()

print(
    r"Run:"
)

print()
print(
    r"python agents\look_ahead_engine.py"
)

print()
print("=" * 72)