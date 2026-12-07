"""Priority assessment (Low / Medium / High) from the priority facts the rules concluded."""

ORDER = {"low": 0, "medium": 1, "high": 2}


def assess_priority(fired_rules):
    """Highest priority concluded by any fired rule; Low when none concluded one."""
    best, reasons = "low", []
    for trace in fired_rules:
        for concl in trace["conclusions"]:
            if concl.startswith("priority="):
                level = concl.split("=", 1)[1]
                reasons.append(f"{trace['rule_id']}: {trace['name']} -> {level}")
                if ORDER[level] > ORDER[best]:
                    best = level
    if not reasons:
        reasons.append("No rule raised the priority, so the default (Low) applies.")
    return {"level": best.capitalize(), "reasons": reasons}
