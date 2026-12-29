# Checker list (written from the specification alone, before opening the candidate)

Spec: s46 part D 3 + "Instruments" (tg1 runner APC arm, recorded in its identity; today's checks refuse an APC environment; nothing else changes).

1. Arm identity: APC arm recorded in identity (env + registry keys apc_max_hot / apc_memory_limit_gb); shipped arm must have APC absent. An arm that silently ran without APC (worker log/metrics show no APC served) must be refused/VOID. A shipped arm that ran with APC (env or worker) must be refused.
2. Differ in APC alone: same tasks, same paired seeds, same pilot slots / order / idle times / wall budget in both arms. Probe: one item per invocation (APC) vs many per invocation (shipped) -> anything but cache differing (pool carries between items on shipped; reset on APC).
3. Pool reset between items: while previous item's last request is still being retired; item leaving a request running.
4. Resume/rerun after abort on APC arm: arm and counters preserved, no pooling across arms or differing settings.
5. Worker reads: A4 gate and session_cache_probe parsing of an APC worker's log lines, /metrics, /health, usage fields vs the fork code.
6. compare: per session, clustered by item; missing item, DNF, rerun in one arm; sign of difference (APC minus shipped), loss bound (-CI lower), thresholds point >= -5pp, bound <= 10pp (C173); pairing by seed.
7. Equal-visible-input messages compared byte by byte, with share of all messages: equality must include tool-call arguments (equal text, different args are different); share denominators.
8. Shipped arm records byte for byte as before.
9. Transport failures abort; harness fault reruns one item only.
10. Tests for each defect and unasserted spec behaviour.
