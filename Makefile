PYTHON ?= python3

.PHONY: test regress accept migrate-preview clean blueprint

# Development: missing caches skip tests and checks, and are reported.
test:
	$(PYTHON) tools/run_tests.py

regress:
	$(PYTHON) tools/regress.py

# Acceptance (before merging): nothing may be skipped.
accept:
	$(PYTHON) tools/run_tests.py --strict
	$(PYTHON) tools/regress.py --strict

migrate-preview:
	$(PYTHON) tools/migrate_data.py

clean:
	find . -name __pycache__ -type d -prune -not -path './data/*' -exec rm -rf {} +

# Blueprint chain: 11 boss timelines -> defensive strategy -> tech radar -> playbook cards (all under results/).
R := data/wcl/research-v1
KR_BOSSES := 2142 2140 2143
RLP_BOSSES := 2609 2606 2623
TOS_BOSSES := 2124 2125 2126 2127
ALL_BOSSES := 2139 $(KR_BOSSES) $(RLP_BOSSES) $(TOS_BOSSES)

blueprint:
	rm -rf $(foreach b,$(ALL_BOSSES),results/boss-$(b)) results/defensives results/tech-radar results/playbook
	$(PYTHON) -m battle_analysis.boss_timeline --encounter 2139 --cache data/wcl --cache $(R)/kings-rest-extra-2139 --include-supplementary --output results/boss-2139
	$(foreach b,$(KR_BOSSES),$(PYTHON) -m battle_analysis.boss_timeline --encounter $(b) --include-supplementary --output results/boss-$(b) &&) true
	$(foreach b,$(RLP_BOSSES),$(PYTHON) -m battle_analysis.boss_timeline --encounter $(b) --cache $(R)/ruby-life-pools --output results/boss-$(b) &&) true
	$(foreach b,$(TOS_BOSSES),$(PYTHON) -m battle_analysis.boss_timeline --encounter $(b) --cache $(R)/temple-of-sethraliss --output results/boss-$(b) &&) true
	$(PYTHON) -m battle_analysis.defensive_strategy --boss-dir $(foreach b,$(ALL_BOSSES),results/boss-$(b)) --output results/defensives
	$(PYTHON) prototype/tech_radar.py
	$(PYTHON) prototype/build_playbook_cards.py
