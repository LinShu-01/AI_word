// 面板该建在哪一层 —— 实机定下来的：面板画得出来、每个按钮点了都没反应（12-12）。
//
// 病因不在我们的代码：GraphicRaycaster 只认 EventSystem.raycastLayers 这个 LayerMask 里的层，
// 而 `new GameObject` 落在 Default(0)。游戏自己的 UI 在别的层，那份 EventSystem 的掩码里
// 往往没有 Default → 我们的节点既不在掩码里、也可能被游戏 UI 的层挡在后面，于是"看得见、点不动"。
//
// 所以：抄游戏自己 UI 的层，并把 EventSystem 的形状打一行日志 —— 这类问题没有日志就只能靠猜。
using System;
using UnityEngine;
using UnityEngine.EventSystems;
using UnityEngine.UI;

namespace AIWord
{
    public static class UiLayerProbe
    {
        public const int Fallback = 5;   // Unity 内置的 "UI" 层名

        public static int Find(Action<string> log)
        {
            int layer = -1;
            try
            {
                var g = UnityEngine.Object.FindObjectOfType<Graphic>();
                if (g != null)
                {
                    layer = g.gameObject.layer;
                    log("[ui] 游戏 UI 在层 " + layer + "(" + LayerName(layer) + ")，抄它");
                }
                else
                {
                    layer = LayerMask.NameToLayer("UI");
                    log("[ui] 场景里还没有 Graphic，退回内置 UI 层 " + layer);
                }
            }
            catch (Exception e) { log("[ui] 探层失败：" + e.Message); }
            if (layer < 0) layer = Fallback;

            DescribeEventSystem(log);
            return layer;
        }

        private static void DescribeEventSystem(Action<string> log)
        {
            try
            {
                var es = EventSystem.current;
                if (es == null) { log("[ui] 还没有 EventSystem → 自建那份说了算"); return; }
                string mod = es.currentInputModule != null ? es.currentInputModule.GetType().Name : "无模块";
                log("[ui] EventSystem=" + es.name + " 模块=" + mod + " 启用=" + es.isActiveAndEnabled);

                // LayerMask 挂在射线器上，不在 EventSystem 上（这版 UGUI 的形状，编译器教的）。
                var rcs = UnityEngine.Object.FindObjectsOfType<GraphicRaycaster>();
                if (rcs == null || rcs.Length == 0) { log("[ui] 场景里没有 GraphicRaycaster，看不出掩码"); return; }
                for (int i = 0; i < rcs.Length && i < 4; i++)
                {
                    // 掩码这一版编译期读不到（成员表和常见 UGUI 不一样）。反射拿得到就拿，
                    // 拿不到也不影响修复本身——挪层是照"游戏 UI 在哪个层"抄的，不依赖掩码。
                    object mask = PeekMask(rcs[i]);
                    log("[ui] 射线器 " + rcs[i].name + " 可点层掩码=" + (mask == null ? "读不到" : mask.ToString()));
                }
            }
            catch (Exception e) { log("[ui] EventSystem 读不到：" + e.Message); }
        }

        private static object PeekMask(GraphicRaycaster rc)
        {
            try
            {
                var t = rc.GetType();
                var flags = System.Reflection.BindingFlags.Instance | System.Reflection.BindingFlags.NonPublic
                          | System.Reflection.BindingFlags.Public;
                foreach (string name in new string[] { "m_RaycastLayer", "m_RaycastLayers" })
                {
                    var f = t.GetField(name, flags);
                    if (f != null) return f.GetValue(rc);
                }
                var p = t.GetProperty("raycastLayers", flags);
                if (p != null && p.CanRead) return p.GetValue(rc, null);
            }
            catch { }
            return null;
        }

        private static string LayerName(int i)
        {
            try { return LayerMask.LayerToName(i); } catch { return "?"; }
        }
    }
}
