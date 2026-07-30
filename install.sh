#!/bin/bash
set -e

DIR="$(cd "$(dirname "$0")" && pwd)"

echo "=== Installing KannonKontrol ==="

# ── Install dependencies ──
if command -v pacman &> /dev/null; then
    echo "Detected Arch Linux (pacman)"
    echo "Installing system dependencies..."
    sudo pacman -S --needed gphoto2 ffmpeg v4l2loopback-dkms

    echo "Installing Python dependencies..."
    pip install --break-system-packages --user customtkinter 2>/dev/null ||
        pip install --user customtkinter

elif command -v apt &> /dev/null; then
    echo "Detected Debian/Ubuntu (apt)"
    echo "Installing system dependencies..."
    sudo apt install -y gphoto2 ffmpeg v4l2loopback-dkms

    echo "Installing Python dependencies..."
    pip install --user customtkinter

elif command -v dnf &> /dev/null; then
    echo "Detected Fedora (dnf)"
    echo "Installing system dependencies..."
    sudo dnf install -y gphoto2 ffmpeg v4l2loopback

    echo "Installing Python dependencies..."
    pip install --user customtkinter

else
    echo "Warning: Unsupported package manager."
    echo "Please install these manually:"
    echo "  - gphoto2"
    echo "  - ffmpeg"
    echo "  - v4l2loopback"
    echo "  - python-customtkinter (pip)"
fi

echo ""
echo "=== Installing app files ==="

# Install icon
mkdir -p "$HOME/.local/share/icons/hicolor/scalable/apps"
cp "$DIR/kannonkontrol-2.svg" "$HOME/.local/share/icons/hicolor/scalable/apps/kannonkontrol.svg"

# Install .desktop file with real path
mkdir -p "$HOME/.local/share/applications"
sed "s|%%DIR%%|$DIR|g" "$DIR/KannonKontrol.desktop.in" > "$HOME/.local/share/applications/KannonKontrol.desktop"

# Refresh caches
gtk-update-icon-cache -f "$HOME/.local/share/icons/hicolor/" 2>/dev/null || true
kbuildsycoca6 2>/dev/null || true

echo ""
echo "Done! KannonKontrol installed to your application menu."
echo "  Script:  $DIR/KannonKontrol.py"
echo "  Icon:    $HOME/.local/share/icons/hicolor/scalable/apps/kannonkontrol.svg"
echo "  Desktop: $HOME/.local/share/applications/KannonKontrol.desktop"
echo ""
echo "If this is your first time, also add this to sudoers for one-touch start:"
echo "  $USER ALL=(ALL) NOPASSWD: /sbin/modprobe"
