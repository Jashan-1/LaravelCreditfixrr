# Credit Engine (engine_api)

The **engine_api** module is the intelligence core of Creditfixrr. It turns raw credit bureau data into a structured, legally-audited **Snapshot** of a consumer’s credit profile. All violation detection and prioritization happens here—**once**, when the report is analyzed—so that letter generation and the rest of the product can stay fast and consistent.

This README explains the architecture shift, how we flag violations, how month-over-month (M-O-M) analysis makes each round smarter, and how the multi-agent pipeline is orchestrated.

---

## Table of Contents

1. [The Big Shift: From Letter-Time to Import-Time Analysis](#1-the-big-shift-from-letter-time-to-import-time-analysis)
2. [When and How Flagging Runs](#2-when-and-how-flagging-runs)
3. [End-to-End Pipeline (Step by Step)](#3-end-to-end-pipeline-step-by-step)
4. [How We Flag Things: The Multi-Agent System](#4-how-we-flag-things-the-multi-agent-system)
5. [Month-over-Month (M-O-M) Intelligence](#5-month-over-month-m-o-m-intelligence)
6. [Why This Makes Letter Generation Faster](#6-why-this-makes-letter-generation-faster)
7. [Data We Store: The Snapshot](#7-data-we-store-the-snapshot)
8. [Key Components Reference](#8-key-components-reference)

### Progressive analysis (V2)

- **POST** `v2/analyze-credit-report/` starts four **background** category jobs (in-process `ThreadPoolExecutor`). Each category updates `report_ai_analysis` as soon as it finishes so the UI can render early.
- **GET** `v2/analyze-status/<user_id>/` returns `analysis_progress` plus completed section payloads (polling; no websockets).
- **POST** `v2/analyze-public-records/`, `v2/analyze-personal-info/`, `v2/analyze-inquiries/`, `v2/analyze-account-history/` with body `{"user_id": <id>}` re-run **one** category on the **latest active** snapshot (column update only; no soft-delete). Coordinator/summary re-run when all four categories are `done` again.
- **DB:** add column by running [sql/001_add_analysis_progress_column.sql](sql/001_add_analysis_progress_column.sql) manually (no Django migration in repo for this change).

---

## 1. The Big Shift: From Letter-Time to Import-Time Analysis

### Before: Just-In-Time (JIT) Analysis

- Violations were analyzed **while creating dispute letters**.
- Each time a user requested a letter, the system had to:
  - Re-parse the report
  - Re-run legal/FCRA checks on accounts, inquiries, and public records
  - Then generate the letter
- Downsides:
  - **Slower letter generation** (heavy work at letter time).
  - **No shared “memory”** across months: no clean way to know what was already disputed or how the profile changed.
  - **Inconsistent context** round over round (e.g. “is this round 1 or round 2?” was harder to use).

### After: Pre-Analysis Pipeline (Flag on Import, Save Once)

- As soon as a **credit report is imported** (or the user triggers analysis), we run the **full violation pipeline once**.
- We **flag everything** that matters: accounts, inquiries, public records, personal info, state-specific issues.
- Results are **saved** in a **CreditProfileSnapshot** (see [Data We Store](#7-data-we-store-the-snapshot)).
- Letter generation (and dashboards) **read from this snapshot** instead of re-analyzing.

### What This Gives You

| Benefit | Explanation |
|--------|-------------|
| **Faster letters** | Letter API only matches payload items to pre-flagged analysis and formats; no violation detection at letter time. |
| **Round-over-round context** | Each run can load the **previous** snapshot’s compact summary and know what was disputed last month, so we can escalate rounds and adjust strategy. |
| **Better UX** | Users see violations, priorities, and score impact as soon as they have a report (e.g. on login), not only when they start a letter. |
| **Consistent strategy** | One “source of truth” per report: the snapshot. All downstream features (letters, M-O-M, risk summary) use the same flagged data. |

---

## 2. When and How Flagging Runs

- **Trigger**: When a credit report is available for a user, the product calls the analysis endpoint (e.g. after import or when the user runs “Analyze report”).
- **Endpoint**: `POST .../v2/analyze-credit-report/` with `{"user_id": 123}`.
- **Entry point**: `run_multi_agent_analysis(user_id)` in `violation_scanner.py`.

What happens in one run:

1. Load the **latest** credit report for that user from `identity_i_q_s`.
2. Optionally load the **previous** snapshot (for M-O-M).
3. Parse and enrich report data (accounts, inquiries, public records, personal info, scores).
4. Run the **multi-agent pipeline** (parallel workers + coordinator).
5. Build the **compact ledger** and other summary structures.
6. **Save** a new **CreditProfileSnapshot** (and soft-delete older snapshots for the same month/report as needed).

So: **all flagging is done in this single pipeline run at analysis time**, not when the user generates a letter.

---

## 3. End-to-End Pipeline (Step by Step)

Here is the flow from “report available” to “snapshot saved and ready for letters/M-O-M.”

### Step 1: Load Report and User Context

- **Report**: Latest row from `identity_i_q_s` for the user (`ORDER BY created_at DESC LIMIT 1`).
- **User state**: From report or `users` (for state-specific laws and Statute of Limitations).
- **Current date** and **state SOL** (e.g. 6 years) are passed through the pipeline.

### Step 2: Parse and Enrich Raw Data

- **Accounts**: `enrich_account_data(report)` in `utils.py`:
  - Reads `account_history` (and flattens nested structures).
  - Joins with `account_histories` for dispute status, payment history, late counts.
  - Adds derived fields: `account_age_months`, `is_obsolete`, `utilization_ratio`, `round` (from report when present).
- **Inquiries**: `get_inquiries_data(report)` + logic in `inquiry_handler.py`:
  - Parses `inquiry` from the report.
  - **Inquiry linking**: Tries to link hard inquiries to accounts opened in the same timeframe (e.g. within 30 days) to classify authorized vs. non-authorized.
  - Enriches with creditor, type, dates, and “tied to account” flags.
- **Public records**: `get_public_records_data(report)` from the report’s public-record structures.
- **Personal info**: `get_personal_info(report)` for name, SSN, address, etc., to compare with `users` later.
- **Credit scores**: `get_credit_scores_data(report)` for the coordinator and score summary.

This step produces **clean, flat structures** that the agents can work on. No “data slimming” yet; that happens only for the coordinator (see below).

### Step 3: Load Previous Snapshot (for M-O-M)

- Fetch the latest **non-deleted** `CreditProfileSnapshot` for the user.
- If it exists and has `analysis_summary`, use it as **previous_summary**.
- The coordinator will receive the **compact ledger string** (or the `ledger` field from the summary dict) so it can compare “this month” vs “last month.”

### Step 4: Run Specialized Agents in Parallel

- **Orchestrator**: `MultiAgentOrchestrator` in `violation_scanner.py`.
- **Personal info** is run first (single call): compare user record vs. report personal info; flag name/SSN/address discrepancies and identity-theft red flags.
- **Accounts, inquiries, public records** are then run **in parallel** via `ThreadPoolExecutor(max_workers=10)`:
  - One task per account → `orchestrator.analyze_account(...)`
  - One task per inquiry → `orchestrator.analyze_inquiry(...)`
  - One task per public record → `orchestrator.analyze_public_record(...)`

Each item is analyzed by the **relevant specialist(s)** (e.g. accounts get Accounts + State agent). Outputs are violations, counts, disputability, score impact, etc. See [How We Flag Things](#4-how-we-flag-things-the-multi-agent-system).

### Step 5: Coordinator Cross-Reference and Prioritize

- **Input**: Aggregated results for accounts, inquiries, and public records (after **slimming** for token limits), plus **previous_summary** (compact ledger) and credit scores.
- **Slimming**: `_slim_results_for_coordinator()` keeps only what’s needed for coordination: id, furnisher, type, and a bounded list of violations (law, severity, short description, a few evidence snippets). This keeps context size manageable for large reports (e.g. 200+ items).
- **Coordinator agent** (e.g. `llama-3.3-70b`):
  - Cross-references findings (e.g. same furnisher across accounts and public records).
  - Applies **month-over-month rules**: match current items to previous ITEM lines, increment round if still disputed, mark new vs. resolved.
  - Produces:
    - **master_violations_list** (prioritized, with dispute strategy and round)
    - **patterns_detected**
    - **cumulative_score_estimate** (conservative / realistic / optimistic)
    - **priority_actions** (immediate / short_term / long_term)
    - **month_over_month_changes** (new_violations, resolved_items, score_trend, escalated_rounds, etc.)
    - **executive_risk_summary** (counts and primary_exposure_areas).

So “how we flag” is: **specialists flag at item level; the coordinator flags patterns, rounds, and strategy at the report level.**

### Step 6: Build Compact Ledger and Summary

- The pipeline builds a **token-efficient ledger** (target: ≤ ~2,500 tokens) so that **next month’s** run can receive it as `previous_summary`.
- **Ledger format** (plain text, pipe-delimited lines):
  - **SUMMARY**: one line with month, state, item/violation counts, score estimates, trend, new/resolved counts.
  - **BUREAU**: one line per bureau with item count, violation count, high-priority count.
  - **PATTERN**: up to 5 patterns (truncated).
  - **ACTION_NOW / ACTION_ST**: up to 5 immediate + 3 short-term actions (truncated).
  - **PI**: up to 5 personal-info violations (severity|bureau|law|description).
  - **ITEM**: one line per disputed item (up to 60), format:  
    `ITEM A|id|furnisher|r=round|v=violations|hi=high_pri|d=disputability|imp=score_impact|law:sev,...`  
    (A = account, I = inquiry, P = public record; shortcodes for severity and type.)

This is stored inside `analysis_summary` (e.g. as `analysis_summary["ledger"]`) and optionally the full summary dict (with usage, model, etc.).

### Step 7: Save Snapshot and Return

- **Soft-delete** existing snapshots for the same user and same month (or same `identity_i_q_s_id`), so only one “current” snapshot per report/month remains active.
- **Create** a new `CreditProfileSnapshot` with:
  - `analysis_summary` (includes the ledger and metadata)
  - `general_summary` (executive risk summary + usage/cost)
  - `analysis_account_history` (full account results JSON string)
  - `analysis_inquiries`, `analysis_public_records` (lists of inquiry/PR results)
  - `analysis_personal_information` (PI result + usage)
  - `credit_score_summary` (one-liner from score summary agent)
  - `urgent_action_count`, `identity_i_q_s_id`, `analysis_id` (link to previous snapshot), etc.
- Return the full result (metadata, summary, detailed_results, coordinator_report, usage, etc.) to the client.

After this, **letters and dashboards use this snapshot**; they do not re-run the violation pipeline.

---

## 4. How We Flag Things: The Multi-Agent System

### Agent Roles

| Agent | Responsibility | What it flags |
|-------|----------------|---------------|
| **Accounts Agent** | FCRA (accuracy, obsolescence), METRO-2 reporting, TILA (revolving) | Inaccurate or stale tradelines, wrong dates, balance/limit errors, obsolete accounts. |
| **Inquiries Agent** | Hard inquiries, authorization, permissible purpose | Unauthorized or excessive inquiries; uses inquiry–account linking from `inquiry_handler`. |
| **Public Records Agent** | Bankruptcies, judgments, liens | Incorrect dates, status, amounts; reporting rule violations. |
| **State-Specific Agent** | State SOL and consumer laws (e.g. NY GBL, CA Rosenthal) | State-law violations and SOL-based arguments. |
| **Personal Info Agent** | Name, SSN, address consistency | Mismatches between user record and report that may indicate identity or mixed-file issues. |
| **Coordinator** | Cross-reference, prioritize, M-O-M, strategy | Rounds, new/resolved, score trend, patterns, executive risk summary, dispute strategy. |
| **Score Summary Agent** | One-liner interpretation of scores | Used for `credit_score_summary` only; not violation flagging. |

### Orchestration

- **MultiAgentOrchestrator** owns all agents and the flow.
- **Per-item analysis**:
  - Accounts: Accounts Agent + State Agent (with `dispute_round`, dates, SOL).
  - Inquiries: Inquiries Agent (with inquiry context and, when available, “tied to account”).
  - Public records: Public Records Agent + State Agent.
- **Parallelism**: `ThreadPoolExecutor` submits one future per account, per inquiry, per public record; results are collected and then passed to the coordinator.
- **Coordinator** runs once per run, with slimmed item-level results + previous ledger + scores. It does not re-analyze raw report data; it only cross-references and prioritizes.

So “how we flag” is: **specialist agents flag at the item level using law and context; the coordinator flags at the report level (rounds, trends, patterns, strategy) and produces the master list and risk summary.**

---

## 5. Month-over-Month (M-O-M) Intelligence

M-O-M is what makes each **round** of disputes context-aware and efficient.

### Why It Matters

- Users often re-pull reports (e.g. monthly). The same account may still show the same error (still in dispute) or may have been corrected (resolved).
- We need to:
  - **Track rounds**: first dispute = round 1; if the item is still wrong next month, escalate to “failure to re-investigate” (round 2+).
  - **Avoid re-explaining from scratch**: the coordinator should know “this item was already disputed last month” and adjust strategy (e.g. stronger language, CFPB, attorney).
  - **Measure progress**: new vs. resolved violations, score trend (improving/stable/declining).

### How We Do It

1. **Store a compact ledger** in each snapshot’s `analysis_summary` (see Step 6 above). The ledger is a short, pipe-delimited text (SUMMARY, BUREAU, PATTERN, ACTION_*, PI, ITEM lines). Item lines look like:  
   `ITEM A|id|furnisher|r=1|v=3|hi=1|d=H|imp=15|FCRA§611:H,Metro2:M`

2. **Next run**: We load the latest previous snapshot and pass `previous_summary` (or `previous_summary["ledger"]`) into the **Coordinator** prompt.

3. **Coordinator instructions** (in the prompt):
   - Parse the previous SUMMARY and ITEM lines.
   - For each **current** violation item:
     - If it appears in **previous** ITEM lines → still disputed → **increment round** (e.g. r=1 → r=2) and adapt strategy (e.g. “failure to re-investigate”).
     - If it does **not** appear in current results but was in previous ITEM lines → treat as **potentially resolved**.
   - For each current violation item **not** in previous ITEM lines → **new this month**.
   - Use BUREAU lines to see if bureau-level violation counts went up or down.
   - Use PATTERN / ACTION_* lines to see if past patterns or recommended actions are still relevant.
   - Set **month_over_month_changes**: `new_violations`, `resolved_items`, `score_trend`, `newly_added_accounts`, `resolved_accounts`, `escalated_rounds`, `persistent_patterns`.

4. **Efficiency**: The ledger is kept small (capped items, truncated text). So round-over-round we **reuse** a compact context instead of re-sending the full previous report or full JSON. That keeps prompts smaller and reasoning focused on “what changed” and “what round is this.”

In short: **we use M-O-M to make each analysis round aware of the previous one, escalate rounds when items are still disputed, and keep context token-efficient so the dispute-letter process can stay fast and consistent.**

---

## 6. Why This Makes Letter Generation Faster

- **Letter API (e.g. letters_v2)** does **not** run violation detection. It:
  - Loads the latest **CreditProfileSnapshot** for the user.
  - Reads `analysis_account_history`, `analysis_inquiries`, `analysis_public_records` (and for PI letters, `analysis_personal_information`).
  - **Matches** the letter request’s accounts/inquiries/records to these pre-flagged results (e.g. by id, furnisher, account_number, date_opened).
  - Maps engine violation format (law, section, description, severity) to the letter format (key_statutes, exact_citations, dispute_reason).
  - Runs **only** the letter-generation agents (tone, structure, wording), using the pre-flagged violations as input.

So at letter time we do **matching + formatting + generation**, not legal re-analysis. That’s why dispute letter creation is faster and more predictable.

---

## 7. Data We Store: The Snapshot

**Model**: `CreditProfileSnapshot` (table `report_ai_analysis`).

| Field | Purpose |
|-------|--------|
| `user_id` | Owner of the report. |
| `identity_i_q_s_id` | Link to the credit report row. |
| `analysis_summary` | JSON: `ledger` (compact M-O-M string), `usage`, `model`. |
| `general_summary` | JSON: executive_risk_summary result, usage, cost. |
| `analysis_account_history` | Text (JSON string): full list of account-level analysis results. |
| `analysis_inquiries` | JSON: list of inquiry-level results. |
| `analysis_public_records` | JSON: list of public-record-level results. |
| `analysis_personal_information` | JSON: PI analysis result + usage. |
| `analysis_progress` | JSON: progressive run state (`overall`, per-category `status`, `run_meta`, etc.). |
| `credit_score_summary` | Text: one-liner from score summary agent. |
| `urgent_action_count` | Count of high-priority items (for dashboards). |
| `health_score` | 0–100 “dispute health” (optional). |
| `analysis_id` | FK to previous snapshot (chain for M-O-M). |
| `created_at`, `updated_at`, `deleted_at` | Lifecycle; soft-delete used so only one active snapshot per user/month/report. |

The **dashboard** and **letter API** read from these fields; they do not call the violation pipeline again for the same report.

---

## 8. Key Components Reference

| Component | Location | Role |
|-----------|----------|------|
| **Main pipeline** | `violation_scanner.run_multi_agent_analysis` | Entry point: load report, run orchestrator, build ledger, save snapshot. |
| **Orchestrator** | `violation_scanner.MultiAgentOrchestrator` | Holds all agents; runs parallel item analysis and coordinator. |
| **Agent definitions & prompts** | `violation_scanner.py` (e.g. `AGENT_PROMPTS`, agent classes) | Accounts, Inquiries, Public Records, State, Personal Info, Coordinator, Score Summary. |
| **Data enrichment** | `utils.enrich_account_data`, `get_inquiries_data`, `get_public_records_data`, `get_personal_info`, `get_credit_scores_data` | Parse and enrich from `identity_i_q_s` and related tables. |
| **Inquiry linking** | `inquiry_handler` (parse, classify, authorize) | Link inquiries to accounts; used by Inquiries Agent. |
| **Snapshot model** | `models.CreditProfileSnapshot` | Schema for stored analysis. |
| **Views** | `views.analyze_credit_report`, `views.flag_violations_v2` | HTTP entry points for analysis; optional reshape for violation-scanner frontend. |
| **Letter consumption** | `letter_api.utils.letters_v2` (and PI letter v2) | Fetch snapshot, match payload to analysis, transform violations, generate letters. |

### Security and Consistency

- **Status dictionary**: Technical values (e.g. `bureau_dispute_status: 3`) are mapped to human-readable labels (e.g. “Currently in Dispute”) so user-facing copy stays consistent and we don’t leak raw DB/field names.
- **Prompt rules**: Agents are instructed not to return raw field names or internal IDs in user-facing text; the letter and UI layers use the snapshot’s structured output.

---

## Summary

- **Shift**: We moved from analyzing violations **while making letters** to **flagging everything when the credit report is imported** and saving it in a **CreditProfileSnapshot**.
- **How we flag**: **Multi-agent pipeline**—enriched report data is analyzed by specialized agents in parallel (accounts, inquiries, public records, state, personal info), then a **Coordinator** cross-references, prioritizes, and applies **M-O-M** rules using a compact **ledger** from the previous snapshot.
- **M-O-M**: The ledger (SUMMARY, BUREAU, PATTERN, ACTION_*, PI, ITEM lines) is stored each run and injected into the next run’s coordinator so we get **round escalation**, **new/resolved** detection, and **score trend** without re-sending full reports.
- **Result**: **Faster letter generation** (letter API only matches and formats pre-flagged data), **consistent round-over-round context**, and a **single source of truth** for violations and strategy per report.
