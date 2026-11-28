# Lantern — wire protocol

Three surfaces: the **player** websocket (what a policy container speaks), the
**global** spectator stream, and the **replay** bytes. All JSON, all UTF-8.

## Player protocol — `lantern.player.v3`

JSON text frames over the websocket named by `COWORLD_PLAYER_WS_URL` (the
platform already appends `?slot=N&token=T`). A bad slot or token gets a **403**
and a second connection on a live slot gets a **409**.

On connect the player declares a policy kind. Model prompts remain inside that player:

```json
{"type": "register",
 "kind": "scripted" | "prompt" | "external",
 "scripted": "warden" | "moth" | null,
 "policy": "<free label, <= 48 runes>"}
```

`PLAYER_SCRIPTED` parsing: `warden` selects the warden baseline; `moth` selects
moth. A seat that never connects plays `warden`.
The player caps its own prompt at 4000 runes.

The server answers `welcome`. At each active model turn it sends one private
decision request and waits for an action. After applying orders it sends an
informational `turn` frame. The final frame carries results:

```json
{"type": "welcome", "protocol": "lantern.player.v3", "slot": 0,
 "alias": "Moth-1", "team": "Moth", "hides_in_half": 1, "turns": 42}

{"type": "decision", "protocol": "lantern.player.v3", "decision_id": "lantern-2040-0-1",
 "slot": 0, "role": "hider", "attempt": 1, "transport": {"budget_ms": 8500, "cleanup_budget_ms": 5000},
 "prompt_configuration": {"promptVariant": "canonical", "promptSeed": 0},
 "observation": { …private seat view… }}

{"type": "action", "protocol": "lantern.player.v3", "decision_id": "lantern-2040-0-1",
 "source": "llm", "response": "<exact model text>",
 "training_attempt": { …private attempt evidence… }}

{"type": "turn", "turn": 17, "tick": 2040, "half": 1, "act": "hunt",
 "role": "hider", "view": { … }, "order_source": "llm"}

{"done": true, "result": { …the results document… }}
```

The `turn` frame is informational. Scripted seats receive no decision request.
The game selects one rules wording for the episode. The native player consumes
`prompt_configuration` and rejects changes between decisions. This configuration
does not enter the private view or alter simulation randomness.
With no native sidecar endpoint, a model player replies with `source: "fallback"`
and `cause: "no_endpoint"`. The game terminates the episode as an explicit policy
failure with no substitute move and no published scores, recording the failure to
`COGAME_PLAYER_FAILURE_URI` and retaining any attempt evidence in the private
trajectory.

## The per-seat view

Coordinates are integers in map pixels. Every decision identifies the current role in `you.role` and its valid intent names in `you.legal_intents`. Roles swap at halftime. The change from BUILD to HUNT keeps each seat in its current role.

**Hider** — sees the full static map, **all ten crate positions and states**
(it knows the fort it built: that asymmetry is what makes construction pay),
its own trio, its clock and locks left, seekers within 700 px with line of
sight, the bearing and band of any beam sweeping within 220 px, and break-ring
sounds.

```json
{"turn": 4, "of": 42, "half": 1, "act": "build",
 "clock": {"act_left_s": 10.0, "hunt_left_s": 75.0},
 "you": {"alias": "Moth-2", "pos": [612, 118], "aim": 64, "crawl": false,
         "found": false, "hidden_s": 0.0, "locks_left": 3},
 "map": {"w": 1235, "h": 659, "walls": [[0,0,1235,16], …],
         "nooks": [{"anchor": [240,329], "opening": [[196,306],[196,353]]}, …],
         "pen": [558, 545, 120, 110]},
 "crates": [{"id": "C0", "pos": [150,329], "state": "loose"}, … 10 … ],
 "team": [{"alias": "Moth-1", "pos": [150,110], "found": false, "hidden_s": 0.0}, …],
 "seekers_seen": [{"alias": "Owl-3", "pos": [700,540], "aim": 96, "dist": 430}],
 "beams": [{"bearing": 192, "band": "near"}],
 "sounds": [{"kind": "break", "pos": [742,520], "age_ticks": 8}],
 "found_count": 0,
 "your_last_order": { … or null on turn 0 … }}
```

**Seeker** — sees the full static map, its own position/aim/heartbeat, **only
what the team's three lanterns currently light**, its team-mates' positions and
bands, every sound ring within earshot (jittered), the found list and the
clock. It does **not** see unlit crates, unlit hiders, the hiders' orders,
notes or `say` text, the exact heartbeat distance, or the seed.

```json
{"turn": 19, "of": 42, "half": 1, "act": "hunt",
 "clock": {"act_left_s": 40.0},
 "you": {"alias": "Owl-1", "pos": [430,300], "aim": 32,
         "heartbeat": "warm", "prying": null},
 "map": { …identical to the hider's map block… },
 "lit": {"crates": [{"id": "C4", "pos": [450,380], "state": "locked"}],
         "hiders": [{"alias": "Moth-3", "pos": [910,215], "lit_by": "Owl-2",
                     "streak_ticks": 4}]},
 "team": [{"alias": "Owl-2", "pos": [900,240], "aim": 200, "heartbeat": "hot"}, …],
 "sounds": [{"kind": "push", "pos": [560,180], "age_ticks": 14}],
 "found": [{"alias": "Moth-1", "at_s": 21.5, "by": "Owl-2", "mode": "beam"}],
 "found_count": 1, "hiders_left": 2,
 "your_last_order": { … }}
```

In `found[]`, `by` is the seeker that made the find and `mode` is `beam` or
`tag`, exactly as in the `found` replay event; `at_s` is seconds since this
half's hunt act began, the clock the seat itself is on.

Hidden from **everyone**, both roles: the opponent's prompts, notes and `say`
strings (they exist only in the replay, for spectators), the real player names
behind the aliases, and future ticks.

## The order

One per seat per turn. The scripted baselines emit the identical shape, so the
two policy kinds are strictly comparable.

```json
{"intent": "push", "target": [196, 329], "crate": "C4",
 "aim": "target", "crawl": false,
 "note": "screening the west alcove before the lights go", "say": "west screen"}
```

| field | legal values | when violated |
|---|---|---|
| `intent` | hider: `push` `lock` `hide` `flee` `scout` `wait`; seeker: `sweep` `beeline` `chase` `pry` `hold` `wait` | missing, unknown, or illegal for role → rejected (retry) |
| `target` | `[int, int]`, clamped to x ∈ [8, 1227], y ∈ [8, 651]; omitted/`null` → cog's current position | wrong type or shape → rejected (retry) |
| `crate` | `"C0"`…`"C9"` in a legal state (`loose` for `push`/`lock`, `locked` for `pry`), or `null`/omitted for other intents | missing, non-canonical, wrong state, or unexpected → rejected (retry) |
| `aim` | `sweep` `hold` `track` `target`; omitted/`null` → `target` | unknown or non-string → rejected (retry) |
| `crawl` | `true`/`false` (hiders only); omitted/`null` → `false` | non-boolean or `true` for a seeker → rejected (retry) |
| `note` | string ≤ 140 **runes**; omitted/`null` → `""` | non-string → rejected; long string truncated on a rune boundary |
| `say` | string ≤ 32 **runes**; omitted/`null` → `""` | non-string → rejected; long string truncated on a rune boundary |

Two further caps on strings that reach the replay: `register.policy` ≤ 48
runes and `fallback.detail` ≤ 200 runes. **Truncation is on rune boundaries,
never bytes** — a byte-truncated
multi-byte character renders in a browser and then fails a strict JSON parser.

Parsing is strict: the reply must be a single JSON object starting with `{`
(optionally wrapped in a single Markdown presentation fence, `` ``` `` or
`` ```json ``, with no surrounding prose or extra fences), carrying canonical
field types and a role-legal `intent`. Any invalid reply triggers the one
retry; if the retry also fails, the episode ends as an explicit policy failure
with no substitute move and no published scores.

## Decisions and timing

The game sends all active model seats' private views before waiting for any
reply. A hunt turn can ask six seats; a build turn asks three. Per turn, per
seat: attempt 1 gets 8.5 s, the one retry gets 3.5 s, then an explicit policy
failure if no valid order was received. At the start of each turn, if two more
full turn budgets would not fit inside `wallClockBudgetSeconds` and any active
seat is a model seat, the episode stops cleanly as `deadline`/`wall_clock`
without fabricating model moves.

## Spectator stream — `/global`

A whole-world snapshot on connect and every few seconds after: tick, turn,
half, act, the map block, every cog (alias, team, role, position, aim, crawl,
found, hidden ticks, heartbeat, current intent/note/say/source), every crate,
live sound rings, the policy names and the team colours. Nothing is hidden from
a spectator — that is the point of the second name space.

## Replay bytes — `lantern.replay.v1`

Strict UTF-8 JSON, self-sufficient: the viewer contacts nothing but the S3 URL
it was given.

```json
{"protocol": "lantern.replay.v1", "format_version": 1, "game_version": "1",
 "seed": 679961,
 "config": { …the resolved config, tokens excluded… },
 "map": { …data/vault.mapspec.json inlined verbatim… },
 "names": {"players": […], "aliases": […], "teams": […],
           "policy_kinds": […], "colors": {"Moth": "#f2c14e", "Owl": "#4ecdc4"}},
 "ticks_per_second": 24, "turn_ticks": 120, "tick_count": 5040,
 "phases": [{"half": 1, "act": "build", "from": 0, "to": 719}, …],
 "controls_b64": "<base64 of tick_count x 6 x 4 bytes>",
 "keyframes": [{"t": 0, "d": 2947483111, "cogs": [[150,110,64,0], …],
                "crates": [[150,329,0], …], "hb": [0,0,0], "hid": [0,0,0,0,0,0]}, …],
 "events": [ … ],
 "results": { … }}
```

Cog state codes: `0` active, `1` frozen in the pen, `2` crawling, `3` found.
Crate state codes: `0` loose, `1` locked, `2` broken. `hb` is the three
seekers' heartbeat bands (0 cold … 4 burning); `hid` the six hidden-tick
counters.

### Event vocabulary

Every record carries `t` (tick), plus `turn`, `half`, `act` where meaningful.

| `type` | fields |
|---|---|
| `match_start` | `seed`, `map`, `aliases`, `teams`, `hid_in_half` |
| `half_start` | `half`, `hiders`, `seekers` |
| `act_start` | `half`, `act` |
| `turn_start` | `turn`, `half`, `act`, `hidden_s` (per team), `hiders_left` |
| `order` | `turn`, `seat`, `alias`, `role`, `source` (`llm`/`scripted`/`fallback`), `latency_ms`, `intent`, `target`, `crate`, `aim`, `crawl`, `note`, `say` |
| `fallback` | `turn`, `seat`, `attempt`, `cause`, `detail` |
| `budget_guard` | `turn`, `remaining_s` |
| `crate_push` | `seat`, `alias`, `crate`, `from`, `to` |
| `crate_lock` | `seat`, `alias`, `crate`, `pos` |
| `crate_pry` | `seat`, `alias`, `crate`, `pct` |
| `crate_break` | `seat`, `alias`, `crate`, `pos` |
| `sound` | `kind`, `pos` (jittered), `radius` |
| `spot` | `seeker`, `hider`, `dist` |
| `found` | `half`, `hider`, `seeker`, `mode` (`beam`/`tag`), `hidden_s`, `hiders_left` |
| `act_end` | `half`, `act`, `reason` (`time`/`all_found`) |
| `half_end` | `half`, `hidden_frac`, `hidden_s`, `per_hider` |
| `end` | `reason`, `end_rule`, `scores`, `team_hidden_frac`, `winner` |

## Results document

Per-seat arrays are length 6 in slot order; `team_*` arrays are length 2, index
0 = Moth, 1 = Owl. The key set is closed and must equal the manifest's
`results_schema` — `tests/test_manifest.nim` compares the two.

```json
{"names": [...], "aliases": [...], "teams": [...], "hid_in_half": [...],
 "policy_kinds": [...], "scores": [...], "win": [...],
 "hidden_ticks": [...], "hidden_seconds": [...], "finds": [...],
 "crates_pushed": [...], "crates_locked": [...], "crates_broken": [...],
 "team_hidden_frac": [0.569, 0.813], "team_hidden_seconds": [128.0, 183.0],
 "reason": "complete", "end_rule": "full_time", "winner": 1,
 "final_tick": 5040, "final_turn": 42, "halves_played": 2,
 "hunt_ticks_played": [1800, 1800], "seed": 679961,
 "llm_turns": [...], "fallback_turns": [...], "fallback_causes": [...]}
```

## Runtime contract

`COGAME_CONFIG_URI` (required), `COGAME_RESULTS_URI`, `COGAME_SAVE_REPLAY_URI`,
`COGAME_LOAD_REPLAY_URI`, `COGAME_PLAYER_FAILURE_URI`, `COGAME_EVENTS_URI` and
`COGAME_METRICS_URI` (**file:// only** — any other scheme is refused loudly at
startup), `COGAME_HOST`, `COGAME_PORT`. At the end of an episode the server
broadcasts `done` to every seat with a bounded 3 s wait, writes the replay, and
then writes the results — in that order, because the hosted worker tears the
player pods down the moment `results.json` exists.

## Private training capture

Native players send an `attempt_started` frame with the current string `decision_id` and
strict `training_attempt` before making the HTTP request. They return the completed
attempt on `action`; external policies return the same `response` JSON string
with `source: "external"` and `training_attempt: null`. Such actions retain unknown origin and cannot become
model training labels. Only the game assigns parsed action, acceptance, and the
selected attempt after applying the ordinary parser.

Attempt frames are authenticated through the player socket token and never sent
to `/global`, replay, or stdout. The private trajectory sink retains all retries,
unanswered requests, actual platform call IDs, exact private inputs, and physical
macro execution. A macro ends at the next decision turn or terminal tick; its end
tick is exclusive. The four control bytes per tick use the same encoding as replay.
Platform archive joins must independently verify player-supplied model provenance.

Before sealing, the game sends `stop` with an unpredictable `stop_id`, the latest
`decision_id` (or null), and a remaining cleanup budget. Every registered player
joins its owned request, then returns `stopped` with the echoed IDs, `worker_status`
(`joined` or `no_active_call`), and actual private `attempts`. The game confirms
immutable fact delivery with `evidence_received` before the socket closes. This
acknowledgement grants no platform receipt authority. A player exits after confirmed
stop evidence delivery; it does not wait for a public final frame.

Authenticated socket bindings survive disconnect until sealing. Missing stop
acknowledgements produce private truncated episodes with null participant outcomes.
Completed games still publish public results and replay; interrupted games do not.
Native transport retains exact base64 header/body bytes,
observed status, completeness, and reader-join facts. One monotonic cleanup deadline
covers private capture followed by public artifacts. Inference stop is irreversible.

The native player uses the shared owned WebSocket reader with a 16 MiB message
budget. Partial frames survive timeouts. TLS uses normal certificate and hostname
verification, with `SSL_CERT_FILE` honored when configured.
