param([string]$DistDir = 'dist')
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$python = '.\.venv\Scripts\python.exe'
$package = Join-Path $DistDir 'SubExtract'
if (Test-Path -LiteralPath $package) {
    throw "Existing package: $package. Choose another -DistDir."
}
& $python -m PyInstaller --distpath $DistDir --onedir --console --name SubExtract --noupx --log-level WARN --collect-all faster_whisper --collect-all ctranslate2 --collect-all onnxruntime --copy-metadata tqdm --copy-metadata huggingface-hub --copy-metadata tokenizers --exclude-module nvidia subextract.py
if ($LASTEXITCODE) { throw 'PyInstaller failed' }
foreach ($folder in @('gpu','models\base','models\small','tools\ffmpeg\bin')) {
    New-Item -ItemType Directory -Force -Path (Join-Path $package $folder) | Out-Null
}
foreach ($name in @('ffmpeg.exe','ffprobe.exe')) {
    Copy-Item -LiteralPath "tools\ffmpeg\bin\$name" -Destination "$package\tools\ffmpeg\bin"
}
foreach ($model in @('base','small')) {
    foreach ($name in @('config.json','model.bin','tokenizer.json','vocabulary.txt')) {
        Copy-Item -LiteralPath "models\$model\$name" -Destination "$package\models\$model"
    }
}
foreach ($lib in @('cuda_runtime','cublas','cudnn')) {
    Copy-Item -Path ".venv\Lib\site-packages\nvidia\$lib\bin\*.dll" -Destination "$package\gpu"
}
Copy-Item -LiteralPath 'README.md' -Destination $package
