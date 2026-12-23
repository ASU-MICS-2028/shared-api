# Task: connect this project to the shared USSD code *920*260#

Add a USSD endpoint to this project so people can reach it by dialling the class's shared USSD code `*920*260#`. A gateway at https://kit.asumics.online shows a menu of class projects. When someone picks ours, the gateway forwards each screen of the session to our endpoint. We never talk to the USSD provider directly.

## Build

Add `POST /ussd` (or a similar path) to this project's existing backend, using its current framework and conventions. It has to be reachable over public HTTPS.

For every screen, the gateway sends this JSON:

```json
{
  "session_id": "nalo:8f2c...",
  "phone": "233201234567",
  "network": "MTN",
  "input": "2",
  "path": ["1", "2"],
  "simulated": false
}
```

- `path` lists everything the user has typed since choosing our app. It is `[]` on our first screen. Route on it the way you would route a URL: `[]` is our main menu, and `["1"]` means they picked option 1.
- `input` is the last item of `path`, or `""` when `path` is empty.
- `phone` is the caller's number in international format without the `+`.
- `simulated: true` means the request came from the gateway's web simulator, where anyone can type any phone number. Never trigger real-world side effects for simulated requests: no real SMS, payments or bookings, and no changes to real users' data.

Reply with JSON and HTTP 200:

```json
{ "message": "Welcome to <App>\n1. Option one\n2. Option two", "end": false }
```

- `message` is the text shown on the phone. Keep it under 160 characters, put each option on its own line as `N. Label`, and use plain text with no markup.
- Set `"end": true` on the final screen. The session closes after it.
- If the input is invalid, reply with a short "Invalid choice." message and either show the same menu again or end the session.

## Verify every request

Each request carries these headers:

- `X-USSD-Timestamp`: Unix seconds.
- `X-USSD-Signature`: hex HMAC-SHA256 of `timestamp + "." + raw request body`, keyed with our app secret.

Read the secret from the environment variable `USSD_GATEWAY_SECRET`. Do not hard-code it or commit it. Compute the HMAC over the raw body bytes before parsing the JSON. Compare signatures in constant time. Reject the request with 401 if the signature doesn't match or the timestamp is more than 300 seconds old.

Python reference:

```python
import hashlib, hmac, time

def is_from_gateway(secret: bytes, timestamp: str, signature: str, raw_body: bytes) -> bool:
    if abs(time.time() - int(timestamp)) > 300:
        return False
    expected = hmac.new(secret, timestamp.encode() + b"." + raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)
```

## Constraints

- Reply within 4 seconds. Slower replies are dropped and the user sees an error. Do no slow work inside the request.
- The endpoint is stateless apart from `path`. Use `session_id` as a key if you need to remember something during a session.
- Don't log full phone numbers.

## Sending SMS (only if this project needs it)

Once SMS is ticked for our app on the portal, the gateway can send SMS for us. Call it from the backend only, never from a browser or app:

```
POST https://kit.asumics.online/api/apps/<app_id>/sms
X-App-Secret: <the same secret as USSD_GATEWAY_SECRET>
Content-Type: application/json

{ "to": "0241234567", "message": "Your booking is confirmed." }
```

- Read the app ID from the environment, for example `USSD_GATEWAY_APP_ID`.
- Ghana numbers only, up to 459 characters, and 50 SMS per app per day.
- Status codes: 403 means SMS isn't switched on for the app, 429 means the daily limit is used up, and 502 means the provider rejected it. Handle these without crashing.
- Never send SMS for `simulated: true` requests, and never send it inside the 4-second USSD reply. Send it afterwards, for example in a background task.

## Storing files (only if this project needs it)

Once storage is ticked for our app on the portal, we get a private space of 100 MB (files up to 10 MB). From the backend, with the same `X-App-Secret` header:

- `PUT https://kit.asumics.online/api/apps/<app_id>/files/<name>` with the file as the raw body and its `Content-Type`. Uploading to an existing name replaces it.
- `GET .../files` lists files with `used_bytes` and `quota_bytes`.
- `GET .../files/<name>` returns `{"url": ..., "expires_in": 900}`, a download link valid for 15 minutes that a browser or app can open directly.
- `DELETE .../files/<name>` deletes it.

Names use letters, digits, `.`, `_`, `-`, and `/` for folders. Status codes: 403 storage not switched on, 413 file over 10 MB, 507 over quota.

## Sending email (only if this project needs it)

Once email is ticked for our app on the portal, the gateway sends HTML email for us from any address ending in `@asumics.online`. From the backend, with the same `X-App-Secret` header:

```
POST https://kit.asumics.online/api/apps/<app_id>/email
X-App-Secret: <the same secret as USSD_GATEWAY_SECRET>
Content-Type: application/json

{ "to": "ama@example.com", "subject": "Your receipt", "html": "<p>Thanks, Ama.</p>",
  "text": "Thanks, Ama.", "from_name": "AutoCare", "from_email": "receipts@asumics.online" }
```

- `to` is one address or a list of up to 10. `text`, `from_name` and `from_email` are optional; the default sender is the app's name at `no-reply@asumics.online`.
- 100 recipients per app per day. Send an `Idempotency-Key` header (for example the order ID) when retrying, so a repeat doesn't send twice.
- Status codes: 403 email not switched on, 422 bad address or sender (the `detail` says why), 429 daily limit used up, 502 provider failed. Handle these without crashing.
- Never send email for `simulated: true` requests, and never inside the 4-second USSD reply.

## Taking payments (only if this project needs it)

Once Payments is ticked for our app on the portal, the gateway takes Mobile Money and card payments in Ghana cedis. From the backend, with the same `X-App-Secret` header:

```
POST https://kit.asumics.online/api/apps/<app_id>/payments
{ "amount": 150.00, "description": "Order 1042", "reference": "order-1042",
  "return_url": "https://our-app.com/orders/1042", "notify_url": "https://our-backend.com/paid",
  "customer": {"name": "Ama Mensah", "phone": "0241234567"}, "metadata": {"order_id": 1042} }
```

- The answer has `id`, `status` (`pending`) and `checkout_url`. Redirect the customer's browser to `checkout_url`.
- `reference` is our own order ID, up to 90 letters, digits, `.`, `_`, `:` or `-`. Repeating it while unpaid returns the same payment, so retry with the same reference after a timeout or a 502. A new order needs a new reference.
- When the payment settles the gateway POSTs `{"event": "payment.succeeded" | "payment.failed", "livemode": bool, "data": {...payment...}}` to `notify_url`, signed with headers `X-Kit-Timestamp` and `X-Kit-Signature` exactly like USSD requests (same check, same secret). Answer 2xx quickly. Anything else is retried about every 5 minutes, up to 5 times, so marking an order paid must be idempotent (key it on `data.id`). Check `data.amount` matches the order.
- Mark an order paid only from that notification or from `GET https://kit.asumics.online/api/apps/<app_id>/payments/<reference>`. The browser returning to `return_url` is not proof of payment.
- Status codes: 403 payments not switched on, 409 reference already paid or used with another amount, 422 bad field, 502 provider failed (retry with the same reference).

## Tests

Add tests for:

- the main menu (`path: []`)
- at least one full path to an `"end": true` screen
- an invalid choice
- a request with a bad signature (expect 401)
- a request with an old timestamp (expect 401)

## After the code is done, tell the human to

1. Sign in at https://kit.asumics.online/#apps with their class email. A code comes by email.
2. Add the app, or open it if it exists, and tick SMS, Storage, Email or Payments if the project uses them. For USSD, deploy the backend so the endpoint is on public HTTPS, then add its URL with format `gateway`.
3. Copy the app ID and the secret into the deployed environment as `USSD_GATEWAY_APP_ID` and `USSD_GATEWAY_SECRET`.
   If the secret ever leaks (say, in a commit), press "New secret" on the app and update the environment. The old one stops working at once.
4. For USSD, test it in the simulator at https://kit.asumics.online, entering the app ID.
5. Pick a free menu number on the app and save. It's then live on `*920*260#`.

Full reference: https://kit.asumics.online/#docs
