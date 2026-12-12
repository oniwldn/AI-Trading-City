"""R8 + Andy-trades v2 engine — HELD seam (12 Dec 2026).

Andy redirected the redesign to centre on his provided trades with
his demonstrated structure primary where it conflicts with the
earlier pure-R8 design.  The design revision is being done
separately, so the dial-dependent sequence logic is deliberately
NOT built here yet:

  TODO(revised-design): target structure + variant definitions
  TODO(revised-design): entry-zone timeframe (5M vs 1H FVG)
  TODO(revised-design): stop-width floors/caps
  TODO(revised-design): session scope
  TODO(revised-design / James U1-U2): displacement definition,
      sweep requirement

What exists is the stable interface the evaluator, journal and
tests are built against, plus the structure-agnostic DOL map.
``evaluate_r8v2`` returns state "HELD" with the DOL map attached
and never emits a trade plan, so nothing downstream can record a
shadow signal until the revised design lands and this seam is
filled in.
"""

from __future__ import annotations

from agents.dol_map import build_dol_map
from agents.magnets import snapshot_now
from agents.r8v2_config import DEFAULT_R8V2_CONFIG


def evaluate_r8v2(snapshot, context=None, config=DEFAULT_R8V2_CONFIG):
    """Evaluate one tower snapshot.  Currently HELD (see module doc).

    Return shape is the contract for the future engine:
    {state, direction, variant, dol_map, dol, origin, labels,
     trade_plan, invalid_reason, waiting_for, evaluated_at}
    ``trade_plan`` stays None while held.
    """
    context = context or {}
    now = snapshot_now(snapshot, context.get("now"))
    dol_map = context.get("dol_map") or build_dol_map(
        snapshot, now=now, config=config)
    return {
        "state": "HELD",
        "direction": None,
        "variant": config.variant,
        "dol_map": dol_map,
        "dol": None,
        "origin": None,
        "labels": [],
        "trade_plan": None,
        "invalid_reason": None,
        "waiting_for": (
            "Revised design (Andy's provided-trade structure primary) "
            "— sequence logic held, plumbing only."
        ),
        "evaluated_at": now.isoformat(),
        "header_state": "R8V2 HELD · awaiting revised design",
    }
