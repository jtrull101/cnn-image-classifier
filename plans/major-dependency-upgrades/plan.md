# Major dependency upgrades

Goal: apply the held major upgrades one at a time so each can be reverted alone.

- [x] websockets 17.4, with a test of `/ws` on the real server.
- [ ] OpenCV 5.1.
- [ ] pandas 3.1.

Decisions: pandas goes to 3.1.1 because 3.1.2 was less than seven days old.
