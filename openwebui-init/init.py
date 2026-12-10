import requests
import os
import sys
import json

from _splicer import inline_family_defaults
from reconcile_models import (
    API,
    SYSTEM_MODEL_CONFIG_ROUTE,
    SYSTEM_MODEL_FIELDS,
    SYSTEM_MODEL_UPDATE_ROUTE,
    authenticate,
    desired_system_model_config,
    load_desired,
    per_task_model_fields,
    reconcile,
    rejected_form_fields,
    require_system_model_fields,
    system_model_problems,
)

MODELS, MODEL_SETTINGS = load_desired()
TASK_MODEL = MODEL_SETTINGS["task_model_id"]
if os.environ.get("TASK_MODEL", TASK_MODEL) != TASK_MODEL:
    raise ValueError("TASK_MODEL disagrees with generated registry settings")

BASE_URL = os.environ['OWUI_URL']
ADMIN_EMAIL = os.environ['OWUI_ADMIN_EMAIL']
ADMIN_PASSWORD = os.environ['OWUI_ADMIN_PASSWORD']

# Autocomplete settings init owns, under their OWUI 0.14 system-model names
# (unchanged from the old task config; see apply_task_model_config for why the
# input is bounded).
AUTOCOMPLETE_SETTINGS = {
    "ENABLE_AUTOCOMPLETE_GENERATION": True,
    "AUTOCOMPLETE_GENERATION_INPUT_MAX_LENGTH": 1000,
}

def remove_function(headers, func_id):
    """Delete a function if present (idempotent). Used to retire functions we
    no longer ship, so they don't linger in open-webui-data across restarts."""
    r = requests.delete(f"{BASE_URL}/api/v1/functions/id/{func_id}/delete", headers=headers)
    if r.status_code == 200:
        print(f"Removed retired function {func_id}.")
    elif r.status_code in (401, 404):
        print(f"Retired function {func_id} not present; nothing to remove.")
    else:
        print(f"Failed to remove function {func_id}: {r.status_code} {r.text}")

def ensure_function(headers, filepath, func_id, name, description):
    r = requests.get(f"{BASE_URL}/api/v1/functions/id/{func_id}", headers=headers)
    if r.status_code == 200:
        print(f"Function {func_id} already exists. Skipping registration.")
        return

    fcode = open(filepath).read()
    if os.path.basename(filepath).startswith("profile_"):
        fcode = inline_family_defaults(fcode)
    r = requests.post(f"{BASE_URL}/api/v1/functions/create", json={
        "id": func_id,
        "name": name,
        "meta": {
            "description": description
        },
        "content": fcode,
        "type": "filter"
    }, headers=headers)

    if r.status_code == 200:
        print(f"Function {func_id} registered successfully.")
    else:
        print(f"Failed to register function {func_id}: {r.status_code} {r.text}")
        sys.exit(1)

    r = requests.post(f"{BASE_URL}/api/v1/functions/id/{func_id}/toggle", headers=headers)
    if r.status_code != 200:
        print(f"Failed to enable function {func_id}: {r.status_code} {r.text}")
        sys.exit(1)

    print(f"Function {func_id} enabled successfully: {r.json()}")
    r = requests.post(f"{BASE_URL}/api/v1/functions/id/{func_id}/toggle/global", headers=headers)
    if r.status_code != 200:
        print(f"Failed to set function {func_id} as global: {r.status_code} {r.text}")
        sys.exit(1)
    print(f"Function {func_id} set as global successfully: {r.json()}")

def apply_model_configs(headers):
    reconcile(API(BASE_URL, headers), MODELS, MODEL_SETTINGS,
              f"http://host.docker.internal:{os.environ.get('MAIN_MODEL_PORT', '8000')}/v1",
              f"http://host.docker.internal:{os.environ.get('TASK_MODEL_PORT', '8092')}/v1",
              apply=True)

def _json_or_refuse(response, method, route):
    try:
        return response.json()
    except ValueError as exc:
        raise RuntimeError(f"{method} {route}: expected JSON; API route may have changed") from exc


def apply_task_model_config(headers):
    """Route every OWUI background task (title, follow-up, tags, queries,
    autocomplete) to the registry's task model through OWUI 0.14's system-model
    config (routers/system_model.py), which replaced /api/v1/tasks/config."""
    target_model = TASK_MODEL

    # OpenWebUI splits read and write operations across different paths
    read_url = f"{BASE_URL}{SYSTEM_MODEL_CONFIG_ROUTE}"
    write_url = f"{BASE_URL}{SYSTEM_MODEL_UPDATE_ROUTE}"

    r_get = requests.get(read_url, headers=headers)
    if r_get.status_code != 200:
        raise RuntimeError(
            f"Failed to fetch system-model config: GET {SYSTEM_MODEL_CONFIG_ROUTE} HTTP {r_get.status_code}"
        )
    config = _json_or_refuse(r_get, "GET", SYSTEM_MODEL_CONFIG_ROUTE)
    require_system_model_fields(config, SYSTEM_MODEL_CONFIG_ROUTE, extra=tuple(AUTOCOMPLETE_SETTINGS))

    # Autocomplete: on, with a bounded input. OWUI's autocomplete payload
    # (routers/system_model.py generate_autocompletion) carries NO max_tokens of
    # its own and goes through the normal chat path, so the only thing capping
    # its output is the task model's OWUI params -- which configgen now emits
    # from main_models.yaml (generation_defaults.max_tokens). The input side is
    # AUTOCOMPLETE_GENERATION_INPUT_MAX_LENGTH, in CHARACTERS, and the server
    # enforces it: generate_autocompletion returns HTTP 400 when len(prompt)
    # exceeds a positive limit (-1 / 0 = no limit), so a direct API caller hits
    # the 1000-character cap too, not only the UI. -1 would re-prefill an
    # arbitrarily long draft on every autocomplete trigger.
    #
    # Model fields: BOTH SYSTEM_MODEL and SYSTEM_MODEL_EXTERNAL, because
    # utils/task.py:get_system_model_id picks one of them based on the CHAT
    # model's connection_type and silently falls back to the chat model itself
    # when the chosen one is empty or not in the model list:
    #
    #   if models[chat_model]['connection_type'] == 'local': use SYSTEM_MODEL
    #   else:                                                use SYSTEM_MODEL_EXTERNAL
    #   neither usable -> return the chat model
    #   a non-empty per-task *_GENERATION_MODEL overrides either, for that task
    #
    # Setting only the local field is what once sent every title/tags/follow-up
    # call to the 27B/35B/31B with thinking enabled: routers/openai.py defaults a
    # connection with no api_config entry to 'external'. The shared reconciler
    # marks the main connection 'local' as well, so this is belt-and-braces:
    # whichever branch get_system_model_id takes, it lands on the task model. A
    # per-task override is left alone when it is '' or the task model and is
    # reconciled to '' when it points anywhere else.
    desired = {
        **desired_system_model_config(config, target_model),
        **AUTOCOMPLETE_SETTINGS,
    }

    # Avoid unnecessary writes if the state already matches. Compares EVERY key
    # we manage, not just the model: an early return keyed on the task model
    # alone would silently skip the autocomplete settings forever once the model
    # was right.
    if all(config.get(k) == v for k, v in desired.items()):
        print(f"System-model config already correct (task model {target_model}, autocomplete on). Skipping update.")
        return

    # SystemModelConfigForm requires the enable flags and prompt templates, so
    # the full read-back config goes out with the managed keys merged in.
    config.update(desired)

    r_post = requests.post(write_url, headers=headers, json=config)
    if r_post.status_code != 200:
        detail = rejected_form_fields(r_post) if 400 <= r_post.status_code < 500 else ""
        raise RuntimeError(
            f"Failed to update system-model config: POST {SYSTEM_MODEL_UPDATE_ROUTE} "
            f"HTTP {r_post.status_code}{detail}"
        )
    applied = _json_or_refuse(r_post, "POST", SYSTEM_MODEL_UPDATE_ROUTE)
    require_system_model_fields(applied, SYSTEM_MODEL_UPDATE_ROUTE, extra=tuple(AUTOCOMPLETE_SETTINGS))
    drift = [k for k, v in desired.items() if applied.get(k) != v]
    if drift:
        raise RuntimeError(
            f"System-model config verification failed ({SYSTEM_MODEL_UPDATE_ROUTE}): "
            + ", ".join(f"{k}={applied.get(k)!r} (wanted {desired[k]!r})" for k in drift)
        )
    print(f"Successfully reconciled system-model config to: {target_model}: {applied}")


# Web-search provider. The default is the SearXNG sidecar, which pools three
# engines qualified on 2026-09-16 (duckduckgo web, startpage, google): 25/25
# sequential and 8/8 burst through Open WebUI's own request shape. Keyless, so
# it works out of the box. See docs/websearch-searxng-qualification-2026-09-16.md.
#
# OWUI_WEB_SEARCH_ENGINE=duckduckgo switches to DDGS inside the OWUI container,
# which needs no sidecar at all. It is NOT the default: the same study measured
# DDGS at 1/8 under burst, and its backend string is an ORDERED preference list
# that must be explicit -- DDGS's "auto" puts Wikipedia/Grokipedia first, and a
# wholly invalid list silently falls back to "auto"
# (docs/websearch-ddgs-qualification-2026-09-15.md).
WEB_SEARCH_ENGINE = os.environ.get("OWUI_WEB_SEARCH_ENGINE", "searxng").strip() or "searxng"
DDGS_BACKEND = os.environ.get("OWUI_DDGS_BACKEND", "google,duckduckgo,brave").strip() or "google,duckduckgo,brave"
DDGS_BACKENDS_KNOWN = {"google", "duckduckgo", "brave", "mojeek", "startpage", "yahoo", "wikipedia", "grokipedia"}


def validate_ddgs_backend(backend, known=DDGS_BACKENDS_KNOWN):
    """Refuse a backend list DDGS would silently widen or that names a reference backend.

    DDGS drops unknown names with a warning and, if NONE remain, falls back to "auto"
    (Wikipedia/Grokipedia first). Fail loudly here instead: every entry must be a known
    general-web engine. Returns the normalised comma-joined list.
    """
    entries = [b.strip().lower() for b in backend.split(",") if b.strip()]
    if not entries:
        raise RuntimeError("OWUI_DDGS_BACKEND is empty")
    bad = [b for b in entries if b not in known or b in ("auto", "all")]
    if bad:
        raise RuntimeError(f"OWUI_DDGS_BACKEND has unknown/disallowed backends {bad}; known: {sorted(known)}")
    ref = [b for b in entries if b in ("wikipedia", "grokipedia")]
    if ref:
        raise RuntimeError(f"OWUI_DDGS_BACKEND must not use reference backends as general-web search: {ref}")
    return ",".join(entries)


def apply_web_search_config(headers):
    """Enable Web Search and pin the provider (DDGS by default, SearXNG on request).

    OWUI >=0.10 flattened this out of the old rag.web.search.* nesting into
    a top-level web.search.* config namespace served by the retrieval
    router. The legacy config-file seed (retired, C100 2026-09-21) never
    reached that flat table, so OWUI's defaults (search disabled) would
    stand on their own. Pushing it live here, every run, keeps it in sync --
    and overrides any value an admin later saved through the UI (the UI
    dropdown can only pick a single DDGS backend; the list lives here).
    """
    read_url = f"{BASE_URL}/api/v1/retrieval/config"
    write_url = f"{BASE_URL}/api/v1/retrieval/config/update"

    r_get = requests.get(read_url, headers=headers)
    if r_get.status_code != 200:
        raise RuntimeError(f"Failed to fetch web search config: HTTP {r_get.status_code}")

    # The update endpoint replaces every field in `web` wholesale, so we
    # must merge into the existing dict rather than send a partial one.
    web = r_get.json().get("web", {})
    desired = {
        "ENABLE_WEB_SEARCH": True,
        "WEB_SEARCH_ENGINE": WEB_SEARCH_ENGINE,
        "SEARXNG_QUERY_URL": "http://searxng:8080/search?q=<query>&format=json",
        "SEARXNG_LANGUAGE": "all",
        "WEB_SEARCH_RESULT_COUNT": 10,
        # Semaphore over the queries of ONE chat-turn fan-out, not requests/second.
        # 1 because simultaneous queries are what trip engine rate limits: SearXNG
        # already fans each single query out across its whole engine pool, so a
        # concurrency of N multiplies that by N against the same upstreams.
        "WEB_SEARCH_CONCURRENT_REQUESTS": 1,
        "WEB_SEARCH_DOMAIN_FILTER_LIST": [],
    }
    # DDGS settings are pushed, and the backend list validated, ONLY in DDGS mode.
    # Validating unconditionally meant a stale OWUI_DDGS_BACKEND could abort
    # bring-up for a stack that never calls DDGS.
    if WEB_SEARCH_ENGINE == "duckduckgo":
        desired["DDGS_BACKEND"] = validate_ddgs_backend(DDGS_BACKEND)

    web.update(desired)

    r_post = requests.post(write_url, headers=headers, json={"web": web})
    if r_post.status_code != 200:
        raise RuntimeError(f"Failed to apply web search config: HTTP {r_post.status_code}")

    # Readback is a WARNING, not an abort. The OWUI image is unpinned and
    # re-pulled every run, so an upstream rename of a web-search key would
    # otherwise take the entire stack down over a search setting.
    applied = r_post.json().get("web", {})
    drift = {k: applied.get(k) for k, v in desired.items() if applied.get(k) != v}
    if drift:
        print(f"WARNING: web search config did not read back as sent: {drift} "
              f"(wanted {({k: desired[k] for k in drift})}). Web search may be "
              f"misconfigured; check Admin Settings > Web Search.")
    print(f"Web search config applied: engine={applied.get('WEB_SEARCH_ENGINE')} "
          f"ddgs_backend={applied.get('DDGS_BACKEND', 'n/a')} "
          f"enabled={applied.get('ENABLE_WEB_SEARCH')}")


def apply_rag_embedding_config(headers):
    """Point RAG embeddings at the task-model mlx_vlm instance.

    An empty RAG_EMBEDDING_ENGINE means OWUI loads SentenceTransformers inside
    the container, which fetches the model from Hugging Face on every cold
    boot: fatal offline, and fatal behind TLS inspection (the container trusts
    certifi only). Which model that is, is OWUI's choice and can change under
    an unpinned image, so we override the engine rather than chase the model.

    The endpoint is the TASK model (:8092), never the :8000 router --
    mlx-serve's /v1/embeddings calls process_manager.unload() first, so routing
    RAG there would evict the resident chat model on every chunk and every
    query. mlx_vlm keeps embedding models in their own cache group
    (server/app.py::_cache_group_for_cache), so the embedding model lives
    alongside the task model instead of displacing it.

    EMBEDDING_MODEL is exported by runserver.sh, which also passes it to that
    server as --embedding-model. A bare `docker compose up` sets neither, and
    leaving OWUI's own default alone beats aborting the whole bring-up.
    """
    model = os.environ.get("EMBEDDING_MODEL", "").strip()
    if not model:
        print("WARNING: EMBEDDING_MODEL is unset; leaving OpenWebUI's RAG embedding "
              "config alone. Knowledge/RAG will use OpenWebUI's in-container default, "
              "which needs to reach Hugging Face on first use. runserver.sh exports it.")
        return

    read_url = f"{BASE_URL}/api/v1/retrieval/embedding"
    write_url = f"{BASE_URL}/api/v1/retrieval/embedding/update"
    port = os.environ.get("TASK_MODEL_PORT", "8092")

    r_get = requests.get(read_url, headers=headers)
    if r_get.status_code != 200:
        raise RuntimeError(f"Failed to fetch embedding config: HTTP {r_get.status_code}")

    current = r_get.json()
    desired = {
        "RAG_EMBEDDING_ENGINE": "openai",
        "RAG_EMBEDDING_MODEL": model,
        # OpenAIConfigForm is {url, key}. The key is unused by mlx_vlm but the
        # OpenAI client refuses to send a request without one.
        "openai_config": {
            "url": f"http://host.docker.internal:{port}/v1",
            "key": "not-needed",
        },
        "RAG_EMBEDDING_BATCH_SIZE": current.get("RAG_EMBEDDING_BATCH_SIZE", 1),
    }

    r_post = requests.post(write_url, headers=headers, json=desired)
    if r_post.status_code != 200:
        raise RuntimeError(f"Failed to apply embedding config: HTTP {r_post.status_code}")

    # Readback is a WARNING, not an abort -- same reasoning as the web-search
    # and ollama pushes above: the OWUI image is unpinned and re-pulled every
    # run, so an upstream rename must not take the whole stack down.
    applied = r_post.json()
    drift = {k: applied.get(k) for k in ("RAG_EMBEDDING_ENGINE", "RAG_EMBEDDING_MODEL")
             if applied.get(k) != desired[k]}
    if drift:
        print(f"WARNING: embedding config did not read back as sent: {drift} "
              f"(wanted {({k: desired[k] for k in drift})}). RAG may still embed "
              f"in-container; check Admin Settings > Documents.")
    else:
        print(f"RAG embeddings routed to the task-model server "
              f"(:{port}, {model}).")


def apply_ollama_config(headers):
    """Disable the Ollama connection, which nothing in this stack serves.

    OWUI migrated this out of the nested `ollama` blob into flattened
    `ollama.*` keys, and its own seed_defaults sets `ollama.enable` to true
    (the retired config-file seed only ever wrote the nested blob nothing
    reads), so every /api/models refresh probes a port with no listener
    unless this is pushed. Pushing it live here,
    every run, is the same treatment apply_web_search_config gives the other
    half of that migration.

    The base URLs and per-connection configs are preserved: OllamaConfigForm
    requires both fields, and keeping them leaves the connection defined but
    inert, so installing Ollama later is a UI toggle rather than a re-setup.
    """
    read_url = f"{BASE_URL}/ollama/config"
    write_url = f"{BASE_URL}/ollama/config/update"

    r_get = requests.get(read_url, headers=headers)
    if r_get.status_code != 200:
        raise RuntimeError(f"Failed to fetch ollama config: HTTP {r_get.status_code}")

    current = r_get.json()
    desired = {
        "ENABLE_OLLAMA_API": False,
        "OLLAMA_BASE_URLS": current.get("OLLAMA_BASE_URLS", []),
        "OLLAMA_API_CONFIGS": current.get("OLLAMA_API_CONFIGS", {}),
    }

    r_post = requests.post(write_url, headers=headers, json=desired)
    if r_post.status_code != 200:
        raise RuntimeError(f"Failed to apply ollama config: HTTP {r_post.status_code}")

    # Readback is a WARNING, not an abort -- same reasoning as the web-search
    # config above: the OWUI image is unpinned and re-pulled every run, so an
    # upstream rename of a key would otherwise take the whole stack down over
    # a connection we do not even use.
    applied = r_post.json()
    if applied.get("ENABLE_OLLAMA_API") is not False:
        print(f"WARNING: ollama config did not read back as sent "
              f"(ENABLE_OLLAMA_API={applied.get('ENABLE_OLLAMA_API')!r}, wanted False). "
              f"OpenWebUI may keep probing a nonexistent Ollama server; "
              f"check Admin Settings > Connections.")
    else:
        print("Ollama connection disabled (nothing in this stack serves it).")


def assert_task_model_routing(headers):
    """Fail the init container if OWUI would route task calls to a chat model.

    Everything above is a declarative push; this is the check that it LANDED.
    Against the LIVE system-model config (OWUI 0.14 routers/system_model.py) and
    the LIVE model list it refuses (exit 1) unless SYSTEM_MODEL and
    SYSTEM_MODEL_EXTERNAL both equal the task model, the task model is listed in
    /api/models, and no per-task *_GENERATION_MODEL override points elsewhere;
    it then reimplements utils/task.py:get_system_model_id for every non-task
    model and every task, and refuses if any resolves to another model.

    Why an assertion and not a comment: this misroute is silent by construction.
    OWUI keeps working, titles/tags/follow-ups keep appearing, and the only
    symptom is that each one costs a full thinking generation on a 27-35B model
    instead of ~1s on the 1.5B. It went unnoticed through several stack updates.
    The image is also deliberately unpinned (docker-compose.yml pulls the
    official :latest release every run), so the gate this depends on can change
    under us at any time -- an assertion turns that into a loud bring-up failure
    instead of a slow regression. A dropped route or field refuses the same way.
    """
    target_model = TASK_MODEL

    r_cfg = requests.get(f"{BASE_URL}{SYSTEM_MODEL_CONFIG_ROUTE}", headers=headers)
    r_models = requests.get(f"{BASE_URL}/api/models", headers=headers)
    if r_cfg.status_code != 200 or r_models.status_code != 200:
        print(
            f"Task-routing assertion could not read state "
            f"(GET {SYSTEM_MODEL_CONFIG_ROUTE} HTTP {r_cfg.status_code}, "
            f"GET /api/models HTTP {r_models.status_code})."
        )
        sys.exit(1)

    try:
        cfg = _json_or_refuse(r_cfg, "GET", SYSTEM_MODEL_CONFIG_ROUTE)
        require_system_model_fields(cfg, SYSTEM_MODEL_CONFIG_ROUTE)
        payload = _json_or_refuse(r_models, "GET", "/api/models")
    except RuntimeError as exc:
        print(f"\n*** TASK MODEL ROUTING ASSERTION FAILED ***\n  {exc}")
        sys.exit(1)

    entries = payload.get("data", payload) if isinstance(payload, dict) else payload
    if not isinstance(entries, list):
        print("\n*** TASK MODEL ROUTING ASSERTION FAILED ***\n"
              "  GET /api/models: expected a model list; API route may have changed")
        sys.exit(1)
    models = {m.get("id"): m for m in entries if isinstance(m, dict) and m.get("id")}

    system_model = cfg.get("SYSTEM_MODEL") or ""
    system_model_external = cfg.get("SYSTEM_MODEL_EXTERNAL") or ""
    task_fields = per_task_model_fields(cfg)

    problems = system_model_problems(cfg, target_model)
    if target_model not in models:
        problems.append(f"task model {target_model!r} not in /api/models")

    def resolve(chat_model_id, task_field):
        """Mirror of OWUI 0.14.0's two levels: routers/system_model.py
        get_system_model_generation_config (a per-task override wins when it is
        in the model list and not an `agent:` model), then utils/task.py
        get_system_model_id (an `agent:` chat model takes the first usable
        non-agent SYSTEM_MODEL_EXTERNAL / SYSTEM_MODEL, else itself; any other
        picks by its connection_type)."""
        override = cfg.get(task_field)
        if isinstance(override, str) and override in models and not override.startswith("agent:"):
            return override
        if chat_model_id.startswith("agent:"):
            return next(
                (
                    m
                    for m in (system_model_external, system_model)
                    if m and m in models and not m.startswith("agent:")
                ),
                chat_model_id,
            )
        if models.get(chat_model_id, {}).get("connection_type") == "local":
            if system_model and system_model in models:
                return system_model
        else:
            if system_model_external and system_model_external in models:
                return system_model_external
        return chat_model_id

    misrouted = {}
    for model_id, model in models.items():
        if model_id == target_model or model.get("owned_by") == "arena":
            continue
        bad = {f: resolve(model_id, f) for f in task_fields}
        bad = {f: r for f, r in bad.items() if r != target_model}
        if bad:
            misrouted[model_id] = (model.get("connection_type"), bad)

    if problems or misrouted:
        print("\n*** TASK MODEL ROUTING ASSERTION FAILED ***")
        print(f"  expected every chat model's task calls to resolve to: {target_model}")
        print(f"  {SYSTEM_MODEL_CONFIG_ROUTE}: "
              + " ".join(f"{k}={cfg.get(k)!r}" for k in SYSTEM_MODEL_FIELDS + task_fields))
        for problem in problems:
            print(f"  {problem}")
        for model_id, (conn_type, bad) in sorted(misrouted.items()):
            for field, resolved in sorted(bad.items()):
                print(f"  {model_id!r}: connection_type={conn_type!r} {field} -> resolves to {resolved!r}")
        print(
            "\n  Consequence: OWUI's title / tags / follow-up / search-query / autocomplete\n"
            "  generation would run on that chat model (thinking enabled) after every\n"
            "  response, instead of the dedicated task model. See\n"
            "  reconcile_models.connection_config. If OWUI changed get_system_model_id,\n"
            "  re-read utils/task.py from the image and update both reconcile_models'\n"
            "  system-model helpers and resolve() above."
        )
        sys.exit(1)

    print(
        f"Task-model routing verified: all {len(models) - 1} chat model(s) resolve "
        f"task calls to {target_model}."
    )


def main():
    headers = authenticate(BASE_URL, ADMIN_EMAIL, ADMIN_PASSWORD)

    # Retired: thinking is now enabled server-side for all main models, so the
    # per-chat Extended Thinking toggle is gone. Delete any lingering copy.
    remove_function(headers, "enable_extended_thinking")

    ensure_function(headers, "advanced.py", "advanced_params", "Advanced Parameters", "Configure advanced model settings, such as temperature, top_p, and penalties")
    ensure_function(headers, "profile_strict.py", "profile_strict", "Strict", "Deterministic implementation tasks under explicit constraints (multi-rule coding prompts, refactoring, algorithm implementation)")
    ensure_function(headers, "profile_math.py", "profile_math", "Math", "Math / formal-logic profile for calculus, proofs, and step-by-step derivations")
    ensure_function(headers, "profile_research.py", "profile_research", "Research", "Exploration profile for design brainstorming, architectural research, and tech-doc writing")
    ensure_function(headers, "profile_creative.py", "profile_creative", "Creative", "Creative-writing profile for essays, fiction, and non-technical long-form prose")
    ensure_function(headers, "profile_casual.py", "profile_casual", "Casual", "Casual / conversational profile for quick everyday Q&A and factual-recall synthesis")
    apply_model_configs(headers)
    apply_task_model_config(headers)
    apply_web_search_config(headers)
    apply_ollama_config(headers)
    apply_rag_embedding_config(headers)

    # Verify the routing actually landed. Must run LAST: it reads the live state
    # back, so it validates the pushes above rather than restating their intent.
    assert_task_model_routing(headers)

    print("Init complete")
    sys.exit(0)


if __name__ == "__main__":
    main()
