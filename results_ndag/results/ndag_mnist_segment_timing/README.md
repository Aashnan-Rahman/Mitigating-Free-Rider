# Measured MNIST segment timing comparison

100 clients, 100 rounds, non-IID, FR3 40%, seed 42, CPU/6 threads, three local SGD epochs.
No network communication is measured. Paired sequential workflows are not a detector-only controlled speedup test.
Our active-client/trap workload changes; STD retains all clients and freshly fits five epochs per round.
Five epochs/reset frequency are declared reproduction choices, not settings established by Lin et al.
Checkpoint/logging and unassigned harness costs are included separately, without attributing them to detection.
Instrumentation CSV publication is excluded and recorded in each timing_summary.json.

| Segment | Ours s/round | STD-DAGMM s/round |
|---|---:|---:|
| Honest training | 10.796022 | 11.120303 |
| Fabrication | 0.004325 | 0.014805 |
| Client evaluation | 0.050518 | 0.000000 |
| Traps + scheduling | 0.000154 | 0.000000 |
| Features + preparation | 0.054780 | 0.015352 |
| Detector fitting | 0.000000 | 5.019904 |
| Decision / scoring | 0.003432 | 0.088692 |
| Aggregation | 0.007627 | 0.017590 |
| Global evaluation | 0.663765 | 0.667117 |
| Research logs + checkpoint | 0.417916 | 0.261634 |
| Unassigned / harness | 0.003150 | 1.057800 |
