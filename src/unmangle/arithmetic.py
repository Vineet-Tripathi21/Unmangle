"""Evaluates the plain arithmetic Excel runs when a CSV cell starts with =, + or -.

This is a tiny recursive-descent parser, never eval(): the text comes from an untrusted file.
"""

import re

MAX_LENGTH = 255
MAX_NESTING = 64  # each bracket costs five Python calls, and Python allows about a thousand
_TOKEN = re.compile(r"\s*(?:([0-9]+\.?[0-9]*(?:[eE][+-]?[0-9]+)?|\.[0-9]+)|([-+*/^()%]))")


class NotArithmetic(ValueError):
    """The text uses names, functions or syntax this module does not evaluate."""


def evaluate(text: str) -> float:
    """Return the value; raises NotArithmetic, ZeroDivisionError or OverflowError."""
    return _Parser(_tokenise(text)).parse()


def _tokenise(text: str) -> list[str]:
    if len(text) > MAX_LENGTH:
        raise NotArithmetic("too long")
    tokens, position, text = [], 0, text.rstrip()
    while position < len(text):
        match = _TOKEN.match(text, position)
        if not match:
            raise NotArithmetic(text[position:])
        tokens.append(match[1] or match[2])
        position = match.end()
    if tokens.count("(") > MAX_NESTING:
        raise NotArithmetic("too many brackets")
    return tokens


class _Parser:
    def __init__(self, tokens: list[str]):
        self.tokens = tokens[::-1]  # reversed, so the next token is popped from the end

    def parse(self) -> float:
        value = self.sum()
        if self.tokens:
            raise NotArithmetic(self.tokens[-1])
        return value

    def take(self, *wanted: str) -> str | None:
        return self.tokens.pop() if self.tokens and self.tokens[-1] in wanted else None

    def sum(self) -> float:
        value = self.product()
        while operator := self.take("+", "-"):
            value = value + self.product() if operator == "+" else value - self.product()
        return value

    def product(self) -> float:
        value = self.power()
        while operator := self.take("*", "/"):
            value = value * self.power() if operator == "*" else value / self.power()
        return value

    def power(self) -> float:
        # Excel's ^ is left-associative and binds looser than a sign: -2^2 is 4.
        value = self.signed()
        while self.take("^"):
            value = value ** self.signed()
            if isinstance(value, complex):
                raise OverflowError("no real result")
        return value

    def signed(self) -> float:
        sign = 1
        while operator := self.take("+", "-"):
            sign = -sign if operator == "-" else sign
        value = self.atom()
        while self.take("%"):
            value /= 100
        return sign * value

    def atom(self) -> float:
        if self.take("("):
            value = self.sum()
            if not self.take(")"):
                raise NotArithmetic("missing )")
            return value
        if not self.tokens or self.tokens[-1][0] not in "0123456789.":
            raise NotArithmetic("expected a number")
        return float(self.tokens.pop())
