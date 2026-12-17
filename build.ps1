param(
    [switch]$SmokeTest
)

$ErrorActionPreference = 'Stop'
$project = $PSScriptRoot
$python = Join-Path $project '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw 'Create .venv and install requirements.txt before building.'
}

Push-Location -LiteralPath $project
try {
    & $python -B -m unittest discover -s tests -v
    if ($LASTEXITCODE -ne 0) { throw 'Unit tests failed.' }

    $buildArgs = @('--noconfirm', '--clean', '--windowed', '--onefile',
        '--icon', '.\assets\images\icon.ico',
        '--paths', $project, '--name', 'Prism RGB', '.\prism_rgb\__main__.py')
    & $python -B -m PyInstaller @buildArgs
    if ($LASTEXITCODE -ne 0) { throw 'PyInstaller failed.' }

    $exe = Join-Path $project 'dist\Prism RGB.exe'
    if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) {
        throw 'The packaged executable is missing.'
    }
    if ($SmokeTest) {
        $resultName = 'smoke-' + [guid]::NewGuid().ToString('N') + '.json'
        $resultPath = Join-Path (Join-Path $project 'dist') $resultName
        $childArgs = @('--smoke-test', ('"{0}"' -f $resultPath))
        $child = Start-Process -FilePath $exe -WindowStyle Hidden -PassThru -ArgumentList $childArgs
        if (-not $child.WaitForExit(40000)) {
            Stop-Process -Id $child.Id
            throw 'Packaged Prism RGB failed to exit within 40 seconds.'
        }
        if ($child.ExitCode -ne 0 -or -not (Test-Path -LiteralPath $resultPath)) {
            throw "Packaged Prism RGB smoke test failed with exit code $($child.ExitCode)."
        }
        Get-Content -LiteralPath $resultPath
    }
    Get-FileHash -LiteralPath $exe -Algorithm SHA256
}
finally {
    Pop-Location
}
