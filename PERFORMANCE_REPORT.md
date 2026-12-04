# Performance report

## Final authority correction

The isolated development run at application-code revision `bec0dbb` transformed 1,600 synthetic messages on the 7,877 MiB Windows workstation. Startup took 15.02 seconds and the peak observed working set was 1,132.36 MiB. Routing was disabled.

| Batch | Throughput | p95 latency | Peak sampled working set |
| ---: | ---: | ---: | ---: |
| 100 | 18.81/s | 66.70 ms | 1,132.30 MiB |
| 500 | 18.83/s | 64.75 ms | 1,132.36 MiB |
| 1,000 | 18.68/s | 63.77 ms | 957.73 MiB |

The previous independent run measured 13.49 seconds to readiness, 1,131.64 MiB peak working set, and 17.36 messages/s at 87.63 ms p95 in the 1,000-message batch. The runs had similar peak memory. Throughput and tail latency vary by run. The harness measures sequential loopback intake, transformation and persistence. It provides no routed-delivery or concurrent-load capacity estimate.

Run [the benchmark procedure](docs/QA.md) from the exact reviewed commit for independent results.

## Release candidate comparison

The release candidate harness processed all **1,600** messages on the Windows workstation with 7,877 MiB usable RAM. Startup was **15.34 s** and idle working set was **949.00 MiB**.

| Batch | Throughput | p95 latency | Peak working set | CPU on one logical core |
| ---: | ---: | ---: | ---: | ---: |
| 100 | 18.04/s | 64.55 ms | 952.52 MiB | 91.90% |
| 500 | 19.06/s | 70.46 ms | 880.17 MiB | 90.79% |
| 1,000 | 13.50/s | 113.05 ms | 744.45 MiB | 84.50% |

The intermediate candidate recorded 16.90 messages/s and 75.73 ms p95 in its 1,000-message batch. The earlier audit recorded 14.62 messages/s at 82.62 ms p95, and the independent acceptance run recorded 18.93 messages/s at 65.23 ms p95. The release candidate showed lower throughput and higher tail latency in the final 1,000-message batch. Clean-checkout tests and validator preparation overlapped part of that run. These single runs characterize local sequential intake with routing disabled.

The benchmark used the candidate runtime immediately before the final oversized-OID rejection guard. The workload uses valid authorities throughout. Raw measurements are in `%TEMP%\FHIRForge-rc-b82b584d\performance-final.json`.

## Historical audit measurement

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
