# -*- coding: utf-8 -*-
"""run_and_back —— 引用回弹：跑一段子链，跑完回到本节点继续。

用法：本节点的 action 写 Custom + custom_action: run_and_back，参数：

    {
      "run":  "起始节点",        // 可选：从这里开始跑一条子链；不写 = 不跑子链，直接走本节点 next
      "back": "截断节点",        // 可选：跑到这个节点【之前】就停止子跑
                                 //       子跑期间它被换成「DirectHit + DoNothing + next=[]」
                                 //       的停止桩：必中、不执行原动作、无下一跳
                                 //       不写 = 子链跑到自然结束（next 为空）为止
      "pipe_over": {             // 可选：一整个 pipe 片段，按同名节点覆盖其内部字段
          "某节点": {"next": [...], "recognition": {...}}
      }
    }

语义：
  - context.run_task(run, override) 同步跑子链；子链结束（back 执行完 /
    链尾无 next）后返回，本 action 返回 True，流程继续走本节点的 next。
  - run 指向本节点自己 = 「按本节点 next 起跑」：本次子跑的 override 会把
    本节点自身改写成 DirectHit + DoNothing + next=<本节点 next>，再拿它当入口。
    于是遍历发生在**子跑内部**——这是让 pipe_over 生效的唯一办法（任务级
    覆盖管不到父链的 next）；action 被换成 DoNothing，不会重入本 action。
    next 取自本节点当前数据；pipe_over 里若也给了本节点的 next，以 pipe_over 为准。
  - back 是「到了就停」：子跑期间把 back 节点换成 DirectHit + DoNothing + next=[]
    的停止桩——链条走到它立刻结束，**它的原动作不会被执行**。
    所以「先点按钮、再由父任务接手」这类拆步骤的写法可以用 back 实现。
    pipe_over 里若给 back 设了 next / action / recognition，都会被接管并记日志。
  - pipe_over / back 的 next 清空都**只在子跑期间生效**，且通过
    context.clone() 隔离——克隆体上的覆盖不污染原始 context，
    子跑结束克隆体销毁，天然还原，不需要快照。

注意：
  - back 不在子链上时无法检测，子链会一路跑到自然结束——写 pipe 时自己保证
    back 可达（日志会打出子跑结果，可对照检查）。
  - run 指向本节点自己时，本节点 next 不能为空（取不到时只记录原因）。
  - 想让本子链结束后重新评估本节点自己（循环），把本节点的 next 指回自己；
    默认语义是继续走 next，不回环。

诊断模块：[RunAndBack]
"""

import json

from maa.agent.agent_server import AgentServer
from maa.context import Context
from maa.custom_action import CustomAction

# 模型：gpt-6.3-astra，思考强度：ultra
from agent import task_diagnostics as diag


def _parse_param(raw):
    """宽松解析 custom_action_param：dict / JSON 字符串 / 二次编码都容忍。"""
    if raw is None:
        return {}
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        s = raw.strip()
        if not s:
            return {}
        try:
            v = json.loads(s)
        except Exception:
            return {}
        # 二次编码（字符串里还是 JSON 字符串）再解一层
        if isinstance(v, str):
            try:
                v = json.loads(v)
            except Exception:
                return {}
        return v if isinstance(v, dict) else {}
    return {}


# 模型：GPT-6，思考强度：未知。第一次巡查也可能遇到上轮已完成的主植物。
# 从主位的真实选项复用世界、翻页路径和行区域，不在 Python 里另抄一份植物坐标表。
def _prepare_explore_claim(context, override):
    if not (context.get_node_data("植物探险_双倍碎片") or {}).get("enabled"):
        return
    if not (context.get_node_data("植物探险_用卡_立即完成") or {}).get("enabled"):
        return
    node = context.get_node_data("植物探险_主位植物") or {}
    action = node.get("action") or {}
    params = _parse_param(action.get("param", {}).get("custom_action_param"))
    if not params.get("run") or params["run"] != context.get_anchor("植物探险_当前世界"):
        return

    main = params.get("pipe_over", {})
    claim = "植物探险_点击探险完成"
    roi = main.get(claim, {}).get("roi")
    if not roi:
        return
    scan = "植物探险_遍历_探险界面"
    top = "植物探险_探索界面_回顶"
    down = "植物探险_探索界面_下翻"
    # 只有目标世界需要先回顶对齐行号。领完回到当前页继续清理其他奖励。
    override[top] = {"next": override[scan]["next"]}
    override[scan] = {"next": [top]}
    page = down if down in main else top
    override[page] = {"next": ["[JumpBack]" + claim, *override[page]["next"]]}
    override[claim] = {"roi": roi, "max_hit": 1}


@AgentServer.custom_action("run_and_back")
class RunAndBack(CustomAction):
    """跑 run 起始的子链，到 back 为止，随后回本节点继续走 next。"""

    @diag.track
    def run(self, context: Context, argv: CustomAction.RunArg) -> bool:
        param = _parse_param(argv.custom_action_param)

        entry = str(param.get("run") or "").strip()
        back = str(param.get("back") or "").strip()
        over = param.get("pipe_over") or {}

        if not entry:
            diag.record("RunAndBack", "缺少子流程入口")
            return True
        if not isinstance(over, dict):
            diag.record("RunAndBack", "忽略无效覆盖参数")
            over = {}

        override = dict(over)

        self_name = str(getattr(argv, "node_name", "") or "").strip()
        # 模型：GPT-6，思考强度：未知。探险子流程共享命中数。按本次起点追加每个方向的
        # 翻页上限，避免主位、补位和巡查互相耗尽额度，最后一次翻页后仍可识别目标。
        exploring = self_name.startswith("植物探险_") or self_name == "导航_植物探险"
        finding_world = entry == "植物探险_查找世界_入口"
        if finding_world:
            for swipe in ("植物探险_世界翻页_上翻", "植物探险_世界翻页_下翻"):
                if swipe in override:
                    override[swipe] = {**override[swipe], "max_hit": context.get_hit_count(swipe) + 4}
        elif self_name == "植物探险_遍历_探险界面":
            _prepare_explore_claim(context, override)
        elif self_name == "植物探险_主位植物":
            # 旧配置可能仍开启双倍，仅选钻石时也不允许调用免广告卡。
            if not (context.get_node_data("植物探险_用卡_立即完成") or {}).get("enabled"):
                override["植物探险_双倍碎片"] = {"enabled": False}

        # run 指向本节点时，子跑以 DoNothing 起步，保留后继并避免递归。
        if self_name and entry == self_name:
            node = context.get_node_data(self_name) or {}
            ov_self = dict(override.get(self_name) or {})
            raw = ov_self.get("next") or node.get("next") or []
            nxt = []
            if isinstance(raw, list):
                for it in raw:
                    if isinstance(it, str):
                        nxt.append(it)
                    elif isinstance(it, dict) and it.get("name"):
                        nxt.append(str(it["name"]))
            if not nxt:
                diag.record("RunAndBack", "子流程缺少后继")
                return False
            ov_self["recognition"] = "DirectHit"
            ov_self["action"] = "DoNothing"
            ov_self["next"] = nxt
            override[self_name] = ov_self
            diag.record("RunAndBack", "从当前节点继续", total=len(nxt))

        if back:
            # back = 「到了就停」：把该节点在本次子跑里换成一个停止桩
            #   DirectHit + DoNothing + next=[] → 必中、不做动作、无下一跳
            #   效果：链条走到它立刻结束，既不会执行它的原动作，也不会空等 timeout
            b = dict(override.get(back) or {})
            if "next" in b:
                diag.record("RunAndBack", "接管返回节点后继")
            if "action" in b or "recognition" in b:
                diag.record("RunAndBack", "接管返回节点动作")
            b["recognition"] = "DirectHit"
            b["action"] = "DoNothing"
            b["next"] = []
            override[back] = b
            diag.record("RunAndBack", "已设置返回节点", count=len(over))
        else:
            diag.record("RunAndBack", "运行至链尾", count=len(over))

        try:
            cloned = context.clone()
        except Exception:
            # 模型：GPT-6，思考强度：未知。禁止把特定植物的行号、领奖或翻页覆盖泄漏给后续植物。
            if exploring:
                diag.notice("RunAndBack", "植物探险无法隔离子流程，已停止本次探险。")
                return False
            diag.notice("RunAndBack", "未能复制上下文，子流程覆盖可能影响主流程。")
            cloned = context

        with diag.child():
            detail = cloned.run_task(entry, override)
        # 模型：GPT-6，思考强度：未知。失败或取消也可以返回详情。探险的内外层都必须传递失败，
        # 否则找世界超时后仍会在原世界按目标行开始探险。
        if exploring and (detail is None or not detail.status.succeeded):
            if finding_world:
                diag.notice("RunAndBack", "植物探险未能定位目标世界，已停止，未继续按行操作。")
            diag.record("RunAndBack", "探险子流程未完成")
            return False
        if detail is None:
            diag.record("RunAndBack", "子流程未返回详情")
            return False

        diag.record("RunAndBack", "子流程已返回")
        return True
