#!/bin/zsh
# Install into Resolve's Scripts menu (Workspace > Scripts > Utility). Safe to re-run to update.
set -e
HERE="${0:A:h}"
LIB="$HOME/Library/Application Support/ResolveFrameCheck"
DEST="$HOME/Library/Application Support/Blackmagic Design/DaVinci Resolve/Fusion/Scripts/Utility"
if [[ ! -f "$HERE/framecheck/core.py" ]]; then
  echo "framecheck folder not found next to install.sh - unzip the whole download first"; exit 1
fi
mkdir -p "$LIB" "$DEST"
rm -rf "$LIB/framecheck"
cp -R "$HERE/framecheck" "$LIB/framecheck"
find "$LIB" -name __pycache__ -prune -exec rm -rf {} +
# Record the commit so the window title shows which version this Mac runs
rm -f "$LIB/framecheck/BUILD"
if [[ -d "$HERE/.git" ]]; then
  BUILD=$(git -C "$HERE" log -1 --date=short --format='%h %ad')
  [[ -z $(git -C "$HERE" status --porcelain --untracked-files=no) ]] || BUILD="$BUILD +local changes"
  print -r -- "$BUILD" > "$LIB/framecheck/BUILD"
fi
sed "s|__INSTALL_DIR__|$LIB|" "$HERE/Raw vs Transcode Frame Check.py" > "$DEST/Raw vs Transcode Frame Check.py"
echo "Installed. Restart Resolve, then Workspace > Scripts > Utility > Raw vs Transcode Frame Check"
