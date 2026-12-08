"""Realistic sample statements with known expected values, generated in code so
tests never depend on real customer documents."""

import io
from datetime import datetime

# --------------------------------------------------------------- CSV (Pakistan, bank-export style)
# Purchases are negative, payment positive, thousands separators, dd/mm/yyyy, one FX row.
PKR_CSV = """Account Statement - Meezan Bank
Card: **** 7731

Transaction Date,Posting Date,Description,Original Amount,Original Currency,Amount (PKR),Reference
02/11/2025,03/11/2025,IMTIAZ SUPER MARKET KARACHI,,,"-12,450.00",RF001
05/11/2025,05/11/2025,SHELL PETROL STATION DHA,,,"-8,000.00",RF002
09/11/2025,10/11/2025,NETFLIX.COM,15.49,USD,"-4,380.55",RF003
12/11/2025,12/11/2025,FOODPANDA ORDER 99812,,,"-2,310.00",RF004
15/11/2025,15/11/2025,PAYMENT RECEIVED - THANK YOU,,,"50,000.00",RF005
18/11/2025,19/11/2025,DARAZ.PK REFUND,,,"1,200.00",RF006
20/11/2025,20/11/2025,ANNUAL FEE,,,"-3,500.00",RF007
"""
# purchases 12450 + 8000 + 4380.55 + 2310 + fee 3500 = 30640.55 ; refund 1200 → net 29440.55
PKR_NET_SPEND = "29440.55"


def aed_xlsx() -> bytes:
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.append(["Emirates NBD Credit Card Statement"])
    ws.append(["Card ending", "0917"])
    ws.append([])
    ws.append(["Date", "Description", "Debit", "Credit", "Currency"])
    ws.append([datetime(2025, 11, 3), "CARREFOUR CITY CENTRE DEIRA", 245.5, None, "AED"])
    ws.append([datetime(2025, 11, 4), "ADNOC 1234 ABU DHABI", 150, None, "AED"])
    ws.append([datetime(2025, 11, 4), "ADNOC 1234 ABU DHABI", 150, None, "AED"])  # legitimate repeat
    ws.append([datetime(2025, 11, 9), "TALABAT DUBAI", 86.25, None, "AED"])
    ws.append([datetime(2025, 11, 20), "PAYMENT - MOBILE BANKING", None, 2000, "AED"])
    ws.append([datetime(2025, 11, 22), "MAWAQIF PARKING", None, None, "AED"])  # unreadable amount
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


AED_PDF_LINES = [
    "ADCB TouchPoints Platinum Credit Card",
    "Statement Period: 01/11/2025 to 30/11/2025",
    "Card Currency: AED",
    "Opening Balance 1,000.00",
    "",
    "Trans Date Post Date Description Amount",
    "05 Nov 06 Nov CARREFOUR MALL OF EMIRATES 245.50",
    "07 Nov 08 Nov ENOC STATION 1021 DUBAI 120.00",
    "12 Nov 13 Nov AMAZON.COM AMZN.COM/BILL USD 25.00 92.13",
    "15 Nov 15 Nov PAYMENT RECEIVED THANK YOU 1,000.00 CR",
    "21 Nov 22 Nov STARBUCKS DUBAI MALL 28.00",
    "25 Nov 25 Nov NOON.COM REFUND 60.00 CR",
    "",
    "Total Purchases 485.63",
    "Total Credits 1,060.00",
    "Closing Balance 425.63",
]


def _pdf_from_lines(lines: list[str]) -> bytes:
    import pymupdf

    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    y = 60
    for line in lines:
        page.insert_text((40, y), line, fontsize=11, fontname="helv")
        y += 20
    return doc.tobytes()


def aed_pdf() -> bytes:
    return _pdf_from_lines(AED_PDF_LINES)


def scanned_pdf() -> bytes:
    """Same statement as an image-only PDF (what a phone scan produces)."""
    import pymupdf

    src = pymupdf.open(stream=aed_pdf(), filetype="pdf")
    pix = src[0].get_pixmap(dpi=200, colorspace="gray")
    out = pymupdf.open()
    page = out.new_page(width=595, height=842)
    page.insert_image(page.rect, stream=pix.tobytes("jpg", jpg_quality=75))  # phone scans are JPEGs
    return out.tobytes()


def overlap_pdf() -> bytes:
    """A later statement repeating two rows from the AED PDF (overlapping periods)."""
    return _pdf_from_lines(
        [
            "ADCB TouchPoints Platinum Credit Card",
            "Statement Period: 21/11/2025 to 20/12/2025",
            "Card Currency: AED",
            "21 Nov 22 Nov STARBUCKS DUBAI MALL 28.00",
            "25 Nov 25 Nov NOON.COM REFUND 60.00 CR",
            "02 Dec 03 Dec LULU HYPERMARKET 310.75",
        ]
    )


KWD_CSV = """Date,Details,Amount,Currency
2025-11-02,ALSHAYA KUWAIT,12.345,KWD
2025-11-03,XCITE ELECTRONICS,99.500,KWD
"""


# --------------------------------------------------------------- categorization accuracy fixture
# (description, amount, expected category system_key or None for "should stay uncategorized")
MIXED_ROWS = [
    ("ADNOC 1234 ABU DHABI", "150.00", "fuel"),
    ("ADNOC SERVICE STATION 45", "120.00", "fuel"),
    ("ENOC STATION 1021 DUBAI", "95.00", "fuel"),
    ("CARREFOUR MALL OF EMIRATES", "245.50", "grocery"),
    ("LULU HYPERMARKET AL WAHDA", "310.75", "grocery"),
    ("SPINNEYS JUMEIRAH", "88.20", "grocery"),
    ("TALABAT DUBAI AE", "62.00", "food_delivery"),
    ("DELIVEROO REF 88812345", "48.50", "food_delivery"),
    ("STARBUCKS DUBAI MALL", "28.00", "coffee"),
    ("STARBUCKS JLT", "24.00", "coffee"),
    ("AMZN MKTP AE*2K4L91", "199.00", "online_shopping"),
    ("NOON.COM", "89.00", "online_shopping"),
    ("NETFLIX.COM", "56.00", "subscriptions"),
    ("PAYPAL *SPOTIFY P1A2B3", "21.99", "subscriptions"),
    ("CAREEM RIDE", "34.00", "taxi"),
    ("UBER *EATS PENDING", "55.00", "food_delivery"),
    ("UBER *TRIP HELP.UBER.COM", "41.00", "taxi"),
    ("MAWAQIF PARKING", "12.00", "parking"),
    ("ETISALAT BILL PAYMENT", "349.00", "telecom"),
    ("DEWA ONLINE", "612.40", "utilities"),
    ("ADDED ABU DHABI", "300.00", "government"),
    ("VOX CINEMAS MOE", "95.00", "entertainment_events"),
    ("LIFE PHARMACY 12", "64.30", "pharmacy"),
    ("AL SAFADI RESTAURANT JUMEIRAH", "140.00", "restaurants"),
    ("AL SAFADI RESTAURANT BUSINESS BAY", "120.00", "restaurants"),
    ("ZZQX TRADING LLC", "77.00", None),
    ("ANNUAL FEE", "300.00", "bank_charges"),
    ("PAYMENT RECEIVED THANK YOU", "-2500.00", None),
]


def mixed_csv(rows: list[tuple[str, str, str | None]] = MIXED_ROWS, day0: int = 1) -> bytes:
    lines = ["Date,Description,Amount,Currency"]
    for i, (desc, amount, _) in enumerate(rows):
        # Purchases positive, payments negative (card-statement convention).
        lines.append(f"2025-11-{(day0 + i) % 28 + 1:02d},{desc},{amount},AED")
    return ("\n".join(lines) + "\n").encode()


# --------------------------------------------------------------- analytics fixture (known totals)
# Card A (ADCB) and card B (ENBD), AED, Sep–Nov 2025. Negative amounts are credits.
# Hand-computed November figures are asserted in tests/test_analytics.py.
ANALYTICS_STATEMENTS = {
    ("A", "2025-09"): [
        ("2025-09-03", "CARREFOUR CITY CENTRE", "200.00"), ("2025-09-06", "TALABAT DUBAI", "100.00"),
        ("2025-09-10", "ADNOC 1234 ABU DHABI", "100.00"), ("2025-09-15", "NETFLIX.COM", "50.00"),
    ],
    ("A", "2025-10"): [
        ("2025-10-03", "CARREFOUR CITY CENTRE", "300.00"), ("2025-10-04", "TALABAT DUBAI", "150.00"),
        ("2025-10-10", "ADNOC 1234 ABU DHABI", "150.00"), ("2025-10-15", "NETFLIX.COM", "50.00"),
    ],
    ("A", "2025-11"): [
        ("2025-11-01", "TALABAT DUBAI", "200.00"), ("2025-11-03", "CARREFOUR CITY CENTRE", "400.00"),
        ("2025-11-05", "ADNOC 1234 ABU DHABI", "100.00"), ("2025-11-08", "TALABAT DUBAI", "100.00"),
        ("2025-11-12", "AMZN MKTP AE", "1000.00"), ("2025-11-18", "AMAZON.AE REFUND", "-200.00"),
        ("2025-11-20", "PAYMENT RECEIVED THANK YOU", "-2000.00"), ("2025-11-25", "ANNUAL FEE", "50.00"),
        ("2025-11-27", "BLUE MOON TAILORING", "120.00"),
    ],
    ("B", "2025-11"): [
        ("2025-11-04", "STARBUCKS DUBAI MALL", "30.00"), ("2025-11-11", "STARBUCKS DUBAI MALL", "30.00"),
        ("2025-11-14", "CAREEM RIDE", "60.00"), ("2025-11-18", "STARBUCKS DUBAI MALL", "30.00"),
        ("2025-11-25", "STARBUCKS DUBAI MALL", "30.00"),
    ],
}


def statement_csv(rows: list[tuple[str, str, str]], currency: str = "AED") -> bytes:
    return ("Date,Description,Amount,Currency\n" + "".join(f"{d},{desc},{amt},{currency}\n" for d, desc, amt in rows)).encode()


# ---------- password-protected statements (banks usually send these) ----------

STATEMENT_PASSWORD = "Dob-1985!"


FAB_PDF_LINES = [
    "First Abu Dhabi Bank Cashback Credit Card",
    "Card Number: 5243 12XX XXXX 4417",
    "Statement Period: 01/10/2025 to 31/10/2025",
    "Card Currency: AED",
    "Opening Balance 800.00",
    "",
    "Trans Date Post Date Description Amount",
    "03 Oct 04 Oct LULU HYPERMARKET AL WAHDA 312.40",
    "09 Oct 10 Oct ADNOC 4021 ABU DHABI 95.00",
    "14 Oct 15 Oct ETISALAT POSTPAID 349.00",
    "18 Oct 18 Oct PAYMENT RECEIVED THANK YOU 800.00 CR",
    "22 Oct 23 Oct CAREEM RIDE 42.50",
    "27 Oct 28 Oct VOX CINEMAS YAS MALL 110.00",
    "",
    "Total Purchases 908.90",
    "Total Credits 800.00",
    "Closing Balance 908.90",
]


def locked_pdf(password: str = STATEMENT_PASSWORD, owner_only: bool = False, lines: list[str] | None = None) -> bytes:
    """A statement PDF encrypted with AES-256. owner_only: opens without a password but
    restricts printing/copying, which some banks do."""
    import pymupdf

    doc = pymupdf.open(stream=_pdf_from_lines(lines) if lines else aed_pdf(), filetype="pdf")
    return doc.tobytes(
        encryption=pymupdf.PDF_ENCRYPT_AES_256,
        user_pw="" if owner_only else password,
        owner_pw="bank-owner-secret",
        permissions=pymupdf.PDF_PERM_ACCESSIBILITY,
    )


def locked_xlsx(password: str = STATEMENT_PASSWORD) -> bytes:
    """aed_xlsx() with Excel's 'Encrypt with password' (agile AES encryption)."""
    import io

    from msoffcrypto.format.ooxml import OOXMLFile

    out = io.BytesIO()
    OOXMLFile(io.BytesIO(aed_xlsx())).encrypt(password, out)
    return out.getvalue()
