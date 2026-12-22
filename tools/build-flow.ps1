$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
$windowLayout = 'native/AtlasWindow.xaml'
if (-not (Test-Path -LiteralPath $windowLayout -PathType Leaf)) { throw "Missing $windowLayout" }
[xml]$layoutXml = Get-Content -LiteralPath $windowLayout -Raw -Encoding UTF8
Copy-Item -LiteralPath $windowLayout -Destination 'native/bin/AtlasWindow.xaml' -Force
foreach ($item in @('AtlasWindow.exe','Microsoft.Web.WebView2.Core.dll','Microsoft.Web.WebView2.Wpf.dll','WebView2Loader.dll')) {
    if (-not (Test-Path -LiteralPath "native/bin/$item" -PathType Leaf)) { throw "Missing native/bin/$item" }
}
$framework = Join-Path $env:WINDIR 'Microsoft.NET/Framework64/v4.0.30319'
& "$framework/csc.exe" /nologo /target:winexe /platform:x64 /codepage:65001 /out:native\bin\AtlasWindow.exe /win32icon:ui\sztuer.ico /reference:System.dll,System.Core.dll,System.Xaml.dll,System.Drawing.dll,System.Windows.Forms.dll,WindowsBase.dll,PresentationCore.dll,PresentationFramework.dll,UIAutomationTypes.dll,Microsoft.Web.WebView2.Core.dll,Microsoft.Web.WebView2.Wpf.dll "/lib:$framework\WPF,native\bin" native\AtlasWindow.cs
if ($LASTEXITCODE) { throw "Window build failed" }
npm.cmd --prefix editor run build
if ($LASTEXITCODE) { throw "Editor build failed" }
python -m PyInstaller --noconfirm --onefile --windowed --log-level WARN --name Sztuer-1.0.0 --icon ui/sztuer.ico --version-file packaging/version.txt --add-data "ui:ui" --add-data "native/bin:native/bin" --hidden-import win32timezone app.py
if ($LASTEXITCODE) { throw "Desktop build failed" }

python tools/check_package.py 'dist/Sztuer-1.0.0.exe'
if ($LASTEXITCODE) { throw "Incomplete desktop package" }
wix build -arch x64 packaging/Sztuer.wxs -o dist/Sztuer-v1.0-x64.msi -pdb build/Sztuer-1.0.0.wixpdb
if ($LASTEXITCODE) { throw "MSI build failed" }

wix msi validate dist/Sztuer-v1.0-x64.msi
if ($LASTEXITCODE) { throw "Installer validation failed" }
