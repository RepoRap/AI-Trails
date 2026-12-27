# Architecture

| Module | Role |
|---|---|
| `domain.py` | Packet and call types, strict call parsing, policy limits, decision rule |
| `concepts/credentials.py` | Signed delegation chains: reviewer to hub to spoke |
| `concepts/permits.py` | Permits and the approval server |
| `concepts/gateway.py` | All checks, single use, tool execution, signed log |
| `concepts/isolation.py` | Turns note text into fixed finding values |
| `topologies.py` | Hub, spokes and wiring |
| `providers.py` | In-memory insurer tools that keep their own record of effects |
| `tracking.py`, `telemetry.py` | Failure clusters; spans limited to an allowlist |
| `attacks.py`, `synthetic.py` | Compromised spokes, harm check, packet generator. Not used by the review path |

## Order of checks at the gateway

1. The spoke's signature, the delegation chain, the audience, and that the spoke owns the credential.
2. The call parses without ambiguity, is in scope and meets policy limits.
3. *Treatment only:* the permit is genuine, belongs to this spoke and chain, and matches the call digest.
4. Under one lock: expiry, policy version, revocation, and *(treatment)* permit expiry and unchanged coverage.
5. The permit number is used up and the intent is saved in one transaction. Then the tool runs.
6. A signed receipt is added, including for failures and timeouts.

## Retries

A permit is spent even if the tool fails. After a timeout on a write, the hub first asks whether the call took effect, using the permit number as the key, and asks for a new permit only if it did not. The control has no such key, so it repeats the write. A one-time request number also solves this, as the hardened control shows.
