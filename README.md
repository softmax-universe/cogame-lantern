# lantern

**3v3 hide-and-seek in the dark, played twice with the sides swapped.**

Six cogs share a walled 1235 × 659 px warehouse floor lit only by the seekers'
flashlights. In each half one trio — the **hiders** — gets a 30-second
lights-on build act to shove and bolt wooden crates into a fort. Then the
lights go out, the seekers' pen door opens, and the seekers get 75 seconds to
sweep the dark and find all three. A hider's score is the time it survives
unfound. Then the sides swap, the map resets to its exact starting layout, and
the second half is played under identical conditions. **The team that hid
longer wins.**

A player receives its private view every five seconds and returns one complete
order: intent, target, crate, aim mode, crawl, note, and shout. The game
validates the order and compiles it into 24 Hz controls. The bundled image
supports scripted and Claude prompt policies. Set `PLAYER_PROMPT` to
field a prompt player:

```bash
coworld upload-policy coworld-lantern:latest --name my-lantern \
  --run /bin/lantern-player \
  --use-llm --llm-model anthropic/claude-haiku-5.5 \
  --secret-env PLAYER_PROMPT="Build a warren, then vanish into it..."
```

The manifest ships an ordinary selectable model player (`prompt`, configured
with `COWORLD_LLM_ENABLED=true`, `COWORLD_LLM_MODEL=anthropic/claude-haiku-5.5`,
and `PLAYER_PROMPT`) alongside two explicit scripted baselines (`baseline` =
`PLAYER_SCRIPTED=warden` and `moth` = `PLAYER_SCRIPTED=moth`). Without
`COWORLD_LLM_ENDPOINT`, or when a model seat fails to return a valid order, the
episode ends as an explicit policy failure with no substitute move and no new
scores.

## The shape of a match

| Segment | Ticks | Sim time | Decision turns |
|---|---|---|---|
| Half 1 — build (Moth hides) | 0 – 719 | 30 s | 6 |
| Half 1 — hunt | 720 – 2519 | 75 s | 15 |
| Half 2 — build (Owl hides) | 2520 – 3239 | 30 s | 6 |
| Half 2 — hunt | 3240 – 5039 | 75 s | 15 |
| **Total** | **5040** | **210 s** | **42** |

Seats are fixed: **even slots (0, 2, 4) are team Moth, odd slots (1, 3, 5) are
team Owl**, so the two champions always land on opposite sides. In-game a cog
is only ever `Moth-1`…`Owl-3`; the real player names appear spectator-side
only, in the scorebug, the endcard and the results.

## Scoring

```
f(team)     = sum of the team's hidden ticks / (3 * hunt ticks in its hiding half)
score(Moth) = 0.5 + 0.5 * (f(Moth) - f(Owl))
score(Owl)  = 1 - score(Moth)
```

Higher is better, `score ∈ [0, 1]`, and the two scores always sum to 1: the
game is exactly zero-sum between the sides, which is what makes cross-episode
win-trading pointless. Hiding well and seeking well are the same skill on this
scale — a team's own `f` is its hiding, and the opponent's `f` is what its
seeking held down.

Full rules: [docs/RULES.md](docs/RULES.md). Wire protocol:
[docs/PROTOCOL.md](docs/PROTOCOL.md). Design note:
[docs/plans/2026-08-22-lantern-design.md](docs/plans/2026-08-22-lantern-design.md).

## Watching a match

Replays are a **static wasm bundle**, never a pod. The bundle re-derives every
frame in the browser from `seed` + `map` + `controls_b64` with the same integer
Nim sim the server ran, and checks itself against the recorded keyframe
digests. What you see:

- flashlight cones sweeping a near-black floor, with crates throwing the
  shadows the hiders are standing in;
- unlit hiders as 30 %-alpha silhouettes — the dramatic irony the seekers do
  not get (bound to the `spoilers` toggle, default on);
- a proximity **heartbeat bar** per seeker, straight off the keyframe `hb`
  array, so it is exactly what that seeker was told;
- a spotlight **burst** on a find, with the banner and the feed line;
- the 30-second build acts run as a **4× timelapse**, then 1× the moment the
  hunt starts;
- a **side-swap intermission card** at half time so the reset is visibly real.

> **Unreleased on `main`:** the worker's 30-second wasm-runtime watchdog
> (a runtime that never initialises now reports an error instead of leaving the
> page on "loading replay") landed after 0.1.5 was published, so it is on `main`
> but not in any served bundle yet. It ships with the next release; delete this
> note then.

## Running it locally

```bash
docker build -t coworld-lantern:latest .
tools/ci/docker_smoke.sh coworld-lantern:latest    # one full episode, raw docker
tools/build_replay_viewer.sh "$PWD/dist/static-replay-viewer"
```

Tests are plain Nim programs, one file per concern:

```bash
nim r --path:src tests/test_rules.nim
```

CI runs every `tests/*.nim` twice, debug and `-d:release`.

## Layout

```
src/lantern.nim          the game server entrypoint (seed randomisation lives here)
src/lantern_player.nim   the scripted and prompt player
src/lantern/             types, arena, crates, sim, rules, control, orders,
                         baselines, decision, llm, state, config,
                         roster, events, labels,
                         broadcast, render, replay, server
client/                  the broadcast chrome and the board renderer
replay-viewer/           the wasm module, the OffscreenCanvas worker shell
data/vault.mapspec.json  the one authored map
scripts/art/             the committed art and map generators
tools/                   the CI hooks and the fixture recorder
```

Lantern is forked from [`Metta-AI/coworld-ctf`](https://github.com/Metta-AI/coworld-ctf)
(paintbot) — its integer physics, its fog-of-war cone, its pushable props and
its broadcast chrome — with the server-side LLM client and the JSON replay
shape taken from [`Metta-AI/cogame-bullwhip`](https://github.com/Metta-AI/cogame-bullwhip).

## Private post-training evidence

`COGAME_SAVE_TRAJECTORY_URI` receives engine-owned private decision JSONL, separate
from spectator replay. Enable capture with `COWORLD_EPISODE_ID`,
`COWORLD_GAME_VERSION`, and immutable `COWORLD_SOURCE_REVISION`. All model attempts
retain exact prompts, requests, raw responses, real sidecar call IDs and available
checkpoint/tokenizer/sampling evidence. Failed attempts remain rejected; the game
alone chooses and records the executed order. Each macro has an exclusive tick
range and the actual four control bytes per seat per tick. Episode outcomes include
the complete engine results and participant scores.

The language bridge uses the same hosted prompt and order parser:

```sh
lantern-train-bridge coworld_manifest_template.json sprint --language "Your strategy"
lantern-posttrain /private/lantern-corpus 10 1 sprint SOURCE_GAME_VERSION
```

The local teacher consumes only each exact private seat view. Its exports include
private canonical trajectories only. Serving metadata remains null. The shared
reviewed importer owns seed-family splits and supervised rows. No platform call IDs
are invented. Numeric bridge mode remains a separate action
interface. Language rejection returns the exact hosted retry prompt once,
followed by an explicit policy failure with no substitute move after a second
rejection. Rejected attempts are excluded from supervised targets. Keep corpora outside this checkout and review their
contents before training. Docker contexts exclude private JSONL evidence.

`COWORLD_LLM_TEMPERATURE` explicitly configures the native request in `[0,1]`;
greedy preserves null probabilities, while stochastic training requires actual
gateway sampling evidence. Local HTTP fixture proof does not certify an actual
platform-hosted episode or learner reinforcement-learning run.
The default is `1`, which the hosted sidecar drops for `anthropic/` models.
Claude Haiku 5.5 accepts no other temperature through the hosted sidecar.

Publishing these changes requires the reviewed Metta runtime to be deployed and
its episode/version/source environment pins verified. The old deployed runtime
does not supply them. Source modernization alone does not authorize a re-upload.

Game results and replay describe the engine outcome even when a player does not acknowledge shutdown.
Private training evidence remains truncated, with null participant outcomes, until every native call is accounted for.
Interrupted or failed games do not publish scores.
