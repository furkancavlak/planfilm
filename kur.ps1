# One-line PlanFilm install for Windows (PowerShell 5.1 or newer):
#   irm https://raw.githubusercontent.com/<REPO>/main/kur.ps1 | iex
# Downloads PlanFilm into %USERPROFILE%\PlanFilm (override with $env:PLANFILM_DIR), then runs start.cmd.
# Needs no execution policy change. Never deletes or overwrites a non-empty folder it did not create.
# ASCII only on purpose: PowerShell 5.1 misreads UTF-8 files without a BOM.
& {
$REPO = "furkancavlakcom/planfilm"
$BRANCH = "main"

function Say($text) { Write-Host "[kur] $text" }
function Test-PlanFilm($dir) { (Test-Path -LiteralPath (Join-Path $dir "install.py")) -and (Test-Path -LiteralPath (Join-Path $dir "planfilm")) }
function Test-Command($name) { $null -ne (Get-Command $name -ErrorAction SilentlyContinue) }
# github.com/owner/name for the https, ssh and scp-style forms of a GitHub URL, lower case.
function Get-RepoKey($url) {
    $u = ("" + $url).Trim().ToLowerInvariant().TrimEnd('/')
    if ($u.EndsWith(".git")) { $u = $u.Substring(0, $u.Length - 4) }
    foreach ($prefix in @("https://github.com/", "http://github.com/", "ssh://git@github.com/", "git@github.com:")) {
        if ($u.StartsWith($prefix)) { return "github.com/" + $u.Substring($prefix.Length) }
    }
    return "other:" + $u
}

$dir = $env:PLANFILM_DIR
if (-not $dir) { $dir = Join-Path $env:USERPROFILE "PlanFilm" }
$hasGit = Test-Command "git"

if (Test-PlanFilm $dir) {
    if (-not ($hasGit -and (Test-Path -LiteralPath (Join-Path $dir ".git")))) {
        Say "PlanFilm zaten var, oldugu gibi birakildi (git kopyasi degil): $dir"
    } else {
        $origin = git -C "$dir" remote get-url origin 2>$null
        $status = git -C "$dir" status --porcelain 2>$null
        $statusOk = ($LASTEXITCODE -eq 0)
        if ((Get-RepoKey $origin) -ne (Get-RepoKey "https://github.com/$REPO")) {
            Say "PlanFilm zaten var ama baska bir depodan ($origin); oldugu gibi birakildi: $dir"
        } elseif ((-not $statusOk) -or $status) {
            Say "PlanFilm zaten var ve icinde degisiklik var; oldugu gibi birakildi: $dir"
        } else {
            Say "PlanFilm zaten var, guncelleniyor: $dir"
            git -C "$dir" pull --ff-only
            if ($LASTEXITCODE -ne 0) { Say "Guncelleme yapilamadi; mevcut surumle devam ediliyor." }
        }
    }
} else {
    if (Test-Path -LiteralPath $dir -PathType Leaf) { Say "$dir bir dosya; dokunulmadi. Baska yer icin: `$env:PLANFILM_DIR"; return }
    if ((Test-Path -LiteralPath $dir) -and (Get-ChildItem -LiteralPath $dir -Force | Select-Object -First 1)) {
        Say "$dir bos degil ve PlanFilm degil; dokunulmadi. Baska yer icin: `$env:PLANFILM_DIR = 'C:\yol'"
        return
    }
    # Download into a new, unique staging folder next to the target (never an existing one),
    # check it, then move it into place: an interrupted run never leaves a half-filled target.
    $parent = Split-Path -Parent $dir
    [void][IO.Directory]::CreateDirectory($parent)
    $stage = Join-Path $parent (".planfilm-indiriliyor." + [IO.Path]::GetRandomFileName())
    try { New-Item -ItemType Directory -Path $stage -ErrorAction Stop | Out-Null } catch { Say "Gecici klasor olusturulamadi: $stage"; return }
    $src = $null
    if ($hasGit) {
        Say "Indiriliyor (git): $REPO -> $dir"
        git clone --depth 1 --branch $BRANCH "https://github.com/$REPO.git" "$stage"
        if ($LASTEXITCODE -eq 0) { $src = $stage } else { Say "git clone basarisiz." }
    } else {
        Say "Indiriliyor (zip): $REPO -> $dir"
        $zip = Join-Path ([IO.Path]::GetTempPath()) ("planfilm-" + [IO.Path]::GetRandomFileName() + ".zip")
        try {
            [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
            $ProgressPreference = "SilentlyContinue"
            Invoke-WebRequest -UseBasicParsing -Uri "https://github.com/$REPO/archive/refs/heads/$BRANCH.zip" -OutFile $zip
            Expand-Archive -LiteralPath $zip -DestinationPath $stage
            $top = Get-ChildItem -LiteralPath $stage -Directory | Select-Object -First 1
            if ($top) { $src = $top.FullName }
        } catch {
            Say "Arsiv indirilemedi ya da acilamadi: $($_.Exception.Message)"
        } finally {
            if (Test-Path -LiteralPath $zip) { Remove-Item -LiteralPath $zip -Force }
        }
    }
    if ((-not $src) -or (-not (Test-PlanFilm $src))) {
        # Remove only the staging folder this run created.
        Remove-Item -LiteralPath $stage -Recurse -Force -ErrorAction SilentlyContinue
        Say "Indirilen kopyada install.py ya da planfilm/ yok; yarim kalan indirme silindi. Komutu yeniden calistirabilirsin."
        return
    }
    if (Test-Path -LiteralPath $dir) {
        # The (empty) target existed before this run: keep that folder and move everything in,
        # hidden entries such as .git included; then remove only the now-empty staging folders.
        Get-ChildItem -LiteralPath $src -Force | ForEach-Object { Move-Item -LiteralPath $_.FullName -Destination $dir }
        if ($src -ne $stage) { [IO.Directory]::Delete($src) }
    } else {
        Move-Item -LiteralPath $src -Destination $dir
    }
    if (Test-Path -LiteralPath $stage) { [IO.Directory]::Delete($stage) }
}

$start = Join-Path $dir "start.cmd"
if (-not (Test-Path -LiteralPath $start)) { Say "start.cmd bulunamadi: $dir"; return }
Say "PlanFilm baslatiliyor: $start"
& $start
}
