#!/usr/bin/env bash
# Installe Tesseract OCR (avec français + anglais) localement dans .local/tesseract,
# SANS droits root / sudo, en extrayant les paquets .deb Debian/Ubuntu.
#
# « simulation pédagogique, sans usage diagnostique ».

set -euo pipefail

PROJECT_DIR="$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
TARGET_DIR="$PROJECT_DIR/.local/tesseract"
WRAPPER="$TARGET_DIR/bin/tesseract"

if command -v tesseract >/dev/null 2>&1; then
    echo "Tesseract est déjà installé sur le système : $(command -v tesseract)"
    tesseract --version | head -n 1
    exit 0
fi

if [ -x "$WRAPPER" ] && "$WRAPPER" --version >/dev/null 2>&1; then
    echo "Tesseract local déjà présent : $WRAPPER"
    "$WRAPPER" --version | head -n 1
    exit 0
fi

if ! command -v apt-get >/dev/null 2>&1 || ! command -v dpkg-deb >/dev/null 2>&1; then
    echo "Erreur : installation locale automatique prévue pour Debian/Ubuntu (apt-get + dpkg-deb)." >&2
    echo "Sur macOS : brew install tesseract tesseract-lang" >&2
    echo "Sur Windows : https://github.com/UB-Mannheim/tesseract/wiki" >&2
    exit 1
fi

TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

echo "Téléchargement des paquets Tesseract (sans installation système)..."
(
    cd "$TMP_DIR"
    apt-get download \
        tesseract-ocr \
        libtesseract5 \
        libleptonica6 \
        tesseract-ocr-eng \
        tesseract-ocr-fra \
        tesseract-ocr-osd
)

mkdir -p "$TARGET_DIR"
for deb in "$TMP_DIR"/*.deb; do
    dpkg-deb -x "$deb" "$TARGET_DIR"
done

mkdir -p "$TARGET_DIR/bin"
cat > "$WRAPPER" <<'EOF'
#!/bin/sh
# Lanceur Tesseract local : configure les bibliothèques et les données de langue.
ROOT="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
LIB_DIR="$(ls -d "$ROOT"/usr/lib/*-linux-gnu 2>/dev/null | head -n 1)"
if [ -n "$LIB_DIR" ]; then
    export LD_LIBRARY_PATH="$LIB_DIR${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
fi
TESSDATA_DIR="$(ls -d "$ROOT"/usr/share/tesseract-ocr/*/tessdata 2>/dev/null | head -n 1)"
if [ -n "$TESSDATA_DIR" ]; then
    export TESSDATA_PREFIX="$TESSDATA_DIR"
fi
exec "$ROOT/usr/bin/tesseract" "$@"
EOF
chmod +x "$WRAPPER"

echo "Tesseract local installé dans : $WRAPPER"
"$WRAPPER" --version | head -n 2
echo "Langues disponibles :"
"$WRAPPER" --list-langs
