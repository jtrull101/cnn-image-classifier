# 21. Size training to the free memory

Date: 2026-12-16

## Status

Accepted.

## Context

The architecture was chosen from the class count and image size alone, and the batch size was
whatever the request said. On a small GPU a large image or batch ran out of memory.

## Decision

- Before each model is built, estimate the memory a training step needs and fit it into the free
  GPU memory, or free RAM when training on the CPU (`sizing.py`, `hardware.py`).
- Hardware only shrinks. The dataset still decides the largest model; a bigger card does not get a
  bigger model, because more capacity on the same data mostly overfits.
- Halve the batch first (down to 8), then take a simpler architecture, only if it was `auto`, then
  halve the batch down to 1. A chosen architecture is never replaced.
- Read GPU memory through NVML with `ctypes`, so no dependency is added. If it cannot be read,
  training keeps its settings.
- No ImageNet weights or pretrained backbones (owner's decision).

## Consequences

- A requested batch size can be lowered. The log says what was used, and a trial's recorded
  hyperparameters show the sized values.
- The estimate is calibrated on measurements (see `plans/dynamic-models/plan.md`). New
  architectures or a TensorFlow upgrade should be re-measured.
