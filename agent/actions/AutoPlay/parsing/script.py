# -*- coding: utf-8 -*-
"""AutoPlay 高级脚本：C 风格、不依赖换行的轻量解释器。

语法（语句用 `;` 分隔、块用 `{}`，换行只当空白）：
  · var x = 1; / x = x + 1;                     变量
  · if (cond) { ... } else { ... }              if / else
  · while (cond) { ... }                        循环（break / continue 可用）
  · func f(a, b) { return a + b; }              函数（function 也行；可递归）
  · f(1, 2);                                    调用
  · 字面量：数字、字符串（'..' 或 ".."）、true/false/null、列表 [a, b, c]
  · 运算：+ - * / % ! && || == != < > <= >= 和括号；字符串 + 可拼接
  · 注释：// 到行尾、/* ... */
不依赖换行；没有属性访问/对象/字典/数组下标（只需要简单变量、if、函数）。
预留变量和内置函数由宿主（battle.py）注入，见 job/README。
"""
from __future__ import annotations

# 模型：GPT-6，思考强度：未知
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

KEYWORDS = {"var", "let", "if", "else", "while", "func", "function",
            "return", "break", "continue", "true", "false", "null"}


class ScriptError(Exception):
    """脚本语法/运行错误。"""


# ---------------------------------------------------------------------------
# 词法
# ---------------------------------------------------------------------------
Token = Tuple[str, Any, int]      # (kind, value, line)
# kind: num / str / id / kw / op / eof


def tokenize(src: str) -> List[Token]:
    toks: List[Token] = []
    i, n, line = 0, len(src), 1
    while i < n:
        c = src[i]
        if c == "\n":
            line += 1
            i += 1
            continue
        if c in " \t\r\f\v":
            i += 1
            continue
        if c == "/" and i + 1 < n and src[i + 1] == "/":
            while i < n and src[i] != "\n":
                i += 1
            continue
        if c == "/" and i + 1 < n and src[i + 1] == "*":
            j = src.find("*/", i + 2)
            if j < 0:
                raise ScriptError(f"第 {line} 行：/* 注释没有闭合")
            line += src.count("\n", i, j + 2)
            i = j + 2
            continue
        if c.isdigit():
            j = i
            while j < n and src[j].isdigit():
                j += 1
            is_float = False
            if j < n and src[j] == "." and j + 1 < n and src[j + 1].isdigit():
                is_float = True
                j += 1
                while j < n and src[j].isdigit():
                    j += 1
            text = src[i:j]
            toks.append(("num", float(text) if is_float else int(text), line))
            i = j
            continue
        if c == '"' or c == "'":
            quote = c
            i += 1
            buf: List[str] = []
            while i < n and src[i] != quote:
                ch = src[i]
                if ch == "\\" and i + 1 < n:
                    nxt = src[i + 1]
                    buf.append({"n": "\n", "t": "\t", "r": "\r",
                                "\\": "\\", '"': '"', "'": "'", "0": "\0"}.get(nxt, nxt))
                    i += 2
                    continue
                if ch == "\n":
                    line += 1
                buf.append(ch)
                i += 1
            if i >= n:
                raise ScriptError(f"第 {line} 行：字符串没有闭合")
            i += 1
            toks.append(("str", "".join(buf), line))
            continue
        if c.isalpha() or c == "_":
            j = i
            while j < n and (src[j].isalnum() or src[j] == "_"):
                j += 1
            word = src[i:j]
            toks.append(("kw" if word in KEYWORDS else "id", word, line))
            i = j
            continue
        two = src[i:i + 2]
        if two in ("==", "!=", "<=", ">=", "&&", "||"):
            toks.append(("op", two, line))
            i += 2
            continue
        if c in "+-*/%(){};,=<>![]":
            toks.append(("op", c, line))
            i += 1
            continue
        raise ScriptError(f"第 {line} 行：不认识的字符 {c!r}")
    toks.append(("eof", "", line))
    return toks


# ---------------------------------------------------------------------------
# 语法（递归下降）
# ---------------------------------------------------------------------------
class Parser:
    def __init__(self, toks: Sequence[Token]):
        self.toks = list(toks)
        self.i = 0

    # ---- 基础 ----
    def peek(self, k: int = 0) -> Token:
        j = min(self.i + k, len(self.toks) - 1)
        return self.toks[j]

    def next(self) -> Token:
        t = self.toks[self.i]
        if self.i < len(self.toks) - 1:
            self.i += 1
        return t

    def at(self, kind: str, value: Any = None) -> bool:
        t = self.peek()
        return t[0] == kind and (value is None or t[1] == value)

    def expect(self, kind: str, value: Any = None, what: str = "") -> Token:
        t = self.peek()
        if t[0] != kind or (value is not None and t[1] != value):
            want = what or (value if value is not None else kind)
            raise ScriptError(f"第 {t[2]} 行：需要 {want!r}，遇到 {t[1]!r}")
        return self.next()

    # ---- 语句 ----
    def parse_program(self) -> List[Tuple]:
        out = []
        while not self.at("eof"):
            stmt = self.parse_stmt()
            if stmt is not None:
                out.append(stmt)
        return out

    def parse_stmt(self) -> Optional[Tuple]:
        t = self.peek()
        if t[0] == "op" and t[1] == ";":
            self.next()
            return None
        if t[0] == "op" and t[1] == "{":
            return self.parse_block()
        if t[0] == "kw" and t[1] in ("var", "let"):
            self.next()
            name = self.expect("id", what="变量名")[1]
            expr = None
            if self.at("op", "="):
                self.next()
                expr = self.parse_expr()
            self.expect("op", ";", what=";")
            return ("var", t[2], name, expr)
        if t[0] == "kw" and t[1] == "if":
            self.next()
            self.expect("op", "(", what="(")
            cond = self.parse_expr()
            self.expect("op", ")", what=")")
            then_body = self.body_as_list(self.parse_stmt())
            else_body: List[Tuple] = []
            if self.at("kw", "else"):
                self.next()
                else_body = self.body_as_list(self.parse_stmt())
            return ("if", t[2], cond, then_body, else_body)
        if t[0] == "kw" and t[1] == "while":
            self.next()
            self.expect("op", "(", what="(")
            cond = self.parse_expr()
            self.expect("op", ")", what=")")
            body = self.body_as_list(self.parse_stmt())
            return ("while", t[2], cond, body)
        if t[0] == "kw" and t[1] in ("func", "function"):
            self.next()
            name = self.expect("id", what="函数名")[1]
            self.expect("op", "(", what="(")
            params: List[str] = []
            if not self.at("op", ")"):
                params.append(self.expect("id", what="参数名")[1])
                while self.at("op", ","):
                    self.next()
                    params.append(self.expect("id", what="参数名")[1])
            self.expect("op", ")", what=")")
            body = self.parse_body_block()
            return ("func", t[2], name, params, body)
        if t[0] == "kw" and t[1] == "return":
            self.next()
            expr = None
            if not self.at("op", ";"):
                expr = self.parse_expr()
            self.expect("op", ";", what=";")
            return ("return", t[2], expr)
        if t[0] == "kw" and t[1] == "break":
            self.next()
            self.expect("op", ";", what=";")
            return ("break", t[2])
        if t[0] == "kw" and t[1] == "continue":
            self.next()
            self.expect("op", ";", what=";")
            return ("continue", t[2])
        # 赋值：IDENT = expr ;
        if t[0] == "id" and self.peek(1)[0] == "op" and self.peek(1)[1] == "=":
            self.next()
            self.next()
            expr = self.parse_expr()
            self.expect("op", ";", what=";")
            return ("assign", t[2], t[1], expr)
        expr = self.parse_expr()
        self.expect("op", ";", what=";")
        return ("expr", t[2], expr)

    def parse_block(self) -> Tuple:
        t = self.expect("op", "{", what="{")
        body: List[Tuple] = []
        while not self.at("op", "}"):
            if self.at("eof"):
                raise ScriptError(f"第 {t[2]} 行：块没有闭合（缺少 }}）")
            s = self.parse_stmt()
            if s is not None:
                body.append(s)
        self.expect("op", "}", what="}")
        return ("block", t[2], body)

    def parse_body_block(self) -> List[Tuple]:
        blk = self.parse_block()
        return blk[2]

    @staticmethod
    def body_as_list(stmt: Optional[Tuple]) -> List[Tuple]:
        if stmt is None:
            return []
        if stmt[0] == "block":
            return stmt[2]
        return [stmt]

    # ---- 表达式（优先级从低到高） ----
    def parse_expr(self) -> Tuple:
        return self.parse_or()

    def parse_or(self) -> Tuple:
        left = self.parse_and()
        while self.at("op", "||"):
            line = self.next()[2]
            left = ("bin", line, "||", left, self.parse_and())
        return left

    def parse_and(self) -> Tuple:
        left = self.parse_eq()
        while self.at("op", "&&"):
            line = self.next()[2]
            left = ("bin", line, "&&", left, self.parse_eq())
        return left

    def parse_eq(self) -> Tuple:
        left = self.parse_rel()
        while self.at("op", "==") or self.at("op", "!="):
            op = self.next()
            left = ("bin", op[2], op[1], left, self.parse_rel())
        return left

    def parse_rel(self) -> Tuple:
        left = self.parse_add()
        while self.peek()[0] == "op" and self.peek()[1] in ("<", ">", "<=", ">="):
            op = self.next()
            left = ("bin", op[2], op[1], left, self.parse_add())
        return left

    def parse_add(self) -> Tuple:
        left = self.parse_mul()
        while self.at("op", "+") or self.at("op", "-"):
            op = self.next()
            left = ("bin", op[2], op[1], left, self.parse_mul())
        return left

    def parse_mul(self) -> Tuple:
        left = self.parse_unary()
        while self.peek()[0] == "op" and self.peek()[1] in ("*", "/", "%"):
            op = self.next()
            left = ("bin", op[2], op[1], left, self.parse_unary())
        return left

    def parse_unary(self) -> Tuple:
        t = self.peek()
        if t[0] == "op" and t[1] in ("!", "-", "+"):
            self.next()
            return ("un", t[2], t[1], self.parse_unary())
        return self.parse_primary()

    def parse_primary(self) -> Tuple:
        t = self.peek()
        if t[0] == "num":
            self.next()
            return ("num", t[2], t[1])
        if t[0] == "str":
            self.next()
            return ("str", t[2], t[1])
        if t[0] == "kw" and t[1] == "true":
            self.next()
            return ("bool", t[2], True)
        if t[0] == "kw" and t[1] == "false":
            self.next()
            return ("bool", t[2], False)
        if t[0] == "kw" and t[1] == "null":
            self.next()
            return ("null", t[2])
        if t[0] == "id":
            self.next()
            if self.at("op", "("):
                self.next()
                args: List[Tuple] = []
                if not self.at("op", ")"):
                    args.append(self.parse_expr())
                    while self.at("op", ","):
                        self.next()
                        args.append(self.parse_expr())
                self.expect("op", ")", what=")")
                return ("call", t[2], t[1], args)
            return ("var", t[2], t[1])
        if t[0] == "op" and t[1] == "(":
            self.next()
            e = self.parse_expr()
            self.expect("op", ")", what=")")
            return e
        if t[0] == "op" and t[1] == "[":
            self.next()
            items: List[Tuple] = []
            if not self.at("op", "]"):
                items.append(self.parse_expr())
                while self.at("op", ","):
                    self.next()
                    items.append(self.parse_expr())
            self.expect("op", "]", what="]")
            return ("list", t[2], items)
        raise ScriptError(f"第 {t[2]} 行：不认识的表达式开头 {t[1]!r}")


def parse(src: str) -> List[Tuple]:
    """把脚本源码解析成 AST（语句列表）。语法错误抛 ScriptError。"""
    return Parser(tokenize(src)).parse_program()


def collect_string_calls(program: Sequence[Tuple], func_name: str) -> List[str]:
    """遍历 AST，收集 func_name("字面量") 的字符串实参（按出现顺序，含 if/while/函数体内）。"""
    out: List[str] = []

    def walk(node: Any) -> None:
        if isinstance(node, tuple):
            if (node and node[0] == "call" and len(node) >= 4 and node[2] == func_name):
                args = node[3]
                if (isinstance(args, (list, tuple)) and len(args) == 1
                        and isinstance(args[0], tuple) and args[0][0] == "str"):
                    out.append(str(args[0][2]))
            for ch in node:
                walk(ch)
        elif isinstance(node, list):
            for ch in node:
                walk(ch)

    walk(program)
    return out


# ---------------------------------------------------------------------------
# 解释执行
# ---------------------------------------------------------------------------
class _Return(Exception):
    def __init__(self, value: Any):
        self.value = value


class _Break(Exception):
    pass


class _Continue(Exception):
    pass


class Interpreter:
    """树遍历解释器。内置函数/预留变量由宿主的回调提供。"""

    def __init__(self, builtins: Dict[str, Callable[[List[Any]], Any]],
                 reserved: Optional[Callable[[str], Any]] = None,
                 check_stop: Optional[Callable[[], None]] = None,
                 max_steps: int = 200000,
                 deadline: Optional[float] = None,
                 max_depth: int = 64):
        self.builtins = builtins or {}
        self.reserved = reserved
        self.check_stop = check_stop
        self.max_steps = max(1, int(max_steps))
        self.deadline = deadline
        self.max_depth = max(1, int(max_depth))
        self.globals: Dict[str, Any] = {}
        self.frames: List[Dict[str, Any]] = []
        self.functions: Dict[str, Tuple[List[str], List[Tuple]]] = {}
        self.steps = 0
        self.stmt_count = 0
        self.cur_line = 0
        self.depth = 0

    # ---- 工具 ----
    def _err(self, msg: str) -> ScriptError:
        return ScriptError(f"第 {self.cur_line} 行：{msg}" if self.cur_line else msg)

    def _tick(self) -> None:
        self.steps += 1
        if self.steps > self.max_steps:
            raise self._err(f"执行步数超过上限 {self.max_steps}（可能死循环）")
        # 模型：GPT-6，思考强度：未知
        # 纯计算定期查询宿主，局内动作在发送前另行检查停止。
        if self.deadline is not None and time.time() >= self.deadline:
            raise self._err("脚本执行超时")
        if self.check_stop is not None and (self.steps == 1 or self.steps % 100 == 0):
            self.check_stop()

    @staticmethod
    def truthy(v: Any) -> bool:
        if v is None or v is False:
            return False
        if v is True:
            return True
        if isinstance(v, (int, float)):
            return v != 0
        if isinstance(v, (str, list)):
            return len(v) > 0
        return True

    def _scope(self) -> Dict[str, Any]:
        return self.frames[-1] if self.frames else self.globals

    def get_var(self, name: str) -> Any:
        if self.frames and name in self.frames[-1]:
            return self.frames[-1][name]
        if name in self.globals:
            return self.globals[name]
        if self.reserved is not None:
            try:
                return self.reserved(name)
            except LookupError as le:
                if str(le):
                    raise self._err(f"未定义变量 {name!r}（{le}）")
                pass
        raise self._err(f"未定义变量 {name!r}")

    def _set_var(self, name: str, value: Any) -> None:
        if self.frames:
            if name in self.frames[-1]:
                self.frames[-1][name] = value
                return
            if name in self.globals:
                self.globals[name] = value
                return
            self.frames[-1][name] = value
            return
        self.globals[name] = value

    # ---- 语句 ----
    def run(self, program: Sequence[Tuple]) -> None:
        # 顶层函数先登记（允许先调用后定义）
        for s in program:
            if s[0] == "func":
                self.functions[s[2]] = (list(s[3]), list(s[4]))
        try:
            self.exec_stmts(program)
        except _Return as e:
            raise self._err("顶层不能 return") from e
        except _Break:
            raise self._err("break 不在循环里")
        except _Continue:
            raise self._err("continue 不在循环里")

    def exec_stmts(self, stmts: Sequence[Tuple]) -> None:
        for s in stmts:
            self.exec_stmt(s)

    def exec_stmt(self, s: Tuple) -> None:
        kind = s[0]
        self.cur_line = s[1]
        self._tick()
        if kind == "var":
            name, expr = s[2], s[3]
            val = None if expr is None else self.eval(expr)
            scope = self._scope()
            if name in scope:
                raise self._err(f"重复声明变量 {name!r}")
            scope[name] = val
            return
        if kind == "assign":
            self._set_var(s[2], self.eval(s[3]))
            return
        if kind == "expr":
            self.eval(s[2])
            return
        if kind == "if":
            if self.truthy(self.eval(s[2])):
                self.exec_stmts(s[3])
            else:
                self.exec_stmts(s[4])
            return
        if kind == "while":
            while self.truthy(self.eval(s[2])):
                self._tick()
                try:
                    self.exec_stmts(s[3])
                except _Break:
                    break
                except _Continue:
                    continue
            return
        if kind == "func":
            self.functions[s[2]] = (list(s[3]), list(s[4]))
            return
        if kind == "return":
            if not self.frames:
                raise self._err("return 只能在函数里")
            raise _Return(None if s[2] is None else self.eval(s[2]))
        if kind == "break":
            raise _Break()
        if kind == "continue":
            raise _Continue()
        if kind == "block":
            self.exec_stmts(s[2])
            return
        raise self._err(f"不认识的语句 {kind!r}")

    # ---- 表达式 ----
    def eval(self, e: Tuple) -> Any:
        kind = e[0]
        if kind == "num" or kind == "str" or kind == "bool":
            return e[2]
        if kind == "null":
            return None
        if kind == "var":
            return self.get_var(e[2])
        if kind == "list":
            return [self.eval(x) for x in e[2]]
        if kind == "un":
            v = self.eval(e[3])
            if e[2] == "!":
                return not self.truthy(v)
            if not isinstance(v, (int, float)):
                raise self._err("一元 +/- 需要数字")
            return -v if e[2] == "-" else +v
        if kind == "bin":
            op, left, right = e[2], e[3], e[4]
            if op == "&&":
                return self.truthy(self.eval(left)) and self.truthy(self.eval(right))
            if op == "||":
                return self.truthy(self.eval(left)) or self.truthy(self.eval(right))
            a, b = self.eval(left), self.eval(right)
            return self._bin(op, a, b)
        if kind == "call":
            name, arg_exprs = e[2], e[3]
            args = [self.eval(x) for x in arg_exprs]
            return self._call(name, args)
        raise self._err(f"不认识的表达式 {kind!r}")

    def _need_num(self, *vals: Any) -> None:
        for v in vals:
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                raise self._err(f"算术运算需要数字，收到 {type(v).__name__}")

    def _bin(self, op: str, a: Any, b: Any) -> Any:
        if op == "+":
            if isinstance(a, str) or isinstance(b, str):
                return _to_str(a) + _to_str(b)
            self._need_num(a, b)
            return a + b
        if op in ("-", "*", "/", "%"):
            self._need_num(a, b)
            if op == "-":
                return a - b
            if op == "*":
                return a * b
            if b == 0:
                raise self._err("除以 0")
            return a / b if op == "/" else a % b
        if op == "==":
            return a == b
        if op == "!=":
            return a != b
        if op in ("<", ">", "<=", ">="):
            same_num = isinstance(a, (int, float)) and isinstance(b, (int, float))
            same_str = isinstance(a, str) and isinstance(b, str)
            if not (same_num or same_str):
                raise self._err(f"比较运算 {op} 需要两边同为数字或同为字符串")
            return {"<": a < b, ">": a > b, "<=": a <= b, ">=": a >= b}[op]
        raise self._err(f"不认识的运算符 {op!r}")

    def _call(self, name: str, args: List[Any]) -> Any:
        if name in self.functions:
            params, body = self.functions[name]
            if len(params) != len(args):
                raise self._err(f"函数 {name} 需要 {len(params)} 个参数，给了 {len(args)} 个")
            if self.depth >= self.max_depth:
                raise self._err(f"函数递归太深（上限 {self.max_depth}）")
            self.depth += 1
            saved_line = self.cur_line
            self.frames.append(dict(zip(params, args)))
            try:
                self.exec_stmts(body)
                return None
            except _Return as r:
                return r.value
            finally:
                self.frames.pop()
                self.depth -= 1
                self.cur_line = saved_line
        if name in self.builtins:
            fn = self.builtins[name]
            try:
                return fn(args)
            except TypeError as ex:
                raise self._err(f"内置函数 {name} 参数不正确：{ex}") from ex
        raise self._err(f"未定义函数 {name!r}")


def _to_str(v: Any) -> str:
    if v is None:
        return "null"
    if v is True:
        return "true"
    if v is False:
        return "false"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)
