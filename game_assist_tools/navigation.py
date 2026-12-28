"""定位编辑器。扫描项目节点并生成导航片段，不带参数时打开图形界面。"""

# 模型：GPT-6，思考强度：未知
import argparse
import json
from pathlib import Path
import sys
from urllib.parse import quote
import webbrowser

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agent.jobset.check_graph import PIPE, as_list, load_all

HOME = "定位_在主界面"
WAIT = "定位_全局_等待通讯"
JUMP = "[JumpBack]"
GUIDE = "https://daoyanxiaoz.github.io/Maapvz_User_md/开发文档/开发规范.html#定位编辑器"
EXAMPLE = "导航_庆典礼包"


def scan(base=PIPE):
    problems = []
    nodes = load_all(base, problems)
    for name, (node, path) in nodes.items():
        if not isinstance(node, dict):
            problems.append(f"{path.name} 的节点「{name}」应是对象。")
    if problems:
        raise ValueError("\n".join(problems))
    # 模型：GPT-6，思考强度：未知。菜单直达和备用首页有时直接借用其他节点的识别条件。
    referenced = {
        entry
        for node, _ in nodes.values()
        if node.get("custom_action") == "run_and_back" and isinstance(node.get("any_of"), list)
        for entry in node["any_of"] if isinstance(entry, str)
    }
    positions, steps, waits = [], [], []
    for name, (node, path) in nodes.items():
        parts = path.relative_to(base).parts
        recog = node.get("recognition")
        if isinstance(recog, dict):
            recog = recog.get("type")
        # pos 内也有默认必中的流程控制节点，不能拿来判断当前画面。
        if recog and recog != "DirectHit":
            if "pos" in parts or path.stem.endswith("_pos") or name.startswith("定位_") or name in referenced:
                positions.append(name)
            if name.endswith("等待通讯"):
                waits.append(name)
        action = node.get("action")
        if isinstance(action, dict):
            action = action.get("type")
        if "go_to_where" in parts and action in ("Click", "Swipe") and not node.get("next"):
            steps.append(name)
    return nodes, sorted(positions), sorted(steps), sorted(waits)


# 模型：GPT-6，思考强度：未知。仅提取顺序明确的公共动作。预览和复制始终读取原节点。
def route_steps(node, catalog):
    _, positions, steps, waits = catalog
    origins = node.get("any_of")
    if not isinstance(origins, list) or not origins or any(n not in positions for n in origins):
        return []
    params = node["custom_action_param"]
    overrides = params.get("pipe_over", {})
    current = params.get("run")
    route = []
    while isinstance(overrides, dict) and current in steps and current not in route:
        route.append(current)
        change = overrides.get(current, {})
        if not isinstance(change, dict):
            return []
        # 自重试和通讯等待不属于新任务的动作。分支、私有节点和循环不能压成一条线。
        targets = [n for n in as_list(change.get("next", [])) if n != current and not (
            isinstance(n, str) and n.startswith(JUMP) and n[len(JUMP):] in waits)]
        if not targets:
            return route if all(key in route for key in overrides) else []
        if len(targets) != 1:
            return []
        current = targets[0]
    return []


def generate(catalog, name, via, after, positions=(HOME,), wait=None, strict=False):
    nodes, locations, steps, waits = catalog
    task = name.strip().removeprefix("导航_").strip()
    if not task or not positions or not via or not after:
        raise ValueError("请填写任务名称，并选择起点定位、导航动作和任务后继。")
    title = "导航_" + task
    if title in nodes and nodes[title][0].get("custom_action") != "run_and_back":
        raise ValueError("名称与现有节点冲突，请换一个任务名。")
    for label, values, allowed in (("定位", positions, locations), ("导航动作", via, steps)):
        for value in values:
            if value not in allowed:
                raise ValueError(f"找不到{label}「{value}」，请检查名称或重新扫描。")
    if len(set(via)) != len(via):
        raise ValueError("同一动作重复出现会覆盖前一次的后继，请移除重复项。")
    if wait is None:
        own = task + "_等待通讯"
        wait = own if own in waits else WAIT
    if wait not in waits:
        raise ValueError(f"找不到通讯等待节点「{wait}」。")
    for entry in after:
        target = entry.removeprefix(JUMP).removeprefix("[Anchor]").strip()
        if not target or target in (title, wait) or target.startswith("["):
            raise ValueError("请检查后继的节点名和前缀，避免指向自身或重复等待通讯。")
    jump = JUMP + wait
    params = {"run": via[0]}
    if strict:
        params["strict"] = True
    if len(via) > 1:
        params["pipe_over"] = {a: {"next": [jump, b]} for a, b in zip(via, via[1:])}
    return {title: {
        "recognition": "Or", "any_of": list(positions),
        "action": "Custom", "custom_action": "run_and_back",
        "custom_action_param": params, "next": [jump, *after],
    }}


def render(data, fragment=False):
    output = json.dumps(data, indent=4, ensure_ascii=False)
    return "\n".join(output.split("\n")[1:-1]) if fragment else output


def warnings_for(nodes, data):
    title, node = next(iter(data.items()))
    if title in nodes:
        yield "已有同名导航，请替换原节点，避免重复定义。"
    for entry in node["next"]:
        target = entry.removeprefix(JUMP)
        if not target.startswith("[Anchor]") and target not in nodes:
            yield f"尚未定义后继「{target}」，请在运行前补齐。"


# 模型：GPT-6，思考强度：未知。界面只管理选择顺序，生成和校验与命令行共用。
def desktop():
    import tkinter as tk
    from tkinter import ttk
    from tkinter.scrolledtext import ScrolledText

    root = tk.Tk()
    # 模型：GPT-6，思考强度：未知。教程只在点击时打开，不上传任务名称或节点内容。
    root.title("MaaPVZ · 定位编辑器")
    screen_w, screen_h = root.winfo_screenwidth() - 48, root.winfo_screenheight() - 90
    scale = max(1, root.winfo_fpixels("1i") / 96)
    root.geometry(f"{min(round(1180 * scale), screen_w)}x{min(round(720 * scale), screen_h)}")
    root.minsize(min(round(960 * scale), screen_w), min(round(640 * scale), screen_h))
    root.configure(background="white")
    style = ttk.Style(root)
    style.theme_use("clam")
    font = ("Microsoft YaHei UI", 10)
    root.option_add("*Font", font)
    style.configure(".", background="white", foreground="#19352c", font=font)
    style.configure("Title.TLabel", font=(font[0], 14, "bold"))
    style.configure("Heading.TLabel", font=(font[0], 11, "bold"))
    style.configure("Hint.TLabel", foreground="#526a60")
    style.configure("Guide.TLabel", background="#edf7f1", foreground="#155d3f", padding=(16, 9))
    style.configure("TButton", padding=(9, 5), width=0, bordercolor="#cad8d1", background="white")
    style.map("TButton", background=[("pressed", "#dcece2"), ("active", "#edf7f1")])
    style.configure("Copy.TButton", background="#155d3f", foreground="white", bordercolor="#155d3f")
    style.map("Copy.TButton", background=[("disabled", "#e7ede9"), ("active", "#20734f")])
    style.configure("Toolbutton", anchor="center", padding=(2, 6), background="#f2f5f3")
    style.map("Toolbutton", background=[("selected", "#155d3f"), ("active", "#e2f1e9")],
              foreground=[("selected", "white")])
    # 模型：GPT-6，思考强度：未知。已有导航和草稿共用预览，切换时互不改写。
    root.columnconfigure(1, weight=4, uniform="body")
    root.columnconfigure(2, weight=5, uniform="body")
    root.rowconfigure(2, weight=1)
    library = ttk.Frame(root, padding=(14, 14, 12, 6))
    library.grid(row=2, column=0, sticky="nsew")
    library.columnconfigure(0, weight=1)
    library.rowconfigure(3, weight=1)
    details = ttk.Frame(root, padding=(8, 14, 12, 6))
    left = ttk.Frame(root, padding=(8, 14, 12, 6))
    right = ttk.Frame(root, padding=(7, 14, 14, 6))
    right.grid(row=2, column=2, sticky="nsew")
    left.columnconfigure(1, weight=1)
    left.rowconfigure(5, weight=3)
    left.rowconfigure(8, weight=1)
    auto = "自动（优先任务专用）"
    name, wait, query, status = (tk.StringVar(root) for _ in range(4))
    strict, group = tk.BooleanVar(root), tk.IntVar(root, 1)
    labels = ("起点定位", "导航动作", "任务后继")
    chosen = [[HOME], [], []]
    wait.set(auto)
    catalog = data = None
    route_query = tk.StringVar(root)
    routes = {}
    loaded = None
    has_draft = False

    def open_guide():
        try:
            if webbrowser.open_new_tab(quote(GUIDE, safe=":/#")):
                return
        except (OSError, webbrowser.Error):
            pass
        # 浏览器不可用时提供可选中的地址，由用户决定是否复制。
        status.set("未能打开浏览器，请复制下方链接，在浏览器中打开教程。")
        address.grid()
        address.focus_set()
        address.selection_range(0, "end")

    def toggle_guide():
        if guide.winfo_ismapped():
            guide.grid_remove()
            toggle.configure(text="使用引导")
        else:
            guide.grid()
            toggle.configure(text="收起引导")

    def preview(*_):
        nonlocal data
        data = None
        try:
            if not catalog:
                raise ValueError("请检查资源文件并重新扫描。")
            if loaded:
                node, path = catalog[0][loaded]
                data = {loaded: node}
                status.set(f"来源   pipeline/{path.relative_to(PIPE).as_posix()}")
            else:
                data = generate(catalog, name.get(), chosen[1], chosen[2], chosen[0],
                                None if wait.get() == auto else wait.get(), strict.get())
                status.set(next(warnings_for(catalog[0], data), "复制片段可插入已有文件，复制完整 JSON 可用于新文件。"))
            text = render(data)
        except ValueError as exc:
            text = str(exc)
            status.set("请完善配置后再复制。")
        output.configure(state="normal", foreground="#16334e" if data else "#a34418")
        output.delete("1.0", "end")
        output.insert("1.0", text)
        output.yview_moveto(0)
        output.configure(state="disabled")
        for button in copies:
            button.configure(state="normal" if data else "disabled")

    def copy(fragment=False, reference=False):
        if not data:
            return
        try:
            root.clipboard_clear()
            if reference:
                root.clipboard_append(json.dumps(loaded, ensure_ascii=False))
                status.set(f"已复制「{loaded}」的带引号名称，可粘贴到前置检查的 next 列表中。")
            else:
                root.clipboard_append(render(data, fragment))
                status.set("已复制导航片段。" if fragment else "已复制完整 JSON。")
        except tk.TclError:
            status.set("无法访问剪贴板，请在预览中手动选择并复制。")

    def search(*_):
        key = query.get().strip().casefold()
        i = group.get()
        source = (catalog[1], catalog[2], catalog[0])[i] if catalog else ()
        matches = [n for n in source if key in n.casefold()]
        matches.sort(key=lambda n: n.casefold() != key)
        results.delete(0, "end")
        if matches:
            results.insert("end", *matches)
            results.selection_set(0)
            results.yview_moveto(0)
        custom.configure(state="normal" if key else "disabled")

    def show_group(clear_query=True):
        i = group.get()
        if clear_query:
            query.set("")
        else:
            search()
        selected.delete(0, "end")
        for index, node in enumerate(chosen[i], 1):
            selected.insert("end", f"{index}.  {node}")
        for tab, label, values in zip(tabs, labels, chosen):
            tab.configure(text=f"{label} ({len(values)})")
        selected_label.configure(text=("已选起点 · 任一命中", "已选动作 · 按顺序执行", "已选后继 · 按顺序识别")[i])
        if i == 2:
            custom.grid()
        else:
            custom.grid_remove()
        entry.focus_set()
        preview()

    def add(event=None, typed=False):
        selection = results.curselection()
        value = query.get().strip() if typed else (results.get(selection[0]) if selection else "")
        values = chosen[group.get()]
        if not value or value in values:
            status.set("该节点已添加。" if value else "没有匹配的节点，请调整关键词。")
            return
        values.append(value)
        show_group()
        selected.see("end")

    def remove(last=False):
        values = chosen[group.get()]
        selection = selected.curselection()
        if values and (last or selection):
            values.pop(-1 if last else selection[0])
            show_group()
        elif values:
            status.set("请先在下方列表中选中要移除的节点，或点「撤回」移除最后一项。")

    # 模型：GPT-6，思考强度：未知。过滤只更新左侧列表，单击或按回车才载入。
    def filter_routes(*_):
        key = route_query.get().strip().casefold()
        matches = [title for title, keywords in routes.items() if key in keywords]
        matches.sort(key=lambda title: (key not in title.casefold(), len(title), title))
        route_list.delete(0, "end")
        if matches:
            route_list.insert("end", *(title.removeprefix("导航_") for title in matches))
            if loaded in matches:
                highlight(matches.index(loaded))
        count.configure(text=str(len(matches)))
        hint.configure(text="单击名称载入 · 回车选首项" if matches else "无匹配，换个关键词试试")

    def highlight(index):
        route_list.selection_clear(0, "end")
        route_list.selection_set(index)
        route_list.activate(index)
        route_list.see(index)

    def load_route(title):
        nonlocal loaded
        if title not in routes:
            status.set(f"未找到「{title}」，请检查文件并重新扫描。")
            return
        loaded = title
        node = catalog[0][title][0]
        params = node["custom_action_param"]
        via = route_steps(node, catalog)
        left.grid_remove()
        details.grid(row=2, column=1, sticky="nsew")
        if has_draft:
            resume.pack(side="left", padx=3)
        heading.configure(text=title)
        origins.configure(text=" 或 ".join(map(str, as_list(node.get("any_of", [])))) or "见右侧识别条件")
        actions.configure(text=" → ".join(via) if via else f'{params["run"]} 起步，分支见右侧代码')
        after = as_list(node.get("next", []))
        successors.configure(text="\n".join(map(str, after)) or "当前 next 为空，请核对任务选项。")
        reuse.configure(state="normal" if via else "disabled")
        if not via:
            note = "包含专用节点或分支，请在右侧复制完整配置。"
        elif has_draft:
            note = "更新草稿中的起点和公共动作，保留任务名和后继。"
        else:
            note = "填写新任务名和后继即可。原任务的局部覆盖不会带入。"
        reuse_hint.configure(text=note)
        if route_query.get().strip().casefold() not in routes[title]:
            route_query.set("")
        index = route_list.get(0, "end").index(title.removeprefix("导航_"))
        if route_list.curselection() != (index,):
            highlight(index)
        preview()

    def select_route(event):
        selection = route_list.curselection()
        if route_list.size() and (event.widget == route_entry or selection):
            index = 0 if event.widget == route_entry else selection[0]
            load_route("导航_" + route_list.get(index))

    def show_draft(clear_query=False):
        nonlocal loaded, has_draft
        loaded, has_draft = None, True
        resume.pack_forget()
        route_list.selection_clear(0, "end")
        details.grid_remove()
        left.grid(row=2, column=1, sticky="nsew")
        show_group(clear_query)
        if not name.get():
            task.focus_set()

    def reset(reuse_route=False):
        node = catalog[0][loaded][0] if reuse_route else None
        if node:
            chosen[:2] = [list(node["any_of"]), route_steps(node, catalog)]
        else:
            chosen[:] = [[HOME], [], []]
        if not node or not has_draft:
            name.set("")
            wait.set(auto)
            strict.set(bool(node and node["custom_action_param"].get("strict")))
        group.set(2 if node else 1)
        show_draft(clear_query=True)
        if node and not data:
            status.set("已带入起点和公共动作。请核对任务名称、严格模式和任务后继。")

    def reload_catalog():
        nonlocal catalog
        routes.clear()
        try:
            catalog = scan()
        except ValueError as exc:
            catalog = None
            filter_routes()
            show_draft()
            status.set(str(exc).splitlines()[0])
            return
        for title, (node, path) in catalog[0].items():
            params = node.get("custom_action_param")
            if (title.startswith("导航_") and node.get("custom_action") == "run_and_back"
                    and isinstance(params, dict) and isinstance(params.get("run"), str)):
                names = " ".join(route_steps(node, catalog))
                routes[title] = f'{title} {path.relative_to(PIPE).as_posix()} {params["run"]} {names}'.casefold()
        chooser.configure(values=[auto, *catalog[3]])
        filter_routes()
        if loaded in routes:
            load_route(loaded)
        elif not has_draft and routes:
            load_route(EXAMPLE if EXAMPLE in routes else next(iter(routes)))
        else:
            show_draft()

    header = ttk.Frame(root, padding=(14, 12))
    header.grid(row=0, columnspan=3, sticky="ew")
    ttk.Label(header, text="定位编辑器", style="Title.TLabel").pack(side="left", padx=(0, 14))
    for label, action in (("新建导航", reset), ("载入示例", lambda: load_route(EXAMPLE)), ("重新扫描", reload_catalog)):
        ttk.Button(header, text=label, command=action).pack(side="left", padx=3)
    resume = ttk.Button(header, text="继续编辑", command=show_draft, style="Copy.TButton")
    ttk.Button(header, text="查看开发规范", command=open_guide).pack(side="right")
    toggle = ttk.Button(header, text="收起引导", command=toggle_guide)
    toggle.pack(side="right", padx=6)
    guide = ttk.Label(root, style="Guide.TLabel", wraplength=round(900 * scale), justify="left", text=(
        "单击左侧任务载入导航，可搜任务名、菜单或文件名。接入原任务用「复制引用」，新任务可「复用起点和动作」。\n"
        "从头编写请点「新建导航」，双击搜索结果添加节点。点「查看开发规范」可查看接入示例。"))
    guide.grid(row=1, columnspan=3, sticky="ew")
    # 模型：GPT-6，思考强度：未知。打开即列出本地导航，无需选择目录或输入完整节点名。
    list_style = dict(exportselection=False, activestyle="none", foreground="#19352c",
                      selectbackground="#d7eee1", selectforeground="#104c35", relief="flat",
                      highlightthickness=1, highlightbackground="#cad8d1", highlightcolor="#155d3f")
    bar = ttk.Frame(library)
    bar.grid(row=0, columnspan=2, sticky="ew")
    ttk.Label(bar, text="载入已有导航", style="Heading.TLabel").pack(side="left")
    count = ttk.Label(bar, style="Hint.TLabel")
    count.pack(side="right")
    bar = ttk.Frame(library)
    bar.grid(row=1, columnspan=2, sticky="ew", pady=(9, 5))
    ttk.Label(bar, text="搜索").pack(side="left", padx=(0, 6))
    route_entry = ttk.Entry(bar, textvariable=route_query, width=13)
    route_entry.pack(side="left", fill="x", expand=True)
    ttk.Button(bar, text="清空", command=lambda: route_query.set("")).pack(side="right", padx=(4, 0))
    hint = ttk.Label(library, style="Hint.TLabel")
    hint.grid(row=2, columnspan=2, sticky="w", pady=(0, 6))
    route_list = tk.Listbox(library, width=23, height=12, **list_style)
    route_list.grid(row=3, column=0, sticky="nsew", pady=(0, 6))
    scroll = ttk.Scrollbar(library, command=route_list.yview)
    scroll.grid(row=3, column=1, sticky="ns", pady=(0, 6))
    route_list.configure(yscrollcommand=scroll.set)
    route_list.bind("<<ListboxSelect>>", select_route)
    route_entry.bind("<Return>", select_route)
    route_entry.bind("<Escape>", lambda _: route_query.set(""))
    root.bind("<Control-f>", lambda _: (route_entry.focus_set(), route_entry.selection_range(0, "end")))

    field_width = round(300 * scale)
    heading = ttk.Label(details, style="Title.TLabel", wraplength=field_width)
    heading.pack(anchor="w")
    fields = []
    for label in ("起点定位", "导航动作", "返回后按顺序识别"):
        ttk.Label(details, text=label, style="Hint.TLabel").pack(anchor="w", pady=(12, 2))
        value = ttk.Label(details, wraplength=field_width, justify="left")
        value.pack(anchor="w")
        fields.append(value)
    origins, actions, successors = fields
    ttk.Separator(details).pack(fill="x", pady=15)
    ttk.Button(details, text="复制引用", command=lambda: copy(reference=True), style="Copy.TButton").pack(anchor="w")
    ttk.Label(details, text="粘贴到前置检查的 next 列表中，保留双引号。", wraplength=field_width,
              style="Hint.TLabel").pack(anchor="w", pady=(4, 12))
    reuse = ttk.Button(details, text="复用起点和动作", command=lambda: reset(True))
    reuse.pack(anchor="w")
    reuse_hint = ttk.Label(details, style="Hint.TLabel", wraplength=field_width)
    reuse_hint.pack(anchor="w", pady=(4, 0))
    ttk.Label(left, text="任务名称").grid(row=0, column=0, sticky="w", padx=(0, 8))
    task = ttk.Entry(left, textvariable=name)
    task.grid(row=0, column=1, sticky="ew")
    ttk.Label(left, text="等待通讯").grid(row=1, column=0, sticky="w")
    chooser = ttk.Combobox(left, textvariable=wait, state="readonly")
    chooser.grid(row=1, column=1, sticky="ew", pady=7)
    ttk.Checkbutton(left, variable=strict, text="严格模式 · 导航失败时停止").grid(
        row=2, columnspan=2, sticky="w")
    tabs = []
    bar = ttk.Frame(left)
    bar.grid(row=3, columnspan=2, sticky="ew", pady=(12, 6))
    for i in range(3):
        tab = ttk.Radiobutton(bar, variable=group, value=i, style="Toolbutton", command=show_group)
        tab.pack(side="left", expand=True, fill="x")
        tabs.append(tab)
    ttk.Label(left, text="搜索节点").grid(row=4, column=0, sticky="w")
    entry = ttk.Entry(left, textvariable=query)
    entry.grid(row=4, column=1, sticky="ew")
    results = tk.Listbox(left, width=32, height=7, **list_style)
    results.grid(row=5, columnspan=2, sticky="nsew", pady=6)
    scroll = ttk.Scrollbar(left, command=results.yview)
    scroll.grid(row=5, column=2, sticky="ns", pady=6)
    results.configure(yscrollcommand=scroll.set)
    for widget in (entry, results):
        widget.bind("<Return>", add)
    results.bind("<Double-1>", add)
    bar = ttk.Frame(left)
    bar.grid(row=6, columnspan=2, sticky="ew")
    ttk.Button(bar, text="添加选中项", command=add).grid(row=0, column=0)
    custom = ttk.Button(bar, text="用输入文字作后继", command=lambda: add(typed=True))
    custom.grid(row=0, column=1, padx=6)
    bar = ttk.Frame(left)
    bar.grid(row=7, columnspan=2, sticky="ew", pady=(10, 0))
    selected_label = ttk.Label(bar)
    selected_label.pack(side="left")
    ttk.Button(bar, text="移除", command=remove).pack(side="right")
    ttk.Button(bar, text="撤回", command=lambda: remove(True)).pack(side="right", padx=5)
    selected = tk.Listbox(left, width=32, height=3, **list_style)
    selected.grid(row=8, columnspan=2, sticky="nsew", pady=6)
    selected.bind("<Delete>", lambda _: remove())

    bar = ttk.Frame(right)
    bar.pack(fill="x", pady=(0, 7))
    ttk.Label(bar, text="导航预览", style="Heading.TLabel").pack(side="left")
    copies = []
    for label, fragment in (("复制片段", True), ("复制完整 JSON", False)):
        button = ttk.Button(bar, text=label, command=lambda f=fragment: copy(f),
                            style="Copy.TButton" if fragment else "TButton")
        button.pack(side="right", padx=3)
        copies.append(button)
    output = ScrolledText(right, width=38, height=20, wrap="char", padx=12, pady=10, relief="flat",
                          background="#f5f8f6", font=("Consolas", 10))
    output.pack(fill="both", expand=True)
    ttk.Label(root, textvariable=status, padding=(14, 4, 14, 10), wraplength=780).grid(
        row=3, columnspan=3, sticky="ew")
    address = ttk.Entry(root)
    address.insert(0, GUIDE)
    address.configure(state="readonly")
    address.grid(row=4, columnspan=3, sticky="ew", padx=14, pady=(0, 10))
    address.grid_remove()
    query.trace_add("write", search)
    route_query.trace_add("write", filter_routes)
    for variable in (name, wait, strict):
        variable.trace_add("write", preview)
    reload_catalog()
    route_entry.focus_set()
    root.mainloop()


def main():
    # 模型：GPT-6，思考强度：未知。保留已有的英文参数，中文入口和脚本使用同一套校验。
    parser = argparse.ArgumentParser(description=__doc__, add_help=False)
    options = parser.add_argument_group("定位编辑器选项")
    options.add_argument("-h", "--帮助", "--help", action="help", help="查看使用说明")
    options.add_argument("--检索", "--list", dest="list", metavar="关键词", nargs="?", const="", help="检索定位、动作和等待节点")
    options.add_argument("--任务", "--name", dest="name", metavar="名称", help="自动补上「导航_」前缀")
    options.add_argument("--起点", "--pos", dest="pos", metavar="定位", nargs="+", default=[HOME], help="任一可用起点")
    options.add_argument("--动作", "--via", dest="via", metavar="动作", nargs="+", help="依次执行的公共导航动作")
    options.add_argument("--后继", "--next", dest="after", metavar="节点", nargs="+", help="导航返回后的任务节点")
    options.add_argument("--等待", "--wait", dest="wait", metavar="节点", help="默认优先使用本任务的等待通讯节点")
    options.add_argument("--严格", "--strict", dest="strict", action="store_true", help="导航失败时停止")
    options.add_argument("--片段", "--fragment", dest="fragment", action="store_true", help="省略最外层花括号，便于粘贴")
    if len(sys.argv) == 1:
        desktop()
        return
    args = parser.parse_args()
    try:
        catalog = scan()
        if args.list is not None:
            nodes, positions, steps, waits = catalog
            for label, group in (("定位", positions), ("动作", steps), ("等待", waits)):
                for key in group:
                    path = nodes[key][1].relative_to(PIPE)
                    if args.list.casefold() in f"{key} {path}".casefold():
                        print(f"{label}\t{key}\t{path}")
            return
        data = generate(catalog, args.name or "", args.via, args.after, args.pos, args.wait, args.strict)
        for msg in warnings_for(catalog[0], data):
            print(f"[定位编辑器] {msg}", file=sys.stderr)
        print(render(data, args.fragment))
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
