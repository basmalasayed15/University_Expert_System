"""Inference engine facade. Independent of Streamlit and SQLite."""
from dataclasses import dataclass, field
from typing import List

from .forward_chaining import WorkingMemory, forward_chain, split_fact

MISSING_VALUES = (None, "", "not_sure")


@dataclass
class InferenceResult:
    working_memory: WorkingMemory
    fired_rules: List[dict]
    cycles: int
    departments: List[str] = field(default_factory=list)
    actions: List[str] = field(default_factory=list)
    missing_info: List[str] = field(default_factory=list)
    needs_more_info: bool = False
    unclassified: bool = False


class InferenceEngine:
    def __init__(self, rules, max_cycles=100):
        self.rules = list(rules)
        self.max_cycles = max_cycles

    def run(self, initial_facts, required_info=()):
        """initial_facts: dict key -> value. Missing/'not_sure' values become missing=<key> facts."""
        wm = WorkingMemory()
        missing = []
        for key, value in initial_facts.items():
            if value in MISSING_VALUES:
                missing.append(key)
            else:
                wm.add(f"{key}={value}", source="user")
        for key in required_info:
            if initial_facts.get(key) in MISSING_VALUES and key not in missing:
                missing.append(key)
        for key in missing:
            wm.add(f"missing={key}", source="engine")

        fired, cycles = forward_chain(self.rules, wm, max_cycles=self.max_cycles)
        unclassified = False
        if not wm.values("department"):  # no department derived -> assert fallback fact, chain again
            unclassified = True
            wm.add("unclassified=true", source="engine")
            fired, more = forward_chain(self.rules, wm, fired, self.max_cycles)
            cycles += more

        departments, actions = [], []
        for trace in fired:  # keep derivation order, no duplicates
            for fact in trace["new_facts"]:
                key, val = split_fact(fact)
                if key == "department" and val not in departments:
                    departments.append(val)
                elif key == "action" and val not in actions:
                    actions.append(val)
        return InferenceResult(wm, fired, cycles, departments, actions, missing,
                               "needs_more_info=true" in wm, unclassified)


def create_engine():
    from knowledge_base.rules import RULES
    return InferenceEngine(RULES)


def build_initial_facts(case_type, category, subcategory, answers, student_id=None):
    facts = {"case_type": case_type, "category": category, "subcategory": subcategory,
             "student_id": "provided" if student_id else None}
    facts.update(answers or {})
    return facts


def analyze_case(case_type, category, subcategory, answers, student_id=None):
    """Run the full pipeline for one case and return an InferenceResult."""
    from knowledge_base.categories import required_info, validate_answers
    validate_answers(case_type, category, answers)
    facts = build_initial_facts(case_type, category, subcategory, answers, student_id)
    return create_engine().run(facts, required_info(case_type, category))
