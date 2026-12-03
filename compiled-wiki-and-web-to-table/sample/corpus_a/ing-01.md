---
id: ing-01
title: Batch landing zone
topic: ingestion
---
Files from batch sources arrive in the landing bucket. Every file is named source_date_seq, for example crm_20261101_003. The maximum accepted file size is 2 GB; larger files are rejected and the producer receives an automatic ticket.

The Harbor job scans the landing bucket every 30 minutes. A file counts as late when it arrives more than 36 hours after its expected delivery time. Late files are not processed automatically: the producer must ask the dataset steward to approve a manual load.

Files older than 14 days are moved from landing to the cold archive. The archive keeps the original bytes unchanged, so a load can always be replayed from it.
