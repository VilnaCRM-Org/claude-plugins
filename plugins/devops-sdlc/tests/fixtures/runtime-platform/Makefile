SHELL := /bin/sh
.PHONY: addon-proof

# One step of the add-on proof and of the R5-cluster proof; see proof.sh. R6 and R7 have no
# target here: the fixture platform selects no data-tier or pipeline component, so both rows
# read "not run (not applicable)" (profile keys datatier_proof and pipeline_proof are null).
addon-proof: ## Run one step of the runtime proofs
	@sh proof.sh
