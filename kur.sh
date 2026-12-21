#!/bin/sh
# One-line PlanFilm install for macOS and Linux:
#   curl -fsSL https://raw.githubusercontent.com/<REPO>/main/kur.sh | sh
# Downloads PlanFilm into ~/PlanFilm (override with PLANFILM_DIR), then installs and opens Studio.
# Never uses sudo; never deletes or overwrites a non-empty folder it did not create.
REPO="furkancavlakcom/planfilm"
BRANCH="main"

say() { echo "[kur] $*" >&2; }
fail() { say "$*"; exit 1; }
is_planfilm() { [ -f "$1/install.py" ] && [ -d "$1/planfilm" ]; }

# github.com/owner/name for the https, ssh and scp-style forms of a GitHub URL, lower case.
norm_url() {
  u=$(printf '%s' "$1" | tr 'ABCDEFGHIJKLMNOPQRSTUVWXYZ' 'abcdefghijklmnopqrstuvwxyz')
  u=${u%/}
  u=${u%.git}
  case $u in
    https://github.com/*) u=github.com/${u#https://github.com/} ;;
    http://github.com/*) u=github.com/${u#http://github.com/} ;;
    ssh://git@github.com/*) u=github.com/${u#ssh://git@github.com/} ;;
    git@github.com:*) u=github.com/${u#git@github.com:} ;;
    *) u="other:$u" ;;
  esac
  printf '%s' "$u"
}

update() {
  dir=$1
  if [ ! -d "$dir/.git" ] || ! command -v git >/dev/null 2>&1; then
    say "PlanFilm zaten var, olduğu gibi bırakıldı (git kopyası değil): $dir"
    return 0
  fi
  origin=$(git -C "$dir" remote get-url origin 2>/dev/null </dev/null)
  if [ "$(norm_url "$origin")" != "$(norm_url "https://github.com/$REPO")" ]; then
    say "PlanFilm zaten var ama başka bir depodan ($origin); olduğu gibi bırakıldı: $dir"
    return 0
  fi
  if [ -n "$(git -C "$dir" status --porcelain 2>/dev/null </dev/null)" ]; then
    say "PlanFilm zaten var ve içinde değişiklik var; olduğu gibi bırakıldı: $dir"
    return 0
  fi
  say "PlanFilm zaten var, güncelleniyor: $dir"
  git -C "$dir" pull --ff-only </dev/null || say "Güncelleme yapılamadı; mevcut sürümle devam ediliyor."
}

fetch() {
  dir=$1
  if is_planfilm "$dir"; then
    update "$dir"
    return 0
  fi
  if [ -e "$dir" ] && [ ! -d "$dir" ]; then
    fail "$dir bir dosya; dokunulmadı. Başka bir yer için: PLANFILM_DIR=/yol"
  fi
  if [ -d "$dir" ] && [ -n "$(ls -A "$dir" 2>/dev/null)" ]; then
    fail "$dir boş değil ve PlanFilm değil; dokunulmadı. Başka bir yer için: PLANFILM_DIR=/yol"
  fi
  parent=$(dirname "$dir")
  mkdir -p "$parent" || fail "$parent oluşturulamadı."
  # Download into a new, unique staging folder next to the target (never an existing one),
  # check it, then move it into place: an interrupted run never leaves a half-filled target.
  stage=$(mktemp -d "$parent/.planfilm-indiriliyor.XXXXXX") || fail "Geçici klasör oluşturulamadı: $parent"
  if command -v git >/dev/null 2>&1; then
    say "İndiriliyor (git): $REPO -> $dir"
    git clone --depth 1 --branch "$BRANCH" "https://github.com/$REPO.git" "$stage" </dev/null ||
      discard "git clone başarısız."
  elif command -v curl >/dev/null 2>&1 && command -v tar >/dev/null 2>&1; then
    say "İndiriliyor (arşiv): $REPO -> $dir"
    curl -fsSL "https://github.com/$REPO/archive/refs/heads/$BRANCH.tar.gz" </dev/null |
      tar -xzf - -C "$stage" --strip-components 1 || discard "Arşiv indirilemedi ya da açılamadı."
  else
    discard "git ya da curl+tar gerekli; ikisi de bulunamadı."
  fi
  is_planfilm "$stage" || discard "İndirilen kopyada install.py ya da planfilm/ yok."
  if [ -d "$dir" ]; then
    # The (empty) target existed before this run: keep that folder and move everything in,
    # dotfiles such as .git included; only the now-empty staging folder is removed.
    for entry in "$stage"/* "$stage"/.[!.]* "$stage"/..?*; do
      [ -e "$entry" ] || [ -L "$entry" ] || continue
      mv "$entry" "$dir/" || fail "$entry, $dir içine taşınamadı; kalan dosyalar $stage içinde."
    done
    rmdir "$stage" || say "Boş geçici klasör kaldırılamadı: $stage"
  else
    mv "$stage" "$dir" || fail "$stage, $dir adına taşınamadı."
  fi
}

# Remove only the staging folder this run created, then stop.
discard() {
  [ -n "$stage" ] && [ -d "$stage" ] && rm -rf "$stage"
  fail "$1 Yarım kalan indirme silindi; komutu yeniden çalıştırabilirsin."
}

main() {
  dir="${PLANFILM_DIR:-$HOME/PlanFilm}"
  fetch "$dir"
  cd "$dir" || fail "$dir açılamadı."
  for py in python3.13 python3.12 python3.11 python3 python; do
    if command -v "$py" >/dev/null 2>&1 &&
      "$py" -c 'import sys; sys.exit(sys.version_info < (3, 11))' >/dev/null 2>&1; then
      if [ ! -t 0 ] && [ -r /dev/tty ] && (: </dev/tty) 2>/dev/null; then
        exec "$py" install.py --ask --foreground "$@" </dev/tty  # piped from curl: answer from the terminal
      fi
      exec "$py" install.py --ask --foreground "$@"
    fi
  done
  say "PlanFilm için Python 3.11 veya daha yenisi gerekli; bulunamadı."
  say "macOS: https://www.python.org/downloads/macos/ ya da brew install python@3.12"
  say "Linux: paket yöneticinle Python 3.11+ kur (örnek: sudo apt install python3.12 python3.12-venv)."
  say "Sonra şunu çalıştır: $dir/start.sh"
  exit 1
}

# Everything runs from here, after the whole script was read (safe for curl | sh).
main "$@"
