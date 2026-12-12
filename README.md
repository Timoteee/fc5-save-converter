# Far Cry 5 Save Converter

A local desktop and command-line tool that previews and exports Far Cry 5 save containers for supported slot names. **It preserves your original files and refuses to overwrite existing exports.** This tool does not decrypt or re-encrypt save bodies, install game files, or confirm that the game will load an export.

## Windows desktop app

Run `python fc5_gui.py` with Python 3.9+ and Tkinter installed, or download the Windows executable from a successful **Check and package** run on the [Actions tab](../../actions). GitHub may require you to sign in to download artifacts. The executable is not commercially signed.

1. Pick the direction and choose an original save file or folder. Supported slots: `1.save` and `2.save`, or `0x1.sav` and `0x2.sav` (also `1.sav` and `2.sav`).
2. Choose a known-good reference from the destination profile. For Ubisoft Connect → CODEX only, you can enter your numeric target profile ID instead.
3. Click **Preview**. The app lists valid slots, destinations and skipped files without writing anything.
4. Click **Convert to export folder**. Use an empty folder on a local drive (NTFS on Windows) or leave it blank for **FC5 Converted** beside the source files. Do not export into active game saves.

## Compatibility

| Direction | Container processing | Confirmed in-game by this revision |
| --- | --- | --- |
| Ubisoft Connect → CODEX | Wraps the existing payload; synthetic fixtures pass | Not tested |
| CODEX → Ubisoft Connect | Experimental rewrap from a reference header; synthetic fixtures pass | Not tested. It does not change the payload encryption or guarantee account compatibility. |

If the game rejects an export, keep your originals and do not replace working saves. The tool does not verify or change the game’s account settings.

## Command line

```bat
python uplay_to_codx_converter.py --mode u2c --replacement "C:\saves\1803" --reference "C:\target-reference\0x1.sav" --dry-run
python uplay_to_codx_converter.py --mode c2u --replacement "C:\saves\0x1.sav" --reference "C:\target-reference\1.save" --output "C:\exports\Far Cry 5"
```

`--save-dir` remains an alias for `--output`; it no longer infers a destination profile or defaults to a live game folder. Remove `--dry-run` after reviewing the plan. Exit codes: `0` all ready/written, `1` at least one failure or skipped slot in a multi-file operation, `2` no usable plan.

Published outputs are staged on the destination drive, byte-verified and atomically created without replacing any existing file. Existing saves therefore do not need a backup made by the converter. Conversion results are per file; one slot may export even if another is rejected.

## Develop

```sh
python -m unittest discover -s tests -v
python fc5_gui.py
```

Both interfaces call `fc5_engine.py`. Tests use synthetic bytes only; please do not attach actual saves or profile IDs to public issues. See [LICENSE](LICENSE).
