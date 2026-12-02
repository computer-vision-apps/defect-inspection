# The synthetic tray

The tray screens (**Tray inspection** and **Tray dataset**) use computer-generated photos of a four-pocket tray. They
exist so the app can be tried with no download and so the tests have a dataset that is the same on every computer.
**The results on this page say nothing about real parts.** The real-photo results are in the
[README](../README.md#results).

## The photos

Each tray has four pockets and three orange marker dots. The generator draws trays with different finishes, lighting,
glare, blur and small shifts, and puts a missing insert or a scratch in some of them. Run `python -m tools.experiment
generate` to create them in `.local/`. The same seed (6081) always produces the same bytes. The manifest of
fingerprints has SHA-256 `02fe7cf899244ea76b80a77ad1e50044446053e49c80aed4589d3e1deb998988`, and the app checks every
photo against it before decoding it.

| Split | Batches | Photos | Acceptable | Missing insert | Scratch |
| --- | --- | ---: | ---: | ---: | ---: |
| Train | B01 to B04 | 96 | 64 | 16 | 16 |
| Validation | B05, B06 | 48 | 32 | 8 | 8 |
| Held-out test | B07, B08 | 48 | 32 | 8 | 8 |

There are two photos of each of 96 trays, taken with different shifts and lighting. A tray never appears in two
splits, so the test photos show trays the models have not seen. All splits come from the same generator, so the test
is easier than real life: the geometry is identical, and the validation and test photos look a lot like the training
ones.

## The two models

Both find the three marker dots, warp the photo so the dots land on fixed positions, and check that a fourth dot lands
where it should (within 2 pixels). If a dot is hidden or the warp is implausible, the photo goes to review with no
score. Otherwise the models compare each pocket with a clean tray.

- **Reference difference** scores a photo by the largest share of changed pixels in any pocket.
- **Regional logistic** fits a small logistic regression on nine measurements of each pocket (how much changed, edge
  differences, the size of the biggest changed area and so on) and scores a photo by its worst pocket. It was fitted on
  the training photos with the labels, which real defects rarely allow.

Thresholds were chosen on the validation photos before the test photos were scored.

## Held-out results (not real-world accuracy)

Scored on 1 December 2026 on an AMD Ryzen 7 7840HS, CPU only, Python 3.13, OpenCV 4.12, from
[`evidence/synthetic/evaluation-v1.json`](../evidence/synthetic/evaluation-v1.json).

| Model | Missed defects | Good parts flagged | Needs review | Median time |
| --- | ---: | ---: | ---: | ---: |
| Reference difference | 0/16 | 10/32 | 20/48 | 5 ms |
| Regional logistic | 1/16 | 10/32 | 10/48 | 5 ms |

Counted per tray instead of per photo (a tray counts as defective if any photo of it is called defective, and as
review if any photo is), both models missed 0 of 8 defective trays, flagged 5 of 16 good trays, and sent 10 and 6 of
24 trays to review.

The 10 good photos both models flagged come from one batch with a shifted cosmetic pattern. That is the main weakness
of this approach: any change in surface finish looks like damage.
