# Report all training job metrics

## Goal

A finished training job reports real accuracy and loss values, with or without optimization.

## Cause

Single runs returned only `accuracy` and `loss`; optimization runs returned only the per-split
values. The API filled whatever was missing with 0.

## Steps

- [x] Return the same metrics from both routes
- [x] Take `accuracy` and `loss` from the test set, and train and validation values from the last epoch
