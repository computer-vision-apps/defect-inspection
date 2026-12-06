# Debug this: good heat maps, poor ranking

A real result from this project, measured on the MVTec AD `screw` test photos with the PaDiM model
(`evidence/real/mvtec-screw.json`):

| Pixel AUROC | Image AUROC |
| ---: | ---: |
| 0.976 | 0.739 |

The heat maps mostly light up the right pixels, and yet the model ranks whole photos only a little better than
chance. Compare `bottle` in the README's results table, where both numbers are above 0.98.

## The question

Explain, with evidence from the report and from the photos, why a model whose heat maps are mostly right can still
rank whole photos poorly. Then say what you would change, and how you would test that change **without looking at
the test photos**.

Write your answer in a few paragraphs of your own. There is no solution in this repository.

## Pointers

1. Load the report and look at the per-photo scores:

   ```python
   import json
   report = json.load(open("evidence/real/mvtec-screw.json"))
   rows = report["models"]["padim-r18-v1"]["images"]   # id, label, defectType, score, candidate
   ```

2. Find the line that turns a heat map into one score for the whole photo (`FeatureDetector.infer` in
   `backend/inspection/detection/detectors.py`). Which pixel decides a photo's score?
3. Compare the scores of good photos with those of defective photos. Do the two groups overlap? Which good photos
   score highest?
4. `byDefect` in the report shows how each defect type fares. Are they all equally hard?
5. In the app, open **Results**, choose a high-scoring good photo under the screw table's failure list and
   **Inspect this photo**. Where on the photo is the hottest region?
6. The ground-truth masks are in `.local/data/prepared/mvtec/screw/`. How many pixels does a typical defect cover,
   compared with a whole photo?
7. The thresholds were chosen on the validation photos. Anything you try must be judged on the validation photos
   too. The test photos stay closed until you have decided what to ship.
