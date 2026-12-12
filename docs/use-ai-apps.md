# AI apps and chatbots

Users paste phone numbers, Aadhaar numbers and UPI IDs into chat boxes. With
`PrivacyProxy`, the model receives placeholders instead of those values, and
the user reads an answer with the values put back.

## A chat endpoint

Keep one `Session` per user or conversation. `call_model` is your function:
the proxy calls it with the masked prompt and `PLACEHOLDER_INSTRUCTION`. Send
the instruction as the system message and return the model's text.

```python
from indicmask import PrivacyProxy, Session

seen_by_model: list[str] = []


def call_model(prompt: str, instruction: str) -> str:
    seen_by_model.append(prompt)  # send prompt and instruction to your model here
    return "Theek hai, main <PHONE_1> par call karunga."


proxy = PrivacyProxy()
sessions: dict[str, Session] = {}


def chat(user_id: str, message: str) -> str:
    session = sessions.setdefault(user_id, Session(ttl_seconds=3600))
    return proxy.ask(message, call_model, session=session).answer


reply = chat("user-1", "Mujhe 98765 43210 par call karo")
assert seen_by_model == ["Mujhe <PHONE_1> par call karo"]
assert reply == "Theek hai, main 98765 43210 par call karunga."
```

The same in TypeScript, where `ask` is asynchronous:

```ts
import { PrivacyProxy, Session } from "indicmask";

async function callModel(prompt: string, instruction: string): Promise<string> {
  if (prompt.includes("98765")) throw new Error("the model saw the number");
  return "Theek hai, main <PHONE_1> par call karunga.";
}

const proxy = new PrivacyProxy();
const sessions = new Map<string, Session>();

async function chat(userId: string, message: string): Promise<string> {
  let session = sessions.get(userId);
  if (session === undefined) {
    session = new Session({ ttlSeconds: 3600 });
    sessions.set(userId, session);
  }
  return (await proxy.ask(message, callModel, { session })).answer;
}

const reply = await chat("user-1", "Mujhe 98765 43210 par call karo");
if (reply !== "Theek hai, main 98765 43210 par call karunga.") throw new Error(reply);
```

## Tool calls

When the model asks your app to run a tool, its arguments hold placeholders.
The tool runs in your app, which holds the session, so restore the arguments
before you run it. Parse the JSON first and unmask each value: that works
however the model's API escapes the text.

```python
import json

from indicmask import Masker, Session

session = Session()
prompt = Masker().mask("Mujhe 98765 43210 par call karo", session=session).text
assert prompt == "Mujhe <PHONE_1> par call karo"

arguments = json.loads('{"number": "<PHONE_1>"}')
number = session.unmask(arguments["number"])
assert number == "98765 43210"
assert session.unresolved_tokens == ()
```

After each `unmask` call, `unresolved_tokens` lists the placeholders in its
input that the session cannot resolve: one the model made up, or one that
expired or was dropped. Do not run the tool when it is not empty. A
placeholder the model rewrote, such as `<phone_1>`, is not listed, so also
check that each restored argument has the shape you expect.

## Streaming and async clients

`PrivacyProxy.stream` restores streamed answers, even when a placeholder is
split across chunks, and `aask` takes an async model function. See
[Sessions and the privacy proxy](sessions-and-proxy.md).

## Limits

- Only the values indicmask finds are replaced. Names are found only after a
  cue such as "mera naam", and addresses are not found. See
  [Limitations](limitations.md).
- The model cannot read a placeholder. If it needs part of a value, such as
  the last four digits, mask that message with `partial` and send it without
  the proxy; partial masks cannot be restored.
- A session lives in the memory of one process and cannot be pickled, so keep
  a conversation on the process that holds its session.
