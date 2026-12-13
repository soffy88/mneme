"""Question-bank admission, incentive isolation and age-scan contracts
(zx-study G1-G3, clean rewrite).

Method adapted from 132465798a/zx-study (正贤学习平台, MIT, Copyright
(c) 2026 正贤, https://github.com/132465798a/zx-study), approved by Soffy
2026-12-14 ("接 G1-G3 三项") from the review report
zx审查与Mneme对照.md. Source files consulted: electron/db/generators/
runtime.ts (deficit-only top-up), the generators' fixed-seed PRNG
discipline, electron/db/schema.ts (fingerprint unique index, source
labels), electron/db/repositories/incentive.repo.ts (point_ledger +
hasLedger idempotency) and levels.repo.ts (unlock rules), and
scripts/check-bank.cjs (bank health check incl. age-inappropriate word
scan). This is a clean Python rewrite of the *methods* only: no upstream
code, no question bank, no reference wordlists, no audio and no ASR
model were copied or imported. The upstream question bank is explicitly
not MIT (README: content from public datasets, copyright with the
original authors) and none of it enters Mneme through this module.

What each contract is, and what it is not:

- G1 deterministic question-generator admission (q1-q7): Mneme's
  canonical set is elementary-heavy but has no parametric
  question-generation layer (oral arithmetic, column arithmetic, unit
  conversion). This gate registers a generator (declared RNG/seed
  discipline), proves same-seed reproducibility, fingerprints every
  generated question for dedup against the bank, forces source
  attribution, caps runtime generation at the declared deficit, and
  runs an admission health check (answer recomputation where a solver
  is declared, KU reference resolves, grade/type coverage). It is not
  a generator: it ships no question templates. Generated questions
  enter as draft pending curriculum mapping + human review; nothing
  here lets generated content bypass that.
- G2 incentive-ledger / mastery isolation (i1-i5): Mneme has no
  incentive layer yet; this contract must exist before one is built.
  Ledger entries are append-only, settlement is idempotent on
  (user, reason, ref), and incentive state (points, badges, unlocks,
  streaks, levels) can never be written into mastery or the evidence
  chain, nor phrased as mastery evidence. The "what counts as
  evidence" side reuses byoungd G1/G2's MASTERY_WRITE_SOURCES
  (direct_accuracy, bkt, fsrs) from services.learner_evidence; this
  module does not redefine mastery thresholds.
- G3 age-appropriateness scan (a1-a4): pre-admission scan of
  stem/answer/wordlist fields for low-grade content plus a
  grade x question-type coverage check. The upstream blacklist is
  coarse whole-word matching and false-positives on normal language
  questions, so the wordlist here is caller-supplied config with
  provenance; the small starter set below is marked as such and is
  not the upstream list. A scan hit blocks admission pending named
  human review -- it never silently passes and never silently
  deletes content.

Pure functions: no DB, no network, no LLM. Fail-closed throughout:
missing declarations fail the gate rather than skipping the check.
"""

from __future__ import annotations

import hashlib
import unicodedata
from typing import Any, Mapping, Optional, Sequence

from services.learner_evidence import MASTERY_WRITE_SOURCES

# ── shared helpers ────────────────────────────────────────────────────────


def _issue(issues: list, gate: str, field: str, code: str, message: str) -> None:
    issues.append({"gate": gate, "field": field, "code": code, "message": message})


def _non_empty_str(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _result(issues: list) -> dict:
    return {"passed": not issues, "issues": issues}


def _as_mapping(value: object) -> Optional[Mapping[str, Any]]:
    return value if isinstance(value, Mapping) else None


def _normalize_text(value: object) -> str:
    """NFKC + whitespace collapse + casefold, for fingerprint/scan use."""
    if not isinstance(value, str):
        return ""
    text = unicodedata.normalize("NFKC", value)
    return " ".join(text.split()).casefold()


# ── G1: deterministic question-generator admission ───────────────────────

GENERATOR_SOURCE_PREFIX = "generator:"
"""Every generated question's source starts with this; nothing generated
may claim a curated/human source."""

GENERATED_STATUSES = frozenset({"draft", "pending_review"})
"""The only statuses a generated question may enter with. Approval is a
human act recorded elsewhere, never a generator output."""

CURATED_SOURCE_CLAIMS = frozenset(
    {"curated", "human", "human_authored", "teacher", "textbook", "exam"}
)


def compute_question_fingerprint(question: Mapping[str, Any]) -> str:
    """Content fingerprint over normalized stem/answer/options.

    Options are sorted so option order does not mint a new identity;
    subject/grade/type are included so the same stem in a different
    grade is a different bank item (upstream discipline, re-derived).
    """
    options = question.get("options") or []
    normalized_options = sorted(_normalize_text(o) for o in options)
    parts = [
        _normalize_text(question.get("subject")),
        str(question.get("grade") or ""),
        _normalize_text(question.get("type")),
        _normalize_text(question.get("stem")),
        _normalize_text(question.get("answer")),
        "|".join(normalized_options),
    ]
    return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()


def verify_generator_registration(generator: object) -> dict:
    """q1: a generator must declare identity and RNG/seed discipline."""
    issues: list = []
    gen = _as_mapping(generator)
    if gen is None:
        _issue(
            issues, "q1", "generator", "not_an_object", "generator must be an object"
        )
        return _result(issues)
    for field in ("generator_id", "version"):
        if not _non_empty_str(gen.get(field)):
            _issue(
                issues,
                "q1",
                f"generator.{field}",
                "missing_field",
                f"generator.{field} must be a non-empty string",
            )
    rng = _as_mapping(gen.get("rng"))
    if rng is None:
        _issue(
            issues,
            "q1",
            "generator.rng",
            "missing_rng_discipline",
            "generator must declare its RNG discipline (algorithm + seed); "
            "undeclared randomness cannot be admitted",
        )
    else:
        if not _non_empty_str(rng.get("algorithm")):
            _issue(
                issues,
                "q1",
                "generator.rng.algorithm",
                "missing_rng_algorithm",
                "rng.algorithm must name the PRNG (e.g. mulberry32, pcg64)",
            )
        if rng.get("seed_required") is not True:
            _issue(
                issues,
                "q1",
                "generator.rng.seed_required",
                "seed_not_required",
                "rng.seed_required must be true: every run takes an explicit seed",
            )
        if rng.get("deterministic") is not True:
            _issue(
                issues,
                "q1",
                "generator.rng.deterministic",
                "not_deterministic",
                "rng.deterministic must be true: same generator + seed + params "
                "must produce byte-identical questions",
            )
    for field in ("subjects", "grades", "types"):
        value = gen.get(field)
        if not isinstance(value, Sequence) or isinstance(value, str) or not value:
            _issue(
                issues,
                "q1",
                f"generator.{field}",
                "missing_coverage",
                f"generator.{field} must declare a non-empty coverage list",
            )
    if "solver" not in gen:
        _issue(
            issues,
            "q1",
            "generator.solver",
            "solver_undeclared",
            "generator must declare solver (a solver id) or explicitly null; "
            "null means every answer needs named human checking at admission",
        )
    elif gen.get("solver") is not None and not _non_empty_str(gen.get("solver")):
        _issue(
            issues,
            "q1",
            "generator.solver",
            "solver_undeclared",
            "generator.solver must be a non-empty solver id or null",
        )
    return _result(issues)


def verify_seed_reproducibility(runs: object) -> dict:
    """q2: two runs of same generator+seed+params must be identical.

    ``runs`` is a list of two run records, each with generator_id, seed,
    params (a mapping) and questions (the produced batch). Fingerprints
    of the two batches must match as ordered lists -- same seed, same
    output, byte for byte.
    """
    issues: list = []
    if not isinstance(runs, Sequence) or isinstance(runs, str) or len(runs) != 2:
        _issue(
            issues,
            "q2",
            "runs",
            "need_two_runs",
            "reproducibility proof needs exactly two runs of the same seed",
        )
        return _result(issues)
    parsed = []
    for idx, run in enumerate(runs):
        record = _as_mapping(run)
        if record is None:
            _issue(
                issues, "q2", f"runs[{idx}]", "not_an_object", "run must be an object"
            )
            continue
        for field in ("generator_id", "seed"):
            if record.get(field) in (None, ""):
                _issue(
                    issues,
                    "q2",
                    f"runs[{idx}].{field}",
                    "missing_field",
                    f"runs[{idx}].{field} is required for the reproducibility proof",
                )
        if not isinstance(record.get("questions"), Sequence) or isinstance(
            record.get("questions"), str
        ):
            _issue(
                issues,
                "q2",
                f"runs[{idx}].questions",
                "missing_questions",
                "run.questions must be the produced batch (a list)",
            )
        parsed.append(record)
    if issues:
        return _result(issues)
    first, second = parsed
    if first.get("generator_id") != second.get("generator_id"):
        _issue(
            issues,
            "q2",
            "runs",
            "generator_mismatch",
            "both runs must be the same generator",
        )
    if first.get("seed") != second.get("seed"):
        _issue(
            issues,
            "q2",
            "runs",
            "seed_mismatch",
            "both runs must use the same seed; different seeds prove nothing",
        )
    if (first.get("params") or {}) != (second.get("params") or {}):
        _issue(
            issues,
            "q2",
            "runs",
            "params_mismatch",
            "both runs must use identical params",
        )
    if issues:
        return _result(issues)
    fingerprints = [
        [compute_question_fingerprint(q) for q in run["questions"]]
        for run in (first, second)
    ]
    if fingerprints[0] != fingerprints[1]:
        _issue(
            issues,
            "q2",
            "runs",
            "nondeterministic_output",
            "same generator + seed + params produced different questions; "
            "the generator is not deterministic and cannot be admitted",
        )
    return _result(issues)


def _answers_match(declared: object, recomputed: object) -> bool:
    """Normalized string equality, with numeric tolerance as a fallback."""
    left, right = _normalize_text(declared), _normalize_text(recomputed)
    if left == right:
        return True
    try:
        return abs(float(left) - float(right)) <= 1e-6
    except ValueError:
        return False


def verify_generated_batch(
    generator: object,
    questions: object,
    *,
    existing_fingerprints: Optional[set] = None,
    canonical_ku_ids: Optional[set] = None,
    recomputed_answers: Optional[Mapping[str, Any]] = None,
    human_answer_reviewer: Optional[str] = None,
) -> dict:
    """q3-q4 + q6-q7: admission health check for one generated batch.

    - q3 fingerprint dedup: unique within the batch and no collision
      with ``existing_fingerprints`` (the bank). The existing set must
      be supplied; unknown bank state fails closed.
    - q4 source attribution: every question's source is
      ``generator:<id>`` (optionally ``@<version>``); curated/human
      claims are rejected.
    - q6 health: non-empty stem/answer, ku_id resolves in
      ``canonical_ku_ids`` (must be supplied), subject/grade/type
      inside the generator's declared coverage, and answer
      recomputation: if the generator declares a solver,
      ``recomputed_answers`` (fingerprint -> answer) must cover every
      question and match; if it declares none, a named
      ``human_answer_reviewer`` is required instead.
    - q7 review gate: status draft/pending_review only, curriculum
      mapping present (ku_id), and no self-approval -- a reviewer
      field equal to the generator id is rejected.
    """
    issues: list = []
    registration = verify_generator_registration(generator)
    if not registration["passed"]:
        return registration
    gen = _as_mapping(generator)
    assert gen is not None
    generator_id = gen["generator_id"]
    if (
        not isinstance(questions, Sequence)
        or isinstance(questions, str)
        or not questions
    ):
        _issue(
            issues,
            "q6",
            "questions",
            "empty_batch",
            "generated batch must be a non-empty list",
        )
        return _result(issues)
    if existing_fingerprints is None:
        _issue(
            issues,
            "q3",
            "existing_fingerprints",
            "bank_state_unknown",
            "existing bank fingerprints must be supplied; dedup against an "
            "unknown bank state fails closed",
        )
    if canonical_ku_ids is None:
        _issue(
            issues,
            "q6",
            "canonical_ku_ids",
            "canonical_set_unknown",
            "canonical KU id set must be supplied so ku_id resolution is real",
        )
    solver = gen.get("solver")
    if solver is not None and recomputed_answers is None:
        _issue(
            issues,
            "q6",
            "recomputed_answers",
            "recomputation_missing",
            "generator declares a solver, so recomputed answers must be supplied",
        )
    if solver is None and not _non_empty_str(human_answer_reviewer):
        _issue(
            issues,
            "q6",
            "human_answer_reviewer",
            "answer_check_missing",
            "generator declares no solver, so a named human answer reviewer "
            "is required; generated answers are never taken on trust",
        )

    seen: dict = {}
    for idx, raw in enumerate(questions):
        field = f"questions[{idx}]"
        question = _as_mapping(raw)
        if question is None:
            _issue(issues, "q6", field, "not_an_object", "question must be an object")
            continue
        fingerprint = compute_question_fingerprint(question)
        if question.get("fingerprint") not in (None, fingerprint):
            _issue(
                issues,
                "q3",
                f"{field}.fingerprint",
                "fingerprint_mismatch",
                "declared fingerprint does not match the computed content "
                "fingerprint; fingerprints are computed, never asserted",
            )
        if fingerprint in seen:
            _issue(
                issues,
                "q3",
                field,
                "duplicate_in_batch",
                f"question duplicates questions[{seen[fingerprint]}] by content "
                "fingerprint",
            )
        else:
            seen[fingerprint] = idx
        if existing_fingerprints is not None and fingerprint in existing_fingerprints:
            _issue(
                issues,
                "q3",
                field,
                "fingerprint_collision",
                "generated question collides with an existing bank fingerprint",
            )

        source = question.get("source")
        expected = f"{GENERATOR_SOURCE_PREFIX}{generator_id}"
        if not _non_empty_str(source):
            _issue(
                issues,
                "q4",
                f"{field}.source",
                "missing_source",
                "generated question must carry source attribution",
            )
        elif _normalize_text(source) in CURATED_SOURCE_CLAIMS or not (
            source == expected or source.startswith(expected + "@")
        ):
            _issue(
                issues,
                "q4",
                f"{field}.source",
                "source_masquerade",
                f"generated question source must be {expected} (optionally "
                "@version); it must never masquerade as curated/human-authored",
            )

        if not _non_empty_str(question.get("stem")):
            _issue(
                issues, "q6", f"{field}.stem", "empty_stem", "stem must be non-empty"
            )
        if not _non_empty_str(question.get("answer")) and not isinstance(
            question.get("answer"), (int, float)
        ):
            _issue(
                issues,
                "q6",
                f"{field}.answer",
                "empty_answer",
                "answer must be present",
            )
        ku_id = question.get("ku_id")
        if not _non_empty_str(ku_id):
            _issue(
                issues,
                "q7",
                f"{field}.ku_id",
                "missing_curriculum_mapping",
                "generated question must map to a canonical KU before admission",
            )
        elif canonical_ku_ids is not None and ku_id not in canonical_ku_ids:
            _issue(
                issues,
                "q6",
                f"{field}.ku_id",
                "ku_not_in_canonical_set",
                "ku_id does not resolve in the canonical set",
            )
        for key, coverage_field in (
            ("subject", "subjects"),
            ("grade", "grades"),
            ("type", "types"),
        ):
            if question.get(key) not in (gen.get(coverage_field) or []):
                _issue(
                    issues,
                    "q6",
                    f"{field}.{key}",
                    "outside_declared_coverage",
                    f"question {key} is outside the generator's declared "
                    f"{coverage_field} coverage",
                )
        if solver is not None and recomputed_answers is not None:
            if fingerprint not in recomputed_answers:
                _issue(
                    issues,
                    "q6",
                    field,
                    "answer_not_recomputed",
                    "declared solver did not recompute this question's answer",
                )
            elif not _answers_match(
                question.get("answer"), recomputed_answers[fingerprint]
            ):
                _issue(
                    issues,
                    "q6",
                    f"{field}.answer",
                    "answer_recomputation_mismatch",
                    "declared answer does not match the solver's recomputation",
                )

        status = question.get("status", "draft")
        if status not in GENERATED_STATUSES:
            _issue(
                issues,
                "q7",
                f"{field}.status",
                "generated_not_draft",
                "generated questions enter as draft/pending_review only; "
                "approval is a named human act, never a generator output",
            )
        reviewer = question.get("reviewer") or question.get("approved_by")
        if reviewer is not None and (
            not _non_empty_str(reviewer) or reviewer == generator_id
        ):
            _issue(
                issues,
                "q7",
                f"{field}.reviewer",
                "self_approval",
                "reviewer must be a named human, never the generator itself",
            )
    return _result(issues)


def verify_deficit_topup(request: object) -> dict:
    """q5: runtime generation may only fill a declared deficit.

    ``request`` declares target_count (per KU/type cell), current_count
    and requested_count. Requesting more than the deficit, or omitting
    the target (unbounded generation), fails.
    """
    issues: list = []
    req = _as_mapping(request)
    if req is None:
        _issue(issues, "q5", "request", "not_an_object", "request must be an object")
        return _result(issues)
    for field in ("ku_id", "type"):
        if not _non_empty_str(req.get(field)):
            _issue(
                issues,
                "q5",
                f"request.{field}",
                "missing_field",
                f"request.{field} must name the cell being topped up",
            )
    target, current, requested = (
        req.get("target_count"),
        req.get("current_count"),
        req.get("requested_count"),
    )
    for field, value in (
        ("target_count", target),
        ("current_count", current),
        ("requested_count", requested),
    ):
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            _issue(
                issues,
                "q5",
                f"request.{field}",
                "invalid_count",
                f"request.{field} must be a non-negative integer; an undeclared "
                "target is unbounded generation and is rejected",
            )
    if issues:
        return _result(issues)
    deficit = max(0, target - current)
    if requested > deficit:
        _issue(
            issues,
            "q5",
            "request.requested_count",
            "exceeds_deficit",
            f"requested {requested} but deficit is {deficit} "
            f"(target {target}, current {current}); generation fills the "
            "deficit only, never stockpiles",
        )
    if requested == 0:
        _issue(
            issues,
            "q5",
            "request.requested_count",
            "empty_topup",
            "a top-up request for zero questions is not a top-up",
        )
    return _result(issues)


# ── G2: incentive-ledger / mastery isolation ─────────────────────────────

INCENTIVE_FIELDS = frozenset(
    {
        "points",
        "growth_points",
        "badge",
        "badges",
        "unlock",
        "unlocked",
        "streak",
        "level",
        "combo",
        "achievement",
        "achievements",
    }
)
"""Incentive state vocabulary. None of it is mastery evidence, ever."""


def _ledger_key(entry: Mapping[str, Any]) -> tuple:
    return (entry.get("user_id"), entry.get("reason"), entry.get("ref"))


def verify_ledger_append(existing_entries: object, new_entries: object) -> dict:
    """i1-i2 + i5: append-only, idempotent settlement, entry shape.

    Existing entries are immutable: a new entry may not reuse an
    existing entry_id with different content (that is a mutation), and
    deletions are expressed only as compensating entries
    (``compensates`` naming the original entry_id, opposite-sign
    amount). Settlement idempotency key is (user_id, reason, ref):
    the same key twice -- against the existing ledger or within the
    new batch -- is a double-pay and fails.
    """
    issues: list = []
    for name, value in (
        ("existing_entries", existing_entries),
        ("new_entries", new_entries),
    ):
        if not isinstance(value, Sequence) or isinstance(value, str):
            _issue(
                issues,
                "i1",
                name,
                "not_a_list",
                f"{name} must be a list of ledger entries",
            )
    if issues:
        return _result(issues)
    existing_by_id: dict = {}
    seen_keys: dict = {}
    for idx, raw in enumerate(existing_entries):
        entry = _as_mapping(raw)
        if entry is None:
            _issue(
                issues,
                "i1",
                f"existing_entries[{idx}]",
                "not_an_object",
                "ledger entry must be an object",
            )
            continue
        if _non_empty_str(entry.get("entry_id")):
            existing_by_id[entry["entry_id"]] = entry
        seen_keys[_ledger_key(entry)] = f"existing_entries[{idx}]"
    if not new_entries:
        _issue(
            issues,
            "i1",
            "new_entries",
            "empty_append",
            "appending zero entries is not an append",
        )
        return _result(issues)
    for idx, raw in enumerate(new_entries):
        field = f"new_entries[{idx}]"
        entry = _as_mapping(raw)
        if entry is None:
            _issue(
                issues, "i5", field, "not_an_object", "ledger entry must be an object"
            )
            continue
        for key in ("entry_id", "user_id", "reason", "ref"):
            if not _non_empty_str(entry.get(key)):
                _issue(
                    issues,
                    "i5",
                    f"{field}.{key}",
                    "missing_field",
                    f"ledger entry {key} must be a non-empty string",
                )
        amount = entry.get("amount")
        if not isinstance(amount, int) or isinstance(amount, bool) or amount == 0:
            _issue(
                issues,
                "i5",
                f"{field}.amount",
                "invalid_amount",
                "ledger amount must be a non-zero integer",
            )
        if entry.get("deleted") is True or entry.get("mutates") is not None:
            _issue(
                issues,
                "i1",
                field,
                "ledger_mutation",
                "ledger is append-only: past entries are never mutated or "
                "deleted; corrections are new compensating entries",
            )
        entry_id = entry.get("entry_id")
        if _non_empty_str(entry_id) and entry_id in existing_by_id:
            if dict(entry) != dict(existing_by_id[entry_id]):
                _issue(
                    issues,
                    "i1",
                    f"{field}.entry_id",
                    "ledger_mutation",
                    "entry_id already exists with different content; rewriting "
                    "history is rejected",
                )
            else:
                _issue(
                    issues,
                    "i2",
                    f"{field}.entry_id",
                    "duplicate_entry",
                    "entry already in the ledger; re-appending is a double-pay",
                )
        compensates = entry.get("compensates")
        if compensates is not None:
            original = existing_by_id.get(compensates)
            if original is None:
                _issue(
                    issues,
                    "i1",
                    f"{field}.compensates",
                    "compensates_unknown",
                    "compensating entry must name an existing entry_id",
                )
            elif isinstance(amount, int) and isinstance(original.get("amount"), int):
                if amount != -original["amount"]:
                    _issue(
                        issues,
                        "i1",
                        f"{field}.amount",
                        "compensation_not_opposite",
                        "compensating amount must exactly reverse the original",
                    )
        key = _ledger_key(entry)
        if all(_non_empty_str(part) for part in key):
            if key in seen_keys:
                _issue(
                    issues,
                    "i2",
                    field,
                    "duplicate_settlement",
                    f"(user, reason, ref) already settled at {seen_keys[key]}; "
                    "settlement is idempotent and cannot double-pay",
                )
            else:
                seen_keys[key] = field
    return _result(issues)


def verify_mastery_isolation(record: object) -> dict:
    """i3-i4: incentive state can never back a mastery write or claim.

    A mastery/evidence record must name its basis, and the basis must
    be one of byoungd G2's MASTERY_WRITE_SOURCES (direct_accuracy,
    bkt, fsrs). Incentive fields present as evidence, an incentive
    basis, or claim phrasing that presents unlock/badge/streak state
    as mastery all fail.
    """
    issues: list = []
    rec = _as_mapping(record)
    if rec is None:
        _issue(issues, "i3", "record", "not_an_object", "record must be an object")
        return _result(issues)
    basis = rec.get("basis") or rec.get("source")
    if not _non_empty_str(basis):
        _issue(
            issues,
            "i3",
            "record.basis",
            "missing_basis",
            "mastery record must name its evidence basis",
        )
    elif basis in INCENTIVE_FIELDS or basis.startswith("incentive"):
        _issue(
            issues,
            "i3",
            "record.basis",
            "incentive_as_mastery_basis",
            "incentive state (points/badges/unlocks/streaks) can never be "
            "the basis of a mastery write",
        )
    elif basis not in MASTERY_WRITE_SOURCES:
        _issue(
            issues,
            "i3",
            "record.basis",
            "basis_not_allowed",
            "mastery may only be written from "
            + ", ".join(sorted(MASTERY_WRITE_SOURCES))
            + " (byoungd G2 single source)",
        )
    evidence = _as_mapping(rec.get("evidence")) or {}
    for key in sorted(set(evidence) & INCENTIVE_FIELDS):
        _issue(
            issues,
            "i3",
            f"record.evidence.{key}",
            "incentive_in_evidence",
            "incentive values must never be written into the evidence chain",
        )
    for key in sorted(set(rec) & INCENTIVE_FIELDS):
        _issue(
            issues,
            "i3",
            f"record.{key}",
            "incentive_in_mastery_record",
            "incentive state does not belong in a mastery record",
        )
    claim = _normalize_text(rec.get("claim"))
    if claim and ("master" in claim or "掌握" in claim):
        incentive_terms = (
            "badge",
            "unlock",
            "streak",
            "points",
            "level",
            "徽章",
            "解锁",
            "连击",
            "成长值",
            "等级",
        )
        if any(term in claim for term in incentive_terms):
            _issue(
                issues,
                "i4",
                "record.claim",
                "incentive_phrased_as_mastery",
                "unlock/badge/streak state must never be phrased as mastery "
                "evidence; gameplay state is not a learning claim",
            )
    if rec.get("claim_type") == "mastery" and (
        rec.get("incentive_ref") is not None or basis in INCENTIVE_FIELDS
    ):
        _issue(
            issues,
            "i4",
            "record.claim_type",
            "incentive_typed_as_mastery",
            "a mastery claim typed on incentive state is rejected",
        )
    return _result(issues)


# ── G3: age-appropriateness scan ─────────────────────────────────────────

STARTER_AGE_WORDLIST = (
    "赌博",
    "酒精",
    "香烟",
    "暴力",
    "血腥",
    "自杀",
    "毒品",
    "色情",
)
"""STARTER SET ONLY -- eight generic terms to exercise the gate shape.

This is not the upstream 33-word blacklist (not copied) and is not
sufficient for production: a real wordlist is caller-supplied config
with provenance, human-reviewed, because coarse whole-word matching
false-positives on normal language material. Hits block admission
pending named human review; they never auto-delete content.
"""

SCAN_FIELDS = ("stem", "answer", "wordlist_entry")


def verify_age_scan(
    items: object,
    *,
    wordlist: Optional[Sequence[str]] = None,
    wordlist_provenance: Optional[Mapping[str, Any]] = None,
    overrides: Optional[Mapping[str, Any]] = None,
) -> dict:
    """a1-a2 + a4: scan low-grade content; hits block pending review.

    ``items`` are content records with stem/answer/wordlist_entry
    fields and an ``item_id``. ``wordlist`` is caller-supplied config
    with provenance (source + version + reviewed_by); omitting it
    fails closed. Passing ``wordlist="starter"`` explicitly opts into
    the marked starter set for shape testing only.
    ``overrides`` maps item_id -> {reviewer, reason}; an override
    without a named human reviewer and reason does not clear a hit.
    """
    issues: list = []
    if wordlist is None:
        _issue(
            issues,
            "a4",
            "wordlist",
            "wordlist_missing",
            "age-scan wordlist must be caller-supplied config; the starter "
            "set is opt-in only and never a silent default",
        )
        return _result(issues)
    if isinstance(wordlist, str):
        if wordlist != "starter":
            _issue(
                issues,
                "a4",
                "wordlist",
                "wordlist_unknown",
                "wordlist must be a term list or the explicit 'starter' opt-in",
            )
            return _result(issues)
        terms = list(STARTER_AGE_WORDLIST)
    else:
        terms = [t for t in wordlist if _non_empty_str(t)]
        if not terms:
            _issue(
                issues,
                "a4",
                "wordlist",
                "wordlist_empty",
                "an empty wordlist scans nothing and admits everything",
            )
            return _result(issues)
        provenance = _as_mapping(wordlist_provenance)
        if provenance is None or not all(
            _non_empty_str(provenance.get(key))
            for key in ("source", "version", "reviewed_by")
        ):
            _issue(
                issues,
                "a4",
                "wordlist_provenance",
                "wordlist_provenance_missing",
                "caller wordlist must declare source, version and a named "
                "human reviewer (reviewed_by)",
            )
            return _result(issues)
    if not isinstance(items, Sequence) or isinstance(items, str) or not items:
        _issue(
            issues,
            "a1",
            "items",
            "empty_items",
            "age scan needs a non-empty list of content items",
        )
        return _result(issues)
    normalized_terms = [(term, _normalize_text(term)) for term in terms]
    overrides = overrides or {}
    for idx, raw in enumerate(items):
        field = f"items[{idx}]"
        item = _as_mapping(raw)
        if item is None:
            _issue(issues, "a1", field, "not_an_object", "item must be an object")
            continue
        item_id = item.get("item_id")
        hits = []
        for scan_field in SCAN_FIELDS:
            text = _normalize_text(item.get(scan_field))
            if not text:
                continue
            for term, normalized in normalized_terms:
                if normalized and normalized in text:
                    hits.append((scan_field, term))
        if not hits:
            continue
        override = (
            _as_mapping(overrides.get(item_id)) if _non_empty_str(item_id) else None
        )
        if (
            override is not None
            and _non_empty_str(override.get("reviewer"))
            and _non_empty_str(override.get("reason"))
        ):
            continue  # named human reviewed this exact item; hit stands recorded upstream
        if override is not None:
            _issue(
                issues,
                "a2",
                f"{field}.override",
                "override_unnamed",
                "scan override requires a named human reviewer and a reason; "
                "anonymous overrides do not clear hits",
            )
        for scan_field, term in hits:
            _issue(
                issues,
                "a1",
                f"{field}.{scan_field}",
                "age_scan_hit",
                f"age-appropriateness term {term!r} in {scan_field}; admission "
                "blocked pending named human review (never silently passed, "
                "never silently deleted)",
            )
    return _result(issues)


def verify_grade_type_coverage(
    coverage: object,
    *,
    waivers: Optional[Mapping[str, Any]] = None,
) -> dict:
    """a3: every declared grade x type cell is non-empty or waived.

    ``coverage`` maps "grade:type" -> count. A zero/missing-count cell
    fails unless ``waivers`` names a human reviewer and reason for
    that exact cell.
    """
    issues: list = []
    grid = _as_mapping(coverage)
    if grid is None or not grid:
        _issue(
            issues,
            "a3",
            "coverage",
            "coverage_missing",
            "grade x type coverage grid must be declared and non-empty",
        )
        return _result(issues)
    waivers = waivers or {}
    for cell in sorted(grid):
        count = grid[cell]
        if isinstance(count, int) and not isinstance(count, bool) and count > 0:
            continue
        waiver = _as_mapping(waivers.get(cell))
        if (
            waiver is not None
            and _non_empty_str(waiver.get("reviewer"))
            and _non_empty_str(waiver.get("reason"))
        ):
            continue
        _issue(
            issues,
            "a3",
            f"coverage.{cell}",
            "coverage_cell_empty",
            f"grade x type cell {cell} is empty and not waived by a named "
            "human reviewer",
        )
    return _result(issues)
