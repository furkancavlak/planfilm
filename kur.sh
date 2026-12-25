#!/bin/sh
# One-line PlanFilm install for macOS and Linux:
#   curl -fsSL https://raw.githubusercontent.com/<REPO>/main/kur.sh | sh
# Downloads PlanFilm into ~/PlanFilm (override with PLANFILM_DIR), then installs and opens Studio.
# Takes the latest release. Choose another version with PLANFILM_VERSION: a release tag such as
# v1.0.1 (test releases too), or main for the newest, less tested code:
#   curl -fsSL https://raw.githubusercontent.com/<REPO>/main/kur.sh | PLANFILM_VERSION=main sh
# Never uses sudo; never deletes or overwrites a non-empty folder it did not create.
REPO="furkancavlak/planfilm"
VERSION="${PLANFILM_VERSION:-}"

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

# Settle VERSION before anything is written. No answer stops the run: falling back to main
# would hand out untested code without saying so.
choose_version() {
  chosen=$VERSION
  case $chosen in
    "") ;;
    -* | *[!A-Za-z0-9._-]*) say "PLANFILM_VERSION geçersiz: $chosen (örnek: v1.0.1 ya da main)"; return 1 ;;
    *) return 0 ;;
  esac
  if ! command -v curl >/dev/null 2>&1; then
    say "Son sürümü öğrenmek için curl gerekli. Sürümü elle de verebilirsin: PLANFILM_VERSION=v1.0.1"
    return 1
  fi
  # GitHub answers this address with a redirect to the newest release that is not a test release.
  page=$(curl -fsSLI -o /dev/null -w '%{url_effective}' "https://github.com/$REPO/releases/latest" </dev/null) || page=
  case $page in
    */releases/tag/*) VERSION=${page##*/} ;;
  esac
  case $VERSION in
    "" | -* | *[!A-Za-z0-9._-]*)
      VERSION=
      say "Son sürüm bulunamadı: https://github.com/$REPO/releases"
      say "İnternetini denetleyip yeniden dene ya da sürümü kendin ver: PLANFILM_VERSION=v1.0.1 (en yeni kod: main)"
      return 1 ;;
  esac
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
  if ! choose_version; then
    say "Güncelleme yapılamadı; mevcut sürümle devam ediliyor."
    return 0
  fi
  switch "$dir" || say "Güncelleme yapılamadı; mevcut sürümle devam ediliyor."
}

# Move a clean clone of this repository to VERSION. Branches are never moved or deleted.
switch() {
  dir=$1
  if [ "$VERSION" = main ]; then
    spec="+refs/heads/main:refs/remotes/origin/main" target=refs/remotes/origin/main
  else
    spec="refs/tags/$VERSION:refs/tags/$VERSION" target="refs/tags/$VERSION"
  fi
  here=$(git -C "$dir" describe --tags --exact-match HEAD 2>/dev/null </dev/null)
  if [ -z "$here" ] && ! git -C "$dir" merge-base --is-ancestor HEAD refs/remotes/origin/main 2>/dev/null </dev/null; then
    say "PlanFilm zaten var ve içinde kendi commit'lerin var; olduğu gibi bırakıldı: $dir"
    return 0
  fi
  if [ "$here" = "$VERSION" ]; then
    say "PlanFilm zaten güncel ($VERSION): $dir"
    return 0
  fi
  git -C "$dir" fetch --quiet origin "$spec" </dev/null || return 1
  if [ -z "$chosen" ]; then
    # Without an explicit choice, never leave a test release and never go back in time.
    case $here in
      *-*) say "Deneme sürümündesin ($here); olduğu gibi bırakıldı. Son sürüme geçmek için: PLANFILM_VERSION=$VERSION"; return 0 ;;
    esac
    now=$(git -C "$dir" log -1 --format=%ct HEAD </dev/null) || return 1
    new=$(git -C "$dir" log -1 --format=%ct "$target" </dev/null) || return 1
    if [ "$new" -lt "$now" ]; then
      say "Kurulu kod son sürümden yeni; olduğu gibi bırakıldı. Son sürüme geçmek için: PLANFILM_VERSION=$VERSION"
      return 0
    fi
  fi
  git -C "$dir" checkout --quiet --detach "$target" </dev/null || return 1
  say "PlanFilm güncellendi ($VERSION): $dir"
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
  choose_version || exit 1
  parent=$(dirname "$dir")
  mkdir -p "$parent" || fail "$parent oluşturulamadı."
  # Download into a new, unique staging folder next to the target (never an existing one),
  # check it, then move it into place: an interrupted run never leaves a half-filled target.
  stage=$(mktemp -d "$parent/.planfilm-indiriliyor.XXXXXX") || fail "Geçici klasör oluşturulamadı: $parent"
  if command -v git >/dev/null 2>&1; then
    say "İndiriliyor (git): $REPO $VERSION -> $dir"
    git clone --depth 1 --branch "$VERSION" -c advice.detachedHead=false \
      "https://github.com/$REPO.git" "$stage" </dev/null ||
      discard "$VERSION indirilemedi (git clone)."
  elif command -v curl >/dev/null 2>&1 && command -v tar >/dev/null 2>&1; then
    say "İndiriliyor (arşiv): $REPO $VERSION -> $dir"
    ref=refs/tags/$VERSION
    [ "$VERSION" = main ] && ref=refs/heads/main
    curl -fsSL "https://github.com/$REPO/archive/$ref.tar.gz" </dev/null |
      tar -xzf - -C "$stage" --strip-components 1 || discard "$VERSION arşivi indirilemedi ya da açılamadı."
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
