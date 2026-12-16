# Dynamic model generation

## Goal

Training fits the hardware it runs on: the from-scratch CNN and the batch size are sized to the
memory that is free on the GPU, or in RAM when training on the CPU.

## Scope (owner, 2026-12-16)

- Yes: size the model to the hardware.
- No: ImageNet weights or pretrained backbones.

## Approach

- `img_classifier_models.sizing`: a pure estimate of the memory a training step needs, from the
  `ArchitectureSpec`, input shape and batch size, and a plan that fits it into 80 % of free memory.
- The dataset choice is a ceiling. Hardware only shrinks: it never picks a bigger model than the
  data warrants.
- Batch size is halved first (down to 8), then a simpler architecture is taken (only when
  `architecture_complexity` is `auto`), then the batch goes down to 1.
- `img_classifier_models.hardware`: free GPU memory from NVML (`libnvidia-ml.so.1` through
  `ctypes`, no new dependency), else free RAM capped by the container's cgroup limit. When nothing
  can be read, training keeps its settings.

## Steps

- [x] Tests first: estimate against Keras parameter counts, plan, probe, orchestrator
- [x] `sizing.py`, `hardware.py`, wired into the orchestrator (single run and trials)
- [x] `make mutation` covers the new modules
- [x] Measure the estimate against real GPU peak memory and record it here
- [x] Check NVML is readable inside the GPU image
- [x] docs, ADR 21, `make check`, CI (#181)
- [x] Delete `feat/dynamic-models` (owner approved; last commit `8220498c`); its backbone work is not wanted

## Measurements (RTX 2060, 2026-12-16)

Peak memory of one `fit` epoch against the estimate, in MiB (4 classes, 3 channels).

| Model | Side | Batch | Estimate | GPU peak | CPU peak |
|---|---|---|---|---|---|
| simple | 128 | 32 | 282 | 881 | 589 |
| medium | 128 | 32 | 454 | 1586 | 932 |
| deep | 128 | 32 | 1005 | 1893 | 1685 |
| simple | 224 | 64 | 1679 | 2636 | 1747 |
| medium | 224 | 64 | 2721 | 3827 | 3393 |
| deep | 224 | 32 | 3041 | 2792 | 3736 |
| deep | 128 | 8 | 265 | 1320 | 693 |

The peak is at most about 1.1 GiB (GPU) and 0.7 GiB (CPU) above the estimate, so 1.25 GiB and
0.75 GiB are reserved before 80 % of the rest is budgeted. The GPU column is TensorFlow's peak; the
CPU column is the growth of the process's peak resident size during `fit`.

## Limits

- The training images are loaded after sizing, so on a CPU the free RAM is overestimated by the
  size of the dataset.
- Only one GPU is used for training, and the card with the least free memory sets the budget.
- The CLI's `train` keeps the architecture the dataset detector chose (only `-a auto` lets it
  shrink); the batch is sized either way.
