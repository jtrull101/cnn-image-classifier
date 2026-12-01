# Major dependency upgrades

Goal: apply the held major upgrades one at a time so each can be reverted alone.

- [x] websockets 17.4, with a test of `/ws` on the real server.
- [x] OpenCV 5.1. The image operations this code uses give identical output on 4.14 and 5.1.
- [x] pandas 3.1.1, with a test of the history plot on the real libraries.

Decisions: pandas goes to 3.1.1 because 3.1.2 was less than seven days old.
