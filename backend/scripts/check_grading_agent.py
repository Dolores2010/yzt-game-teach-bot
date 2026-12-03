"""批阅智能体离线自检：只验证工具与安全闸，不调用大模型。"""
import sys

from app.services import grading_tools as t
from app.services.grading_agent import _decide
from app.services.grading_judge import parse_verdict as _parse_verdict

ok = True


def check(label, actual, expected):
    global ok
    good = actual == expected
    ok = ok and good
    print(f"{'PASS' if good else 'FAIL'} | {label}: {actual!r}" + ("" if good else f" != {expected!r}"))


print("--- static_check ---")
good = t.static_check("def f(x):\n    return x + 1\n", "python")
check("正确代码 syntaxOk", good["syntaxOk"], True)
check("正确代码 emptyBodies", good["emptyBodies"], 0)

bad = t.static_check("def f(x)\n    return x", "python")
check("语法错 syntaxOk", bad["syntaxOk"], False)
print("     语法错信息:", bad["syntaxError"])

empty = t.static_check('def f(x):\n    """doc"""\n    pass\n', "python")
check("空实现 emptyBodies", empty["emptyBodies"], 1)

todo = t.static_check("def f(x):\n    # TODO 待实现\n    return 0\n", "python")
check("TODO 残留", todo["hasTodo"], True)

only = t.static_check("# 我不会写\n# 老师给点分\n", "python")
check("仅注释", only["onlyComments"], True)

check("语言推断 python", t.detect_language("def f():\n    pass"), "python")
check("语言推断 other", t.detect_language("int main(){return 0;}"), "other")

print("\n--- template_diff ---")
TPL = "def insert(head, val):\n    # TODO: 在此实现\n    pass\n"
check("原样交回模板 applicable", t.template_diff(TPL, TPL)["applicable"], True)
check("原样交回模板 diff", t.template_diff(TPL, TPL)["diff"], 0.0)
full = ("def insert(head, val):\n    node = Node(val)\n    if head is None:\n"
        "        return node\n    cur = head\n    while cur.next:\n        cur = cur.next\n"
        "    cur.next = node\n    return head\n")
d = t.template_diff(full, TPL)["diff"]
print(f"     完整实现 diff = {d}")
check("完整实现 diff 超过下限", d > 0.15, True)
check("无模板时不参与决策", t.template_diff(full, "")["applicable"], False)

print("\n--- 安全闸 _decide ---")
HIGH = {"totalScore": 28, "confidence": 0.95, "criteria": [], "comment": "", "concerns": []}
CLEAN = {"template": {"applicable": True, "diff": 0.8},
         "peer": {"comparedCount": 3, "maxSimilarity": 0.2, "peerName": None},
         "static": {"syntaxChecked": True, "syntaxOk": True, "onlyComments": False}}

r = _decide(HIGH, CLEAN, has_rubric=True)
check("无红旗 + 高置信 -> 自动定分", r["action"], "auto_graded")

low = dict(HIGH, confidence=0.5)
r = _decide(low, CLEAN, has_rubric=True)
check("低置信 -> 流转", r["action"], "needs_review")
print("     理由:", r["reason"])

tpl_obs = dict(CLEAN, template={"applicable": True, "diff": 0.05})
r = _decide(HIGH, tpl_obs, has_rubric=True)
check("未动模板 + 高置信 -> 仍流转", r["action"], "needs_review")
print("     理由:", r["reason"])

peer_obs = dict(CLEAN, peer={"comparedCount": 3, "maxSimilarity": 0.93, "peerName": "李四"})
r = _decide(HIGH, peer_obs, has_rubric=True)
check("高相似 + 高置信 -> 仍流转", r["action"], "needs_review")
print("     理由:", r["reason"])

syn_obs = dict(CLEAN, static={"syntaxChecked": True, "syntaxOk": False,
                              "syntaxError": "第 2 行：invalid syntax", "onlyComments": False})
r = _decide(HIGH, syn_obs, has_rubric=True)
check("语法错却给高分 -> 流转", r["action"], "needs_review")
print("     理由:", r["reason"])

r = _decide(HIGH, CLEAN, has_rubric=False)
check("无评分依据 -> 流转", r["action"], "needs_review")
check("无评分依据 -> 置信度被封顶", r["confidence"] < 0.75, True)
print("     理由:", r["reason"])

print("\n--- _parse_verdict 容错 ---")
v = _parse_verdict('```json\n{"criteria":[{"name":"实现","maxScore":10,"score":8}],'
                   '"totalScore":8,"comment":"不错","confidence":0.8}\n```', 30)
check("代码块包裹可解析", v["totalScore"], 8)
check("置信度解析", v["confidence"], 0.8)
v = _parse_verdict('{"totalScore": 999, "confidence": 5, "criteria": []}', 30)
check("分数超满分被夹取", v["totalScore"], 30)
check("置信度超界被夹取", v["confidence"], 1.0)
try:
    _parse_verdict("模型今天不想输出 JSON", 30)
    check("非 JSON 应抛错", "没抛", "ValueError")
except ValueError:
    check("非 JSON 抛 ValueError", True, True)

print("\n--- 不执行学生代码 ---")
import inspect
src = (inspect.getsource(t)
       + inspect.getsource(sys.modules["app.services.grading_agent"])
       + inspect.getsource(sys.modules["app.services.grading_judge"]))
src = src.replace("re.compile(", "")  # 正则预编译与执行学生代码无关，排除误报
for banned in ("subprocess", "exec(", "eval(", "os.system", "compile("):
    check(f"未出现 {banned}", banned in src, False)

print("\n" + ("全部通过" if ok else "存在失败项"))
sys.exit(0 if ok else 1)
