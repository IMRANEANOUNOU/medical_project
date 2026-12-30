#!/usr/bin/env bash
# Installe un moteur LaTeX (Tectonic) localement dans .local/tectonic, SANS sudo,
# pour générer le rapport PDF à partir de doc.tex.
#
# Alternative classique si vous préférez un vrai pdflatex système :
#   Debian/Ubuntu : sudo apt install texlive-latex-base texlive-latex-recommended \
#                       texlive-latex-extra texlive-lang-french texlive-fonts-recommended
#   (Le projet détecte automatiquement pdflatex s'il est présent dans le PATH.)
#
# « simulation pédagogique, sans usage diagnostique ».

set -euo pipefail

PROJECT_DIR="$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
TARGET_DIR="$PROJECT_DIR/.local/tectonic"
BINARY="$TARGET_DIR/tectonic"

if command -v pdflatex >/dev/null 2>&1; then
    echo "pdflatex est déjà installé sur le système : $(command -v pdflatex)"
    echo "(Le projet utilisera pdflatex automatiquement. Pour forcer tectonic, définissez latex_engine dans config.json.)"
    exit 0
fi

if [ -x "$BINARY" ] && "$BINARY" --version >/dev/null 2>&1; then
    echo "Tectonic local déjà présent : $BINARY"
    "$BINARY" --version
    exit 0
fi

ARCH="$(uname -m)"
case "$ARCH" in
    x86_64|amd64)  TRIPLE="x86_64-unknown-linux-musl" ;;
    arm64|aarch64) TRIPLE="aarch64-unknown-linux-musl" ;;
    *)
        echo "Erreur : architecture non prévue pour l'installation automatique : $ARCH" >&2
        echo "Téléchargez Tectonic manuellement depuis https://github.com/tectonic-typesetting/tectonic/releases" >&2
        echo "puis placez le binaire dans $BINARY (ou définissez latex_engine dans config.json)." >&2
        exit 1
        ;;
esac

if [ "$(uname -s)" != "Linux" ]; then
    echo "Installation automatique prévue pour Linux."
    echo "macOS : brew install tectonic   (ou basictex via brew install --cask basictex)"
    echo "Windows : winget install --id Tectonic.Tectonic  (ou MiKTeX / TeX Live)"
    exit 1
fi

VERSION="${TECTONIC_VERSION:-tectonic@0.17.0}"
VERSION_SHORT="${VERSION#tectonic@}"
URL="https://github.com/tectonic-typesetting/tectonic/releases/download/tectonic%40${VERSION_SHORT}/tectonic-${VERSION_SHORT}-${TRIPLE}.tar.gz"

TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

echo "Téléchargement de Tectonic ${VERSION_SHORT} (${TRIPLE})..."
if command -v curl >/dev/null 2>&1; then
    curl -fL --retry 3 --max-time 180 -o "$TMP_DIR/tectonic.tar.gz" "$URL"
elif command -v wget >/dev/null 2>&1; then
    wget -O "$TMP_DIR/tectonic.tar.gz" "$URL"
else
    echo "Erreur : ni curl ni wget disponible pour télécharger Tectonic." >&2
    exit 1
fi

mkdir -p "$TARGET_DIR"
tar -xzf "$TMP_DIR/tectonic.tar.gz" -C "$TMP_DIR"
BIN_EXTRAIT="$(find "$TMP_DIR" -type f -name tectonic | head -n 1)"
if [ -z "$BIN_EXTRAIT" ]; then
    echo "Erreur : binaire 'tectonic' introuvable dans l'archive téléchargée." >&2
    exit 1
fi
cp "$BIN_EXTRAIT" "$BINARY"
chmod +x "$BINARY"

echo "Tectonic local installé : $BINARY"
"$BINARY" --version
echo "Préchauffage du cache de paquets LaTeX (doc.tex)..."
"$BINARY" --outdir "$TMP_DIR" "$PROJECT_DIR/doc.tex" >/dev/null 2>&1 || true
echo "Installation terminée. Les prochains rapports PDF se compileront rapidement."
