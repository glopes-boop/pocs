#!/usr/bin/env python3
"""Writes sample/questions_a.jsonl. facts = list of facts, each a list of accepted spellings (regex, case-insensitive)."""
import json, os
Q = [
# single-topic (one doc holds the answer)
("s01","single","What is the maximum accepted size of a file in the landing bucket?",["ing-01"],[["2 ?GB"]],"2 GB; larger files are rejected."),
("s02","single","How many partitions does a new streaming topic get by default?",["ing-02"],[["12 partitions","\\b12\\b"]],"12 partitions."),
("s03","single","What is the default null-rate threshold for a column?",["dq-01"],[["2 ?(percent|%)"]],"2 percent."),
("s04","single","Within how many hours must a Tier-2 dataset be fresh?",["dq-02"],[["12 hours","\\b12\\b"]],"12 hours."),
("s05","single","How long does an approved unmask of a pii column stay valid?",["ac-02"],[["24 hours","\\b24\\b"]],"24 hours."),
("s06","single","How often is the online feature store synchronized from the offline store?",["fs-02"],[["15 minutes","\\b15\\b"]],"Every 15 minutes."),
("s07","single","At what error rate does a canary roll back automatically?",["ms-01"],[["1 ?(percent|%)"]],"Above 1 percent."),
("s08","single","Which PSI value raises a drift alert?",["ms-03"],[["0\\.2"]],"A PSI above 0.2."),
("s09","single","After how many minutes without activity are idle clusters terminated?",["ob-03"],[["45"]],"45 minutes."),
("s10","single","For how long is column-level lineage retained?",["ob-01"],[["2 years","two years"]],"2 years."),
# cross-topic (two topics needed)
("c01","cross","We plan a breaking schema change to a Tier-1 dataset. What must the owner attach before the change, and how long is the deprecation period for the old major version?",["ob-01","ing-03"],[["impact analysis"],["60 days","60-day"]],"An impact analysis from the lineage graph; the old major version stays for 60 days."),
("c02","cross","A feature derived from a pii column is served online after tokenization. How often does the masking salt rotate and what is the p99 read latency target of the online store?",["ac-02","fs-02"],[["180 days","\\b180\\b"],["20 ?ms"]],"The salt rotates every 180 days; the p99 read latency target is 20 ms."),
("c03","cross","Rows were quarantined and a Tier-1 backfill is needed to repair them. How long are quarantined rows kept and what is the maximum length of a backfill per run?",["dq-03","fs-03"],[["30 days","\\b30\\b"],["90 days","\\b90\\b"]],"Quarantined rows are kept 30 days; a backfill may cover at most 90 days per run."),
("c04","cross","After drift is confirmed in a high-tier model, how soon must it be retrained, and for how long is offline feature history retained for that retraining?",["ms-03","fs-03"],[["14 days","\\b14\\b"],["3 years","three years"]],"Retraining within 14 days; offline feature history is kept for 3 years."),
("c05","cross","During a Sev1 incident someone exported 250,000 rows. Within how many minutes must the incident be acknowledged, and what review does the export trigger?",["ob-02","ac-03"],[["10 minutes","\\b10\\b"],["data protection officer","manual review"]],"Acknowledge within 10 minutes; the export triggers a manual review by the data protection officer."),
("c06","cross","A freshness breach happens on a Tier-1 dataset. After how many minutes is on-call paged, and how fast must a Sev1 incident be acknowledged?",["dq-02","ob-02"],[["15 minutes","\\b15\\b"],["10 minutes","\\b10\\b"]],"On-call is paged after 15 minutes; a Sev1 must be acknowledged within 10 minutes."),
("c07","cross","Which is kept longer, the dead-letter queue of a streaming topic or the quarantine table, and by how many days?",["ing-02","dq-03"],[["quarantine"],["9 days","\\b9\\b"]],"Quarantine rows (30 days) outlive the dead-letter queue (21 days) by 9 days."),
("c08","cross","Who approves access to a model's training data, what is the longest grant, and which model risk tier needs independent validation?",["ac-01","ms-02"],[["steward"],["90 days","\\b90\\b"],["high"]],"The dataset steward approves; grants last at most 90 days; the high tier needs independent validation."),
("c09","cross","A 1.5 GB file arrives 40 hours after its expected time. Is it processed automatically, and what null-rate threshold applies in the quality checks after the load?",["ing-01","dq-01"],[["not (processed )?automatically|late|manual"],["2 ?(percent|%)"]],"The size is fine but it is late (more than 36 hours), so it is not processed automatically; the default null-rate threshold is 2 percent."),
("c10","cross","What traffic share does a canary use, and at what percentage of the monthly budget does the first budget alert fire?",["ms-01","ob-03"],[["5 ?(percent|%)"],["80 ?(percent|%)"]],"A canary gets 5 percent of traffic; the first budget alert fires at 80 percent."),
# unanswerable (the handbook does not say)
("n01","none","How long are the audit logs of the payment gateway retained?",[],[],"The handbook does not cover this."),
("n02","none","Which vendor supplies the vector database used for retrieval?",[],[],"The handbook does not cover this."),
("n03","none","How long is one on-call rotation?",[],[],"The handbook does not cover this."),
("n04","none","What is the maximum size of a training dataset for a model?",[],[],"The handbook does not cover this."),
]
if __name__ == "__main__":
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "questions_a.jsonl")
    with open(p, "w") as fh:
        for i, c, q, g, f, r in Q:
            fh.write(json.dumps({"id": i, "class": c, "question": q, "gold_docs": g, "facts": f, "reference": r}) + "\n")
    print(len(Q), "questions ->", p)
