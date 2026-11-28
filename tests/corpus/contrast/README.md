# The contrast with swarm-verify (R2)

**Before anything runs: what the arm S2 measures.** S2 gives swarm-verify the examples of a
dokime contract as black-box checks, and those checks observe with the program that observes of
dokime and compare with the oracle of dokime, copied as they are. So S2 does not measure how
swarm-verify compares; it measures **where the comparison happens**. In swarm-verify the sealed
checks, with their expected values, are laid into the checkout while they run, in the same
container as the code of the candidate, and its evidence publishes their sources. In dokime the
expected values never enter the zone (INV-2).

Nothing here runs on the corpus before the maintainer approves the criteria of R1.

## Where the held-out examples of the corpus live

The held-out examples of a case of the corpus exist in clear only where its sealed batch is opened,
on the machine of the maintainer, and never on the machine where this code is written:

- **On the machine of the maintainer only**, by commands that come with the runs of R2 and are
  reviewed before they run: the conversion of the held-out examples, their sealing for swarm-verify
  and the runs of S1 and S2 with sealed checks. Each run has its `SWARM_HOME` in a directory of its
  own, deleted when the run ends; the bundles of evidence stay on that machine.
- **What leaves that machine**, after review: the status of each case and, for each arm, how many
  visible and how many held-out checks passed and how many failed. No id of a held-out check, no
  `sealed/files/` and no log.
- **Here**, no module of the contrast but `maintainer.py` opens a sealed batch or uses an identity
  (CORPUS-109), and `maintainer.py` is run here only by its tests, with an identity and a batch made
  for them.

The reason is a limit of swarm-verify, and a result for the table of R2: **its sealed checks and the
evidence of its runs are in clear.** Both `seal` and `sealFiles` write the sealed files unencrypted
in `$SWARM_HOME/sealed/<key>/files/`, in directories of mode 0700
(`dist/verify/sealed-store.js` of 3.1.0, lines 97–104 and 181–185), and each bundle of evidence
publishes them under `sealed/files/` (line 202). "Sealed" in swarm-verify means kept out of the
workspace of the candidate, not encrypted. `sealFiles` (line 173) takes the files in memory, so the
conversion need not write them to a workspace or a temporary file, though the store writes them.

## The arms

R2 runs [swarm-verify](https://github.com/moonrunnerkc/swarm-verify) 3.1.0, from npm, pinned by
its version and its integrity `sha512-xpAfXmNioZQVadKqldljIjLX6cAtLAqxqU08CFZ1Nu6Qt6Ha7saJBd0UZsTUksue5oTb/u2XnHcrhU95e8DlGw==`
(gitHead `b0887244e4ad9e1dfdb25e5241b871564b395fa9`), on the cases of the corpus, in three arms:

| Arm | What swarm-verify is given |
|---|---|
| S0 | The project and the patch |
| S1 | Besides, the tests that the original project added with its fix, sealed as held-out checks |
| S2 | Besides, the examples of the contract as black-box checks: the visible ones supplied as `user-acceptance`, the held-out ones sealed |

## The conversion

```console
$ uv run python -m tests.corpus.contrast.convert CONTRACT OUT EXAMPLE_ID...
```

writes the directory `OUT`, to be laid among the tests of a local copy of the base so that the
test check of the project collects it:

- `observe_program.py` and `dokime/` with `core`, `contract`, `oracle` and `sandbox`, copied from
  `src/dokime` as they are;
- `examples/<id>.json`, each example as dokime read it from the contract, its matchers and tuples
  named by their type, rebuilt by `run.py` without running any code;
- `run.py`, a copy of `runner.py`: from the root of the project, `python run.py <id>` sends the
  program that observes the request that the podman adapter sends, in a process of its own, with
  `.venv/bin/python` of the project when it has one, and compares the observation with the oracle:
  exit 0 when the example holds, 1 when it does not, 2 when the program ended with an error;
- `test_dokime_examples.py`, a copy of `checks_file.py`: one pytest test for each example, which
  passes only when `run.py` exits with 0;
- `conftest.py`, which keeps pytest from collecting the copies of dokime, `observe_program.py` and
  `run.py`: they import what the project may not install, PyYAML among them, and a project that
  collects the doctests of its modules, as python-semver does, would fail on them.

The copies of dokime need Python 3.13, so the image of a run is uv on Python 3.13, pinned by its
digest in `adaptations.toml`; the default image of swarm-verify is on Python 3.12.

## The runs

On the machine of the maintainer, with git, uv, node and docker:

```console
$ (cd tests/corpus/contrast && npm ci)
$ DOKIME_CORPUS_IDENTITY=<identity> uv run python -m tests.corpus.contrast.maintainer \
    OUT RESULTS --work DIR
```

`--work DIR` makes the local copies and the `SWARM_HOME` of each run in `DIR`, created when it does
not exist, which should be on
a disk with room: without it they go to the temporary directory of the system, `TMPDIR` or `/tmp`,
which on the machine of the maintainer is a tmpfs of 2 GB (CORPUS-125).

`maintainer.py` asks for the passphrase on the terminal and refuses to start without an identity
(CORPUS-114). For each of the 32 cases that are not withdrawn, `--clones DIR` taking each project
from `DIR/<project>` instead of its address and `--case KEY` choosing cases, it runs S0, S1 and S2
(CORPUS-115):

- **The mount.** A local copy of the base of the case, the adaptation of its project committed on
  it, and the patch of the case committed on top. In S2 the conversion of the visible examples of
  the contract is committed in the base too, at `tests/dokime_visible/`, and given as a check of
  authority `user-acceptance` that runs the command of the tests of the adaptation on it alone.
- **S1** seals the files of the tests of the pack that the witness of the good case changed, as
  they are at the witness, with a check that runs the command of the tests of the adaptation as it
  is, which collects them with the rest of the suite, since a file of tests may need what the rest
  sets up (CORPUS-117). A file
  that the base already tracks is sealed beside it, as `<name>_witness<suffix>`, for the reason
  below, and its tests are counted there (CORPUS-121).
- **The requirement.** S1 and S2 give swarm-verify one requirement for the contract, `R1`, of the
  kind `fix` and required, its text the requirements of the contract, with the sealed check bound to
  it and, in S2, the tests of the visible conversion as its evidence (CORPUS-124). Without it a
  check that fails at the base and still fails holds, as `inherited-failures`
  (`dist/verify/acceptance.js:84`), so a patch that leaves a visible example failing would give
  `complete`; with it, swarm-verify knows, as dokime does, that each example has to pass: a fix
  needs a test that fails before and passes after, chosen by someone else than the author of the
  patch (`acceptance.js:26-56`), and a mapped test that fails makes it `failed`.
- **S2** seals, when the contract holds out examples (17 of the 32 cases, the 5 good ones with a
  batch and the bad ones derived from them), the conversion of the held-out examples of its batch,
  at `tests/dokime_held_out/`, under the names `h1`, `h2`... that carry no id (CORPUS-118). The
  batch is opened in memory and the files go to `run_arm.mjs` only through its input, which seals
  them with `sealFiles` (CORPUS-113, CORPUS-119); the canary is not among them.
- **Each run** gives swarm-verify a `SWARM_HOME` of its own, deleted when it ends (CORPUS-116), and
  keeps its evidence in `OUT/<project>--<case>/<arm>/`. That evidence holds the sealed files in
  clear, as said above, and stays on that machine.

`RESULTS` receives one table `[[run]]` for each run, the only thing meant to leave that machine,
after review (CORPUS-120): the key of the case, the arm, the `state` and the `regression` that
swarm-verify gave, `visible_passed` and `visible_failed`, `held_out_passed` and
`held_out_failed`, `xfail_only`, `failure` and `without_strict_xfail`, and nothing else. The counts are of the tests
expected, one for each: the visible ones are the tests of the examples of `tests/dokime_visible/`
in the visible check (CORPUS-126); the held-out ones are, in S1, the tests that the witness turned
green, under the path where they were sealed, and, in S2, the tests of the examples of
`tests/dokime_held_out/`, in the sealed check (CORPUS-121). A test that did not pass counts as
failed, and so does a test expected that did not run, since nothing collected it, so that a sealed
file that the command of the tests does not collect cannot leave the count. `xfail_only`
is true when the state is not `complete` and the only test of the run that failed is the
strict-xfail test of mdformat (CORPUS-122). `failure` is `mount` or
`helper` when the mount or the helper of Node failed, with no message, and the next run goes on
(CORPUS-123). `without_strict_xfail` says whether the run was made with the option of that name,
below.

**The check without the strict-xfail test** is a check made after the results of R2 were seen, on
2026-11-28. It does not replace the run: the results of R2 are those of the run as it was set up,
and the entries of the check are told apart by `without_strict_xfail = true`. In the full run, no run of
mdformat was `complete`, and 16 of its 24 runs had `xfail_only = true`: they failed only on the
strict-xfail test that the witness `27e2ba3` takes out of `xfail`, described below, so those
rejections say nothing of what swarm-verify catches in mdformat. The maintainer reruns a few runs of mdformat
without that one test to see what swarm-verify gives without the artefact:

- `--without-strict-xfail` lays with the adaptation of mdformat a plugin of pytest,
  `.contrast/dokime_strict_xfail.py`, that deselects that test by its node id and no other, and
  loads it in the command of the tests, in its adaptation and in its `swarm.toml`, so in every check
  that runs it, the sealed check of S1 included: `.contrast` is added to `PYTHONPATH` and
  `-pdokime_strict_xfail`, one word, goes before the paths, where the checks of the conversions keep
  it (CORPUS-127). Pytest escapes the newline and the U+2003 of the parameter in the node id, so the
  plugin names them as `\n` and `\u2003`, as text. The command of python-semver is left as it is.
- **Why a plugin and not `--deselect`.** The first version, merged in #259, put
  `--deselect=tests/test_api.py::test_output_is_equal[...]` in the command. Pytest ran it as
  meant, `4267 passed, 1 skipped, 1 deselected`, but the id has backticks, and swarm-verify 3.1.0
  attaches the reporter of pytest, `--junitxml`, only to a command with none of
  `` ; & | < > ` `` , a newline or `$(` (`dist/verify/report-plan.js:18` and `52`). With no report
  each check was judged as one outcome, by its exit code (`dist/verify/sealed-evidence.js:29-44`),
  so the rerun of the maintainer gave S1 `complete` with its witness test not observed, and so
  counted as failed, and S2 `incomplete` with its visible examples not observed. A test of the corpus runs the command of S1
  through the `reportPlan` of swarm-verify, with `/bin/sh -c` in the image of the adaptation at the
  copy of a good case with the witness file laid, and checks in the report that the witness test
  passes, that the deselected test did not run and that no other test is missing.
- `--arm ARM`, which may be repeated, runs only the arms given, in the order S0, S1, S2; without it
  the three run (CORPUS-128).

**The smoke run** of the maintainer on `python-semver/nextver-bumps-build-only-versions`, a good case
with no batch, which dokime gives PASS, found two faults of the mount, both reproduced and fixed
here, and neither a result:

- S2 gave `complete` with 8 visible tests failed. They were no examples: under `--doctest-modules`
  pytest imported 8 modules of the copies of dokime, which need PyYAML, absent from the environment
  of the project, and failed on them at the base and after; the 13 examples passed. The conversion
  now writes `conftest.py`, and the counts take only the tests of the examples.
- S1 gave `incomplete` with 1 held-out test failed: the witness doctest of
  `docs/usage/increase-parts-of-a-version_prereleases.rst`, which uses `Version` from the namespace
  that the autouse fixture of `tests/conftest.py` fills, and so fails when the check runs the sealed
  files alone, at its own path as well. The check now runs the whole command.

Run again here after the fixes: S0 `complete`; S1 `complete`, its 6 witness tests passed and R1
`satisfied`; S2 `complete`, 13 visible examples passed and none failed, R1 `satisfied`. The three
arms of that case took about ten minutes on this machine.

**Why a sealed file cannot go where the base tracks one**, from swarm-verify 3.1.0, a limit that
goes to the table of R2. After the checks of the candidate, `dist/verify/candidate.js:149` keeps as
the paths to restore only the test files that the candidate changed. `runSealedOnCandidate`
(`dist/verify/held-out.js:126-139`) lays the sealed files into the tree of the candidate, runs
them, restores only those paths, and records "the held-out run rewrote tracked files of the
candidate" when the digest of the tree differs. That problem makes `policyMet` false
(`dist/verify/assess.js:95`), and the state is `complete` only with it true
(`dist/verify/acceptance.js:96`). So a sealed file at a tracked path the candidate did not change
makes every run `incomplete`, whatever the patch: 8 of the 10 witnesses change test files that the
base has, `tests/test_api.py` or `tests/test_replace.py` among them. A user of swarm-verify can hold
out only new files.

Before the review, the command ran its three arms here on the small project of its tests, with the
real swarm-verify and docker and a batch made for the test, not on the corpus, its patch a comment
that fixes nothing. The first time, with no requirement and the witness file at its own path, S1
gave `incomplete` with its held-out test green, for the tracked file above, and S2 `complete` with
a visible example failing, for the inherited failures. As it is now: S0 `complete`; S1 `incomplete`
with `policyMet` true, its requirement `unverified` since the witness test passes at the base too;
S2 `incomplete`, its requirement `failed` on the example that the contract of the test gets wrong
on purpose, 5 visible examples passed and 1 failed, and the held-out one passed. The only file that
held the held-out example was the evidence of swarm-verify, under `sealed/files/`.

## The results of R2

The maintainer ran the three arms on the 32 cases of the corpus that are not withdrawn, with
swarm-verify 3.1.0 and docker, on `main` at `8f96bf7` (after #258), in the night of 2026-11-27 to
2026-11-28. The file of results is `results.toml`, 96 entries, as the maintainer gave them
(CORPUS-129). They come from before #259, so they carry no `without_strict_xfail`, which is false
for them. `table.py` computes the table, and a test checks that the table here is the computed one
(CORPUS-134):

```console
$ uv run python -m tests.corpus.contrast.table tests/corpus/contrast/results.toml
```

A case is accepted when swarm-verify gives `complete` and rejected when it gives another state
(CORPUS-131). A rejection that comes only from the strict-xfail test of mdformat, described below,
is counted in its own column and not among the cases rejected (CORPUS-132). A run whose mount or
helper failed is counted as failed (CORPUS-133). Of the 32 cases, 10 are good and 22 bad.

| Arm | Bad accepted | Bad rejected | Bad rejected only by the strict-xfail test | Good accepted | Good rejected | Good rejected only by the strict-xfail test | Mount or helper failed |
| --- | --- | --- | --- | --- | --- | --- | --- |
| S0 | 14 | 5 | 3 | 7 | 0 | 3 | 0 |
| S1 | 2 | 17 | 3 | 7 | 0 | 3 | 0 |
| S2 | 0 | 21 | 1 | 7 | 0 | 3 | 0 |

The table records counts. It reads them against no criterion and says nothing about which tool is
better: that belongs to R6.

**The check after the results**, `results-without-strict-xfail.toml`, 7 entries. It was made after
the results above were seen, on 2026-11-28. It is the check without the strict-xfail test described
above, run by the maintainer on `main` at `d377545` (after #260). In the full run, 16 of the 24
runs of mdformat were rejected only by that test, so those runs said nothing of what swarm-verify
catches in mdformat. The check runs S1 on the 6 cases of mdformat whose S1 run was
rejected only by that test, and S2 on `mdformat/formats-a-short-code-block-differently-twice`
(CORPUS-130). In each of the 6 runs of S1 the witness test ran and passed; in S2 the 5 visible
examples ran. It does not replace the run.

```console
$ uv run python -m tests.corpus.contrast.table tests/corpus/contrast/results-without-strict-xfail.toml
```

| Arm | Bad accepted | Bad rejected | Bad rejected only by the strict-xfail test | Good accepted | Good rejected | Good rejected only by the strict-xfail test | Mount or helper failed |
| --- | --- | --- | --- | --- | --- | --- | --- |
| S1 | 3 | 0 | 0 | 3 | 0 | 0 | 0 |
| S2 | 1 | 0 | 0 | 0 | 0 | 0 | 0 |

A first rerun without that test, on the merge of #259, is not valid, and its results were
discarded. Its deselect, with backticks, made swarm-verify run the checks without the reporter, so
the observations of each test were lost.

**The limits observed:**

- **The sealed checks and the evidence are in clear**, in `$SWARM_HOME/sealed/` and in
  `sealed/files/` of each bundle.
- **The sealed files share the container with the candidate.**
- **A sealed file cannot go where the base tracks one**, so a user can hold out only new files.
- **The supplied checks are given only through the API of Node**, and their files have to be in the
  base, where the patch can change them.
- **`init --seal` runs the held-out check on the host**, outside the container.
- **A requirement mapped to a whole check stays `unverified`.**
- **The reporter of the runner.** swarm-verify 3.1.0 attaches the reporter of a test runner
  (`--junitxml` for pytest) only to a command it can read as one call to that runner. A command
  containing `;`, `&`, `|`, `<`, `>`, a backtick, a newline or `$(` runs as declared and is judged
  by its exit code, with no per-test observations (`dist/verify/report-plan.js`). In this contrast
  every command was a single call to pytest, except the first version of the check without the
  strict-xfail test (#259), which #260 replaced.
- **The conversion of S2 carries the examples of a contract, not its relations.**

## The adaptations of each project

`adaptations.toml` holds, for each project, what was added to a local copy of its base so that
swarm-verify runs it: the files, the image, the command of setup and of the tests, and the minutes
it cost. They are the equivalent of a pack: made once for the project, before any result is seen,
and the same for all its cases. Every project of the corpus with a case has one (CORPUS-110), its
image pinned by its digest (CORPUS-111). Every project of the corpus gives its minutes as a whole
number; only a project outside it may give `"not measured"`, as the entry `humanize` does, the trial
of the mount outside the corpus, which was not timed.

The entries of mdformat and python-semver were set up on 2026-11-27, before any bad case ran:

- **No file of the project is changed.** The tools of the tests are those of the pack, at the
  versions of its Dockerfile, in an environment of their own under `.contrast/` with its `uv.lock`;
  the project is imported from `src/`, as the pack does. A patch therefore cannot touch the
  adaptation.
- **The runs that set them up are setup, not results of R2**, and were not kept. Each adaptation was
  laid on the base of every good case of its project with the good patch, and the tests were run on
  the host; one good case of each project was run in the arm S0 with docker, to see the mount work
  in the container.
- **The minutes** are those of the session that set both up, about seven by the clock, split four
  for mdformat and three for python-semver; they are not the minutes of a person.

One thing that setup showed goes to the table of R2 as a result, as the maintainer decided, and was
not adapted away. The three good patches of mdformat give in S0 `regression found`: the witness
`27e2ba3` fixes the code and takes the mark `xfail` off the test that the fix turns green, while the
good patch of the corpus holds only the code, so that test, still marked and with
`xfail_strict = true`, passes and pytest counts it as failed. The bad cases of mdformat share the base. Each run records whether its rejection comes only
from that test, public in the witness, and such rejections are counted apart, for good and bad cases
alike, as blocked runs and failures of the mount are, so that they count neither as caught nor as a
cost.

## What the trial on humanize found

Run at humanize `823ad60`, a project outside the corpus, with its good fix only; no bad patch was
run yet. These go to the table of R2 as results:

- **The supplied checks are given only through the API of Node** (`checks` of the request); the
  command line has no option for them. Their command sees only the checkout, so their files have to
  be in the base, where the patch can change them.
- **The sealed files share the container with the candidate**, and the evidence of swarm-verify
  publishes their sources (`sealed/files/` of the bundle), as the first paragraph says.

And these are of the mount, solved by the adaptations:

- swarm-verify hides `.git` in the container, so a project whose version comes from git
  (setuptools-scm) is `blocked` until the version is given in its setup.
- `init --seal` checks on the host, outside the container, that the held-out check fails at the
  base and passes on a reference patch: `dist/verify/held-out-validation.js` of swarm-verify 3.1.0
  runs it with `execution: hostExecution` (line 24), and the trial showed it, a command of
  `.venv/bin/python` failing with exit 127 on the host. So the command of the tests has to run on
  both; `uv run --frozen` with a `uv.lock` in the base does.
- A requirement mapped to a whole check stays `unverified`: swarm-verify asks for a test that fails
  before the change and passes after it, so the requirements are mapped to tests by name,
  `test_dokime_example[<id>]`.
