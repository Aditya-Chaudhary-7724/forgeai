"""Synthesize the demo corpora (HR policy PDFs, ship spares CSV + supplier terms PDFs, community garden docs).

Prose: LLM (prompts/synthesis/policy_document.md) writes each document from an outline of REQUIRED facts;
every fact is verified verbatim and appended deterministically if the model dropped it (ground truth is
guaranteed). Rendering: reportlab. Tabular data: seeded random generator (no LLM).

    python scripts/synthesize_demo_docs.py            # all demos
    python scripts/synthesize_demo_docs.py --only hr_policy
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import re
from pathlib import Path

from pydantic import BaseModel
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

from forgeai.llm import LLMError, build_client
from forgeai.textutil import normalize

ROOT = Path(__file__).resolve().parent.parent


class Section(BaseModel):
    heading: str
    paragraphs: list[str]


class DocOut(BaseModel):
    title: str
    sections: list[Section]


# ----------------------------------------------------------------------------- outlines (data, not prompts)
HR_ORG = "Bluewave Shipping Ltd. (shore-based staff in the Singapore and Rotterdam offices)"
HR_DOCS = {
    "leave_policy.pdf": ("Leave Policy for Shore-Based Staff (HR-POL-01, revision 4)", [
        ("1. Scope", ["applies to all permanent shore-based employees", "seafarers are covered by a separate Crew Leave Policy"]),
        ("2. Annual Leave", ["21 working days of paid annual leave per calendar year", "employees with more than 5 years of service receive 25 working days",
                             "a maximum of 7 unused days may be carried forward", "carried-forward days expire on 31 March"]),
        ("3. Sick Leave", ["14 days of paid sick leave per calendar year", "a medical certificate is required for absences of more than 2 consecutive working days",
                           "notify your line manager before 10:00 on the first day of absence"]),
        ("4. Parental Leave", ["16 weeks of paid maternity leave", "2 weeks of paid paternity leave", "must be taken within 6 months of the birth or adoption"]),
        ("5. Compassionate Leave", ["up to 5 working days of paid compassionate leave", "death of an immediate family member"]),
        ("6. Requesting Leave", ["submitted in the HRIS portal at least 10 working days in advance", "line manager approves or rejects within 3 working days",
                                 "requests of more than 10 consecutive working days also need approval from the department head"]),
    ]),
    "travel_expenses_policy.pdf": ("Business Travel and Expenses Policy (HR-POL-02)", [
        ("1. Travel Approval", ["pre-approved by the line manager using the Travel Request form", "at least 7 days before departure"]),
        ("2. Flights", ["economy class for flights under 8 hours", "premium economy is allowed for flights of 8 hours or more",
                        "booked through the corporate travel agent, Voyage Travel Services"]),
        ("3. Accommodation", ["hotel cost is capped at 180 USD per night", "250 USD per night in Rotterdam, London and Tokyo"]),
        ("4. Daily Allowance", ["meal per diem of 60 USD per day", "no per diem is paid when meals are provided by the host"]),
        ("5. Ground Transport", ["taxis and ride-hailing are reimbursed for business purposes", "private car mileage is reimbursed at 0.45 USD per km"]),
        ("6. Expense Claims", ["submitted within 30 days of returning from the trip", "itemised receipts are required for every expense above 20 USD",
                               "approved claims are paid with the next monthly payroll"]),
    ]),
    "code_of_conduct.pdf": ("Code of Conduct (HR-POL-03)", [
        ("1. Purpose", ["applies to all shore-based employees, contractors and interns"]),
        ("2. Gifts and Hospitality", ["gifts worth more than 75 USD must be declared to the Compliance Officer within 5 working days",
                                      "cash gifts must never be accepted"]),
        ("3. Conflicts of Interest", ["declared in writing to the Compliance Officer", "employees may not hold a financial interest in a supplier they deal with"]),
        ("4. Harassment and Bullying", ["zero tolerance for harassment", "reported to HR or through the confidential Speak Up hotline",
                                        "investigations start within 5 working days"]),
        ("5. Confidential Information", ["charter rates and customer data are confidential", "must not be shared on personal social media"]),
        ("6. Breaches", ["breaches may lead to disciplinary action up to and including dismissal", "the HR Director decides on disciplinary action"]),
    ]),
}

SPARES_ORG = "Bluewave Shipping Ltd. Technical & Procurement Department"
SUPPLIERS = ["Marisupply Pte Ltd", "Oceanparts BV", "Harbor Spares GmbH", "Nordic Marine Components"]
SPARES_DOCS = {
    "supplier_terms_marisupply_oceanparts.pdf": ("Supplier Terms of Trade: Marisupply Pte Ltd and Oceanparts BV", [
        ("1. Marisupply Pte Ltd - Payment Terms", ["net 30 days from invoice date", "2% early-payment discount if paid within 10 days"]),
        ("2. Marisupply Pte Ltd - Volume Discount", ["5% discount on orders above 10,000 USD", "8% discount on orders above 25,000 USD"]),
        ("3. Marisupply Pte Ltd - Delivery", ["delivered to Singapore warehouse free of charge", "minimum order value of 500 USD"]),
        ("4. Oceanparts BV - Payment Terms", ["net 45 days from invoice date"]),
        ("5. Oceanparts BV - Volume Discount", ["3% discount on orders above 15,000 USD"]),
        ("6. Oceanparts BV - Delivery and Warranty", ["delivery to Rotterdam within the quoted lead time", "12 months warranty from installation"]),
    ]),
    "supplier_terms_harbor_nordic.pdf": ("Supplier Terms of Trade: Harbor Spares GmbH and Nordic Marine Components", [
        ("1. Harbor Spares GmbH - Payment Terms", ["net 60 days from invoice date"]),
        ("2. Harbor Spares GmbH - Volume Discount", ["4% discount on orders above 20,000 USD"]),
        ("3. Harbor Spares GmbH - Delivery", ["express delivery available for a surcharge of 150 USD per order", "18 months warranty from delivery"]),
        ("4. Nordic Marine Components - Payment Terms", ["net 30 days from invoice date", "payment in EUR or USD"]),
        ("5. Nordic Marine Components - Delivery", ["lead times are guaranteed; late delivery earns a credit of 1% per week of delay",
                                                    "minimum order value of 1,000 USD"]),
        ("6. Returns Policy (all suppliers)", ["unused parts may be returned within 60 days", "a restocking fee of 10% applies"]),
    ]),
}

GARDEN_ORG = "Greenfield Community Gardens (volunteer-run allotment association)"
GARDEN_MD = """# Greenfield Community Gardens - Member Handbook

## Membership
Membership runs from 1 March to 28 February. New members are allocated plots from the waiting list in order of application. Each household may hold one plot only.

## Plot Sizes and Fees
Standard plots are 50 square metres and cost 85 EUR per year. Half plots are 25 square metres and cost 50 EUR per year. Members aged over 65 and students receive a 20% discount on plot fees. Fees are due by 15 March each year.

## Watering Rules
Hoses may only be used before 09:00 or after 18:00. Each plot has access to one shared water butt per row. During a declared drought, hose use is suspended entirely and watering cans must be used.

## Plot Upkeep
At least 75% of each plot must be cultivated during the growing season. Members receive a written warning after an inspection finds a neglected plot, and the plot may be reallocated if it is still neglected 4 weeks later.

## Shed and Tools
The communal shed is open daily from 08:00 to 20:00. Tools must be returned clean on the same day. Power tools may only be used between 10:00 and 16:00.

## Prohibited Items
Bonfires, chemical weedkillers containing glyphosate, and keeping livestock other than bees are not permitted.
"""
GARDEN_EVENTS = [("2026-12-05", "Winter pruning workshop", "Shed", "10:00", "free"),
                 ("2027-01-16", "Seed swap", "Clubhouse", "11:00", "free"),
                 ("2027-02-13", "Annual general meeting", "Clubhouse", "18:30", "free"),
                 ("2027-03-06", "Composting masterclass", "Compost bays", "10:00", "5 EUR"),
                 ("2027-04-10", "Spring plant sale", "Main gate", "09:00", "free"),
                 ("2027-05-22", "Beekeeping open day", "Apiary", "13:00", "3 EUR")]


# ----------------------------------------------------------------------------- helpers
def render_pdf(path: Path, title: str, sections: list[Section], footer: str) -> None:
    styles = getSampleStyleSheet()
    story = [Paragraph(title, styles["Title"]), Spacer(1, 0.4 * cm)]
    for s in sections:
        story.append(Paragraph(s.heading, styles["Heading2"]))
        for p in s.paragraphs:
            story.append(Paragraph(p, styles["BodyText"]))
            story.append(Spacer(1, 0.2 * cm))
    story += [Spacer(1, 0.6 * cm), Paragraph(footer, styles["Italic"])]
    SimpleDocTemplate(str(path), pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm, title=title).build(story)


def synthesize(llm, org: str, audience: str, title: str, outline: list[tuple[str, list[str]]]) -> tuple[list[Section], list[str]]:  # type: ignore[no-untyped-def]
    text = "\n".join(f"- {h}: " + "; ".join(facts) for h, facts in outline)
    try:
        out = llm.json("synthesis/policy_document", DocOut, max_tokens=2500, temperature=0.3, organisation=org,
                       title=title, audience=audience, outline=text)
        sections = out.sections
    except LLMError:
        sections = []
    def key(h: str) -> str:  # "1. Scope" and "Scope" must match
        return re.sub(r"^[\d.\s]+", "", normalize(h))

    by_heading = {key(s.heading): s for s in sections}
    final: list[Section] = []
    repaired: list[str] = []
    for i, (heading, facts) in enumerate(outline):  # enforce outline order + every required fact verbatim
        sec = by_heading.get(key(heading)) or (sections[i] if i < len(sections) else None) \
            or Section(heading=heading, paragraphs=[])
        sec.heading = heading
        body = normalize(" ".join(sec.paragraphs))
        for f in facts:
            if normalize(f) not in body:
                sec.paragraphs.append(f[0].upper() + f[1:] + ".")
                repaired.append(f"{heading}: {f}")
        final.append(sec)
    return final, repaired


def make_spares_csv(path: Path, n: int = 150, seed: int = 42) -> None:
    rng = random.Random(seed)
    classes = ["Panamax bulk carrier", "Supramax bulk carrier", "Feeder container ship", "Post-Panamax container ship"]
    items = [("Main engine fuel injector", 900, 2400), ("Cylinder liner", 6000, 14000), ("Piston ring set", 700, 1900),
             ("Turbocharger cartridge", 9000, 22000), ("Exhaust valve spindle", 1800, 4200), ("Fuel pump plunger", 1100, 2600),
             ("Seawater pump impeller", 250, 900), ("Purifier bowl seal kit", 120, 480), ("Air compressor valve set", 300, 950),
             ("Boiler burner nozzle", 180, 620), ("Steering gear seal kit", 400, 1300), ("Ballast pump mechanical seal", 350, 1100),
             ("Generator AVR card", 800, 2100), ("Cargo crane hydraulic hose", 90, 340), ("Hatch cover rubber packing", 40, 160),
             ("Lube oil filter element", 35, 140), ("Main bearing shell", 1500, 3800), ("Governor actuator", 2500, 6500)]
    lead = {"Marisupply Pte Ltd": (5, 21), "Oceanparts BV": (10, 35), "Harbor Spares GmbH": (14, 45),
            "Nordic Marine Components": (7, 28)}
    rows = []
    used = set()
    for i in range(n):
        name, lo, hi = items[i % len(items)]
        vclass = classes[(i // len(items) + i) % len(classes)]
        supplier = SUPPLIERS[rng.randrange(len(SUPPLIERS))]
        while True:
            pn = f"BW-{rng.randint(10000, 99999)}"
            if pn not in used:
                used.add(pn)
                break
        rows.append({"part_no": pn, "description": f"{name} ({vclass.split()[0]})", "vessel_class": vclass,
                     "unit_price": f"{rng.uniform(lo, hi):.2f}", "lead_time_days": rng.randint(*lead[supplier]),
                     "supplier": supplier})
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def build_set(llm, org: str, audience: str, docs: dict, out_dir: Path, footer: str) -> dict:  # type: ignore[no-untyped-def]
    out_dir.mkdir(parents=True, exist_ok=True)
    log = {}
    for fname, (title, outline) in docs.items():
        sections, repaired = synthesize(llm, org, audience, title, outline)
        render_pdf(out_dir / fname, title, sections, footer)
        log[fname] = {"title": title, "required_facts": sum(len(f) for _, f in outline), "repaired_facts": repaired}
        print(f"  wrote {fname}: {len(sections)} sections, {len(repaired)} fact(s) repaired")
    return log


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", choices=["hr_policy", "ship_spares", "community_garden"])
    args = ap.parse_args()
    llm = build_client()
    manifest = {}
    if args.only in (None, "hr_policy"):
        print("hr_policy")
        manifest["hr_policy"] = build_set(llm, HR_ORG, "shore-based office employees", HR_DOCS,
                                          ROOT / "demos/hr_policy/docs", "Bluewave Shipping Ltd. - Human Resources. Internal use only.")
    if args.only in (None, "ship_spares"):
        print("ship_spares")
        d = ROOT / "demos/ship_spares/docs"
        manifest["ship_spares"] = build_set(llm, SPARES_ORG, "technical superintendents and buyers", SPARES_DOCS, d,
                                            "Bluewave Shipping Ltd. - Procurement. Commercial in confidence.")
        make_spares_csv(d / "spares_catalogue.csv")
        print("  wrote spares_catalogue.csv: 150 rows")
    if args.only in (None, "community_garden"):
        print("community_garden")
        d = ROOT / "demos/community_garden/docs"
        d.mkdir(parents=True, exist_ok=True)
        (d / "member_handbook.md").write_text(GARDEN_MD, encoding="utf-8")
        with (d / "events_2026_27.csv").open("w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["date", "event", "location", "start_time", "cost"])
            w.writerows(GARDEN_EVENTS)
        (d / "committee_contacts.txt").write_text(
            "Greenfield Community Gardens - Committee contacts\n\nChair: handles plot allocation disputes and the waiting list.\n"
            "Treasurer: handles plot fee payments, discounts and refunds. Refunds are only given if a plot is "
            "surrendered before 1 May.\nSecretary: handles membership applications and the annual general meeting.\n"
            "Site warden: handles water supply problems, shed access and lost keys. Replacement gate keys cost 10 EUR.\n",
            encoding="utf-8")
        manifest["community_garden"] = {"note": "hand-written markdown/txt/csv; no LLM synthesis"}
        print("  wrote member_handbook.md, events_2026_27.csv, committee_contacts.txt")
    (ROOT / "demos" / "synthesis_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
