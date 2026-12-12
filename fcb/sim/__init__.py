"""FamilySim. A two-week, four-adult household simulation."""
PROTOCOL = "fcb-family-sim/0.8.0-draft.1"
VERSION = "0.8.0-dev"
SEEDS = tuple(range(800, 812))
BRANCHES = ("steady", "shock")
MODELS = ("qwen05", "smol17")
MODES = ("script", *(m+"."+k for m in MODELS for k in ("ab", "ba", "hybrid", "words")))
