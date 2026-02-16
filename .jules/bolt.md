## 2024-05-23 - [Optimization Journal]
**Learning:** Always check if full object details are needed when fetching lists.
**Action:** Use projection in MongoDB queries to exclude large fields when only summary data is needed.
## 2024-05-23 - [Optimization Journal]
**Learning:** MongoDB projections can't calculate array length directly.
**Action:** Project the minimal field (e.g. issues.code), compute count in Python, and strip the array to minimize payload.
## 2024-05-23 - [Optimization Journal]
**Learning:** MongoDB projections for array length are tricky.
**Action:** Store computed counts (e.g. issues_count) as scalar fields during upsert to allow O(1) retrieval and minimal network payload.
