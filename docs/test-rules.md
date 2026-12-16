# Test rules

What the test rules ask of each test and how the program checks the unit and integration split.

`rules/test-rules.md` holds the rules for whoever writes or fixes a test, and the seventh working rule points every project to it.
It asks three things of each test: it answers to six words (intent, fixture, failure, layer, owner and gate), it can fail, and its author saw it fail once.
T5 covers an untested changed line: test the intent it serves, delete it when no intent needs it, or mark it with a reason, and never write a test only to cover a line.
It also names how often the picker runs a test (T4): three times for each edited test file with no retries, and alone once, where the project's profile names `baseline tests`.

The program checks the split between unit and integration tests.
The profile names `unit_tests`, the command that runs only unit tests, and `unit_time_limit`, the seconds it allows one test, at most 60.
It also names `nightly_label`, the label that sends a test needing a network, a simulator or a real service to the nightly suite.
Either command or label may be `none: <reason>`.
A project with a nightly label must name its nightly suite.
