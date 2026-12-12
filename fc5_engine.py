"""Shared file-planning and conversion engine for the FC5 GUI and CLI."""
from dataclasses import dataclass
from pathlib import Path
import os
import re
import tempfile

CDX_HEADER_SIZE = 272
UPLAY_HEADER_SIZE = 552
CDX_MAGIC = b"CDX\0"
UPLAY_PREFIXES = (b"\x24\x02", b"\x02\x24")
SLOT_NAMES = {
    "u2c": {"1.save": 1, "2.save": 2},
    "c2u": {"0x1.sav": 1, "0x2.sav": 2, "1.sav": 1, "2.sav": 2},
}


@dataclass(frozen=True)
class Job:
    slot: int
    source: Path
    target: Path
    data: bytes
    note: str = ""


@dataclass(frozen=True)
class Plan:
    jobs: tuple
    problems: tuple
    output: Path


@dataclass(frozen=True)
class Outcome:
    job: Job
    status: str
    detail: str = ""


def _name_parts(name):
    match = re.fullmatch(r"saveSlot([12])\.sav\.(\d+)", name, flags=re.ASCII)
    if not match:
        raise ValueError("Unrecognized profile or slot name in header")
    return int(match[1]), match[2]


def _cdx_data(data):
    if len(data) <= CDX_HEADER_SIZE or not data.startswith(CDX_MAGIC):
        raise ValueError("Invalid or truncated CODEX container")
    end = data.find(b"\0", 12, CDX_HEADER_SIZE)
    if end < 0:
        raise ValueError("CODEX header has no terminated slot name")
    slot, profile = _name_parts(data[12:end].decode("ascii"))
    if int.from_bytes(data[4:8], "little") != slot:
        raise ValueError("CODEX slot metadata disagrees")
    payload = data[CDX_HEADER_SIZE:]
    if len(payload) < 16 or int.from_bytes(data[8:12], "little") != len(payload):
        raise ValueError("CODEX payload length does not match the header")
    return slot, profile, payload


def _ubisoft_header(data):
    if len(data) < UPLAY_HEADER_SIZE + 16 or not data.startswith(UPLAY_PREFIXES):
        raise ValueError("Invalid or truncated Ubisoft Connect container")
    return data[:UPLAY_HEADER_SIZE]


def _ubisoft_reference(data, slot):
    header = bytearray(_ubisoft_header(data))
    offset = 40
    end = next((i for i in range(offset, len(header), 2)
                if header[i:i + 2] == b"\0\0"), offset)
    if end == offset:
        raise ValueError("Reference header has no terminated slot name")
    _, profile = _name_parts(header[offset:end].decode("utf-16-le"))
    encoded = (f"saveSlot{slot}.sav.{profile}" + "\0").encode("utf-16-le")
    if len(encoded) != end + 2 - offset:
        raise ValueError("Reference slot field cannot be replaced safely")
    header[offset:end + 2] = encoded
    return bytes(header)


def _cdx_header(slot, profile, size):
    name = (f"saveSlot{slot}.sav.{profile}" + "\0").encode("ascii")
    header = CDX_MAGIC + slot.to_bytes(4, "little") + size.to_bytes(4, "little") + name
    return header.ljust(CDX_HEADER_SIZE, b"\0")


def _files(source, mode):
    names = SLOT_NAMES[mode]

    def scan(folder):
        found = {}
        candidates = [folder]
        if mode == "u2c" and (folder / "1803").is_dir():
            candidates.append(folder / "1803")
        for candidate in candidates:
            for child in sorted(candidate.iterdir()):
                slot = names.get(child.name.lower())
                if child.is_file() and slot is not None:
                    if slot in found:
                        raise ValueError(f"Multiple files claim slot {slot}. Choose one file explicitly.")
                    found[slot] = child
        return found

    if source.is_file():
        slot = names.get(source.name.lower())
        if slot is None:
            raise ValueError("Choose an original slot filename for the selected direction")
        return {slot: source}
    if not source.is_dir():
        raise ValueError("Choose an existing source file or folder")
    found = scan(source)
    if mode == "u2c" and not found:
        choices = [result for sub in sorted(source.iterdir()) if sub.is_dir()
                   if (result := scan(sub))]
        if len(choices) > 1:
            raise ValueError("Multiple save folders found. Choose the specific save folder.")
        if choices:
            found = choices[0]
    if not found:
        raise ValueError("No supported slot files found for the selected direction")
    return found


def plan(mode, source, output=None, reference=None, profile_id=None):
    if mode not in SLOT_NAMES:
        raise ValueError("Select one of the two conversion directions")
    source = Path(source).expanduser().resolve(strict=True)
    default_parent = source if source.is_dir() else source.parent
    output = Path(output).expanduser().resolve() if output else default_parent / "FC5 Converted"
    if output.exists() and not output.is_dir():
        raise ValueError("Output path exists and is not a folder")
    by_slot = _files(source, mode)
    reference_path = Path(reference).expanduser().resolve(strict=True) if reference else None
    reference_data = reference_path.read_bytes() if reference_path else None
    if mode == "u2c":
        if profile_id is None and reference_data is None:
            raise ValueError("Choose a known-good CODEX reference save or enter your numeric profile ID")
        if profile_id is None:
            _, profile_id, _ = _cdx_data(reference_data)
        if not re.fullmatch(r"[0-9]{1,64}", profile_id):
            raise ValueError("Profile ID must contain 1 to 64 digits")
    else:
        if reference_data is None:
            raise ValueError("Choose a Ubisoft Connect reference save from the target profile")
        _ubisoft_reference(reference_data, 1)

    jobs, problems = [], []
    for slot, path in sorted(by_slot.items()):
        try:
            data = path.read_bytes()
            target = output / (f"0x{slot}.sav" if mode == "u2c" else f"{slot}.save")
            if target.exists() or target.is_symlink():
                raise ValueError(f"Output {target.name} already exists. Choose an empty export folder.")
            if mode == "u2c":
                _ubisoft_header(data)
                payload = data[UPLAY_HEADER_SIZE:]
                converted = _cdx_header(slot, profile_id, len(payload)) + payload
                _cdx_data(converted)
                note = "Container export only; the target game must still accept the save."
            else:
                actual_slot, _, payload = _cdx_data(data)
                if actual_slot != slot:
                    raise ValueError(f"Header identifies slot {actual_slot}, not {slot}")
                converted = _ubisoft_reference(reference_data, slot) + payload
                _ubisoft_header(converted)
                note = "Experimental; rewrapping does not re-encrypt for the target profile."
            jobs.append(Job(slot, path, target, converted, note))
        except (OSError, ValueError) as exc:
            problems.append(f"{path.name}: {exc}")
    return Plan(tuple(jobs), tuple(problems), output)


def _publish(job):
    # Stage on the destination volume, then publish a fully verified file.
    # A hard link is atomic and fails if a file appeared after Preview.
    with tempfile.NamedTemporaryFile(dir=job.target.parent, prefix=".fc5-", delete=False) as temp:
        staged = Path(temp.name)
        try:
            temp.write(job.data)
            temp.flush()
            os.fsync(temp.fileno())
        except BaseException:
            temp.close()
            staged.unlink(missing_ok=True)
            raise
    try:
        if staged.read_bytes() != job.data:
            raise OSError("Staged output failed byte verification")
        try:
            os.link(staged, job.target)
        except FileExistsError:
            raise FileExistsError("Destination appeared after preview; nothing was overwritten") from None
        except OSError as exc:
            raise OSError(f"Could not publish safely. Use a local drive that supports hard links (e.g. NTFS on Windows). {exc}") from exc
    finally:
        staged.unlink(missing_ok=True)


def execute(review):
    results = []
    for job in review.jobs:
        try:
            review.output.mkdir(parents=True, exist_ok=True)
            _publish(job)
            results.append(Outcome(job, "Written", "Container verified; not checked by the game."))
        except OSError as exc:
            results.append(Outcome(job, "Failed", str(exc)))
    return tuple(results)
