"""Explanation facility: why was a rule fired / why was a conclusion reached."""


def explain_rule(trace):
    return (f"{trace['rule_id']} - {trace['name']} (cycle {trace['cycle']})\n"
            f"IF {' AND '.join(trace['conditions'])}\n"
            f"THEN {', '.join(trace['conclusions'])}\n"
            f"BECAUSE: {trace['explanation']}")


def explain_fact(wm, fact, _depth=0, _seen=None):
    """Return the derivation chain of a fact as indented lines."""
    _seen = _seen if _seen is not None else set()
    pad = "  " * _depth
    prov = wm.provenance(fact)
    if prov is None:
        return [f"{pad}{fact}  (unknown fact)"]
    if prov["source"] in ("user", "engine"):
        label = "given by the student" if prov["source"] == "user" else "asserted by the engine"
        return [f"{pad}{fact}  [{label}]"]
    lines = [f"{pad}{fact}  [derived by {prov['source']}]"]
    if fact in _seen:
        return lines
    _seen.add(fact)
    for parent in prov["because"]:
        lines.extend(explain_fact(wm, parent, _depth + 1, _seen))
    return lines


def build_explanation(result):
    """Human-readable explanation for a full inference result."""
    out = {"rules": [explain_rule(t) for t in result.fired_rules], "departments": {}}
    for dept in result.departments:
        out["departments"][dept] = "\n".join(explain_fact(result.working_memory, f"department={dept}"))
    out["summary"] = (f"{len(result.fired_rules)} rule(s) fired in {result.cycles} cycle(s); "
                      f"{len(result.departments)} department(s) selected.")
    return out
