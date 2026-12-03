---
id: ing-02
title: Streaming ingestion
topic: ingestion
---
Event streams use Tidewater topics. A new topic gets 12 partitions by default; teams can ask for more through a platform ticket. Topic data is kept for 7 days.

Messages are written with idempotent keys, so a producer retry never creates a duplicate. Messages that fail validation go to the dead-letter queue of the topic, and the dead-letter queue is kept for 21 days.

The end-to-end latency target, from producer write to table commit, is 90 seconds at the 95th percentile. The streaming on-call checks this latency on the first screen of the ingestion dashboard.
