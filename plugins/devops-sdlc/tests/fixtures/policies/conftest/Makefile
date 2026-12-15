# The make.conftest fixture target: conftest over Pulumi preview JSON with the
# generated hosting scope policy (scripts/hosting_scope.py generate-rego).
POLICY := ../../../../policy
PREVIEWS := ../../pulumi-previews

.PHONY: conftest
conftest: ## Check the Pulumi preview JSON against the hosting scope policy
	conftest test --policy $(POLICY)/hosting-scope.rego --namespace hosting_scope $(PREVIEWS)/allowed/*.json $(PREVIEWS)/converged/converged.json

# Expected to exit non-zero: the disallowed set must be denied.
.PHONY: conftest-disallowed
conftest-disallowed: ## Run the disallowed previews; a non-zero exit is the expected result
	conftest test --policy $(POLICY)/hosting-scope.rego --namespace hosting_scope $(PREVIEWS)/disallowed/*.json

# The drifted preview updates an allowed resource, so conftest passes it; the drift
# fails only the second-run gate: hosting_scope.py check --expect-no-changes.
.PHONY: conftest-drifted
conftest-drifted: ## Run the drifted preview through conftest; it passes, the drift gate is --expect-no-changes
	conftest test --policy $(POLICY)/hosting-scope.rego --namespace hosting_scope $(PREVIEWS)/drifted/*.json
