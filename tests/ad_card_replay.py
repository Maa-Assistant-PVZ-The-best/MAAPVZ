"""用 MaaFramework v6 原生调度回放免广告卡路径。在独立的宿主进程中运行，不连接设备。"""

# 模型：GPT-6，思考强度：未知
from pathlib import Path
import unittest

import numpy as np
from maa.controller import CustomController
from maa.custom_recognition import CustomRecognition
from maa.define import ActionEnum
from maa.resource import Resource
from maa.tasker import Tasker


ROOT = Path(__file__).resolve().parents[1]
EMPTY = "通用动作_免广告卡_没有资源"
CLEARED = "通用动作_免广告卡_资源提示消失"
SKIP = "通用动作_免广告卡_没有广告卡"
EXIT = SKIP + "_退出"
ROUTES = {
    "领取钻石": "领取钻石_跳过本次",
    "装扮转基因_第一次_观看广告": "装扮转基因_跳过本次",
    "潘妮秘宝_免广告卡_普通宝物_领取": "潘妮秘宝_免广告卡_跳过本次",
    "免广告卡_超z钥匙_观看广告": "免广告卡_超z钥匙_跳过本次",
    "红水晶_观看广告": "红水晶_跳过本次",
    "巨人危机_增加次数_观看广告_ref": "巨人危机_跳过加次_ref",
    "邪恶入侵_增加次数_观看广告_ref": "邪恶入侵_跳过加次_ref",
    "碎片挑战_双倍领取_ref": "碎片挑战_跳过双倍_ref",
    "植物探险_双倍碎片": "植物探险_跳过双倍",
    "植物探险_用卡_立即完成": "植物探险_用卡_跳过消耗",
    **{f"植物探险_用卡_加次数{i}": "植物探险_用卡_跳过消耗" for i in (1, 2, 3)},
}
FAST = {"pre_delay": 0, "post_delay": 0, "pre_wait_freezes": 0, "post_wait_freezes": 0,
        "rate_limit": 30, "timeout": 500}
CLICK = {**FAST, "recognition": "DirectHit", "target": [10, 10]}
END = {**FAST, "recognition": "DirectHit", "action": "DoNothing", "next": []}
OFF = {"enabled": False}
VIDEO = {EMPTY: OFF, SKIP: CLICK, EXIT: CLICK}


# 模型：GPT-6，思考强度：未知。使用空白帧和可计数的输入回调，不依赖设备或调试控制器动态库。
class BlankController(CustomController):
    clicks = 0

    def connect(self):
        return True

    def request_uuid(self):
        return "offline-ad-card"

    def get_features(self):
        return 0  # 使用 click 回调，不拆成按下和抬起。

    def click(self, x, y):
        self.clicks += 1
        return True

    def screencap(self):
        return np.zeros((720, 1280, 3), dtype=np.uint8)


# 模型：GPT-6，思考强度：未知。模拟按钮延迟出现，或等下一次实际点击后再显示。
class VisibleWhen(CustomRecognition):
    def __init__(self, visible):
        super().__init__()
        self.visible = visible
        self.calls = 0

    def analyze(self, context, argv):
        self.calls += 1
        return (10, 10, 10, 10) if self.visible(self.calls) else None


# 模型：GPT-6，思考强度：未知。只替换画面、延迟及测试终点，next、anchor 和点击由原始资源决定。
# 模型：GPT-6，思考强度：未知。领取任务共用离线控制器，实际路由及次数仍由资源决定。
class OfflinePipelineTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.controller = BlankController()
        cls.resource = Resource()
        cls.resource.use_cpu()
        cls.tasker = Tasker()
        if not cls.resource.post_bundle(ROOT / "assets/resource").wait().succeeded:
            raise RuntimeError("资源加载失败")
        if not cls.controller.post_connection().wait().succeeded or not cls.tasker.bind(cls.resource, cls.controller):
            raise RuntimeError("离线控制器初始化失败")

    def visible(self, key, predicate):
        self.assertTrue(self.resource.register_custom_recognition(key, VisibleWhen(predicate)))
        self.addCleanup(self.resource.unregister_custom_recognition, key)
        return {**FAST, "recognition": "Custom", "custom_recognition": key}

    def trace(self, entry, overrides, *, success=True):
        detail = self.tasker.post_task(entry, overrides).wait().get()
        self.assertIsNotNone(detail)
        self.assertEqual(detail.status.succeeded, success, [node.name for node in detail.nodes])
        return detail.nodes


class AdCardPipelineTest(OfflinePipelineTest):
    def test_popup_routes(self):
        # 模型：GPT-6，思考强度：未知。资源提示持续两帧，消失后才允许进入下一次。
        toast = VisibleWhen(lambda calls: calls <= 2)
        self.assertTrue(self.resource.register_custom_recognition("NoAdToast", toast))
        self.addCleanup(self.resource.unregister_custom_recognition, "NoAdToast")
        for source, dest in ROUTES.items():
            for missing in (False, True):
                with self.subTest(source=source, missing=missing):
                    toast.calls = 0
                    before = self.controller.clicks
                    nodes = self.trace(source, {
                        source: {**CLICK, "enabled": True},
                        EMPTY: {**FAST, "recognition": "Custom", "custom_recognition": "NoAdToast"} if missing else OFF,
                        CLEARED: FAST, SKIP: CLICK, EXIT: CLICK, dest: END,
                    })
                    route = [EMPTY, CLEARED] if missing else [SKIP, EXIT]
                    self.assertEqual(toast.calls, 3 if missing else 0)
                    self.assertEqual([n.name for n in nodes], [source, *route, dest])
                    clicks = [n.name for n in nodes if n.action and n.action.action == ActionEnum.Click]
                    self.assertEqual(clicks, [source] if missing else [source, SKIP, EXIT])
                    self.assertEqual(self.controller.clicks - before, len(clicks))

    def test_delayed_skip(self):
        skip = VisibleWhen(lambda calls: calls >= 3)
        self.assertTrue(self.resource.register_custom_recognition("DelayedSkip", skip))
        self.addCleanup(self.resource.unregister_custom_recognition, "DelayedSkip")
        entry = "红水晶_观看广告"
        nodes = self.trace(entry, {
            entry: CLICK, EMPTY: {"enabled": False}, "红水晶_确定": {"enabled": False},
            SKIP: {**FAST, "recognition": "Custom", "custom_recognition": "DelayedSkip"},
            EXIT: CLICK, ROUTES[entry]: END,
        })
        self.assertEqual(skip.calls, 3)
        self.assertEqual([n.name for n in nodes], [entry, SKIP, EXIT, ROUTES[entry]])

    # 模型：GPT-6，思考强度：未知。正常结算时不走跳过分支。
    def test_regular_rewards(self):
        rewards = {
            "领取钻石": "领取钻石_确定",
            "装扮转基因_第一次_观看广告": "装扮转基因_第一次_朕收下了",
            "潘妮秘宝_免广告卡_普通宝物_领取": "潘妮秘宝_免广告卡_普通宝物_观看广告_点击开启_确定",
            "免广告卡_超z钥匙_观看广告": "免广告卡_超z钥匙_观看广告_确定",
            "红水晶_观看广告": "红水晶_确定",
            "碎片挑战_双倍领取_ref": "碎片挑战_确认奖励_ref",
            "植物探险_双倍碎片": "植物探险_完成探险",
            "植物探险_用卡_立即完成": "植物探险_点击探险完成",
            **{f"植物探险_用卡_加次数{i}": f"植物探险_行{i}_点开始" for i in (1, 2, 3)},
            **{f"{mode}_增加次数_观看广告_ref": f"{mode}_识别次数0_ref" for mode in ("巨人危机", "邪恶入侵")},
        }
        self.assertEqual(rewards.keys(), ROUTES.keys())
        for entry, reward in rewards.items():
            with self.subTest(entry=entry):
                nodes = self.trace(entry, {
                    entry: {**CLICK, "enabled": True}, EMPTY: OFF, SKIP: OFF, reward: END,
                    "定位_全局_服务器通讯中": OFF, "定位_全局_菊花": OFF,
                    "免广告卡_超z钥匙_观看广告_服务器通讯中": OFF,
                })
                self.assertEqual([n.name for n in nodes], [entry, reward])

    def test_no_exit_confirmation_stops_before_recovery(self):
        source = "红水晶_观看广告"
        before = self.controller.clicks
        detail = self.tasker.post_task(source, {
            **VIDEO, source: CLICK, EXIT: {**CLICK, "inverse": True}, ROUTES[source]: END,
        }).wait().get()
        self.assertFalse(detail.status.succeeded)
        self.assertEqual(self.controller.clicks - before, 2)
        self.assertNotIn(ROUTES[source], [n.name for n in detail.nodes])

    def test_explore_cancel_never_spends_diamonds(self):
        close = "植物探险_用卡_关闭消耗弹窗"
        for i in range(4):
            name = f"加次数{i}" if i else "立即完成"
            source = f"植物探险_用卡_{name}"
            resume = f"植物探险_行{i}_点开始" if i else "植物探险_用卡_已回列表"
            with self.subTest(source=source):
                nodes = self.trace(source, {
                    **VIDEO, source: {**CLICK, "enabled": True}, ROUTES[source]: FAST,
                    "定位_全局_服务器通讯中": OFF, "植物探险_点击探险完成": OFF,
                    "植物探险_关弹窗_加次数1": CLICK, "免广告卡_文字": CLICK,
                    "植物探险_用钻_" + name: {**CLICK, "enabled": True, "next": []},
                    close: FAST, resume: END,
                })
                self.assertEqual([n.name for n in nodes], [source, SKIP, EXIT, ROUTES[source], close, resume])

    def test_skip_double_keeps_base_reward(self):
        for entry, reward in [("碎片挑战_双倍领取_ref", "碎片挑战_确认奖励_ref"),
                              ("植物探险_双倍碎片", "植物探险_完成探险")]:
            with self.subTest(entry=entry):
                nodes = self.trace(entry, {
                    **VIDEO, entry: {**CLICK, "enabled": True}, ROUTES[entry]: FAST,
                    "定位_全局_服务器通讯中": OFF, "定位_全局_菊花": OFF, reward: {**CLICK, "next": []},
                })
                self.assertEqual([n.name for n in nodes], [entry, SKIP, EXIT, ROUTES[entry], reward])
                self.assertEqual(nodes[-1].action.action, ActionEnum.Click)

    # 模型：GPT-6，思考强度：未知。以真实 max_hit 调度多次领取，全部跳过时仍有限结束。
    def test_red_crystal_preserves_attempts(self):
        entry = "红水晶_计数"
        source = "红水晶_观看广告"
        for limit in (1, 3):
            with self.subTest(limit=limit):
                nodes = self.trace(entry, {
                    **VIDEO, entry: {**FAST, "max_hit": limit}, source: CLICK, ROUTES[source]: FAST,
                    "红水晶_确定": OFF, "红水晶_已回领取界面": FAST,
                    "红水晶_点击加号": OFF, "有免广告卡_前置检查": END,
                })
                one = [entry, source, SKIP, EXIT, ROUTES[source], "红水晶_已回领取界面"]
                self.assertEqual([n.name for n in nodes], one * limit + ["有免广告卡_前置检查"])

    # 模型：GPT-6，思考强度：未知。第一个用卡机会弹视频，后面的机会仍能正常结算。
    def test_next_diamond_claim_still_works(self):
        # 模型：GPT-6，思考强度：未知。跳过后重查弹窗，正常确认后只等下一次领取。
        source, ok, home = "领取钻石", "领取钻石_确定", "有免广告卡_前置检查"
        first, again = "领取钻石_等待领取", "领取钻石_等待下一次"
        before = self.controller.clicks
        confirm = VisibleWhen(lambda _: self.controller.clicks - before >= 4)
        self.assertTrue(self.resource.register_custom_recognition("DiamondConfirmed", confirm))
        self.addCleanup(self.resource.unregister_custom_recognition, "DiamondConfirmed")
        nodes = self.trace(source, {
            **VIDEO, SKIP: {**CLICK, "max_hit": 1}, source: CLICK, ROUTES[source]: FAST,
            first: FAST, again: FAST,
            ok: {**FAST, "recognition": "Custom", "custom_recognition": "DiamondConfirmed"}, home: END,
        })
        names = [n.name for n in nodes if n.name]  # 忽略等待下一次领取超时的空记录。
        self.assertEqual(names, [source, SKIP, EXIT, ROUTES[source], first] + [source, ok, again] * 4 + [home])

    def test_fragment_extra_attempts_resume_at_count(self):
        for mode in ("巨人危机", "邪恶入侵"):
            entry = mode + "_增加次数_观看广告_ref"
            close = mode + "_无法增加次数_ref"
            count = mode + "_识别次数0_ref"
            for popup in (True, False):
                with self.subTest(mode=mode, popup=popup):
                    nodes = self.trace(entry, {
                        **VIDEO, entry: CLICK, ROUTES[entry]: FAST, "定位_全局_菊花": OFF,
                        close: CLICK if popup else OFF, count: END,
                    })
                    suffix = [close, count] if popup else [count]
                    self.assertEqual([n.name for n in nodes], [entry, SKIP, EXIT, ROUTES[entry], *suffix])

    def test_explore_list_close_button_is_not_a_payment_dialog(self):
        source, back = "植物探险_用卡_立即完成", "植物探险_用卡_已回列表"
        # 子识别只复用识别参数，节点层的 inverse 不会跟着引用生效。黑帧里不可能有白色。
        miss = {"recognition": "ColorMatch", "roi": [0, 0, 16, 16],
                "lower": [255, 255, 255], "upper": [255, 255, 255], "count": 1}
        before = self.controller.clicks
        nodes = self.trace(source, {
            **VIDEO, source: {**CLICK, "enabled": True}, ROUTES[source]: FAST,
            "定位_全局_服务器通讯中": OFF, "植物探险_点击探险完成": OFF,
            "植物探险_关弹窗_加次数1": CLICK, "免广告卡_文字": miss,
            "免广告卡_图片": miss, "通用动作_使用钻石": miss, back: END,
        })
        self.assertEqual([n.name for n in nodes], [source, SKIP, EXIT, ROUTES[source], back])
        self.assertEqual(self.controller.clicks - before, 3)

    def test_video_card_returns_follow_game_controls(self):
        cases = [
            ("装扮转基因_第一次_观看广告", "装扮转基因_计数", "装扮转基因_第一次_朕收下了"),
            ("潘妮秘宝_免广告卡_普通宝物_领取", "潘妮秘宝_免广告卡_普通宝物_关闭",
             "潘妮秘宝_免广告卡_普通宝物_观看广告_点击开启_确定"),
            ("免广告卡_超z钥匙_观看广告", "免广告卡_超z钥匙_返回", "免广告卡_超z钥匙_观看广告_确定"),
        ]
        for source, resume, confirm in cases:
            with self.subTest(source=source):
                nodes = self.trace(source, {
                    **VIDEO, source: CLICK, ROUTES[source]: FAST, resume: END,
                    confirm: OFF, "装扮转基因_第一次_点击页签": CLICK,
                })
                self.assertEqual([n.name for n in nodes], [source, SKIP, EXIT, ROUTES[source], resume])


if __name__ == "__main__":
    unittest.main()
