# Performance report

**Host** Windows, Intel Core i3-12100, four physical cores, eight logical processors and 7,877 MiB usable RAM. Python 3.12.10.

**Cold application startup** 14.55 seconds from launching the Python process to the first successful HTTP readiness probe. This uses the installed environment and does not include dependency installation.

**Idle application** 1127.54 MiB resident memory and 0.00% CPU on a one-logical-core scale over two seconds, after a one-second settling period.

| Batch | Wall time | Throughput | Median latency | p95 latency | Peak working set | CPU, one logical core |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 100 | 6.00 s | 16.66/s | 58.10 ms | 68.21 ms | 1130.96 MiB | 92.14% |
| 500 | 31.05 s | 16.10/s | 59.71 ms | 76.84 ms | 1131.44 MiB | 90.27% |
| 1,000 | 68.40 s | 14.62/s | 67.31 ms | 82.62 ms | 784.98 MiB | 84.04% |

One live loopback server accepted 1,600 unique synthetic ORU^R01 messages across three sequential batches. A temporary SQLite ledger was shared across batches and routing was disabled. Latency runs from HTTP submission to response, including transformation and persistence. Working set was sampled every 50 ms from the actual serving interpreter. CPU is process user plus system CPU time divided by batch wall time. On this eight-logical-processor host, 84.04% on one logical core corresponds to approximately 10.51% of the machine's logical CPU capacity.

The measurements cover sequential local intake. Browser, Java validator, destination latency, concurrent production load, and long-run database growth are outside the measured process workload. The initial run measured the Windows Python launcher for resource use and was discarded. The final run identified the serving interpreter and checked that the ledger reported 1,600 transformations.

Run with Python 3.12 in the project environment after installing the optional QA dependency psutil.

```powershell
.\.venv\Scripts\python.exe tools\benchmark.py
```

Raw measurements are in `%TEMP%\FHIRForge-audit-69c4fc46\performance-final.json`. [Benchmark harness](tools/benchmark.py)
