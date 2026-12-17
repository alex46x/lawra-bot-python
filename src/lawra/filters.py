"""Predicates for Router.message. Use trusted patterns only."""

import re
from collections.abc import Callable

from .message import Message

Predicate = Callable[[Message], bool]


def attachment(kind: str) -> Predicate:
    return lambda m: any(file.kind == kind for file in m.files)


photo = attachment("photo")
video = attachment("video")
audio = attachment("audio")
document = attachment("document")
voice = attachment("voice")


def text(m: Message) -> bool:
    return bool(m.text) and not m.files


def regex(pattern: str) -> Predicate:
    compiled = re.compile(pattern)
    return lambda m: compiled.search(m.text) is not None
