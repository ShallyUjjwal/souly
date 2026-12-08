"""Golden set for semantic column detection (synthetic, seeded, no real data).

Each case lists every *acceptable* semantic type (first = primary label used
for per-class recall) and whether the column holds personal data. Ambiguous
cases deliberately accept "unknown": abstaining is correct when the evidence is
genuinely insufficient, and the metrics reward it over a confident wrong guess.
"""

from __future__ import annotations

import random
import string
from dataclasses import dataclass

from app.services.semantic_detection import ColumnEvidence


@dataclass(frozen=True)
class GoldenCase:
    case_id: str
    evidence: ColumnEvidence
    acceptable: tuple[str, ...]
    sensitive: bool = False
    note: str = ""

    @property
    def primary(self) -> str:
        return self.acceptable[0]


def _ev(name: str, storage: str, values: list, row_count: int | None = None, null_count: int = 0) -> ColumnEvidence:
    rows = row_count if row_count is not None else len(values) + null_count
    distinct = len({str(v) for v in values})
    return ColumnEvidence(name=name, storage_type=storage, row_count=rows, null_count=null_count,
                          distinct_count=distinct, values=list(values))


def build_golden_set(seed: int = 7, n: int = 200) -> list[GoldenCase]:
    rng = random.Random(seed)
    first = ["Asha", "John", "Mei", "Carlos", "Fatima", "Liam", "Sofia", "Arjun", "Emma", "Kenji", "Zara", "Noah"]
    last = ["Rao", "Smith", "Lin", "Diaz", "Khan", "O'Neil", "Rossi", "Mehta", "Brown", "Sato", "Ali", "Klein"]
    people = [f"{rng.choice(first)} {rng.choice(last)}" for _ in range(n)]
    regions = ["North", "South", "East", "West"]
    products = ["Electronics", "Books", "Toys", "Garden", "Grocery", "Sports"]
    countries = ["India", "Germany", "Brazil", "Japan", "Canada", "Kenya", "Spain"]
    states = ["California", "Texas", "New York", "Florida", "Ohio", "Georgia"]
    streets = ["Main St", "Oak Avenue", "Park Road", "Lake Drive", "Hill Lane", "Elm Street"]

    def money() -> float:
        return round(rng.uniform(5, 5000), 2)

    cases: list[GoldenCase] = [
        # --- identifiers
        GoldenCase("id_int", _ev("customer_id", "integer", list(range(1, n + 1))), ("id",)),
        GoldenCase("id_uuid", _ev("session", "string", [f"{rng.getrandbits(32):08x}-{rng.getrandbits(16):04x}-4{rng.getrandbits(12):03x}-a{rng.getrandbits(12):03x}-{rng.getrandbits(48):012x}" for _ in range(n)]), ("id",), note="UUIDs behind a neutral name"),
        GoldenCase("id_order_code", _ev("order_ref", "string", [f"ORD-{10000 + i}" for i in range(n)]), ("id",)),
        GoldenCase("id_sku", _ev("sku", "string", [f"SKU{rng.randint(100000, 999999)}" for _ in range(n)]), ("id",)),
        GoldenCase("id_unlabelled_codes", _ev("ref", "string", [f"AX{i:05d}" for i in range(n)]), ("id",)),
        GoldenCase("id_numeric_no_hint", _ev("c7", "integer", list(range(5000, 5000 + n))), ("unknown", "id", "numeric_measure"), note="distinct integers, no name hint: abstain or either reading"),
        # --- person data
        GoldenCase("name_customer", _ev("customer_name", "string", people), ("name",), sensitive=True),
        GoldenCase("name_full", _ev("full_name", "string", people), ("name",), sensitive=True),
        GoldenCase("name_neutral", _ev("holder", "string", [f"{f} {l}" for f, l in zip(first * 20, (last * 20)[1:])][:n]), ("name", "unknown", "text"), sensitive=True, note="names behind a neutral column name"),
        GoldenCase("email_plain", _ev("email", "string", [f"user{i}@example.com" for i in range(n)]), ("email",), sensitive=True),
        GoldenCase("email_hidden", _ev("contact_info", "string", [f"{rng.choice(first).lower()}.{i}@mail.test" for i in range(n)]), ("email",), sensitive=True, note="emails behind a neutral name"),
        GoldenCase("phone_formatted", _ev("phone", "string", [f"+1 (555) {rng.randint(100, 999)}-{rng.randint(1000, 9999)}" for _ in range(n)]), ("phone",), sensitive=True),
        GoldenCase("phone_hidden", _ev("contact", "string", [f"+91 98{rng.randint(10, 99)} {rng.randint(100000, 999999)}" for _ in range(n)]), ("phone",), sensitive=True),
        GoldenCase("address", _ev("shipping_address", "string", [f"{rng.randint(1, 999)} {rng.choice(streets)}" for _ in range(n)]), ("address",), sensitive=True),
        GoldenCase("address_hidden", _ev("loc1", "string", [f"{rng.randint(1, 999)} {rng.choice(streets)}" for _ in range(n)]), ("address",), sensitive=True),
        # --- dates
        GoldenCase("date_order", _ev("order_date", "date", ["2024-01-05"] * n), ("date",)),
        GoldenCase("date_dob", _ev("dob", "date", ["1990-04-12"] * n), ("date",), sensitive=True, note="date of birth is personal data"),
        GoldenCase("datetime_created", _ev("created_at", "datetime", ["2024-01-05T10:00:00"] * n), ("datetime",)),
        # --- booleans
        GoldenCase("bool_native", _ev("is_active", "boolean", [True, False] * (n // 2)), ("boolean",)),
        GoldenCase("bool_01", _ev("churned", "integer", [rng.randint(0, 1) for _ in range(n)]), ("boolean",)),
        # --- categories / geography
        GoldenCase("cat_product", _ev("product_category", "string", [rng.choice(products) for _ in range(n)]), ("category",)),
        GoldenCase("cat_status", _ev("status", "string", [rng.choice(["open", "closed", "pending"]) for _ in range(n)]), ("category",)),
        GoldenCase("cat_tiny", _ev("segment", "string", ["Retail", "SMB", "Retail", "Enterprise", "SMB"]), ("category", "unknown"), note="5 rows: low confidence acceptable"),
        GoldenCase("cat_year", _ev("fiscal_year", "integer", [rng.choice([2021, 2022, 2023, 2024]) for _ in range(n)]), ("category",)),
        GoldenCase("geo_region", _ev("region", "string", [rng.choice(regions) for _ in range(n)]), ("geographic", "category")),
        GoldenCase("geo_country_values", _ev("market", "string", [rng.choice(countries) for _ in range(n)]), ("geographic",), note="country values behind a neutral name"),
        GoldenCase("geo_state", _ev("state", "string", [rng.choice(states) for _ in range(n)]), ("geographic",)),
        GoldenCase("geo_city", _ev("city", "string", [rng.choice(["Pune", "Austin", "Lyon", "Osaka", "Leeds"]) for _ in range(n)]), ("geographic", "category")),
        GoldenCase("geo_lat", _ev("latitude", "float", [round(rng.uniform(-60, 70), 5) for _ in range(n)]), ("geographic",)),
        GoldenCase("geo_lon", _ev("lng", "float", [round(rng.uniform(-170, 170), 5) for _ in range(n)]), ("geographic",)),
        GoldenCase("geo_zip", _ev("zip_code", "integer", [rng.randint(10000, 99999) for _ in range(n)]), ("geographic", "id")),
        # --- money / measures / percentages
        GoldenCase("cur_amount", _ev("purchase_amount", "float", [money() for _ in range(n)]), ("currency", "numeric_measure")),
        GoldenCase("cur_revenue", _ev("revenue", "float", [money() for _ in range(n)]), ("currency", "numeric_measure")),
        GoldenCase("cur_salary_int", _ev("salary", "integer", [rng.randint(30000, 150000) for _ in range(n)]), ("currency", "numeric_measure")),
        GoldenCase("cur_unlabelled_cents", _ev("v3", "float", [money() for _ in range(n)]), ("currency", "numeric_measure", "unknown"), note="cent precision only, no name"),
        GoldenCase("cur_string", _ev("price_display", "string", [f"${money():,.2f}" for _ in range(n)]), ("currency",), note="currency stored as text"),
        GoldenCase("pct_fraction", _ev("conversion_rate", "float", [round(rng.random(), 4) for _ in range(n)]), ("percentage",)),
        GoldenCase("pct_0_100", _ev("discount_pct", "float", [round(rng.uniform(0, 60), 1) for _ in range(n)]), ("percentage",)),
        GoldenCase("pct_string", _ev("margin_label", "string", [f"{rng.randint(1, 90)}%" for _ in range(n)]), ("percentage",)),
        GoldenCase("measure_units", _ev("units", "integer", [rng.randint(1, 40) for _ in range(n)]), ("numeric_measure",)),
        GoldenCase("measure_quantity", _ev("quantity", "integer", [rng.randint(1, 500) for _ in range(n)]), ("numeric_measure",)),
        GoldenCase("measure_weight", _ev("weight", "float", [round(rng.uniform(0.1, 30), 3) for _ in range(n)]), ("numeric_measure",)),
        GoldenCase("measure_unnamed", _ev("x", "float", [round(rng.gauss(50, 10), 3) for _ in range(n)]), ("numeric_measure", "unknown")),
        GoldenCase("rate_out_of_range", _ev("growth_rate", "float", [round(rng.uniform(-500, 900), 1) for _ in range(n)]), ("numeric_measure", "unknown"), note="'rate' name but not a percentage range"),
        # --- text / urls
        GoldenCase("text_notes", _ev("notes", "string", [" ".join(rng.choice(["late", "refund", "customer", "asked", "about", "the", "delivery", "again", "please"]) for _ in range(12)) for _ in range(n)]), ("text",)),
        GoldenCase("text_feedback", _ev("feedback", "string", [f"Service was {rng.choice(['great', 'slow', 'okay'])} and staff were helpful overall {i}" for i in range(n)]), ("text",)),
        GoldenCase("url_site", _ev("website", "string", [f"https://shop{i}.example.com/item" for i in range(n)]), ("url",)),
        GoldenCase("url_hidden", _ev("link", "string", [f"www.example{i}.org/page" for i in range(n)]), ("url",)),
        # --- hard / adversarial
        GoldenCase("random_strings", _ev("field_a", "string", ["".join(rng.choices(string.ascii_letters + string.digits, k=9)) for _ in range(n)]), ("unknown", "text", "id"), note="noise: abstaining is correct"),
        GoldenCase("misleading_id_name", _ev("category_id", "string", [rng.choice(products) for _ in range(n)]), ("category", "id", "unknown"), note="id-like name over repeating category labels"),
        GoldenCase("high_nulls_measure", _ev("bonus", "float", [money() for _ in range(40)], row_count=n, null_count=n - 40), ("numeric_measure", "currency")),
        GoldenCase("product_name_not_person", _ev("product_name", "string", [rng.choice(["Blue Kettle", "Red Lamp", "Green Mug", "Steel Pan"]) for _ in range(n)]), ("category",), note="Title Case values that are NOT people"),
        GoldenCase("empty_sample", _ev("col_9", "string", [], row_count=n, null_count=n), ("unknown",), note="all null"),
    ]
    return cases
