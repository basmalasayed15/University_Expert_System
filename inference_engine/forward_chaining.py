"""Core forward-chaining algorithm and Working Memory (no UI / DB dependencies)."""


def split_fact(fact):
    key, _, value = fact.partition("=")
    return key.strip(), value.strip()


class WorkingMemory:
    """Set of facts ("key=value") with provenance for the explanation facility."""

    def __init__(self):
        self._facts = {}  # fact -> {"source": "user"|rule id|"engine", "because": [facts]}

    def add(self, fact, source="user", because=None):
        if fact in self._facts:  # prevents duplicate conclusions
            return False
        self._facts[fact] = {"source": source, "because": list(because or [])}
        return True

    def __contains__(self, fact):
        return fact in self._facts

    def facts(self):
        return list(self._facts)

    def values(self, key):
        return [split_fact(f)[1] for f in self._facts if split_fact(f)[0] == key]

    def provenance(self, fact):
        return self._facts.get(fact)

    def match(self, condition):
        """Return the list of facts satisfying a condition ([] if not satisfied)."""
        if "!=" in condition:
            key, _, val = condition.partition("!=")
            key, val = key.strip(), val.strip()
            return [f"{key}={v}" for v in self.values(key) if v != val]
        key, val = split_fact(condition)
        if val == "*":
            return [f"{key}={v}" for v in self.values(key)]
        wanted = {v.strip() for v in val.split("|")}
        return [f"{key}={v}" for v in self.values(key) if v in wanted]


def forward_chain(rules, wm, fired=None, max_cycles=100):
    """Match -> activate -> assert new facts -> repeat until nothing new fires.

    Refraction (each rule fires at most once) and the max_cycles guard prevent
    infinite loops. Returns (fired_traces, cycles_used).
    """
    fired = fired if fired is not None else []
    fired_ids = {t["rule_id"] for t in fired}
    cycle = max((t["cycle"] for t in fired), default=0)
    used = 0
    while used < max_cycles:
        agenda = []  # conflict set: all rules whose conditions currently match
        for rule in rules:
            if rule.id in fired_ids:
                continue
            matched, ok = [], True
            for cond in rule.conditions:
                m = wm.match(cond)
                if not m:
                    ok = False
                    break
                matched.extend(m)
            if ok:
                agenda.append((rule, matched))
        if not agenda:
            break
        used += 1
        cycle += 1
        agenda.sort(key=lambda rm: (-rm[0].salience, rm[0].id))  # conflict resolution
        for rule, matched in agenda:
            new_facts = [c for c in rule.conclusions if wm.add(c, source=rule.id, because=matched)]
            fired_ids.add(rule.id)
            fired.append({"rule_id": rule.id, "name": rule.name, "cycle": cycle,
                          "conditions": list(rule.conditions), "matched_facts": sorted(set(matched)),
                          "conclusions": list(rule.conclusions), "new_facts": new_facts,
                          "explanation": rule.explanation})
    return fired, used
