# Render a PPTX to PDF with PowerPoint (COM) from a copy, then to PNG pages with PyMuPDF.
#   powershell -File render_pptx.ps1 -Src <pptx> -OutDir <folder> [-Width 1400]
param([Parameter(Mandatory = $true)][string]$Src, [Parameter(Mandatory = $true)][string]$OutDir, [int]$Width = 1400)
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
$copy = Join-Path $OutDir "deck.pptx"
$pdf = Join-Path $OutDir "deck.pdf"
Copy-Item -LiteralPath $Src -Destination $copy -Force
$was = Get-Process POWERPNT -ErrorAction SilentlyContinue
$pp = New-Object -ComObject PowerPoint.Application
try {
    $pres = $pp.Presentations.Open($copy, -1, 0, 0)
    $pres.SaveAs($pdf, 32)
    "slides: $($pres.Slides.Count)"
    $pres.Close()
}
finally { if (-not $was) { $pp.Quit() }; [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($pp) }
$py = "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe"
$code = @'
import sys, pymupdf
pdf, out, width = sys.argv[1], sys.argv[2], int(sys.argv[3])
doc = pymupdf.open(pdf)
for i, page in enumerate(doc, 1):
    z = width / page.rect.width
    page.get_pixmap(matrix=pymupdf.Matrix(z, z)).save(f"{out}\\slide_{i:02d}.png")
print("pages:", len(doc))
'@
$tmp = Join-Path $OutDir "_render.py"
Set-Content -LiteralPath $tmp -Value $code -Encoding utf8
& $py -X utf8 $tmp $pdf $OutDir $Width
