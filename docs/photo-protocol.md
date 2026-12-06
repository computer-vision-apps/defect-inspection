# Photographing your own parts

The models in this project learn what a good part looks like from photos of good parts. If you photograph your own
objects, follow these rules and the results will mean something.

## What you need

- 100 or more photos of **good** parts for training. More helps; 200 is plenty for one part type.
- A separate set for checking: at least 30 good photos and at least 10 photos of **each** kind of defect you care
  about. Real defects are better than staged ones. If you stage defects, say so in your notes.
- All photos of one part type, taken the same way.

## How to shoot

1. Fix the camera. Use a tripod or a stand, and do not touch the zoom or focus between photos.
2. Use the same background and lighting for every photo. A plain matte background works best. Avoid shiny surfaces
   facing the lamp.
3. Place the part in roughly the same position each time. It does not need to be perfect: the models tolerate small
   shifts, and the reference model aligns the photo by itself.
4. Keep the part sharp and fully in frame, filling at least a third of the picture.
5. Use JPEG or PNG at 1000 to 4000 pixels on the long side. Photos above 16 megapixels are refused.
6. Do not edit the photos. No filters, cropping per photo, or brightness changes.

## What to keep out of the photos

Do not photograph people, screens showing personal data, or anything confidential. The app stores the photos you
upload on your machine, and the public demo deletes them after use, but a photo you do not have the right to share
should not be taken in the first place.

## Folder layout

Put the photos into one folder per part type, using the layout of the MVTec AD download:

```
my-part/
  train/good/0001.png ...          good parts for training
  test/good/0001.png ...           good parts for checking
  test/scratch/0001.png ...        one folder per defect type
  ground_truth/scratch/0001_mask.png   optional: white where the defect is, black elsewhere
```

Masks are optional. Without them you get image-level results (which photos are flagged) but not the pixel-level
score.

## Status

The preparation script (`python -m tools.data prepare`) reads VisA and MVTec AD only. Reading a folder like the one
above is not implemented yet. Until it is, photos taken with this protocol can still be uploaded in the app and
scored by a model fitted on similar parts, but they cannot be used to fit a new category.
