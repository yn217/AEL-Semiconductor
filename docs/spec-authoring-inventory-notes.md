# Specification authoring inventory

The read-only inventory includes registered specification artifacts in the
selected profile. It separates source units from generated requirement
candidates and leaves their classification open for review.

```powershell
python sael.py --project examples/sync_fifo --format json spec-authoring-inventory --limit 20
python sael.py --project examples/sync_fifo --format json spec-authoring-inventory --offset 20 --limit 20
```

Use the returned `next` offset until it is null. The page includes the full
unit count, source hashes, snapshot and inventory digest. Compare the digest
between pages to detect changes. Repeat `--artifact ID` to select registered
artifacts explicitly. Unavailable or out-of-profile selections remain visible
in `unavailableArtifacts` and prevent a complete inventory. The page limit
is 200 units.

This command does not run AI, approve requirements, or modify source files.
