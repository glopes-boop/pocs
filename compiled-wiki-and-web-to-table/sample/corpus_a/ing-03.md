---
id: ing-03
title: Schema evolution and contracts
topic: ingestion
---
Every dataset has a contract.yaml file that lists columns, types and the owning team. Adding a nullable column is accepted automatically. Widening a type, for example int to long, needs a review by the Platform Data Contracts team.

A breaking change, such as removing or renaming a column, requires a new major version of the dataset. The old major version must stay available for a deprecation period of 60 days, and consumers are notified when the notice starts.

The schema registry is owned by the Platform Data Contracts team. Contract files are validated in the pull request that changes them.
