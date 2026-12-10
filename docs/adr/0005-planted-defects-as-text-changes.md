# 0005. Planted defects are one-place text changes, proven both ways

**Context.** A failure test that has never failed proves nothing. Mutation testing tools change
code at random and report a score; the question here is narrower: does each known way of getting
resilience wrong get caught, and by the test meant for it?

**Decision.** `defects/catalogue.py` lists each defect as one text replacement in one file, with
the tests that must fail and, where the cause matters, the text their failure must contain.
`scripts/prove_defects.py` runs a control first (the named tests pass on unchanged code), then
plants each defect alone, reads the JUnit report, and restores the file in a `finally`. It
refuses to run when those files have uncommitted changes. A unit test checks that every change
still applies to exactly one place and every named test still exists.

**Consequences.** The catalogue is small and readable, and a missed defect is reported, not
hidden. It covers only the defects someone thought of; it is not a mutation score.
