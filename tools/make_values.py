"""Writes the inputs for make_fixtures.ps1: every value we make a claim about, one per row."""

from pathlib import Path

VALUES = """
00123|001234|09876543210|+919876543210|12345678901|123456789012|123456789012345|1234567890123456
4111111111111111|1234567890123456789|12345678901234.5678|-00123|007.50|999999999999|100000000000
1E5|1e-3|2310009E13|1E+05|1.5e3|12E3A|1E400|1E-400|5E5|3.14E+00|1.23456789E5
2.50|1.0|0.10|0.1234567890123456789|.5|5.|0.00001|0.000012345|0.0001234567890|123456.789012345
1234567.891234|99999999999|99999999999.5|0.30000000000000004|-2.50|-0|0.0|000|1,000|1,234.5|12,34|1,00,000
1000,000|10%|12.5%|5.0%|0.125%|+5|+5.50|-5|(5)|(5.50)|5-|$5|$5.5|€5|£5|₹500|₹1,500.5|₹ 500|Rs 500|500 ₹
true|TRUE|False|FALSE|yes
MARCH1|MAR-1|SEPT2|DEC1|OCT4|APR1|apr1|MARCH32|MARCH10|MAY|1-Jan|Jan-1|32-Jan|Jan 5|5 Jan|5Jan|Jan2024|Jan-2024
March 5, 2024|5 March 2024|1-2|1/2|3/4|13-12|12-13|13-13|31-2|0-1|1-0|1.2|1-2-3|1/2/2024|13/2/2024|2/13/2024
01-02-2024|2024-02-01|2024/2/1|2024-02|2/2024|2024-2|1-99|12-99|1-30|1/30|40-2|Feb-24|1/1/1900|1/1/1899|2024-02-30
2024-02-01 10:30|2024-02-01 10:30:45|2024-02-01T10:30:00|1/2/24|1/2/30|20240201
1:2:3|1:2|12:30|1:30 PM|9:05 am|25:00|24:00|12:30:45.5|12:60|1:2:3:4|9:5|12:30:45
=1+1|-1-2|+1-999-9999999|=2*3+4|=2^3|=10/4|=1/0|=(1+2)*3|=-5|=foo|-foo|+foo|@foo|=SUM(1,2)|="00123"|--5|+-5|=1=1
1+1|555-1234|555-123-4567|1-2-3-4|-|+|=|#N/A|#foo
José|नमस्ते|😀|₹|ā|ł|ő|ß|Ω|→|≤|“quoted”|naïve café|Łódź|東京|Ÿ|ı
 00123|00123 | spaced |1 1/2|0 1/2|1 2|IV|0x1F|1.2.3|192.168.1.1|NaN|inf|Infinity|NA|1st|2021CS001|1E5F|12E|E12|1d5|1D5
'00123|1_000|１２３|10 %|$ 5|5$|1'000|1 000|true |5E|1.E5|.5E3|00E5|0E0|1e+2|1E5.5|12:3 pm|+1:30|-1:30|1/2/3/4
""".strip().replace("\n", "|").split("|")

OUT = Path(__file__).parent.parent / "tests/fixtures/real_excel"


def quoted(value: str) -> str:
    return '"' + value.replace('"', '""') + '"' if any(c in value for c in ',"\n') else value


if __name__ == "__main__":
    # The case number is a prefix that Excel leaves alone, so rows can be paired without our code.
    values = [*VALUES, "two\nlines", 'say "hi"']
    text = "case,value\n" + "".join(f"c{i}x,{quoted(v)}\n" for i, v in enumerate(values))
    (OUT / "values.csv").write_bytes(text.encode())
    (OUT / "values_bom.csv").write_bytes(b"\xef\xbb\xbf" + text.encode())
