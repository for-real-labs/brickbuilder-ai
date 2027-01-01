# Pip Premium · Limit examples to reviewed builds

- **Date** 2026-12-31
- **Agent** Pip Premium (`pip-premium`)

## What changed

- Premium now searches the ten reviewed builds registered December 28–31, their 56 sections and 28 lessons. The registration tool still accepts future reviewed examples.
- Removed the Standard archive and its importer, including the swept wings recipe, all other Standard recipes, worked components and style examples.
- Removed 142 older set excerpts, the coupe suggestions and 70 car mounts. The offline comparison tool now uses the same example library as generation.
- Preserved the car programs to replay saved builds. The worker checks for reviewed models at startup.

## Why

A bat draft cited the swept wings recipe and built flat wing panels. A second image-guided dragon draft cited the same recipe. Both runs came before the change. Neither demonstrated transfer of the reviewed Medieval Dragon's articulated wing mechanism.

## What stayed the same

Pip Standard, the Premium agent ID, pricing, part and color checks, assembly replay, and the 70 native construction techniques are unchanged. New Premium runs can use reference images and separately approved assembly submissions.

## Results

A fresh offline bat search offered the Medieval Dragon's wing, jaw and toe lessons. The mount index has 263 entries from reviewed builds. Preflight succeeded without the former archive.

## Not verified

No paid generation ran against the changed library. Removing a competing suggestion does not guarantee an articulated result. Some mechanisms, including a car hood hinge, no longer have a matching reviewed donor.

## Where it lives

- [Premium portfolio](../../backend/pip_premium_chatgpt/engine/portfolio.py)
- [Reviewed studies](../../backend/pip_premium_chatgpt/reference/portfolio/)
- [Retrieval checks](../../backend/tests/test_workshop_portfolio.py)
