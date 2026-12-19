// 线上传输的可视块，字段与 hands/UI/Messages/base.py 的 Block 一一对应。
// 加一种消息 = 大脑侧加个渲染器；这里的 role 只有几种固定形状，C# 不用重新发包。
using System.Collections.Generic;

namespace AIWord
{
    public sealed class Item
    {
        public string Name = "";
        public int Count = 1;
        // 送礼明细带的图标键 + 品质：卡片回放时按 icon 查内存 Sprite，失败用 grade 画品质色首字。
        public string Icon = "";
        public int Grade;

        public string Label { get { return Count > 1 ? Name + "×" + Count : Name; } }
    }

    public sealed class Block
    {
        public string Role = "unknown";
        public string Side = "system";
        public string Text = "";
        public List<Item> Items = new List<Item>();
        // 礼物卡片专用：gift_id 把卡片和这一批物品钉在一起，status 就地回写。
        public string GiftId = "";
        public string GiftStatus = "";

        public static Block From(object raw)
        {
            var d = Json.AsObject(raw);
            var b = new Block();
            if (d == null) { b.Text = "（块解析失败）"; return b; }
            b.Role = Json.Str(d, "role", "unknown");
            b.Side = Json.Str(d, "side", "system");
            b.Text = Json.Str(d, "text", "");
            b.GiftId = Json.Str(d, "gift_id", "");
            b.GiftStatus = Json.Str(d, "gift_status", "");
            var items = Json.AsArray(d.ContainsKey("items") ? d["items"] : null);
            if (items != null)
            {
                foreach (var o in items)
                {
                    var m = Json.AsObject(o);
                    if (m == null) continue;
                    // 大脑 gifts 明细唯一键是 item_name；早先只读 name 会把名字吞成 ?，
                    // 转移时匹配不到背包道具，明明收下却判成退回。name 只作旧帧兜底。
                    string itemName = Json.Str(m, "item_name", "");
                    if (string.IsNullOrEmpty(itemName)) itemName = Json.Str(m, "name", "?");
                    var it = new Item { Name = itemName };
                    it.Icon = Json.Str(m, "icon", "");
                    double c = Json.Num(m, "count", 1);
                    if (c >= 1) it.Count = (int)c;
                    double g = Json.Num(m, "grade", 0);
                    if (g >= 0) it.Grade = (int)g;
                    b.Items.Add(it);
                }
            }
            return b;
        }
    }
}
