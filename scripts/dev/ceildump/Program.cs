using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.RegularExpressions;
using Mono.Cecil;
using Mono.Cecil.Cil;

internal static class Program
{
    private static int Main(string[] argv)
    {
        if (argv.Length < 2)
        {
            Console.Error.WriteLine("用法: ceildump <dll> <类型正则> [--base] [--grep <成员正则>]");
            return 2;
        }
        var asm = AssemblyDefinition.ReadAssembly(argv[0],
            new ReaderParameters { ReadSymbols = false, AssemblyResolver = new Resolver(argv[0]) });
        bool showBase = argv.Contains("--base");
        string grep = null;
        int gi = Array.IndexOf(argv, "--grep");
        if (gi >= 0 && gi + 1 < argv.Length) grep = argv[gi + 1];
        bool scan = argv[1] == "*";
        var typeRx = new Regex(scan ? "^(?!)" : argv[1], RegexOptions.IgnoreCase);
        var memRx = grep == null ? null : new Regex(grep, RegexOptions.IgnoreCase);
        // 12-14 19:4x：查“剧情窗真正关闭”挂点时，光看签名不够，要看 IL 和谁调它。
        if (argv.Contains("--il") || argv.Contains("--callers"))
        {
            DumpBody(asm, typeRx, memRx, argv.Contains("--il"), argv.Contains("--callers"), scan);
            return 0;
        }

        int hits = 0;
        foreach (var t in asm.MainModule.Types.SelectMany(Flatten))
        {
            if (!scan && !typeRx.IsMatch(t.FullName)) continue;
            if (memRx == null) { if (!scan) { Console.WriteLine(Head(t, showBase)); hits++; } continue; }
            var lines = new List<string>();
            foreach (var f in t.Fields)
                if (memRx.IsMatch(f.Name) && (!f.IsStatic || t.IsEnum))
                    lines.Add((scan && !t.IsEnum ? "   " : "   F ") + Sig(f.FieldType) + " " + f.Name);
            foreach (var m in t.Methods)
            {
                if (m.IsPrivate || !memRx.IsMatch(m.Name)) continue;
                string ps = string.Join(", ", m.Parameters.Select(p => Sig(p.ParameterType) + " " + p.Name));
                lines.Add("   M " + Sig(m.ReturnType) + " " + m.Name + "(" + ps + ")");
            }
            foreach (var p in t.Properties)
                if (memRx.IsMatch(p.Name)) lines.Add("   P " + Sig(p.PropertyType) + " " + p.Name);
            if (lines.Count == 0) continue;
            Console.WriteLine(Head(t, showBase));
            foreach (var l in lines.Distinct().OrderBy(x => x)) Console.WriteLine(l);
            hits++;
            if (hits > 40) { Console.WriteLine("…（类型太多，截到 40 个）"); return 0; }
        }
        Console.Error.WriteLine("命中 " + hits + " 个类型");
        return 0;
    }

    private static void DumpBody(AssemblyDefinition asm, Regex typeRx, Regex memRx,
                                 bool showIl, bool showCallers, bool scan)
    {
        int hits = 0;
        var all = asm.MainModule.Types.SelectMany(Flatten).ToList();
        foreach (var t in all)
        {
            if (!scan && !typeRx.IsMatch(t.FullName)) continue;
            foreach (var m in t.Methods)
            {
                if (memRx != null && !memRx.IsMatch(m.Name)) continue;
                if (m.Body == null) continue;
                Console.WriteLine("== " + m.FullName);
                if (showIl)
                    foreach (var ins in m.Body.Instructions)
                        Console.WriteLine("   " + ins.OpCode.Name + " " + Trim(ins.Operand));
                if (showCallers)
                {
                    foreach (var ct in all)
                    {
                        foreach (var cm in ct.Methods)
                        {
                            if (cm.Body == null) continue;
                            bool noted = false;
                            foreach (var ins in cm.Body.Instructions)
                            {
                                var mr = ins.Operand as MethodReference;
                                if (mr == null || mr.Name != m.Name) continue;
                                if (mr.DeclaringType == null
                                    || mr.DeclaringType.FullName != m.DeclaringType.FullName) continue;
                                if (!noted) { Console.WriteLine("   <- " + cm.FullName); noted = true; }
                                Console.WriteLine("        @" + ins.OpCode.Name);
                            }
                        }
                    }
                }
                hits++;
            }
        }
        Console.Error.WriteLine("命中方法 " + hits);
    }

    private static string Trim(object o)
    {
        if (o == null) return "";
        string s = o.ToString();
        return s.Length <= 180 ? s : s.Substring(0, 180) + "…";
    }

    private static string Head(TypeDefinition t, bool showBase)
        => (t.IsEnum ? "enum " : t.IsInterface ? "iface " : "class ") + t.FullName
           + (showBase && t.BaseType != null ? " : " + Sig(t.BaseType) : "");

    private static IEnumerable<TypeDefinition> Flatten(TypeDefinition t)
    {
        yield return t;
        foreach (var n in t.NestedTypes) foreach (var x in Flatten(n)) yield return x;
    }

    private static string Sig(TypeReference r)
    {
        if (r == null) return "?";
        if (r.IsGenericInstance)
        {
            var gi = (GenericInstanceType)r;
            return Short(gi) + "<" + string.Join(",", gi.GenericArguments.Select(Sig)) + ">";
        }
        return Short(r);
    }

    private static string Short(TypeReference r)
    {
        string n = r.Namespace == "System" ? r.Name : r.FullName;
        return n.Replace("System.", "").Replace("Collections.Generic.", "");
    }

    private sealed class Resolver : DefaultAssemblyResolver
    {
        public Resolver(string dll) { AddSearchDirectory(System.IO.Path.GetDirectoryName(dll)); }
        public override AssemblyDefinition Resolve(AssemblyNameReference name)
        {
            try { return base.Resolve(name); } catch { return null; }
        }
    }
}
