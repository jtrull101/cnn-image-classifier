# Mutation testing

Goal: `make mutation` (pinned mutmut) fails on any undetected mutant, locally and in CI.

Approach: run mutmut from `apps/api` so mutant names match imports; mutate the guarded API modules;
`scripts/check_mutation.py` gates on mutmut's exported counts.

- [x] Pin mutmut, configure it, add gate script, `make mutation` and a CI job
- [x] First run; confirm mutants map to tests
- [x] Kill every surviving mutant (595 of 595; none excluded)
- [x] `make check` green locally; CI on the pull request

Open question: whether to make the CI job a required status check (branch protection change).

Not yet mutated: routers, `EpochProgressCallback`, other packages.

## Forked workers on CUDA hosts

- [x] Reproduce API worker aborts with the idempotency module alone and check both Make recipes.
- [x] Use the existing model worker CPU setting for the forked API mutation command.
- [x] Keep the normal suite GPU-enabled and verify both mutation gates.

Thirteen API workers aborted in TensorFlow's CUDA context activation after
fork. With CPU workers, 214 idempotency mutants were killed and 13 timed out.
The full API result was 1,819 killed and 21 timeouts. Models had 281 killed
and 14 timeouts. The existing gate counts timeouts as detected. The run
reported no skips, survivors, untested mutants or suspicious exits.
Timeouts alone do not prove an assertion distinguishes a mutation.
