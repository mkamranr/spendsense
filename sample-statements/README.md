# Sample statements

Synthetic statements for trying SpendSense. None of them contain real data.

| File | What it shows |
|---|---|
| `adcb_touchpoints_nov2025.pdf` | Text PDF: two dates per row, a USD purchase, CR credits, printed totals that reconcile |
| `adcb_touchpoints_nov2025_scanned.pdf` | The same statement as an image-only scan, read with OCR. Upload it after the PDF to see duplicate detection |
| `fab_cashback_oct2025_protected.pdf` | Password-protected, the way banks email statements. SpendSense asks for the password on upload: it's **demo1234**. The password is used once and never saved; only the unlocked copy is kept. Its card (FAB Cashback ending 4417) isn't in your cards yet, so SpendSense adds it |
| `enbd_skywards_nov2025.xlsx` | Excel with header rows above the table, debit/credit columns, and one row with an unreadable amount that blocks import until you fix or exclude it |
| `meezan_titanium_nov2025.csv` | Pakistani bank export in PKR: negative purchases, a USD Netflix charge, a refund, a fee and a card payment |
| `adcb_mixed_merchants_nov2025.csv` | 28 typical UAE merchants for testing automatic categorization |
| `cardA_2025-09.csv` … `cardB_2025-11.csv` | Three months on two cards with hand-checked totals (Nov: card A 1,770.00 AED, card B 180.00 AED) |

`scripts/smoke_test.py` uploads these files, plus statements it generates for recent months, and checks the results.
