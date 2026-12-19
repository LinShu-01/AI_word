/// <summary>礼物卡片状态注册表。卡片是聊天流里的一行 Block，不是浮层。
///
/// 意向单模型：发出时东西还在玩家背包，只有对方收下才真转移；撤回/拒收/过期都零风险。
/// 卡片就地改一个字段后让 Painter 重画，不去伪造一条新消息。
/// </summary>
using System;
using System.Collections.Generic;

namespace AIWord
{
    internal static class GiftCards
    {
        internal const int ExpireDays = 3;

        private sealed class Entry
        {
            internal Action<string> SetState;
            internal int SentDay;
            internal bool Pending = true;
        }

        private static readonly Dictionary<string, Entry> _entries = new Dictionary<string, Entry>();
        private static readonly HashSet<string> _recalled = new HashSet<string>();
        private static readonly HashSet<string> _expired = new HashSet<string>();
        private static readonly HashSet<string> _claimed = new HashSet<string>();

        /// <summary>话语追认：解封一次性锁、复活已退回的 entry，让同一张卡能再收口一次。
        /// 撤回/过期的墓碑卡一律不救；返回一个新的 SetState（旧闭包已随卡片回写失效时也能重接）。</summary>
        internal static bool Reopen(string gid, Action<string> setState)
        {
            if (string.IsNullOrEmpty(gid)) return false;
            if (_recalled.Contains(gid) || _expired.Contains(gid)) return false;
            _claimed.Remove(gid);
            Entry e;
            if (_entries.TryGetValue(gid, out e))
            {
                if (setState != null) e.SetState = setState;
                e.Pending = true;
            }
            else if (setState != null)
            {
                _entries[gid] = new Entry { SetState = setState, SentDay = 0, Pending = true };
            }
            return true;
        }

        internal static bool IsRecalled(string gid)
        {
            return !string.IsNullOrEmpty(gid) && _recalled.Contains(gid);
        }

        internal static bool IsExpired(string gid)
        {
            return !string.IsNullOrEmpty(gid) && _expired.Contains(gid);
        }

        /// <summary>同一张卡只准收口一次；晚到的重复 resolve 不能再动第二次背包。</summary>
        internal static bool Claim(string gid)
        {
            if (string.IsNullOrEmpty(gid)) return false;
            return _claimed.Add(gid);
        }

        internal static void Register(string gid, int sentDay, Action<string> setState)
        {
            if (string.IsNullOrEmpty(gid) || setState == null) return;
            _entries[gid] = new Entry { SetState = setState, SentDay = sentDay };
        }

        internal static void Resolve(string gid, bool accepted)
        {
            Fire(gid, accepted ? "accepted" : "returned");
        }

        internal static void Recall(string gid)
        {
            if (string.IsNullOrEmpty(gid)) return;
            _recalled.Add(gid);          // 墓碑：晚到的 accept 也不许再转移
            Fire(gid, "recalled");
        }

        private static void Fire(string gid, string state)
        {
            Entry e;
            if (string.IsNullOrEmpty(gid) || !_entries.TryGetValue(gid, out e) || !e.Pending) return;
            e.Pending = false;
            try { e.SetState(state); } catch { }
            // 不 Remove：留着 entry 让 Reopen 能复活同一张卡；重复 resolve 仍被 Pending=false 挡住。
        }

        internal static void Tick(int day)
        {
            if (day < 0 || _entries.Count == 0) return;
            var due = new List<string>();
            foreach (var kv in _entries)
                if (kv.Value.Pending && day - kv.Value.SentDay >= ExpireDays) due.Add(kv.Key);
            foreach (string gid in due)
            {
                _expired.Add(gid);   // 墓碑：过期后晚到的 accept 也不许再转移
                Fire(gid, "expired");
            }
        }

        internal static void Clear()
        {
            _entries.Clear(); _recalled.Clear(); _expired.Clear(); _claimed.Clear();
        }
    }
}
