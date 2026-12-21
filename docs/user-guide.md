# User guide

Quality Bench looks at photos of manufactured parts and tells you where a photo looks unusual. It suggests one of
three outcomes (looks fine, needs review, likely defect) and keeps your final decision next to the evidence. It never
rejects a part by itself.

The numbers in this guide come from the screenshots, which were taken on 1 December 2026 with VisA photos (`pcb1` and
`capsules`, CC BY 4.0, from Amazon). Your own parts will behave differently. See the [README](../README.md) for how well
each model did on held-out photos.

1. [Choose a kind of part and a model](#1-choose-a-kind-of-part-and-a-model)
2. [Add photos](#2-add-photos)
3. [Read the score, the thresholds and the heat map](#3-read-the-score-the-thresholds-and-the-heat-map)
4. [Check the alignment](#4-check-the-alignment)
5. [Record your decision](#5-record-your-decision)
6. [Cancel and retry a batch](#6-cancel-and-retry-a-batch)
7. [Choose and save thresholds](#7-choose-and-save-thresholds)
8. [Compare models on held-out photos](#8-compare-models-on-held-out-photos)
9. [Browse the tray dataset and add annotations](#9-browse-the-tray-dataset-and-add-annotations)
10. [Play back real photos](#10-play-back-real-photos)

## 1. Choose a kind of part and a model

**What it does.** Picks which fitted model looks at your photos. Every kind of part has its own models, because a
model only knows what good parts of that kind look like.

**When to use it.** At the start of every batch, and whenever a model gives results that look wrong for your part.

**How to use it.**

1. Open **Inspect photos**.
2. In **Kind of part**, pick the part. The line below the selectors says which dataset it was learned from, under
   which licence, and from how many good photos.
3. In **Model**, pick **PaDiM**, **PatchCore** or **Reference difference**. The line below describes the choice.
4. In **Thresholds**, keep the default version, or pick one you saved on the [Thresholds](#7-choose-and-save-thresholds) screen.

**What you see.**

![The setup panel with the part, model and threshold version](images/setup.png)

Only models that have been fitted and calibrated appear. A model that could not score any validation photo is left
out, for example the reference model for `metal_nut` and `carpet`.

**How it works.** The three models answer "how different is this patch from a good part?" in different ways.
PaDiM and PatchCore turn each patch of the photo into a vector using a pretrained image network, and compare it with
the vectors of the same place on good parts. The reference model lines the photo up with one good photo and subtracts
them. See [How the models work](architecture.md#model-cards) and [`backend/inspection/detection/`](../backend/inspection/detection/).

**Limits.** A model fitted on `bottle` cannot judge a screw. If you photograph your own parts, a new kind of part
needs its own fitting run (see the README). The reference model only works when the part sits at about the same
angle in every photo.

## 2. Add photos

**What it does.** Gets photos into a batch: your own PNG or JPEG files, or sample photos from the dataset's test set.

**When to use it.** Before every batch. Use samples to learn how a model behaves, and your own photos for real work.

**How to use it.**

1. Under **Your photos**, choose **Add photos** and pick one or more files. Each file is added to the batch as soon as
   it uploads. Choose **Remove** and confirm to delete an upload. Cancel the prompt to keep it. Saved batch results,
   reviews and derived images remain in batch history.
2. Or open **Sample photos** and tick the photos you want. Each one shows its true label from the dataset.
3. Choose **Inspect N photos**. The limits are written under **Your photos**: the largest file, and how many photos fit
   in one batch.

**What you see.** A thumbnail, name and size for each of your photos, then a results table once the batch finishes.
Wrong file types, files over the size limit and photos smaller than 32 pixels on a side are refused with a message,
and nothing is stored.

**How it works.** The browser sends each photo as the raw request body. The server checks the file type and size from
the first bytes before it decodes anything, then keeps the photo in its database, scoped to your browser. Another
visitor cannot see or use your photos. See [`uploads.py`](../backend/inspection/uploads.py).

**Limits.** Only PNG and JPEG, one photo per request, at most 16 million pixels. Photos are kept until you remove
them (on your own computer) or for at most 30 minutes (in the public demo).

## 3. Read the score, the thresholds and the heat map

**What it does.** Shows, for the selected photo, how unusual the model finds it, where, and what that means.

**When to use it.** After a batch finishes. Select a photo with **Show *name*** in the results table.

**How to use it.**

1. Read the sentence under the coloured outcome. It says where the score falls between the two thresholds.
2. Compare the **Source photograph** with the **Heat map**. Brighter colours mean the photo differs more from good
   parts. The white box marks the most unusual region, and its coordinates are listed next to the score.

**What you see.**

![A photo with its heat map and the model's finding](images/heat-map.png)

In this example the photo scores 23.73. The photo passes below 10.87 and counts as a likely defect from 14.08, so it
is a **Defect candidate**. A score in between is **Review required**. The outcomes always say "candidate" because a
person makes the decision.

**How it works.** The score of a photo is the largest value in its heat map. The heat map is smoothed so a single
noisy patch does not dominate. The two thresholds turn the score into one of the three outcomes, and a photo without a
score always goes to review. See [`vision.py`](../backend/inspection/vision.py) and
[`real.py`](../backend/inspection/real.py).

**Limits.** The score is a ranking, not a probability. A high score means "unlike the good photos", which includes
glare, a smudge on the lens and a part that is simply positioned differently. The heat map marks where the model
looked, which is not always where the damage is. In the example above the hottest region is at the edge of the picture.

## 4. Check the alignment

**What it does.** Tells you whether the reference model could line your photo up with its picture of a good part.

**When to use it.** Whenever you use **Reference difference**.

**How to use it.** Select a photo and read **Alignment** next to the score.

**What you see.**

![A photo matched to the reference picture](images/alignment-ok.png)

When alignment works, the line says how many keypoints agreed. When it fails, there is no score and the photo goes to
review:

![Loose capsules in a new arrangement each time cannot be matched](images/alignment-failed.png)

PaDiM and PatchCore show "Not used by this model."

**How it works.** The model finds corner-like points in both pictures (ORB), matches them, and keeps the matches that
agree on one perspective transform (RANSAC). With too few agreeing matches, or a transform that would flip or crush
the photo, it gives up instead of guessing. After warping, brightness differences are removed using the median and
spread of the pixel values. See [`reference.py`](../backend/inspection/detection/reference.py).

**Limits.** Round, symmetric or featureless parts, and loose parts that lie differently every time, give the matcher
nothing consistent to hold on to. The reference model could not align 109 of the 113 `capsules` test photos, and it sent
56 of the 58 `bottle` test photos to review.

## 5. Record your decision

**What it does.** Saves your decision, with a reason, next to the model's finding. Every change is kept as a new
version, so you can see what was decided and when.

**When to use it.** For every photo where the model's suggestion matters.

**How to use it.**

1. Select a photo.
2. Under **Reviewer disposition**, pick **Accept**, **Reject** or **Hold for recheck** in **Disposition**.
3. Write what you saw in **Review reason**. It is required.
4. Choose **Save disposition**. Open **Review history** to see earlier versions.

**What you see.**

![The decision form with two saved versions](images/decision.png)

**How it works.** Decisions are stored as an append-only list. If someone else saved a newer version while you were
typing, your save is refused and the list refreshes, so nobody overwrites a decision they have not seen. See
[`store.py`](../backend/inspection/store.py).

**Limits.** A decision belongs to one browser. At most 20 versions are kept per photo. The app does not tell any other
system about your decision.

## 6. Cancel and retry a batch

**What it does.** Stops a batch that is taking too long, and later finishes only the photos that are left.

**When to use it.** When you started a batch by mistake, or the server was busy.

**How to use it.** While the status says **Running**, choose **Cancel batch**. Later choose **Retry unfinished views**.

**What you see.**

![A cancelled batch with the retry button](images/cancelled.png)

Photos that were finished before the cancel keep their results.

**How it works.** A batch has an attempt number. Cancel and retry both name the attempt they expect, so a stale
click cannot cancel a newer attempt. A retry skips photos that already have a result and uses the same model file, and
it is refused if that file has changed. See [`worker.py`](../backend/inspection/worker.py).

**Limits.** A batch can be retried five times. Photo processing in progress finishes before the cancel takes effect.

## 7. Choose and save thresholds

**What it does.** Lets you choose where "looks fine" ends and "needs review" and "likely defect" begin, and shows what
each choice would have done on photos the model did not learn from.

**When to use it.** When there are too many missed defects, too many false alarms, or too many photos in review.

**How to use it.**

1. Open **Thresholds** and pick the part and model.
2. Move **Pass below** and **Defect from**, or type values. The three counts and the dot plot update as you go.
3. Write a note in **Why these thresholds** and choose **Save as new version**.
4. On **Inspect photos**, pick the saved version in **Thresholds**.

**What you see.**

![Sliders, live counts, a dot plot and the saved versions](images/thresholds.png)

Good photos are dots, defective photos are diamonds, and the shaded band is the review zone. The counts say, for
example, "0 of 29 defective photos would pass". **Validation scores as a table** shows the same data as text.

**How it works.** The counts are computed on the validation photos in your browser while you move the sliders, and
again on the server when you save, so a saved version always carries counts the server computed. Version 1 is the
default chosen on the validation photos by minimising a cost: a missed defect costs 6, a false alarm 3 and a review 1.
Saving never overwrites. See [`policy.py`](../backend/inspection/policy.py) and
[`policies.py`](../backend/inspection/policies.py).

**Limits.** The counts describe the validation photos only. The validation set is small (59 photos for `pcb1`), so a
threshold tuned tightly on it may do worse on new photos, and the results screen shows by how much. Finished batches
keep the thresholds they started with. You can save at most 50 versions per model.

## 8. Compare models on held-out photos

**What it does.** Shows how each model did on photos that were set aside before any threshold was chosen.

**When to use it.** To decide which model to trust for a part, and to see where a model fails.

**How to use it.** Open **Results**. Each part has a table. Open **Share of each defect type caught** under a model
for the breakdown and a list of failures, then choose **Inspect this photo** to see a failure in the inspector.

**What you see.**

![Results tables for each part](images/results.png)

- **Image AUROC**: the chance that a random defective photo scores higher than a random good one. 0.5 is chance and
  1.0 is perfect. It does not depend on any threshold.
- **Pixel AUROC**: how well heat maps rank defect pixels above background. For reference difference, the evaluator
  transforms the mask with the same alignment as the photo and compares pixels within the valid overlap.
- The counts under AUROC show how many photos had an image score or a usable heat-map and mask pair. For a good
  photo, the pixel comparison uses a blank mask. **Unscored photos** still count toward **Needs review**.
- A model without a threshold policy is listed as skipped. This happens when it cannot score any validation photo.
- **Missed defects**, **Good parts flagged** and **Needs review** are counted at the default thresholds, with the
  number of photos they are out of.
- **Median time** is per photo on the CPU named above the table.

The synthetic tray results sit at the bottom, under **Synthetic fixtures (not real-world accuracy)**.

**How it works.** The evaluation tool scores every test photo once and writes a report that the screen displays. The
reports record the date, the computer and the fingerprint of the data. See [`tools/evaluate.py`](../tools/evaluate.py).

**Limits.** These are results on a public benchmark, not on your parts. Test sets are small: 58 photos for `bottle`, so
one photo moves a rate by almost two points.

## 9. Browse the tray dataset and add annotations

**What it does.** Lets you look at the synthetic tray photos, draw a box on one, and send photos to the tray inspector.
The trays are computer-generated and exist so the app can be tried with no download.

**When to use it.** To learn how annotation and batch selection work, or to run the older tray model.

**How to use it.**

1. Open **Tray dataset**. Filter by **Split**, batch, condition or label.
2. Open a photo from the table. Enter **Left (x)**, **Top (y)**, **Width** and **Height** in source pixels, pick an
   **Annotation label**, write an **Annotation note** and choose **Save annotation**.
3. Tick photos and choose **Use selection** to send them to **Tray inspection**.

**What you see.**

![The tray dataset with an annotation box](images/tray-dataset.png)

**How it works.** The tray photos are generated from a fixed seed and checked against a manifest of fingerprints
before they are decoded. Annotations are saved as append-only versions per photo. See
[the synthetic tray notes](synthetic-tray.md) and [`tray.py`](../backend/inspection/synthetic/tray.py).

**Limits.** The tray works only on its own generated photos, which have orange marker dots at fixed positions. It says
nothing about real parts.

## 10. Play back real photos

**What it does.** Shows the original photo, saved heat map and model suggestion for three circuit boards.

**When to use it.** On your first visit, or when you want to compare a successful flag with a missed defect and a false alarm.

**How to use it.**

1. Open **Inspect photos**. **Inspect sample** is open when no usable model is selected. Focus the summary and press
   Enter to open or close it with the keyboard.
2. Compare **Defect flagged**, **Defect missed** and **Good board flagged**. Read their scores and the two thresholds.
3. Try the [review exercise](../exercises/README.md#review-three-circuit-boards).

**What you see.** The flagged defect scored 23.73, the missed defect 10.37, and the false alarm 17.16. PaDiM passes
below 10.87 and flags from 14.08. The heat maps show where it found unusual patches. VisA supplies the photo labels.
During live inspection, the reviewer verifies the evidence and records a final disposition.

![The recorded miss and false alarm alongside the flagged board](images/playback.png)

**How it works.** The browser shows files recorded from the frozen VisA run. The recorder checks the data split and
model hash, reproduces each score, and saves resized photos and overlays. See [`record_playback.py`](../tools/record_playback.py).

**Limits.** Playback uses three selected examples and cannot make a fresh prediction. To score new photos, load a fitted model.

## Fit a model for live inspection

The server checks the files in `artifacts/` when it starts. If **Inspect photos** says no fitted models were found,
prepare a model with the steps below, restart the server and reload the page. If you already have trusted files, keep
each category's `manifest.json`, fitted `.npz` files and `validation.json` together. For PaDiM and PatchCore keep
`backbone.json` beside the ONNX file. Use `DEFECT_ARTIFACTS_DIR` for a different location. The server checks the
fingerprints in the manifests before loading models. See the [dataset and model register](dataset-register.md).

Run the following from the repository root with the same Python environment used in the quick start. A full clean
refit was run for the original evaluation on 1 December 2026. The current checks reused those artifacts. Installing
the optional fitting tools, downloading the datasets and fitting the models afresh were not retested.

```sh
python -m pip install -r tools/requirements-fit.txt --index-url https://download.pytorch.org/whl/cpu --extra-index-url https://pypi.org/simple
python -m tools.fit_backbone
python -m tools.data fetch visa
python -m tools.data prepare visa pcb1 capsules
python -m tools.pipeline visa pcb1 capsules
python -m tools.evaluate visa pcb1 --threads 2 --output-dir .local/replay
```

The first VisA download is about 1.9 GB. The pipeline fits on good training photos and saves thresholds from the
validation set. After restart, select a kind of part and model and try **Sample photos** or **Add photos**.
See the [photo protocol](photo-protocol.md) for taking your own pictures.
