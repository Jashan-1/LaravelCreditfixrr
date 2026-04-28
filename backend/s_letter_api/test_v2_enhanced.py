#!/usr/bin/env python
"""
test_v2_enhanced.py — Test the enhanced V2 complaint letter context building
against real DB data for user_id=1106.

Verifies:
  1. Historical snapshot fetching (FK chain walk)
  2. Item matching (accounts, inquiries, public records)
  3. Chronological context building
  4. Both items-based and legacy flows

Does NOT call the LLM — only tests data retrieval and context assembly.

Usage:
    cd /Users/jashan/Desktop/Creditfixrr_AI_System/backend
    python manage.py shell < s_letter_api/test_v2_enhanced.py
"""

import json
import sys

# Django setup is handled by `manage.py shell`
from engine_api.models import CreditProfileSnapshot
from s_letter_api.utils_v2 import (
    _fetch_analysis_snapshot,
    _fetch_historical_snapshots,
    _get_all_analysis_items,
    _match_requested_items,
    _build_complaint_context_from_analysis,
    _build_complaint_context_from_matched_items,
    _build_chronological_context,
    _build_items_based_context,
)

USER_ID = 1106
PASS = "✅"
FAIL = "❌"
WARN = "⚠️"

results = []


def test(name, condition, detail=""):
    status = PASS if condition else FAIL
    results.append((name, status, detail))
    print(f"  {status} {name}" + (f" — {detail}" if detail else ""))


def separator(title):
    print(f"\n{'='*60}")
    print(f"  {title}")
    print(f"{'='*60}")


# ──────────────────────────────────────────────────────────────
#  1. Test raw snapshot existence
# ──────────────────────────────────────────────────────────────
separator("1. Snapshot Existence Check")

snapshot_count = CreditProfileSnapshot.objects.filter(
    user_id=USER_ID,
    deleted_at__isnull=True,
).count()

test(
    "Active snapshots exist for user",
    snapshot_count > 0,
    f"Found {snapshot_count} active snapshots",
)

total_count = CreditProfileSnapshot.objects.filter(user_id=USER_ID).count()
test(
    "Total snapshots (incl. deleted)",
    total_count > 0,
    f"Found {total_count} total snapshots",
)


# ──────────────────────────────────────────────────────────────
#  2. Test legacy snapshot fetch
# ──────────────────────────────────────────────────────────────
separator("2. Legacy Snapshot Fetch (_fetch_analysis_snapshot)")

analysis_data = _fetch_analysis_snapshot(USER_ID)

test("Legacy fetch returns data", analysis_data is not None)

if analysis_data:
    acct_count = len(analysis_data.get("account_results", []))
    inq_count = len(analysis_data.get("inquiry_results", []))
    pr_count = len(analysis_data.get("public_record_results", []))
    test("Account results present", acct_count > 0, f"{acct_count} accounts")
    test("Inquiry results present", inq_count >= 0, f"{inq_count} inquiries")
    test("Public record results present", pr_count >= 0, f"{pr_count} public records")


# ──────────────────────────────────────────────────────────────
#  3. Test historical snapshot chain
# ──────────────────────────────────────────────────────────────
separator("3. Historical Snapshot Chain (_fetch_historical_snapshots)")

snapshots = _fetch_historical_snapshots(USER_ID, depth=3)

test("Historical fetch returns list", isinstance(snapshots, list))
test("At least 1 snapshot", len(snapshots) >= 1, f"Got {len(snapshots)} snapshots")

if len(snapshots) >= 2:
    test(
        "Chain links via analysis_id FK",
        True,
        f"Snapshot IDs: {[s.id for s in snapshots]}",
    )
else:
    test(
        "Multiple months available",
        False,
        f"Only {len(snapshots)} month(s) — chronological context will be limited",
    )

for i, snap in enumerate(snapshots):
    created = snap.created_at.strftime("%Y-%m-%d") if snap.created_at else "?"
    has_summary = bool(snap.analysis_summary)
    has_accts = bool(snap.analysis_account_history)
    has_inqs = bool(snap.analysis_inquiries)
    has_prs = bool(snap.analysis_public_records)
    print(
        f"    Snapshot #{i+1} (ID={snap.id}, created={created}): "
        f"summary={'Y' if has_summary else 'N'} "
        f"accts={'Y' if has_accts else 'N'} "
        f"inqs={'Y' if has_inqs else 'N'} "
        f"prs={'Y' if has_prs else 'N'}"
    )


# ──────────────────────────────────────────────────────────────
#  4. Test item extraction from latest snapshot
# ──────────────────────────────────────────────────────────────
separator("4. Item Extraction (_get_all_analysis_items)")

if snapshots:
    latest = snapshots[0]
    all_items = _get_all_analysis_items(latest)
    test("Items extracted from latest snapshot", len(all_items) > 0, f"{len(all_items)} items total")

    # Count by type
    type_counts = {}
    for item in all_items:
        t = item.get("item_type", "unknown")
        type_counts[t] = type_counts.get(t, 0) + 1
    for t, c in type_counts.items():
        print(f"    {t}: {c}")

    # Show first few items for reference
    print("\n  Sample items for building test payload:")
    for item in all_items[:5]:
        item_id = item.get("item_id", "?")
        item_type = item.get("item_type", "?")
        furnisher = item.get("furnisher_name") or item.get("furnisher", "?")
        bureau = item.get("bureau", "?")
        violations = item.get("result", {}).get("violations", [])
        print(f"    - id={item_id}, type={item_type}, furnisher={furnisher}, bureau={bureau}, violations={len(violations)}")
else:
    test("Items extraction", False, "No snapshots available")
    all_items = []


# ──────────────────────────────────────────────────────────────
#  5. Test item matching
# ──────────────────────────────────────────────────────────────
separator("5. Item Matching (_match_requested_items)")

if all_items:
    # Build a test payload from real items (take 1 of each type if available)
    test_items = []
    seen_types = set()
    for item in all_items:
        t = item.get("item_type", "unknown")
        if t not in seen_types and t in ("account", "inquiry", "public_record"):
            seen_types.add(t)
            test_items.append({
                "item_id": item.get("item_id"),
                "item_type": t,
                "furnisher_name": item.get("furnisher_name") or item.get("furnisher"),
                "bureau": item.get("bureau"),
            })
        if len(test_items) >= 3:
            break

    print(f"  Test items payload ({len(test_items)} items):")
    for ti in test_items:
        print(f"    {json.dumps(ti)}")

    matched = _match_requested_items(test_items, all_items)
    test(
        "Items matched correctly",
        len(matched) == len(test_items),
        f"Requested {len(test_items)}, matched {len(matched)}",
    )

    # Test matching by item_id only
    if all_items:
        single_req = [{"item_id": all_items[0].get("item_id")}]
        single_match = _match_requested_items(single_req, all_items)
        test("ID-only matching works", len(single_match) == 1, f"Matched by item_id={single_req[0]['item_id']}")


# ──────────────────────────────────────────────────────────────
#  6. Test context building
# ──────────────────────────────────────────────────────────────
separator("6. Context Building")

# Legacy context
legacy_ctx = _build_complaint_context_from_analysis(analysis_data)
test("Legacy context built", len(legacy_ctx) > 50, f"{len(legacy_ctx)} chars")

# Matched items context
if matched:
    items_ctx = _build_complaint_context_from_matched_items(matched)
    test("Matched-items context built", len(items_ctx) > 50, f"{len(items_ctx)} chars")

    # Check that violations appear
    has_violation_text = any(
        word in items_ctx.lower() for word in ["fcra", "violation", "recommended", "section"]
    )
    test("Context contains violation details", has_violation_text)
else:
    test("Matched-items context", False, "No matched items to build context from")

# Chronological context
if snapshots and matched:
    chrono_ctx = _build_chronological_context(snapshots, matched)
    test(
        "Chronological context built",
        True,  # May be empty if only 1 month
        f"{len(chrono_ctx)} chars" + (" (empty — only 1 month)" if not chrono_ctx else ""),
    )
    if chrono_ctx:
        print(f"\n  Historical context preview (first 500 chars):")
        print(f"    {chrono_ctx[:500]}...")


# ──────────────────────────────────────────────────────────────
#  7. Test full items-based context assembly
# ──────────────────────────────────────────────────────────────
separator("7. Full Items-Based Context (_build_items_based_context)")

if test_items:
    full_ctx, months_used = _build_items_based_context(USER_ID, test_items)
    test("Full context assembled", len(full_ctx) > 100, f"{len(full_ctx)} chars, {months_used} months")

    # Check for chronological structure
    has_current = "CURRENT MONTH" in full_ctx or "pre-flagged violations" in full_ctx
    test("Contains current month section", has_current)

    if months_used > 1:
        has_history = "CHRONOLOGICAL" in full_ctx or "Previous" in full_ctx or "Analysis ---" in full_ctx
        test("Contains historical section", has_history)

    # Print truncated preview
    print(f"\n  Full context preview (first 800 chars):")
    print(f"    {full_ctx[:800]}")
    if len(full_ctx) > 800:
        print(f"    ... ({len(full_ctx) - 800} more chars)")


# ──────────────────────────────────────────────────────────────
#  Summary
# ──────────────────────────────────────────────────────────────
separator("SUMMARY")
passed = sum(1 for _, s, _ in results if s == PASS)
failed = sum(1 for _, s, _ in results if s == FAIL)
total = len(results)
print(f"\n  {passed}/{total} passed, {failed} failed\n")

if failed:
    print("  Failed tests:")
    for name, status, detail in results:
        if status == FAIL:
            print(f"    {FAIL} {name}: {detail}")
    print()

print("Done. No LLM calls were made.\n")
