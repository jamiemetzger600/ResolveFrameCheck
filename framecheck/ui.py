"""Fusion UIManager window: pick bins, run the check, view/export results."""
import json
import os

from . import core, resolve_io, version

CONFIG = os.path.expanduser("~/.resolve_framecheck.json")
COLORS = {core.OK: "#2e7d32", core.CHECK: "#fbc02d", core.NOT_IMPORTED: "#d81b60", core.NOT_ON_DRIVE: "#00838f", core.MISMATCH: "#c62828", core.MISSING: "#ef6c00",
          core.AMBIGUOUS: "#6a1b9a", core.ORPHAN: "#1565c0"}


def _load():
    try:
        with open(CONFIG) as f:
            return json.load(f)
    except Exception:
        return {}


def _save(cfg):
    try:
        with open(CONFIG, "w") as f:
            json.dump(cfg, f)
    except Exception:
        pass


def run(resolve, fusion, bmd):
    project = resolve.GetProjectManager().GetCurrentProject()
    if not project:
        print("No project open")
        return
    bins = resolve_io.list_bins(project)
    names = [b[0] for b in bins]
    cfg = _load()

    ui = fusion.UIManager
    disp = bmd.UIDispatcher(ui)
    win = disp.AddWindow({"ID": "FC", "WindowTitle": "Raw vs Transcode Frame Check  " + version(),
                          "Geometry": [200, 200, 900, 780]}, ui.VGroup([
        ui.HGroup({"Weight": 0}, [
            ui.VGroup({"Weight": 1}, [
                ui.Label({"Text": "Select a Day bin (or raw bins) - cmd/shift-click for several", "Weight": 0}),
                ui.Tree({"ID": "RawTree", "SelectionMode": "ExtendedSelection", "HeaderHidden": True, "MinimumSize": [300, 160]}),
            ]),
            ui.VGroup({"Weight": 1}, [
                ui.Label({"Text": "Transcode bin name", "Weight": 0}),
                ui.LineEdit({"ID": "TxName", "Text": cfg.get("tx_name", "TX"), "Weight": 0}),
                ui.Label({"Text": "Ignore bins named (comma separated)", "Weight": 0}),
                ui.LineEdit({"ID": "Skip", "Text": cfg.get("skip", "Audio"), "Weight": 0}),
                ui.Label({"Text": "Ignore transcode suffixes (comma separated)", "Weight": 0}),
                ui.LineEdit({"ID": "Suffixes", "Text": ",".join(cfg.get("suffixes", core.DEFAULT_SUFFIXES)), "Weight": 0}),
                ui.Label({"Text": "Camera Original folder on the drive (File Check only)", "Weight": 0}),
                ui.HGroup({"Weight": 0}, [ui.LineEdit({"ID": "CardDir", "Text": cfg.get("card_dir", ""), "Weight": 1}),
                                          ui.Button({"ID": "Browse", "Text": "Browse", "Weight": 0})]),
                ui.Label({"Text": "Raw file types to look for", "Weight": 0}),
                ui.LineEdit({"ID": "RawExts", "Text": ",".join(cfg.get("raw_exts", core.DEFAULT_RAW_EXTS)), "Weight": 0}),
                ui.Label({"Text": "Skip folders containing", "Weight": 0}),
                ui.LineEdit({"ID": "SkipDirs", "Text": ",".join(cfg.get("skip_dirs", core.DEFAULT_IGNORE_DIRS)), "Weight": 0}),
                ui.CheckBox({"ID": "Sub", "Text": "Include sub-bins", "Checked": cfg.get("sub", True), "Weight": 0}),
                ui.CheckBox({"ID": "Deep", "Text": "Deep check on mismatches (ffprobe / count frame files)", "Checked": cfg.get("deep", False), "Weight": 0}),
                ui.HGroup({"Weight": 0}, [ui.Button({"ID": "Run", "Text": "Frame Check"}),
                                          ui.Button({"ID": "Files", "Text": "File Check"}),
                                          ui.Button({"ID": "Csv", "Text": "Export CSV"}),
                                          ui.Button({"ID": "Flag", "Text": "Flag problems Red"})]),
            ]),
        ]),
        ui.Label({"ID": "Sum", "Text": "", "Weight": 0, "Alignment": {"AlignHCenter": True}}),
        ui.Tree({"ID": "Out", "Weight": 1, "SortingEnabled": False}),
    ]))
    itm = win.GetItems()

    for n in names:
        row = itm["RawTree"].NewItem()
        row.Text[0] = n
        itm["RawTree"].AddTopLevelItem(row)
    rawtree_items = [itm["RawTree"].TopLevelItem(i) for i in range(len(names))]
    # Preselect the day you're sitting in: current bin's TX + sibling raw bins.
    tx0 = cfg.get("tx_name", "TX").lower()
    skip0 = [x.strip().lower() for x in cfg.get("skip", "Audio").split(",")]
    cur = project.GetMediaPool().GetCurrentFolder()
    cur_name = cur.GetName() if cur else None
    day = None
    for p, f in bins:
        if f.GetName() == cur_name and any(c.GetName().lower() == tx0 for c in f.GetSubFolderList() or []):
            day = p
        elif p.endswith("/" + cur_name if cur_name else "\0") and day is None:
            parent = p.rsplit("/", 1)[0]
            pf = dict(bins)[parent]
            if any(c.GetName().lower() == tx0 for c in pf.GetSubFolderList() or []):
                day = parent
    if day:
        rawtree_items[names.index(day)].Selected = True

    frame_cols = ["Status", "Name", "Raw frames", "Transcode frames", "Delta", "Deep raw/tc", "Notes"]
    file_cols = ["Status", "File name", "Frames in bin", "Frames on drive", "Delta", "", "Notes"]

    def set_header(cols):
        hdr = itm["Out"].NewItem()
        for i, c in enumerate(cols):
            hdr.Text[i] = c
        itm["Out"].SetHeaderItem(hdr)

    itm["Out"].ColumnCount = len(frame_cols)
    set_header(frame_cols)
    state = {"results": [], "folders": []}

    def selected_bins():
        return [names[i] for i, it in enumerate(rawtree_items) if it.Selected]

    def settings():
        """Read the form and remember it for next time."""
        cfg.update({
            "tx_name": itm["TxName"].Text.strip(),
            "skip": itm["Skip"].Text,
            "suffixes": [s.strip() for s in itm["Suffixes"].Text.split(",") if s.strip()],
            "sub": itm["Sub"].Checked,
            "deep": itm["Deep"].Checked,
            "raw_exts": ["." + x.strip().lstrip(".").lower() for x in itm["RawExts"].Text.split(",") if x.strip(" .")],
            "skip_dirs": [x.strip() for x in itm["SkipDirs"].Text.split(",") if x.strip()],
            "card_dir": itm["CardDir"].Text.strip(),
        })
        _save(cfg)
        return cfg

    def clear():
        """Drop the previous run so a failed one can't be exported or flagged as current."""
        state["results"], state["folders"], state["totals"] = [], [], None
        itm["Out"].Clear()

    def show(res, cols):
        set_header(cols)
        for r in res:
            row = itm["Out"].NewItem()
            probes = (r.raw_probe, r.transcode_probe)
            probe = "" if probes == (None, None) else " / ".join("-" if p is None else str(p) for p in probes)
            right = r.disk if cols is file_cols else r.transcode
            frames = [c.frames if c and c.frames is not None else "" for c in (r.raw, right)]
            vals = [r.status, r.stem, frames[0], frames[1],
                    "" if r.delta is None else "%+d" % r.delta, probe, "; ".join(r.warnings)]
            for i, v in enumerate(vals):
                row.Text[i] = str(v)
                row.TextColor[i] = {"R": 1, "G": 1, "B": 1, "A": 1} if i else _rgb(COLORS[r.status])
            itm["Out"].AddTopLevelItem(row)
        for i in range(len(cols)):
            itm["Out"].ColumnWidth[i] = 150 if i != 1 else 220

    def on_files(ev):
        opts = settings()
        clear()
        card = os.path.expanduser(itm["CardDir"].Text.strip().strip("'\""))
        skip = [x.strip() for x in opts["skip"].split(",") if x.strip()]
        sel = selected_bins()
        paths = core.bins_under(names, sel, skip + [opts["tx_name"]])
        if not paths:
            itm["Sum"].Text = "Select the Day bin (or raw bins) to check"
            return
        if not card:
            itm["Sum"].Text = "Choose the Camera Original folder first"
            return
        if not os.path.isdir(card):
            itm["Sum"].Text = "Folder not found: " + card
            return
        itm["Sum"].Text = "Scanning " + card + " ..."
        disk, errors, skipped = core.scan_media(card, opts["raw_exts"], opts["skip_dirs"])
        if not disk:
            itm["Sum"].Text = "NO raw files found - check the folder and file types"
            return
        folders = dict(bins)
        clips = [c for p in paths for c in resolve_io.clips_in(folders[p], p, False)]
        res, ignored = core.check_files(disk, clips, opts["raw_exts"])
        state["results"], state["folders"] = res, [folders[p] for p in paths]
        state["mode"] = "file"
        state["label"] = "+".join(s.rsplit("/", 1)[-1] for s in sel)
        show(res, file_cols)
        raw_clips = [c for c in clips if c.path and core.media_key(c.path)[1] in opts["raw_exts"]]
        state["totals"] = (raw_clips, disk)
        note = "%s   |   %s   |   %d raw clips on drive" % (
            core.totals_text(("in bins", raw_clips), ("on drive", disk)), core.summary(res), len(disk))
        if ignored:
            note += "   |   %d other bin clips ignored" % ignored
        if skipped:
            note += "   |   Skipped: " + ", ".join(sorted(set(skipped)))
        if errors:
            note += "   |   %d folders could NOT be read" % len(errors)
        itm["Sum"].Text = note

    def on_run(ev):
        tx_name = itm["TxName"].Text.strip()
        skip = [x.strip().lower() for x in itm["Skip"].Text.split(",") if x.strip()]
        sel = selected_bins()
        suffixes = [s.strip() for s in itm["Suffixes"].Text.split(",") if s.strip()]
        sub = itm["Sub"].Checked
        settings()
        clear()
        folders = dict(bins)

        def base(n):
            return n.rsplit("/", 1)[-1].lower()

        def child_paths(n):
            return [n + "/" + c.GetName() for c in folders[n].GetSubFolderList() or []]

        # Groups of (raw bin paths, tx bin path). A selected "Day" bin is one that contains a TX child.
        groups, claimed = [], set()
        for n in sel:
            kids = child_paths(n)
            tx = [k for k in kids if base(k) == tx_name.lower()]
            if tx:
                raws_ = [k for k in kids if k != tx[0] and base(k) not in skip]
                groups.append((raws_, tx[0]))
                claimed.update(kids + [n])
        rest = [n for n in sel if n not in claimed]
        if rest:  # manual mode: one TX bin + its raw bins selected directly
            tx_sel = [n for n in rest if base(n) == tx_name.lower()]
            if len(tx_sel) != 1:
                itm["Sum"].Text = "Select a Day bin, or exactly one '%s' bin plus raw bins (found %d)" % (tx_name, len(tx_sel))
                return
            groups.append(([n for n in rest if n != tx_sel[0] and base(n) not in skip], tx_sel[0]))
        if not groups or not any(g[0] for g in groups):
            itm["Sum"].Text = "Select a Day bin (containing a '%s' bin)" % tx_name
            return
        res, flag_folders, all_raws, all_tcs = [], [], [], []
        for raw_sel, tc_name in groups:
            raws = []
            for n in raw_sel:
                raws += resolve_io.clips_in(folders[n], n, sub)
            tcs = resolve_io.clips_in(folders[tc_name], tc_name, sub)
            res += core.compare(raws, tcs, suffixes)
            all_raws += raws
            all_tcs += tcs
            flag_folders += [folders[n] for n in raw_sel] + [folders[tc_name]]
        res = core.sort_results(res)
        if itm["Deep"].Checked:
            itm["Sum"].Text = "Running ffprobe..."
            core.deep_check(res)
        state["results"], state["folders"] = res, flag_folders
        state["mode"] = "frame"
        state["label"] = "+".join(os.path.basename(t.rsplit("/", 1)[0]) for _, t in groups)
        show(res, frame_cols)
        state["totals"] = (all_raws, all_tcs)
        itm["Sum"].Text = "%s   |   %s" % (
            core.totals_text(("Transcode", all_tcs), ("RAW", all_raws)), core.summary(res))

    def on_csv(ev):
        if state["results"]:
            files = state["mode"] == "file"
            name = core.csv_name(state["label"], kind="filecheck" if files else "framecheck")
            path = os.path.join(os.path.expanduser("~/Desktop"), name)
            (core.write_file_csv if files else core.write_csv)(state["results"], path, state["totals"])
            itm["Sum"].Text = "Saved " + path

    def on_flag(ev):
        bad = {c.path for r in state["results"] if r.status in core.PROBLEMS
               for c in (r.raw, r.transcode) if c}
        n = resolve_io.flag_clips(state["folders"], bad)
        itm["Sum"].Text = "Flagged %d clips Red" % n

    def on_browse(ev):
        try:
            path = fusion.RequestDir(itm["CardDir"].Text)
        except Exception:
            itm["Sum"].Text = "No folder picker here - paste the folder path instead"
            return
        if path:
            itm["CardDir"].Text = str(path)
            settings()  # keep the folder even if nothing is run

    win.On.Browse.Clicked = on_browse
    win.On.Run.Clicked = on_run
    win.On.Files.Clicked = on_files
    win.On.Csv.Clicked = on_csv
    win.On.Flag.Clicked = on_flag
    def on_close(ev):
        settings()  # keeps a typed or pasted folder
        disp.ExitLoop()

    win.On.FC.Close = on_close
    win.Show()
    disp.RunLoop()
    win.Hide()


def _rgb(hexstr):
    h = hexstr.lstrip("#")
    return {"R": int(h[0:2], 16) / 255, "G": int(h[2:4], 16) / 255, "B": int(h[4:6], 16) / 255, "A": 1}
