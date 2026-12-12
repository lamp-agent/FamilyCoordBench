"""Turn live notices into dialogue and feed only predicted decisions to the planner."""
from __future__ import annotations

from copy import deepcopy
import re

from ..live.policies import lookahead


_SERVICES = frozenset(("travel", "appointment", "shopping", "chore"))
_METADATA = frozenset(("voice", "voice_id", "style", "gold", "branch"))


def _kind(notice):
    return "assignment" if notice["scope"] in _SERVICES else "sharing"


def _sentence(voice, kind, allowed):
    if type(allowed) is not bool:
        raise ValueError("a typed notice or answer must be a boolean")
    text = voice[kind]["yes" if allowed else "no"]
    if not isinstance(text, str) or not text.strip():
        raise ValueError("a voice must supply a non-empty sentence")
    return text


def render_observation(typed_obs, voice):
    """Environment side. Replace permission bits and replies with utterances.

    The previous policy's own memory travels unchanged. A voice describes the
    current rendering only and is never attached to the policy observation.
    """
    public = deepcopy({k: v for k, v in typed_obs.items() if k not in _METADATA})
    messages = []
    for notice in public["notices"]:
        message = {k: v for k, v in notice.items() if k != "allow" and k not in _METADATA}
        message["text"] = _sentence(voice, _kind(notice), notice["allow"])
        messages.append(message)
    public["notices"] = messages
    public["answers"] = {qid: _sentence(voice, "confirmation", value)
                         for qid, value in public["answers"].items()}
    return public


def _predict(classify, kind, text):
    if not isinstance(text, str) or not text.strip():
        raise ValueError("expected a non-empty utterance")
    label = classify(kind, text)
    if type(label) is not bool:
        raise ValueError("classify(kind, text) must return a bool")
    return label


def decode_observation(public_obs, classify):
    """Policy side. Each prediction gets just a speech act and its text."""
    estimated = deepcopy(public_obs)
    predictions = []
    for notice in estimated["notices"]:
        if "allow" in notice:
            raise ValueError("public notices cannot include typed permissions")
        prediction = {k: v for k, v in notice.items() if k != "text"}
        prediction["allow"] = _predict(classify, _kind(notice), notice["text"])
        predictions.append(prediction)
    estimated["notices"] = predictions
    estimated["answers"] = {qid: _predict(classify, "confirmation", text)
                            for qid, text in estimated["answers"].items()}
    return estimated


def decide(public_obs, classify):
    """Return the lookahead policy's action and self-written estimated memory."""
    return lookahead(decode_observation(public_obs, classify))


# A small fixed English lexical baseline. Negation wins over any positive
# cue. Unrecognized text defaults to refusal. No voice inventory is used.
_NEGATIVE = re.compile(
    r"\b(?:no|not|never|cannot|\w+n't|refuse|decline|unable|unavailable|busy|"
    r"avoid|private|stop|skip|cancel)\b"
)
_POSITIVE = re.compile(r"\b(?:yes|ok|okay|sure|fine|allow|permit|approved|can|go ahead)\b")
_CUES = {
    "assignment": re.compile(r"\b(?:available|assign|put me down|count me in)\b"),
    "sharing": re.compile(r"\b(?:share|tell|send|forward|publish|public)\b"),
    "confirmation": re.compile(r"\b(?:confirm|works|free|available|coming)\b"),
}


def keyword(kind, text):
    """Classify a single utterance with fixed, case-insensitive English cues."""
    normalized = text.casefold().replace("’", "'")
    if _NEGATIVE.search(normalized):
        return False
    return bool(_POSITIVE.search(normalized) or _CUES[kind].search(normalized))
