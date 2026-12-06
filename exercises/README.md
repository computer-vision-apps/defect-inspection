# Exercises

Five short coding exercises and one debugging task. Each stub raises `NotImplementedError` until you write it, and
there are no solutions in this repository. Reading the matching page of the [learning guide](../docs/learning.md)
first helps.

```sh
python -m pytest -m exercise exercises -v          # run all exercise tests
python -m pytest -m exercise exercises -k auroc    # run one
```

The tests are excluded from the normal test run and from CI, so they stay red until you make them green.

| File | You write | Learning page |
| --- | --- | --- |
| [`auroc.py`](auroc.py) | AUROC from scores and labels, with tied scores | ROC and AUROC |
| [`mahalanobis.py`](mahalanobis.py) | Mahalanobis distance with a regularised covariance | Mahalanobis distance |
| [`coreset.py`](coreset.py) | Greedy coreset selection | Nearest neighbours and coresets |
| [`thresholds.py`](thresholds.py) | A threshold for a target false-accept rate, and the review share | Two thresholds and a review band |
| [`homography.py`](homography.py) | The inlier ratio of a homography | The reference model |
| [`debug_screw.md`](debug_screw.md) | An explanation, from the real results | Image and pixel metrics |

Compare your AUROC with `backend/inspection/ranking.py` and your thresholds with `backend/inspection/policy.py` only
after your tests pass.

## Review three circuit boards

Open **Inspect photos → Real photo playback**. The boards have PaDiM scores of 23.73, 10.37 and 17.16. The policy
passes below 10.87 and flags from 14.08. For each board, write down whether you would accept, reject or hold it, what
you would check on the physical board, and what information could change your decision. Then decide which error
would cost more in your inspection process and what you would measure before changing either threshold.
