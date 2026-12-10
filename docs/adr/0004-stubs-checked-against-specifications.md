# 0004. Every stub is checked against the neighbour's specification

**Context.** A stub is a claim about how a neighbour behaves. If it is wrong, the tests are green
and the product is broken. Project 6 proves a real provider against a contract; here there is no
real provider, so the claim has to be checked another way.

**Decision.** Each neighbour has an OpenAPI 3.1 file in `specs/`. A stub is refused when its
answer is one the specification does not allow: an operation, status or header it does not
declare, a body where it declares none, or a body that does not fit the schema. After each test,
every request checkout sent is checked against the same file. A test that needs a broken answer
on purpose (HTML with a 201) must state why with `breaks_spec`.

**Consequences.** A drift is caught: when the specification changes, the stubs that no longer
fit are refused (planted drifts M01 and M02). The specification is only as good as its source:
for a real neighbour it must come from the provider and be updated with it.
