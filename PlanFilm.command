#!/bin/sh
# PlanFilm for macOS: double-click to install and open Studio in this Terminal window.
# First run only: macOS Gatekeeper may block a downloaded script; click Done, then
# System Settings > Privacy & Security > Open Anyway.
cd "$(dirname "$0")" || exit 1
for py in python3.13 python3.12 python3.11 python3 python; do
  if command -v "$py" >/dev/null 2>&1 &&
    "$py" -c 'import sys; sys.exit(sys.version_info < (3, 11))' >/dev/null 2>&1; then
    exec "$py" install.py --ask --foreground "$@"
  fi
done
echo "PlanFilm için Python 3.11 veya daha yenisi gerekli; bu Mac'te bulunamadı."
if command -v brew >/dev/null 2>&1; then
  echo "Terminal'de şunu çalıştır:  brew install python@3.12"
  echo "ya da macOS yükleyicisini indir: https://www.python.org/downloads/macos/"
else
  echo "macOS yükleyicisini indirip kur: https://www.python.org/downloads/macos/"
fi
echo "Sonra PlanFilm.command dosyasına yeniden çift tıkla."
printf "Kapatmak için Enter'a bas. "
read -r _ || true
exit 1
