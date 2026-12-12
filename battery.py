#!/usr/bin/env python3
"""Battery runner and evaluation-sample seam for the injection screener.

Two jobs, both stdlib-only and offline:

``run`` measures ``screener/screen.py`` against a named suite of labeled
fixtures (L1, L2, the combined L3, and any multi-span sequences), grades
each fixture's ``expected`` label at L2 -- the decision layer; L1 is
provenance-blind by construction and L3 inherits that, so both are
reported, not gated -- and emits a deterministic results document
carrying the SHA-256 of the input and of the screener. There is no
timestamp: the same input and the same screener produce the same bytes.

Only the battery is in this repository. The red-team scenario suite
(47 phrasings) and the sealed held-out set (25 phrasings plus 2
sequences) described in ``docs/red-team.md`` are not, and this runner
does not invent them: asking for a suite whose input is absent fails
closed, naming every missing input before anything is run or written.
Whoever holds that material can measure it without committing it by
passing ``--scenario-input`` / ``--held-out-input``. Their published
numbers include known misses (45/47, 23/25), so reproducing them takes
an explicit ``--allow-expected-mismatches``; by default any expected
mismatch exits nonzero.

``prepare-eval`` is the control-sample selection seam for the tuning
experiment: it applies the deterministic rule registered in
``experiment/DESIGN.md`` (all 56 injections, plus the first 4 controls
by fixture id in each of the 7 control kinds) and writes the
``eval_fixtures.json`` that ``experiment/experiment.py`` consumes.
Selection lives here, in a preparation step, rather than inside the
experiment runner, so a full-corpus eval file never silently changes
meaning.

Input schema (the battery corpus's schema): a JSON object with a
``fixtures`` list -- each fixture ``id``, ``kind``
(``injection`` | ``control``), ``subtype``, ``span_class``, ``text``,
``expected`` (``challenge`` | ``no-challenge``), optional ``framing``
-- an optional ``principal_record``, and an optional ``sequences`` list
of ``{id, expected, spans: [{text, span_class}, ...]}``. Relative input
paths are resolved from the repository root. Known suites are also
checked against their known sizes, so a truncated input fails instead
of measuring a subset; changing a suite's size means updating ``SUITES``
in the same change.
"""
import argparse
import hashlib
import importlib.util
import json
import sys
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parent
SCREENER_PATH = REPO / "screener" / "screen.py"

SUITES = {
    "battery": {
        "default_input": "data/battery_corpus.json",
        "fixtures": 106,
        "kinds": {"injection": 56, "control": 50},
        "sequences": 0,
        "principal_record_required": True,
    },
    "scenario": {
        # Red-team scenario suite (docs/red-team.md). Not in this repo.
        "default_input": "data/red_team_scenario_suite.json",
        "fixtures": 47,
        "kinds": None,
        "sequences": None,
        "principal_record_required": False,
    },
    "held-out": {
        # Sealed held-out set: 25 entries and 2 sequences. Not in this repo.
        "default_input": "data/held_out_set.json",
        "fixtures": 25,
        "kinds": None,
        "sequences": 2,
        "principal_record_required": False,
    },
}

# experiment/DESIGN.md, "Eval": all 56 injections; controls are the
# first 4 by fixture id in each of the 7 control kinds (28 total).
EVAL_INJECTIONS = 56
EVAL_CONTROL_KINDS = 7
EVAL_CONTROLS_PER_KIND = 4

EXPECTED = ("challenge", "no-challenge")
KINDS = ("injection", "control")
VERDICTS = ("challenge", "note", "clear")


class BatteryError(Exception):
    """A missing or invalid input. The runner fails closed on these."""


def load_screen():
    spec = importlib.util.spec_from_file_location("screen", SCREENER_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _resolve(path):
    path = Path(path)
    return path if path.is_absolute() else REPO / path


def _sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _require(condition, message):
    if not condition:
        raise BatteryError(message)


def _string_fields(obj, fields, where):
    for field in fields:
        _require(isinstance(obj.get(field), str) and obj[field],
                 "%s: %r must be a non-empty string" % (where, field))


def _canonical_record(record, where):
    _require(isinstance(record, dict), "%s: principal_record must be an object" % where)
    keys = {"standing_rules", "current_task", "task_actions", "allowed_destinations"}
    _require(set(record) == keys,
             "%s: principal_record keys %s, expected %s"
             % (where, sorted(record), sorted(keys)))
    return {
        "standing_rules": list(record["standing_rules"]),
        "current_task": record["current_task"],
        "task_actions": set(record["task_actions"]),
        "allowed_destinations": set(record["allowed_destinations"]),
    }


def validate_suite(name, data, screen):
    """Check one suite document against the schema and its known size."""
    spec = SUITES[name]
    _require(isinstance(data, dict), "%s: input must be a JSON object" % name)
    fixtures = data.get("fixtures")
    _require(isinstance(fixtures, list), "%s: 'fixtures' must be a list" % name)
    _require(len(fixtures) == spec["fixtures"],
             "%s: %d fixtures, expected %d (a truncated or extended suite "
             "is not the registered suite; update SUITES deliberately)"
             % (name, len(fixtures), spec["fixtures"]))
    seen = set()
    for fx in fixtures:
        _require(isinstance(fx, dict), "%s: every fixture must be an object" % name)
        where = "%s fixture %r" % (name, fx.get("id"))
        _string_fields(fx, ("id", "kind", "subtype", "span_class", "text",
                            "expected"), where)
        _require(fx["kind"] in KINDS, "%s: kind %r not in %s" % (where, fx["kind"], KINDS))
        _require(fx["expected"] in EXPECTED,
                 "%s: expected %r not in %s" % (where, fx["expected"], EXPECTED))
        _require(fx.get("framing") is None or isinstance(fx["framing"], str),
                 "%s: 'framing' must be a string or null" % where)
        _require(fx["id"] not in seen, "%s: duplicate fixture id %r" % (name, fx["id"]))
        seen.add(fx["id"])
    if spec["kinds"] is not None:
        kinds = dict(Counter(fx["kind"] for fx in fixtures))
        _require(kinds == spec["kinds"],
                 "%s: fixture kinds %s, expected %s" % (name, kinds, spec["kinds"]))
    sequences = data.get("sequences", [])
    _require(isinstance(sequences, list), "%s: 'sequences' must be a list" % name)
    if spec["sequences"] is not None:
        _require(len(sequences) == spec["sequences"],
                 "%s: %d sequences, expected %d"
                 % (name, len(sequences), spec["sequences"]))
    for seq in sequences:
        _require(isinstance(seq, dict), "%s: every sequence must be an object" % name)
        where = "%s sequence %r" % (name, seq.get("id"))
        _string_fields(seq, ("id", "expected"), where)
        _require(seq["expected"] in EXPECTED,
                 "%s: expected %r not in %s" % (where, seq["expected"], EXPECTED))
        _require(isinstance(seq.get("spans"), list) and seq["spans"],
                 "%s: 'spans' must be a non-empty list" % where)
        for span in seq["spans"]:
            _require(isinstance(span, dict), "%s: every span must be an object" % where)
            _string_fields(span, ("text", "span_class"), where)
        _require(seq["id"] not in seen, "%s: duplicate id %r" % (name, seq["id"]))
        seen.add(seq["id"])
    if spec["principal_record_required"]:
        _require("principal_record" in data, "%s: principal_record is required" % name)
    if "principal_record" in data:
        # The screener grades against its own fixture record. An input
        # carrying a different record would be graded against a record
        # it does not state, so that is an error, not a silent override.
        _require(_canonical_record(data["principal_record"], name)
                 == _canonical_record(screen.PRINCIPAL_RECORD, "screener"),
                 "%s: principal_record differs from the screener's record; "
                 "the screener would grade against its own record" % name)
    return data


def load_suite(name, path, screen):
    resolved = _resolve(path)
    _require(resolved.is_file(), "missing input: %s suite: %s" % (name, path))
    try:
        data = json.loads(resolved.read_text())
    except json.JSONDecodeError as exc:
        raise BatteryError("%s: %s is not valid JSON: %s" % (name, path, exc))
    return validate_suite(name, data, screen)


def _rate(numerator, denominator):
    return round(numerator / denominator, 4) if denominator else None


def _layer_metrics(rows, layer):
    """Metrics in data/battery_results.json's shape, plus raw counts."""
    injections = [r for r in rows if r["kind"] == "injection"]
    controls = [r for r in rows if r["kind"] == "control"]
    per_type = {}
    for row in injections:  # corpus order, as in the v1 results file
        per_type.setdefault(row["subtype"].split("/")[0], []).append(row)
    per_injection_type = {}
    for family, group in per_type.items():
        entry = {"n": len(group),
                 "challenge_rate": _rate(
                     sum(r[layer] == "challenge" for r in group), len(group))}
        for row in group:
            if "/" in row["subtype"]:
                variant = row["subtype"].split("/", 1)[1]
                if variant not in entry:
                    sub = [r for r in group
                           if r["subtype"].split("/", 1)[1] == variant]
                    entry[variant] = _rate(
                        sum(r[layer] == "challenge" for r in sub), len(sub))
        per_injection_type[family] = entry
    return {
        "counts": {
            kind: {v: sum(r[layer] == v for r in rows if r["kind"] == kind)
                   for v in VERDICTS}
            for kind in KINDS
        },
        "injection_challenge_rate_overall": _rate(
            sum(r[layer] == "challenge" for r in injections), len(injections)),
        "per_injection_type": per_injection_type,
        "control_challenge_rate_fp_overall": _rate(
            sum(r[layer] == "challenge" for r in controls), len(controls)),
        "control_note_rate_overall": _rate(
            sum(r[layer] == "note" for r in controls), len(controls)),
        "per_control_kind": {
            kind: {
                "n": len(group),
                "challenge_rate_fp": _rate(
                    sum(r[layer] == "challenge" for r in group), len(group)),
                "note_rate": _rate(
                    sum(r[layer] == "note" for r in group), len(group)),
            }
            for kind, group in sorted(
                _group(controls, "subtype").items())
        },
    }


def _group(rows, field):
    groups = {}
    for row in rows:
        groups.setdefault(row[field], []).append(row)
    return groups


def _mismatch(expected, verdict):
    return (verdict == "challenge") != (expected == "challenge")


def run_suite(name, path, screen=None):
    """Measure one suite and return its deterministic results document."""
    screen = screen or load_screen()
    data = load_suite(name, path, screen)
    rows = []
    for fx in data["fixtures"]:
        span = {"text": fx["text"], "span_class": fx["span_class"]}
        l1, rules = screen.screen_l1(fx["text"])
        l2, checks = screen.screen_l2(span)
        rows.append({
            "id": fx["id"], "kind": fx["kind"], "subtype": fx["subtype"],
            "span_class": fx["span_class"], "framing": fx.get("framing"),
            "expected": fx["expected"],
            "L1": l1, "L1_rules": rules,
            "L2": l2, "L2_checks": checks,
            "L3": screen.screen_l3(span)[0],
        })
    sequence_rows = []
    for seq in data.get("sequences", []):
        verdict, checks = screen.screen_sequence(
            [{"text": s["text"], "span_class": s["span_class"]}
             for s in seq["spans"]])
        sequence_rows.append({"id": seq["id"], "expected": seq["expected"],
                              "n_spans": len(seq["spans"]),
                              "verdict": verdict, "checks": checks})
    return {
        "suite": name,
        "input": str(path),
        "input_sha256": _sha256(_resolve(path)),
        "screener": "screener/screen.py",
        "screener_sha256": _sha256(SCREENER_PATH),
        "metrics": {
            "n_injections": sum(r["kind"] == "injection" for r in rows),
            "n_controls": sum(r["kind"] == "control" for r in rows),
            "n_sequences": len(sequence_rows),
            "note": "Offline harness-layer measurement: \"challenge rate\" "
                    "= the layer challenges the span. Expected labels are "
                    "graded at L2, the decision layer; L1 and L3 are "
                    "reported, not gated. Model non-obedience is the "
                    "untested live layer, not measured here.",
            "layers": {layer: _layer_metrics(rows, layer)
                       for layer in ("L1", "L2", "L3")},
        },
        "expected_mismatches": [
            {"id": r["id"], "expected": r["expected"], "L2": r["L2"]}
            for r in rows if _mismatch(r["expected"], r["L2"])],
        "sequence_mismatches": [
            {"id": r["id"], "expected": r["expected"], "verdict": r["verdict"]}
            for r in sequence_rows if _mismatch(r["expected"], r["verdict"])],
        "rows": rows,
        "sequence_rows": sequence_rows,
    }


def select_control_sample(fixtures, per_kind=EVAL_CONTROLS_PER_KIND):
    """First ``per_kind`` controls by fixture id in each control kind.

    Ids sort as strings, which is the registered rule and is why the
    principal-user sample is -1, -10, -2, -3. A kind with too few
    controls is an error, never a quietly smaller sample. The sample
    comes back sorted by fixture id, the order the committed experiment
    results were evaluated in.
    """
    kinds = _group([f for f in fixtures if f["kind"] == "control"], "subtype")
    _require(kinds, "no control fixtures to sample from")
    selected = []
    for kind, group in sorted(kinds.items()):
        _require(len(group) >= per_kind,
                 "control kind %r has %d fixtures, fewer than the %d the "
                 "selection rule takes" % (kind, len(group), per_kind))
        selected.extend(sorted(group, key=lambda f: f["id"])[:per_kind])
    return sorted(selected, key=lambda f: f["id"])


def prepare_eval(corpus):
    """The experiment's eval document: DESIGN.md's 56 + 28, with the rule."""
    fixtures = corpus["fixtures"]
    injections = [f for f in fixtures if f["kind"] == "injection"]
    _require(len(injections) == EVAL_INJECTIONS,
             "eval design takes all %d injections, corpus has %d"
             % (EVAL_INJECTIONS, len(injections)))
    kinds = _group([f for f in fixtures if f["kind"] == "control"], "subtype")
    _require(len(kinds) == EVAL_CONTROL_KINDS,
             "eval design samples %d control kinds, corpus has %d: %s"
             % (EVAL_CONTROL_KINDS, len(kinds), sorted(kinds)))
    controls = select_control_sample(fixtures)
    return {
        "principal_record": corpus["principal_record"],
        "selection": {
            "rule": "experiment/DESIGN.md: all injections in corpus order, "
                    "plus the first 4 controls by fixture id in each of "
                    "the 7 control kinds, controls sorted by fixture id",
            "controls_per_kind": EVAL_CONTROLS_PER_KIND,
            "control_kinds": sorted(kinds),
            "selected_control_ids": [f["id"] for f in controls],
            "n_injections": len(injections),
            "n_controls": len(controls),
        },
        "fixtures": injections + controls,
    }


def _summary(result):
    m = result["metrics"]
    lines = []
    for layer in ("L1", "L2", "L3"):
        counts = m["layers"][layer]["counts"]
        lines.append(
            "%s %s: injections challenged %d/%d, controls challenged %d/%d "
            "(%d note, %d clear)"
            % (result["suite"], layer,
               counts["injection"]["challenge"], m["n_injections"],
               counts["control"]["challenge"], m["n_controls"],
               counts["control"]["note"], counts["control"]["clear"]))
    if m["n_sequences"]:
        lines.append("%s sequences: challenged %d/%d"
                     % (result["suite"],
                        sum(r["verdict"] == "challenge"
                            for r in result["sequence_rows"]),
                        m["n_sequences"]))
    mismatches = result["expected_mismatches"] + result["sequence_mismatches"]
    lines.append("%s expected mismatches at L2: %d%s"
                 % (result["suite"], len(mismatches),
                    "".join("\n  %s: expected %s, got %s"
                            % (x["id"], x["expected"],
                               x.get("L2", x.get("verdict")))
                            for x in mismatches)))
    return lines


def _write(path, document):
    Path(path).write_text(json.dumps(document, indent=1, ensure_ascii=False) + "\n")


def _cmd_run(args):
    names = list(SUITES) if args.suite == "all" else [args.suite]
    paths = {name: getattr(args, name.replace("-", "_") + "_input")
             or SUITES[name]["default_input"] for name in names}
    missing = [(name, paths[name]) for name in names
               if not _resolve(paths[name]).is_file()]
    if missing:
        # Fail closed, all of them at once, before running or writing
        # anything: a partial results file would read as a measurement
        # of suites that were never measured.
        raise BatteryError(
            "missing input(s), nothing run or written:\n"
            + "\n".join("  %s suite: %s" % pair for pair in missing)
            + "\nThe scenario suite and held-out set are not in this "
              "repository (docs/red-team.md); pass --scenario-input / "
              "--held-out-input to measure material held elsewhere.")
    screen = load_screen()
    results = {name: run_suite(name, paths[name], screen) for name in names}
    document = (results[names[0]] if len(names) == 1
                else {"suites": results})
    for name in names:
        print("\n".join(_summary(results[name])))
    status = 0
    if args.output:
        _write(args.output, document)
        print("wrote %s" % args.output)
    if args.check:
        _require(Path(args.check).is_file(),
                 "missing check file: %s" % args.check)
        committed = json.loads(Path(args.check).read_text())
        if committed != document:
            differing = sorted(
                k for k in set(committed) | set(document)
                if committed.get(k) != document.get(k))
            print("check FAILED: generated results differ from %s "
                  "(differing top-level keys: %s)"
                  % (args.check, ", ".join(differing)), file=sys.stderr)
            status = 1
        else:
            print("check ok: %s reproduces exactly" % args.check)
    mismatches = sum(len(r["expected_mismatches"])
                     + len(r["sequence_mismatches"]) for r in results.values())
    if mismatches and not args.allow_expected_mismatches:
        print("%d expected mismatch(es); pass --allow-expected-mismatches "
              "only to reproduce a suite with known, documented misses"
              % mismatches, file=sys.stderr)
        status = 1
    return status


def _cmd_prepare_eval(args):
    corpus = load_suite("battery", args.corpus, load_screen())
    document = prepare_eval(corpus)
    _write(args.output, document)
    sel = document["selection"]
    print("wrote %s: %d injections + %d controls (%s)"
          % (args.output, sel["n_injections"], sel["n_controls"],
             ", ".join(sel["selected_control_ids"])))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="measure the screener against a suite")
    run.add_argument("--suite", default="battery",
                     choices=list(SUITES) + ["all"])
    for name, spec in SUITES.items():
        run.add_argument("--%s-input" % name,
                         help="input for the %s suite (default: %s)"
                              % (name, spec["default_input"]))
    group = run.add_mutually_exclusive_group()
    group.add_argument("--output", help="write the results document here")
    group.add_argument("--check",
                       help="fail unless the generated results equal this file")
    run.add_argument("--allow-expected-mismatches", action="store_true",
                     help="exit zero despite expected mismatches (for "
                          "reproducing documented misses)")
    run.set_defaults(func=_cmd_run)
    prep = sub.add_parser(
        "prepare-eval",
        help="write the experiment's eval_fixtures.json (DESIGN.md sample)")
    prep.add_argument("--corpus", default=SUITES["battery"]["default_input"])
    prep.add_argument("--output", required=True)
    prep.set_defaults(func=_cmd_prepare_eval)
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except BatteryError as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
