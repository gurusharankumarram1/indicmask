# Browser apps

The TypeScript package runs in the browser, so text can be masked before it
leaves the page. Your server, its logs and any service it calls then never
receive the values that indicmask finds.

## Mask a form before sending it

```ts
import { Masker } from "indicmask";

const masker = new Masker({ strategy: "redact" });
const sent: string[] = [];

async function send(body: string): Promise<void> {
  sent.push(body); // fetch("/api/feedback", { method: "POST", body })
}

await send(masker.mask("Refund nahi aaya, mera UPI ravi@okaxis hai").text);
if (sent[0] !== "Refund nahi aaya, mera UPI [UPI] hai") throw new Error(sent[0]);
```

## An AI chat that keeps the values in the browser

Run `PrivacyProxy` in the page and keep the session there. Your backend and
the model receive placeholders; the page puts the values back into the
answer:

```ts
import { PrivacyProxy, Session } from "indicmask";

const session = new Session({ ttlSeconds: 1800 });
const proxy = new PrivacyProxy();

async function callBackend(prompt: string, instruction: string): Promise<string> {
  if (prompt !== "Refund <UPI_1> par bhejo") throw new Error(prompt);
  return "Aapka refund <UPI_1> par bhej diya jaayega."; // fetch your chat endpoint here
}

const { answer } = await proxy.ask("Refund ravi@okaxis par bhejo", callBackend, { session });
if (answer !== "Aapka refund ravi@okaxis par bhej diya jaayega.") throw new Error(answer);
```

The package has no dependencies and makes no network requests. It runs in
current Chrome, Edge, Firefox and Safari; see
[TypeScript package](typescript.md#browser-support).

## Limits

- Masking in the page protects users who use your page as built. It does not
  stop someone who changes the page or calls your API directly, so keep
  server-side checks where the data must never arrive.
- The session lives in the page's memory; after a reload, earlier
  placeholders can no longer be restored.
- Do not use `hash` or `fake` in the page: their secret would be visible to
  every user.
- Only the values indicmask finds are masked; see
  [Limitations](limitations.md).
