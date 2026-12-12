#!/bin/sh
# Install into Resolve's Scripts menu (Workspace > Scripts > Utility) on macOS or Linux.
# Safe to re-run to update. On Windows use install.bat.
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
case "$(uname -s)" in
  Darwin)
    LIB="$HOME/Library/Application Support/ResolveFrameCheck"
    DEST="$HOME/Library/Application Support/Blackmagic Design/DaVinci Resolve/Fusion/Scripts/Utility" ;;
  Linux)
    LIB="$HOME/.local/share/ResolveFrameCheck"
    DEST="$HOME/.local/share/DaVinciResolve/Fusion/Scripts/Utility" ;;
  *)
    echo "Unsupported system. On Windows, double-click install.bat"; exit 1 ;;
esac
if [ ! -f "$HERE/framecheck/core.py" ]; then
  echo "framecheck folder not found next to install.sh - unzip the whole download first"; exit 1
fi
mkdir -p "$LIB" "$DEST"
rm -rf "$LIB/framecheck"
cp -R "$HERE/framecheck" "$LIB/framecheck"
find "$LIB" -name __pycache__ -prune -exec rm -rf {} +
# Record the commit so the window title shows which version this computer runs
rm -f "$LIB/framecheck/BUILD"
if [ -d "$HERE/.git" ]; then
  BUILD=$(git -C "$HERE" log -1 --date=short --format='%h %ad')
  [ -z "$(git -C "$HERE" status --porcelain --untracked-files=no)" ] || BUILD="$BUILD +local changes"
  printf '%s\n' "$BUILD" > "$LIB/framecheck/BUILD"
fi
sed "s|__INSTALL_DIR__|$LIB|" "$HERE/Raw vs Transcode Frame Check.py" > "$DEST/Raw vs Transcode Frame Check.py"
echo "Installed. Restart Resolve, then Workspace > Scripts > Utility > Raw vs Transcode Frame Check"
