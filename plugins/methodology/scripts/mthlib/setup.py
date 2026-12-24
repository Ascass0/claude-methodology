"""Adoption of the methodology in a repository: init, doctor and git hooks."""
from __future__ import annotations

import json
import re
import sys
import tempfile
import tomllib
from datetime import date
from pathlib import Path

from . import adoption, agents, audit, changelog, commits, forge, lang, secretci, secretgate, survey, tools, versions, work
from .hooks import (COMMIT_MSG, HOOK_MARK, LAUNCHER, MTH, MTH_PY, PRE_COMMIT, HookKind, check_hook_mode,  # noqa: F401 — re-exported
                    chained_name, hook_script, hook_state, install_hook, register_launcher, remove_hook, sync_secrets_hook)
from .config import CONFIG_PATH, Config, load, parse
from .ids import IdRegistry
from .errors import MthError
from .files import atomic_write
from .gh import RULESET, GitHub
from .git import Git
from .log import say, warn

TEMPLATES = Path(__file__).resolve().parents[2] / "templates"
PLUGIN_AGENTS = Path(__file__).resolve().parents[2] / "agents"
BLOCK_START = "<!-- claude-methodology:start -->"
BLOCK_END = "<!-- claude-methodology:end -->"
ADOPT_BRANCH = "chore/adopt-methodology"
RECONFIGURE_BRANCH = "chore/reconfigure-methodology"  # SPEC-0011
ADR_SUBDIR = "methodology"  # generated adoption, reconfiguration and update ADRs live under <paths.adr>/
RECONFIGURED_HEADER = "# claude-methodology · regenerado por `mth reconfigure` (ver el ADR de reestructuración).\n"
METHODOLOGY_ADR = re.compile(r"-(adopcion|adoption|reestructuracion|reconfiguration|actualizacion|update)-(de|of)-claude-methodology\.md$")
MARKETPLACE = "claude-methodology"
PLUGIN = "methodology"

AUTOCOMPACT_KEY, AUTOCOMPACT_PERCENT = "CLAUDE_AUTOCOMPACT_PCT_OVERRIDE", "40"  # SPEC-0041


def secrets_workflow_applies(cfg: Config) -> bool:
    """The secrets CI is written only with ``secrets.ci = "on"``, GitHub or GitLab and a required CI (SPEC-0024, SPEC-0034)."""
    return cfg["secrets"]["ci"] == "on" and cfg.forge in secretci.SUPPORTED and cfg["ci"]["required"]


def sync_secrets_workflow(root: Path, cfg: Config) -> str | None:
    """Write the secrets workflow when it applies. Returns the previous state (``foreign`` = left alone) or None.

    Raises:
        MthError: ``secrets.baseline`` has characters that are unsafe inside the workflow.
    """
    if not secrets_workflow_applies(cfg):
        return None
    previous = secretci.install(root, cfg["secrets"]["baseline"], cfg.forge, cfg.development)
    if cfg.forge == forge.GITLAB and secretci.gitlab_include_missing(root):  # SPEC-0034/AC-13: never edited by mth
        warn(f"Añade a tu .gitlab-ci.yml:  include: {{ local: \"{secretci.GITLAB_INCLUDE}\" }}")
    return previous


# -- scaffolding ----------------------------------------------------------------
def _claude_block(paths: dict, vocab: lang.Vocabulary) -> str:
    text = (vocab.templates / "claude-block.md").read_text(encoding="utf-8")
    for key, value in paths.items():
        text = text.replace("{{" + key.upper() + "}}", str(value))
    return text.strip()


def claude_block_state(root: Path, paths: dict, vocab: lang.Vocabulary = lang.ES) -> str:
    """Read-only state of the methodology block in ``paths.claude_md``: ``current``, ``stale`` or ``absent``."""
    path = root / paths["claude_md"]
    try:
        current = path.read_text(encoding="utf-8") if path.is_file() else ""
    except (OSError, UnicodeDecodeError) as exc:
        raise MthError(f"No se puede leer {path.name}: {exc}.", hint="Corrige el fichero o su codificación (UTF-8).") from exc
    if BLOCK_START not in current or BLOCK_END not in current:
        return "absent"
    block = BLOCK_START + current.split(BLOCK_START, 1)[1].split(BLOCK_END, 1)[0] + BLOCK_END
    return "current" if block == _claude_block(paths, vocab) else "stale"


def upsert_claude_md(root: Path, paths: dict, vocab: lang.Vocabulary = lang.ES) -> None:
    """Insert or refresh the methodology block in ``paths.claude_md`` (other content untouched)."""
    path = root / paths["claude_md"]
    path.parent.mkdir(parents=True, exist_ok=True)
    block = _claude_block(paths, vocab)
    current = path.read_text(encoding="utf-8") if path.exists() else ""
    if BLOCK_START in current and BLOCK_END in current:
        head, rest = current.split(BLOCK_START, 1)
        tail = rest.split(BLOCK_END, 1)[1]
        new = f"{head}{block}{tail}"
    else:
        new = (current.rstrip() + "\n\n" if current.strip() else "") + block + "\n"
    path.write_text(new, encoding="utf-8")


def _ensure_changelog(path: Path, vocab: lang.Vocabulary) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text((vocab.templates / "CHANGELOG.md").read_text(encoding="utf-8"), encoding="utf-8")
        return
    text = path.read_text(encoding="utf-8")
    if changelog.MARKER in text:
        return
    lines = text.splitlines()
    idx = next((i for i, ln in enumerate(lines) if ln.startswith("## ")), len(lines))
    lines[idx:idx] = [changelog.MARKER, ""]
    path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    warn(f"Marcador de versiones añadido a {path.name}.")


def _merge_settings(root: Path, marketplace_repo: str) -> None:
    path = root / ".claude" / "settings.json"
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    data.setdefault("extraKnownMarketplaces", {})[MARKETPLACE] = {
        "source": {"source": "github", "repo": marketplace_repo}}
    data.setdefault("enabledPlugins", {})[f"{PLUGIN}@{MARKETPLACE}"] = True
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _env_settings(root: Path) -> dict:
    """``.claude/settings.json`` with a usable ``env`` table.

    Raises:
        MthError: The file or its ``env`` does not have the expected shape (nothing is written).
    """
    data = agents.read_settings(root)
    if not isinstance(data.get("env", {}), dict):
        raise MthError(".claude/settings.json: 'env' no es un objeto; no se modifica.", hint="Corrígelo y repite.")
    return data


def autocompact_missing(root: Path) -> bool:
    """Whether the repository declares no autocompaction threshold of its own.

    Raises:
        MthError: The settings file does not have the expected shape.
    """
    return AUTOCOMPACT_KEY not in _env_settings(root).get("env", {})


def set_autocompact(root: Path) -> None:
    """Declare the autocompaction threshold unless the repository already has one (SPEC-0041).

    Raises:
        MthError: The settings file does not have the expected shape.
    """
    data = _env_settings(root)
    if AUTOCOMPACT_KEY in data.get("env", {}):
        return
    data.setdefault("env", {})[AUTOCOMPACT_KEY] = AUTOCOMPACT_PERCENT
    atomic_write(root / agents.SETTINGS, agents.settings_text(data))
    say(f"· Autocompactado al {AUTOCOMPACT_PERCENT} % en {agents.SETTINGS}")


def decline(start: Path) -> None:
    """Disable the plugin for this repository in ``.claude/settings.local.json`` (SPEC-0004).

    Raises:
        MthError: The settings file exists but is not a JSON object (it is not overwritten).
    """
    root = Git.discover(start).root
    path = root / ".claude" / "settings.local.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except (json.JSONDecodeError, UnicodeDecodeError, OSError) as exc:
        raise MthError(f"{path.relative_to(root)} no es JSON válido; no se modifica.",
                       hint="Corrígelo a mano y vuelve a ejecutar mth init --decline.") from exc
    if not isinstance(data, dict) or not isinstance(data.get("enabledPlugins", {}), dict):
        raise MthError(f"{path.relative_to(root)} no tiene la forma esperada; no se modifica.")
    data.setdefault("enabledPlugins", {})[f"{PLUGIN}@{MARKETPLACE}"] = False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    say(f"✓ claude-methodology desactivado en este repo ({path.relative_to(root)}, no versionado).")


def init(start: Path, marketplace_repo: str | None, github: bool, config_file: str | None = None,
         answers_file: str | None = None, plan_only: bool = False) -> None:
    """Adopt the methodology on a dedicated branch and commit the scaffolding.

    Creates ``development`` from ``main`` when missing, then ``chore/adopt-methodology``
    with config, folders, changelog, CLAUDE.md block and plugin settings.

    Args:
        start: Any directory inside the repository.
        marketplace_repo: ``owner/repo`` of the marketplace to declare in settings.
        github: Apply merge settings and ruleset on GitHub.
        config_file: Prepared configuration (outside the repo) used instead of the template.
        answers_file: Interview answers (SPEC-0004): the configuration and an adoption ADR are generated from them.
        plan_only: Validate the answers and show the plan (SPEC-0015) without writing anything.

    Raises:
        MthError: Dirty tree, missing remote/main, already adopted or invalid configuration.
    """
    git = Git.discover(start)
    root = git.root
    git.require_clean()
    git.fetch()
    if not git.remote_has("main") and not git.remote_has("master"):
        raise MthError("El remoto no tiene rama main.", hint="Crea el repo con un commit inicial en main.")
    main = "main" if git.remote_has("main") else "master"
    if (root / CONFIG_PATH).exists():
        raise MthError("El repo ya tiene configuración de la metodología.", hint="Usa `mth doctor`.")
    plan = inventory = None
    if plan_only and not answers_file:
        raise MthError("--plan necesita --answers.", hint="mth init --answers FICHERO --plan")
    if answers_file:
        inventory = survey.run(git)
        answers = adoption.load_answers(Path(answers_file).expanduser())
        adoption.validate(inventory, answers)
        start_ref = "development" if git.remote_has("development") else main
        plan = adoption.build((TEMPLATES / "methodology.toml").read_text(encoding="utf-8"), inventory, answers,
                              main, git.sha(git.remote_ref(start_ref)))
        config = ("# claude-methodology · generado por `mth init --answers` (ver el ADR de adopción).\n"
                  "# Referencia comentada de cada clave: templates/methodology.toml del plugin.\n"
                  + adoption.dump_toml(plan.data))
    elif config_file:
        source = Path(config_file).expanduser()
        if not source.is_file():
            raise MthError(f"No existe el fichero de configuración {source}.")
        config = source.read_text(encoding="utf-8")
    else:
        config = (TEMPLATES / "methodology.toml").read_text(encoding="utf-8").replace('main = "main"', f'main = "{main}"')
        detected = forge.forge_of(git.remote_url())
        config = config.replace('forge = "github"', f'forge = "{detected}"')
        has_ci = {forge.GITHUB: (root / ".github" / "workflows").is_dir(), forge.GITLAB: (root / ".gitlab-ci.yml").is_file()}
        if not has_ci.get(detected, False):
            config = config.replace("required = true", "required = false  # TODO: activar cuando el repo tenga CI")
    cfg = parse(root, config, config_file or answers_file or "plantilla")  # validate before any mutation
    check_hook_mode(git, cfg["hooks"]["commit_msg"])
    if cfg["secrets"]["hook"] == "on":
        check_hook_mode(git, cfg["hooks"]["pre_commit"], PRE_COMMIT)
    if secrets_workflow_applies(cfg):
        secretci.render(cfg["secrets"]["baseline"], cfg.forge, cfg.development)  # fail before any mutation on an unsafe baseline
    chosen = plan.catalog if plan is not None else []
    _env_settings(root)  # an unusable settings file stops the adoption before any mutation
    blockers = agents.Manager(cfg).blockers(chosen)  # SPEC-0012: before any mutation
    if blockers:
        raise MthError("No se pueden instalar los agentes del catálogo elegidos:\n"
                       + "\n".join(f"  - {b}" for b in blockers),
                       hint="Quítalos de 'catalog' en la respuesta 'revisores' o completa su configuración.")
    for ref in cfg["commits"]["external_refs"]:
        if not git.ok("rev-parse", "--verify", "--quiet", ref):
            raise MthError(f"No existe la referencia externa {ref}.", hint="Trae el remoto externo (git fetch upstream).")
    if plan is not None:
        print(adoption.summary_text(inventory, plan))
    if plan_only:
        return

    if not git.remote_has(cfg.development):
        git.out("branch", cfg.development, git.remote_ref(cfg.main))
        git.push(cfg.development)
        say(f"· Rama {cfg.development} creada desde {cfg.main}")
    git.checkout_synced(cfg.development)
    if git.remote_has(ADOPT_BRANCH) or git.local_has(ADOPT_BRANCH):
        raise MthError(f"La rama {ADOPT_BRANCH} ya existe.")
    git.out("checkout", "-b", ADOPT_BRANCH)

    (root / CONFIG_PATH).parent.mkdir(parents=True, exist_ok=True)
    (root / CONFIG_PATH).write_text(config, encoding="utf-8")
    for key in ("docs", "specs", "adr", "changes"):
        folder = root / cfg["paths"][key]
        folder.mkdir(parents=True, exist_ok=True)
        if not any(folder.iterdir()):
            (folder / ".gitkeep").touch()
    _ensure_changelog(root / cfg["paths"]["changelog"], cfg.vocab)
    upsert_claude_md(root, cfg["paths"], cfg.vocab)
    if marketplace_repo:
        _merge_settings(root, marketplace_repo)
    set_autocompact(root)
    install_hook(git, cfg["hooks"]["commit_msg"])
    sync_secrets_hook(git, cfg)
    sync_secrets_workflow(root, cfg)
    if plan is not None:
        _write_adoption_adr(root, cfg, git, inventory, plan)
    if chosen and agents.Manager(load(root)).add(chosen, None, False):
        raise MthError("No se instalaron todos los agentes del catálogo elegidos.")

    git.out("add", "-A")
    message = commits.build("chore", "methodology", "adopt claude-methodology",
                            "Add the methodology configuration, document folders, changelog "
                            "with release marker and the Claude Code integration block.", [])
    with tempfile.NamedTemporaryFile("w", delete=False, encoding="utf-8") as fh:
        fh.write(message)
    try:
        git.out("commit", "-F", fh.name)
    finally:
        Path(fh.name).unlink(missing_ok=True)
    git.push(ADOPT_BRANCH)
    try:
        work.ensure(git, cfg["work"]["dirs"])  # SPEC-0010: local, so it never blocks the adoption
    except MthError as exc:
        warn(f"{exc.message} {exc.hint or ''}".strip())
    if github:
        configure_github(root, cfg.main, cfg.development)
    say(f"✓ Metodología adoptada en {ADOPT_BRANCH}. Revisa .claude/methodology.toml y "
        "completa commands.test y review.agents; después, mth integrate.")


# -- GitHub settings ------------------------------------------------------------
def _write_adoption_adr(root: Path, cfg, git: Git, inventory: survey.Survey, plan: adoption.Plan) -> None:
    ident = IdRegistry(cfg, git.files()).next_id(cfg["trace"]["adr_kind"])
    folder = root / cfg["paths"]["adr"] / ADR_SUBDIR
    folder.mkdir(parents=True, exist_ok=True)
    slug = "adopcion-de-claude-methodology" if cfg.vocab.code == "es" else "adoption-of-claude-methodology"
    (folder / f"{ident}-{slug}.md").write_text(adoption.adr_text(ident, inventory, plan, cfg.vocab), encoding="utf-8")
    say(f"· ADR de adopción: {(folder / f'{ident}-{slug}.md').relative_to(root)}")


def _chainable(git: Git) -> bool:
    """A foreign commit-msg hook exists, or was already kept as the chained one."""
    hooks = git.hooks_dir()
    hook = hooks / "commit-msg"
    foreign = hook.is_file() and HOOK_MARK not in hook.read_text(encoding="utf-8", errors="replace")
    return foreign or (hooks / chained_name(COMMIT_MSG)).is_file()


def reconfigure(start: Path, answers_file: str, only: str | None = None) -> None:
    """Apply reconfiguration answers on a dedicated branch (SPEC-0011, ADR-0007).

    Everything is validated before the branch is created: the answers against the
    reconfiguration inventory, the resulting configuration and the hook mode.

    Raises:
        MthError: Not adopted, dirty tree, branch already exists, invalid answers or
            configuration, missing integration branch, or nothing to change.
    """
    git = Git.discover(start)
    root = git.root
    if not (root / CONFIG_PATH).is_file():
        raise MthError("El repositorio no ha adoptado la metodología.", hint="Usa la skill mth-init.")
    cfg = load(root)
    git.remote = cfg.remote
    git.require_clean()
    git.fetch()
    if git.remote_has(RECONFIGURE_BRANCH) or git.local_has(RECONFIGURE_BRANCH):
        raise MthError(f"La rama {RECONFIGURE_BRANCH} ya existe.", hint="Intégrala o bórrala antes de reestructurar.")
    inventory = survey.reconfigure(git, cfg, only)
    answers = adoption.load_answers(Path(answers_file).expanduser())
    adoption.validate(inventory, answers)
    text = (root / CONFIG_PATH).read_text(encoding="utf-8")
    plan, tables, changes = adoption.rebuild(cfg.data, tomllib.loads(text), inventory, answers,
                                             git.sha(git.remote_ref(cfg.development)))
    config_text = RECONFIGURED_HEADER + adoption.dump_toml(tables)
    new_cfg = parse(root, config_text, answers_file)  # validate before any mutation
    check_hook_mode(git, new_cfg["hooks"]["commit_msg"])
    if new_cfg["secrets"]["hook"] == "on":
        check_hook_mode(git, new_cfg["hooks"]["pre_commit"], PRE_COMMIT)
    if secrets_workflow_applies(new_cfg):
        secretci.render(new_cfg["secrets"]["baseline"], new_cfg.forge, new_cfg.development)
    if new_cfg["hooks"]["commit_msg"] == "chain" and not _chainable(git):
        raise MthError("hooks.commit_msg = chain necesita un hook commit-msg ajeno que encadenar, y no hay ninguno.",
                       hint="Conserva el modo actual: encadenar sin hook rechazaría todos los commits.")
    pending = [d for d in plan.decisions if d.migration]
    if not changes and not pending:
        raise MthError("Las respuestas no cambian nada: nada que cambiar.", hint="La configuración ya es esa.")
    if new_cfg.development != cfg.development and not git.remote_has(new_cfg.development):
        if answers.get("ramas", {}).get("option") != "crear":
            raise MthError(f"La rama {new_cfg.development} no existe en el remoto.",
                           hint="Créala antes o responde 'crear'.")
        git.out("branch", new_cfg.development, git.remote_ref(cfg.main))
        git.push(new_cfg.development)
        say(f"· Rama {new_cfg.development} creada desde {cfg.main}")

    git.checkout_synced(cfg.development)
    git.out("checkout", "-b", RECONFIGURE_BRANCH)
    (root / CONFIG_PATH).write_text(config_text, encoding="utf-8")
    previous = sorted(p.name[:m.start()] for p in (root / cfg["paths"]["adr"] / ADR_SUBDIR).glob("*.md")
                      if (m := METHODOLOGY_ADR.search(p.name)))
    ident = IdRegistry(new_cfg, git.files()).next_id(new_cfg["trace"]["adr_kind"])
    folder = root / new_cfg["paths"]["adr"] / ADR_SUBDIR
    folder.mkdir(parents=True, exist_ok=True)
    slug = "reestructuracion-de-claude-methodology" if new_cfg.vocab.code == "es" else "reconfiguration-of-claude-methodology"
    adr = folder / f"{ident}-{slug}.md"
    adr.write_text(adoption.reconfigure_adr_text(ident, previous[-1] if previous else None, plan, changes, new_cfg.vocab), encoding="utf-8")
    install_hook(git, new_cfg["hooks"]["commit_msg"])
    sync_secrets_hook(git, new_cfg)
    sync_secrets_workflow(root, new_cfg)

    git.out("add", "-A")
    message = commits.build("chore", "methodology", "reconfigure claude-methodology",
                            "Apply the answers of the reconfiguration interview on top of the current "
                            "configuration and record the decisions.", [ident])
    with tempfile.NamedTemporaryFile("w", delete=False, encoding="utf-8") as fh:
        fh.write(message)
    try:
        git.out("commit", "-F", fh.name)
    finally:
        Path(fh.name).unlink(missing_ok=True)
    git.push(RECONFIGURE_BRANCH)
    say(f"· ADR de reestructuración: {adr.relative_to(root)}")
    for change in changes:
        say(f"· {change.key}: {change.before!r} → {change.after!r}")
    for decision in pending:
        warn(f"Migración pendiente en {RECONFIGURE_BRANCH}: {decision.question} ({decision.option}) — {decision.effect}")
    say(f"✓ Reestructuración en {RECONFIGURE_BRANCH}. Haz las migraciones pendientes y después mth integrate.")


def _merged_ruleset(detail: dict, main_ref: str, unprotected_ref: str | None) -> dict:
    """The ruleset to write: ``detail`` (what exists) plus ``main`` and the base rules, without ``unprotected_ref``."""
    conditions = detail.get("conditions") or {}
    ref_name = conditions.get("ref_name") or {}
    included = [ref for ref in dict.fromkeys([main_ref, *ref_name.get("include", [])]) if ref != unprotected_ref]
    base = [{"type": "deletion"}, {"type": "non_fast_forward"},
            {"type": "pull_request", "parameters": {
                "required_approving_review_count": 0, "dismiss_stale_reviews_on_push": False,
                "require_code_owner_review": False, "require_last_push_approval": False,
                "required_review_thread_resolution": False, "allowed_merge_methods": ["merge"]}}]
    rules = detail.get("rules") or []
    have = {r.get("type") for r in rules}
    ruleset = {"name": RULESET, "target": "branch", "enforcement": "active",
               "conditions": {**conditions, "ref_name": {"include": included,
                                                         "exclude": ref_name.get("exclude", [])}},
               "rules": rules + [r for r in base if r["type"] not in have]}
    if "bypass_actors" in detail:
        ruleset["bypass_actors"] = detail["bypass_actors"]
    return ruleset


def configure_github(root: Path, main: str, development: str, unprotect: bool = False) -> None:
    """Merge commits only, no auto-delete (mth deletes branches) and a protected ``main`` (SPEC-0039).

    A ruleset of an earlier version that also protects ``development`` keeps doing so unless ``unprotect``;
    what else it holds (rules, exclusions, bypass actors) is kept. Failures are reported, not fatal
    (repository settings need admin rights), except when a removal was asked for.

    Raises:
        MthError: ``gh`` is not usable, or ``unprotect`` and ``development`` could not be released.
    """
    hub = GitHub(root, Git(root).github_repo())
    hub.ensure_ready()
    repo = hub.api("GET", "repos/{owner}/{repo}").stdout
    full = json.loads(repo)["full_name"]
    settings = {"allow_merge_commit": True, "allow_squash_merge": False, "allow_rebase_merge": False,
                "delete_branch_on_merge": False, "merge_commit_title": "PR_TITLE",
                "merge_commit_message": "PR_BODY"}
    if hub.api("PATCH", f"repos/{full}", settings, check=False).returncode != 0:
        warn("No se pudieron aplicar los ajustes de merge (¿permisos de admin?).")
    else:
        say("· Ajustes de merge aplicados: solo merge commits")
    try:
        current, detail = hub.ruleset(full)
    except MthError as exc:  # fail closed: rewriting it blind could drop a protection
        if unprotect:
            raise MthError(f"{development} sigue protegida: {exc.message}", hint=exc.hint) from exc
        warn(f"{exc.message} No se modifica el ruleset.")
        return
    integration_ref = f"refs/heads/{development}"
    ruleset = _merged_ruleset(detail, f"refs/heads/{main}", integration_ref if unprotect else None)
    included = ruleset["conditions"]["ref_name"]["include"]
    if not unprotect and integration_ref in included:
        warn(f"{development} sigue protegida: solo se retira con `mth github --unprotect-development`.")
    method, path = ("PUT", f"repos/{full}/rulesets/{current}") if current else ("POST", f"repos/{full}/rulesets")
    names = " y ".join(b.removeprefix("refs/heads/") for b in included)
    if hub.api(method, path, ruleset, check=False).returncode != 0:
        if unprotect:
            raise MthError(f"{development} sigue protegida: GitHub rechazó el cambio del ruleset.",
                           hint="Comprueba que tienes permisos de administración.")
        warn(f"No se pudo aplicar el ruleset de {names} (¿permisos o plan de GitHub?).")
        return
    say(f"· Ruleset aplicado: {names} solo por PR, sin borrado ni force-push")
    if unprotect and hub.protection(development):
        raise MthError(f"{development} sigue protegida por algo que mth no creó.",
                       hint="Quítalo en los ajustes del repositorio.")


def ci_missing_on_development(cfg: Config, git: Git) -> str | None:
    """Why the CI seems not to run on a push to ``development``; ``None`` if it does or it cannot be told."""
    if not (cfg["ci"]["required"] and forge.automated(cfg.forge) and git.remote_has(cfg.development)):
        return None
    try:
        hub = forge.open_client(git.root, cfg.forge, git.remote_url(), git.github_repo())
        state = hub.ci_state(git.sha(git.remote_ref(cfg.development)))
    except MthError as exc:
        warn(f"No se ha podido comprobar la CI de {cfg.development}: {exc.message} {exc.hint or ''}", stderr=True)
        return None
    if state != "none":
        return None
    return f"la CI no se ejecuta en push a {cfg.development}: con ci.required = true `mth integrate` la exigirá"


# -- doctor ---------------------------------------------------------------------
def _report_work(report, status: work.Status) -> None:
    name = f"Directorio de trabajo {work.WORK_DIR}/"
    if status.blocked:
        report(False, f"{name}: {status.blocked}")
    elif status.ready:
        report(True, f"{name} (local, excluido de git)")
    else:
        gaps = ([f"faltan {', '.join(status.missing)}"] if status.missing else []) + \
               ([] if status.excluded else ["sin excluir de git"])
        report(False, f"{name}: {'; '.join(gaps)} (lo prepara la próxima sesión)", blocking=False)


def _doctor_secrets_pieces(git: Git, cfg: Config, report) -> None:
    """Hook, workflow and tool version of the secrets gate: warnings, never blocking (SPEC-0024/AC-14)."""
    switch = cfg["secrets"]["hook"]
    if switch == "":
        report(False, "secrets.hook sin decidir: no se escanea lo preparado antes de cada commit (mth update --plan)",
               blocking=False)
    elif switch == "on":
        try:
            state = hook_state(git, cfg["hooks"]["pre_commit"], PRE_COMMIT)
        except OSError as exc:
            state = f"ilegible ({exc})"
        report(state == "current", f"Hook pre-commit de secretos: {state}", blocking=False)
    if cfg["secrets"]["ci"] == "":
        if cfg.forge in secretci.SUPPORTED and cfg["ci"]["required"]:
            report(False, "secrets.ci sin decidir: la CI no escanea secretos en cada PR (mth update --plan)",
                   blocking=False)
    elif cfg["secrets"]["ci"] == "on" and secrets_workflow_applies(cfg):
        state = secretci.state(git.root, cfg["secrets"]["baseline"], cfg.forge, cfg.development)
        report(state == "current", f"Workflow de secretos: {state}", blocking=False)
        if cfg.forge == forge.GITLAB:
            report(not secretci.gitlab_include_missing(git.root),
                   f".gitlab-ci.yml incluye {secretci.GITLAB_INCLUDE}", blocking=False)


def _doctor_packs(report) -> None:
    """Warn about baseline packs past their review date (SPEC-0027/AC-03)."""
    try:
        packs = audit.load_packs()
    except MthError as exc:
        report(False, f"packs de línea base: {exc.message} (`mth audit packs` da el detalle)", blocking=False)
        return
    for pack in packs.values():
        report(not pack.expired(date.today()), f"Pack {pack.id}@{pack.version} revisado {pack.reviewed} "
               f"(caduca {pack.expires()}): revísalo contra su fuente y actualiza `reviewed`", blocking=False)


def _doctor_gitleaks(report) -> None:
    """Whether ``gitleaks`` resolves (blocking), where from and with which version (warnings), SPEC-0025/AC-14."""
    try:
        resolved = secretgate.resolve()
    except MthError as exc:
        report(False, f"gitleaks instalado (secrets.mode = block o secrets.hook = on): {exc.message}")
        if exc.hint:
            print(f"  → {exc.hint}")
        return
    report(True, "gitleaks instalado (secrets.mode = block o secrets.hook = on)")
    shown = ".".join(map(str, resolved.version)) if resolved.version else "de versión no reconocida"
    minimum = ".".join(map(str, secretgate.MIN_VERSION))
    report(resolved.version is not None and resolved.version >= secretgate.MIN_VERSION,
           f"gitleaks {shown} · {resolved.origin} (mínima {minimum})", blocking=False)
    others = tools.other_versions(tools.tool_named(secretgate.TOOL))
    if others:
        report(False, f"copia gestionada de gitleaks de otra versión ({', '.join(others)}): "
               "`mth tools install gitleaks` instala la actual y `mth tools prune` borra las viejas", blocking=False)


def doctor(start: Path) -> int:
    """Check the repository adoption. Returns the number of blocking problems."""
    problems = 0

    def report(ok: bool, msg: str, blocking: bool = True) -> None:
        nonlocal problems
        mark = "✓" if ok else ("✗" if blocking else "⚠")
        print(f"{mark} {msg}")
        if not ok and blocking:
            problems += 1

    report(sys.version_info >= (3, 11), f"Python {sys.version.split()[0]}")
    git = Git.discover(start)
    try:
        cfg = load(git.root)
    except MthError as exc:
        report(False, f"Configuración: {exc.message}" + (f"\n  → {exc.hint}" if exc.hint else ""))  # SPEC-0009
        return problems
    report(True, f"Configuración válida ({CONFIG_PATH})")
    git.remote = cfg.remote
    report(git.has_remote(), f"Remoto '{cfg.remote}'")
    if git.has_remote():
        git.fetch()
        for branch in (cfg.main, cfg.development):
            report(git.remote_has(branch), f"Rama {branch} en el remoto")
    if cfg.forge == forge.GITHUB:
        gh_ok = GitHub(git.root)._gh("auth", "status", check=False).returncode == 0 if _has_gh() else False
        report(gh_ok, "gh instalado y autenticado")
    elif cfg.forge == forge.GITLAB:
        report(_glab_ready(git), "glab instalado y autenticado")
    else:
        report(True, f"forge = {cfg.forge}: sin CI que comprobar; publicar en main es manual")
    try:
        status = install_hook(git, cfg["hooks"]["commit_msg"])
        report(status != "foreign", f"Hook commit-msg: {status}")
    except MthError as exc:
        report(False, f"Hook commit-msg: {exc.message}")
    if why := ci_missing_on_development(cfg, git):
        warn(why)  # SPEC-0039/AC-16: a warning, never a failed adoption
    for key in ("docs", "specs", "adr", "changes"):
        report((git.root / cfg["paths"][key]).is_dir(), f"Directorio {cfg['paths'][key]}/")
    log_path = git.root / cfg["paths"]["changelog"]
    report(log_path.is_file() and changelog.MARKER in log_path.read_text(encoding="utf-8"),
           f"{cfg['paths']['changelog']} con marcador de versiones")
    latest = ".".join(map(str, git.latest_version(cfg.tag_prefix)))
    for item in versions.from_config(cfg["release"]["version_files"]):
        try:
            declared = versions.read(git.root, item)
        except MthError as exc:
            report(False, f"Fichero de versión: {exc.message}")
            continue
        report(declared == latest, f"Fichero de versión {item.path}: {declared}"
               + ("" if declared == latest else f" (última etiqueta: {latest})"), blocking=False)
    _report_work(report, work.inspect(git, cfg["work"]["dirs"]))
    claude_md = git.root / cfg["paths"]["claude_md"]
    report(claude_md.is_file() and BLOCK_START in claude_md.read_text(encoding="utf-8"),
           f"Bloque de la metodología en {cfg['paths']['claude_md']}")
    for ref in cfg["commits"]["external_refs"]:
        report(git.ok("rev-parse", "--verify", "--quiet", ref), f"Referencia externa {ref}")
    for agent in cfg["review"]["agents"]:
        where = agent_location(git.root, agent)
        scope = f" solo si cambian {', '.join(cfg['review']['paths'][agent])}" if agent in cfg["review"]["paths"] else ""
        report(where is not None, f"Revisor {agent} ({where or 'no encontrado'}){scope}")
    for role, agent in cfg["roles"].items():
        if agent:
            where = agent_location(git.root, agent)
            report(where is not None, f"Rol {role} → {agent} ({where or 'no encontrado'})")
    installed = agents.catalog_names(git.root)
    if installed:  # SPEC-0012: warnings only
        findings = agents.doctor_findings(git.root, cfg, git.common_dir() / LAUNCHER)
        for finding in findings:
            report(False, finding, blocking=False)
        if not findings:
            report(True, f"Agentes del catálogo: {', '.join(installed)}")
        from . import smoke  # lazy: smoke builds on setup (SPEC-0014)
        for notice in smoke.warnings(git, True, explain_unknown=True):
            report(False, notice, blocking=False)
    if "auditor-estatico" in installed:
        _doctor_packs(report)
    mode = cfg["secrets"]["mode"]
    if mode == "block" or cfg["secrets"]["hook"] == "on":
        _doctor_gitleaks(report)
    else:
        report(False, "secrets.mode " + ("sin decidir" if mode == "" else "= off")
               + ": no se buscan secretos al integrar (mth update --plan)", blocking=False)
    _doctor_secrets_pieces(git, cfg, report)
    report(bool(cfg["review"]["agents"]) or not cfg["review"]["required_for"],
           "review.agents declarado (la revisión es obligatoria)", blocking=False)
    report(cfg.test_command != "", "commands.test configurado", blocking=False)
    if forge.automated(cfg.forge):
        report(cfg["ci"]["required"], "ci.required = true", blocking=False)
    return problems


def agent_location(root: Path, agent: str) -> str | None:
    """Where an agent is defined: the repository or this plugin (shared agents)."""
    if (root / ".claude" / "agents" / f"{agent}.md").is_file():
        return f".claude/agents/{agent}.md"
    if (PLUGIN_AGENTS / f"{agent}.md").is_file():
        return "plugin claude-methodology"
    return None


def _glab_ready(git: Git) -> bool:
    """``glab`` is usable for the remote (SPEC-0034/AC-17): the same check the flows make before changing anything."""
    from .glab import GitLab
    try:
        GitLab(git.root, git.remote_url() or "").ensure_ready()
    except MthError:
        return False
    return True


def _has_gh() -> bool:
    from shutil import which
    return which("gh") is not None
