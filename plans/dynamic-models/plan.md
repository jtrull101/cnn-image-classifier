# Dynamic model generation

## Goal

Pick up the unmerged work on branch `feat/dynamic-models` (kept on the remote, last commit
2026-06-06): models built to fit the dataset and hardware, including pretrained backbones, not only
the from-scratch CNNs `ArchitectureFactory` makes today.

## What the branch holds

Three commits on a 2026-05-31 base that `main` has since moved far past (101 files differ):

- `ArchitectureFactory.create_backbone`: transfer learning on a pretrained ImageNet backbone
  (`mobilenetv2`, `efficientnetb0`) with a `Rescaling` layer for each backbone's input range, a
  frozen base returned for later fine-tuning, and a `config.backbone` setting that takes precedence
  over the from-scratch CNN.
- `use_global_pooling_head`: a global-average-pooling head so a from-scratch model can train at
  224 px without the Flatten to Dense out-of-memory.
- Trainer and optimizer changes (`trainer.py`, `optimizer.py`), `ty` type checking and a
  centralised Ruff config, `scripts/commit-msg`. Much of the CUDA, quality-gate and guideline work
  has since landed on `main` another way.

## Approach

Do not merge the branch: it is too stale. Re-apply the model-generation parts on current `main`,
one small PR each, with tests first.

## Steps

- [ ] Decide scope with the owner: backbones only, or also hardware-aware sizing
- [ ] Backbone support: `config.backbone`, `create_backbone`, unknown-backbone error, tests with the
  weights stubbed so unit tests need no download
- [ ] Global-pooling head option
- [ ] Fine-tuning: unfreeze the base after the head trains
- [ ] Decide whether the `ty` and trainer changes are wanted; they are separate from this feature
- [ ] Delete `feat/dynamic-models` once its useful parts are re-applied (owner approves)

## Open questions

- Which backbones, and are ImageNet weights acceptable for the medical-imaging use (licence and
  domain fit)? Downloading weights at runtime also needs the offline story for the GPU image.
- Is "dynamic" also meant to cover choosing the architecture by dataset size and hardware? The
  existing `ArchitectureFactory` already chooses simple, medium or deep from the dataset.
