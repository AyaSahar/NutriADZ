import os

# Tests must be deterministic, offline and quick: no Claude calls, short solver budgets.
os.environ.setdefault("NUTRI_LLM_ENABLED", "0")
os.environ.setdefault("NUTRI_IMPROVE_DEADLINE_S", "3")
