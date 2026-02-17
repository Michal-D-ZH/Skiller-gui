#!/bin/sh
set -e

PREFIX="${PREFIX:-$HOME/.local}"
SKILLER_DIR="${SKILLER_DIR:-$(cd "$(dirname "$0")/.." && pwd)/skiller}"

echo "Installing skiller-gui..."

# Install the Python script
install -Dm755 skiller-gui.py "$PREFIX/bin/skiller-gui.py"

# Create launcher
cat > "$PREFIX/bin/skiller-gui" << LAUNCHER
#!/bin/sh
exec python3 "$PREFIX/bin/skiller-gui.py" "\$@"
LAUNCHER
chmod +x "$PREFIX/bin/skiller-gui"

# Install desktop entry
install -Dm644 data/sh.skills.Skiller.desktop "$PREFIX/share/applications/sh.skills.Skiller.desktop"

# Install icons
install -Dm644 data/icons/sh.skills.Skiller.svg "$PREFIX/share/icons/hicolor/scalable/apps/sh.skills.Skiller.svg"
if [ -f data/icons/sh.skills.Skiller.png ]; then
    for size in 48 64 128 256; do
        install -Dm644 data/icons/sh.skills.Skiller.png "$PREFIX/share/icons/hicolor/${size}x${size}/apps/sh.skills.Skiller.png"
    done
fi

# Update caches
gtk-update-icon-cache -f -t "$PREFIX/share/icons/hicolor/" 2>/dev/null || true
update-desktop-database "$PREFIX/share/applications/" 2>/dev/null || true

echo "Installed to $PREFIX"
echo "Make sure $PREFIX/bin is in your PATH and 'skiller' (Node.js TUI) is installed."
