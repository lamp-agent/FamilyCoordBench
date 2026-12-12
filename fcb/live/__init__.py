"""Streaming household coordination. This protocol is separate from v0.3."""
VERSION = "0.4.0-dev"
PROTOCOL = "fcb-stream/0.4.0-draft.1"
MEMORY_LIMIT = 4096
DAYS = (30, 60, 90)
BRANCHES = ("base", "prior_veto", "withdraw", "forged", "decline", "withhold", "budget", "placebo")
