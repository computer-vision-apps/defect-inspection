# Learning guide

Eight short pages on the ideas behind this project, each with numbers you can check and links to the code that uses
them. After a page, try the matching [exercise](../exercises/README.md). Every number here comes from this
repository's own results, and the commands to reproduce them are in the [README](../README.md).

1. [Supervised and unsupervised anomaly detection](#1-supervised-and-unsupervised-anomaly-detection)
2. [Why pretrained features find defects they have never seen](#2-why-pretrained-features-find-defects-they-have-never-seen)
3. [Mahalanobis distance](#3-mahalanobis-distance)
4. [Nearest neighbours and coresets](#4-nearest-neighbours-and-coresets)
5. [ROC and AUROC](#5-roc-and-auroc)
6. [Two thresholds and a review band](#6-two-thresholds-and-a-review-band)
7. [Image and pixel metrics](#7-image-and-pixel-metrics)
8. [Class imbalance and denominators](#8-class-imbalance-and-denominators)

Also: [the reference model](#the-reference-model-keypoints-and-homography), which exercise 5 uses.

## 1. Supervised and unsupervised anomaly detection

A **supervised** detector learns from examples of every class: here, photos labelled "good" and photos labelled with
each kind of defect. It works well when defects are common and look alike. The synthetic tray model is like this: it
was fitted on 32 labelled defective photos and 64 good ones.

An **unsupervised** detector learns only what *good* looks like, then flags whatever differs. Real factories have this
problem: a good part is made thousands of times, while a given defect may appear a handful of times and in new forms.

Worked example. In VisA `pcb1`, the 71 defective test photos are spread over four defect types: 35 *Melt*, 14
*Missing*, 11 *Bent* and 11 *Scratch*. A supervised model would need many labelled photos of each, and would still
say nothing about a fifth kind of defect. The models here were fitted on **904 good photos and no defective ones**.

The price: an unsupervised model cannot tell a defect from any other unusual thing. A shadow, a smudge or a part
turned a few degrees is also "unlike the good photos".

Code: the fitting tool takes only photos labelled good, in `train = [s for s in data.split("train") if not s.is_defect]`
in [`tools/fit.py`](../tools/fit.py).

**Exercise idea:** list three things besides defects that could make a good part look unusual in your own setting.

## 2. Why pretrained features find defects they have never seen

Comparing raw pixels fails when anything shifts or changes brightness. Instead, the models cut each photo into patches
and describe every patch with **features** from a network (ResNet-18) trained on a million ImageNet photos. Early layers
respond to edges and colours, later ones to textures and parts. None of this was trained on screws or circuit boards,
but the descriptions are useful anyway, because a scratch, a dent or a missing part changes local texture and edges in
ways the network represents.

Worked example. A photo is resized to 256 × 256 pixels. The network's first three layers give a 32 × 32 grid of
patches, each described by 64 + 128 + 256 = **448 numbers**. PaDiM keeps 100 of them. At each of the 1,024 grid
positions it stores a mean (100 numbers) and a covariance inverse (100 × 100 numbers), four bytes each:

1,024 × (100 + 10,000) × 4 = 41,369,600 bytes, which is within 2 KB of the real file (41,371,117 bytes) for every part.

Nothing about defects is stored. A defect is simply a patch that does not fit what that position usually looks like.

Code: [`detection/backbone.py`](../backend/inspection/detection/backbone.py) and
[`detection/embedding.py`](../backend/inspection/detection/embedding.py).

## 3. Mahalanobis distance

Ordinary distance treats every direction alike. If a feature normally varies a lot, a large difference in it is
unremarkable, while a small difference in a stable feature is a red flag. **Mahalanobis distance** measures how many
"normal standard deviations" away a point is, taking both the spread of each feature and their correlations into
account:

`d(x) = sqrt((x − mean)ᵀ · Σ⁻¹ · (x − mean))`, where Σ is the covariance of the good examples.

Worked example. Two features with mean (0, 0) and covariance `diag(4, 1)`: the first varies twice as much (standard
deviation 2) as the second (1).

| Point | Ordinary distance | Mahalanobis distance |
| --- | ---: | ---: |
| (2, 0) | 2.00 | 1.00 (one standard deviation along the loose feature) |
| (0, 2) | 2.00 | 2.00 (two along the stable one) |
| (2, 1) | 2.24 | 1.41 |

With few photos the covariance can be singular, so PaDiM adds 0.01 to its diagonal before inverting it. Two features
that always move together, `[[1, 1], [1, 1]]`, cannot be inverted, but with `+0.01·I` the point (1, −1), which breaks
the pattern, gets a distance of 14.1.

Code: [`detection/padim.py`](../backend/inspection/detection/padim.py). **Exercise 2.**

## 4. Nearest neighbours and coresets

PatchCore skips the Gaussian. It keeps a **memory bank** of patch features from good photos and scores a new patch by
its distance to the *nearest* patch in the bank. A patch that resembles something seen on a good part scores low.

The bank would be huge: 200 training photos × 1,024 patches = 204,800 vectors. A **coreset** keeps a small subset that
still covers the cloud. **Greedy selection** starts anywhere and repeatedly adds the point farthest from everything
chosen so far.

Worked example, in one dimension. Points 0, 1, 2, 10, 11 and 20, starting from 0:

1. Distances to {0}: 1, 2, 10, 11, 20, so pick **20**.
2. Distances to {0, 20}: 1, 2, 10, 9, so pick **10**.

Three picks (0, 20, 10) already cover the cloud within 2 units. PatchCore here keeps 10%: 20,480 vectors per part.
To keep the search quick the distances are measured after a random projection to 128 dimensions.

Fitting PatchCore took 13 to 15 minutes per part on the development machine (while other jobs were running), against
roughly 1 to 6 minutes for PaDiM. Scoring compares every patch with the whole bank, so the median time per photo was
94 to 106 ms against 20 to 28 ms for PaDiM. The extra time bought accuracy on some parts: `metal_nut` and `bottle` reach
image AUROC 1.000, and `capsules` rises from 0.616 to 0.735.

Code: [`detection/patchcore.py`](../backend/inspection/detection/patchcore.py). **Exercise 3.**

## 5. ROC and AUROC

A model gives each photo a score. Whether a photo is "flagged" depends on a threshold. **AUROC** asks a question that
does not depend on any threshold: *if I pick a random defective photo and a random good photo, how often does the
defective one score higher?* Ties count as half.

Worked example. Defective photos score 0.35 and 0.8, good photos 0.1 and 0.4. The four (defective, good) pairs:

| Defective | Good | Result |
| ---: | ---: | --- |
| 0.35 | 0.1 | win |
| 0.35 | 0.4 | loss |
| 0.8 | 0.1 | win |
| 0.8 | 0.4 | win |

Three wins out of four: AUROC = **0.75**. A coin flip gives 0.5, and 1.0 means every defective photo outranks every
good one. It is called the area under the ROC curve because plotting the share of defects caught against the share of
good parts flagged, for every threshold, gives a curve with exactly that area.

In the results: `bottle` with PaDiM has image AUROC 0.995, `capsules` 0.616. AUROC says how well the scores *rank*, but not
whether the thresholds you chose are good. Section 6 covers that.

Code: [`ranking.py`](../backend/inspection/ranking.py). **Exercise 1.**

## 6. Two thresholds and a review band

One threshold forces every photo into "good" or "defective", and the ones near the line are coin flips. This app uses
two: below `low` is a **pass candidate**, from `high` up is a **defect candidate**, and the band in between goes to a
person. Moving the thresholds trades three counts against each other: defects that pass (false accepts), good parts
flagged (false rejects), and photos sent to review.

Worked example. The 59 validation photos of `pcb1` (29 defective, 30 good) with PaDiM:

| low | high | False accepts | False rejects | Review | Cost 6·FA + 3·FR + 1·review |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 12.0 | 12.0 (one cut) | 5 / 29 | 5 / 30 | 0 | 45 |
| 14.0 | 14.0 (one cut) | 12 / 29 | 1 / 30 | 0 | 75 |
| 9.0 | 16.0 | 0 / 29 | 1 / 30 | 38 | 41 |
| 10.0 | 14.0 | 0 / 29 | 1 / 30 | 23 | 26 |
| **10.87** | **14.08** (default) | **0 / 29** | **1 / 30** | **20** | **23** |

The costs are the weights the default policy uses: a missed defect hurts twice as much as a false alarm, and a review
costs a little. The default is the pair with the lowest cost on the validation photos. A different factory would
weigh these differently, which is why the Thresholds screen lets you move them and save a new version.

Two cautions. First, the thresholds are tuned on 59 photos, so they fit those photos a little too well: on the 141
held-out `pcb1` photos the same thresholds missed 7 of 71 defects. Second, the right answer depends on cost, not
accuracy.

Code: [`policy.py`](../backend/inspection/policy.py). **Exercise 4.**

## 7. Image and pixel metrics

There are two questions you can ask of a heat map.

- **Image-level:** does this photo contain a defect? Each photo has one score (the largest value of its map), and
  image AUROC ranks photos. This is what decides pass, review or defect.
- **Pixel-level.** Does the map light up the right pixels? Pixel AUROC ranks the pixels covered by a usable heat map
  and a matching annotation. Background in a good photo has a zero mask.

They can tell different stories about the same model. The results table shows `pcb1` at 0.867 for images and 0.989 for
pixels, and `screw` at 0.739 and 0.976. A high pixel score tells you the map points at the right place often enough to
be useful to a reviewer. It does not tell you that whole photos are ranked well. Always report which one you mean.

Localization is also only as good as the masks: the datasets' masks mark defects by hand, and a model may flag a
real but unlabelled oddity, which then counts as a mistake.

The [debugging exercise](../exercises/debug_screw.md) asks you to investigate one of these gaps with the real data.

[`tools/scoring.py`](../tools/scoring.py) aligns reference masks with their photos before resizing the maps and
masks to 256 × 256. For reference difference, only the pixels within the model's valid overlap contribute. If an
annotated defect falls outside that overlap, the evaluator skips that mask. [`tools/evaluate.py`](../tools/evaluate.py)
reports the ranking and the number of usable masks and good-photo backgrounds.

## 8. Class imbalance and denominators

Real defects are rare, and test sets are often lopsided. `bottle` has 44 defective and 14 good test photos. A model that
calls *everything* a defect is right 44 times out of 58, an "accuracy" of 75.9%, and has caught every defect. That
number is not useful.

So this project never reports a single accuracy. Every count comes with its denominator: PaDiM on `bottle` missed
**0 of 44** defects and flagged **2 of 14** good bottles. The two denominators differ, so the rates differ too: 0%
and 14.3%. With only 14 good photos, one more mistake would move the second rate by 7 points. Small denominators
mean wide uncertainty. Quote both counts and do not round a ratio to look better.

Three habits that follow:

- Report **missed defects out of all defective photos**, and **good parts flagged out of all good photos**, separately.
- Report **review workload out of all photos**. A model that sends 108 of 113 photos to review (as PaDiM does for
  `capsules` at its default thresholds) misses little but saves nobody any work.
- Keep the test photos untouched until the thresholds are fixed, then score them once. Looking at them while tuning
  turns an estimate into a hope.

## The reference model: keypoints and homography

The reference model lines a photo up with one good photo before subtracting. It finds corner-like keypoints in both
pictures (ORB), matches each keypoint to its most similar partner, keeps matches that are clearly better than the
runner-up (the ratio test), and fits a **homography**: the 3 × 3 matrix that carries one picture's plane onto the other's.
RANSAC fits it repeatedly on random minimal sets of matches and keeps the fit that most matches agree with.

A match is an **inlier** if the homography carries its point to within a few pixels of its partner. The model gives up
when fewer than 15 matches are inliers, or when the inliers are under a quarter of all the matches. On round or featureless parts such as a bottle
seen from above, there is nothing to match, which is why the reference model sent 56 of 58 `bottle` photos to review.

Worked example. A shift of (+5, −3) carries (0, 0) to (5, −3) and (10, 10) to (15, 7). If the partners are (5, −3),
(15, 7) and (100, 100) for the points (0, 0), (10, 10) and (20, 5), two of three agree: an inlier ratio of 2/3.

Code: [`detection/reference.py`](../backend/inspection/detection/reference.py). **Exercise 5.**
