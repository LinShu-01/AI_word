// 探游戏自己的正交 UI 相机：把聊天 Canvas 降到它的 ScreenSpaceCamera 层，
// 让游戏详情浮层（同层、更高 order 或后激活）能盖住聊天面板 —— 用户 12-18 明确要的效果。
//
// 为什么只认正交 + 含 UI 层的相机：12-15 悬浮球拖动崩溃的旧坑 —— ScreenSpaceCamera 下的
// 屏幕→canvas 换算只在正交相机成立，透视相机会让球拖动/面板命中错位。所以探不到就返回 null，
// Painter 维持 Overlay + 900 兜底：宁可详情盖不住，也不让坐标系统崩。
//
// 全程打日志（[ui] 相机 …）：真机一次就能看清游戏到底几台相机、降层有没有生效。
using System;
using UnityEngine;

namespace AIWord.GameAdapter
{
    public static class GameCameraProbe
    {
        /// <summary>从现成 ScreenSpaceCamera Canvas 的 worldCamera、或所有正交且 cullingMask 含 uiLayer 的相机里，
        /// 挑 depth 最高的一台。探不到返回 null（调用方维持 Overlay）。</summary>
        internal static Camera FindUiCamera(int uiLayer, Action<string> log)
        {
            Camera best = null;
            try
            {
                // ① 现成 ScreenSpaceCamera Canvas 用的相机（最直接：那就是游戏 UI 真正挂的相机）
                var canvases = UnityEngine.Object.FindObjectsOfType<Canvas>();
                if (canvases != null)
                {
                    foreach (var cv in canvases)
                    {
                        if (cv == null || cv.renderMode != RenderMode.ScreenSpaceCamera) continue;
                        var cam = cv.worldCamera;
                        if (cam == null) continue;
                        log("[ui] 相机 " + cam.name + " mode=" + (cam.orthographic ? "ortho" : "persp")
                            + " depth=" + cam.depth + " mask=" + cam.cullingMask + " ← Canvas " + cv.name);
                        if (cam.orthographic && Sees(cam, uiLayer) && (best == null || cam.depth >= best.depth))
                            best = cam;
                    }
                }
                // ② 所有相机里正交且含 UI 层的（Canvas 那路没探到时的兜底）
                var cams = UnityEngine.Object.FindObjectsOfType<Camera>();
                if (cams != null)
                {
                    foreach (var cam in cams)
                    {
                        if (cam == null || !cam.orthographic || !Sees(cam, uiLayer)) continue;
                        log("[ui] 相机 " + cam.name + " ortho depth=" + cam.depth + " mask=" + cam.cullingMask);
                        if (best == null || cam.depth >= best.depth) best = cam;
                    }
                }
            }
            catch (Exception e)
            {
                log("[ui] 相机探测出错：" + e.Message + " → 维持 Overlay");
                return null;
            }

            if (best != null) log("[ui] 选 UI 相机 " + best.name + " depth=" + best.depth + " → 降到该相机层");
            else log("[ui] 没探到正交 UI 相机 → 维持 Overlay（防坐标崩）");
            return best;
        }

        private static bool Sees(Camera cam, int uiLayer)
        {
            return (cam.cullingMask & (1 << uiLayer)) != 0;
        }
    }
}
