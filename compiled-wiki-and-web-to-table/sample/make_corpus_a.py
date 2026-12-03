#!/usr/bin/env python3
"""Writes the sample corpus A: an invented 'Fernhill Data Platform Handbook' (18 short docs, 6 topics).
Everything here is fictional text written for this POC (MIT, like the rest of the repo)."""
import os

D = [
# ---------------- ingestion
("ing-01", "Batch landing zone", "ingestion", """
Files from batch sources arrive in the landing bucket. Every file is named source_date_seq, for example crm_20261101_003. The maximum accepted file size is 2 GB; larger files are rejected and the producer receives an automatic ticket.

The Harbor job scans the landing bucket every 30 minutes. A file counts as late when it arrives more than 36 hours after its expected delivery time. Late files are not processed automatically: the producer must ask the dataset steward to approve a manual load.

Files older than 14 days are moved from landing to the cold archive. The archive keeps the original bytes unchanged, so a load can always be replayed from it."""),
("ing-02", "Streaming ingestion", "ingestion", """
Event streams use Tidewater topics. A new topic gets 12 partitions by default; teams can ask for more through a platform ticket. Topic data is kept for 7 days.

Messages are written with idempotent keys, so a producer retry never creates a duplicate. Messages that fail validation go to the dead-letter queue of the topic, and the dead-letter queue is kept for 21 days.

The end-to-end latency target, from producer write to table commit, is 90 seconds at the 95th percentile. The streaming on-call checks this latency on the first screen of the ingestion dashboard."""),
("ing-03", "Schema evolution and contracts", "ingestion", """
Every dataset has a contract.yaml file that lists columns, types and the owning team. Adding a nullable column is accepted automatically. Widening a type, for example int to long, needs a review by the Platform Data Contracts team.

A breaking change, such as removing or renaming a column, requires a new major version of the dataset. The old major version must stay available for a deprecation period of 60 days, and consumers are notified when the notice starts.

The schema registry is owned by the Platform Data Contracts team. Contract files are validated in the pull request that changes them."""),
# ---------------- quality
("dq-01", "Quality checks", "quality", """
Quality checks run in Gauge after every load. Each check has a severity: warn or block. A block check that fails stops the publish step, so consumers keep seeing the previous version of the table. A warn check only opens a notice for the steward.

The default null-rate threshold for a column is 2 percent. The default duplicate-key threshold is 0 percent: any duplicate in a declared key is a failure. Stewards can tighten these defaults per dataset, but loosening them needs a documented exception.

Check results are stored for 90 days in the quality results table."""),
("dq-02", "Freshness objectives", "quality", """
Datasets are classified in three tiers. Tier-1 datasets must be fresh within 2 hours. Tier-2 datasets must be fresh within 12 hours. Tier-3 datasets must be fresh within 48 hours.

When a dataset breaches its freshness objective, the on-call engineer is paged after 15 minutes. The monthly freshness error budget is 99.5 percent of checks passing.

Freshness is measured at the publish step, not at landing, because consumers only see published data."""),
("dq-03", "Quarantine and repair", "quality", """
Rows that fail a block check are written to the dataset's quarantine table instead of being dropped. Quarantined rows are kept for 30 days.

A repair of quarantined rows needs a ticket and the approval of the dataset steward. After a fix, the pipeline can replay data from up to 10 days back; older replays need a platform exception.

Every repair is logged with the ticket number, the number of rows repaired and the name of the approver."""),
# ---------------- access
("ac-01", "Roles and access requests", "access", """
There are four roles on a dataset: reader, writer, steward and admin. Access requests are approved by the dataset steward, who must answer within 2 business days.

Grants are time-bound. The maximum duration of a grant is 90 days; after that it must be renewed with a new request.

Admins manage the platform itself and do not get access to dataset content by default. Service accounts follow the same roles as people."""),
("ac-02", "Sensitive data", "access", """
Columns can carry the tags pii or restricted. Columns tagged pii are masked by default using salted hashing. The salt rotates every 180 days.

Unmasking a pii column requires approval from the privacy office. An approved unmask expires after 24 hours and is logged.

Restricted columns are hidden completely from roles below steward. Tags are set in the contract file and checked in the pull request."""),
("ac-03", "Audit and exports", "access", """
Access logs are retained for 400 days. The audit team receives a quarterly report of grants, unmask events and exports.

Any export of more than 100,000 rows triggers a manual review by the data protection officer before the file is released.

Exports are logged with the requester, the query text, the row count and the destination."""),
# ---------------- feature store
("fs-01", "Feature definitions", "features", """
Features are defined in code. Each feature declares an owner, an entity key and a window. Names follow entity__name__window, for example customer__orders_count__30d.

Features are versioned with semantic versions. A change in the calculation is a major version bump. Training sets use point-in-time correct joins, so a feature value is never taken from after the label time.

The feature registry lists every feature with its owner and its source dataset."""),
("fs-02", "Online serving", "features", """
Online features are served from the Quickshelf key-value store. Quickshelf is synchronized from the offline store every 15 minutes. The p99 read latency target is 20 ms.

The default time-to-live of an online feature is 7 days. Features derived from pii columns are not allowed online unless the values are tokenized first.

Quickshelf capacity is reviewed monthly by the platform team."""),
("fs-03", "Backfills and retention", "features", """
Offline feature history is retained for 3 years. Training set snapshots are kept for 12 months.

A backfill may cover at most 90 days per run. A backfill that touches a Tier-1 dataset needs approval from the dataset steward before it starts.

Backfills run in the low-priority queue and are paused automatically during the peak hours of the morning batch."""),
# ---------------- model serving
("ms-01", "Deployment stages", "models", """
Models move through four stages: dev, staging, canary and prod. A canary receives 5 percent of the traffic for 24 hours.

During the canary, the deployment rolls back automatically if the error rate goes above 1 percent or if the p95 latency grows by more than 25 percent compared with the current prod model.

Promotion from staging to canary needs a passing evaluation report attached to the registry entry."""),
("ms-02", "Model registry and risk tiers", "models", """
Every model is registered with a version, an owner, the id of its training data snapshot and a risk tier: low, medium or high. A model card is required for all tiers.

Models in the high tier need independent validation and the sign-off of the model risk committee before they reach prod.

The registry entry links to the feature versions used in training, so that a feature change can be traced to the models it affects."""),
("ms-03", "Monitoring and drift", "models", """
Drift is checked daily with the population stability index (PSI). A PSI above 0.2 raises an alert to the model owner.

Performance is reviewed every month for high-tier models and every quarter for the others. After drift is confirmed, the retraining SLA is 14 days.

Monitoring dashboards show PSI per feature and the share of requests that fall back to a default value."""),
# ---------------- observability
("ob-01", "Lineage and impact analysis", "observability", """
Lineage is captured automatically at column level and retained for 2 years. Lineage is visible in the catalog for every dataset and feature.

Before a schema change to a Tier-1 dataset, the owner must run an impact analysis from the lineage graph and attach it to the change request. The analysis lists every downstream dataset, feature and model.

Unknown consumers found during an analysis must be contacted by the owner before the change is merged."""),
("ob-02", "Incident handling", "observability", """
Incidents have three severities, Sev1 to Sev3. A Sev1 incident must be acknowledged within 10 minutes. A Sev2 incident must be acknowledged within 30 minutes.

A postmortem is due within 5 business days for Sev1 and Sev2 incidents. The postmortem is blameless and lists actions with owners and dates.

Every incident gets its own chat channel named inc-YYYYMMDD-short-name."""),
("ob-03", "Cost controls", "observability", """
Every resource needs three tags: team, cost-center and env. Untagged resources are reported to the owning platform team each week.

Budget alerts fire at 80 percent and at 100 percent of the monthly budget. Idle clusters are terminated after 45 minutes without activity.

A weekly cost report is sent to every team lead with the top five cost drivers."""),
]

if __name__ == "__main__":
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "corpus_a")
    os.makedirs(out, exist_ok=True)
    for did, title, topic, body in D:
        with open(os.path.join(out, f"{did}.md"), "w") as fh:
            fh.write(f"---\nid: {did}\ntitle: {title}\ntopic: {topic}\n---\n{body.strip()}\n")
    print(f"wrote {len(D)} docs to {out}")
