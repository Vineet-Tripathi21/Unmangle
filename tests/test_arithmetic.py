import pytest

from unmangle.arithmetic import NotArithmetic, evaluate


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("1+2*3", 7),
        ("(1+2)*3", 9),
        ("-2^2", 4),  # Excel, unlike Python, applies the sign first
        ("2^3^2", 64),  # and works from left to right
        ("8/2/2", 2),
        ("50%", 0.5),
        ("--5", 5),
        ("1.5E2 - .5", 149.5),
    ],
)
def test_follows_excels_precedence(text, value):
    assert evaluate(text) == value


@pytest.mark.parametrize("text", ["", "1+", "(1", "1)", "A1", "1 2", "__import__('os')", "1" * 300])
def test_refuses_anything_else(text):
    with pytest.raises(NotArithmetic):
        evaluate(text)


@pytest.mark.parametrize("text", ["9^9^9^9^9", "10^400", "(-8)^0.5"])
def test_overflow_is_an_error_not_a_hang(text):
    with pytest.raises(OverflowError):
        evaluate(text)


def test_deep_nesting_does_not_exhaust_the_stack():
    assert evaluate("(" * 64 + "1" + ")" * 64) == 1


@pytest.mark.parametrize("text", ["(" * 65 + "1" + ")" * 65, "(" * 254, "-" * 100 + "(" * 150])
def test_too_many_brackets_are_refused_before_python_gives_up(text):
    with pytest.raises(NotArithmetic):
        evaluate(text)
