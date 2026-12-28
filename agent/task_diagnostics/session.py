"""只接受公开的任务入口、业务代码中的固定标签和有限数值。"""

# 模型：gpt-6.3-astra，思考强度：ultra
from collections import deque
from dataclasses import dataclass
import math
import re
import secrets
import time


WINDOW = 180
MAX_ROWS = 4096
TASKS = {
    "启动游戏_选择渠道服": "开始登录", "签到_前置检查": "签到",
    "好友点赞_前置检查": "好友点赞", "植物探险_前置检查_ref": "植物探险",
    "碎片挑战_前置检查_ref": "碎片挑战", "潘妮密保_前置检查": "潘妮秘宝",
    "有免广告卡_前置检查": "免广告卡", "刷金币_前置检查": "刷胜场或金币",
    "幸运宝藏_前置检查": "幸运宝藏", "时空秘境_前置检查": "时空秘境",
    "无尽挑战_前置检查_ref": "无尽挑战", "创意庭院_前置检查": "创意庭院",
    "旅行原木_前置检查": "旅行原木", "双人对决_前置检查": "双人对决",
    "mini_tools": "小工具", "cleanup_maafw_bak_logs": "日志清理",
    "关闭游戏_选择渠道服": "关闭游戏", "活动合集": "活动合集",
}
# 模型：GPT-6，思考强度：未知。SDK 只确认停止，无法区分用户操作和脚本请求。
RESULTS = {"failed": "已失败", "stopped": "已停止", "unknown": "结果未知"}
# 模型：gpt-6.3-astra，思考强度：ultra
# 只有这些 StopTask 节点表示流程异常退出。刷取次数完成等正常结束不在此列。
ABORTS = {
    "双人对决_等待超时": "双人对决等待超时",
    "关闭任务": "双人对决遇到异常弹窗",
    "碎片挑战_战败_ref": "碎片挑战战败",
    "定位_特殊界面_双人对决局内": "返回主界面时检测到对决仍在进行",
    "点击登录_jumpback_绑定设备": "需要在游戏内确认设备绑定",
}
NODES = {
    "无尽挑战_进入到局内": "进入战斗", "无尽挑战_收尾": "收尾",
    "无尽挑战_进入到局内_boss": "进入首领战斗",
    "无尽挑战_收尾等待继续": "收尾等待继续",
    "无尽挑战_组合动作_收尾_boss": "首领关收尾",
    "无尽挑战_组合动作_收尾": "普通关收尾",
    "无尽挑战_组合动作_循环_boss": "首领关循环",
    "无尽挑战_组合动作_循环": "普通关循环",
    "无尽挑战_结束": "本轮结束", "无尽挑战_完成": "进入完成流程",
    "无尽补给_兜底选择": "补给候选未命中", "无尽挑战_神器_未找到": "神器未找到",
    "执行签到": "执行签到", "好友点赞_点击一键点赞": "一键点赞",
    "潘妮秘宝_普通宝物": "普通宝物", "潘妮秘宝_稀有宝物": "稀有宝物",
    "潘妮秘宝_装扮宝物_领取": "领取装扮宝物", "庆典礼包_前置检查": "检查庆典礼包",
    # 模型：GPT-6，思考强度：未知
    "戴夫杯_前置检查": "检查戴夫杯", "导航_钻石_点击": "检查每日钻石",
    "碎片挑战_未选目标_ref": "未选目标", "碎片挑战_战败_ref": "本次战败",
    "碎片挑战_返回主界面_ref": "返回主界面", "植物探险_执行完毕": "探险检查结束",
    "植物探险_遍历探险二次检查_无空闲队列": "没有空闲队列",
    "双人对决_结算确认": "结算确认", "游戏胜利": "本局胜利", "游戏失败": "本局落败",
    "双人对决_投降完成": "已达到设定局数", "双人对决_匹配中断": "匹配中断",
    "双人对决_等待超时": "等待超时", "突发情况处理": "异常弹窗",
    **{"植物探险_遍历_" + group: "检查" + group for group in
       ("海盗/埃及", "西部/功夫", "未来/黑暗", "海滩/冰河", "天空/失落",
        "摇滚/恐龙", "摩登/蒸汽", "平安/复兴", "海底/月球")},
}
MODULES = {
    "流程", "动作", "日志清理", "幸运宝藏", "碎片挑战", "DayLatch", "OCR",
    "SelectPlants", "JobSet", "BatchSwipe", "RunAndBack", "OpenJobEditor",
    "PasteClipboard", "SaveScreenshot", "OffsetClick", "ClickAndCount",
    "SharePublish", "CreateYardID", "CreateYardHits", "FragmentRank",
}
NUMBERS = {
    "level": "关卡", "slot": "槽位", "table": "阵容", "round": "轮次",
    "attempt": "尝试", "count": "次数", "score": "分数", "threshold": "阈值",
    "elapsed_ms": "耗时毫秒", "total": "总数", "confirmed": "确认", "boss": "首领",
}
CODES = {
    "mode": {"boss": "首领", "normal": "普通", "non_boss": "普通",
             "inner": "局内", "outer": "局外", "ocr": "文字核对", "slot": "槽位核对"},
    "reason": {"timeout": "超时", "missing": "缺失", "invalid": "无效"},
}


def number(n):
    return type(n) in (int, float) and abs(n) <= 10**9 and math.isfinite(n)


def format_event(module, label, fields):
    # module / label 必须是调用点的固定标签，外部数据只允许传入 fields。
    if not isinstance(module, str) or module not in MODULES:
        module = "动作"
    if not isinstance(label, str) or not re.fullmatch(r"[\u4e00-\u9fff]{1,40}", label):
        label = "事件"
    parts = [f"[{module}] {label}"]
    for key, value in fields.items():
        if key in NUMBERS and (number(value) or type(value) is bool):
            parts.append(f"{NUMBERS[key]}={value:.5g}" if type(value) is float
                         else f"{NUMBERS[key]}={value}")
        elif key in CODES and isinstance(value, str) and value in CODES[key]:
            parts.append(CODES[key][value])
    return " ".join(parts)


def stamp(wall):
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(wall))


@dataclass(frozen=True)
class Row:
    start: float
    end: float
    wall: float
    last_wall: float
    text: str
    count: int = 1

    def render(self):
        line = f"{stamp(self.wall)}  {self.text}"
        if self.count > 1:
            line += f"  ×{self.count}（至 {stamp(self.last_wall)}）"
        return line


@dataclass(frozen=True)
class Snapshot:
    uid: str
    title: str
    wall: float
    last_progress: str
    level: int
    rows: tuple
    truncated: bool
    status: str
    reason: str

    def render(self):
        first = self.rows[0].wall if self.rows else self.wall
        progress = self.last_progress or "未收到有效进展"
        if self.level:
            progress = f"第{self.level}关  {progress}"
        lines = [
            f"结果      {RESULTS[self.status]}  {self.title}",
            f"最后进展  {progress}",
            f"已知原因  {self.reason}",
            f"覆盖时段  {stamp(first)} 至 {stamp(self.wall)}",
        ]
        if self.truncated:
            lines.append("明细已截断，部分事件未保留")
        lines.extend(row.render() for row in self.rows)
        return "\n".join(lines) + "\n"


class Run:
    """所有更新在 Recorder 的短临界区内进行，磁盘线程只读不可变快照。"""

    def __init__(self, entry):
        self.uid = secrets.token_hex(12)
        self.title = TASKS.get(entry, "其他任务") if isinstance(entry, str) else "其他任务"
        self.rows = deque()
        self.last_progress = ""
        self.level = 0
        self.dropped = None
        self.warned = set()
        self.children = 0
        self.stopping = False
        self.aborted = None
        self.dirty = False
        self.active = True
        self.seen = False
        self.last_node = None
        self.node_start = None
        self.last_event = None

    def trim(self, now):
        cutoff = now - WINDOW
        while self.rows and self.rows[0].end < cutoff:
            self.rows.popleft()
            self.dirty = True
        # 不把跨过窗口边界的合并次数算入窗口。
        if self.rows and self.rows[0].start < cutoff:
            row = self.rows.popleft()
            self.rows.appendleft(Row(row.end, row.end, row.last_wall, row.last_wall, row.text))
            self.dropped = row.end
            self.dirty = True

    def add(self, clock, text, *, progress=False, level=None):
        now, wall = clock
        self.trim(now)
        self.dirty = True
        self.seen = True
        self.last_event = clock
        if progress and not self.children:
            self.last_progress = f"{stamp(wall)}  {text}"
            if type(level) is int and 0 < level <= 9999:
                self.level = level
        if self.children:
            text = "子步骤 " + text
        if self.rows and text == self.rows[-1].text and now - self.rows[-1].start < 1:
            row = self.rows.pop()
            self.rows.append(Row(row.start, now, row.wall, wall, text, row.count + 1))
        else:
            if len(self.rows) >= MAX_ROWS:
                self.dropped = self.rows.popleft().end
            self.rows.append(Row(now, now, wall, wall, text))

    def snapshot(self, clock, status="unknown", reason=None, elapsed_ms=None):
        now, wall = clock
        self.trim(now)
        self.dirty = False
        # 模型：GPT-6，思考强度：未知
        why = {"failed": "原因未确认", "stopped": "停止请求的来源未知",
               "unknown": "未收到明确结果", "success": ""}[status]
        if status == "failed" and reason == "timeout":
            why = "已确认超时"
            if number(elapsed_ms) and elapsed_ms >= 0:
                why = f"等待{elapsed_ms / 1000:g}秒后超时"
        if status == "failed" and self.aborted:
            why = self.aborted
        truncated = self.dropped is not None and now - self.dropped <= WINDOW
        return Snapshot(self.uid, self.title, wall, self.last_progress, self.level,
                        tuple(self.rows), truncated, status, why)
