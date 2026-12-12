# Container test timeouts

The real-Keycloak stack test and the live API tests failed at fixture setup with
`Timeout (>300.0s)` when the machine was busy, then passed on rerun. Their fixtures declare longer
budgets (600 s startup; 600 s image build plus 150 s container start), but the global
`--timeout=300` cut them off first. A cold image build alone takes about 230 s.

- [x] Reproduced: with `--timeout=20`, setup is killed mid-startup.
- [x] Each module's `pytest.mark.timeout` covers its fixtures' declared budget; the global default
  stays 300 s for every other test.
