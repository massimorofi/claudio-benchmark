Here are **10 prominent open-source AI agent and evaluation benchmarks** whose harnesses and evaluation suites are free to use and can run locally on your machine.

> **Local Cost Note:** The benchmark harnesses themselves are free and open-source. Running them at **zero cost** locally requires pairing them with local inference runtimes (such as **Ollama**, **vLLM**, **llama.cpp**, or **Hugging Face `transformers**`) rather than paid commercial model APIs. Some tasks also depend on external search APIs or Docker containers, and heavy environments (OSWorld, WebArena, TheAgentCompany) need strong CPU/RAM/disk resources.

---

### 1. SWE-bench

Evaluates coding agents on resolving real-world GitHub issues inside containerized repository environments and running test suites to verify patches.

* **URL:** `[https://github.com/SWE-bench/SWE-bench](https://github.com/SWE-bench/SWE-bench)`
* **Implementation Steps:**
1. Ensure **Docker** is installed and running locally.
2. Clone and install the package:
```bash
git clone https://github.com/SWE-bench/SWE-bench.git
cd SWE-bench
pip install -e ".[inference]"

```


3. Generate predictions using a local model (e.g., `SWE-Llama`) or an agent harness, then run the evaluation harness:
```bash
python -m swebench.inference.run_llama \
  --dataset_path princeton-nlp/SWE-bench_oracle \
  --model_name_or_path princeton-nlp/SWE-Llama-13b \
  --output_dir ./outputs \
  --temperature 0.0

python -m swebench.harness.run_evaluation \
  --max_workers 1 \
  --instance_ids sympy__sympy-20590 \
  --predictions_path ./outputs/preds.jsonl \
  --run_id local-test

```


*(Or use the `swebench eval` CLI documented in the repo's quickstart guide.)*



---

### 2. Inspect AI (`inspect_ai`) & Inspect Evals

An open-source evaluation and agent framework (developed with contributions from the UK AI Security Institute) supporting tool-using agents, sandboxes, and dozens of prebuilt benchmarks.

* **URL:** `[https://inspect.aisi.org.uk/](https://inspect.aisi.org.uk/)` and `[https://github.com/UKGovernmentBEIS/inspect_evals](https://github.com/UKGovernmentBEIS/inspect_evals)`
* **Implementation Steps:**
1. Install Inspect AI (and `inspect-evals` if using prebuilt benchmark tasks):
```bash
pip install inspect-ai inspect-evals

```


2. Install your local model backend (such as Hugging Face `transformers` / `torch` or an OpenAI-compatible local server like vLLM/Ollama).
3. Run an evaluation against a local Hugging Face model or local endpoint, then inspect logs in the browser/terminal:
```bash
pip install torch transformers
inspect eval simpleqa.py --model hf/meta-llama/Llama-2-7b-chat-hf
inspect view

```





---

### 3. Berkeley Function Calling Leaderboard (BFCL)

Tests executable function calling and tool-use accuracy across single-turn, multi-turn, parallel, and multi-language scenarios.

* **URL:** `[https://github.com/ShishirPatil/gorilla](https://github.com/ShishirPatil/gorilla)` (`berkeley-function-call-leaderboard` subdirectory)
* **Implementation Steps:**
1. Clone the repository and enter the BFCL directory:
```bash
git clone https://github.com/ShishirPatil/gorilla.git
cd gorilla/berkeley-function-call-leaderboard

```


2. Create a virtual environment and install dependencies:
```bash
python -m venv venv
source venv/bin/activate
pip install -e .

```


3. Serve a local model (for example via `vLLM`), register its endpoint/handler in `model_config.py`, and execute the BFCL evaluation scripts following the repository's instructions.



---

### 4. AgentBench

Evaluates multi-turn autonomous agents across interactive environments including OS interaction, databases, knowledge graphs, AlfWorld, and WebShop.

* **URL:** `[https://github.com/THUDM/AgentBench](https://github.com/THUDM/AgentBench)`
* **Implementation Steps:**
1. Install **Docker** (and ensure sufficient RAM/disk—WebShop alone requires roughly 16 GB of RAM).
2. Clone the repository and set up the Python environment:
```bash
git clone https://github.com/THUDM/AgentBench.git
cd AgentBench
conda create -n agent-bench python=3.9
conda activate agent-bench
pip install -r requirements.txt

```


3. Start the containerized task stack or task workers and assigner:
```bash
docker compose -f extra/docker-compose.yml up

```


*(Alternatively, for the standard task server flow, build the required Docker images, configure your agent in `configs/agents/`, start `python -m src.start_task -a`, and run `python -m src.assigner`.)*



---

### 5. τ-bench / τ²-bench (`tau2-bench`)

Simulates dynamic multi-turn user-agent interactions with domain APIs and policies (such as airline, retail, and telecom).

* **URL:** `[https://github.com/sierra-research/tau2-bench](https://github.com/sierra-research/tau2-bench)`
* **Implementation Steps:**
1. Install `uv` and clone the repository:
```bash
git clone https://github.com/sierra-research/tau2-bench
cd tau2-bench
uv sync

```


2. Verify the data files:
```bash
uv run tau2 check-data

```


3. Configure `.env` (`cp .env.example .env`) pointing LiteLLM to your local or OpenAI-compatible model endpoint, and run an evaluation:
```bash
tau2 run --domain airline --agent-llm <your-model> --user-llm <your-model> --num-trials 1 --num-tasks 5
tau2 view

```





---

### 6. OSWorld

Benchmarks computer-use agents on real operating system tasks inside full virtual machines or sandboxes across desktop and productivity apps.

* **URL:** `[https://github.com/xlang-ai/osworld](https://github.com/xlang-ai/osworld)`
* **Implementation Steps:**
1. Clone the repository and install dependencies in a Conda environment:
```bash
git clone https://github.com/xlang-ai/OSWorld.git
cd OSWorld
conda create -n osworld python=3.10
conda activate osworld
pip install -r requirements.txt

```


2. Install and configure a local virtualization backend (such as **VMware Workstation Pro** / **VMware Fusion** on Apple Silicon, or **VirtualBox** / **KVM** on supported Linux hosts) and verify `vmrun` / VM setup per `SETUP_GUIDELINE.md`.
3. Point `OPENAI_BASE_URL` to a local OpenAI-compatible vision/agent endpoint and launch the evaluation script from the repository.



---

### 7. WebArena

Provides a self-hostable web environment for testing browser and web-navigation agents across realistic web applications.

* **URL:** `[https://github.com/web-arena-x/webarena](https://github.com/web-arena-x/webarena)`
* **Implementation Steps:**
1. Clone the repository, create a Python environment, and install Playwright:
```bash
git clone https://github.com/web-arena-x/webarena.git
cd webarena
conda create -n webarena python=3.10
conda activate webarena
pip install -r requirements.txt
playwright install
pip install -e .

```


2. Self-host the WebArena website environments locally using the repository's environment/Docker instructions and configure the local URLs for each site.
3. Generate task configuration files and run your agent against the local environment.



---

### 8. Terminal-Bench

Evaluates agents inside sandboxed terminal environments on command-line tasks verified by automated test scripts.

* **URL:** `[https://github.com/harbor-framework/terminal-bench](https://github.com/harbor-framework/terminal-bench)`
* **Implementation Steps:**
1. Install **Docker** and `uv` locally.
2. Install the Terminal-Bench CLI / Harbor tooling:
```bash
uv tool install terminal-bench

```


3. Run `tb run --help` (or configure Harbor with your local/custom agent and model) to execute tasks inside local Docker sandboxes.



---

### 9. ALFWorld

Aligns text-based interactive environments (`TextWorld`) with embodied household tasks (`ALFRED`) where agents plan and execute action sequences.

* **URL:** `[https://github.com/alfworld/alfworld](https://github.com/alfworld/alfworld)`
* **Implementation Steps:**
1. Create a Conda environment and clone/install ALFWorld:
```bash
conda create -n alfworld python=3.9
conda activate alfworld
git clone https://github.com/alfworld/alfworld.git alfworld
cd alfworld
pip install -e ".[full]"

```


2. Download the required PDDL, game files, and assets:
```bash
alfworld-download

```


3. Load your environment config (`AlfredTWEnv` for text interaction or `AlfredThorEnv` for visual/embodied mode) and connect your local agent loop to step through tasks.



---

### 10. LiveCodeBench & TheAgentCompany

Two complementary local evaluation suites: **LiveCodeBench** tests coding, self-repair, code execution, and test output prediction on contest problems, while **TheAgentCompany** runs containerized workplace/digital-worker tasks across self-hosted apps (such as GitLab, RocketChat, and OwnCloud).

* **URLs:** `[https://github.com/LiveCodeBench/LiveCodeBench](https://github.com/LiveCodeBench/LiveCodeBench)` and `[https://github.com/TheAgentCompany/TheAgentCompany](https://github.com/TheAgentCompany/TheAgentCompany)`
* **Implementation Steps:**
* **LiveCodeBench:**
```bash
git clone https://github.com/LiveCodeBench/LiveCodeBench.git
cd LiveCodeBench
uv venv --python 3.11
source .venv/bin/activate
uv pip install -e .

```


Run generations against your local model server and grade extracted code blocks using the repository's test runner.
* **TheAgentCompany:**
Ensure **Docker** and `docker compose` are installed with at least **30 GB** of free disk space, clone `[https://github.com/TheAgentCompany/TheAgentCompany](https://github.com/TheAgentCompany/TheAgentCompany)`, start the self-hosted services per `docs/SETUP.md`, initialize a task container, and run your agent against `/instruction/task.md` before grading with `/utils/eval.py`.