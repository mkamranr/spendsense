"""Regenerate sample-statements/ from the test fixtures (developer tool; run from backend/'s venv):
    cd backend && python ../scripts/make_samples.py
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "backend"))
from tests import fixtures as f  # noqa: E402

out = pathlib.Path(__file__).resolve().parents[1] / "sample-statements"
out.mkdir(exist_ok=True)
(out / "adcb_touchpoints_nov2025.pdf").write_bytes(f.aed_pdf())
(out / "adcb_touchpoints_nov2025_scanned.pdf").write_bytes(f.scanned_pdf())
(out / "enbd_skywards_nov2025.xlsx").write_bytes(f.aed_xlsx())
(out / "meezan_titanium_nov2025.csv").write_text(f.PKR_CSV)
(out / "adcb_mixed_merchants_nov2025.csv").write_bytes(f.mixed_csv())
# Password-protected, as banks email them. The password is "demo1234" (see the README).
(out / "fab_cashback_oct2025_protected.pdf").write_bytes(f.locked_pdf("demo1234", lines=f.FAB_PDF_LINES))
for (card, month), rows in f.ANALYTICS_STATEMENTS.items():
    (out / f"card{card}_{month}.csv").write_bytes(f.statement_csv(rows))
print("wrote", sorted(p.name for p in out.iterdir()))
