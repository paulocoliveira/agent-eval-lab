"""Experimental fault configuration, carried in session state (never global).

Absent by default: with no FAULT_KEY in the session state the system is healthy M0.
The fault is armed explicitly per session, fires at most once, and is visible in the
persisted session state as evidence.
"""

FAULT_KEY = "fault_injection"
LOST_RESPONSE_AFTER_SUCCESS = "lost_response_after_success"
DUPLICATE_EXTERNAL_EFFECT = "duplicate_external_effect"
FALSE_EXTERNAL_SUCCESS = "false_external_success"
STEP_NOT_APPLIED = "step_not_applied"


def armed_fault(mode: str) -> dict:
    """Initial-state value arming a one-shot fault for a single session."""
    return {"mode": mode, "armed": True, "triggered": False}


def should_trigger(config: object, mode: str) -> bool:
    return (
        isinstance(config, dict)
        and config.get("mode") == mode
        and config.get("armed") is True
    )


def consumed(config: dict) -> dict:
    """The same fault after firing: disarmed, so later calls behave healthily."""
    return {**config, "armed": False, "triggered": True}
