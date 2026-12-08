"""Deterministic keyword patterns (classification step 5). Each maps to a category system_key."""

import re

KEYWORD_RULES: tuple[tuple[re.Pattern[str], str], ...] = tuple(
    (re.compile(p, re.I), key)
    for p, key in (
        (r"\b(SUPER\s?MARKET|HYPER\s?MARKET|GROCER(Y|IES)|MINI\s?MART|BAQALA|KIRANA|FRESH MART|BUTCHER|BAKERY)\b", "grocery"),
        (r"\b(PETROL|FUEL|GAS STATION|FILLING STATION|PUMP)\b", "fuel"),
        (r"\b(COFFEE|CAFE|CAFFE|ESPRESSO|ROASTERS?|TEA HOUSE|CHAI)\b", "coffee"),
        (r"\b(RESTAURANT|RESTAURANTE|GRILL|KITCHEN|DINER|BISTRO|BURGERS?|PIZZ(A|ERIA)|SHAWARMA|BIRYANI|KEBAB|SUSHI|STEAK\s?HOUSE|EATERY|FOOD COURT|TIKKA|KARAHI)\b", "restaurants"),
        (r"\b(PHARMACY|PHARMA|CHEMISTS?|DRUG\s?STORE)\b", "pharmacy"),
        (r"\b(HOSPITAL|CLINIC|MEDICAL|DENTAL|DENTIST|DIAGNOSTIC|LABORATORY|POLYCLINIC|OPTICIANS?|HEALTHCARE)\b", "healthcare"),
        (r"\b(PARKING|PARKONIC|CAR PARK)\b", "parking"),
        (r"\b(TAXI|CAB|LIMO|RIDE)\b", "taxi"),
        (r"\b(METRO|BUS|TRAIN|RAILWAY|TRAM)\b", "public_transport"),
        (r"\b(AUTO\s?(SERVICE|REPAIR|PARTS|CARE|SPA)|CAR\s?(SPA|CARE|WASH)|DETAILING|GARAGE|TYRES?|TIRES?|SERVICE CENT(ER|RE)|MECHANIC)\b", "car_maintenance"),
        (r"\b(MOTOR|CAR|VEHICLE|AUTO) INSURANCE\b", "car_insurance"),
        (r"\b(INSURANCE|TAKAFUL|ASSURANCE)\b", "insurance"),
        (r"\b(AIRLINES?|AIRWAYS|AIR TICKETS?|HOTELS?|RESORTS?|HOSTEL|TRAVELS?|TOURS?|HOLIDAYS)\b", "travel"),
        (r"\b(CINEMAS?|THEAT(ER|RE)|BOWLING|ARCADE|WATER\s?PARK|THEME PARK|TICKETS?|EVENTS?|CONCERT)\b", "entertainment_events"),
        (r"\b(GYM|FITNESS|YOGA|PILATES|CROSSFIT|SPORTS? CLUB|SWIM(MING)?|ACADEMY OF SPORTS)\b", "fitness"),
        (r"\b(SALON|SPA|BARBER(SHOP)?|BEAUTY|COSMETICS?|PERFUMES?|NAILS?|HAIR)\b", "beauty"),
        (r"\b(SCHOOL|UNIVERSITY|COLLEGE|ACADEMY|TUITION|INSTITUTE|LEARNING|NURSERY|EDUCATION)\b", "education"),
        (r"\b(VET(ERINARY)?|PET\s?(SHOP|STORE|CARE|FOOD)|PETS)\b", "pets"),
        (r"\b(TOYS?|KIDS|BABY|CHILDREN)\b", "children"),
        (r"\b(FURNITURE|HOME\s?(DECOR|STORE)|HARDWARE|INTERIORS?|MATTRESS|HOUSEHOLD)\b", "home_living"),
        (r"\b(ELECTRONICS?|MOBILES?|COMPUTERS?|LAPTOPS?|GADGETS?)\b", "electronics"),
        (r"\b(FASHION|BOUTIQUE|TAILOR(ING)?|APPAREL|CLOTHING|GARMENTS?|FOOTWEAR|SHOES|TEXTILES?|LAWN)\b", "clothing"),
        (r"\b(ELECTRICITY|WATER (AND|&) ELECTRICITY|GAS COMPANY|UTILITY|UTILITIES)\b", "utilities"),
        (r"\b(TELECOM|MOBILE RECHARGE|BROADBAND|INTERNET SERVICES?)\b", "telecom"),
        (r"\b(GOVERNMENT|GOVT|MUNICIPALITY|MINISTRY|POLICE|COURTS?|VISA SERVICES|TRAFFIC FINE|EMIRATES ID|PASSPORT|E-?SERVICES)\b", "government"),
        (r"\b(RENT|REAL ESTATE|PROPERTIES|PROPERTY|EJARI|SERVICE CHARGES?)\b", "rent_housing"),
        (r"\b(DONATION|CHARITY|FOUNDATION|ZAKAT|SADAQAH|WELFARE)\b", "donations"),
        (r"\b(GIFTS?|FLORIST|FLOWERS?)\b", "gifts"),
        (r"\b(SUBSCRIPTION|MONTHLY PLAN)\b", "subscriptions"),
        (r"\b(SOFTWARE|SAAS|CLOUD|HOSTING|DOMAINS?|APP STORE)\b", "software"),
        (r"\b(LAW(YER| FIRM)|LEGAL|ADVOCATES?|ACCOUNTING|AUDIT(ORS)?|CONSULT(ING|ANTS?|ANCY)|NOTARY)\b", "professional_services"),
        (r"\b(BROKERAGE|BROKERS?|INVEST(MENT|MENTS)?|SECURITIES|TRADING ACCOUNT|CRYPTO)\b", "investments"),
    )
)

# Transaction types that map straight to a category regardless of description.
TYPE_CATEGORY = {"fee": "bank_charges", "interest": "bank_charges", "cash_advance": "cash_withdrawal"}


def keyword_category(text: str) -> str | None:
    for rx, key in KEYWORD_RULES:
        if rx.search(text):
            return key
    return None
