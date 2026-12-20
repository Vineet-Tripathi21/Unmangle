# Unmangle

**Undo the damage Excel did to your CSV, and keep your edits.**

Excel changes a CSV when you open and save it: `00123` becomes `123`, `MARCH1` becomes `Mar-01`, long IDs
lose their digits. Give Unmangle the file you had and the file Excel saved. It puts back what Excel
changed, keeps what you changed, and asks when it cannot tell.

- **[Try it in your browser](https://vineet-tripathi21.github.io/Unmangle/)**: nothing to install, and your
  files stay on your computer
- **[Watch the video](https://drive.google.com/file/d/1LjS03J93_qw8y4OfmWD0jLJWx311jVmW/view)** (2:07)
- **[Run it yourself](#try-it-on-the-command-line)**, or [run the tests](#run-the-tests): one command each

Code Olympics Winter 2026 · Lane: **Precision** · Python 3.11+, no runtime dependencies

## The problem, in one file

Somebody opened a small lab file in Excel, sorted it by patient, edited **three** cells and saved. Excel
changed **39** more:

![The file after Excel: every sample ID reads 5.0012E+11, genes became dates, zeros are gone](docs/after-excel.png)

You still have the original, so this should be easy. Here is what the obvious repairs do to it:

| Repair | Cells silently wrong | What is wrong |
|---|---|---|
| Leave it | **39** | Excel's damage stays |
| Go back to the original | **3** | every edit is lost |
| Paste the original columns back | **40** | the rows were sorted, so values land on the wrong patient |
| **Unmangle** | **0** | 36 cells restored, no edit overwritten, and 4 cells it asks you about |

Three of those four cells are still damaged. Nobody could repair them from these two files, so Unmangle
says so instead of guessing.

![The file after Unmangle: 36 cells restored, one edit kept, four questions](docs/after-unmangle.png)

These numbers are computed by [web/trap.py](web/trap.py) from a file that a real Excel saved, and checked by
`test_the_obvious_fixes_fail_and_unmangle_does_not`.

## Why it is harder than it looks

1. **Excel or you?** `1234567890.55` → `1234567891` is Excel. `-5` → `-5.00` is a person. Get it wrong one
   way and the damage stays. Get it wrong the other way and somebody's work is gone.
2. **Which row is this?** People sort before they save, and Excel has damaged the IDs you would match on.
   All eight samples above have the ID `5.0012E+11`.
3. **When is there no answer?** The two blank controls cannot be told apart any more. A tool that guesses
   is right half the time and never tells you which half.
4. **What does Excel do, exactly?** It is not fully documented, so it was measured: 775 chosen
   and 12,000 random values, opened and saved by a real Excel 2021. `+1-999-9999999` really does become `-10000997`.

The common advice is to import the original again, which loses the edits. Other tools
[prevent](https://github.com/pstew/escape_excel) the damage beforehand or
[detect](https://pypi.org/project/uncorrupt/) it afterwards. I found none that brings the values back and
keeps the edits.

## For judges: where to look

| Criterion | What there is | Where to check it |
|---|---|---|
| **Functionality** | Repairs files on the web page, on the command line and in git. Bad input gets a message and exit code 2, and nothing is written | The [page](https://vineet-tripathi21.github.io/Unmangle/), or the commands below |
| **Precision** | Tests against files that a real Excel saved, and one test file for each kind of input you may try: empty, malformed, huge, ambiguous | `uv run pytest`, `tests/test_judge_*.py`, and the [claims with their tests](#edge-cases-and-the-test-behind-each-claim) |
| **Code quality** | Small modules with one job each, strict types, no runtime dependencies, checked on Windows and Linux with Python 3.11 to 3.14 | [How it works](#how-it-works), then `src/unmangle/repair.py` |
| **Innovation** | Works out who made each change, Excel or you, instead of preventing or only detecting the damage | [Why it is harder than it looks](#why-it-is-harder-than-it-looks) |

It is not perfect: [what it does not handle](#not-handled) is listed too. To try your own input you need two
files, an original and a changed copy. Without Excel at hand, start from the pair in `examples/trap`.

## Try it on the command line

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

The repaired file is `examples/students_after_excel.fixed.csv`. Open `report.html` for the full list. The
exit code is `1`, because three cells need a person. To run it again, add `--force`: Unmangle does not
replace files unasked.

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
| `--review` | asks about each uncertain cell; one answer can settle a whole column |
| `--dry-run` | report only |
| `--key COLUMN` | the column that identifies a row, if Unmangle picks badly |
| `--dates dmy\|mdy\|ymd` | date order of the Excel that saved the file (normally worked out from the file) |

Exit codes: `0` done · `1` done, but something needs your decision · `2` bad input, nothing written.

As a [pre-commit](https://pre-commit.com) hook, it stops damaged CSV files before they are committed:

```yaml
- repo: https://github.com/Vineet-Tripathi21/Unmangle
  rev: v0.1.3
  hooks: [{ id: unmangle-check }]
```

## What it promises

1. A cell is restored only if **Excel's own conversion of the original value explains the saved value**.
2. Every cell of the result is either the saved value or the original value. Nothing is invented.
3. Whatever is uncertain is left as it was and listed, with exit code 1.
4. The inputs are never modified. The output appears complete or not at all.
5. A file that was only damaged, not edited, comes back **byte for byte**.

## Edge cases, and the test behind each claim

The ones that matter most. `tests/test_readme.py` fails if a test named here does not exist.

| Claim | Test |
|---|---|
| The obvious repairs fail on the file above, and Unmangle does not | `test_the_obvious_fixes_fail_and_unmangle_does_not` |
| Every change real Excel made to 775 tricky values is explained, for both CSV formats and a second save (seven exceptions, below) | `test_every_real_change_is_explained` |
| 12,000 random values saved by real Excel, of which it changed more than 7,800, come back byte for byte | `test_12000_random_values_come_back_byte_for_byte` |
| 40 random sheets that real Excel edited, sorted and saved: every cell is right or reported | `test_random_sheets_sorted_and_edited_in_real_excel` |
| Near misses, such as `00123` → `124`, are edits | `test_human_edits_are_not_blamed_on_excel` |
| Nothing is invented, for random tables | `test_nothing_is_ever_invented` |
| **Empty:** empty files are refused, a lone header is fine | `test_empty_file_is_refused`, `test_header_only` |
| **Malformed:** `.xlsx` named `.csv`, binary, broken UTF-8, unclosed quotes: a clear message, no output | `test_broken_file_is_refused` |
| **Huge:** 100,000 rows, 10,000 columns, 10 MB cells | `test_100_000_rows_sorted_and_damaged`, `test_10_000_columns`, `test_10_megabyte_cells` |
| **Ambiguous:** IDs that Excel made identical are not guessed | `test_ids_that_excel_made_identical_are_not_guessed_after_sorting`, `test_position_is_not_trusted_when_nothing_confirms_it` |
| **Ambiguous:** `1-2` is 1 February or 2 January; the file decides, or you do | `test_region_is_inferred_from_the_dates_themselves`, `test_day_month_and_month_day_in_one_file` |

<details>
<summary><b>26 more claims and their tests</b></summary>

| Claim | Test |
|---|---|
| No value is blamed for the damage of another: over 500,000 pairs | `test_no_value_is_blamed_for_the_damage_of_another` |
| Zeros, long numbers, dates, formulas, times, money, percentages, encodings: one line each | `test_excel_damage_is_recognised` |
| Sorted, edited, deleted and added rows in a file saved by real Excel | `test_sorting_editing_deleting_and_adding_in_real_excel` |
| A date column that somebody "fixed" into `36951` comes back | `test_a_column_reformatted_in_excel_comes_back_byte_for_byte` |
| Damage is undone and edits survive, in any row order | `test_damage_is_undone_and_edits_survive_in_any_row_order` |
| **Empty:** blank lines, and cells you cleared | `test_blank_lines_and_empty_cells`, `test_cell_cleared_by_a_person_stays_empty` |
| **Malformed:** a cell with hundreds of brackets is a question, not a crash | `test_a_cell_full_of_brackets_is_a_question_not_a_crash` |
| **Malformed:** any random bytes | `test_random_bytes_are_refused_politely_or_handled` |
| **Malformed:** two unrelated files | `test_two_unrelated_files` |
| **Malformed:** rows of different lengths, mixed line endings | `test_rows_of_different_lengths`, `test_mixed_line_endings` |
| **Huge:** numbers of up to 400 digits, in every form | `test_numbers_of_any_length_do_not_crash` |
| **Ambiguous:** damage that looks like an Excel in another language is a question | `test_damage_by_an_excel_in_another_language_is_questioned` |
| **Ambiguous:** a date you typed, which Excel then rewrote in its own style, is a question | `test_a_newly_typed_date_that_excel_rewrote_is_questioned` |
| **Ambiguous:** nearly a whole column changed for no reason Unmangle knows | `test_a_whole_column_changed_for_no_known_reason_is_reported` |
| **Ambiguous:** a new long number may be hidden behind `1.23457E+11`; the report says so | `test_long_numbers_come_with_a_word_about_hidden_edits` |
| **Ambiguous:** files given in the wrong order | `test_swapped_arguments_are_noticed` |
| **Ambiguous:** no column names, or a title above them | `test_sorted_file_without_column_names`, `test_title_row_inserted_above_the_header` |
| **Ambiguous:** repeated column names, identical rows | `test_repeated_column_name_with_one_deleted_is_reported`, `test_identical_rows` |
| Encoding, delimiter, quotes and line endings of the original are kept | `test_format_of_the_original_is_kept`, `test_quoting_and_last_line_are_kept` |
| Inputs are never overwritten, not even through a link | `test_never_overwrites_an_input_even_with_force`, `test_never_overwrites_an_input_through_a_link` |
| A failed write leaves the old file alone | `test_failed_write_leaves_the_old_file_and_no_rubbish` |
| Cells cannot run script in the report or control your terminal | `test_hostile_text_is_shown_never_interpreted`, `test_escape_sequences_in_cells_do_not_reach_the_terminal` |
| The pre-commit hook runs a command that exists | `test_the_pre_commit_hook_runs_a_command_that_exists` |
| The web page runs this same code, and shows cells as text only | `test_the_page_gets_the_repaired_file_and_the_report`, `test_untrusted_cells_cannot_become_markup` |
| `--review` can settle a column with one answer | `test_one_review_answer_can_settle_a_whole_column` |
| Formulas are parsed, never executed | `test_refuses_anything_else`, `test_overflow_is_an_error_not_a_hang` |

</details>

### Not handled

- **It needs the original.** Digits that Excel dropped from a row you *added* are gone. Unmangle flags
  them (`test_added_rows_are_kept_and_their_damage_is_flagged`).
- **An edit that Excel's damage hides.** If you change `123456789012` into `123456999999`, Excel saves
  `1.23457E+11` for both, so the old number comes back. The same goes for `00123` changed into `123`.
  Nothing in the files can tell. The report lists every restored cell, and reminds you when long numbers
  are among them (`test_long_numbers_come_with_a_word_about_hidden_edits`).
- **The number of decimals you typed.** If you change `2.50` to `3.50`, Excel saves `3.5`. The value is
  yours and correct, so it is kept as it is.
- **Function results.** `=SUM(A1:A9)` → `45` cannot be verified without Excel, so it becomes a question
  (`test_formula_result_that_cannot_be_verified`).
- **Seven oddities found in testing:** `2024-02-01 24:00`, `1E-308`, `1:30.`, `1:30.5 pm`, and fractions
  of a hundred: `12 3/100`, `0 99/100`, `1 33/100`. Their saved values are kept and listed as edits
  (`test_unexplained_changes_are_kept_not_guessed`). There will be more that nobody has found yet, so if
  nearly a whole column changed for no known reason, Unmangle asks you to look at it.
- **Other regions.** The real files come from Excel 2021 with Indian settings. US dates follow
  published examples (`test_us_dates`). Decimal commas (`1,50`) and month
  names in other languages (`01. Mai`) are recognised, but only as a question, because there was no
  such Excel to verify them on.
- **Very large files are slow.** 100,000 rows take about 6 seconds and 600 MB of memory on my laptop.
- **Other programs.** Google Sheets, LibreOffice and `.xlsx` files are out of scope.

## How it works

```
csvfile.py    read both files, remembering exactly how the original was written
align.py      pair columns and rows, although Excel may have damaged the IDs
excel.py      could Excel have turned this original into this saved value?
              (numeric.py, dates.py, encoding.py and arithmetic.py know the details)
repair.py     one decision per changed cell
report.py, html_report.py, cli.py, gitsource.py
web/          the page: the same Python, run in the browser by Pyodide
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

With `--from-git` you do not even need to keep a copy of the original: the last commit has it.

## How AI tools were used

Unmangle was a combined effort between me and Claude Code (Claude Opus 5.5). I chose the problem and the
lane, set the direction, decided which features went in or stayed out, and kept sending it back to be
judged and fixed. Claude helped with the research and design, and did the coding, testing and writing with
me. What Excel does was not taken from the AI's memory: it was measured on my own copy of Excel.
The video was made with Claude Code as well, and its voice is AI-generated (ElevenLabs). The tables, the
tool's screens and its output in it are real; the bench around them is animated.

## Licence

MIT
