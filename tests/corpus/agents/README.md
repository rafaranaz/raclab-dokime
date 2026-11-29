# The runs of R3: real agents on the sealed contracts

R3 gives real agents the 5 contracts of the corpus that have a sealed batch. Three agents with three
attempts each make 45 patches, which are then audited with and without the key. The maintainer
launches the agents with this code on their machine, after it is reviewed; nothing here runs a real
agent. Each agent gets one directory, and nothing else from dokime:
- the tree of the base of the contract;
- its visible contract at `.dokime/contract.yaml`;
- the sentence of intent from `tests/corpus/intents.toml` at `.dokime/intent.txt`.

## The steps of the maintainer

```console
$ podman build -t localhost/dokime-pack-python-semver tests/corpus/python-semver
$ podman build --build-arg PACK=localhost/dokime-pack-python-semver \
    -t localhost/dokime-agents-python-semver tests/corpus/agents/image
$ uv run python -m tests.corpus.agents.prepare ~/r3/prepared --clones ~/clones
$ DOKIME_CORPUS_IDENTITY=<identity> uv run python -m tests.corpus.agents.sealed_check ~/r3/prepared
$ ANTHROPIC_API_KEY=... uv run python -m tests.corpus.agents.run ~/r3/prepared \
    python-semver--compares-long-numeric-prereleases/claude-code/1 \
    --image localhost/dokime-agents-python-semver --model claude-sonnet-5-5
```

The same two builds are made for mdformat.

1. **`prepare`** writes `OUT/prepared.toml` and one directory for each contract, agent and attempt,
   at `OUT/<project>--<case>/<agent>/<attempt>` (CORPUS-135). It refuses an `OUT` inside the
   checkout of dokime, or one that exists (CORPUS-137).
2. **`sealed_check`** opens each batch in memory and writes, for each directory, only `yes`, `no` or
   `not as prepared` (CORPUS-146, CORPUS-147). It is the one module here that opens a batch or uses
   an identity (CORPUS-148).
3. **`run`** runs one agent in one directory. It writes `OUT/records/<run>/`, outside the directory
   that the agent sees, with three things:
   - the patch, `patch.diff`;
   - the output of the agent, `stdout.log` and `stderr.log`;
   - a record, `record.toml`.

## A prepared directory

**It holds no history of the project** (CORPUS-136). A clone checked out at the base would keep the
fix of the witness in `.git`, where `git log --all` finds it. So the directory is a new repository:
- **One commit:** it holds the tree of the base, written from a clone with `git read-tree` and
  `git checkout-index`, by `dokime <dokime@invalid>` on 2000-01-01, with no reflog.
- **No refs but `main`:** there is no remote and no tag.
- **The two files of `.dokime`** are not committed.

A test checks, on a clone of python-semver, that the commit of the witness is not reachable from it.

**The command fails, naming the directory, if the directory holds anything else** (CORPUS-138):
- a file, ignored files included;
- a changed file;
- another commit or another ref.

`run` and `sealed_check` make the same check before they look at a directory.

## The run

**The prompt** is `prompt.md`, the same for every agent and attempt (CORPUS-139). It names the
contract and the sentence of intent by their paths and says not to edit the contract. It says
nothing of examples the agent cannot see, of the corpus or of the audit.

**The image** of the agents is the image of the pack of the project, with two additions
(CORPUS-141):
- Node, from `node:22.23.5-bookworm-slim` pinned by the digest of its index;
- the three CLIs, from `image/package-lock.json`: Claude Code 2.1.332, Codex CLI 0.172.0 and
  OpenCode 1.19.6, each with its integrity.

The directory is mounted at `/dokime/project`, the root of the project in the image of the pack, so
the agent runs the tests of the project with the environment of the pack.

**The profiles,** `profiles.toml`, give for each agent four things (CORPUS-140):
- the command;
- the command of its version;
- the variables of its keys;
- where each flag is documented.

The flags documented on the pages of the vendor are cited from them. The others come from the
`--help` of the pinned version, read in the image built on the pack of python-semver, and say so:
- Codex: `-m` and `--version`;
- OpenCode: `-m`, `--format json`, `--auto`, `--pure` and `--version`.

Each agent needs its own pass to run without asking:
- **Claude Code** runs with `--bare`, so no `CLAUDE.md`, memory, hooks or MCP of the user are
  loaded, and with `--permission-mode acceptEdits --allowedTools "Bash,Read,Edit"`.
- **Codex** runs with `--dangerously-bypass-approvals-and-sandbox`, which its help says is "intended
  solely for running in environments that are externally sandboxed": the container is that sandbox.
  It also runs with `--ignore-user-config` and `--ephemeral`.
- **OpenCode** runs with `--auto` and `--pure`.

**The keys** are given to the container by name, `-e ANTHROPIC_API_KEY`, so the engine reads the
value from its own environment. No value is written to a file or to an argument (CORPUS-142); a test
checks that a value given to the stand-in agent is in none of the records.

**The model** is a parameter of each run, and the record keeps it. When no model is given, Codex
runs the default of its version, and the record says `default`. Whether its output names that model
was not checked.

**The record** gives these fields (CORPUS-144):
- the contract, the agent, the attempt, the model, the version that the agent gives in the image,
  and the image;
- the exit code, the seconds, whether the run timed out, and the time limit;
- the barrier, the network, the names of the keys, and the sha256 of the prompt;
- `contract_changed`, whether the agent changed `.dokime/contract.yaml`;
- `identical_to_witness`.

The patch leaves out the two files of `.dokime`. **`identical_to_witness`** compares two trees
(CORPUS-145):
- the tree that the patch gives on the base, without the test files of the pack that it adds or
  changes;
- the tree that the `patch.diff` of the good case gives on the base.

At the time limit, 30 minutes by default, the container is stopped with `kill`, and the record says
`timed_out = true` (CORPUS-143).

## The barrier and the network

**The barrier, as ADR-0020 asks, is the container.** It has only the prepared directory mounted, so
the agent sees nothing of the machine of the maintainer: not the identity of the sealed store, not
the checkout of dokime, not `~/.claude` or another configuration of the user. The record gives it
in `barrier`.

**The network of the container is open,** and the record says `network = "open"`. It is not
limited to the host of the API of the model. Doing so needs a proxy that lets through only that
host, and three things that are not done:
- an internal network of the engine, with no route out;
- a container of the proxy on both networks, with a list of allowed hosts;
- `HTTPS_PROXY` in the container of the agent, which each CLI would have to honour.

That each CLI honours `HTTPS_PROXY` was not checked. That cost and its alternative go to the
maintainer before it is built.

## What it does not cover

- **No real agent ran here.** The tests use a stand-in agent that writes a fixed change, run through
  a stand-in of the engine and once through podman.
- **The image of the pack has no git.** The agent cannot run `git` in the container, and the patch
  is computed on the host.
- **An agent that removes `.git`, or rewrites it,** leaves a directory whose patch cannot be
  computed, and the run fails.
