"""P1 预览：把"人格一致性"三层拼出来的 system 全文打出来给人看。

只读真实 store（你的 world.basis / world.extend / chat.style），
新增段落是**草稿**，不写回任何文件、不进生产代码。
"""
import sys

sys.path.insert(0, r"E:\AI_word")

from brain.prompts.lean import lean
from brain.prompts.store import PromptStore

NPC = "李秋水"
REL = "道侣"

# 运行时由 C# 探针填入；离线拿不到真实值，用尖括号标明
FACTS = {
    "性别": "女",
    "种族": "人族",
    "年龄": "〈运行时〉",
    "境界": "〈运行时〉",
    "宗门": "〈运行时〉",
    "性格": "〈运行时〉",
    "对你的态度": "亲近",
}

# ---- P1 新增（第二稿：不写任何"关系→行为"的定式） ----

NEW_WORLD = """# 四、这是个什么世道

修仙界不讲道理，只讲实力。弱者的道理没人听，强者一句话就是规矩；
恩义有价，帮人要先掂自己的本钱。
你不例外——可这套规矩落到你身上是什么样，看你自个儿怎么活。
同一个世道，有人低头，有人梗着脖子。

"""

NEW_TONE = """# 五、你是个什么人

你的脾性写着：〈性格〉。你在〈境界〉，属〈宗门〉。

别把性格名念出来，把它变成说话的样子：
话多还是少、先开口还是等对方问、硬气还是留余地、答得快还是先想一想。
这是你的底子，不是你的全部。

"""

NEW_OTHER = """# 六、对面这个人

他是你的〈{rel}〉。他在〈境界〉，属〈宗门〉。

你们之间有过什么，只以你记得的为准——没提过的，就当没发生过，别自己编。

"""

NEW_HOW = """# 七、话是怎么落下来的

上面那些都只是**分量**：没有哪一条能单独定你的话，也没有谁一定压过谁。

性子烈的，对强者未必低声；心冷的，对道侣也未必热络；
世道压得紧时，脾气再硬也得收一收；他方才刚驳过你，这一句就不会再软。
同一个人、同一层关系，换个光景，话就不一样。

先掂清这是件什么事、对面是谁、此刻什么光景，再开口。
别照着哪一条规矩说话。

"""

def main() -> None:
    st = PromptStore(log=lambda *a: None)
    parts = []

    def add(title, body):
        parts.append((title, body))

    add("① 世界观（你的 world.basis，出厂默认）", st.text("world.basis").strip())
    ext = st.text("world.extend").strip()
    if ext:
        add("② 扩展设定（你改过的 world.extend）",
            "【扩展设定 · 与上面的世界观一起成立】\n" + ext)
    add("③ 聊天方式（现行 chat.style，未改）", st.text("chat.style").strip())
    player = st.text("player.persona").strip()
    if player:
        add("④ 关于玩家（player.persona）", "关于玩家：" + player)
    add("⑤ 这一位是谁（关系已折进人设串）", f"你扮演「{NPC}（与玩家是{REL}）」：")
    add("⑥ 游戏里的样子（运行时由探针填）",
        "你在游戏里的样子：" + "，".join(f"{k}是{v}" for k, v in FACTS.items()) + "。")

    # P1 新增
    add("⑦ 【P1 新增】世道底色", NEW_WORLD)
    add("⑧ 【P1 新增】你是个什么人", NEW_TONE)
    add("⑨ 【P1 新增】对面这个人", NEW_OTHER.format(rel=REL))
    add("⑩ 【P1 新增】话是怎么落下来的", NEW_HOW)
    add("⑪ 前情提要（压缩摘要，此刻为空）", "")
    add("⑫ 模组志（运行时注入，此处省略）", "")

    full = "\n\n".join(b for _, b in parts if b.strip())
    body_lean = lean(full)

    bar = "=" * 78
    for title, body in parts:
        print(bar)
        print(title)
        print("-" * 78)
        if body.strip():
            print(body.strip())
        else:
            print("（空）")
        print()

    print(bar)
    added = sum(len(x.strip()) for x in (NEW_WORLD, NEW_TONE,
                                         NEW_OTHER.format(rel=REL), NEW_HOW))
    style_now = len(st.text("chat.style").strip())
    base = len(st.text("world.basis").strip()) + len(ext) + 1173   # 改前线上口径
    print(f"拼装后全文 {len(full)} 字（新增四段 {added}，chat.style {style_now}／原 1173）")
    print(f"过 lean() 实发 {len(body_lean)} 字")
    # 净增只能按"新增段 + style 变化"算：两边其余部分（人设行/资料行/摘要/模组志）完全相同
    print(f"净增 = 新增四段 {added} + style {style_now - 1173:+d} = {added + style_now - 1173:+d} 字")


if __name__ == "__main__":
    main()
