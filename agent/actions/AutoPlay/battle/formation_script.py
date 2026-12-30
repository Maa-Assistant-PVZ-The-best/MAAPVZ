"""布阵时合并相邻的常量部署。表达式、控制流和其它玩法仍由原解释器执行。"""

from ..parsing.script import Interpreter
from . import modes


def _literal_deploy(stmt):
    """只接受独立调用，不提前求值变量、查询或带副作用的参数。"""
    if stmt[0] != "expr":
        return None
    expr = stmt[2]
    if expr[0] != "call" or expr[2] != "deploy":
        return None
    args = expr[3]
    if len(args) not in (3, 4) or args[0][0] != "str":
        return None
    if any(arg[0] != "num" or type(arg[2]) is not int for arg in args[1:]):
        return None
    if len(args) == 4 and args[3][2] != 100:
        return None
    return {"op": "deploy", "plant": args[0][2], "cell": [args[1][2], args[2][2]], "ms": 100}


class FormationInterpreter(Interpreter):
    def __init__(self, host, **kwargs):
        super().__init__(host.builtins, **kwargs)
        self.host = host

    def _group(self, stmts, start):
        if not self.host.job.get("_placing") or "deploy" in self.functions:
            return []
        # 每条独立调用恰好计一步。不能越过步数上限或下一次 _tick 的停止检查。
        budget = min(self.max_steps - self.steps, 100 - (self.steps + 1) % 100)
        group = []
        for i in range(start, min(len(stmts), start + budget)):
            step = _literal_deploy(stmts[i])
            if step is None or (group and step["plant"] != group[0]["plant"]):
                break
            group.append(step)
        return group

    def exec_stmts(self, stmts):
        host = self.host
        i = 0
        while i < len(stmts):
            group = self._group(stmts, i)
            if len(group) < 2:
                self.exec_stmt(stmts[i])
                i += 1
                continue

            self.cur_line = stmts[i][1]
            self._tick()
            placed = modes.place_group(host.context, host.ctl, group, host.board, host.rec,
                                       host.selected, deadline=self.deadline)
            # False 表示尚未发送手势，回退时首句已经计步。已发送后若失败则直接抛出。
            if not placed:
                self.eval(stmts[i][2])
            for j in range(i + 1, i + len(group)):
                if placed:
                    self.cur_line = stmts[j][1]
                    self._tick()
                else:
                    self.exec_stmt(stmts[j])
            i += len(group)
