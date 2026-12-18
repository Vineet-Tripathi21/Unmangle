# Unmangle

**Undo the damage Excel did to your CSV, and keep your edits.**

Code Olympics Winter 2026 · Lane: **Precision** · Python 3.11+, no runtime dependencies

You open a CSV in Excel, change two cells and save. Excel also changed the cells you never touched:

| In your file | After Excel |
|---|---|
| `00123` (student ID) | `123` |
| `4111111111111111` (card number) | `4.11111E+15` |
| `MARCH1` (a human gene) | `Mar-01` |
| `नमस्ते` | `??????` |

The lost digits are not in the saved file any more, so nothing can repair it from that file alone. But
they are still in your original, or in your git history. Unmangle compares the two files and works out,
cell by cell, **what Excel did** and **what you did**. It undoes the first and keeps the second.

## Try it

```
git clone https://github.com/Vineet-Tripathi21/Unmangle
cd Unmangle
python -m pip install .
unmangle examples/students.csv examples/students_after_excel.csv --html report.html
```

A real Excel saved that second file after somebody sorted it, edited two cells, deleted a row and added
one. Unmangle reports:

```
Restored 254 damaged cells, kept 2 edits, 2 items for you to check, 1 cell lost by Excel.
```

The repaired file is `examples/students_after_excel.fixed.csv`. Open `report.html` for the full list.

With [uv](https://docs.astral.sh/uv/) there is nothing to install: `uv run unmangle ...`

## Run the tests

```
uv run pytest
```

or, without uv:

```
python -m pip install -e ".[test]"
python -m pytest
```

## Use it

```
unmangle original.csv edited.csv          # writes edited.fixed.csv
unmangle data.csv --from-git              # the original is the committed data.csv
unmangle check data.csv                   # only look: exit 1 if Excel damaged it
```

| Option | What it does |
|---|---|
| `-o FILE`, `--force` | output name; allow replacing an existing file |
| `--html FILE` | a report you can open offline and forward |
| `--report json` | the same result for other programs |
| `--review` | asks about each uncertain cell |
| `--dry-run` | report only |
| `--key COLUMN` | the column that identifies a row, if Unmangle picks badly |
| `--dates dmy\|mdy\|ymd` | date order of the Excel that saved the file (normally worked out from the file) |

Exit codes: `0` done · `1` done, but something needs your decision · `2` bad input, nothing written.

As a [pre-commit](https://pre-commit.com) hook, it stops damaged CSV files before they are committed:

```yaml
- repo: https://github.com/Vineet-Tripathi21/Unmangle
  rev: v0.1.1
  hooks: [{ id: unmangle-check }]
```

## What it promises

1. A cell is restored only if **Excel's own conversion of the original value explains the saved value**.
2. Every cell of the result is either the saved value or the original value. Nothing is invented.
3. Whatever is uncertain is left as it was and listed, with exit code 1.
4. The inputs are never modified. The output appears complete or not at all.
5. A file that was only damaged, not edited, comes back **byte for byte**.

## Edge cases, and the test behind each claim

`tests/test_readme.py` fails if a test named here does not exist.

| Claim | Test |
|---|---|
| Every change real Excel made to 289 tricky values is explained, for both CSV formats and a second save (five exceptions, below) | `test_every_real_change_is_explained` |
| No value is blamed for the damage of another: about 100,000 pairs | `test_no_value_is_blamed_for_the_damage_of_another` |
| Zeros, long numbers, dates, formulas, times, money, percentages, encodings: one line each | `test_excel_damage_is_recognised` |
| Near misses, such as `00123` → `124`, are edits | `test_human_edits_are_not_blamed_on_excel` |
| Sorted, edited, deleted and added rows in a file saved by real Excel | `test_sorting_editing_deleting_and_adding_in_real_excel` |
| A date column that somebody "fixed" into `36951` comes back | `test_a_column_reformatted_in_excel_comes_back_byte_for_byte` |
| Nothing is invented, for random tables | `test_nothing_is_ever_invented` |
| Damage is undone and edits survive, in any row order | `test_damage_is_undone_and_edits_survive_in_any_row_order` |
| **Empty:** empty files are refused, a lone header is fine | `test_empty_file_is_refused`, `test_header_only` |
| **Empty:** blank lines, and cells you cleared | `test_blank_lines_and_empty_cells`, `test_cell_cleared_by_a_person_stays_empty` |
| **Malformed:** `.xlsx` named `.csv`, binary, broken UTF-8, unclosed quotes: a clear message, no output | `test_broken_file_is_refused` |
| **Malformed:** any random bytes | `test_random_bytes_are_refused_politely_or_handled` |
| **Malformed:** two unrelated files | `test_two_unrelated_files` |
| **Malformed:** rows of different lengths, mixed line endings | `test_rows_of_different_lengths`, `test_mixed_line_endings` |
| **Huge:** 100,000 rows, 10,000 columns, 10 MB cells | `test_100_000_rows_sorted_and_damaged`, `test_10_000_columns`, `test_10_megabyte_cells` |
| **Ambiguous:** IDs that Excel made identical are not guessed | `test_ids_that_excel_made_identical_are_not_guessed_after_sorting`, `test_position_is_not_trusted_when_nothing_confirms_it` |
| **Ambiguous:** `1-2` is 1 February or 2 January; the file decides, or you do | `test_region_is_inferred_from_the_dates_themselves`, `test_day_month_and_month_day_in_one_file` |
| **Ambiguous:** damage that looks like an Excel in another language is a question | `test_damage_by_an_excel_in_another_language_is_questioned` |
| **Ambiguous:** files given in the wrong order | `test_swapped_arguments_are_noticed` |
| **Ambiguous:** no column names, or a title above them | `test_sorted_file_without_column_names`, `test_title_row_inserted_above_the_header` |
| **Ambiguous:** repeated column names, identical rows | `test_repeated_column_name_with_one_deleted_is_reported`, `test_identical_rows` |
| Encoding, delimiter, quotes and line endings of the original are kept | `test_format_of_the_original_is_kept`, `test_quoting_and_last_line_are_kept` |
| Inputs are never overwritten, not even through a link | `test_never_overwrites_an_input_even_with_force`, `test_never_overwrites_an_input_through_a_link` |
| A failed write leaves the old file alone | `test_failed_write_leaves_the_old_file_and_no_rubbish` |
| Cells cannot run script in the report or control your terminal | `test_hostile_text_is_shown_never_interpreted`, `test_escape_sequences_in_cells_do_not_reach_the_terminal` |
| The pre-commit hook runs a command that exists | `test_the_pre_commit_hook_runs_a_command_that_exists` |
| Formulas are parsed, never executed | `test_refuses_anything_else`, `test_overflow_is_an_error_not_a_hang` |

### Not handled

- **It needs the original.** Digits that Excel dropped from a row you *added* are gone. Unmangle flags
  them (`test_added_rows_are_kept_and_their_damage_is_flagged`).
- **An edit identical to Excel's damage.** If you really meant to change `00123` into `123`, it is
  restored. Every restored cell is in the report, so you can see it.
- **Function results.** `=SUM(A1:A9)` → `45` cannot be verified without Excel, so it becomes a question
  (`test_formula_result_that_cannot_be_verified`).
- **Five oddities found in testing:** `12:60`, `1:2:60`, `2024-02-01 24:00`, `0 1/2` and `1E-308`. Their
  saved values are kept and listed as edits (`test_unexplained_changes_are_kept_not_guessed`).
- **Other regions.** The real files come from Excel 2021 with Indian settings. US dates follow
  published examples (`test_us_dates`). Decimal commas (`1,50`) and month
  names in other languages (`01. Mai`) are recognised, but only as a question, because there was no
  such Excel to verify them on.
- **Other programs.** Google Sheets, LibreOffice and `.xlsx` files are out of scope.

## How it works

```
csvfile.py    read both files, remembering exactly how the original was written
align.py      pair columns and rows, although Excel may have damaged the IDs
excel.py      could Excel have turned this original into this saved value?
              (numeric.py, dates.py, encoding.py and arithmetic.py know the details)
repair.py     one decision per changed cell
report.py, html_report.py, cli.py, gitsource.py
```

The main decisions:

- **Explain, do not predict.** Excel's exact output depends on its version, region and cell format.
  `4111111111111111` can come back as `4.11111E+15`, as `4.11E+15` after a second save, or as
  `4111111111111110`. Unmangle works out the value Excel read and asks whether the saved text shows it.
- **If Excel would have left it alone, you changed it.** `5` → `5.00` is an edit. `2.50` → `2.5` is not.
- **Real Excel is the judge.** `tools/make_fixtures.ps1` drives a real Excel, and the files it saved are
  committed. Nobody needs Excel to run the tests, and no expected value comes from Unmangle's output.
- **One Excel, one region.** All dates in a file must be explained by the same day/month order.
  If they are not, they become questions.
- **Rows are paired by what survives damage.** `00123` and `123` share a key, and so do `MARCH1` and
  `Mar-01`. The key only finds the row; it never justifies a repair.
- **The tests were tested.** Planting 120 small bugs showed gaps in an early version of the suite, and
  the ones that mattered were closed. A cross-check of every value against every other found a wrong rule as well.
- **The result is read back before it is written**, and must equal the intended cells.

## Why it exists

About one in five genomics papers with Excel gene lists contained names that Excel had turned into
dates ([Ziemann et al., 2016](https://genomebiology.biomedcentral.com/articles/10.1186/s13059-016-1044-7)).
In 2020 the naming committee [renamed the genes](https://blog.genenames.org/newsletters/2020/08/28/Summer_newsletter/).
Most people cannot rename their phone numbers.

Other tools stop the damage beforehand ([Escape Excel](https://github.com/pstew/escape_excel)) or detect
it afterwards ([UnCorrupt](https://pypi.org/project/uncorrupt/), which also repairs gene names without
the original). Unmangle is for the moment after that: you still have the original, and you do not want to
redo your edits.

## How AI tools were used

I built this with Claude Code (Claude Opus 5.5). It helped with the research and wrote most of the code,
tests and documentation under my direction. I chose the problem and the lane, and set the rules above.
The Excel behaviour was not taken from the AI's memory: it was measured on my own copy of Excel, and those
files are the fixtures the tests run against.

## Licence

MIT
