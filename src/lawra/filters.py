"""Predicates for Router.message. Use trusted patterns only."""

import re
from collections.abc import Callable

from .message import Message

Predicate = Callable[[Message], bool]


def all_of(*checks: Predicate) -> Predicate:
    return lambda m: all(check(m) for check in checks)


def any_of(*checks: Predicate) -> Predicate:
    return lambda m: any(check(m) for check in checks)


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
