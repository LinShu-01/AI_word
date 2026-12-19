"""换配色后模型清单还在不在的契约测试（WorkBuddy）。

钉一个会静默出错的事：换配色 = 整块重建 canvas + new 一个空 picker，
而配色改动不过 brain、它不会重发 model_list —— 不把最近一帧清单重放给新 picker，
界面就一直停在「未选模型 ▾ / 模型管理空」，但右上角还显示「已连接」、还能继续聊，
最容易被误判成"配置丢了"。真正的判据是接线形状，画面以真机为准（tests/README.md 口径）。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAINTER = (ROOT / "csharp" / "ui" / "Painter.cs").read_text(encoding="utf-8")


def _fn(src, signature):
    head = src[src.index(signature):]
    return head[:head.index("\n        }")]


def test_take_models_caches_frame_before_picker_check():
    """必须**先**记帧再看 picker：面板还没建时 boot 帧到达，也要留着供重建后重放。"""
    take = _fn(PAINTER, "private void TakeModels(Frame f)")
    assert "_lastModelFrame = f;" in take, "模型帧要在 picker 判空之前先缓存"
    assert take.index("_lastModelFrame = f;") < take.index("if (_picker == null)")
    assert "ApplyModels(f);" in take, "有 picker 时走统一解析入口，别在 TakeModels 里另写解析"


def test_apply_models_is_the_only_parse_entry():
    """首次建面板与换配色重建共用一处解析，避免两处分叉一个改了另一个没改。"""
    apply = _fn(PAINTER, "private void ApplyModels(Frame f)")
    assert "ModelEntry.FromFrame(f)" in apply, "统一入口里要有清单解析"
    assert "f.Str(\"active\")" in apply, "统一入口里要带上当前生效档位"
    assert "_picker.SetData(" in apply


def test_restyle_replays_model_frame_after_build():
    """Restyle 把 picker new 成空的之后，必须把缓存帧灌回新实例。"""
    restyle = _fn(PAINTER, "private void Restyle()")
    assert "if (_lastModelFrame != null) ApplyModels(_lastModelFrame);" in restyle, \
        "换配色重建后没把模型清单灌回去 —— 就是用户看到的「未选模型」"
    assert restyle.index("Build();") < restyle.index("ApplyModels(_lastModelFrame)"), \
        "重放必须在 Build() 之后：之前灌会被 new 出来的空 picker 冲掉"
    assert "_picker.Npc = _active" in restyle, "会话上下文也要跟着灌回新 picker"
