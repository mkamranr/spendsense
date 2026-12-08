"""Default category hierarchy (spec §4.1 / §4.2), grouped to match the design's
dashboard legend. Group colours are the validated categorical palette in fixed slot
order (adjacent slots stay distinguishable under colour-vision deficiency, checked
with the dataviz validator); "Other" is a neutral fold bucket."""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Seed:
    key: str
    name: str
    color: str
    icon: str
    children: tuple["Seed", ...] = field(default=())


def _c(key: str, name: str, icon: str) -> Seed:
    return Seed(key, name, "", icon)


DEFAULT_CATEGORIES: tuple[Seed, ...] = (
    Seed("food", "Food & Dining", "#257de0", "utensils", (
        _c("grocery", "Grocery", "shopping-basket"),
        _c("restaurants", "Restaurants", "utensils"),
        _c("food_delivery", "Food Delivery", "bike"),
        _c("coffee", "Coffee & Beverages", "coffee"),
    )),
    Seed("transportation", "Transportation", "#f47230", "car", (
        _c("fuel", "Fuel", "fuel"),
        _c("parking", "Parking", "square-parking"),
        _c("taxi", "Taxi & Rideshare", "car-taxi-front"),
        _c("public_transport", "Public Transport", "train-front"),
        _c("car_maintenance", "Car Maintenance", "wrench"),
        _c("car_insurance", "Car Insurance", "shield-check"),
    )),
    Seed("shopping", "Shopping", "#00b894", "shopping-bag", (
        _c("online_shopping", "Online Shopping", "package"),
        _c("clothing", "Clothing & Fashion", "shirt"),
        _c("electronics", "Electronics", "laptop"),
        _c("home_living", "Home & Living", "sofa"),
    )),
    Seed("bills", "Bills & Utilities", "#f2a600", "receipt", (
        _c("utilities", "Utilities", "zap"),
        _c("telecom", "Telecommunications", "smartphone"),
        _c("rent_housing", "Rent & Housing", "house"),
        _c("insurance", "Insurance", "shield"),
        _c("subscriptions", "Subscriptions", "repeat"),
        _c("software", "Software & Technology", "cloud"),
        _c("government", "Government", "landmark"),
    )),
    Seed("health", "Health & Wellness", "#ee7fac", "heart-pulse", (
        _c("healthcare", "Healthcare", "stethoscope"),
        _c("pharmacy", "Pharmacy", "pill"),
        _c("fitness", "Fitness & Sports", "dumbbell"),
        _c("beauty", "Beauty & Personal Care", "sparkles"),
    )),
    Seed("entertainment", "Entertainment & Travel", "#008a17", "ticket", (
        _c("entertainment_events", "Entertainment", "clapperboard"),
        _c("travel", "Travel", "plane"),
    )),
    Seed("family", "Family & Education", "#6a4ce2", "users", (
        _c("education", "Education", "graduation-cap"),
        _c("children", "Children & Family", "baby"),
        _c("pets", "Pets", "paw-print"),
        _c("gifts", "Gifts", "gift"),
        _c("donations", "Donations & Charity", "hand-heart"),
    )),
    Seed("financial", "Financial", "#ec4647", "landmark", (
        _c("cash_withdrawal", "Cash Withdrawal", "banknote"),
        _c("bank_charges", "Bank Charges", "percent"),
        _c("international", "International Transactions", "globe"),
        _c("investments", "Investments", "trending-up"),
        _c("professional_services", "Professional Services", "briefcase"),
    )),
    Seed("other", "Other", "#9a9cab", "circle-help"),
)
