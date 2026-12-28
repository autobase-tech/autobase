## —— Linter —————————————————————————————————————————————————————————————————————————————————————

# Activate virtual environment
ACTIVATE_VENV = source .venv/bin/activate

# Configuration files
YAMLLINT_CONFIG = .config/.yamllint
FLAKE8_CONFIG = .config/.flake8

# Collection metadata
COLLECTION_NAMESPACE := vitabaks
COLLECTION_NAME := autobase
COLLECTION_SRC := $(CURDIR)/automation
COLLECTION_ROOT := $(CURDIR)/.ansible-lint-env
COLLECTION_PATH := $(COLLECTION_ROOT)/ansible_collections/$(COLLECTION_NAMESPACE)/$(COLLECTION_NAME)

.PHONY: prepare-collections
prepare-collections: ## Prepare collection for ansible-lint
	mkdir -p $(dir $(COLLECTION_PATH))
	ln -sfn $(COLLECTION_SRC) $(COLLECTION_PATH)

# Collections from automation/galaxy.yml that the "ansible" package does not include, or includes in an older version.
# Installed from GitHub so that ansible-lint does not depend on Ansible Galaxy.
LINT_COLLECTIONS := \
	git+https://github.com/ansible-collections/azure.git,v4.3.0 \
	git+https://github.com/ansible-collections/community.digitalocean.git,1.27.0

.PHONY: prepare-lint-collections
prepare-lint-collections: prepare-collections ## Install collections missing from the "ansible" package
	$(ACTIVATE_VENV) && \
	ansible-galaxy collection install --no-deps -p $(COLLECTION_ROOT) $(LINT_COLLECTIONS)

.PHONY: linter-ansible-lint
linter-ansible-lint: prepare-lint-collections ## Lint Ansible files using ansible-lint
	echo "ansible-lint #########################################################"
	$(ACTIVATE_VENV) && \
	ANSIBLE_COLLECTIONS_PATH=$(COLLECTION_ROOT) \
	ansible-lint --offline --force-color --parseable ./automation

.PHONY: linter-yamllint
linter-yamllint: ## Lint YAML files using yamllint
	echo "yamllint #############################################################"
	$(ACTIVATE_VENV) && \
	yamllint --strict -c $(YAMLLINT_CONFIG) $(COLLECTION_SRC)

.PHONY: linter-flake8
linter-flake8: ## Lint Python files using flake8
	echo "flake8 ###############################################################"
	$(ACTIVATE_VENV) && \
	flake8 --config $(FLAKE8_CONFIG)

.PHONY: lint
lint: ## Run all linters
	$(MAKE) linter-yamllint
	$(MAKE) linter-ansible-lint
	$(MAKE) linter-flake8
