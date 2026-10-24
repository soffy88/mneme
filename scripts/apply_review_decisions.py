#!/usr/bin/env python3
"""Apply Mica self-review decisions to mneme_test.prereq_edge.

Reads review-decisions-*.json (each item: ku_id, prerequisite_ku_id,
decision in {approved, modified, deleted, held, duplicate_of_stock},
plus new_prerequisite_ku_id / new_strength for modified rows) and emits
a single-transaction SQL script.

Semantics (all scoped to source='ai_generated' AND review_status='draft',
so stock edges and already-approved rows are never touched):
  approved            -> review_status='approved'
  modified (strength) -> strength + review_status='approved'
  modified (remap)    -> INSERT new pair (approved, original strength
                         unless new_strength given, original reason)
                         then DELETE old pair
  deleted             -> DELETE row
  held / duplicate_of_stock -> no SQL (row untouched)

Usage: python3 apply_review_decisions.py --decisions-dir DIR --out FILE.sql
"""
import argparse
import glob
import json
import os
import sys


def q(s):
    return "'" + str(s).replace("'", "''") + "'"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--decisions-dir", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    stmts = []
    counts = {"approved": 0, "modified_strength": 0, "modified_remap": 0,
              "deleted": 0, "held": 0, "duplicate_of_stock": 0}
    for fn in sorted(glob.glob(os.path.join(args.decisions_dir,
                                            "review-decisions-*.json"))):
        for x in json.load(open(fn)):
            ku, pre, d = x["ku_id"], x["prerequisite_ku_id"], x["decision"]
            scope = ("ku_id=%s AND prerequisite_ku_id=%s "
                     "AND source='ai_generated' AND review_status='draft'"
                     % (q(ku), q(pre)))
            if d == "approved":
                stmts.append(
                    "UPDATE prereq_edge SET review_status='approved', "
                    "updated_at=now() WHERE %s;" % scope)
                counts["approved"] += 1
            elif d == "modified":
                new_pre = x.get("new_prerequisite_ku_id")
                new_st = x.get("new_strength")
                if new_pre:
                    stmts.append(
                        "INSERT INTO prereq_edge (ku_id, prerequisite_ku_id,"
                        " strength, reason, source, review_status) "
                        "SELECT ku_id, %s, %s, reason, source, 'approved' "
                        "FROM prereq_edge WHERE %s;"
                        % (q(new_pre),
                           ("'%s'" % new_st) if new_st else "strength",
                           scope))
                    stmts.append("DELETE FROM prereq_edge WHERE %s;" % scope)
                    counts["modified_remap"] += 1
                else:
                    stmts.append(
                        "UPDATE prereq_edge SET strength=%s, "
                        "review_status='approved', updated_at=now() "
                        "WHERE %s;" % (q(new_st), scope))
                    counts["modified_strength"] += 1
            elif d == "deleted":
                stmts.append("DELETE FROM prereq_edge WHERE %s;" % scope)
                counts["deleted"] += 1
            elif d == "held":
                counts["held"] += 1
            elif d == "duplicate_of_stock":
                counts["duplicate_of_stock"] += 1
            else:
                sys.exit("unknown decision %r in %s" % (d, fn))

    with open(args.out, "w") as f:
        f.write("BEGIN;\n")
        f.write("\n".join(stmts))
        f.write("\nCOMMIT;\n")
    print("statements:", len(stmts))
    print("counts:", counts)


if __name__ == "__main__":
    main()
