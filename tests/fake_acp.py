"""Synthetic ACP server for offline tests. Never calls a model or reads user data."""
import io
import json
import subprocess
import sys
import time

for stream in (sys.stdin, sys.stdout):
    if isinstance(stream, io.TextIOWrapper):
        stream.reconfigure(encoding="utf-8")

SCENARIO = sys.argv[1] if len(sys.argv) > 1 else "normal"
MODEL = "opencode/glm-5.3-flash-free"
values = {"mode": "plan", "model": "openai/paid-test-only"}
child = None
if SCENARIO == "descendant":
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"],
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)


def send(message):
    print(json.dumps(message), flush=True)


def config():
    return [
        {"id": "mode", "category": "mode", "currentValue": values["mode"],
         "options": [{"value": "plan"}] + ([] if SCENARIO == "missing-build" else [{"value": "build"}])},
        {"id": "model", "category": "model", "currentValue": values["model"],
         "options": [{"value": MODEL}, {"value": "openai/paid-test-only"}]},
    ]


for line in sys.stdin:
    request = json.loads(line)
    method, rid = request.get("method"), request.get("id")
    if SCENARIO.startswith("invalid-pending-") and method == (
            "session/set_config_option" if SCENARIO == "invalid-pending-early" else "session/prompt"):
        update = {"sessionUpdate": "tool_call", "status": "pending", "toolCallId": "native-1", "title": "native"}
        params = {"sessionId": "fake-session", "update": update}
        event = {"jsonrpc": "2.0", "method": "session/update", "params": params}
        if SCENARIO == "invalid-pending-missing-session":
            del params["sessionId"]
        elif SCENARIO == "invalid-pending-other-session":
            params["sessionId"] = "other-session"
        elif SCENARIO == "invalid-pending-numeric-session":
            params["sessionId"] = 7
        elif SCENARIO == "invalid-pending-missing-call":
            del update["toolCallId"]
        elif SCENARIO == "invalid-pending-blank-call":
            update["toolCallId"] = "  "
        elif SCENARIO == "invalid-pending-numeric-call":
            update["toolCallId"] = 7
        elif SCENARIO == "invalid-pending-request":
            event["id"] = 42
        elif SCENARIO == "invalid-pending-version":
            del event["jsonrpc"]
        send(event)
        sys.exit(0)
    if method == "initialize":
        if SCENARIO == "invalid-json":
            print("not-json", flush=True)
            continue
        result = {"protocolVersion": 1, "agentCapabilities": {}}
    elif method == "session/new":
        result = {"sessionId": "fake-session", "configOptions": config()}
    elif method == "session/set_config_option":
        params = request["params"]
        if SCENARIO != "unconfirmed-model" or params["configId"] != "model":
            values[params["configId"]] = params["value"]
        result = {"configOptions": config()}
    elif method == "session/prompt":
        if SCENARIO == "slow":
            time.sleep(30)
        if SCENARIO == "exit":
            sys.exit(3)
        if SCENARIO == "rpc-error":
            send({"jsonrpc": "2.0", "id": rid, "error": {"code": -32000, "message": "TEST_SENSITIVE_TEXT_MUST_NOT_BE_LOGGED"}})
            continue
        if SCENARIO in ("pending-then-remote", "pending-repeat", "native-progress"):
            prompt = request["params"]["prompt"][0]["text"]
            assert values["model"] == MODEL and values["mode"] == "build"
            assert "synthetic offline test" in prompt
            assert "PRIVATE_NATIVE_INPUT" not in prompt and "DISCARD_ME" not in prompt
            if "CORRECTION:" not in prompt or SCENARIO == "pending-repeat":
                for kind in ("agent_message_chunk", "agent_thought_chunk"):
                    send({"jsonrpc": "2.0", "method": "session/update", "params": {
                        "sessionId": "fake-session", "update": {"sessionUpdate": kind,
                        "content": {"type": "text", "text": "DISCARD_ME"}}}})
                progress = SCENARIO == "native-progress"
                send({"jsonrpc": "2.0", "method": "session/update", "params": {
                    "sessionId": "fake-session", "update": {
                    "sessionUpdate": "tool_call_update" if progress else "tool_call",
                    "status": "in_progress" if progress else "pending",
                    "toolCallId": "native-1", "title": "PRIVATE_NATIVE_INPUT"}}})
                sys.exit(0)
            assert "check_connection" in prompt
            SCENARIO = "tool"
        if SCENARIO == "native-tool":
            send({"jsonrpc": "2.0", "method": "session/update", "params": {"update": {"sessionUpdate": "tool_call", "title": "native read"}}})
            continue
        if SCENARIO == "denied-requests":
            for index, operation in enumerate(("session/request_permission", "fs/read_text_file", "fs/write_text_file", "terminal/create")):
                send({"jsonrpc": "2.0", "id": "server-" + str(index), "method": operation, "params": {}})
                reply = json.loads(sys.stdin.readline())
                if operation == "session/request_permission":
                    assert reply["result"]["outcome"]["outcome"] == "cancelled"
                else:
                    assert reply["error"]["code"] == -32601
        text = "FAKE_ACP_OK"
        if SCENARIO == "descendant" and child is not None:
            text = "FAKE_CHILD_PID:" + str(child.pid)
        if SCENARIO == "unicode":
            text = "ACP café — 雪 👋"
            assert text in request["params"]["prompt"][0]["text"]
        if SCENARIO == "empty":
            text = ""
        if SCENARIO == "tool":
            text = '<hermes_tool_call>{"id":"fake-call","type":"function","function":{"name":"check_connection","arguments":"{\\"status\\":\\"ok\\"}"}}</hermes_tool_call>'
        if text:
            send({"jsonrpc": "2.0", "method": "session/update", "params": {"update": {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": text}}}})
        result = {"stopReason": "end_turn"}
    else:
        raise AssertionError("Unexpected synthetic request: " + str(method))
    send({"jsonrpc": "2.0", "id": rid, "result": result})
