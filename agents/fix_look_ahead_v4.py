from pathlib import Path
from datetime import datetime
import shutil


# ============================================================
# AI TRADING CITY
# LOOK-AHEAD ENGINE V4.0
# COMPLETE PRICE EXTRACTION FIXER
# ============================================================

ROOT = Path(__file__).resolve().parent

TARGET = ROOT / "agents" / "look_ahead_engine.py"


# ============================================================
# CHECK TARGET EXISTS
# ============================================================

if not TARGET.exists():

    print()
    print("=" * 72)
    print("ERROR")
    print("=" * 72)
    print()

    print("Could not find:")
    print(TARGET)

    print()
    print("Expected location:")
    print(
        ROOT
        / "agents"
        / "look_ahead_engine.py"
    )

    print()

    raise SystemExit(1)


# ============================================================
# READ ORIGINAL
# ============================================================

original = TARGET.read_text(
    encoding="utf-8"
)


# ============================================================
# CREATE BACKUP
# ============================================================

timestamp = datetime.now().strftime(
    "%Y%m%d_%H%M%S"
)

backup = TARGET.with_name(
    f"look_ahead_engine_BACKUP_{timestamp}.py"
)

shutil.copy2(
    TARGET,
    backup
)


# ============================================================
# DISPLAY
# ============================================================

print()
print("=" * 72)
print("AI TRADING CITY")
print("LOOK-AHEAD ENGINE V4.0")
print("PRICE EXTRACTION FIX")
print("=" * 72)
print()

print("Target:")
print(TARGET)

print()

print("Backup:")
print(backup)

print()


# ============================================================
# SAFETY CHECK
# ============================================================

if "def discover_future_scenarios" not in original:

    print("=" * 72)
    print("ERROR")
    print("=" * 72)
    print()

    print(
        "This does not appear to be the expected "
        "LOOK-AHEAD ENGINE V4 file."
    )

    print()
    print("Restoring backup...")

    shutil.copy2(
        backup,
        TARGET
    )

    raise SystemExit(1)


# ============================================================
# INSERT CURRENT PRICE HELPER
# ============================================================

helper_marker = """
def extract_current_price(
    snapshot: Dict[str, Any],
) -> float:
"""


helper_code = '''


def extract_current_price(
    snapshot: Dict[str, Any],
) -> float:
    """
    Extract the live bid price from the MT5 market snapshot.

    Supported MT5 snapshot formats:

        {
            "bid": 29790.9,
            "ask": 29791.9
        }

    and:

        {
            "current_price": {
                "bid": 29790.9,
                "ask": 29791.9
            }
        }

    The existing AI Trading City MT5 market-data engine
    uses the nested current_price structure.

    This function deliberately prefers BID because the
    Look-Ahead Engine uses the live market price as its
    reference point.
    """

    if not isinstance(
        snapshot,
        dict,
    ):
        return 0.0

    # --------------------------------------------------------
    # 1. Top-level bid
    # --------------------------------------------------------

    value = safe_float(
        snapshot.get(
            "bid"
        )
    )

    if value > 0:
        return value

    # --------------------------------------------------------
    # 2. Nested current_price dictionary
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
    # 3. Scalar current_price fallback
    # --------------------------------------------------------

    value = safe_float(
        current_price
    )

    if value > 0:
        return value

    # --------------------------------------------------------
    # 4. Ask fallback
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


# ============================================================
# ADD HELPER ONLY IF IT DOES NOT ALREADY EXIST
# ============================================================

if helper_marker not in original:

    safe_float_marker = """def safe_float(
    value: Any,
    default: float = 0.0,
) -> float:
"""

    safe_float_position = original.find(
        safe_float_marker
    )

    if safe_float_position == -1:

        print()
        print(
            "ERROR: Could not find safe_float()."
        )

        print()
        print(
            "The file structure is different "
            "from expected V4."
        )

        print()
        print("Original file has NOT been modified.")

        raise SystemExit(1)

    # Find the end of safe_float by locating the
    # next function definition after it.
    next_def = original.find(
        "\ndef ",
        safe_float_position + 1
    )

    if next_def == -1:

        print()
        print(
            "ERROR: Could not determine where "
            "safe_float() ends."
        )

        print()
        print("Original file has NOT been modified.")

        raise SystemExit(1)

    original = (
        original[:next_def]
        + helper_code
        + original[next_def:]
    )

    print(
        "✓ Added extract_current_price()."
    )

else:

    print(
        "✓ extract_current_price() already exists."
    )


# ============================================================
# FIX analyze_look_ahead() CURRENT PRICE
# ============================================================

old_main_1 = '''    current_price = safe_float(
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


new_main_1 = '''    current_price = extract_current_price(
        snapshot
    )
'''


if old_main_1 in original:

    original = original.replace(
        old_main_1,
        new_main_1,
        1
    )

    print(
        "✓ Fixed analyze_look_ahead() "
        "current-price extraction."
    )

elif new_main_1 in original:

    print(
        "✓ analyze_look_ahead() price "
        "extraction is already fixed."
    )

else:

    print()
    print(
        "WARNING: Could not find the original "
        "analyze_look_ahead() price block."
    )


# ============================================================
# FIX discover_future_scenarios()
# ============================================================

old_discovery = '''    bid = safe_float(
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


new_discovery = '''    bid = extract_current_price(
        snapshot
    )

    if bid <= 0:
        return []
'''


if old_discovery in original:

    original = original.replace(
        old_discovery,
        new_discovery,
        1
    )

    print(
        "✓ Fixed discover_future_scenarios() "
        "price extraction."
    )

elif new_discovery in original:

    print(
        "✓ discover_future_scenarios() "
        "price extraction is already fixed."
    )

else:

    print()
    print(
        "WARNING: Could not find the original "
        "discover_future_scenarios() price block."
    )


# ============================================================
# VERIFY REQUIRED CODE EXISTS
# ============================================================

required_checks = [

    (
        "extract_current_price()",
        "def extract_current_price("
    ),

    (
        "analyze_look_ahead() price call",
        "current_price = extract_current_price("
    ),

    (
        "discover_future_scenarios() price call",
        "bid = extract_current_price("
    ),

]


print()
print("Running structural checks...")
print()


failed = False


for name, pattern in required_checks:

    if pattern in original:

        print(
            f"  ✓ {name}"
        )

    else:

        print(
            f"  ✗ {name}"
        )

        failed = True


# ============================================================
# STOP IF STRUCTURAL CHECK FAILED
# ============================================================

if failed:

    print()
    print("=" * 72)
    print("FIX ABORTED")
    print("=" * 72)
    print()

    print(
        "The expected V4 structure was not found."
    )

    print(
        "Your original file has NOT been overwritten."
    )

    print()

    raise SystemExit(1)


# ============================================================
# PYTHON SYNTAX CHECK
# ============================================================

print()
print("Checking Python syntax...")


try:

    compile(
        original,
        str(TARGET),
        "exec"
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
        "Restoring original file..."
    )

    shutil.copy2(
        backup,
        TARGET
    )

    print()
    print(
        "Original file restored."
    )

    raise SystemExit(1)


print(
    "✓ Python syntax check passed."
)


# ============================================================
# WRITE CORRECTED FILE
# ============================================================

TARGET.write_text(
    original,
    encoding="utf-8"
)


# ============================================================
# FINAL
# ============================================================

print()
print("=" * 72)
print("FIX COMPLETE")
print("=" * 72)
print()

print(
    "LOOK-AHEAD ENGINE V4.0 has been fixed."
)

print()

print(
    "MT5 current price can now be read from:"
)

print(
    "  snapshot['bid']"
)

print(
    "  snapshot['current_price']['bid']"
)

print(
    "  snapshot['current_price']['price']"
)

print(
    "  snapshot['current_price']['value']"
)

print()

print(
    "The original V4 file was backed up to:"
)

print(
    backup
)

print()

print("=" * 72)
print("NEXT COMMAND")
print("=" * 72)
print()

print(
    r"python agents\look_ahead_engine.py"
)

print()