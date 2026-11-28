# Measured CIFAR-10 segment timing comparison

100 clients, 100 rounds, non-IID, FR3 40%, seed 42, CPU/6 threads, three local SGD epochs.
No network communication is measured. Paired sequential workflows are not a detector-only controlled speedup test.
Our active-client/trap workload changes; STD retains all clients and freshly fits five epochs per round.
Five epochs/reset frequency are declared reproduction choices, not settings established by Lin et al.
Checkpoint/logging and unassigned harness costs are included separately, without attributing them to detection.
Instrumentation CSV publication is excluded and recorded in each timing_summary.json.

| Segment | Ours s/round | STD-DAGMM s/round |
|---|---:|---:|
| Honest training | 29.393486 | 28.980758 |
| Fabrication | 0.058055 | 0.057516 |
| Client evaluation | 0.327521 | 0.000000 |
| Traps + scheduling | 0.000478 | 0.000000 |
| Features + preparation | 0.241308 | 0.047651 |
| Detector fitting | 0.000000 | 15.084755 |
| Decision / scoring | 0.009900 | 0.319852 |
| Aggregation | 0.032129 | 0.048285 |
| Global evaluation | 1.680422 | 1.688087 |
| Research logs + checkpoint | 0.846827 | 0.676608 |
| Unassigned / harness | 0.007275 | 1.354732 |
