# Hackathon 303 — one command per gate. Nothing here decides anything; every target
# runs a script in scripts/ and returns its exit code.
#
#   make check     the regression fixture must pass
#   make dummy     the committee's dummy must FAIL on its known defect (validator sanity)
#   make gates     G0-G7 for a real submission:  make gates SUB=SUB-000123 CL=CL-00441
#   make secrets   G6 only
#   make ledger    cooldown and cap status
#   make inspect-portal  calibrate live imphnen.dev /submit form selectors (interactive)
#   make submit    gated semi-auto submit: make submit SUB=submissions/SUB-000123 CL=CL-00441
#   make clean     remove build outputs, never evidence

SUB ?= submissions/_SAMPLE
CL  ?=
NOW ?= 2026-12-05T15:02:00+07:00
PY  ?= python3

.PHONY: check dummy gates secrets ledger status inspect-portal submit clean help verify

help:
	@sed -n '2,11p' Makefile | sed 's/^# \{0,1\}//'

# Pinned --now: this is a regression fixture, so its found_at must stay inside the
# 24-hour window no matter when the check runs. Use `make gates` for a live date.
# The dossier.pdf is git-ignored, so a fresh clone rebuilds it here.
check:
	@test -f $(SUB)/dossier.pdf || $(PY) scripts/build_dossier.py --submission $(SUB) >/dev/null
	@echo "== G0/G2/G3/G4/G5 on $(SUB) (the fixture must pass) =="
	@$(PY) scripts/validate_submission.py \
	  --claims $(SUB)/claims.json --pdf $(SUB)/dossier.pdf \
	  --catalogue docs/agents/CONTRACTS.md --now $(NOW) ; \
	rc=$$?; echo "exit=$$rc"; exit $$rc

dummy:
	@echo "== the committee's dummy must FAIL on its known page defect =="
	@$(PY) scripts/validate_submission.py \
	  --claims docs/contoh-claims.json --pdf docs/contoh-submission.pdf \
	  --catalogue docs/agents/CONTRACTS.md --now 2026-12-05T15:02:00+07:00 ; \
	rc=$$?; if [ $$rc -eq 1 ]; then \
	  echo "OK: the validator is still strict (a FAIL here is the expected result)"; exit 0; \
	else echo "PROBLEM: the validator passed a PDF with ACT_TICKET->p9 on 8 pages"; exit 1; fi

gates:
	@$(PY) scripts/run_gates.py --submission $(SUB) $(if $(CL),--cluster $(CL),) \
	  $(if $(NOW),--now $(NOW),)

secrets:
	@gitleaks detect --no-git --redact -v && \
	 (git ls-files | grep -E '(^|/)\.env$$' && echo "FAIL: tracked .env" || echo "no tracked .env")

ledger:
	@$(PY) scripts/quota_ledger.py --state state/quota.json status

status: ledger

inspect-portal:
	@$(PY) scripts/auto_submit.py inspect --write-selectors

submit:
	@$(PY) scripts/auto_submit.py submit --submission $(SUB) $(if $(CL),--cluster $(CL),) --wait-cooldown

verify: secrets dummy check
	@echo
	@echo "environment green: secrets clean, validator still strict, fixture passes"

clean:
	@find . -name '__pycache__' -type d -prune -exec rm -rf {} + 2>/dev/null || true
	@rm -f $(SUB)/dossier.pdf $(SUB)/dossier.page-map.json
	@echo "removed build outputs under $(SUB); evidence left untouched"
