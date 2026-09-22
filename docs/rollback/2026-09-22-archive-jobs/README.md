# Rollback snapshot: 2026-09-22 archive jobs

The three LaunchAgent plists that were live before this change, copied here by the
coordinator on 2026-09-22 from `/Users/anthony/Library/LaunchAgents`. To roll back, copy any
of these back over the live file and run `scripts/install_archive_jobs.sh`, or boot the job
out and back in by hand.

| File | SHA-256 of the copy in this folder |
|---|---|
| `com.anthony.browser-shield.watv-emergency-archive.plist` | `b5d1a4fe38549f38f0680d53704c46dd1516b5af14b2087177e30755e81efa38` |
| `com.anthony.browser-shield.refresh-archive.plist` | `0d7d24aecc8953e0edb3140bc585edeeb7983408ed1ac3201cb66fec090f5202` |
| `com.anthony.browser-shield.refresh-watv-truth.plist` | `016b6c022fb56176fc653d81029cc38ddee9049807b375e7e2d94dc3ce1593e7` |

## What changed and why

Schedule, per ruling Q5 = A in the Stale Fleet Jobs plan:

- `watv-emergency-archive` stays daily at 01:10. Evidence gathered 2026-09-22 shows this job
  is working and picking up each new WATV article, so nothing about its cadence changes.
- `refresh-archive` and `refresh-watv-truth` move from daily to weekly, Saturday 02:00 and
  03:30. They rebuild thousands of unchanged Word files on Google Drive every night, which
  also loads the Drive sync the church backup depends on.
- All three now take an exclusive lock so only one runs at a time, and all three write a
  heartbeat on every exit path.
