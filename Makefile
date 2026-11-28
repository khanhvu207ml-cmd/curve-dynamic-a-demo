# Works on Linux/macOS and on Windows (Git Bash or any make), because every step goes
# through Node wrappers that pick the right venv path. Override the interpreter with
# `make test PYTHON=/path/to/python`.
RUNPY = node scripts/py.cjs

.PHONY: setup compile test smoke two-wave pilot report check dashboard evaluate-lock evaluate evaluate-report historical-lock historical historical-report sepolia-check sepolia-rehearsal deploy-sepolia
setup:
	node scripts/setup.cjs
compile:
	node scripts/compile.cjs
test:
	$(RUNPY) scripts/run_unit_tests.py
smoke: compile
	$(RUNPY) scripts/run_evm_smoke.py
two-wave: compile
	$(RUNPY) scripts/run_evm_two_wave.py
pilot:
	$(RUNPY) scripts/run_pilot.py
report:
	$(RUNPY) scripts/summarize_evidence.py
check: test smoke two-wave pilot report
sepolia-check:
	$(RUNPY) scripts/deploy_sepolia.py --check
sepolia-rehearsal: compile
	$(RUNPY) scripts/deploy_sepolia.py --rehearsal
deploy-sepolia: compile
	$(RUNPY) scripts/deploy_sepolia.py --deploy
dashboard:
	$(RUNPY) -m streamlit run app/streamlit_app.py --browser.gatherUsageStats false
evaluate-lock:
	$(RUNPY) scripts/run_evaluation.py --lock
evaluate:
	$(RUNPY) scripts/run_evaluation.py --run
	$(RUNPY) scripts/report_evaluation.py
evaluate-report:
	$(RUNPY) scripts/run_evaluation.py --analyze
	$(RUNPY) scripts/report_evaluation.py
historical-lock:
	$(RUNPY) scripts/run_historical.py --lock
historical:
	$(RUNPY) scripts/run_historical.py --run
	$(RUNPY) scripts/report_historical.py
historical-report:
	$(RUNPY) scripts/run_historical.py --analyze
	$(RUNPY) scripts/report_historical.py
