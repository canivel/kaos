# Where does check replay spend time?

On a Mac with 256 TypeScript rules and 16 files in one directory, matching and running the checks took **14.44 ms** with the new selector. The previous implementation took **41.16 ms**. This change reduced time in that step by 65%. It has little effect on a single rule.

The previous selector parsed each path for each rule. Kaos now groups rules by directory and file extension once per scan. It combines matching rules from parent directories and restores the original ranking. The next scan reads the current rules again, so a retired check cannot stay active in a cache.

## Measure the same checks

Run `python -m benchmarks.factory.scan_profile` from the repository root. Both selectors use the same memory bank and files. The script alternates their order for 21 pairs and compares the entire ordered report each time. It checks the expected file and line of every violation. The fixtures include comments that look like calls, valid replacements and real violations.

| Active rules | Folders | Files | Expected violations | Previous median | Indexed median | Previous p95 | Indexed p95 |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 1 | 1 | 1 | 0.144 ms | 0.146 ms | 0.172 ms | 0.176 ms |
| 32 | 1 | 2 | 16 | 1.55 ms | 1.30 ms | 1.74 ms | 1.37 ms |
| 256 | 1 | 16 | 128 | 41.16 ms | 14.44 ms | 42.03 ms | 14.82 ms |
| 256 | 16 | 16 | 128 | 53.04 ms | 15.95 ms | 55.44 ms | 16.48 ms |

For 128 rules, a batch of one, four or sixteen simultaneous readers finished in 7.9, 46.3 and 330.4 ms respectively at the median. At sixteen threads, the combined CPU time was 1,095 ms per batch. The readers shared a project, database and Python process. These numbers cover simultaneous scans only. They do not measure parallel model inference or complete Factory builds.

## Check the rest of the local workload

Run `python -m benchmarks.factory.host_profile --files 100000` to generate 100,000 one-line files in a temporary repository. The default uses 1,000 files. Each measurement below uses 21 samples. The first snapshot took 5.91 seconds once. CLI help and the first event each launch a separate process. The first event creates a database, registers an agent, records one event and closes the database. File system caches remain warm.

| Operation | Median elapsed | p95 elapsed | Median CPU in measuring process |
| --- | ---: | ---: | ---: |
| Launch CLI help | 141 ms | 200 ms | 1.3 ms |
| Start and record an event | 49 ms | 85 ms | 1.1 ms |
| Search 2,000 memories | 7.6 ms | 8.9 ms | 7.6 ms |
| Snapshot unchanged files | 290 ms | 328 ms | 9.6 ms |
| Diff from an empty tree and count all changes | 5,555 ms | 7,458 ms | 61.9 ms |

The CPU column excludes child processes, including the CLI and Git. A large gap includes time waiting for another process and I/O. This test cannot attribute the gap to disk alone. The next measurements should separate Git work from storage latency and compare full patches with changed-path summaries for callers that only need paths.

The host was an Apple M5 Max running Python 3.12.14 and Apple Git 2.54.0. A local model benchmark ran concurrently. Neither profile calls a model. Repeat on Windows, Linux and Intel Mac before extrapolating. We have no Rust comparison or evidence for changing the language of the whole application.
