# Makes the golden files in tests/fixtures/real_excel with a real, hidden copy of Excel.
# Developer tool: needs Windows and Excel. The tests only need the files it writes.
#
#   powershell -ExecutionPolicy Bypass -File tools/make_fixtures.ps1

$ErrorActionPreference = 'Stop'
$dir = Join-Path $PSScriptRoot '..\tests\fixtures\real_excel' | Resolve-Path
$CsvAnsi = 6
$CsvUtf8 = 62

$excel = New-Object -ComObject Excel.Application
$excel.Visible = $false
$excel.DisplayAlerts = $false

# Opens $Source, optionally lets $Edit change the sheet, saves it as $Target.
function Save-Roundtrip([string]$Source, [string]$Target, [int]$Format, [scriptblock]$Edit) {
    $book = $excel.Workbooks.Open((Join-Path $dir $Source))
    if ($Edit) { & $Edit $book.Worksheets.Item(1) | Out-Null }
    $out = Join-Path $dir $Target
    if (Test-Path $out) { Remove-Item $out }
    $book.SaveAs($out, $Format)
    $book.Close($false)
    Write-Host "$Source -> $Target"
}

try {
    # Every tricky value, untouched by a human: both encodings in, both save types out.
    foreach ($name in 'values', 'values_bom') {
        Save-Roundtrip "$name.csv" "$name.ansi.csv" $CsvAnsi
        Save-Roundtrip "$name.csv" "$name.utf8.csv" $CsvUtf8
    }
    # A second open-and-save: scientific notation loses more digits each time.
    Save-Roundtrip 'values_bom.utf8.csv' 'values_bom.utf8.twice.csv' $CsvUtf8

    # Values picked later, in a hunt for conversions that Unmangle did not know.
    Save-Roundtrip 'hunted.csv' 'hunted.ansi.csv' $CsvAnsi
    Save-Roundtrip 'hunted.csv' 'hunted.utf8.csv' $CsvUtf8
    Save-Roundtrip 'hunted.utf8.csv' 'hunted.utf8.twice.csv' $CsvUtf8

    foreach ($name in 'random', 'random_hard') {
        Save-Roundtrip "$name.csv" "$name.ansi.csv" $CsvAnsi
        Save-Roundtrip "$name.csv" "$name.utf8.csv" $CsvUtf8
        Save-Roundtrip "$name.utf8.csv" "$name.utf8.twice.csv" $CsvUtf8
    }

    if (Test-Path (Join-Path $dir 'students.csv')) {
        # What people really do: sort by name, change two cells, delete a row, add a row.
        Save-Roundtrip 'students.csv' 'students.edited.csv' $CsvUtf8 {
            param($sheet)
            $sheet.UsedRange.Sort($sheet.Range('B1'), 1, [Type]::Missing, [Type]::Missing, 1,
                [Type]::Missing, 1, 1)
            $sheet.Range('G3').Value2 = 'Kochi'
            $sheet.Range('I5').Value2 = 77
            $sheet.Rows.Item(8).Delete()
            $next = $sheet.UsedRange.Rows.Count + 1
            $sheet.Cells.Item($next, 1).Value2 = '00999'
            $sheet.Cells.Item($next, 2).Value2 = 'Zara New'
            $sheet.Cells.Item($next, 3).Value2 = '09800000999'
            $sheet.Cells.Item($next, 4).Value2 = '999900001111'
        }
        # "Fixing" 4.11E+15 and Mar-01 by picking another cell format makes new damage.
        Save-Roundtrip 'students.csv' 'students.reformatted.csv' $CsvUtf8 {
            param($sheet)
            $sheet.Columns.Item(4).NumberFormat = '0'
            $sheet.Columns.Item(5).NumberFormat = '0'
            $sheet.Columns.Item(6).NumberFormat = 'General'
        }
    }

    # Whole sheets from tools/make_sheets.py. The steps were drawn at random, so nobody chose them.
    foreach ($plan in (Get-Content (Join-Path $dir 'sheets/plans.json') -Raw -Encoding UTF8 | ConvertFrom-Json)) {
        Save-Roundtrip "sheets/$($plan.name).csv" "sheets/$($plan.name).edited.csv" $CsvUtf8 {
            param($sheet)
            foreach ($edit in $plan.edits) { $sheet.Cells.Item($edit.row, $edit.column).FormulaLocal = $edit.value }
            foreach ($row in ($plan.deleted | Sort-Object -Descending)) { $sheet.Rows.Item($row).Delete() }
            if ($plan.sort) {
                $sheet.UsedRange.Sort($sheet.Cells.Item(1, $plan.sort), $(if ($plan.descending) { 2 } else { 1 }),
                    [Type]::Missing, [Type]::Missing, 1, [Type]::Missing, 1, 1)
            }
        }
    }

    # The trap on the web page: every ID ends up the same, the rows move, and three cells are
    # really edited. One of those edits (MARCH3) is damaged by Excel as soon as it is typed.
    $dir = Join-Path $PSScriptRoot '..\examples\trap' | Resolve-Path
    Save-Roundtrip 'original.csv' 'after_excel.csv' $CsvUtf8 {
        param($sheet)
        $sheet.UsedRange.Sort($sheet.Range('B1'), 1, [Type]::Missing, [Type]::Missing, 1,
            [Type]::Missing, 1, 1)
        $column = $sheet.Range('B1:B9')
        $sheet.Cells.Item($column.Find('Meera Das').Row, 5).Value2 = 7.5
        $sheet.Cells.Item($column.Find('Kabir Sen').Row, 3).Value2 = 9811111111
        $sheet.Cells.Item($column.Find('Omar Khan').Row, 4).FormulaLocal = 'MARCH3'  # typed as a person would
    }
}
finally {
    $excel.Quit()
    [void][Runtime.InteropServices.Marshal]::ReleaseComObject($excel)
}
