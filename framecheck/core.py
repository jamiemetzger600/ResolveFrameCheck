"""Pure comparison logic: pair raw clips with transcodes and compare frame counts."""
import csv
import datetime
import os
import re
import shutil
import subprocess
from collections import Counter
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

OK = "OK"
CHECK = "CHECK"  # frame counts match, but something else differs
NOT_IMPORTED = "NOT_IMPORTED"  # on disk, not in any selected raw bin
NOT_ON_DRIVE = "NOT_ON_DRIVE"  # in a bin, no file of that name in the folder
MISMATCH = "MISMATCH"
MISSING = "MISSING_TRANSCODE"
AMBIGUOUS = "AMBIGUOUS"
ORPHAN = "ORPHAN_TRANSCODE"

PROBLEMS = (NOT_IMPORTED, NOT_ON_DRIVE, MISSING, MISMATCH, AMBIGUOUS, ORPHAN)

DEFAULT_SUFFIXES = ["_proxy", "_pm", "_prores", "_transcode", "_dnx"]
# .mov/.mp4 are left out so proxies sitting beside the raws are not reported
DEFAULT_RAW_EXTS = [".mxf", ".braw", ".r3d", ".ari", ".arx", ".dng", ".crm", ".nev", ".rmf"]
# transcode folders: Avid MXF proxies would otherwise look like unimported camera files
DEFAULT_IGNORE_DIRS = ["offline", "proxy", "avid", "transcode"]
SEQUENCE_EXTS = {".dng", ".ari", ".dpx", ".exr", ".tif", ".tiff"}  # one file per frame


@dataclass
class Clip:
    name: str
    path: str = ""
    frames: Optional[int] = None
    fps: Optional[float] = None
    start_tc: str = ""
    bin: str = ""
    incomplete: bool = False  # drive scan only: the file stops before its end


@dataclass
class Result:
    status: str
    stem: str
    raw: Optional[Clip] = None
    transcode: Optional[Clip] = None
    delta: Optional[int] = None  # transcode - raw
    warnings: List[str] = field(default_factory=list)
    raw_probe: Optional[int] = None
    transcode_probe: Optional[int] = None
    disk: Optional[Clip] = None  # file check only: what was found on the drive


def _to_float(v):
    try:
        return float(str(v).split()[0])
    except (ValueError, IndexError, TypeError):
        return None


def _tc_to_frames(tc, fps):
    m = re.match(r"^(\d+):(\d+):(\d+)[:;](\d+)$", (tc or "").strip())
    if not m or not fps:
        return None
    h, mi, s, f = (int(x) for x in m.groups())
    return int(round((h * 3600 + mi * 60 + s) * round(fps))) + f


def clip_from_props(props: dict, bin_name: str = "") -> Clip:
    """Build a Clip from a Resolve GetClipProperty() dict."""
    fps = _to_float(props.get("FPS"))
    frames = None
    raw_frames = str(props.get("Frames", "")).strip()
    if raw_frames.isdigit() and int(raw_frames) > 0:
        frames = int(raw_frames)
    else:
        # Fallback: End TC - Start TC (+1) when Frames is blank
        s = _tc_to_frames(props.get("Start TC"), fps)
        e = _tc_to_frames(props.get("End TC"), fps)
        if s is not None and e is not None and e >= s:
            frames = e - s
    path = props.get("File Path", "") or ""
    return Clip(
        name=props.get("Clip Name", "") or os.path.basename(path),
        path=path,
        frames=frames,
        fps=fps,
        start_tc=props.get("Start TC", "") or "",
        bin=bin_name,
    )


def normalize_stem(name: str, suffixes=None) -> str:
    stem = os.path.splitext(os.path.basename(name))[0].lower()
    for suf in sorted(suffixes if suffixes is not None else DEFAULT_SUFFIXES, key=len, reverse=True):
        suf = suf.lower()
        if suf and stem.endswith(suf):
            stem = stem[: -len(suf)]
            break
    return stem


def _key(clip: Clip, suffixes, is_transcode: bool) -> str:
    base = clip.path or clip.name
    return normalize_stem(base, suffixes if is_transcode else [])


# Raw-side name decorations that the transcode name never carries:
#  - RED segment suffix:        A001_C005_100668_001
#  - image-sequence frame no.:  D0004C001_..._BGTMP_00000000 or ..._[00000000-00001752]
#    (Resolve drops it when transcoding a CinemaDNG sequence)
#  - CinemaDNG converter folder: D0004C001_..._BGTMP_f0-1752_dng_261017_124004654
_RED_SEGMENT = re.compile(r"_\d{3}$")
_FRAME_NUMBER = re.compile(r"[._]\[?\d{4,}(?:-\d{4,})?\]?$")
_RAW_DECORATIONS = [
    _RED_SEGMENT,
    _FRAME_NUMBER,
    re.compile(r"_f\d+-\d+_dng_\d+_\d+$"),
]


def _match_stem(stem: str, by_stem: Dict[str, List[Clip]]) -> str:
    """Fall back to the raw stem minus known decorations when there is no exact match."""
    if stem not in by_stem:
        for pat in _RAW_DECORATIONS:
            stripped = pat.sub("", stem)
            if stripped != stem and stripped in by_stem:
                return stripped
    return stem


def compare(raws: List[Clip], transcodes: List[Clip], suffixes=None, fps_tol=0.01) -> List[Result]:
    by_stem: Dict[str, List[Clip]] = {}
    for t in transcodes:
        by_stem.setdefault(_key(t, suffixes, True), []).append(t)

    results: List[Result] = []
    used = set()
    stems = [_match_stem(_key(r, suffixes, False), by_stem) for r in raws]
    raw_count = Counter(stems)
    for r, stem in zip(raws, stems):
        matches = by_stem.get(stem, [])
        used.add(stem)
        if not matches:
            results.append(Result(MISSING, stem, raw=r))
            continue
        if len(matches) > 1:
            results.append(Result(AMBIGUOUS, stem, raw=r, warnings=["%d transcodes share this name" % len(matches)]))
            continue
        if raw_count[stem] > 1:
            results.append(Result(AMBIGUOUS, stem, raw=r, transcode=matches[0],
                                  warnings=["%d raw clips share this name" % raw_count[stem]]))
            continue
        t = matches[0]
        res = Result(OK, stem, raw=r, transcode=t)
        if r.frames is None or t.frames is None:
            res.status = MISMATCH
            res.warnings.append("frame count unavailable")
        else:
            res.delta = t.frames - r.frames
            if res.delta != 0:
                res.status = MISMATCH
        if r.fps and t.fps and abs(r.fps - t.fps) > fps_tol:
            res.warnings.append("FPS differs (%s vs %s)" % (r.fps, t.fps))
        if r.start_tc and t.start_tc and r.start_tc != t.start_tc:
            res.warnings.append("Start TC differs (%s vs %s)" % (r.start_tc, t.start_tc))
        if res.status == OK and res.warnings:
            res.status = CHECK
        results.append(res)

    for stem, ts in by_stem.items():
        if stem not in used:
            for t in ts:
                results.append(Result(ORPHAN, stem, transcode=t))

    return sort_results(results)


def sort_results(results: List[Result]) -> List[Result]:
    order = {s: i for i, s in enumerate(PROBLEMS + (CHECK, OK))}
    return sorted(results, key=lambda x: (order[x.status], x.stem))


def media_key(path: str) -> Tuple[str, str]:
    """(name, extension) that is the same for every file belonging to one raw clip."""
    stem, ext = os.path.splitext(os.path.basename(path).lower())
    if ext in SEQUENCE_EXTS:
        stem = _FRAME_NUMBER.sub("", stem)
    elif ext == ".r3d":
        stem = _RED_SEGMENT.sub("", stem)
    return stem, ext


_PARTITION = bytes.fromhex("060e2b34020501010d01020101")
_RIP = bytes.fromhex("060e2b34020501010d01020101110100")
_TIMECODE_SET = bytes.fromhex("060e2b34025301010d01010101011400")


def _klv(data: bytes, pos: int) -> Optional[Tuple[bytes, int, int]]:
    """(key, value start, value end) of the MXF item at `pos`, or None past the end of `data`."""
    if pos + 17 > len(data):
        return None
    key, length, start = data[pos:pos + 16], data[pos + 16], pos + 17
    if length & 0x80:
        size = length & 0x7F
        length, start = int.from_bytes(data[start:start + size], "big"), start + size
    return key, start, start + length


def mxf_info(path: str) -> Tuple[Optional[int], bool]:
    """(frames the MXF says it holds, True if the file stops before its end).

    Reads only the start and end of the file, so it is not a checksum.
    """
    try:
        size = os.path.getsize(path)
        if size == 0:
            return None, True
        with open(path, "rb") as f:
            head = f.read(1 << 20)
            pack = _klv(head, 0)
            if not pack or not head.startswith(_PARTITION):
                return None, False  # not an MXF we understand, so say nothing about it
            footer = int.from_bytes(head[pack[1] + 24:pack[1] + 32], "big")

            # a finished file ends with an index of its partitions, or at least has its footer
            f.seek(max(0, size - 4))
            rip = int.from_bytes(f.read(4), "big")
            complete = False
            if 20 <= rip <= size:
                f.seek(size - rip)
                complete = f.read(16) == _RIP
            if not complete and 0 < footer < size:
                f.seek(footer)
                complete = f.read(14).startswith(_PARTITION + b"\x04")
        if not complete:
            return None, True

        item = pack
        while item:
            key, start, end = item
            if key == _TIMECODE_SET:
                i = start
                while i + 4 <= min(end, len(head)):
                    tag = int.from_bytes(head[i:i + 2], "big")
                    length = int.from_bytes(head[i + 2:i + 4], "big")
                    if tag == 0x0202:  # Duration, in frames
                        frames = int.from_bytes(head[i + 4:i + 4 + length], "big", signed=True)
                        return (frames if frames > 0 else None), False
                    i += 4 + length
            item = _klv(head, end)
        return None, False
    except OSError:
        return None, False


def scan_media(folder: str, exts=None, ignore=None) -> Tuple[List[Clip], List[str], List[str]]:
    """(raw clips under `folder`, folders that could not be read, folders skipped on purpose).

    Subfolders whose name contains any `ignore` word are skipped.

    An image sequence or spanned R3D is one Clip; frames is only set for sequences and MXF.
    """
    exts = {e.lower() for e in (exts or DEFAULT_RAW_EXTS)}
    words = [w.lower() for w in (DEFAULT_IGNORE_DIRS if ignore is None else ignore) if w]
    errors: List[str] = []
    skipped: List[str] = []
    clips: List[Clip] = []
    for root, dirs, files in os.walk(folder, onerror=lambda e: errors.append(str(e.filename))):
        visible = sorted(d for d in dirs if not d.startswith("."))
        dirs[:] = [d for d in visible if not any(w in d.lower() for w in words)]
        skipped += [d for d in visible if d not in dirs]
        groups: Dict[Tuple[str, str], List[str]] = {}
        for f in sorted(files):
            if not f.startswith(".") and os.path.splitext(f)[1].lower() in exts:
                groups.setdefault(media_key(f), []).append(f)
        for (_, ext), names in groups.items():
            clip = Clip(names[0], os.path.join(root, names[0]))
            if ext in SEQUENCE_EXTS:
                clip.frames = len(names)
            elif ext == ".mxf":
                clip.frames, clip.incomplete = mxf_info(clip.path)
            clips.append(clip)
    return clips, errors, skipped


def bins_under(paths: List[str], selected: List[str], excluded: List[str]) -> List[str]:
    """Bin paths at or below the selected ones, leaving out excluded names (TX, Audio) and their contents."""
    excluded = {e.lower() for e in excluded}
    out = []
    for p in paths:
        for s in selected:
            if p == s or p.startswith(s + "/"):
                names = [s.rsplit("/", 1)[-1]] + p[len(s):].split("/")[1:]
                if not any(n.lower() in excluded for n in names):
                    out.append(p)
                    break
    return out


def check_files(disk: List[Clip], clips: List[Clip], exts=None) -> Tuple[List[Result], int]:
    """Two-way check of raw files on the drive against raw clips in bins, matched by file name.

    Returns (results, number of bin clips ignored because they are not a raw file type).
    Names rather than full paths are compared, so a backup drive works too.
    """
    exts = {e.lower() for e in (exts or DEFAULT_RAW_EXTS)}
    on_disk: Dict[Tuple[str, str], List[Clip]] = {}
    in_bins: Dict[Tuple[str, str], List[Clip]] = {}
    ignored = 0
    for c in disk:
        on_disk.setdefault(media_key(c.path), []).append(c)
    for c in clips:
        if not c.path:  # timelines, generators
            continue
        key = media_key(c.path)
        if key[1] in exts:
            in_bins.setdefault(key, []).append(c)
        else:
            ignored += 1

    results: List[Result] = []
    for key in set(on_disk) | set(in_bins):
        files, found = on_disk.get(key, []), in_bins.get(key, [])
        name = key[0] + key[1]
        if not found:
            results += [Result(NOT_IMPORTED, name, disk=d) for d in files]
            continue
        if not files:
            results += [Result(NOT_ON_DRIVE, name, raw=c) for c in found]
            continue
        res = Result(OK, name, raw=found[0], disk=files[0])
        if len(files) > 1 or len(found) > 1:
            res.status = AMBIGUOUS if len(files) > len(found) else CHECK
            res.warnings.append("%d files on drive, %d clips in bins share this name" % (len(files), len(found)))
        elif files[0].frames is not None and found[0].frames is not None:
            res.delta = files[0].frames - found[0].frames
            if res.delta:
                res.status = MISMATCH
                res.warnings.append("frame count on drive differs from the clip in the bin")
        results.append(res)
    for r in results:
        if r.disk and r.disk.incomplete:
            r.warnings.append("file on drive looks cut short, copy it again")
            if r.status != NOT_IMPORTED:
                r.status = MISMATCH
    return sort_results(results), ignored


def count_sequence(path: str) -> Optional[int]:
    """Count the frame files on disk for an image-sequence clip path; None if unreadable."""
    key = media_key(path)
    try:
        names = os.listdir(os.path.dirname(path))
    except OSError:
        return None
    return sum(1 for f in names if not f.startswith(".") and media_key(f) == key) or None


def probe_frames(path: str) -> Optional[int]:
    """Count video packets with ffprobe; None if unavailable/unreadable."""
    ffprobe = shutil.which("ffprobe") or "/opt/homebrew/bin/ffprobe"
    if not path or not os.path.exists(path) or not os.path.exists(ffprobe):
        return None
    try:
        out = subprocess.run(
            [ffprobe, "-v", "error", "-count_packets", "-select_streams", "v:0",
             "-show_entries", "stream=nb_read_packets", "-of", "csv=p=0", path],
            capture_output=True, text=True, timeout=300,
        ).stdout.strip().split(",")[0]
        return int(out) if out.isdigit() else None
    except Exception:
        return None


def deep_check(results: List[Result]) -> None:
    """Fill *_probe for mismatches only."""
    for r in results:
        if r.status == MISMATCH and r.raw and r.transcode:
            is_sequence = media_key(r.raw.path)[1] in SEQUENCE_EXTS
            r.raw_probe = (count_sequence if is_sequence else probe_frames)(r.raw.path)
            r.transcode_probe = probe_frames(r.transcode.path)


def summary(results: List[Result]) -> str:
    counts: Dict[str, int] = {}
    for r in results:
        counts[r.status] = counts.get(r.status, 0) + 1
    order = (OK, CHECK, MISMATCH, MISSING, NOT_IMPORTED, NOT_ON_DRIVE, AMBIGUOUS, ORPHAN)
    return " / ".join("%d %s" % (counts[s], s) for s in order if s in counts) or "no clips"


def total_frames(clips: List[Clip]) -> Tuple[int, int]:
    """(frames in all these clips, number of clips with no frame count). Timelines are left out."""
    frames = [c.frames for c in clips if c.path]
    return sum(f for f in frames if f is not None), sum(1 for f in frames if f is None)


def _not_counted(n: int) -> str:
    return "%d clips not counted" % n if n else ""


def totals_text(*groups: Tuple[str, List[Clip]]) -> str:
    """'Total frames: Transcode 85496, RAW 85496' from (label, clips) pairs."""
    parts = []
    for label, clips in groups:
        total, unknown = total_frames(clips)
        parts.append("%s %d" % (label, total) + (" (%s)" % _not_counted(unknown) if unknown else ""))
    return "Total frames: " + ", ".join(parts)


def csv_name(label: str, when=None, kind="framecheck") -> str:
    """framecheck_<day>_<date>_<time>.csv, so earlier reports are never overwritten."""
    label = re.sub(r"[^A-Za-z0-9+-]+", "-", label).strip("-") or "report"
    when = when or datetime.datetime.now()
    return "%s_%s_%s.csv" % (kind, label, when.strftime("%Y-%m-%d_%H%M%S"))


def write_file_csv(results: List[Result], path: str, totals=None) -> None:
    """`totals` is (raw clips in bins, clips on drive)."""
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["status", "name", "bin", "bin_file", "bin_frames", "drive_file", "drive_frames", "delta", "warnings"])
        for r in results:
            w.writerow([
                r.status, r.stem,
                r.raw.bin if r.raw else "", r.raw.path if r.raw else "", r.raw.frames if r.raw else "",
                r.disk.path if r.disk else "", r.disk.frames if r.disk else "",
                "" if r.delta is None else r.delta,
                "; ".join(r.warnings),
            ])
        if totals:
            (a, skip_a), (b, skip_b) = (total_frames(t) for t in totals)
            w.writerow(["TOTAL", "", "", "", a, "", b, "" if skip_a or skip_b else b - a,
                        _not_counted(skip_a + skip_b)])


def write_csv(results: List[Result], path: str, totals=None) -> None:
    """`totals` is (raw clips, transcode clips)."""
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["status", "stem", "raw_bin", "raw_file", "raw_frames", "transcode_file",
                    "transcode_frames", "delta", "raw_probe", "transcode_probe", "warnings"])
        for r in results:
            w.writerow([
                r.status, r.stem,
                r.raw.bin if r.raw else "", r.raw.path if r.raw else "", r.raw.frames if r.raw else "",
                r.transcode.path if r.transcode else "", r.transcode.frames if r.transcode else "",
                "" if r.delta is None else r.delta,
                "" if r.raw_probe is None else r.raw_probe,
                "" if r.transcode_probe is None else r.transcode_probe,
                "; ".join(r.warnings),
            ])
        if totals:
            (a, skip_a), (b, skip_b) = (total_frames(t) for t in totals)
            w.writerow(["TOTAL", "", "", "", a, "", b, "" if skip_a or skip_b else b - a, "", "",
                        _not_counted(skip_a + skip_b)])
