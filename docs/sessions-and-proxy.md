# Sessions and the privacy proxy

## Sessions

The `pseudonym` strategy replaces values with placeholders such as
`<PHONE_1>`. A `Session` issues them, and only that session can put the values
back:

```python
from indicmask import Masker, Session

session = Session()
safe = Masker().mask("Call Ravi on 98765 43210", session=session).text
assert safe == "Call Ravi on <PHONE_1>"

reply = "I will call <PHONE_1> today. <PHONE_2> is unknown."
assert session.unmask(reply) == "I will call 98765 43210 today. <PHONE_2> is unknown."
assert session.unresolved_tokens == ("<PHONE_2>",)
```

- Placeholders resolve only in the session that issued them. There is no
  global store, nothing is written to disk, and a session cannot be pickled.
- Placeholder-shaped text that is already in the input (`<PHONE_3>`) is never
  issued, so `unmask` cannot turn text a user typed into someone's value. Its
  numbers are skipped, so even `<PHONE_999999999>` does not use up a session.
  Input with more than 100,000 such tokens in one session raises
  `IndicMaskError`.
- `Session(max_entries=10_000, ttl_seconds=None)`: when there are more
  entries, the least recently used one is dropped, and entries expire
  `ttl_seconds` after they were last used. `clear()` forgets all values.
  Placeholder numbers are never reused.
- When one value appears in two formats, both get the same placeholder, and
  `unmask` restores the format seen first.

Without a session, each `mask` call uses a new one, so its placeholders cannot
be reversed.

## Privacy proxy for language models

`PrivacyProxy` masks a prompt with placeholders, calls your model function and
puts the values back into its answer. The model function receives the masked
prompt and `PLACEHOLDER_INSTRUCTION`, which asks the model to keep
placeholders unchanged; send it as the system message. indicmask depends on no
model SDK, so any client works.

Use one session per end user, so a conversation can refer back to earlier
placeholders and users never see each other's values:

```python
from indicmask import PrivacyProxy, Session


def call_model(prompt: str, instruction: str) -> str:
    assert "98765" not in prompt  # the model only sees placeholders
    return "Theek hai, main <PHONE_1> par call karunga."


proxy = PrivacyProxy()
sessions: dict[str, Session] = {}


def answer(user_id: str, message: str) -> str:
    session = sessions.setdefault(user_id, Session(ttl_seconds=3600))
    return proxy.ask(message, call_model, session=session).answer


reply = answer("user-1", "Mujhe 98765 43210 par call karo")
assert reply == "Theek hai, main 98765 43210 par call karunga."
```

`ask` returns a `ProxyResult` with `answer`, `masked_prompt`, `masked_answer`,
`findings` and `unresolved_tokens`; its representation never shows the answer.
The proxy needs the `pseudonym` strategy for every entity.

## Async models and streaming

`aask` works with an async model function. `stream` takes a model function
that yields chunks and yields the restored answer. A placeholder split across
chunks is held back until it is complete, then restored as a whole:

```python
import asyncio

from indicmask import PrivacyProxy


async def call_model_async(prompt: str, instruction: str) -> str:
    return "Noted: <PHONE_1>"


result = asyncio.run(PrivacyProxy().aask("mob 98765 43210", call_model_async))
assert result.answer == "Noted: 98765 43210"


def stream_model(prompt: str, instruction: str):
    yield from ["Noted: <PHO", "NE_1>", ", thanks"]


chunks = PrivacyProxy().stream("mob 98765 43210", stream_model)
assert "".join(chunks) == "Noted: 98765 43210, thanks"
```

The TypeScript package has the same proxy. `ask` and `stream` are
asynchronous, and the model function may return a string, a promise, or a
sync or async iterable of chunks:

```ts
import { PrivacyProxy, Session } from "indicmask";

async function callModel(prompt: string, instruction: string): Promise<string> {
  if (prompt.includes("98765")) throw new Error("the model saw the number");
  return "Sure, I will call <PHONE_1>.";
}

const proxy = new PrivacyProxy();
const session = new Session({ ttlSeconds: 3600 }); // one session per end user
const result = await proxy.ask("Call me on 98765 43210", callModel, { session });
if (result.answer !== "Sure, I will call 98765 43210.") throw new Error("Unexpected answer");

let streamed = "";
for await (const part of proxy.stream("Call 98765 43210", () => ["Calling <PHO", "NE_1> now"])) {
  streamed += part;
}
if (streamed !== "Calling 98765 43210 now") throw new Error("Unexpected stream");
```

## Good practice

- Keep one `Session` per end user or conversation, with a `ttl_seconds` that
  matches how long a conversation lasts.
- Send `PLACEHOLDER_INSTRUCTION` with every request, so the model repeats
  placeholders exactly.
- Check `unresolved_tokens`: placeholders the model invented or changed are
  left as they are.
