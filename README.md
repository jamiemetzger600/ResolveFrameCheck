# Raw vs Transcode Frame Check (DaVinci Resolve)

Compares frame counts of raw clips against their transcodes, matched by filename.

## Requirements (macOS only)
- **DaVinci Resolve Studio.** The window uses Resolve's script UI, which current free versions are not expected to support.
- **Python:** Resolve 21.1 and later includes its own, so there is nothing to install. Older versions need
  64-bit Python 3.7 or later from [python.org](https://www.python.org/downloads/).

## Install

**One line** (paste into Terminal):

```bash
d=$(mktemp -d) && curl -fsSL https://github.com/jamiemetzger600/ResolveFrameCheck/archive/refs/heads/main.tar.gz | tar xz -C "$d" && zsh "$d/ResolveFrameCheck-main/install.sh"
```

**Or from the zip** ([download](https://github.com/jamiemetzger600/ResolveFrameCheck/archive/refs/heads/main.zip)): unzip it, open Terminal,
type `zsh ` (with the space), drag `install.sh` onto the window, press Return.

Then restart Resolve, open a project, and choose Workspace > Scripts > Utility > Raw vs Transcode Frame Check.
Run the installer again to update. The window title shows the installed version.

## Use
Bin layout expected: `Day03/{TX, A7-8, A9, A10, Audio}`. Select the Day bin (Cmd-click for several days) and click Frame Check.
The line above the table gives the total frames of all transcodes and all RAW clips, for comparing with your
offload report (e.g. Silverstack); the CSV ends with a TOTAL row.
Problems are listed first. Export CSV saves a new dated file to the Desktop each time.
"Flag problems Red" sets clip colour on affected clips (modifies the project).

| Status | Meaning |
| --- | --- |
| NOT_IMPORTED | File Check: a raw file on the drive has no clip in the selected bins |
| NOT_ON_DRIVE | File Check: a clip in the bins has no file of that name in the folder |
| MISSING_TRANSCODE | Raw clip with no transcode |
| MISMATCH | Frame counts differ |
| AMBIGUOUS | Several raw clips or several transcodes share a name |
| ORPHAN_TRANSCODE | Transcode with no raw clip |
| CHECK | Frame counts match, but FPS or start timecode differs (not flagged Red) |
| OK | Frame counts match |

## File Check (drive vs bins)
Separate from Frame Check; no TX bin needed. Select the Day bin (or raw bins), enter or browse to that day's
Camera Original folder, and click File Check. The folder is remembered until you change it. It reports raw files missing from the bins and clips missing from the drive.
Bins named TX or in "Ignore bins named" are left out.

Files are matched by name, so a backup drive works too.
"Frames on drive" is read from each MXF file (e.g. Sony Venice) or counted from the frame files of a sequence
such as CinemaDNG, and compared with the clip in the bin. It stays blank for other formats.
An empty MXF, or one that stops before its end, is reported as MISMATCH. This reads only the start and end of
each file, so keep using checksum verification for your copies.
`.mov` and `.mp4` are not looked for unless you add them, and camera formats not in "Raw file types to look for" are not seen.
Subfolders named in "Skip folders containing" (transcodes and proxies) are not scanned; the summary line lists what was skipped.

**Deep check:** video files are recounted with ffprobe (`brew install ffmpeg`); image sequences such as CinemaDNG
are recounted from the frame files on disk.

Command line (Studio only): `./framecheck_cli.py --raw A1 B1 --transcode TX`
