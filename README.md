# Free-Rider Detection in Federated Learning

This repository contains federated learning simulations for studying clients that participate without carrying out the expected local training.

## SPARC-FL

SPARC-FL compares client updates with their peers and requires repeated evidence before removing a client. The paper evaluates the detector on MNIST and CIFAR-10 under IID and non-IID data.

- [SPARC-FL manuscript v7.7](https://github.com/Aashnan-Rahman/Mitigating-Free-Rider/blob/v15.4-paper-version/result_check/paper_version_staging/versions/v07_7_sparc_fl/paper_v7_7_all_in_one.pdf)
- [Paper code and experiment branch](https://github.com/Aashnan-Rahman/Mitigating-Free-Rider/tree/v15.4-paper-version)
- [Run guide for the paper branch](https://github.com/Aashnan-Rahman/Mitigating-Free-Rider/blob/v15.4-paper-version/RUN_GUIDE.md)

## Earlier SWT-CP simulator

The default branch contains the earlier Suspicion-Weighted Trap Detection with Cumulative Penalty simulator. From the repository root, install the dependencies and run the small data-flow check.

```sh
python -m pip install -r requirements.txt
python run_experiment.py --smoke
```

To run a configuration file, use `python run_experiment.py --config configs/example.json`. The [experiment notebook](./experiment_notebook.ipynb) provides a notebook entry point, and [guidelines.md](./guidelines.md) describes the original simulator.

Each run writes its configuration, global and client metrics, and detection records under `output_dir/run_name/`. Set the output directory and run name in [config.py](./config.py) or in a JSON configuration.
