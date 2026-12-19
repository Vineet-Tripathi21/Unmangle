"""Writes 2 x 6,000 random values for make_fixtures.ps1: nobody chose them, so nobody could avoid the
awkward ones. Each seed was picked after the rules were finished."""

import csv
import random
from pathlib import Path

SEED = 777
COUNT = 6000
OUT = Path(__file__).parent.parent / "tests/fixtures/real_excel"
MONTHS = [
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
    "January",
    "March",
    "SEPT",
    "june",
    "DEC",
]

random.seed(SEED)
below, pick = random.randrange, random.choice

KINDS = [
    lambda: "0" * below(1, 5) + str(below(10 ** below(1, 9))),
    lambda: str(below(10 ** below(1, 20))),
    lambda: f"{random.uniform(-1e4, 1e4):.{below(0, 14)}f}",
    lambda: f"{random.random() / 10 ** below(0, 7):.{below(1, 18)}f}",
    lambda: f"{below(1, 99)}{pick('eE')}{pick(['', '+', '-'])}{below(0, 30)}",
    lambda: f"{below(1, 99)}.{below(0, 99)}E{below(0, 20)}",
    lambda: f"{pick(MONTHS)}{pick(['', '-', ' ', '/'])}{below(0, 40)}",
    lambda: f"{below(0, 40)}{pick(['', '-', ' ', '/'])}{pick(MONTHS)}",
    lambda: f"{below(0, 40)}{pick('-/')}{below(0, 40)}",
    lambda: f"{below(1, 32)}{pick('-/')}{below(1, 13)}{pick('-/')}{below(1890, 2060)}",
    lambda: f"{below(1890, 2060)}-{below(1, 13):02}-{below(1, 31):02}",
    lambda: f"{below(1, 32)}/{below(1, 13)}/{below(0, 100):02}",
    lambda: (
        f"{below(1950, 2040)}-{below(1, 13):02}-{below(1, 29):02} {below(0, 24):02}:{below(0, 60):02}:{below(0, 60):02}"
    ),
    lambda: f"{below(0, 30)}:{below(0, 60):02}",
    lambda: f"{below(0, 30)}:{below(0, 60)}:{below(0, 60)}",
    lambda: f"{below(0, 13)}:{below(0, 60):02} {pick(['am', 'PM'])}",
    lambda: f"+{below(10 ** below(8, 14))}",
    lambda: f"{below(1000)}-{below(1000)}-{below(10000)}",
    lambda: f"+{below(99)}-{below(1000)}-{below(10**7)}",
    lambda: f"={below(99)}{pick('+-*/')}{below(99)}",
    lambda: f"{random.uniform(0, 200):.{below(0, 5)}f}%",
    lambda: f"{pick('₹$€£')}{random.uniform(0, 90000):.{below(0, 4)}f}",
    lambda: f"{below(10**7):,}",
    lambda: f"{random.uniform(0, 10**6):,.{below(0, 4)}f}",
    lambda: pick(["true", "False", "TRUE", "yes"]),
    lambda: "".join(pick("abcéñłनमß漢😀 ") for _ in range(below(1, 9))).strip() or "x",
    lambda: "".join(pick("0123456789ABCDEF") for _ in range(below(2, 10))),
    lambda: f"{pick('ABCXYZ')}{below(10000)}",
    lambda: f"{below(300)}.{below(300)}.{below(300)}",
    lambda: f"({below(5000)})",
    lambda: f"{below(2010, 2030)}-{below(1, 14):02}",
    lambda: f"{below(1, 14)}/{below(1990, 2040)}",
]


def gap() -> str:
    return pick(["", " ", "  "])


# Aimed at what the first batch left out: odd blanks, overflowing times, signs in strange places.
HARD_SEED = 31337
HARD_KINDS = [
    lambda: f"{below(15)}{gap()}{pick(['am', 'PM', 'a', 'P', 'Am'])}",
    lambda: f"{below(26)}:{below(70)}{gap()}{pick(['am', 'PM', 'a', 'p', ''])}",
    lambda: f"{below(30)}:{below(130)}",
    lambda: f"{below(25)}:{below(70)}:{below(70)}",
    lambda: f"{below(70)}:{below(62)}.{below(100)}",
    lambda: f"{below(200)}:",
    lambda: f"{below(1, 33)}{gap()}{pick('-/')}{gap()}{below(1, 14)}",
    lambda: f"{below(1, 33)}{gap()}/{gap()}{below(1, 14)}{gap()}/{gap()}{below(1895, 2030)}",
    lambda: f"{below(1, 33)}{gap()}{pick('-/ ')}{gap()}{pick(MONTHS)}{gap()}{below(1895, 2030)}",
    lambda: f"{below(1, 33)}{gap()}{pick(MONTHS)}{pick(['', '-', ' '])}{below(100)}",
    lambda: f"{pick(MONTHS)}{gap()}{pick('-/ ')}{gap()}{below(40)}",
    lambda: f"{below(1, 14)}{pick('-/')}{below(1890, 1935)}",
    lambda: f"{pick(MONTHS)} {below(1890, 2060)}",
    lambda: f"{pick(['', '-', '+'])}{pick(['%', ''])}{below(2000)}{pick(['', '.5', '.555'])}%",
    lambda: f"({pick(['%', ''])}{below(3000):,}{pick(['', '%'])})",
    lambda: f"{below(1, 10**7):,}{pick(['%', '', '€', ' €'])}",
    lambda: f"{below(99)},{below(9999):0{below(1, 7)}}",
    lambda: f"{pick(['', '-'])}{below(4)} {below(12)}/{below(1, 12)}",
    lambda: f"{below(40)} {below(1, 40)}/{below(2, 60)}",
    lambda: f"{pick('€$£₹')}{gap()}{pick(['', '-'])}{below(9999)}{pick(['', '.5'])}",
    lambda: f"{pick(['', '-'])}{below(9999)}{pick(['', '.5'])}{gap()}{pick('€$£₹')}",
    lambda: f"{pick('+-=')}{below(50)}{pick('+-*/^%')}{below(9)}",
    lambda: f"{pick(['0', '00', ''])}{below(1, 30)}:{below(60):02}",
    lambda: f"{'0' * below(3)}{below(1, 999)},{below(1000):03}",
    lambda: f"{below(99)}{pick('eEd')}{below(15)}",
    lambda: f" {below(40)}-{below(40)} ",
]


def write(name: str, kinds: list) -> None:
    values = [kinds[number % len(kinds)]() for number in range(COUNT)]
    with (OUT / name).open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["case", "value"])
        writer.writerows([f"c{number}x", value] for number, value in enumerate(values))


if __name__ == "__main__":
    write("random.csv", KINDS)
    random.seed(HARD_SEED)
    write("random_hard.csv", HARD_KINDS)
