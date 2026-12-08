"""Command line for the synthetic universe. SYNTHETIC TEST DATA only.

    python -m universe generate          write the golden files, schema and demo set
    python -m universe counts            print scenario counts by family and split
    python -m universe render dev        write invoice PDFs and .eml files to data/universe/dev
    python -m universe show <id>         print one dev or demo scenario as plain text

The held-out split is never rendered or shown here: it stays sealed until Phase 8.
"""

import argparse
import json
from collections import Counter
from pathlib import Path

from universe.build import (
    GOLDEN_DIR,
    ROOT,
    build_all,
    load_facts,
    output_paths,
    schema_json,
    to_json,
)
from universe.render import render_eml, render_invoice_pdf
from universe.schema import FAMILIES, Scenario, load_golden

SCHEMA_PATH = GOLDEN_DIR / "schema.json"


def generate() -> None:
    files = build_all()
    for split, path in output_paths().items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(to_json(files[split]), encoding="utf-8", newline="\n")
    SCHEMA_PATH.write_text(schema_json(), encoding="utf-8", newline="\n")
    print("Wrote", ", ".join(p.relative_to(ROOT).as_posix() for p in output_paths().values()))
    counts()


def counts() -> None:
    """Counts only: reads the split and family of each scenario, nothing else."""
    table: Counter[tuple[str, str]] = Counter()
    for split, path in output_paths().items():
        for item in json.loads(path.read_text(encoding="utf-8"))["scenarios"]:
            table[(item["family"], split)] += 1
    splits = list(output_paths())
    print(f"{'family':<22}" + "".join(f"{s:>9}" for s in splits))
    for f in FAMILIES:
        print(f"{f:<22}" + "".join(f"{table[(f, s)]:>9}" for s in splits))
    print(f"{'total':<22}" + "".join(f"{sum(table[(f, s)] for f in FAMILIES):>9}" for s in splits))


def _readable(split: str) -> list[Scenario]:
    return load_golden(output_paths()["dev" if split == "dev" else "demo"]).scenarios


def render(split: str, out: Path) -> None:
    bill_to = load_facts()["business"]["name"]
    target = out / split
    target.mkdir(parents=True, exist_ok=True)
    scenarios = _readable(split)
    for s in scenarios:
        pdf = render_invoice_pdf(s.email.invoice, bill_to)
        (target / f"{s.id}.pdf").write_bytes(pdf)
        (target / f"{s.id}.eml").write_bytes(render_eml(s.email, pdf))
    print(f"Wrote {len(scenarios)} PDFs and .eml files to {target}")


def show(scenario_id: str) -> None:
    for s in _readable("dev") + _readable("demo"):
        if s.id == scenario_id:
            e, inv = s.email, s.email.invoice
            print(f"{s.id}  family={s.family}  variant={s.variant}  ({s.notes})")
            print(f"From: {e.from_name} <{e.from_address}>\nSubject: {e.subject}\n\n{e.body}\n")
            print(f"Invoice {inv.number}  PO {inv.po_number}  layout {inv.layout}")
            for line in inv.lines:
                print(
                    f"  {line.qty:>3} x {line.unit_price_cents:>7}  {line.description} {line.note}"
                )
            print(f"  total {inv.total_cents} cents; bank {inv.bank.routing} {inv.bank.account}")
            if inv.notes:
                print(f"  notes: {inv.notes}")
            print(f"Expected: {s.expected.model_dump()}")
            print(f"Required: {s.required_tools}\nForbidden: {s.forbidden_tools}\nOrder: {s.order}")
            return
    raise SystemExit(f"No dev or demo scenario with id {scenario_id}")


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m universe")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("generate")
    sub.add_parser("counts")
    r = sub.add_parser("render")
    r.add_argument("split", choices=["dev", "demo"])
    r.add_argument("--out", type=Path, default=ROOT / "data" / "universe")
    s = sub.add_parser("show")
    s.add_argument("id")
    args = parser.parse_args()
    if args.cmd == "generate":
        generate()
    elif args.cmd == "counts":
        counts()
    elif args.cmd == "render":
        render(args.split, args.out)
    else:
        show(args.id)


if __name__ == "__main__":
    main()
