# Plan: per-author rate limiting for the registry, in Envoy

## Goal

Limit how fast each author can call the registry, keyed by the author's API token, so that no single token can overload the registry. The limit runs in front of the registry in Envoy. A small rate limit service backed by Redis holds the counts, so every Envoy instance applies the same limit.

- **Who it is for:** the people who run the registry, and the authors who publish to it. A fair limit protects the authors from each other.
- **What does not change:** the existing registry code stays as it is. The limit is added in front of it, not inside it.
- **Why now:** not recorded in this plan; see Open questions.

## Design

**Parts and what each one owns**

1. **Envoy HTTP rate limit filter.** It is added to the registry's listener and is the only new part on the request path. For each request to the registry's routes, it builds a descriptor from the author's API token header and calls the rate limit service over gRPC.
   - Under the limit, the request goes on to the registry unchanged.
   - Over the limit, Envoy answers 429 with the `x-envoy-ratelimited` header. The registry never sees the request.
   - If the service errors or times out, Envoy lets the request through by default. With `failure_mode_deny: true` it returns 500 instead. Which one we use is an open question.
   - Source: https://www.envoyproxy.io/docs/envoy/latest/configuration/http/http_filters/rate_limit_filter
2. **Rate limit service.** This is the envoyproxy/ratelimit reference implementation: a Go/gRPC service that supports Envoy's v3 rate limit API. It receives a domain and descriptors, looks up the matching rule in its limit settings, increments a counter in Redis and answers OK or OVER_LIMIT.
   - It listens for gRPC on 8081. HTTP on 8080 serves `/healthcheck`, `/ready` and `/json`. The debug port 6070 serves `/rlconfig`, which shows the loaded settings.
   - We run the published image, pinned to one commit hash. Releases after v1.4.0 have no version tags.
   - Source: https://github.com/envoyproxy/ratelimit
3. **Redis.** It holds the counters and nothing else. The service connects to it through `REDIS_SOCKET_TYPE`, `REDIS_URL` and `REDIS_POOL_SIZE`. Redis may be one server, a Sentinel setup or a cluster (https://github.com/envoyproxy/ratelimit).
4. **Limit settings (YAML).** One `domain` for the registry. Under it, a descriptor with the token's key and no value, so that each distinct token gets its own counter with a `requests_per_unit` per `second`, `minute`, `hour` or `day`.
   - The service loads the settings from `RUNTIME_ROOT/RUNTIME_SUBDIRECTORY/RUNTIME_APPDIRECTORY/*.yaml` and reloads them when the files change, so a limit can be raised without a restart.
   - A specific limit for one token can be set with `replaces` (https://github.com/envoyproxy/ratelimit).
5. **The existing registry.** Unchanged. It only sees fewer requests once the limit is enforced.

**Interfaces**

- **Envoy → rate limit service:** a gRPC `RateLimitRequest` carrying the domain and one descriptor (the token). The answer is OK or OVER_LIMIT, with the limit and, when there is one, the time until it resets.
- **Rate limit service → Redis:** counter increments, one key per descriptor and time window.
- **Envoy → client:** the registry's own response, or a 429. A `Retry-After` header is added only if `enable_retry_after_header` is turned on (https://www.envoyproxy.io/docs/envoy/latest/configuration/http/http_filters/rate_limit_filter).

**What is configuration and what is code**

- Configuration only:
  - The limits themselves, per-token exceptions and shadow mode, in the service's YAML and environment variables.
  - Which routes are limited, the failure mode, the timeout and `Retry-After`, in Envoy's configuration.
- No new application code is planned. Any code is limited to deployment and tests.

**How failures are handled**

- **Service or Redis cannot answer:** Envoy applies its failure mode, which is allow by default. Envoy's `error` and `failure_mode_allowed` counters show when this happens.
- **Time limit:** the service stops waiting for Redis when the deadline set by Envoy's filter timeout runs out. That timeout must be set above the normal Redis round-trip.
- **Redis failover or a Redis that hangs:** use the settings the README recommends:
  - `REDIS_TIMEOUT=1s`
  - `REDIS_TCP_USER_TIMEOUT=5s`
  - `REDIS_CLOSE_CONNECTION_ON_READONLY_ERROR=true` when the failover keeps the same address
  - `REDIS_HEALTH_CHECK_PING_INTERVAL=1s`, with readiness probes on `/ready` and liveness probes on `/healthcheck`
  - `REDIS_MAX_INFLIGHT`, set to a few times the normal number of concurrent calls
  - Source: https://github.com/envoyproxy/ratelimit
- **Bad limit settings:** `HEALTHY_WITH_AT_LEAST_ONE_CONFIG_LOADED=true` keeps the service unhealthy until settings are loaded, and the `config_load_error` counter raises an alert.
- **A wrong 429:** during rollout, shadow mode (`SHADOW_MODE=true`, or `shadow_mode` on one rule) counts and reports breaches but always allows the request. After rollout, a limit is raised by reloading the settings.

**Where it plugs in**

The Envoy filter runs before the route to the registry, so a request over the limit never reaches the registry. Nothing in the registry is replaced or called differently.

**Decisions**

- **Keep the existing registry code.** This rules out limiting inside the registry or changing its API.
- **Enforce the limit in Envoy, with a small Redis-backed global rate limit service (envoyproxy/ratelimit).** This rules out per-instance limits in Envoy alone, which would not share counts across instances, and rules out writing our own service.
- **Key by the author's API token.** This rules out keying by IP or by account for authenticated requests. A request without a token gets no token descriptor, so it is not limited by this rule.
- **Roll out in shadow mode first and enforce afterwards.** This rules out enforcing limits before we have measured real traffic.
- **Pin the service image by commit hash.** This rules out "latest" and any automatic upgrade.

## Stages

**Phase 1: baseline and the new parts beside today's system**

### Stage 1: Baseline of today's traffic
- **Built:** a record of today's registry traffic, with nothing changed:
  - requests per token per minute, and the busiest tokens
  - the peaks around releases
  - the mix of status codes
  - the registry's response times at p50 and p99
- **Needs:** read access to today's Envoy statistics and access logs. Whether they show the token is an open question.
- **Checked:** the baseline report is written. It names its time window and data sources, and it covers at least one release.

### Stage 2: Rate limit service and Redis, on their own
- **Built:**
  - Redis, and the rate limit service pinned to one commit hash.
  - The YAML for the registry domain, with one rule keyed by the token and a starting limit taken from Stage 1.
  - The Redis failure settings above, plus `HEALTHY_WITH_AT_LEAST_ONE_CONFIG_LOADED=true`.
  - Metrics: StatsD, or Prometheus with `USE_PROMETHEUS`.
  - Nothing in Envoy routes to the service yet.
- **Needs:** Stage 1's numbers for the starting limit.
- **Checked:**
  - `/healthcheck` and `/ready` both return 200.
  - `/rlconfig` shows the loaded rule.
  - A test sends requests to `/json` for one token: they return 200 up to the limit and 429 after it. A second token is not affected.
  - Stopping Redis makes `/ready` fail and `redis_error` rise. Restarting it brings both back.

### Stage 3: Envoy filter in global shadow mode (reporting only)
- **Built:**
  - The HTTP rate limit filter on the registry's routes, with a descriptor built from the token header.
  - The service's gRPC cluster.
  - The filter timeout, and the failure mode left at allow.
  - The service runs with `SHADOW_MODE=true`.
- **Needs:** Stage 2.
- **Checked:**
  - Responses from the registry are the same as in the Stage 1 baseline on the same traffic. No 429s come from Envoy, and any difference is listed and explained.
  - Envoy's `ok` and `shadow_over_limit` counters and the service's `total_hits`, `near_limit`, `over_limit` and `shadow_mode` counters move.
  - The p50 and p99 latency Envoy adds is measured against the baseline.

### Stage 4: Tune the limits from shadow data
- **Built:**
  - The final per-token limits, set from at least one release's worth of shadow data.
  - Specific rules, using `replaces`, for any token shared by many authors.
  - A rule for requests without a token, if the open question about them decides we need one.
- **Needs:** Stage 3 running through a release.
- **Checked:** replaying the shadow counters against the new limits shows which tokens would have been limited at release time. Each one is listed and either accepted or given its own limit.

**Phase 1 exit check:**
- Envoy's added latency at p99 is within the budget agreed in Open questions.
- The registry's error rate is no worse than the baseline.
- Shadow mode shows no 429 that the team cannot explain.

**Phase 2: switch the default**

### Stage 5: Upgrade steps tried on a clean environment
- **Built:** written upgrade steps:
  1. Deploy Redis and the service.
  2. Load the settings.
  3. Add the Envoy filter and route actions in shadow mode.
  4. Turn shadow mode off.
  5. How to roll back: shadow mode back on, or remove the filter.
- **Needs:** Stages 2 to 4.
- **Checked:** someone other than the author follows the steps on a clean environment and the Stage 2 and 3 checks pass there. This fills the unticked item on the release checklist [[WIKI-4]].

### Stage 6: Enforce the limit
- **Built:**
  - `SHADOW_MODE` turned off.
  - `enable_retry_after_header` turned on, if the Envoy version we run supports it.
  - Release notes for authors describing the 429, `x-envoy-ratelimited`, `Retry-After` and the limits.
- **Needs:** Stage 5. The release notes are read by the project lead, per [[WIKI-4]].
- **Checked:**
  - A token over its limit gets 429 with the headers, and the registry does not receive the request.
  - Other tokens are not affected.
  - Turning shadow mode back on stops the 429s without a restart.
  - The first release after enforcement is watched for `over_limit` and support reports.

### Stage 7: Hook into the release checklist
- **Built:** every story from this plan names the release, so the release cannot go out until they are done or closed as won't do, per [[WIKI-4]].
- **Needs:** the stories made from this plan.
- **Checked:** every checklist item is ticked for this release. Signing the release is the project lead's call.

**Phase 2 exit check:**
- 429s happen only for tokens over their limit.
- No false 429 at the first release.
- The registry's error rate and p99 latency are no worse than the baseline, apart from the measured cost of the filter.

## Out of scope

- **Billing tiers:** left out by decision. The settings leave room for different limits per group of tokens later, but tiers need a way to group tokens, and nothing here builds one.
- **Changes to the registry code:** left out by decision.
- **Limits by route or by type of action (for example publish vs read):** later work. Descriptors can be nested to add this, but the limits would need new baseline data.
- **Loading limit settings over xDS (`CONFIG_TYPE=GRPC_XDS_SOTW`):** later work. Files with hot reload are enough for one domain.
- **A second Redis just for per-second limits:** later work, only if the load on Redis needs it.

## Risks

- **Redis outage.** Fail-open removes the limit, and fail-closed takes the registry down. Handled by the Redis settings above, readiness checks on `/ready`, and alerts on `redis_error`, `cmd_io_timeout` and `inflight`.
- **A token shared by many authors.** It hits its limit early. Handled by a specific rule using `replaces`, which puts the token or its hash in the settings.
- **False 429s at release time.** Handled by launching in shadow mode, setting limits from release-time data, raising limits by hot reload, and `Retry-After`.
- **Requests without a token are not limited** by the token rule.
- **Tokens leaking** into Redis keys, or into metric names if `detailed_metric` or `value_to_metric` is on. Keep those settings off, or have Envoy pass a hash of the token.
- **Extra latency on every request, and a timeout set too tight.** Calls that miss the deadline go through unlimited (or get a 500) even when Redis is healthy.
- **Commands already sent to Redis are counted even when the caller gives up**, so a slow Redis together with client retries can push tokens over their limit.
- **Clients retrying in a burst after a 429**, especially automated publishers at release time.
- **Bad YAML on reload** leaves limits stale or missing. Caught by the health setting and the `config_load_error` alert.
- **Unversioned service image.** Upgrades must be deliberate, by changing the pinned hash.
- **Envoy version gaps.** The Envoy page read is for 1.41.0-dev, so some options may be missing in the version we run.

## Open questions

- Should Envoy let requests through (default) or deny them (`failure_mode_deny`) when the service or Redis is down?
- Which Envoy version runs in front of the registry, and does it support `enable_retry_after_header` and the header-based descriptor?
- Do we pass the raw token or a hash of it as the descriptor value?
- Should requests without a token get their own rule (for example by IP), or stay unlimited?
- What is the latency budget for the filter at p99?
- Do today's Envoy access logs or statistics show the token, so Stage 1 can measure traffic per token?
- Why now: what prompted this work, and is there a release date it must meet?
- Does "Command line tool 4.0" (COMM-12) need to handle 429 and `Retry-After`? Only its title has been checked.
- Release checklist [[WIKI-4]] is in state *needs-check*. Is it the agreed checklist, and is the saved copy (with ticks) the template?

## Verification

- **At every stage:** the stage's own checks above, and the registry's status codes and p50/p99 latency compared with the Stage 1 baseline.
- **Rate limit service:** after Stage 2 and on every upgrade of the pinned hash, its own `make tests` (needs Redis on ports 6379 and 6380) and `make integration_tests` (https://github.com/envoyproxy/ratelimit).
- **Whole system:** after Stages 3, 4 and 6, a run with test tokens below, at and above the limit, plus one with no token. The run checks Envoy's `ok`, `over_limit`, `error` and `failure_mode_allowed` counters and the service's per-rule counters.
- **Failure runs:** after Stages 2 and 6, stop Redis and pause Redis without closing connections. Check that `/ready` fails, the chosen failure mode applies, and recovery happens without restarting the service.
- **Real environment:** the Stage 5 upgrade steps on a clean environment, then shadow mode through one release before Stage 6, and the first release after enforcement watched for false 429s.
- **Measures that must stay at least as good as today:**
  - the registry's error rate
  - registry p99 latency plus the filter cost, within the agreed budget
  - registry availability during a Redis outage under the chosen failure mode
  
  All are measured from Envoy's statistics against the Stage 1 baseline.

## Sources

- [[WIKI-4]]
- [[WIKI-1]]
- [[COMM-22]]
- [[COMM-12]]
- https://github.com/envoyproxy/ratelimit
- https://www.envoyproxy.io/docs/envoy/latest/configuration/http/http_filters/rate_limit_filter