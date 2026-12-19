// 自己挂上去的 MonoBehaviour 钩子：官方桥那条通道没有 Update 回调，只能这样要。
// 必须留 (IntPtr) 构造，否则 Unhollower 不让 AddComponent（官方教程原话）。
// 只出 Update：面板是 UGUI，建好之后 Unity 自己画，不需要我们每帧响应 OnGUI。
using System;
using UnityEngine;

namespace AIWord
{
    public sealed class FrameHook : MonoBehaviour
    {
        public FrameHook(IntPtr ptr) : base(ptr) { }

        private void Update() { Runtime.Tick(); }
    }
}
