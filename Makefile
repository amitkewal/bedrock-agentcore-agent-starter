PY ?= .venv/bin/python

setup:            ## create .venv and install everything
	python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
test:             ## no AWS needed
	$(PY) -m pytest -q
mcp:              ## terminal 1: sample tool server on :8000
	LOCAL_DEV=1 $(PY) mcp_server/server.py
agent:            ## terminal 2: agent on :8080 (needs AWS credentials and MODEL_ID)
	LOCAL_DEV=1 $(PY) agent/app.py
eval:             ## golden questions against AGENT_URL
	$(PY) evals/run.py
lock-tools:       ## after a reviewed tool change, with `make mcp` running
	$(PY) agent/tool_lock.py
gate:             ## is this agent allowed to be released?
	$(PY) ops/check_agent.py
.PHONY: setup test mcp agent eval lock-tools gate
