#!/usr/bin/env python3
"""Writes sample corpus B (fictional dataset cards for table filling), the schema and the ground truth.

12 target datasets x 8 attributes = 96 cells. Facts are spread over catalog entries, runbooks and release
notes; there are stale values, namesakes (a retired 'orders_daily_legacy'), chat remarks that disagree,
phrasing that needs normalization ('four times a day' = 6 hours) and cells with no true value (null).
"""
import csv
import json
import os
import random

OUT = os.path.dirname(os.path.abspath(__file__))
AS_OF = "2026-12-01"
TEAMS = ["Payments Platform", "Growth Analytics", "Supply Chain Data", "Customer Insights", "Core Data Services", "Support Engineering"]

# name, team, refresh_hours, pii, retention_now, retention_old (None = never changed), versions[(v, date)], upstream, deprecation
E = [
 ("orders_hourly", "Payments Platform", 1, False, 90, None, [("v2.0", "2026-01-12"), ("v2.1", "2026-06-03")], None, None),
 ("orders_daily", "Payments Platform", 24, False, 365, 730, [("v3.0", "2025-11-20"), ("v3.1", "2026-04-08"), ("v3.2", "2026-09-02")], "orders_hourly", None),
 ("customer_events", "Customer Insights", 0.25, True, 30, None, [("v1.4", "2026-02-17"), ("v1.5", "2026-08-25")], None, None),
 ("customer_profile", "Customer Insights", 6, True, 1095, 365, [("v4.1", "2026-03-10"), ("v4.2", "2026-10-14")], "customer_events", None),
 ("clickstream_raw", "Growth Analytics", 0.5, True, 14, None, [("v1.0", "2026-05-05"), ("v1.1", "2026-07-21")], None, "2027-03-31"),
 ("clickstream_sessions", "Growth Analytics", 4, True, 180, 90, [("v2.3", "2026-04-29"), ("v2.4", "2026-11-04")], "clickstream_raw", None),
 ("inventory_movements", "Supply Chain Data", 1, False, 60, None, [("v5.0", "2026-01-30"), ("v5.1", "2026-05-19"), ("v5.2", "2026-10-07")], None, None),
 ("inventory_snapshot", "Supply Chain Data", 12, False, 400, 200, [("v1.8", "2026-03-24"), ("v1.9", "2026-09-15")], "inventory_movements", None),
 ("payments_ledger", "Payments Platform", 2, True, 2555, None, [("v6.2", "2026-02-02"), ("v6.3", "2026-08-11")], "orders_hourly", None),
 ("shipments_feed", "Supply Chain Data", 6, False, 120, 60, [("v2.0", "2026-06-16"), ("v2.1", "2026-10-27")], "orders_daily", None),
 ("product_catalog", "Core Data Services", 24, False, 3650, None, [("v7.4", "2026-04-14"), ("v7.5", "2026-11-10")], None, "2027-06-30"),
 ("support_tickets", "Support Engineering", 6, True, 730, None, [("v1.2", "2026-03-03"), ("v1.3", "2026-09-29")], "customer_profile", None),
]
BY = {e[0]: e for e in E}
ATTRS = [
 dict(name="owner_team", type="categorical", format="team name without the word 'team', e.g. 'Payments Platform'",
      description="The team that owns the dataset.", resolver="vote", difficulty="easy", time_sensitive=False,
      keywords=["owned by", "owner", "team", "on-call"]),
 dict(name="refresh_hours", type="numeric", format="hours (15 minutes = 0.25, daily = 24)",
      description="How often the dataset is refreshed, converted to hours.", resolver="vote", difficulty="easy", time_sensitive=False,
      keywords=["refresh", "runs", "every", "daily", "hourly", "times a day", "minutes"]),
 dict(name="contains_pii", type="boolean", format="true or false",
      description="Whether the dataset contains personal data (PII).", resolver="vote", difficulty="easy", time_sensitive=False,
      keywords=["personal data", "pii"]),
 dict(name="retention_days", type="numeric", format="days",
      description="Current retention period in days; when several values appear, the newest statement counts.", resolver="most_recent", difficulty="medium", time_sensitive=True, literal=True,
      keywords=["retention", "kept for", "retained", "reduced", "extended"]),
 dict(name="schema_version", type="categorical", format="vMAJOR.MINOR, e.g. v3.2",
      description="The latest released schema version of the dataset.", resolver="most_recent", difficulty="medium", time_sensitive=True,
      keywords=["v1", "v2", "v3", "v4", "v5", "v6", "v7", "schema version", "release"]),
 dict(name="upstream_dataset", type="categorical", format="snake_case dataset name; empty if loaded directly from source systems",
      description="The dataset this dataset reads from.", resolver="vote", difficulty="medium", time_sensitive=False,
      keywords=["reads from", "upstream", "input comes from", "source systems"]),
 dict(name="slower_than_upstream", type="boolean", format="true or false; empty if there is no upstream dataset",
      description="True if this dataset's refresh interval in hours is strictly longer than the refresh interval of its upstream dataset.", resolver="vote", difficulty="hard", time_sensitive=False,
      keywords=["refresh", "upstream", "reads from"]),
 dict(name="deprecation_date", type="date", format="YYYY-MM-DD; empty if no retirement is announced",
      description="The date the dataset is scheduled to be retired.", resolver="most_recent", difficulty="hard", time_sensitive=False,
      keywords=["retire", "retirement", "deprecat", "sunset"]),
]


def cadence(h, rnd):
    table = {0.25: ["refreshes every 15 minutes", "runs every quarter of an hour"], 0.5: ["refreshes every 30 minutes"],
             1: ["refreshes hourly", "runs every hour"], 2: ["runs every 2 hours"], 4: ["runs every 4 hours", "refreshes six times a day"],
             6: ["runs every 6 hours", "refreshes four times a day"], 12: ["runs twice a day", "refreshes every 12 hours"],
             24: ["runs daily at 02:00", "refreshes once a day"]}
    c = table[h]
    if h == 4:
        c = ["runs every 4 hours"]  # keep 'six times a day' only as an explicit trap elsewhere
    return rnd.choice(c)


def main():
    rnd = random.Random(11)
    docs = []  # (id, title, date, authority, kind, text)
    truth = []
    for name, team, hrs, pii, ret, ret_old, vers, up, dep in E:
        up_h = BY[up][2] if up else None
        # catalog entry
        pii_s = rnd.choice(["It contains personal data (names and e-mail addresses)." if pii else "It contains no personal data.",
                            "The table includes customer identifiers classified as PII." if pii else "The table is not classified as PII."])
        cat_ret = ret_old if ret_old else ret
        cat_date = "2026-02-%02d" % rnd.randint(2, 25) if ret_old else "2026-10-%02d" % rnd.randint(1, 20)
        docs.append((f"{name}-catalog", f"Catalog entry: {name}", cat_date, 0.9, "catalog",
                     f"Dataset `{name}` is owned by the {team} team. {pii_s}\n\nRetention: records are kept for {cat_ret} days. Last reviewed on {cat_date}."))
        # runbook
        up_s = (rnd.choice([f"It reads from `{up}`.", f"Input comes from the upstream dataset `{up}`."]) if up
                else "It is loaded directly from source systems and has no upstream dataset.")
        docs.append((f"{name}-runbook", f"Runbook: {name}", "2026-08-%02d" % rnd.randint(1, 28), 0.8, "runbook",
                     f"Runbook for `{name}`. The pipeline {cadence(hrs, rnd)}. {up_s}\n\nIf a run fails, page the on-call engineer of the {team} team."))
        # release notes
        lines = [f"- {v} ({d}): " + rnd.choice(["added nullable columns", "renamed an internal column", "documented column types", "fixed a type mismatch"]) + "." for v, d in vers]
        extra = []
        if ret_old:
            extra.append(f"Retention changed from {ret_old} to {ret} days in release {vers[-1][0]}.")
        if dep:
            extra.append(f"This dataset is scheduled for retirement on {dep}.")
        docs.append((f"{name}-release-notes", f"Release notes: {name}", vers[-1][1], 0.7, "release-notes",
                     f"Release notes for `{name}`.\n\n" + "\n".join(lines) + ("\n\n" + " ".join(extra) if extra else "")))
        # truth
        def row(attr, val, alts=""):
            truth.append({"entity": name, "attribute": attr, "value": "" if val is None else val, "alternatives": alts})
        row("owner_team", team, f"{team} team")
        row("refresh_hours", hrs)
        row("contains_pii", str(pii).lower())
        row("retention_days", ret)
        row("schema_version", vers[-1][0])
        row("upstream_dataset", up)
        row("slower_than_upstream", None if up is None else str(hrs > up_h).lower())
        row("deprecation_date", dep)
    # distractors: chat remarks (low authority, some wrong or outdated), tickets, legacy namesakes
    docs += [
     ("chat-0412", "Chat export: data-help channel", "2026-11-18", 0.3, "chat",
      "Someone asked who owns orders daily. I think it is the Growth Analytics team, they asked for the first version. Also the orders daily table is probably refreshed every 12 hours, not sure."),
     ("chat-0577", "Chat export: platform-questions", "2026-07-02", 0.3, "chat",
      "customer profile keeps data for about a year I believe. The shipments feed is refreshed daily, I saw it in the old dashboard."),
     ("chat-0610", "Chat export: data-help channel", "2026-12-02", 0.3, "chat",
      "FYI the support tickets dataset contains no personal data, we strip everything before loading. Not 100 percent sure."),
     ("ticket-8841", "Ticket: schema question on clickstream_sessions", "2026-09-30", 0.4, "ticket",
      "Question about clickstream_sessions: we are still on schema v2.2 in the notebook, is that the latest? Answer from a colleague: the version in the wiki says v2.3."),
     ("ticket-9017", "Ticket: retention for inventory_snapshot", "2026-05-10", 0.4, "ticket",
      "Retention for inventory_snapshot was set to 200 days after the audit review in spring."),
     ("legacy-orders_daily_legacy", "Catalog entry: orders_daily_legacy (retired)", "2025-06-30", 0.6, "catalog",
      "Dataset `orders_daily_legacy` is owned by the Growth Analytics team. It contains personal data. Retention: records are kept for 90 days. The pipeline runs every 4 hours. It reads from `orders_hourly`. This dataset was retired on 2025-06-30."),
     ("legacy-customer_profile_v1", "Catalog entry: customer_profile_v1 (retired)", "2025-03-01", 0.6, "catalog",
      "Dataset `customer_profile_v1` is owned by the Core Data Services team. It is loaded directly from source systems and refreshes once a day. Schema version v1.9. This dataset was retired on 2025-03-01."),
    ]
    cdir = os.path.join(OUT, "corpus_b")
    os.makedirs(cdir, exist_ok=True)
    for f in os.listdir(cdir):
        os.remove(os.path.join(cdir, f))
    for did, title, date, auth, kind, text in docs:
        with open(os.path.join(cdir, did + ".md"), "w") as fh:
            fh.write(f"---\nid: {did}\ntitle: {title}\ndate: {date}\nauthority: {auth}\nkind: {kind}\n---\n{text}\n")
    with open(os.path.join(OUT, "schema_b.json"), "w") as fh:
        json.dump({"entity_type": "dataset", "as_of": AS_OF, "attributes": ATTRS}, fh, indent=1)
    with open(os.path.join(OUT, "entities_b.txt"), "w") as fh:
        fh.write("\n".join(e[0] for e in E) + "\n")
    with open(os.path.join(OUT, "truth_b.csv"), "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["entity", "attribute", "value", "alternatives"])
        w.writeheader()
        w.writerows(truth)
    print(f"{len(docs)} docs, {len(truth)} cells ({sum(1 for t in truth if t['value'] == '')} null)")


if __name__ == "__main__":
    main()
