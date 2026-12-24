"""Command-line interface. This is the error boundary of every mth operation."""
from __future__ import annotations

import argparse
import re
import sys
from datetime import date
from pathlib import Path

from typing import TYPE_CHECKING

from . import __version__
from .errors import EXIT_ERROR, MthError, run_guarded
from .log import say, warn

# Every command imports the modules it uses when it runs: `mth` pays for what a command needs, not for the
# whole package (a command that needs none of the others does not load them).
if TYPE_CHECKING:
    from .flow import Ctx


def _ctx(command: str) -> Ctx:
    from .git import Git
    from .log import Tracer
    from .config import load
    from .flow import Ctx
    git = Git.discover(Path.cwd())
    cfg = load(git.root)
    git.remote = cfg.remote
    return Ctx(cfg=cfg, git=git, tracer=Tracer(git.git_dir(), command))


def _split_refs(value: str | None) -> list[str]:
    from . import commits
    return [r.strip() for r in (value or "").split(",") if r.strip() and r.strip().lower() != commits.NO_REFS]


def _text(value: str | None, file: str | None, name: str) -> str:
    if file:
        return Path(file).read_text(encoding="utf-8")
    if value:
        return value
    raise MthError(f"Falta --{name} o --{name}-file.")


def _cmd_check_msg(args: argparse.Namespace) -> int:
    from . import commitcheck
    return commitcheck.check_file(args.file)


def _cmd_trace(args: argparse.Namespace) -> int:
    from . import flow
    ctx = _ctx("trace")
    checker, limit_result = flow.trace_checker(ctx), flow.line_limits(ctx)
    findings, legacy = flow.run_trace(ctx, checker, limit_result)
    for f in findings:
        print(f"✗ {f}")
    say("✓ Trazabilidad OK" if not findings else f"{len(findings)} hallazgos")
    if legacy:
        say(flow.legacy_summary(ctx, legacy))
        for f in legacy if args.legacy else []:
            print(f"⚠ {f}")
    single = flow.single_test_notes(checker)
    if single:
        say(f"⚠ {len(single)} criterios con un único test: mth trace --single los lista")
        for f in single if args.single else []:
            print(f"⚠ {f}")
    long_files = flow.limit_notes(limit_result)
    if long_files:
        say(f"⚠ {len(long_files)} ficheros por encima del límite de líneas: mth trace --limits los lista")
        for f in long_files if args.limits else []:
            print(f"⚠ {f}")
    return EXIT_ERROR if findings else 0


def _cmd_changes(args: argparse.Namespace) -> int:
    from . import branches, changelog
    ctx = _ctx("changes")
    folder = ctx.path("changes")
    if args.action == "new":
        info = branches.parse(ctx.git.current_branch(), ctx.cfg)
        if info is None or info.is_child:
            raise MthError("El fragmento pertenece a una rama de trabajo de primer nivel.")
        path = folder / branches.fragment_name(info)
        if path.exists():
            raise MthError(f"{path.name} ya existe.")
        folder.mkdir(parents=True, exist_ok=True)
        path.write_text(changelog.template(info.kind, _split_refs(args.refs), ctx.cfg.vocab), encoding="utf-8")
        say(f"✓ {path.relative_to(ctx.root)}")
        return 0
    fragments = changelog.load_all(folder)
    registry = ctx.registry()
    errors = [e for f in fragments for e in changelog.validate(f, registry, False, ctx.cfg.vocab)]
    for e in errors:
        print(f"✗ {e}")
    if args.action == "preview" and fragments and not errors:
        version = changelog.next_version(ctx.git.latest_version(ctx.cfg.tag_prefix), changelog.highest_bump(fragments))
        print(changelog.render(version, fragments, vocab=ctx.cfg.vocab))
    say(f"{len(fragments)} fragmentos, {len(errors)} errores")
    return EXIT_ERROR if errors else 0


def _cmd_review(args: argparse.Namespace) -> int:
    from . import branches, review
    from .flow import branch_fingerprint, branch_grouping_warnings, required_reviewers
    ctx = _ctx("review")
    from . import ready
    branch, tree = ctx.git.current_branch(), ready.tree(ctx.git)  # a review is of the working tree (SPEC-0038)
    agents = ctx.cfg["review"]["agents"]
    if args.action == "record":
        if args.agent not in agents:
            raise MthError(f"'{args.agent}' no está en review.agents ({', '.join(agents) or 'vacío'}).")
        try:
            if args.tree != tree:  # SPEC-0038/FM-06: what is approved is what the reviewer saw
                raise review.ReviewError("rejected", "Falta --tree o el árbol ha cambiado desde que se lanzó el revisor.",
                                         hint="Anota el árbol de `mth review status` antes de lanzar el revisor y pásalo; "
                                              "si has editado algo, vuelve a revisar.")
            if not args.report:
                raise review.ReviewError("rejected", "Falta --report <fichero>.",
                                         hint="Guarda el informe literal del revisor en .work/tmp/ y pásalo.")
            parsed = branches.parse(branch, ctx.cfg)
            fingerprint, why = branch_fingerprint(ctx, parsed, tree) if parsed else (None, None)
            if why:
                warn(f"No se puede calcular la huella de lo que aporta la rama: {why}. Esta revisión no se reutilizará.")
                ctx.tracer.event("review.fingerprint_unavailable", branch=branch, sha=tree, reason=why)
            entry = review.record_report(ctx.git.git_dir(), ctx.root, ctx.root / ".work" / "reviews", branch, tree,
                                         args.agent, Path(args.report), args.summary, fingerprint)
        except MthError as exc:
            ctx.tracer.event("review.not_recorded", branch=branch, sha=tree, agent=args.agent,
                             stage=getattr(exc, "stage", "unknown"), error=exc.message,
                             orphan=str(getattr(exc, "archived", None) or "") or None)
            raise
        ctx.tracer.event("review.failed" if entry["status"] == "failed" else "review.record", branch=branch, sha=tree, agent=args.agent, status=entry["status"],
                         blocking=entry.get("blocking"), attempts=entry["attempts"],
                         reason=entry.get("reason"), failures=entry.get("failures"),
                         previous_status=entry.get("previous_status"))
        if entry["status"] == "failed":
            stop = entry["failures"] >= 2
            raise MthError(
                f"Revisión de {args.agent} fallida (intento {entry['attempts']}, fallo {entry['failures']}): {entry['reason']}. "
                "No aprueba nada.",
                hint=("Segundo fallo: detente y avisa (PRINCIPLES §11); revisa el prompt del revisor."
                      if stop else
                      "Pide UNA corrección al mismo agente con SendMessage (mismo contexto), indicándole "
                      "este motivo, y registra de nuevo. No lances otro agente desde cero."))
        say(f"✓ Revisión de {args.agent} registrada para {tree[:8]} ({entry['blocking']} bloqueantes, "
            f"intento {entry['attempts']})")
        return 0
    info = branches.parse(branch, ctx.cfg)
    needed = required_reviewers(ctx, info, tree) if info else []
    fingerprint, why = branch_fingerprint(ctx, info, tree) if info and needed else (None, None)
    found = review.resolve(ctx.git.git_dir(), branch, tree, needed, fingerprint)
    if needed and why:
        warn(f"No se reutiliza ninguna revisión anterior: {why}")
    if not needed:
        say("No se requiere revisión para esta rama (tipo o ningún revisor aplica).")
    if needed:
        print(f"Árbol a revisar: {tree}")  # to pass to `review record --tree` once the reviewer has seen it
    for agent in needed:
        r = found.get(agent)
        approved, state = review.describe(r)
        print(f"{'✓' if approved else '✗'} {agent}: {state}")
    skipped = [a for a in agents if a not in needed]
    if needed and skipped:
        say(f"No aplican a estos cambios: {', '.join(skipped)}")
    for line in branch_grouping_warnings(ctx, info) if info else []:  # SPEC-0035/AC-11
        warn(line)
    return 0


def _spec_text(ctx: Ctx, spec_id: str) -> tuple[str, str]:
    """Relative path and text of the spec that defines ``spec_id``."""
    registry = ctx.registry()
    spec_kind = ctx.cfg["trace"]["spec_kind"]
    places = registry.definitions.get(spec_id)
    if registry.kind_of(spec_id) != spec_kind or not places:
        raise MthError(f"{spec_id} no es una spec definida.", hint="Comprueba el ID con mth trace.")
    rel = places[0][0]
    return rel, (ctx.root / rel).read_text(encoding="utf-8")


_MODEL_ARG = re.compile(r"^(T-\d{2})=([a-z]+)$")


def _plan_tasks(ctx: Ctx, spec_id: str) -> tuple[str, list[plan.Task]]:
    """Valid tasks of the spec's plan; prints every problem and fails when there are any."""
    from . import plan
    rel, text = _spec_text(ctx, spec_id)
    vocab = ctx.cfg.vocab
    if not plan.has_plan(text, vocab):
        raise MthError(f"{spec_id} no tiene sección '## {vocab.plan_section}'.",
                       hint="El reparto va en el plan de la rama: `mth plan check PLAN-NNNN` (skill mth-develop).")
    tasks, problems = plan.check(text, ctx.cfg["models"]["ladder"], vocab)
    for p in problems:
        print(f"✗ {rel}:{p.line}: {p.message}")
    if problems:
        raise MthError(f"{len(problems)} errores en el plan de {spec_id}.")
    return rel, tasks


def _branch_tasks(ctx: Ctx, ident: str | None) -> tuple[str, str, list[plan.Task]]:
    """The tasks of the branch plan of the current branch (SPEC-0037).

    Returns:
        The key its waves are recorded under, its ``PLAN-NNNN`` and the tasks.

    Raises:
        MthError: The branch has no branch plan, ``ident`` is another plan, or the tasks are not usable.
    """
    from . import branches, plangates, planflow
    branch = ctx.git.current_branch()
    info = branches.parse(branch, ctx.cfg)
    with plangates.traced(ctx, branch, "plan"):
        found = plangates.branch_plan(ctx, info, branch) if info else None
        if found is None:
            raise MthError(f"La rama {branch} no tiene un plan de rama en curso con tareas.",
                           hint="Con una spec antigua: `mth plan check SPEC-NNNN`.")
        path, text = found
        key, own = planflow.wave_key(path, info.is_child)
        if ident and ident != own:
            raise MthError(f"{ident} no es el plan de la rama {branch} ({own}).")
        tasks, problems = planflow.branch_tasks(text, ctx.cfg["models"]["ladder"])
        for p in problems:
            print(f"✗ {path.relative_to(ctx.root)}:{p.line}: {p.message}")
        if problems:
            raise MthError(f"{len(problems)} errores en las tareas de {path.name}.")
    return key, own, tasks


def _model_overrides(values: list[str] | None, wave_tasks: set[str], ladder: list[str]) -> dict[str, str]:
    """Parse ``--model T-NN=<alias>``; any invalid value aborts before verifying (SPEC-0002)."""
    out: dict[str, str] = {}
    for value in values or []:
        m = _MODEL_ARG.match(value)
        if not m:
            raise MthError(f"--model mal formado: '{value}'.", hint="Formato: --model T-NN=<alias>.")
        task, model = m.groups()
        if model not in ladder:
            raise MthError(f"--model {value}: '{model}' no está en models.ladder ({', '.join(ladder)}).")
        if task not in wave_tasks:
            raise MthError(f"--model {value}: {task} no pertenece a la oleada.")
        out[task] = model
    return out


def _cmd_plan_stats(ctx: Ctx, spec: str | None) -> int:
    from . import plan
    path = ctx.git.git_dir() / "mth" / "trace.jsonl"
    if not path.is_file():
        say("No hay datos: la traza aún no registra tareas verificadas.")
        return 0
    with path.open(encoding="utf-8", errors="replace") as fh:
        rows, unreadable = plan.stats(fh.readlines(), spec)
    if unreadable:
        warn(f"{unreadable} líneas ilegibles de la traza ignoradas")
    if not rows:
        say("No hay datos: la traza no registra tareas verificadas" + (f" de {spec}." if spec else "."))
        return 0
    order = {m: i for i, m in enumerate(ctx.cfg["models"]["ladder"])}
    rows.sort(key=lambda r: (order.get(r.model, len(order)), r.model))
    print(f"{'Modelo':<8} {'Intentos':>8} {'ok':>4} {'Fallidos':>8} {'% ok':>6}")
    for r in rows:
        print(f"{r.model:<8} {r.attempts:>8} {r.ok:>4} {r.failed:>8} {r.ok_rate:>5.0f}%")
    return 0


AGREED_ACTIONS = ("new", "child", "agree", "list", "show", "done", "goals", "pause", "resume")  # SPEC-0023: plans agreed with the person


def _plan_list(ctx: Ctx) -> int:
    from . import flow, plans
    found, broken = plans.listing(flow.plans_dir(ctx))
    for p in found:
        print(f"{p.ident} · {p.state} · {p.title}" + (f" · {', '.join(p.branches)}" if p.branches else ""))
    for path in broken:
        warn(f"{path.name}: ilegible o sin el formato de un plan")
    if not found and not broken:
        say("No hay planes en .work/plans/.")
    return 0


def _plan_new(ctx: Ctx, slug: str, title: str | None, single: bool) -> int:
    from . import flow, planflow, plans
    template = planflow.SINGLE_TEMPLATE if single else planflow.GENERAL_TEMPLATE
    path = plans.create(flow.plans_dir(ctx), slug, title or slug.replace("-", " ").capitalize(), template=template)
    say(f"✓ Plan creado: {path.relative_to(ctx.root)} (en borrador; redáctalo con la skill mth-plan)")
    return 0


def _plan_transition(ctx: Ctx, ident: str, state: str) -> int:
    from . import flow, plans
    plan = plans.transition(plans.find(flow.plans_dir(ctx), ident), state)
    ctx.tracer.event("plan.transition", plan=plan.ident, state=plan.state)
    say(f"✓ {plan.ident} pasa a «{plan.state}»")
    return 0


def _plan_goals(ctx: Ctx) -> int:
    """Run the checks of the plan of the current branch (SPEC-0040)."""
    from . import branches, plangates
    branch = ctx.git.current_branch()
    info = branches.parse(branch, ctx.cfg)
    found = plangates.branch_plan(ctx, info, branch) if info else None
    if found is None:
        raise MthError(f"La rama {branch} no tiene un plan de rama en curso con objetivos.")
    results = plangates.run_goals(ctx, found[0], found[1], branch)
    for ident, goal, why in results:
        say(f"✓ {ident} {goal}" if why is None else f"✗ {ident} {goal}: {why}")
    return 1 if any(why for _, _, why in results) else 0


def _cmd_agreed_plan(ctx: Ctx, args: argparse.Namespace) -> int:
    """The actions of SPEC-0023; ``args.target`` is the slug of ``new`` or the PLAN-NNNN of the others."""
    from . import flow, plans
    action = args.action
    if action == "list":
        return _plan_list(ctx)
    if action == "goals":
        return _plan_goals(ctx)
    if not args.target:
        raise MthError(f"plan {action} necesita {'el slug' if action == 'new' else 'el ID del plan (PLAN-NNNN)'}.")
    if action == "new":
        return _plan_new(ctx, args.target, args.title, args.single)
    if action == "child":
        from . import planflow
        if not args.task:
            raise MthError("plan child necesita la rama hija (<tipo>-<slug>).")
        path = planflow.create_child(plans.find(flow.plans_dir(ctx), args.target), args.task)
        say(f"✓ Plan de rama creado: {path.relative_to(ctx.root)}")
        return 0
    if action == "show":
        print(plans.raw(plans.find(flow.plans_dir(ctx), args.target)), end="")
        return 0
    if action in ("pause", "resume"):
        path = plans.find(flow.plans_dir(ctx), args.target)
        plan = plans.pause(path, args.reason or "", args.task or "") if action == "pause" else plans.resume(path)
        ctx.tracer.event(f"plan.{action}", plan=plan.ident, reason=args.reason)
        say(f"✓ {plan.ident} " + (f"en pausa: {plan.paused}" if plan.paused else "reanudado"))
        return 0
    if action == "agree":
        return _plan_transition(ctx, args.target, "acordado")
    return _plan_transition(ctx, args.target, "abandonado" if args.abandon else "ejecutado")


def _cmd_plan(args: argparse.Namespace) -> int:
    from . import flow, plan
    ctx = _ctx("plan")
    if args.action in AGREED_ACTIONS:
        return _cmd_agreed_plan(ctx, args)
    models = ctx.cfg["models"]
    if args.action == "stats":
        if args.target:
            raise MthError("plan stats no admite una spec posicional.", hint="Usa --spec PLAN-NNNN (o SPEC-NNNN).")
        return _cmd_plan_stats(ctx, args.only_spec)
    if args.target and not args.target.startswith("PLAN-"):  # specs of before the two levels (SPEC-0001)
        key = shown = args.target
        _, tasks = _plan_tasks(ctx, key)
    else:
        key, shown, tasks = _branch_tasks(ctx, args.target)
    if args.action == "check":
        by_wave = plan.waves(tasks)
        say(f"✓ Plan de {key} válido: {len(tasks)} tareas en {len(by_wave)} oleadas")
        for wave, items in by_wave.items():
            print(f"  Oleada {wave}: " + ", ".join(f"{t.id} ({t.effective_model(models['task'])})" for t in items))
        return 0
    if args.action == "model":
        task = next((t for t in tasks if t.id == args.task), None)
        if task is None:
            raise MthError(f"{args.task or '(sin tarea)'} no es una tarea del plan de {key}.")
        model = task.effective_model(models["task"])
        print(plan.next_model(models["ladder"], model) if args.retry else model)
        return 0
    if args.action == "begin":
        return _plan_begin(ctx, args, tasks, key, shown)
    if args.wave is None or not args.manifest:
        raise MthError("plan verify necesita --wave y al menos un --manifest.")
    in_wave = {t.id: t for t in tasks if t.wave == args.wave}
    overrides = _model_overrides(args.model, set(in_wave), models["ladder"])
    manifests, errors = [], []
    for source in args.manifest:
        m, errs = plan.load_manifest(Path(source))
        errors += errs
        if m is not None:
            manifests.append(m)
    differing = ctx.git.worktree_changes()
    begin_hint = f"Regenérala con `mth plan begin {shown} --wave {args.wave}`."
    baseline = plan.load_baseline(plan.baseline_path(flow.plans_dir(ctx), key, args.wave), begin_hint)
    if baseline is None:
        warn(f"Sin línea base de la oleada {args.wave}: se verifica contra HEAD (`mth plan begin {shown} --wave {args.wave}` la crea).")
        changed = differing
    else:
        changed = plan.changed_since(baseline, ctx.root, differing)
    result = plan.verify_wave(tasks, args.wave, manifests, changed)
    errors += result.errors
    for task_id, (outcome, digest) in sorted(result.outcomes.items()):
        model = overrides.get(task_id) or in_wave[task_id].effective_model(models["task"])
        ctx.tracer.event("plan.task", spec=key, task=task_id, wave=args.wave, model=model,
                         result=outcome, manifest=digest)
    for w in result.warnings:
        warn(w)
    for e in errors:
        print(f"✗ {e}")
    ctx.tracer.event("plan.verify", spec=key, wave=args.wave, errors=len(errors), warnings=len(result.warnings))
    if errors:
        say(f"Oleada {args.wave} de {key} rechazada: {len(errors)} errores")
        return EXIT_ERROR
    suffix = f" ({len(result.warnings)} desvíos por resolver)" if result.warnings else ""
    say(f"✓ Oleada {args.wave} de {key} verificada{suffix}")
    return 0


def _plan_begin(ctx: Ctx, args: argparse.Namespace, tasks: list[plan.Task], key: str, shown: str) -> int:
    """``mth plan begin``: record what already differs from HEAD so a wave is verified without a commit before it."""
    from . import flow, plan
    if args.wave is None or not any(t.wave == args.wave for t in tasks):
        raise MthError(f"plan begin necesita --wave con una oleada del plan de {key}.",
                       hint=f"Oleadas: {', '.join(str(w) for w in plan.waves(tasks))}.")
    count = plan.save_baseline(plan.baseline_path(flow.plans_dir(ctx), key, args.wave),
                               ctx.root, ctx.git.worktree_changes())
    say(f"✓ Línea base de la oleada {args.wave} de {key}: {count} ficheros ya modificados")
    return 0


def _cmd_models(_: argparse.Namespace) -> int:
    models = _ctx("models").cfg["models"]
    print(f"Escalera de reintento: {' → '.join(models['ladder'])}")
    for role, label in (("task", "Tareas del plan sin modelo"), ("review", "Revisores"),
                        ("documenter", "Documentador")):
        print(f"{label}: {models[role]}")
    for agent, alias in models["reviewers"].items():
        print(f"  {agent}: {alias}")
    print("Planificador: opus (fijo)")
    return 0


def _cmd_tools(args: argparse.Namespace) -> int:
    """``mth tools``: list the managed tools, install one on explicit request, or prune the cache (SPEC-0025)."""
    from . import tools
    manifest = tools.load_manifest()
    if args.action != "install" and (args.tool or args.force):
        raise MthError("Solo `mth tools install` admite una herramienta y --force.")
    if args.action == "install":
        if not args.tool:
            raise MthError("mth tools install necesita la herramienta.", hint=f"Disponibles: {', '.join(manifest)}.")
        tool = tools.tool_named(args.tool, manifest)
        status = tools.install(tool, force=args.force)
        say(f"✓ {tool.name} {tool.version} {status}: {tools.managed_path(tool, tools.cache_root())}")
    elif args.action == "prune":
        removed = tools.prune(manifest)
        for path in removed:
            say(f"· borrado {path}")
        say(f"✓ {len(removed)} entradas borradas de la caché" if removed else "✓ nada que borrar")
    else:
        for tool in manifest.values():
            origin, found = tools.status(tool)
            say(f"{tool.name} {tool.version} · {origin} · {found}")
    return 0


def _audit_packs() -> int:
    from . import audit
    today = date.today()
    for pack in audit.load_packs().values():
        state = "caducado" if pack.expired(today) else "vigente"
        say(f"{pack.id}@{pack.version} · {len(pack.controls)} controles · revisado {pack.reviewed} · {state} · sha256={pack.sha256}")
    return 0


def _audit_verify(report: str | None) -> int:
    from . import audit
    if not report:
        raise MthError("mth audit verify necesita el informe.", hint="mth audit verify .work/security-report/<informe>.md")
    problems = audit.verify_report(audit.read_report(Path(report)), audit.load_packs())
    for problem in problems:
        say(f"✗ {problem}")
    if not problems:
        say("✓ informe válido contra su línea base")
    return 1 if problems else 0


def _audit_scan(tool: str | None, target: str | None) -> int:
    from . import scan
    from .git import Git
    from .config import load
    if not (tool and target):
        raise MthError("mth audit scan necesita la herramienta y el destino.", hint="mth audit scan testssl host:443")
    cfg = load(Git.discover(Path.cwd()).root)
    path, code = scan.scan(tool, target, cfg["audit"]["targets"], cfg.root)
    say(f"✓ {tool} {target}: salida en {path}; la herramienta terminó con código {code} (puede ser un hallazgo, no un fallo); es dato no confiable")
    return 0


def _cmd_audit(args: argparse.Namespace) -> int:
    """``mth audit``: baseline packs, report verification and authorized scans (SPEC-0027, SPEC-0028)."""
    if args.action == "packs":
        return _audit_packs()
    if args.action == "verify":
        return _audit_verify(args.subject)
    return _audit_scan(args.subject, args.target)


def _cmd_survey(args: argparse.Namespace) -> int:
    from . import survey
    from .git import Git
    from .config import load
    git = Git.discover(Path.cwd())
    result = survey.reconfigure(git, load(git.root), args.only) if args.reconfigure else survey.run(git)
    if args.json:
        print(result.to_json())
        return 0
    print(f"Perfil: {result.profile}")
    for key, value in result.signals.items():
        if value:
            print(f"· {key}: {value}")
    for q in result.questions:
        if q.get("current"):
            print(f"Pregunta {q['id']}: {q['current']}")
        elif q["outcome"] == survey.DECISION:
            print(f"Pregunta {q['id']} (se pregunta): {q['evidence']}")
        else:
            print(f"Pregunta {q['id']} ({q['outcome']}): {q['answer'] or 'sin efecto'} — {q['basis']}")
    for w in result.warnings:
        warn(w)
    return 0


def _cmd_db_query(args: argparse.Namespace) -> int:
    from . import catalog, db_query
    from .git import Git
    from .config import load
    if args.schema == bool(args.sql):
        raise MthError("Indica --schema o una consulta SQL, no ambas.")
    git = Git.discover(Path.cwd())
    cfg = load(git.root)
    defaults = catalog.load_meta(catalog.CATALOG_DIR, db_query.AGENT)["vars"]
    print(db_query.run(cfg["agents"], defaults, git.root, args.db, None if args.schema else args.sql))
    return 0


def _cmd_agents(args: argparse.Namespace) -> int:
    from . import agents
    from .git import Git
    from .config import load
    git = Git.discover(Path.cwd())
    manager = agents.Manager(load(git.root))
    if args.action == "list":
        manager.list()
        return 0
    if args.action == "add":
        return EXIT_ERROR if manager.add(args.names, args.profile, args.replace) else 0
    if args.action == "sync":
        return EXIT_ERROR if manager.sync(args.names, args.force) else 0
    if args.action == "diff":
        print(manager.diff(args.name), end="")
        return 0
    manager.remove(args.name)
    return 0


def _cmd_smoke(args: argparse.Namespace) -> int:
    from .git import Git
    from . import smoke  # lazy: it builds on agents and setup
    git = Git.discover(Path.cwd())
    try:
        result = smoke.smoke(git, args.claude, args.model, args.timeout)
    except MthError as exc:  # the test could not be prepared: neither a verdict nor "inconclusive"
        warn(exc.message + (f"\n  → {exc.hint}" if exc.hint else ""))
        return smoke.NOT_RUN
    say(result.summary)
    for line in result.details:
        say(f"  {line}")
    if result.recorded:
        say(f"  Registrado en {smoke.RECORD}: mth session y mth doctor avisarán si Claude Code cambia.")
    return result.outcome


def _cmd_status(_: argparse.Namespace) -> int:
    from . import session
    for line in session._state(Path.cwd()):
        print(line)
    return 0


def _parser() -> argparse.ArgumentParser:
    from . import commits
    p = argparse.ArgumentParser(prog="mth", description="claude-methodology")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("init", help="adopta la metodología en el repo actual")
    s.add_argument("--marketplace-repo", help="owner/repo del marketplace claude-methodology")
    s.add_argument("--github", action="store_true", help="aplica ajustes de merge y ruleset en GitHub")
    mode = s.add_mutually_exclusive_group()
    mode.add_argument("--config", help="configuración preparada (fuera del repo) en lugar de la plantilla")
    mode.add_argument("--answers", help="respuestas de la entrevista de adopción (JSON, skill mth-init)")
    mode.add_argument("--decline", action="store_true", help="desactiva el plugin en este repo (no versionado)")
    s.add_argument("--plan", action="store_true", help="con --answers: muestra el plan de adopción sin escribir nada")
    s = sub.add_parser("survey", help="inventario del repo antes de adoptar (solo lectura)")
    s.add_argument("--json", action="store_true", help="salida en JSON para la skill mth-init")
    s.add_argument("--reconfigure", action="store_true", help="inventario de un repo adoptado (skill mth-reconfigure)")
    s.add_argument("--only", help="preguntas o bloques separados por comas (con --reconfigure)")
    s = sub.add_parser("update", help="aplica en una rama las brechas automáticas con el plugin instalado (skill mth-update)")
    s.add_argument("--plan", action="store_true", help="lista las brechas sin escribir nada")
    s.add_argument("--json", action="store_true", help="con --plan: salida JSON")
    s = sub.add_parser("reconfigure", help="aplica las respuestas de una reestructuración en una rama")
    s.add_argument("--answers", required=True, help="respuestas de la reestructuración (JSON, skill mth-reconfigure)")
    s.add_argument("--only", help="las mismas preguntas o bloques que en mth survey --reconfigure")
    sub.add_parser("doctor", help="comprueba la adopción")
    s = sub.add_parser("smoke", help="prueba con Claude Code real que el guard de los agentes bloquea")
    s.add_argument("--claude", help="ruta de la CLI de Claude Code (por defecto MTH_CLAUDE, CLAUDE_CODE_EXECPATH o el PATH)")
    s.add_argument("--model", default="haiku", help="modelo barato de la prueba (por defecto haiku)")
    s.add_argument("--timeout", type=float, default=180.0, help="plazo en segundos (por defecto 180)")
    s = sub.add_parser("github", help="aplica ajustes de merge y ruleset en GitHub", allow_abbrev=False)
    s.add_argument("--unprotect-development", action="store_true",
                   help="retira la protección de development del ruleset (pide confirmación a la persona)")

    s = sub.add_parser("doc", help="crea una spec o un ADR")
    s.add_argument("kind", choices=["spec", "adr"])
    s.add_argument("--title", required=True)
    s.add_argument("--category")

    s = sub.add_parser("branch", help="inicia una rama de trabajo")
    s.add_argument("kind")
    s.add_argument("slug")
    s.add_argument("--child", action="store_true", help="rama hija de la rama actual")
    s.add_argument("--spec", help="ID de la spec que motiva la rama")
    s.add_argument("--plan", help="PLAN-NNNN acordado de la rama (obligatorio en los tipos de plans.required_for)")

    s = sub.add_parser("commit", help="commit con mensaje validado")
    s.add_argument("--groups", action="store_true",
                   help="propone cómo agrupar lo pendiente en commits (solo lee; no hace commits)")
    s.add_argument("--type", choices=commits.TYPES)
    s.add_argument("--scope")
    s.add_argument("--summary")
    s.add_argument("--body")
    s.add_argument("--body-file")
    s.add_argument("--refs", help="IDs separados por comas (o n/a)")
    s.add_argument("--breaking", help="descripción del cambio incompatible")

    s = sub.add_parser("check-msg", help="valida un mensaje (hook commit-msg)")
    s.add_argument("file")
    s = sub.add_parser("trace", help="comprueba referencias, enlaces y criterios de aceptación")
    s.add_argument("--legacy", action="store_true", help="lista también los hallazgos en contenido legado")
    s.add_argument("--single", action="store_true", help="lista los criterios de aceptación con un único test")
    s.add_argument("--limits", action="store_true", help="lista los ficheros por encima del límite de líneas")

    s = sub.add_parser("secrets", help="busca secretos en la rama o en el historial (gitleaks)")
    s.add_argument("--history", action="store_true", help="escanea todo el historial")
    s.add_argument("--accept", action="store_true", help="con --history: acepta los hallazgos actuales como línea base")
    s.add_argument("--staged", action="store_true", help="escanea solo lo preparado para el commit (lo usa el hook pre-commit)")

    s = sub.add_parser("tools", help="herramientas externas gestionadas (gitleaks…): lista, instala o limpia la caché")
    s.add_argument("action", nargs="?", choices=["list", "install", "prune"], default="list")
    s.add_argument("tool", nargs="?", help="con install: la herramienta del manifiesto")
    s.add_argument("--force", action="store_true", help="con install: reinstala aunque ya esté instalada")

    s = sub.add_parser("audit", help="packs de línea base, verificación de informes y escaneos autorizados del auditor")
    s.add_argument("action", choices=["packs", "verify", "scan"])
    s.add_argument("subject", nargs="?", help="con verify: el informe; con scan: la herramienta (testssl, ssh-audit)")
    s.add_argument("target", nargs="?", help="con scan: el destino, que debe estar en audit.targets")

    s = sub.add_parser("changes", help="fragmentos de changelog")
    s.add_argument("action", choices=["new", "check", "preview"])
    s.add_argument("--refs")

    s = sub.add_parser("review", help="registra o consulta revisiones del HEAD")
    s.add_argument("action", choices=["record", "status"])
    s.add_argument("agent", nargs="?")
    s.add_argument("--report", help="informe literal del revisor (sección HALLAZGOS y última línea 'BLOQUEANTES: <n>'); mth cuenta los bloqueantes")
    s.add_argument("--summary", default="")
    s.add_argument("--tree", help="record: el árbol que vio el revisor (`mth review status` lo muestra)")

    s = sub.add_parser("plan", help="plan de trabajo: validar, empezar y verificar una oleada, modelo de una tarea, métricas")
    s.add_argument("action", choices=["check", "begin", "verify", "model", "stats", *AGREED_ACTIONS])
    s.add_argument("target", nargs="?", help="check|model|begin|verify: PLAN-NNNN de la rama actual (o una SPEC-NNNN antigua); en new el slug y en el resto el PLAN-NNNN")
    s.add_argument("task", nargs="?", help="ID de la tarea (plan model), rama hija (plan child) o explicación (plan pause)")
    s.add_argument("--wave", type=int, help="oleada a verificar")
    s.add_argument("--manifest", action="append", help="manifiesto JSON de una tarea (repetible)")
    s.add_argument("--model", action="append", help="modelo usado en una tarea: T-NN=<alias> (repetible)")
    s.add_argument("--retry", action="store_true", help="plan model: modelo del reintento")
    s.add_argument("--spec", dest="only_spec", help="plan stats: solo esta SPEC-NNNN o PLAN-NNNN")
    s.add_argument("--title", help="plan new: título del plan (por defecto, el slug)")
    s.add_argument("--abandon", action="store_true", help="plan done: marca el plan como abandonado")
    s.add_argument("--reason", help="plan pause: contradiccion, fallos, irreversible, cambio-de-plan o persona")
    s.add_argument("--single", action="store_true", help="plan new: plan de una rama suelta (fix, hotfix)")
    sub.add_parser("models", help="escalera de modelos y nivel de cada rol")
    s = sub.add_parser("principles", help="las reglas de criterio de una fase del trabajo (--list: las fases)")
    s.add_argument("phases", nargs="*", help="fases: nucleo, planificar, implementar, testear, documentar, git, revisar o cerrar")
    s.add_argument("--list", action="store_true", dest="list_phases", help="muestra las fases con sus secciones")

    sub.add_parser("sync", help="integra la rama destino en la actual (merge)")
    sub.add_parser("ready", help="verifica el árbol de trabajo (revisión, tests, trazabilidad, secretos) antes de commitear")
    s = sub.add_parser("integrate", help="integra la rama actual en su destino con un merge commit")
    s.add_argument("--title", required=True, help="cabecera Conventional Commits en inglés")
    s.add_argument("--summary")
    s.add_argument("--summary-file")
    s = sub.add_parser("release", help="publica development como nueva versión")
    s.add_argument("--plan", action="store_true", help="solo decide si publicar y con qué nivel (no escribe nada)")
    s.add_argument("--allow-major", action="store_true", help="permite publicar 1.0.0 (decisión de la persona)")
    s = sub.add_parser("hotfix", help="cierra una rama hotfix")
    s.add_argument("action", choices=["finish"])
    sub.add_parser("status", help="posición de la rama actual en el flujo")
    sub.add_parser("guard", help="hook PreToolUse (stdin JSON)")
    sub.add_parser("stop", help="hook Stop (stdin JSON)")
    sub.add_parser("agent-guard", help="guard de los agentes del catálogo (stdin JSON; falla cerrado)")
    s = sub.add_parser("agents", help="agentes del catálogo: list, add, sync, diff, remove")
    actions = s.add_subparsers(dest="action", required=True)
    actions.add_parser("list", help="agentes del catálogo y su estado en el repo")
    a = actions.add_parser("add", help="renderiza e instala agentes")
    a.add_argument("names", nargs="*")
    a.add_argument("--profile", help="instala los agentes de un perfil (base, opcional, autonomo)")
    a.add_argument("--replace", action="store_true", help="sustituye un agente del repo sin cabecera del catálogo")
    a = actions.add_parser("sync", help="vuelve a renderizar los agentes instalados conservando su sección local")
    a.add_argument("names", nargs="*")
    a.add_argument("--force", action="store_true", help="sobrescribe ediciones manuales de la parte generada")
    a = actions.add_parser("diff", help="diferencias entre lo instalado y lo que se renderizaría hoy")
    a.add_argument("name")
    a = actions.add_parser("remove", help="desinstala un agente del catálogo")
    a.add_argument("name")
    s = sub.add_parser("db-query", help="consulta SQLite de solo lectura sobre [agents.lector-estado].databases")
    s.add_argument("--db", required=True, help="alias declarado de la base")
    s.add_argument("--schema", action="store_true", help="lista tablas y vistas con su SQL")
    s.add_argument("sql", nargs="?", help="una única sentencia de lectura")
    sub.add_parser("session", help="hook SessionStart")
    return p


def _dispatch(args: argparse.Namespace) -> int:
    c = args.command
    if c == "guard":
        from . import guard
        return guard.main(sys.stdin.read())
    if c == "stop":
        from . import stopgate
        return stopgate.main(sys.stdin.read())
    if c == "agent-guard":  # SPEC-0012: its own entry point, fails closed
        from . import agent_guard
        return agent_guard.main(sys.stdin.read())
    if c == "session":
        from . import session
        return session.main()
    if c == "init":
        from . import setup
        if args.decline:
            setup.decline(Path.cwd())
        else:
            setup.init(Path.cwd(), args.marketplace_repo, args.github, args.config, args.answers, args.plan)
        return 0
    if c == "survey":
        if args.only and not args.reconfigure:
            raise MthError("--only solo se usa con --reconfigure.")
        return _cmd_survey(args)
    if c == "update":
        if args.json and not args.plan:
            raise MthError("--json solo se usa con --plan.")
        if args.plan:
            from . import update
            update.plan(Path.cwd(), args.json)
        else:
            from . import updating
            updating.apply(Path.cwd())
        return 0
    if c == "reconfigure":
        from . import setup
        setup.reconfigure(Path.cwd(), args.answers, args.only)
        return 0
    if c == "doctor":
        from . import setup
        return EXIT_ERROR if setup.doctor(Path.cwd()) else 0
    if c == "github":
        from . import setup
        ctx = _ctx(c)
        setup.configure_github(ctx.root, ctx.cfg.main, ctx.cfg.development, args.unprotect_development)
        return 0
    if c == "check-msg":
        return _cmd_check_msg(args)
    if c == "trace":
        return _cmd_trace(args)
    if c == "changes":
        return _cmd_changes(args)
    if c == "review":
        if args.action == "record" and not (args.agent and args.summary and args.report):
            raise MthError("review record necesita <agente>, --report y --summary.")
        return _cmd_review(args)
    if c == "plan":
        return _cmd_plan(args)
    if c == "principles":
        from . import principles
        return principles.main(args.phases, args.list_phases)
    if c == "models":
        return _cmd_models(args)
    if c == "status":
        return _cmd_status(args)
    if c == "db-query":
        return _cmd_db_query(args)
    if c == "agents":
        return _cmd_agents(args)
    if c == "smoke":
        return _cmd_smoke(args)
    if c == "tools":
        return _cmd_tools(args)
    if c == "audit":
        return _cmd_audit(args)
    return _flow_command(c, args)


def _flow_command(c: str, args: argparse.Namespace) -> int:
    """The commands that run a step of the work flow (they all build the context first)."""
    from . import flow

    ctx = _ctx(c)
    if c == "secrets":
        flow.scan_secrets(ctx, args.history, args.accept, args.staged)
    elif c == "doc":
        flow.new_doc(ctx, args.kind, args.title, args.category)
    elif c == "branch":
        flow.start(ctx, args.kind, args.slug, args.child, args.spec, args.plan)
    elif c == "commit":
        if args.groups:
            if any((args.type, args.scope, args.summary, args.body, args.body_file, args.refs, args.breaking)):
                raise MthError("--groups no se combina con las opciones de commit: solo propone, no hace commits.")
            flow.show_groups(ctx)
            return 0
        if not args.type or not args.summary:
            raise MthError("mth commit necesita --type y --summary (o --groups para ver cómo agrupar).")
        flow.commit(ctx, args.type, args.scope, args.summary, _text(args.body, args.body_file, "body"),
                    _split_refs(args.refs), args.breaking)
    elif c == "sync":
        flow.sync(ctx)
    elif c == "ready":
        flow.verify(ctx)
    elif c == "integrate":
        flow.integrate(ctx, args.title, _text(args.summary, args.summary_file, "summary"))
    elif c == "release":
        flow.release_plan(ctx, args.allow_major) if args.plan else flow.release(ctx, args.allow_major)
    elif c == "hotfix":
        flow.hotfix_finish(ctx)
    return 0


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    return run_guarded(lambda: _dispatch(args))
