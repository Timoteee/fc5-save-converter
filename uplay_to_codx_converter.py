"""Command-line interface for Far Cry 5 save container export."""
import argparse

from fc5_engine import plan, execute


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("u2c", "c2u"), default="u2c")
    parser.add_argument("--replacement", "-r", required=True, help="Source save file or folder")
    parser.add_argument("--reference", "-ref", help="Known-good save from the destination profile")
    parser.add_argument("--profile-id", help="Explicit numeric target profile ID for u2c")
    parser.add_argument("--output", "--save-dir", "-d", help="Export folder; never overwrites existing files")
    parser.add_argument("--dry-run", action="store_true", help="Validate and list planned writes without writing")
    args = parser.parse_args(argv)
    try:
        review = plan(args.mode, args.replacement, args.output, args.reference, args.profile_id)
    except (OSError, ValueError) as exc:
        print(f"Cannot prepare conversion: {exc}")
        return 2
    for job in review.jobs:
        print(f"Slot {job.slot}: {job.source} -> {job.target} ({len(job.data)} bytes)")
        print(f"  {job.note}")
    for problem in review.problems:
        print(f"Skipped: {problem}")
    if not review.jobs:
        print("No files ready. Nothing written.")
        return 2
    if args.dry_run:
        print("Preview only. No files written.")
        return 1 if review.problems else 0
    results = execute(review)
    for item in results:
        print(f"{item.status}: {item.job.target} ({item.detail})")
    written = sum(item.status == "Written" for item in results)
    print(f"{written} written; {len(results) - written} failed; {len(review.problems)} skipped.")
    return 0 if written == len(results) and not review.problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
