"""Exercise ordinary prompt and scripted players on one native game."""

import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


def main(game_bin: str, player_bin: str) -> None:
    repo = Path(__file__).resolve().parents[2]
    manifest = json.loads((repo / "coworld_manifest_template.json").read_text())
    config = dict(manifest["certification"]["game_config"])
    config["tokens"] = [f"policy-smoke-{slot}" for slot in range(6)]
    calls: list[tuple[str, int, tuple[str, ...]]] = []
    roles_by_half: set[tuple[int, str]] = set()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            request = json.loads(self.rfile.read(int(self.headers["content-length"])))
            assert self.path == "/v1/messages"
            calls.append(("prompt", 0, ()))
            user_text = request["messages"][0]["content"]
            view = json.JSONDecoder().raw_decode(user_text.split("\n\n", 1)[1])[0]
            role = view["you"]["role"]
            roles_by_half.add((view["half"], role))
            is_hider = role == "hider"
            hider_intents = {"push", "lock", "hide", "flee", "scout", "wait"}
            seeker_intents = {"sweep", "beeline", "chase", "pry", "hold", "wait"}
            assert set(view["you"]["legal_intents"]) == (hider_intents if is_hider else seeker_intents)
            order = (
                {
                    "intent": "hide",
                    "target": [240, 329],
                    "crawl": True,
                    "note": "prompt-stub",
                }
                if is_hider
                else {
                    "intent": "sweep",
                    "target": [240, 329],
                    "aim": "sweep",
                    "crawl": False,
                    "note": "prompt-stub",
                }
            )
            call_index = len(calls)
            text = json.dumps(order)
            if call_index == 1:
                text = f"```json\n{text}\n```"
            response = {
                "model": request.get("model", "fixture/served"),
                "content": [
                    {
                        "type": "text",
                        "text": text,
                    }
                ],
                "stop_reason": "end_turn",
            }
            payload = json.dumps(response).encode()
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *_args: object) -> None:
            pass

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        game_port = sock.getsockname()[1]
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base_env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith(("ANTHROPIC_", "TYPESAFE_", "AWS_", "METTA_CAPTURE_"))
    }
    processes: list[subprocess.Popen] = []
    logs = []
    with tempfile.TemporaryDirectory(prefix="lantern-policy-smoke-") as directory:
        out = Path(directory)
        (out / "config.json").write_text(json.dumps(config))
        game_env = base_env | {
            "COGAME_HOST": "127.0.0.1",
            "COGAME_PORT": str(game_port),
            "COGAME_CONFIG_URI": f"file://{out}/config.json",
            "COGAME_RESULTS_URI": f"file://{out}/results.json",
            "COGAME_SAVE_REPLAY_URI": f"file://{out}/replay.json",
        }
        try:
            game_log = (out / "game.log").open("w")
            logs.append(game_log)
            processes.append(
                subprocess.Popen(
                    [game_bin],
                    cwd=repo,
                    env=game_env,
                    stdout=game_log,
                    stderr=subprocess.STDOUT,
                )
            )
            for slot in range(6):
                player_env = base_env | {
                    "COWORLD_PLAYER_WS_URL": (
                        f"ws://127.0.0.1:{game_port}/player?slot={slot}"
                        f"&token=policy-smoke-{slot}"
                    ),
                }
                if slot == 1:
                    player_env["PLAYER_PROMPT"] = (
                        "Play both roles: build and hide behind crates; "
                        "sweep toward sounds and chase lit hiders."
                    )
                    player_env["COWORLD_LLM_ENDPOINT"] = (
                        f"http://127.0.0.1:{server.server_port}"
                    )
                else:
                    player_env["PLAYER_SCRIPTED"] = "warden" if slot % 2 == 0 else "moth"
                log = (out / f"player-{slot}.log").open("w")
                logs.append(log)
                processes.append(
                    subprocess.Popen(
                        [player_bin],
                        cwd=repo,
                        env=player_env,
                        stdout=log,
                        stderr=subprocess.STDOUT,
                    )
                )
            codes = [process.wait(timeout=180) for process in processes]
            if any(codes):
                for path in sorted(out.glob("*.log")):
                    print(path.name, path.read_text()[-3000:])
            assert codes == [0] * 7, codes
            results = json.loads((out / "results.json").read_text())
            replay = json.loads((out / "replay.json").read_text())
            assert results["reason"] == "complete"
            assert roles_by_half == {(1, "seeker"), (2, "hider")}
            assert results["policy_kinds"][:2] == ["scripted", "llm"]
            assert results["llm_turns"][0] == 0 and results["llm_turns"][1] > 0
            assert results["fallback_turns"] == [0] * 6
            orders = [event for event in replay["events"] if event["type"] == "order"]
            for seat in (1,):
                assert any(
                    event["seat"] == seat and event["source"] == "llm"
                    for event in orders
                )
            assert not any(event["type"] == "fallback" for event in replay["events"])
            prompt = [call for call in calls if call[0] == "prompt"]
            assert len(prompt) == results["llm_turns"][1]
            print(f"player policy smoke OK: prompt={len(prompt)}, fallback=0")
        finally:
            server.shutdown()
            for process in processes:
                if process.poll() is None:
                    process.terminate()
            for process in processes:
                if process.poll() is None:
                    process.wait(timeout=5)
            for log in logs:
                log.close()

    # Verify failure-without-scores when a model seat has no COWORLD_LLM_ENDPOINT.
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        fail_port = sock.getsockname()[1]
    fail_processes: list[subprocess.Popen] = []
    fail_logs = []
    with tempfile.TemporaryDirectory(prefix="lantern-policy-no-endpoint-") as directory:
        out = Path(directory)
        (out / "config.json").write_text(json.dumps(config))
        game_env = base_env | {
            "COGAME_HOST": "127.0.0.1",
            "COGAME_PORT": str(fail_port),
            "COGAME_CONFIG_URI": f"file://{out}/config.json",
            "COGAME_RESULTS_URI": f"file://{out}/results.json",
            "COGAME_SAVE_REPLAY_URI": f"file://{out}/replay.json",
            "COGAME_PLAYER_FAILURE_URI": f"file://{out}/player_failure.json",
        }
        try:
            game_log = (out / "game.log").open("w")
            fail_logs.append(game_log)
            fail_processes.append(
                subprocess.Popen(
                    [game_bin],
                    cwd=repo,
                    env=game_env,
                    stdout=game_log,
                    stderr=subprocess.STDOUT,
                )
            )
            for slot in range(6):
                player_env = base_env | {
                    "COWORLD_PLAYER_WS_URL": (
                        f"ws://127.0.0.1:{fail_port}/player?slot={slot}"
                        f"&token=policy-smoke-{slot}"
                    ),
                }
                if slot == 1:
                    player_env["COWORLD_LLM_ENABLED"] = "true"
                    player_env["COWORLD_LLM_MODEL"] = "anthropic/claude-haiku-4.5"
                    player_env["PLAYER_PROMPT"] = "Play both roles."
                else:
                    player_env["PLAYER_SCRIPTED"] = "warden" if slot % 2 == 0 else "moth"
                log = (out / f"player-{slot}.log").open("w")
                fail_logs.append(log)
                fail_processes.append(
                    subprocess.Popen(
                        [player_bin],
                        cwd=repo,
                        env=player_env,
                        stdout=log,
                        stderr=subprocess.STDOUT,
                    )
                )
            codes = [process.wait(timeout=180) for process in fail_processes]
            assert codes == [0] * 7, codes
            assert not (out / "results.json").exists(), "results.json must not be written on policy failure"
            assert not (out / "replay.json").exists(), "replay.json must not be written on policy failure"
            failure = json.loads((out / "player_failure.json").read_text())
            assert set(failure.keys()) == {"failed_policy_index", "message"}, failure
            assert failure["failed_policy_index"] == 1, failure
            assert "no_credentials" in failure["message"], failure
            print(f"player policy no-endpoint failure OK: {failure}")
        finally:
            for process in fail_processes:
                if process.poll() is None:
                    process.terminate()
            for process in fail_processes:
                if process.poll() is None:
                    process.wait(timeout=5)
            for log in fail_logs:
                log.close()


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
