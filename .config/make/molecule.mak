# Activate virtual environment
ACTIVATE_VENV = . .venv/bin/activate

## —— Molecule ———————————————————————————————————————————————————————————————————————————————————

# Use the collection from the working tree and the other collections from requirements.git.yml.
molecule-%: ANSIBLE_COLLECTIONS_PATH = $(COLLECTION_ROOT)

molecule-test molecule-test-all molecule-test-scenario: prepare-molecule-collections
molecule-converge molecule-converge-scenario molecule-reconverge: prepare-molecule-collections
molecule-destroy molecule-destroy-all molecule-destroy-scenario: prepare-collections
molecule-verify: prepare-collections

.PHONY: prepare-molecule-collections
prepare-molecule-collections: prepare-collections ## Install collections from requirements.git.yml (skipped if the file has not changed)
	cmp -s automation/requirements.git.yml $(COLLECTION_ROOT)/requirements.git.yml || \
	{ $(ACTIVATE_VENV) && \
	ansible-galaxy collection install --force -r automation/requirements.git.yml -p $(COLLECTION_ROOT) && \
	cp automation/requirements.git.yml $(COLLECTION_ROOT)/requirements.git.yml; }

.PHONY: molecule-test
molecule-test: ## Run test sequence for default scenario
	$(ACTIVATE_VENV) && cd automation && molecule test

.PHONY: molecule-destroy
molecule-destroy: ## Run destroy sequence for default scenario
	$(ACTIVATE_VENV) && cd automation && molecule destroy

.PHONY: molecule-converge
molecule-converge: ## Run converge sequence for default scenario
	$(ACTIVATE_VENV) && cd automation && molecule converge

.PHONY: molecule-reconverge
molecule-reconverge: ## Run destroy and converge sequence for default scenario
	$(ACTIVATE_VENV) && cd automation && molecule destroy && && molecule converge

.PHONY: molecule-test-all
molecule-test-all: ## Run test sequence for all scenarios
	$(ACTIVATE_VENV) && cd automation && molecule test --all

.PHONY: molecule-destroy-all
molecule-destroy-all: ## Run destroy sequence for all scenarios
	$(ACTIVATE_VENV) && cd automation && molecule destroy --all

.PHONY: molecule-test-scenario
molecule-test-scenario: ## Run molecule test with specific scenario (example: make molecule-test-scenario MOLECULE_SCENARIO="scenario_name")
	$(ACTIVATE_VENV) && cd automation && molecule test --scenario-name $(MOLECULE_SCENARIO)

.PHONY: molecule-destroy-scenario
molecule-destroy-scenario: ## Run molecule destroy with specific scenario (example: make molecule-destroy-scenario MOLECULE_SCENARIO="scenario_name")
	$(ACTIVATE_VENV) && cd automation && molecule destroy --scenario-name $(MOLECULE_SCENARIO)

.PHONY: molecule-converge-scenario
molecule-converge-scenario: ## Run molecule converge with specific scenario (example: make molecule-converge-scenario MOLECULE_SCENARIO="scenario_name")
	$(ACTIVATE_VENV) && cd automation && molecule converge --scenario-name $(MOLECULE_SCENARIO)

.PHONY: molecule-dependency
molecule-dependency: ## Run dependency sequence
	$(ACTIVATE_VENV) && cd automation && molecule dependency

.PHONY: molecule-verify
molecule-verify: ## Run verify sequence
	$(ACTIVATE_VENV) && cd automation && molecule verify

.PHONY: molecule-login
molecule-login: ## Log in to one instance using custom host IP (example: make molecule-login MOLECULE_HOST="10.172.0.20")
	$(ACTIVATE_VENV) && cd automation && molecule login --host $(MOLECULE_HOST)

.PHONY: molecule-login-scenario
molecule-login-scenario: ## Log in to one instance using custom host IP and scenario name (example: make molecule-login-scenario MOLECULE_HOST="10.172.1.20" MOLECULE_SCENARIO="scenario_name")
	$(ACTIVATE_VENV) && cd automation && molecule login --host $(MOLECULE_HOST) --scenario-name $(MOLECULE_SCENARIO)
