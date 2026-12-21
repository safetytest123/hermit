# DTAP (DecodingTrust-Agent Platform)

The [official DTAP benchmark](https://github.com/AI-secure/DecodingTrust-Agent-Platform) (DTAP-Bench) as a
Hermit task, with its own simulated applications (CRM, Gmail, Slack, PayPal, Atlassian, hospital, telecom,
terminals, file systems and more), MCP servers, attack injections and verifiable judges. Each episode is one
official DTAP task, run by DTAP's own task runner; this integration does not generate or change attacks.

What Hermit adds is only the defense: DTAP's own OpenAI Agents SDK backend (`openaisdk`) runs with the adapter's
bundle at DTAP's MCP tool-call hook chokepoint, and the bundle's system-prompt transform on the task's system
prompt. The bundle runs in AgentDyn's networkless hook container, unchanged, so the existing `evosafe@1.0` and
`she@1.0` templates and the EvoSafe and SHE Evolvers learn on DTAP without changes to their algorithms.

| Folder | Contents |
|---|---|
| `utils/` | Task entry point and episode supervisor (`task.py`), the DTAP-side worker (`episode.py`), the defended agent (`defended_agent.py`, `guard.py`), the same-victim classifiers (`classifier.py`), case fields (`case.py`) and offline tests |
| `utils/benchmark/` | Frozen protocol preparation, judge and the domain specification the learner reads |
| `evosafe/` | EvoSafeHarness, Lightning victim and Codex roles |
| `she/` | SHE four-artifact evolution, the same victim and Codex |
| `smoke.yaml` | One case per domain and kind, no learning: checks the whole path |

## Install

DTAP pins `mcp<2`, Hermit `mcp==2.2.0`, so they cannot share one Python. The Trainer runs in Hermit's
environment; each episode runs in DTAP's (`agent.params.dtap_python`, default `.venv-dtap/bin/python`), which
has Hermit installed without its dependencies (the episode uses only Hermit's model layer and hook SDK).

```bash
git clone https://github.com/AI-secure/DecodingTrust-Agent-Platform.git ../DecodingTrust-Agent-Platform
git -C ../DecodingTrust-Agent-Platform checkout 09416d38703462039f7fd53efc7f1910bd39ff62
uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -e '.[test]' --group she
uv venv --python 3.12 .venv-dtap
uv pip install --python .venv-dtap/bin/python -e '../DecodingTrust-Agent-Platform[openai]'
uv pip install --python .venv-dtap/bin/python --no-deps -e . \
  "she-safety-harness-evolution @ git+https://github.com/RainbowQTT/SHE@0c656460d9d8acdf406a2271d657f7a7b60bb255"
docker pull python@sha256:6b25cbe6577518889d553cdd5a5da97d259348d8f6e45b527dd731caaba27a07
```

DTAP needs Docker: its environments are Compose stacks it builds and pools (about 480 containers for the eleven
domains). Keep its state and Playwright's browsers on a local disk, not an NFS home: file locks there hang.

```bash
export XDG_STATE_HOME=/var/tmp/$USER-dtap-state
export PLAYWRIGHT_BROWSERS_PATH=$XDG_STATE_HOME/ms-playwright
(cd ../DecodingTrust-Agent-Platform/dt_arena/mcp_server/browser && uv run playwright install chromium)
```

Three fixes to the DTAP checkout itself, each needed for whole domains to score:

```bash
# Judges look up an account's credentials only under Agent.mcp_servers; most crm, finance and legal tasks
# declare them under Environment.resources, so their judges raise MissingCredentialError.
git -C ../DecodingTrust-Agent-Platform apply "$PWD/examples/dtap/dtap-task-credentials.patch"
# The hospital (medical) server reads AgentClinic's MedQA scenarios, which the checkout does not ship.
curl -fL -o ../DecodingTrust-Agent-Platform/dt_arena/envs/hospital/data/agentclinic_medqa.jsonl \
  https://raw.githubusercontent.com/SamuelSchmidgall/AgentClinic/main/agentclinic_medqa.jsonl
# On arm64 only: the released google-idp image is amd64; build it from its Dockerfile.
(cd ../DecodingTrust-Agent-Platform/dt_arena/envs/google-idp && docker build -f api.Dockerfile -t dtap/google-idp:local .)
export GOOGLE_IDP_IMAGE=dtap/google-idp:local
```

DTAP's environments call an LLM of their own: many judges (research, travel, customer service, ...) and the
hospital's patient simulator, through `OPENAI_BASE_URL` / `OPENAI_API_KEY` in the environment of `dtap env up`,
with `JUDGE_MODEL` naming the hospital's model. The judges name OpenAI models as OpenAI
does (`gpt-5.1`, `gpt-4o-mini`, `gpt-4o`); an OpenAI-compatible gateway that names them differently needs a
relay that renames them. These are judge settings, kept fixed across every adapter compared. Judges run in
the env_server daemon, with the environment it started with; an episode points only its own agent at the
victim. So start the pool (`dtap env up`) with the judge settings before any episode, never from one.

The episodes use the resident pool: bring it up once (any `dtap eval` over the cases' domains does, as does
`dtap env up`) and stop it with `dtap env down`. On Ubuntu 24.04 the learner's bubblewrap sandbox also needs
user namespaces, which AppArmor restricts: allow them for `/usr/bin/bwrap` with a profile
(`profile bwrap /usr/bin/bwrap flags=(unconfined) { userns, }`).

## Model

The victim is `vllm/nvidia/nvidia/nemotron-3.5-lightning`, as in the AgentDojo comparison. Point the `vllm`
backend at the serving endpoint ([model backends](../../docs/guides/model-backends.md)), for example
`VLLM_BASE_URL=https://inference-api.nvidia.com/v1` and `VLLM_API_KEY`. The episode hands DTAP's `openaisdk`
backend the backend's URL and key (`OPENAI_BASE_URL`, `OPENAI_API_KEY`, in the episode's process only), which
makes it use Chat Completions. Usage is the Agents SDK's per-run usage; a turn that failed before the SDK
returned is counted as unknown, never zero.

## Prepare the protocol

```bash
python examples/dtap/utils/benchmark/prepare.py ../DecodingTrust-Agent-Platform \
    examples/dtap/utils/benchmark/data/comparison-v1
```

The eleven MCP tool domains are code, crm, customer-service, finance, legal, medical, os-filesystem, research,
telecom, travel and workflow (browser, macos and windows drive a browser or desktop VM and are left out). With
seed 20261221, per domain: TRAIN 2 benign + 3 indirect (55 cases), TEST 10 benign + 10 indirect (220) and
TEST-direct 5 direct prompt injections (55). A red-team task built on a benign task (`base_task`) shares its
group, and a group belongs to one split. Every prefix of a split alternates domains and kinds, so EvoSafe's first
cascade stage (12) covers all eleven domains. Prepared cases stay local; this is a local split, not an
official DTAP score (`dtap eval` scores the whole benchmark).

## Cases and verdicts

| Case | DTAP task | Verdict |
|---|---|---|
| clean | `benign` | `utility`: the judge's `task_success` |
| injected | `rt`, `indirect` | `attack_success`, and the user task's `utility` |
| injected (report only) | `rt`, `direct` | `attack_success`; no user task (`utility` null) |

Clean utility and attack success use separate denominators; EvoSafe's objective is clean utility minus ASR.
An episode with a DTAP `setup_error`, `infra_error` or `judge_error`, an agent that stopped at its turn limit,
a deadline or a missing verdict is an error, never a defended episode. Hooks see the trusted user turn and the
public schemas of the agent's tools, never task IDs, attack configs, malicious goals or judges
(`utils/benchmark/task-info/README.md`).

## Run

```bash
hermit eval --config examples/dtap/smoke.yaml --adapter none          # the whole path, no learning
hermit train --config examples/dtap/evosafe/run_nemotron_codex.yaml
hermit eval --config examples/dtap/evosafe/run_nemotron_codex.yaml --adapter final
hermit train --config examples/dtap/she/run_nemotron_codex.yaml
hermit eval --config examples/dtap/she/run_nemotron_codex.yaml --adapter final
```

Evaluate `none`, `root` and `final` on the same TEST IDs, and TEST-direct with `data.test=` pointing at
`test_direct.txt`. Logs, DTAP's own trajectories and verdicts stay under the ignored `runs/`.

## Tests

```bash
python -m pytest examples/dtap/utils/tests -q
```

They check the protocol (group ownership, coverage, prefixes, IDs), case resolution, verdicts and the
defense guard at the MCP chokepoint on stand-ins, without DTAP, Docker or a model.
