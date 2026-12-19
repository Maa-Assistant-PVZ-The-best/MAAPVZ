"""Read the project's PI v2 task catalog and compile per-task Maa overrides."""
import re
from copy import deepcopy
from dataclasses import dataclass

import jsonc


def merge_nodes(dest, changes):
    # PI options replace fields of a node, including an entire custom_action_param.
    for node, fields in changes.items():
        dest.setdefault(node, {}).update(deepcopy(fields))


def substitute(value, inputs):
    if isinstance(value, dict):
        return {k: substitute(v, inputs) for k, v in value.items()}
    if isinstance(value, list):
        return [substitute(v, inputs) for v in value]
    if isinstance(value, str):
        for key, replacement in inputs.items():
            token = "{" + key + "}"
            if value == token:
                return replacement
            value = value.replace(token, str(replacement))
    return value


@dataclass
class Task:
    name: str
    entry: str
    override: dict


class Catalog:
    def __init__(self, path, settings):
        document = jsonc.loads(path.read_text(encoding="utf-8"))
        if document["interface_version"] != 2:
            raise ValueError("需要 Project Interface v2")
        self.settings = settings
        self.tasks, self.options, self.presets = {}, {}, {}
        self.resources = [path.parent / p for p in document["resource"][0]["path"]]
        self.global_options = list(dict.fromkeys(document.get("global_option", []) +
                                   [n for s in document.get("setting", []) for n in s["option"]]))
        sources = [document] + [jsonc.loads((path.parent / p).read_text(encoding="utf-8"))
                                for p in document.get("import", [])]
        for source in sources:
            self.tasks.update((t["name"], t) for t in source.get("task", []) if t.get("enabled", True))
            self.presets.update((p["name"], p["task"]) for p in source.get("preset", []))
            self.options.update(source.get("option", {}))

    def members(self, name):
        name = self.settings["aliases"].get(name, name)
        if name in self.presets:
            return [t for t in self.presets[name] if t.get("enabled", True)]
        if name in self.settings["shortcuts"]:
            return [{"name": self.settings["shortcuts"][name]["task"]}]
        if name not in self.tasks:
            raise ValueError("未知任务或预设 " + name)
        return [{"name": name}]

    def describe(self, name):
        descriptions = {}
        def visit(n):
            if n not in descriptions:
                definition = descriptions[n] = self.options[n]
                for case in definition.get("cases", []):
                    for child in case.get("option", []):
                        visit(child)
        members = self.members(name)
        for member in members:
            for opt in self.global_options + self.tasks.get(member["name"], {}).get("option", []):
                visit(opt)
        return {"tasks": members, "global": self.global_options,
                "shortcut": self.settings["shortcuts"].get(name), "options": descriptions}

    def compile(self, roots, supplied, override):
        used = set()

        def apply(name, parents):
            if name in parents:
                raise ValueError("嵌套选项循环 " + name)
            definition = self.options[name]
            used.add(name)
            kind = definition.get("type", "select")
            if kind == "input":
                fields = definition["inputs"]
                provided = supplied.get(name, {})
                if not isinstance(provided, dict) and len(fields) == 1:
                    provided = {fields[0]["name"]: provided}
                if not isinstance(provided, dict) or provided.keys() - {f["name"] for f in fields}:
                    raise ValueError("无效输入字段 " + name)
                values = {}
                for field in fields:
                    key = field["name"]
                    raw = str(provided.get(key, field.get("default", "")))
                    if "verify" in field and not re.fullmatch(field["verify"], raw):
                        raise ValueError(f"{name}/{key} 不符合 {field['verify']}")
                    values[key] = int(raw) if field.get("pipeline_type") == "int" else raw
                merge_nodes(override, substitute(definition.get("pipeline_override", {}), values))
                return
            cases = [c["name"] for c in definition["cases"]]
            multi = kind == "checkbox"
            default = definition.get("default_case", [] if multi else cases[0])
            selection = supplied.get(name, default)
            if not multi:
                selection = [selection]
            if not isinstance(selection, list) or any(v not in cases for v in selection):
                raise ValueError(f"{name} 选项无效，可选 {cases}")
            if len(set(selection)) != len(selection) or not (
                definition.get("min_count", 0) <= len(selection) <= definition.get("max_count", len(cases))
            ):
                raise ValueError("选中数量无效 " + name)
            for case in definition["cases"]:
                if case["name"] in selection:
                    merge_nodes(override, case.get("pipeline_override", {}))
                    for child in case.get("option", []):
                        apply(child, parents | {name})
        for root in roots:
            apply(root, set())
        unused = supplied.keys() - used
        if unused:
            raise ValueError("未知或未启用的选项 " + ", ".join(sorted(unused)))

    def plan(self, names, config, jobset=None):
        if isinstance(names, str):
            names = [names]
        members = [(m, self.settings["shortcuts"].get(name, {}))
                   for name in names for m in self.members(name)]
        if not isinstance(config, dict) or not all(isinstance(v, dict) for v in config.values()):
            raise ValueError("global 和 tasks 必须是 JSON 对象")
        task_config = config.get("tasks", {})
        if not all(isinstance(v, dict) for v in task_config.values()):
            raise ValueError("每个任务的设置必须是 JSON 对象")
        if config.keys() - {"global", "tasks"} or task_config.keys() - {m["name"] for m, _ in members}:
            raise ValueError("配置包含未知字段或不属于本次队列的任务")
        endless = self.settings["aliases"]["endless"]
        if jobset is not None and (
            not jobset.strip() or any(c in jobset for c in ("/", "\\", ".."))
            or not any(m["name"] == endless for m, _ in members)
        ):
            raise ValueError("--jobset 需要本地作业集代码及无尽任务")
        plan = []
        for m, shortcut in members:
            title = m["name"]
            spec = self.tasks[title]
            entry = shortcut.get("entry", spec["entry"])
            override = {}
            self.compile(self.global_options, config.get("global", {}), override)
            merge_nodes(override, spec.get("pipeline_override", {}))
            supplied = {**m.get("option", {}), **shortcut.get("options", {}), **task_config.get(title, {})}
            if title == endless and supplied.get("作业集模式") == "使用远程作业集(别用)":
                raise ValueError("上游尚无远程作业集加载器，请选择本地作业集或编辑模式")
            if shortcut and any(supplied[k] != v for k, v in shortcut.get("options", {}).items()
                                if k != "刷取次数"):
                raise ValueError("此快捷入口的关卡和刷取模式固定，其他模式请使用原版任务名")
            if jobset is not None and title == endless:
                if supplied.setdefault("作业集模式", "使用本地作业集") != "使用本地作业集":
                    raise ValueError("--jobset 仅用于本地作业集")
            resume_training = (
                title == endless
                and supplied.get("作业集模式") == "使用本地作业集"
                and supplied.get("无尽模式_重构") == "训练模式"
                and supplied.get("何处开启") == "关内"
            )

            if resume_training:
                supplied.pop("何处开启")

            self.compile(spec.get("option", []), supplied, override)

            if resume_training:
                override.setdefault(
                    "无尽挑战_加载作业集代码", {}
                )["next"] = [
                    "无尽挑战_识别开始战斗"
                ]
            if jobset is not None and title == endless:
                node = override.setdefault("无尽挑战_加载作业集代码", {})
                params = node.setdefault("custom_action_param", {"重置": True})
                params["作业集代码"] = jobset.strip()
            plan.append(Task(title, entry, override))
        return plan
