import assert from "node:assert/strict";
import { createRequire } from "node:module";
import test from "node:test";

// Exercise the SDK's real CommonJS dependency path, including its ESM crypto override.
const require = createRequire(import.meta.url);
const clerkRequire = createRequire(require.resolve("@clerk/nextjs"));
const backendRequire = createRequire(clerkRequire.resolve("@clerk/backend"));
const { Webhook, WebhookAsymmetric, WebhookAsymmetricSigner, WebhookVerificationError } =
  backendRequire("standardwebhooks");

const payload = JSON.stringify({ type: "demo.event" });
const messageId = "security-regression-message";
const timestamp = new Date();
const headers = (signature) => ({
  "webhook-id": messageId,
  "webhook-timestamp": String(Math.floor(timestamp.getTime() / 1000)),
  "webhook-signature": signature,
});

test("SDK HMAC verification still accepts valid payloads and rejects changed payloads", () => {
  const verifier = new Webhook(new Uint8Array(32).fill(7), { format: "raw" });
  const signedHeaders = headers(verifier.sign(messageId, timestamp, payload));
  assert.deepEqual(verifier.verify(payload, signedHeaders), { type: "demo.event" });
  assert.throws(() => verifier.verify("{}", signedHeaders), WebhookVerificationError);
});

const endpointId = "security-regression-endpoint";
// This deterministic test seed is not a credential and never leaves this process.
const signer = new WebhookAsymmetricSigner("whsk_" + Buffer.alloc(32, 7).toString("base64"));
const verifier = new WebhookAsymmetric(endpointId, [signer.publicKey()]);
const signature = signer.sign(endpointId, messageId, timestamp, payload);

test("SDK asymmetric verification works with the patched crypto package", () => {
  assert.deepEqual(verifier.verify(payload, headers(signature)), { type: "demo.event" });
  assert.throws(() => verifier.verify("{}", headers(signature)), WebhookVerificationError);
});

test("SDK rejects the Ed25519 S-plus-group-order signature malleability regression", () => {
  const altered = Buffer.from(signature.split(",")[1], "base64");
  const groupOrder = (1n << 252n) + 27742317777372353535851937790883648493n;
  let scalar = 0n;
  for (let index = 63; index >= 32; index--) scalar = (scalar << 8n) + BigInt(altered[index]);
  scalar += groupOrder;
  for (let index = 32; index < 64; index++) {
    altered[index] = Number(scalar & 255n);
    scalar >>= 8n;
  }
  assert.throws(
    () => verifier.verify(payload, headers(WebhookAsymmetric.formatSignature(altered))),
    WebhookVerificationError,
  );
});
